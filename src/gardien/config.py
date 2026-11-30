"""Emplacements, catalogue des modèles et constantes / locations, model catalogue and constants.

Données de l'utilisateur : %LOCALAPPDATA%\\GardienRGPD (ou GARDIEN_HOME, ou à côté de l'exécutable en mode
portable quand un fichier `portable.txt` s'y trouve, pour une clé USB). Rien n'est écrit ailleurs.
User data: %LOCALAPPDATA%\\GardienRGPD (or GARDIEN_HOME, or next to the executable in portable mode when a
`portable.txt` file sits there, for a USB key). Nothing is written anywhere else.

Quand l'application crée ce dossier, elle lui donne une liste d'accès protégée (DACL) : l'utilisateur courant et
SYSTEM, contrôle total, sans héritage du dossier parent ; tout ce qui est créé dedans en hérite. Un autre compte de
l'ordinateur ne peut donc pas l'ouvrir (le contenu des documents est en plus chiffré par DPAPI). Sur un support sans
droits d'accès (FAT, exFAT : clés USB), c'est impossible : `storage_status()` le signale (Status.storage) et le
journal aussi. Un échec n'empêche jamais le démarrage (avertissement au journal).
When the app creates this folder it gets a protected DACL: current user and SYSTEM, full control, no inheritance
from the parent; everything created inside inherits it. Another account cannot open it (document contents are
DPAPI-encrypted too). On a drive without access rights (FAT, exFAT: USB keys) this is impossible: `storage_status()`
reports it (Status.storage), and so does the log. A failure never stops start-up (warning in the log).

Contrat C12. Quand ce dossier existe mais que le compte Windows courant ne peut pas l'ouvrir (accès refusé : clé
portable NTFS créée sous un autre compte ou sur un autre ordinateur), `check_data_dir_access()` lève `DataDirDenied`
(code « data_dir_denied », message bilingue) : la fenêtre, le serveur MCP et la ligne de commande l'appellent avant
tout et s'arrêtent proprement, sans trace d'erreur. En mode portable (sans GARDIEN_HOME), le modèle est téléchargé et
rangé dans le dossier `models` à côté de GardienRGPD.exe, hors du dossier des données protégé ; un modèle déjà rangé
dans `donnees\\models` reste trouvé. Un autre compte Windows sur une clé NTFS reste arrêté par `data_dir_denied`,
sauf s'il copie l'application sans `donnees` : `models` vient avec la copie, sans second téléchargement.
C12. When this folder exists but the current Windows account cannot open it (access denied: a portable NTFS key made
under another account or on another computer), `check_data_dir_access()` raises `DataDirDenied` (code
"data_dir_denied", bilingual message): the window, the MCP server and the CLI call it first and stop cleanly, with no
traceback. In portable mode (without GARDIEN_HOME) the model is downloaded to and stored in the `models` folder next to
GardienRGPD.exe, outside the protected data folder; a model already in `donnees\\models` is still found. Another
Windows account on an NTFS key is still stopped by `data_dir_denied`, unless it copies the application without
`donnees`: `models` comes along with the copy, so there is no second download.
"""

from __future__ import annotations

import ctypes
import logging
import os
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

APP_DIR_NAME = "GardienRGPD"
GITHUB_REPO = "FlowLineIntegration/GDPRGuardian"  # dépôt des signalements / issue tracker
NNBSP = chr(0x202F)  # espace fine insécable / narrow no-break space

log = logging.getLogger("gardien.config")


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def bundle_dir() -> Path:
    """Ressources embarquées (PyInstaller : _internal) ou racine du projet / bundled resources or project root."""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parents[2]


def exe_dir() -> Path:
    return Path(sys.executable).resolve().parent if is_frozen() else bundle_dir()


def is_portable() -> bool:
    return (exe_dir() / "portable.txt").is_file()


def portable_data() -> bool:
    """Les données sont dans `donnees` à côté de l'exécutable : mode portable, sans GARDIEN_HOME / the data sits in
    `donnees` next to the executable: portable mode, without GARDIEN_HOME."""
    return not os.environ.get("GARDIEN_HOME") and is_portable()


