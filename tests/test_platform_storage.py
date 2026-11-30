"""Dossier des données protégé (DACL), supports sans droits d'accès, blobs en clair refusés, chemins illisibles
(SEC-10, revue) / protected data folder (DACL), drives without access rights, plain blobs refused, unreadable paths.

Rien ne touche le vrai dossier des données : GARDIEN_HOME pointe vers un dossier temporaire encore absent.
Nothing touches the real data folder: GARDIEN_HOME points to a temporary folder that does not exist yet.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from gardien import config, crypto, winutil

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows seulement / Windows only")
ACE_RE = re.compile(r"\(([^()]*)\)")
FOREIGN_SID = "S-1-5-21-1-2-3-1001"  # compte fictif / fictitious account


@pytest.fixture
def fresh_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """GARDIEN_HOME absent (parent absent aussi) : `data_dir()` le crée / missing GARDIEN_HOME: data_dir creates it."""
    home = tmp_path / "parent-absent" / "donnees"
    monkeypatch.setenv("GARDIEN_HOME", str(home))
    monkeypatch.setattr(config, "_storage", {})
    return home


def _aces(sddl: str) -> list[list[str]]:
    return [ace.split(";") for ace in ACE_RE.findall(sddl.split("D:", 1)[1])]


def _sid(text: str) -> str:
    """SID complet d'une entrée SDDL : Windows abrège les comptes connus (« SY », et « LA » pour l'administrateur
    intégré, le compte des runners GitHub). Full SID of an SDDL trustee: Windows abbreviates well-known accounts ("SY",
    and "LA" for the built-in administrator, the account of GitHub's runners)."""
    import ctypes
    from ctypes import wintypes

    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    adv.ConvertStringSidToSidW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p)]
    adv.ConvertStringSidToSidW.restype = wintypes.BOOL
    adv.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR)]
    adv.ConvertSidToStringSidW.restype = wintypes.BOOL
    k32.LocalFree.argtypes = [ctypes.c_void_p]
    k32.LocalFree.restype = ctypes.c_void_p
    psid = ctypes.c_void_p()
    assert adv.ConvertStringSidToSidW(text, ctypes.byref(psid)), text
    try:
        out = wintypes.LPWSTR()
        assert adv.ConvertSidToStringSidW(psid, ctypes.byref(out)), text
        try:
            return str(out.value)
        finally:
            k32.LocalFree(ctypes.cast(out, ctypes.c_void_p))
    finally:
        k32.LocalFree(psid)


def _trustees(aces: list[list[str]]) -> list[str]:
    return sorted(_sid(a[5]) for a in aces)


# --- DACL du dossier des données / data folder DACL ----------------------------------------------------------------

@windows_only
def test_data_dir_is_created_with_a_protected_dacl(fresh_home: Path) -> None:
    sid = config.current_user_sid()
    assert sid and sid.startswith("S-1-5-")
    assert config.data_dir() == fresh_home and fresh_home.is_dir()
    sddl = config.folder_dacl(fresh_home)
    assert sddl is not None and sddl.startswith("D:P"), sddl  # P : héritage du parent coupé / inheritance removed
    aces = _aces(sddl)
    # Exactement l'utilisateur et SYSTEM, contrôle total, hérité par fichiers et dossiers / exactly user + SYSTEM.
    expected = sorted([sid, "S-1-5-18"])
    assert _trustees(aces) == expected, sddl
    for ace in aces:
        assert ace[0] == "A" and set(ace[1]) >= set("OICI") and "ID" not in ace[1] and ace[2] in ("FA", "0x1f01ff")
    # Un sous-dossier créé ensuite n'hérite que de ces deux entrées / a later subfolder inherits only these two.
    child = config.models_dir()
    child_aces = _aces(config.folder_dacl(child) or "D:")
    assert _trustees(child_aces) == expected and all("ID" in a[1] for a in child_aces)
    # Et un fichier aussi / and a file too.
    note = fresh_home / "settings.json"
    note.write_text("{}", encoding="utf-8")
    assert _trustees(_aces(config.folder_dacl(note) or "D:")) == expected
    # Les abréviations de Windows se lisent bien / Windows aliases resolve (built-in administrator: RID 500).
    assert _sid("SY") == "S-1-5-18" and _sid("LA").startswith("S-1-5-21-") and _sid("LA").endswith("-500")