def _data_root() -> Path:
    env = os.environ.get("GARDIEN_HOME")
    if env:
        return Path(env)
    if is_portable():
        return exe_dir() / "donnees"
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / APP_DIR_NAME


def data_dir() -> Path:
    """Dossier des données, créé au besoin avec une DACL protégée (voir le module) / data folder, created when needed
    with a protected DACL (see the module docstring)."""
    root = _data_root()
    if not root.is_dir():
        make_private_dir(root)
    _check_storage(root)
    return root


# --- Dossier des données d'un autre compte (contrat C12) / data folder of another account (C12) -------------------

DATA_DIR_DENIED_CODE = "data_dir_denied"
DATA_DIR_DENIED_PORTABLE = {
    "fr": f"Le dossier des données de Gardien RGPD («{NNBSP}donnees{NNBSP}», à côté de l’application) appartient à un "
          "autre compte Windows. Ouvrez la session Windows qui l’a créé, ou copiez l’application sans ce dossier pour "
          "repartir de zéro.",
    "en": "Gardien RGPD's data folder (\"donnees\", next to the application) belongs to another Windows account. Sign "
          "in to the Windows session that created it, or copy the application without that folder to start afresh.",
}
DATA_DIR_DENIED = {
    "fr": "Ce compte Windows ne peut pas ouvrir le dossier des données de Gardien RGPD. Ouvrez la session Windows qui "
          "l’a créé.",
    "en": "This Windows account cannot open Gardien RGPD's data folder. Sign in to the Windows session that created "
          "it.",
}


class DataDirDenied(RuntimeError):
    """Le dossier des données existe mais ce compte Windows ne peut pas l'ouvrir (contrat C12) : code et message
    bilingue (texte portable quand le dossier est `donnees` à côté de l'application). Pas une OSError : aucun
    `except OSError` ne l'avale. The data folder exists but this Windows account cannot open it (C12): code and
    bilingual message (portable wording when the folder is `donnees` next to the application). Not an OSError, so no
    `except OSError` swallows it."""

    code = DATA_DIR_DENIED_CODE
    http_status = 403

    def __init__(self, portable: bool) -> None:
        text = DATA_DIR_DENIED_PORTABLE if portable else DATA_DIR_DENIED
        self.portable = bool(portable)
        self.fr, self.en = text["fr"], text["en"]
        super().__init__(f"{self.code}: {self.fr} / {self.en}")

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "fr": self.fr, "en": self.en}

    def console_text(self) -> str:
        """Texte de la sortie d'erreur (serveur MCP, ligne de commande) / stderr text (MCP server, CLI)."""
        return f"Gardien RGPD Local ({self.code})\n{self.fr}\n{self.en}\n"


def check_data_dir_access() -> None:
    """Contrat C12 : lève `DataDirDenied` si le dossier des données existe mais que ce compte ne peut pas l'ouvrir
    (accès refusé, par exemple une DACL protégée au nom d'un autre compte). Ne crée rien : un dossier absent sera créé
    par `data_dir()`. Appelé avant tout par la fenêtre, le serveur MCP et la ligne de commande.
    C12: raises `DataDirDenied` when the data folder exists but this account cannot open it (access denied, e.g. a
    protected DACL naming another account). Creates nothing: a missing folder is created by `data_dir()`. Called
    first by the window, the MCP server and the CLI."""
    root = _data_root()
    try:
        if not root.is_dir():
            return
        with os.scandir(root) as entries:
            next(entries, None)
    except PermissionError:
        # Niveau info : le journal (dans ce dossier) est de toute façon inaccessible, et rien ne doit s'ajouter au
        # message sur la sortie d'erreur / info level: the log (in this folder) is unreachable anyway, and nothing
        # may be added to the stderr message.
        portable = portable_data()
        log.info("dossier des données refusé à ce compte Windows / data folder denied to this Windows account "
                 "(portable=%s)", portable)
        raise DataDirDenied(portable) from None


# --- Droits d'accès du dossier des données / access rights of the data folder ------------------------------------

FILE_PERSISTENT_ACLS = 0x00000008  # GetVolumeInformationW : le volume garde les ACL / the volume keeps ACLs
_ERROR_ALREADY_EXISTS = 183
_SDDL_REVISION_1 = 1
_storage_lock = threading.Lock()
_storage: dict[str, dict] = {}

NO_ACL_WARNING = {
    "code": "no_acl",
    "fr": f"Ce support (FAT ou exFAT) ne garde pas les droits d’accès de Windows{NNBSP}: d’autres personnes peuvent "
          "ouvrir le dossier des données. Le contenu et le titre des documents, ainsi que vos listes de mots "
          "toujours ou jamais masqués, y restent chiffrés pour votre session Windows, mais pas les réglages ni le "
          "registre des actions (qui ne contient aucun texte des documents). Pour mieux les protéger, utilisez un "
          "support formaté en NTFS.",
    "en": "This drive (FAT or exFAT) does not keep Windows access rights: other people can open the data folder. "
          "Document contents and titles, and your lists of words always or never masked, stay encrypted there for "
          "your Windows session, but the settings and the action journal (which holds no document text) do not. For "
          "better protection, use an NTFS-formatted drive.",
}

if sys.platform == "win32":
    from ctypes import wintypes

    class _SecurityAttributes(ctypes.Structure):
        _fields_ = [("nLength", wintypes.DWORD), ("lpSecurityDescriptor", ctypes.c_void_p),
                    ("bInheritHandle", wintypes.BOOL)]

    _adv = ctypes.WinDLL("advapi32", use_last_error=True)
    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.GetCurrentProcess.restype = wintypes.HANDLE
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]
    _k32.LocalFree.argtypes = [ctypes.c_void_p]
    _k32.LocalFree.restype = ctypes.c_void_p
    _k32.CreateDirectoryW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(_SecurityAttributes)]
    _k32.CreateDirectoryW.restype = wintypes.BOOL
    _k32.GetVolumePathNameW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
    _k32.GetVolumePathNameW.restype = wintypes.BOOL
    _k32.GetVolumeInformationW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD, wintypes.LPDWORD,
                                           wintypes.LPDWORD, wintypes.LPDWORD, wintypes.LPWSTR, wintypes.DWORD]
    _k32.GetVolumeInformationW.restype = wintypes.BOOL
    _adv.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    _adv.OpenProcessToken.restype = wintypes.BOOL
    _adv.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                         ctypes.POINTER(wintypes.DWORD)]
    _adv.GetTokenInformation.restype = wintypes.BOOL
    _adv.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR)]
    _adv.ConvertSidToStringSidW.restype = wintypes.BOOL
    _adv.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.ULONG)]
    _adv.ConvertStringSecurityDescriptorToSecurityDescriptorW.restype = wintypes.BOOL
    _adv.GetNamedSecurityInfoW.argtypes = [wintypes.LPCWSTR, ctypes.c_int, wintypes.DWORD, ctypes.c_void_p,
                                           ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                           ctypes.POINTER(ctypes.c_void_p)]
    _adv.GetNamedSecurityInfoW.restype = wintypes.DWORD
    _adv.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = [
        ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(wintypes.LPWSTR),
        ctypes.POINTER(wintypes.ULONG)]
    _adv.ConvertSecurityDescriptorToStringSecurityDescriptorW.restype = wintypes.BOOL