@windows_only
def test_an_existing_data_dir_is_left_as_it_is(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "deja-la"
    home.mkdir()
    before = config.folder_dacl(home)
    monkeypatch.setenv("GARDIEN_HOME", str(home))
    called: list[Path] = []
    monkeypatch.setattr(config, "make_private_dir", lambda p: called.append(p))
    assert config.data_dir() == home and called == []
    assert config.folder_dacl(home) == before


def test_dacl_failure_never_stops_start_up(fresh_home: Path, monkeypatch: pytest.MonkeyPatch,
                                           caplog: pytest.LogCaptureFixture) -> None:
    def fails(path: Path, sddl: str) -> bool:
        raise OSError(5, "accès refusé / access denied")

    monkeypatch.setattr(config, "_create_dir_with_sddl", fails)
    caplog.set_level(logging.WARNING, logger="gardien.config")
    assert config.data_dir() == fresh_home and fresh_home.is_dir()  # créé quand même / created anyway
    if sys.platform == "win32":
        assert "sans droits protégés" in caplog.text and str(fresh_home) not in caplog.text  # aucun chemin journalisé


def test_unreadable_user_sid_falls_back_to_a_plain_folder(fresh_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "current_user_sid", lambda: None)
    assert config.make_private_dir(fresh_home) is False and fresh_home.is_dir()
    assert config.make_private_dir(fresh_home) is False  # déjà là : aucune erreur / already there: no error


@windows_only
def test_private_dir_reports_a_concurrent_creation(tmp_path: Path) -> None:
    target = tmp_path / "course"
    assert config.make_private_dir(target) is True
    assert config.make_private_dir(target) is False  # un autre fil l'a créé entre-temps / created meanwhile


def test_private_sddl_shape() -> None:
    assert config.private_sddl("S-1-5-21-1-2-3-1001") == "D:P(A;OICI;FA;;;S-1-5-21-1-2-3-1001)(A;OICI;FA;;;SY)"


# --- Supports sans droits d'accès / drives without access rights --------------------------------------------------

def test_storage_status_flags_a_drive_without_acls(fresh_home: Path, monkeypatch: pytest.MonkeyPatch,
                                                   caplog: pytest.LogCaptureFixture) -> None:
    calls: list[Path] = []

    def fat(path: Path) -> tuple[bool, str]:
        calls.append(path)
        return False, "exFAT"

    monkeypatch.setattr(config, "volume_info", fat)
    caplog.set_level(logging.WARNING, logger="gardien.config")
    status = config.storage_status()
    assert status == {"acl": False, "filesystem": "exFAT", "warning": config.NO_ACL_WARNING}
    assert f"{config.NNBSP}:" in status["warning"]["fr"] and "NTFS" in status["warning"]["en"]
    assert "ne garde pas les droits" in caplog.text and str(fresh_home) not in caplog.text
    config.storage_status()
    config.data_dir()
    assert len(calls) == 1 and caplog.text.count("ne garde pas les droits") == 1  # une fois par processus / once


def test_storage_status_on_a_normal_drive(fresh_home: Path) -> None:
    status = config.storage_status()
    assert status["warning"] is None or status["acl"] is False
    if sys.platform == "win32":
        acl, fs_name = config.volume_info(fresh_home)
        assert status["acl"] is acl and status["filesystem"] == fs_name
        if fs_name == "NTFS":
            assert acl is True and status["warning"] is None
    else:  # pragma: no cover - développement hors Windows
        assert status == {"acl": None, "filesystem": None, "warning": None}


@windows_only
def test_volume_info_reads_the_system_drive() -> None:
    acl, fs_name = config.volume_info(Path(os.environ.get("SYSTEMDRIVE", "C:") + "\\"))
    assert fs_name and (acl is True or fs_name.upper() in ("FAT", "FAT32", "EXFAT"))


# --- Blobs en clair / plain blobs -------------------------------------------------------------------------------

def test_plain_blob_is_refused_where_dpapi_exists(monkeypatch: pytest.MonkeyPatch) -> None:
    planted = b"GRD0" + "Données substituées / planted data".encode()
    if crypto.available():
        with pytest.raises(ValueError):
            crypto.unprotect(planted)
        assert crypto.protect(b"x")[:4] == b"GRD1"  # jamais GRD0 sous Windows / never GRD0 under Windows
    monkeypatch.setattr(crypto, "available", lambda: False)  # repli hors Windows (tests, développement)
    blob = crypto.protect(b"fictif")
    assert blob[:4] == b"GRD0" and crypto.unprotect(blob) == b"fictif"
    assert crypto.unprotect(planted).startswith("Données".encode())


@windows_only
def test_store_treats_a_planted_plain_blob_as_unreadable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from gardien.store import Library, StoreError

    monkeypatch.setenv("GARDIEN_HOME", str(tmp_path / "home"))
    lib = Library(tmp_path / "lib")
    try:
        doc_id = lib.create(title="Note fictive", kind="txt", source="paste", size_bytes=12, settings={})
        lib.put_blob(doc_id, "protected_md", b"texte fictif")
        assert lib.get_blob(doc_id, "protected_md") == b"texte fictif"
        path = lib._blob_path(doc_id, "protected_md")
        path.write_bytes(b"GRD0" + "texte substitué".encode())  # posé par quelqu'un d'autre / planted
        with pytest.raises(StoreError) as err:
            lib.get_blob(doc_id, "protected_md")
        assert err.value.code == "blob_unreadable"
    finally:
        lib.close()


# --- Chemins : élément illisible / paths: unreadable component (revue, P2) ------------------------------------------

@windows_only
@pytest.mark.parametrize("error, accepted", [
    (FileNotFoundError, True), (NotADirectoryError, True), (PermissionError, False), (OSError, False),
])
def test_unreadable_path_component_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                              error: type[OSError], accepted: bool) -> None:
    """Seul un élément absent est accepté (rien au-delà ne peut être un lien) ; un élément présent mais illisible
    (accès refusé…) ne laisse pas juger la suite : refus `invalid_path` / only a missing component is accepted."""
    blocked = tmp_path / "verrouille"
    target = blocked / "sous-dossier" / "note.txt"
    real = os.lstat

    def lstat(path, *args, **kwargs):
        if os.path.normcase(str(path)) == os.path.normcase(str(blocked)):
            raise error(13, "simulé / simulated")
        return real(path, *args, **kwargs)

    monkeypatch.setattr(winutil.os, "lstat", lstat)
    if accepted:
        assert winutil.check_local_path(str(target)) == target
    else:
        with pytest.raises(winutil.LocalPathError) as err:
            winutil.check_local_path(str(target))
        assert err.value.code == "invalid_path"
        assert (err.value.fr, err.value.en) == ("Chemin invalide", "Invalid path")