def current_user_sid() -> str | None:
    """SID de l'utilisateur du processus (« S-1-5-21-… »), ou None hors Windows ou en cas d'échec / SID of the
    process user, or None outside Windows or on failure."""
    if sys.platform != "win32":
        return None
    token_query, token_user = 0x0008, 1
    token = wintypes.HANDLE()
    if not _adv.OpenProcessToken(_k32.GetCurrentProcess(), token_query, ctypes.byref(token)):
        return None
    try:
        size = wintypes.DWORD(0)
        _adv.GetTokenInformation(token, token_user, None, 0, ctypes.byref(size))
        if not size.value:
            return None
        buf = ctypes.create_string_buffer(size.value)
        if not _adv.GetTokenInformation(token, token_user, buf, size, ctypes.byref(size)):
            return None
        psid = ctypes.cast(buf, ctypes.POINTER(ctypes.c_void_p))[0]  # TOKEN_USER.User.Sid
        text = wintypes.LPWSTR()
        if not _adv.ConvertSidToStringSidW(psid, ctypes.byref(text)):
            return None
        try:
            return text.value
        finally:
            _k32.LocalFree(ctypes.cast(text, ctypes.c_void_p))
    finally:
        _k32.CloseHandle(token)


def private_sddl(sid: str) -> str:
    """DACL protégée (P : sans héritage du parent), héritée par les fichiers et dossiers créés dedans (OICI) :
    contrôle total (FA) pour `sid` et SYSTEM (SY) / protected DACL inherited by everything inside."""
    return f"D:P(A;OICI;FA;;;{sid})(A;OICI;FA;;;SY)"


def _create_dir_with_sddl(path: Path, sddl: str) -> bool:
    """`CreateDirectoryW` avec ce descripteur : le dossier naît protégé, sans instant hérité du parent. True si nous
    l'avons créé ; False s'il existait déjà (autre fil ou processus) ; OSError sinon / the folder is born protected."""
    psd = ctypes.c_void_p()
    if not _adv.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, _SDDL_REVISION_1, ctypes.byref(psd), None):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        attrs = _SecurityAttributes(ctypes.sizeof(_SecurityAttributes), psd, False)
        if _k32.CreateDirectoryW(str(path), ctypes.byref(attrs)):
            return True
        error = ctypes.get_last_error()
    finally:
        _k32.LocalFree(psd)
    if error == _ERROR_ALREADY_EXISTS:
        return False
    raise ctypes.WinError(error)


def make_private_dir(path: Path) -> bool:
    """Crée `path` (parents compris, eux sans changement de droits) ; le dernier dossier reçoit la DACL protégée de
    l'utilisateur courant et de SYSTEM. Rend True quand la DACL est posée ; sinon le dossier est créé normalement et un
    avertissement est journalisé (jamais d'exception pour la DACL seule). Creates `path`; the last folder gets the
    protected DACL. Returns True when it is applied; otherwise the folder is created normally, with a warning."""
    path = Path(path)
    if sys.platform == "win32":
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            sid = current_user_sid()
            if sid is None:
                raise OSError("SID de l’utilisateur illisible / user SID unreadable")
            if _create_dir_with_sddl(path, private_sddl(sid)):
                return True
        except OSError as exc:
            log.warning("dossier des données créé sans droits protégés / data folder created without protected "
                        "rights (%s)", type(exc).__name__)
    path.mkdir(parents=True, exist_ok=True)
    return False


def folder_dacl(path: Path) -> str | None:
    """DACL d'un dossier en SDDL (diagnostic et tests), ou None / a folder's DACL as SDDL, or None."""
    if sys.platform != "win32":
        return None
    se_file_object, dacl_info = 1, 0x00000004
    psd = ctypes.c_void_p()
    if _adv.GetNamedSecurityInfoW(str(path), se_file_object, dacl_info, None, None, None, None, ctypes.byref(psd)):
        return None
    try:
        text = wintypes.LPWSTR()
        if not _adv.ConvertSecurityDescriptorToStringSecurityDescriptorW(psd, _SDDL_REVISION_1, dacl_info,
                                                                        ctypes.byref(text), None):
            return None
        try:
            return text.value
        finally:
            _k32.LocalFree(ctypes.cast(text, ctypes.c_void_p))
    finally:
        _k32.LocalFree(psd)


def volume_info(path: Path) -> tuple[bool | None, str | None]:
    """(le volume garde-t-il les ACL ?, système de fichiers) pour `path` ; (None, None) si inconnu / (does the volume
    keep ACLs?, file system) for `path`; (None, None) when unknown."""
    if sys.platform != "win32":
        return None, None
    root = ctypes.create_unicode_buffer(1024)
    if not _k32.GetVolumePathNameW(str(path), root, 1024):
        return None, None
    flags = wintypes.DWORD(0)
    fs_name = ctypes.create_unicode_buffer(64)
    if not _k32.GetVolumeInformationW(root.value, None, 0, None, None, ctypes.byref(flags), fs_name, 64):
        return None, None
    return bool(flags.value & FILE_PERSISTENT_ACLS), (fs_name.value or None)


def _check_storage(root: Path) -> dict:
    """Une fois par dossier et par processus : le volume garde-t-il les droits d'accès ? Journalisé s'il ne les garde
    pas / once per folder and process: does the volume keep access rights? Logged when it does not."""
    key = os.path.normcase(str(root))
    with _storage_lock:
        known = _storage.get(key)
    if known is not None:
        return known
    try:
        acl, fs_name = volume_info(root)
    except OSError:
        acl, fs_name = None, None
    info = {"acl": acl, "filesystem": fs_name}
    with _storage_lock:
        first = key not in _storage
        _storage.setdefault(key, info)
    if first and acl is False:
        log.warning("le support du dossier des données ne garde pas les droits d’accès (%s), mode portable=%s / the "
                    "data folder's drive keeps no access rights", fs_name or "?", is_portable())
    return info


def storage_status() -> dict:
    """Status.storage : `acl` (le support du dossier des données garde les droits d'accès de Windows : True ; FAT ou
    exFAT : False ; inconnu : None), `filesystem` (NTFS, exFAT…), `warning` ({code, fr, en} quand `acl` est False,
    sinon None). Status.storage: whether the data folder's drive keeps Windows access rights, its file system, and a
    bilingual warning when it does not."""
    info = _check_storage(data_dir())
    return {"acl": info["acl"], "filesystem": info["filesystem"],
            "warning": dict(NO_ACL_WARNING) if info["acl"] is False else None}


def models_dir() -> Path:
    """Dossier où le modèle est téléchargé ou importé, créé au besoin (contrat C12) : en mode portable (sans
    GARDIEN_HOME), `models` à côté de GardienRGPD.exe, hors du dossier des données protégé (`donnees`), avec les
    droits ordinaires du support ; sinon `models` dans le dossier des données (GARDIEN_HOME compris). Ce dossier ne
    suffit pas à ouvrir la clé depuis un autre compte Windows : sur une clé NTFS, `donnees` est protégé pour le compte
    qui l'a créé et un autre compte est arrêté au démarrage (`data_dir_denied`), sauf s'il copie l'application sans
    `donnees` ; `models` vient alors avec la copie et le modèle n'est pas téléchargé une deuxième fois. Sans
    `portable.txt`, `models` à côté de l'exécutable reste trouvé (`model_search_dirs`).
    Where the model is downloaded or imported, created when needed (C12): in portable mode (without GARDIEN_HOME),
    `models` next to GardienRGPD.exe, outside the protected data folder (`donnees`), with the drive's ordinary rights;
    otherwise `models` in the data folder (GARDIEN_HOME included). This folder alone does not open the key to another
    Windows account: on an NTFS key `donnees` is protected for the account that created it and another account is
    stopped at start (`data_dir_denied`), unless it copies the application without `donnees`; `models` then comes
    along with the copy and the model is not downloaded a second time. Without `portable.txt`, `models` next to the
    executable is still found (`model_search_dirs`)."""
    d = exe_dir() / "models" if portable_data() else data_dir() / "models"
    d.mkdir(parents=True, exist_ok=True)
    return d


def models_target() -> Path:
    """Le dossier de `models_dir()`, sans rien créer ni vérifier (état pour l'interface, contrat C16) / the
    `models_dir()` folder, creating and checking nothing (status for the UI, C16)."""
    return exe_dir() / "models" if portable_data() else _data_root() / "models"