def test_local_path_errors_carry_the_c9_message() -> None:
    err = winutil.LocalPathError("network_path")
    assert (err.fr, err.en) == (winutil.NETWORK_PATH_FR, winutil.NETWORK_PATH_EN)
    assert winutil.NETWORK_PATH_FR == ("Ce fichier est sur un lecteur réseau. Copiez-le d’abord sur cet ordinateur, "
                                       "ou glissez-le dans la fenêtre.")
    assert winutil.NETWORK_PATH_EN == ("This file is on a network drive. Copy it to this computer first, or drag it "
                                       "into the window.")
    assert (winutil.LocalPathError("relative_path").fr, winutil.LocalPathError("inconnu").en) == (
        "Chemin absolu attendu", "Invalid path")


# --- P4 : avertissement « no_acl » fidèle à ce qui reste chiffré / no_acl warning true to what stays encrypted -------

def test_no_acl_warning_says_what_stays_encrypted() -> None:
    """Les listes « toujours / jamais masquer » sont chiffrées (words.bin, DPAPI) ; seuls les réglages et le registre
    (sans texte des documents) sont en clair / the word lists are DPAPI-encrypted; only the settings and the journal
    are plain."""
    n = config.NNBSP
    warning = config.NO_ACL_WARNING
    assert warning["code"] == "no_acl"
    assert warning["fr"] == (
        f"Ce support (FAT ou exFAT) ne garde pas les droits d’accès de Windows{n}: d’autres personnes peuvent ouvrir "
        "le dossier des données. Le contenu et le titre des documents, ainsi que vos listes de mots toujours ou jamais "
        "masqués, y restent chiffrés pour votre session Windows, mais pas les réglages ni le registre des actions (qui "
        "ne contient aucun texte des documents). Pour mieux les protéger, utilisez un support formaté en NTFS.")
    assert warning["en"] == (
        "This drive (FAT or exFAT) does not keep Windows access rights: other people can open the data folder. "
        "Document contents and titles, and your lists of words always or never masked, stay encrypted there for your "
        "Windows session, but the settings and the action journal (which holds no document text) do not. For better "
        "protection, use an NTFS-formatted drive.")
    assert "not encrypted" not in warning["en"] and "ni les réglages ni" not in warning["fr"]


# --- Contrat C12 : mode portable, dossier d'un autre compte / C12: portable mode, another account's folder ----------