def model_search_dirs() -> list[Path]:
    """Où chercher un modèle déjà présent, sans rien créer : le dossier de `models_dir()`, puis `models` à côté de
    l'exécutable (édition hors ligne), puis `models` du dossier des données (en mode portable, un modèle déjà rangé
    dans `donnees\\models` reste trouvé). Where to look for a model already there, creating nothing: the
    `models_dir()` folder, then `models` next to the executable (offline edition), then the data folder's `models`
    (in portable mode, a model already in `donnees\\models` is still found)."""
    dirs = [models_target(), exe_dir() / "models", _data_root() / "models"]
    out: list[Path] = []
    for d in dirs:
        if d not in out:
            out.append(d)
    return out


def llama_dir() -> Path:
    """Dossier de llama-server.exe (fork d'OVHai) / folder of llama-server.exe (OVHai fork)."""
    env = os.environ.get("GARDIEN_LLAMA_DIR")
    return Path(env) if env else bundle_dir() / "runtime" / "llama"


def web_dir() -> Path:
    """Interface construite (Vite) / built UI."""
    return Path(__file__).resolve().parent / "web"


@dataclass(frozen=True)
class ModelFile:
    key: str
    file: str
    size: int
    sha256: str
    quant: str
    label_fr: str
    label_en: str

    @property
    def url(self) -> str:
        return f"https://huggingface.co/{OLALA_GGUF_REPO}/resolve/{OLALA_GGUF_REVISION}/{self.file}"


# Olala 1.0 mini (OVHcloud / OVHai LLM, Apache 2.0, 19 novembre 2026) : 7 milliards de paramètres, 1 milliard actif.
# Le plus petit modèle Olala ; fichiers GGUF épinglés sur une révision et vérifiés par SHA-256.
# Olala 1.0 mini: 7B parameters, 1B active. The smallest Olala model; GGUF files pinned to a revision, SHA-256 checked.
OLALA_GGUF_REPO = "OVHaiLLM/Olala-v1.0-mini-7A1B-GGUF"
OLALA_GGUF_REVISION = "f0bade9a063e59c30c6418b1f1e38700a93fc6c9"
OLALA_MODEL_NAME = "Olala-v1.0-mini-7A1B"
OLALA_LICENSE = "Apache-2.0"

MODELS: dict[str, ModelFile] = {
    m.key: m
    for m in (
        ModelFile("olala-mini-q5", "Olala-v1.0-mini-7A1B-q5_k_m.gguf", 5_990_551_040,
                  "ed353d2632c406be9ca2022b35e4c13049d6f8f7390b1c1bb61d6a7d6b971860", "Q5_K_M",
                  "Olala mini, 5 bits (6,0 Go) — recommandé", "Olala mini, 5-bit (6.0 GB) — recommended"),
        ModelFile("olala-mini-q6", "Olala-v1.0-mini-7A1B-q6_k.gguf", 6_306_979_040,
                  "58a2b658158290687a431705c3c256c1331580ad4e8e99db55d03a8131d223c8", "Q6_K",
                  "Olala mini, 6 bits (6,3 Go)", "Olala mini, 6-bit (6.3 GB)"),
        ModelFile("olala-mini-q8", "Olala-v1.0-mini-7A1B-q8_0-safe2.gguf", 6_876_038_592,
                  "0bb4560fa6800b41d16a15507ad1843ca17c0849ce0cc989bca337dcf55136d7", "Q8_0-safe2",
                  "Olala mini, 8 bits (6,9 Go) — qualité maximale", "Olala mini, 8-bit (6.9 GB) — best quality"),
    )
}
DEFAULT_MODEL = "olala-mini-q5"

# Moteur llama.cpp : fork d'OVHai épinglé (voir tools/build_llama.ps1) / pinned OVHai fork.
LLAMA_FORK = "https://github.com/OVHai-LLM/llama.cpp"
LLAMA_FORK_COMMIT = "55c22dca0c987f247c21b427c3b3a09e1a28187f"