@pytest.fixture
def portable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Mode portable simulé : `exe_dir()` est un dossier temporaire avec `portable.txt`, sans GARDIEN_HOME / simulated
    portable mode: `exe_dir()` is a temporary folder holding `portable.txt`, without GARDIEN_HOME."""
    exe = tmp_path / "cle-usb" / "GardienRGPD"
    exe.mkdir(parents=True)
    (exe / "portable.txt").write_text("portable", encoding="utf-8")
    monkeypatch.delenv("GARDIEN_HOME", raising=False)
    monkeypatch.setattr(config, "exe_dir", lambda: exe)
    monkeypatch.setattr(config, "_storage", {})
    return exe


def test_portable_model_lives_next_to_the_exe_outside_the_data_folder(portable: Path) -> None:
    assert config.is_portable() and config.portable_data()
    assert config.data_dir() == portable / "donnees"
    assert config.models_dir() == portable / "models" and (portable / "models").is_dir()
    assert config.model_search_dirs() == [portable / "models", portable / "donnees" / "models"]
    assert not (portable / "donnees" / "models").exists()  # rien créé dans le dossier protégé / nothing created there
    if sys.platform == "win32":
        assert (config.folder_dacl(portable / "donnees") or "").startswith("D:P")  # protégé / protected
        assert not (config.folder_dacl(portable / "models") or "D:").startswith("D:P")  # droits du support / drive's


def test_portable_downloads_next_to_the_exe_and_still_finds_an_older_model(portable: Path) -> None:
    from gardien.config import ModelFile
    from gardien.llm.models import ModelManager

    payload = b"modele-fictif" * 512
    model = ModelFile("fictif", "fictif.gguf", len(payload), hashlib.sha256(payload).hexdigest(), "Q", "Fictif",
                      "Fictive")
    mm = ModelManager(catalogue={"fictif": model})
    assert mm.target_dir() == portable / "models"  # téléchargement et import ici / download and import go here
    older = config.data_dir() / "models"
    older.mkdir()
    (older / "fictif.gguf").write_bytes(payload)  # rangé là par une version précédente / put there by an older version
    assert mm.ensure_verified("fictif") == older / "fictif.gguf"
    status = mm.status()
    assert [i["path"] for i in status["installed"]] == [str(older / "fictif.gguf")]
    # Contrat C16 : `dir` dit où va un téléchargement ou un import, pas où l'ancien modèle a été trouvé / `dir` says
    # where a download or an import goes, not where the older model was found.
    assert status["dir"] == str(portable / "models") == str(config.models_dir())


def test_status_dir_names_the_models_folder_in_each_mode(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Contrat C16 : `dir` de l'état des modèles, sans rien créer : `models` à côté de l'exécutable en mode portable,
    sinon `models` du dossier des données / the models status's `dir`, creating nothing: `models` next to the
    executable in portable mode, else the data folder's `models`."""
    from gardien.llm.models import ModelManager

    exe = tmp_path / "application"
    exe.mkdir()
    local = tmp_path / "LocalAppData"
    monkeypatch.setattr(config, "exe_dir", lambda: exe)
    monkeypatch.setattr(config, "_storage", {})
    monkeypatch.delenv("GARDIEN_HOME", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    data = local / config.APP_DIR_NAME
    assert ModelManager().status()["dir"] == str(data / "models")  # mode normal / normal mode
    assert config.models_target() == data / "models" == config.models_dir()
    (exe / "portable.txt").write_text("portable", encoding="utf-8")
    assert ModelManager().status()["dir"] == str(exe / "models")  # mode portable / portable mode
    assert not (exe / "models").exists()  # l'état ne crée rien / the status creates nothing
    assert config.models_target() == exe / "models" == config.models_dir()
    home = tmp_path / "home"
    monkeypatch.setenv("GARDIEN_HOME", str(home))  # GARDIEN_HOME, même à côté d'un portable.txt / even next to one
    assert ModelManager().status()["dir"] == str(home / "models")
    assert ModelManager(target_dir=tmp_path / "cible").status()["dir"] == str(tmp_path / "cible")


def test_models_stay_in_the_data_folder_outside_portable_mode(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    exe = tmp_path / "application"
    exe.mkdir()
    local = tmp_path / "LocalAppData"
    monkeypatch.setattr(config, "exe_dir", lambda: exe)
    monkeypatch.setattr(config, "_storage", {})
    monkeypatch.delenv("GARDIEN_HOME", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    data = local / config.APP_DIR_NAME
    assert not config.is_portable() and not config.portable_data()
    assert config.models_dir() == data / "models" and (data / "models").is_dir()
    assert config.model_search_dirs() == [data / "models", exe / "models"]  # comme avant / as before
    # GARDIEN_HOME, même à côté d'un portable.txt : les modèles restent dans GARDIEN_HOME\models.
    # GARDIEN_HOME, even next to a portable.txt: models stay in GARDIEN_HOME\models.
    (exe / "portable.txt").write_text("portable", encoding="utf-8")
    home = tmp_path / "home"
    monkeypatch.setenv("GARDIEN_HOME", str(home))
    assert config.is_portable() and not config.portable_data()
    assert config.models_dir() == home / "models"
    assert config.model_search_dirs() == [home / "models", exe / "models"]


def test_data_dir_denied_messages_follow_the_c12_contract() -> None:
    n = config.NNBSP
    portable_text = {
        "fr": f"Le dossier des données de Gardien RGPD («{n}donnees{n}», à côté de l’application) appartient à un "
              "autre compte Windows. Ouvrez la session Windows qui l’a créé, ou copiez l’application sans ce dossier "
              "pour repartir de zéro.",
        "en": "Gardien RGPD's data folder (\"donnees\", next to the application) belongs to another Windows account. "
              "Sign in to the Windows session that created it, or copy the application without that folder to start "
              "afresh.",
    }
    other_text = {
        "fr": "Ce compte Windows ne peut pas ouvrir le dossier des données de Gardien RGPD. Ouvrez la session Windows "
              "qui l’a créé.",
        "en": "This Windows account cannot open Gardien RGPD's data folder. Sign in to the Windows session that "
              "created it.",
    }
    assert portable_text == config.DATA_DIR_DENIED_PORTABLE
    assert other_text == config.DATA_DIR_DENIED
    for portable, text in ((True, config.DATA_DIR_DENIED_PORTABLE), (False, config.DATA_DIR_DENIED)):
        exc = config.DataDirDenied(portable)
        assert exc.as_dict() == {"code": "data_dir_denied", **text} and exc.portable is portable
        assert exc.console_text() == f"Gardien RGPD Local (data_dir_denied)\n{text['fr']}\n{text['en']}\n"
        assert not isinstance(exc, OSError)  # aucun « except OSError » ne l'avale / no except OSError swallows it


def _deny(root: Path):
    real = os.scandir

    def scandir(path=".", *args, **kwargs):
        if os.path.normcase(str(path)) == os.path.normcase(str(root)):
            raise PermissionError(13, "accès refusé / access denied (simulé / simulated)")
        return real(path, *args, **kwargs)

    return scandir


def test_check_data_dir_access_detects_a_denied_folder(fresh_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config.check_data_dir_access()  # absent : rien à dire, rien de créé / missing: nothing to say, nothing created
    assert not fresh_home.exists()
    config.data_dir()
    config.check_data_dir_access()  # le nôtre / ours
    monkeypatch.setattr(config.os, "scandir", _deny(fresh_home))
    with pytest.raises(config.DataDirDenied) as err:
        config.check_data_dir_access()
    assert err.value.code == "data_dir_denied" and not err.value.portable  # GARDIEN_HOME : texte non portable
    assert (err.value.fr, err.value.en) == (config.DATA_DIR_DENIED["fr"], config.DATA_DIR_DENIED["en"])


def test_check_data_dir_access_uses_the_portable_text(portable: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config.data_dir()
    config.check_data_dir_access()
    monkeypatch.setattr(config.os, "scandir", _deny(portable / "donnees"))
    with pytest.raises(config.DataDirDenied) as err:
        config.check_data_dir_access()
    assert err.value.portable and err.value.fr == config.DATA_DIR_DENIED_PORTABLE["fr"]


@pytest.fixture
def foreign_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Dossier des données protégé au nom d'un AUTRE compte (clé portable NTFS utilisée ailleurs) ; ses droits sont
    remis à zéro à la fin (nous en restons propriétaires) / data folder protected for ANOTHER account; its rights are
    reset at the end (we stay its owner)."""
    home = tmp_path / "donnees"
    assert config._create_dir_with_sddl(home, config.private_sddl(FOREIGN_SID))
    monkeypatch.setenv("GARDIEN_HOME", str(home))
    monkeypatch.setattr(config, "_storage", {})
    try:
        yield home
    finally:
        subprocess.run(["icacls", str(home), "/reset"], capture_output=True, check=False)


@windows_only
def test_real_foreign_dacl_is_detected(foreign_home: Path) -> None:
    """Le cas du vérificateur : la DACL ne nomme qu'un autre compte et SYSTEM / the verifier's case."""
    assert config.folder_dacl(foreign_home) == config.private_sddl(FOREIGN_SID)
    assert config.data_dir() == foreign_home  # le dossier se voit… / the folder is visible…
    with pytest.raises(PermissionError):
        os.listdir(foreign_home)  # …mais ne s'ouvre pas / …but does not open
    with pytest.raises(config.DataDirDenied) as err:
        config.check_data_dir_access()
    assert err.value.code == "data_dir_denied"
