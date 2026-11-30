"""Fichiers du modèle : téléchargement parallèle reprenable, vérification, import / model files."""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import random
import re
import shutil
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from gardien import config, netguard
from gardien.config import ModelFile
from gardien.llm import models as models_mod
from gardien.llm.models import ModelError, ModelManager

PAYLOAD = random.Random(1234).randbytes(3 * 2**20 + 12345)  # 3 Mio et des poussières, pseudo-aléatoire
SHA = hashlib.sha256(PAYLOAD).hexdigest()


@pytest.fixture(autouse=True)
def _home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GARDIEN_HOME", str(tmp_path / "home"))


class RangeServer:
    """Serveur local imitant Hugging Face : redirection 302 puis plages / local server mimicking HF."""

    def __init__(self, payload: bytes, *, ranges: bool = True, delay: float = 0.0, status: int = 200,
                 drop_first_plain: bool = False) -> None:
        self.payload, self.ranges, self.delay, self.status = payload, ranges, delay, status
        self.drop_first_plain = drop_first_plain  # coupe la 1re requête sans Range à mi-parcours / cut it half-way
        self.served = 0
        self.requests: list[str | None] = []
        self.lock = threading.Lock()
        srv = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a: object) -> None:
                pass

            def do_GET(self) -> None:
                if self.path.startswith("/resolve/"):
                    self.send_response(302)
                    self.send_header("Location", "/cdn/blob")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if srv.status != 200:
                    self.send_response(srv.status)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                rng = self.headers.get("Range")
                with srv.lock:
                    srv.requests.append(rng)
                data, start = srv.payload, 0
                m = re.fullmatch(r"bytes=(\d+)-(\d*)", rng or "")
                if srv.ranges and m:
                    start = int(m.group(1))
                    end = int(m.group(2)) if m.group(2) else len(data) - 1
                    body = data[start:end + 1]
                    self.send_response(206)
                    self.send_header("Content-Range", f"bytes {start}-{start + len(body) - 1}/{len(data)}")
                else:
                    body = data
                    self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                cut = False
                if rng is None and srv.drop_first_plain:
                    with srv.lock:
                        cut, srv.drop_first_plain = True, False
                if cut:  # connexion coupée après la moitié du corps / connection dropped after half the body
                    with contextlib.suppress(ConnectionError, OSError):
                        self.wfile.write(body[:len(body) // 2])
                        self.wfile.flush()
                    self.close_connection = True
                    return
                try:
                    for i in range(0, len(body), 65536):
                        if srv.delay:
                            time.sleep(srv.delay)
                        chunk = body[i:i + 65536]
                        self.wfile.write(chunk)
                        with srv.lock:
                            srv.served += len(chunk)
                except (ConnectionError, OSError):
                    pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.httpd.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/resolve/main/fake.gguf"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


def _model(sha: str = SHA, size: int = len(PAYLOAD)) -> ModelFile:
    return ModelFile("test-model", "fake-model.gguf", size, sha, "Q5_K_M", "Modèle de test", "Test model")


def _manager(tmp_path: Path, server: RangeServer | None, model: ModelFile | None = None, **kw: object) -> ModelManager:
    target = tmp_path / "models"
    return ModelManager(catalogue={"test-model": model or _model()}, search_dirs=[target], target_dir=target,
                        url_for=(lambda m: server.url) if server else None, segment_size=256 * 1024, **kw)


def test_parallel_download_verifies_and_renames(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    reasons: list[str] = []
    real_allow = netguard.allow_network

    def spy(reason: str):  # gestionnaire de contexte / context manager
        reasons.append(reason)
        return real_allow(reason)

    monkeypatch.setattr(models_mod.netguard, "allow_network", spy)
    netguard.install()
    srv = RangeServer(PAYLOAD)
    try:
        mm = _manager(tmp_path, srv)
        mm.start_download("test-model")
        st = mm.wait(30)
    finally:
        srv.close()
    assert st["state"] == "done", st
    final = tmp_path / "models" / "fake-model.gguf"
    assert final.read_bytes() == PAYLOAD
    assert not (tmp_path / "models" / "fake-model.gguf.part").exists()
    assert not (tmp_path / "models" / "fake-model.gguf.part.json").exists()
    assert len(reasons) == 4 and set(reasons) == {"téléchargement du modèle Olala"}  # 4 connexions, un motif
    assert all(r and r.startswith("bytes=") for r in srv.requests)
    assert srv.served == len(PAYLOAD)
    # Résultat mémorisé : pas de nouveau calcul d'empreinte / remembered: no re-hash.
    assert mm.status()["installed"] == [{"key": "test-model", "file": "fake-model.gguf", "path": str(final),
                                         "size": len(PAYLOAD), "verified": True}]
    assert mm.installed_path("test-model", verify=True) == final


def test_cancel_then_resume_does_not_refetch(tmp_path: Path) -> None:
    srv = RangeServer(PAYLOAD, delay=0.1)
    try:
        mm = _manager(tmp_path, srv)
        mm.start_download("test-model")
        deadline = time.monotonic() + 20
        while mm.download_status()["received"] < 512 * 1024 and time.monotonic() < deadline:
            time.sleep(0.05)
        mm.cancel_download()
        st = mm.wait(30)
        assert st["state"] == "cancelled", st
        meta = json.loads((tmp_path / "models" / "fake-model.gguf.part.json").read_text(encoding="utf-8"))
        assert (tmp_path / "models" / "fake-model.gguf.part").stat().st_size == len(PAYLOAD)
        assert 0 < sum(meta["done"]) < len(PAYLOAD)
        first = srv.served
        srv.delay = 0.0
        mm.start_download("test-model")
        st = mm.wait(30)
    finally:
        srv.close()
    assert st["state"] == "done", st
    assert (tmp_path / "models" / "fake-model.gguf").read_bytes() == PAYLOAD
    assert srv.served - first <= len(PAYLOAD) - sum(meta["done"]) + 4 * 65536  # seul le reste est relu


def test_checksum_mismatch_discards_the_partial_file(tmp_path: Path) -> None:
    srv = RangeServer(PAYLOAD)
    try:
        mm = _manager(tmp_path, srv, _model(sha="0" * 64))
        mm.start_download("test-model")
        st = mm.wait(30)
    finally:
        srv.close()
    assert st["state"] == "error" and st["error"]["code"] == "checksum_mismatch"
    assert st["error"]["fr"] and st["error"]["en"]
    assert not list((tmp_path / "models").glob("fake-model.gguf*.part*"))
    assert not (tmp_path / "models" / "fake-model.gguf").exists()


def test_server_without_range_falls_back_to_one_connection(tmp_path: Path) -> None:
    srv = RangeServer(PAYLOAD, ranges=False)
    try:
        mm = _manager(tmp_path, srv)
        mm.start_download("test-model")
        st = mm.wait(30)
    finally:
        srv.close()
    assert st["state"] == "done", st
    assert (tmp_path / "models" / "fake-model.gguf").read_bytes() == PAYLOAD


def test_server_without_range_survives_a_dropped_connection(tmp_path: Path) -> None:
    # CORE-13 : sans Range, une reprise repart de l'octet 0 ; avant, elle écrivait la réponse à la position déjà
    # reçue (fichier abîmé, empreinte fausse, tout effacé). Without Range a retry restarts from byte 0.
    srv = RangeServer(PAYLOAD, ranges=False, drop_first_plain=True)
    try:
        mm = _manager(tmp_path, srv)
        mm.start_download("test-model")
        st = mm.wait(60)
    finally:
        srv.close()
    assert st["state"] == "done", st
    assert (tmp_path / "models" / "fake-model.gguf").read_bytes() == PAYLOAD
    assert srv.requests.count(None) == 2  # la requête coupée puis la reprise / the cut request, then the retry


def test_http_error_is_reported(tmp_path: Path) -> None:
    srv = RangeServer(PAYLOAD, status=404)
    try:
        mm = _manager(tmp_path, srv)
        mm.start_download("test-model")
        st = mm.wait(30)
    finally:
        srv.close()
    assert st["state"] == "error" and st["error"]["code"] == "http_error"


def test_download_is_refused_when_disk_is_full(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(models_mod.shutil, "disk_usage", lambda p: shutil._ntuple_diskusage(10, 0, 10))
    mm = _manager(tmp_path, None)
    mm.start_download("test-model")
    st = mm.wait(10)
    assert st["state"] == "error" and st["error"]["code"] == "disk_full"


def test_import_copies_and_verifies(tmp_path: Path) -> None:
    src = tmp_path / "usb" / "fake-model.gguf"
    src.parent.mkdir()
    src.write_bytes(PAYLOAD)
    mm = _manager(tmp_path, None)
    result = mm.import_file(src)
    dest = tmp_path / "models" / "fake-model.gguf"
    assert result == {"key": "test-model", "file": "fake-model.gguf", "path": str(dest), "size": len(PAYLOAD),
                      "sha256": SHA, "verified": True}
    assert dest.read_bytes() == PAYLOAD and src.exists()
    assert mm.download_status()["state"] == "done"


def test_import_move_and_rejections(tmp_path: Path) -> None:
    mm = _manager(tmp_path, None)
    src = tmp_path / "dl" / "renamed.gguf"
    src.parent.mkdir()
    src.write_bytes(PAYLOAD)
    assert mm.import_file(src, copy=False)["verified"] is True
    assert not src.exists() and (tmp_path / "models" / "fake-model.gguf").is_file()
    other = tmp_path / "dl" / "other.gguf"
    other.write_bytes(b"x" * 100)
    with pytest.raises(ModelError) as e:
        mm.import_file(other)
    assert e.value.code == "unknown_model"
    corrupt = tmp_path / "dl" / "corrupt.gguf"
    corrupt.write_bytes(bytes(len(PAYLOAD)))
    with pytest.raises(ModelError) as e:
        _manager(tmp_path / "b", None).import_file(corrupt)
    assert e.value.code == "checksum_mismatch"
    with pytest.raises(ModelError) as e:
        mm.import_file(tmp_path / "absent.gguf")
    assert e.value.code == "not_found"


def test_verification_cache_is_keyed_by_size_and_mtime(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "models"
    target.mkdir()
    f = target / "fake-model.gguf"
    f.write_bytes(PAYLOAD)
    mm = _manager(tmp_path, None)
    calls: list[Path] = []
    real = models_mod.sha256_file

    def counting(path: Path, **kw: object) -> str:
        calls.append(path)
        return real(path, **kw)  # type: ignore[arg-type]

    monkeypatch.setattr(models_mod, "sha256_file", counting)
    assert mm.installed_path("test-model") == f  # bonne taille, pas encore vérifié / right size, not verified yet
    assert mm.ensure_verified("test-model") == f and len(calls) == 1
    assert mm.ensure_verified("test-model") == f and len(calls) == 1  # cache
    st = f.stat()
    os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
    assert mm.ensure_verified("test-model") == f and len(calls) == 2  # fichier modifié : revérifié / re-checked
    f.write_bytes(bytes(len(PAYLOAD)))  # même taille, contenu abîmé / same size, damaged
    assert mm.ensure_verified("test-model") is None
    assert mm.installed_path("test-model") is None  # rejet mémorisé / rejection remembered
    assert mm.status()["installed"][0]["verified"] is False


def _verified_events(sub, count: int, timeout: float = 20) -> list[dict]:
    out: list[dict] = []
    deadline = time.monotonic() + timeout
    while len(out) < count and time.monotonic() < deadline:
        event = sub.get(timeout=0.2)
        if event is not None and event["type"] == "models.verified":
            out.append(event)
    return out


def test_background_verification_publishes_models_verified(tmp_path: Path) -> None:
    """C7 / UX-22 : à la fin de la vérification en arrière-plan d'un modèle installé (verified : None → True ou
    False), l'événement `models.verified` {key, verified} part sur le bus ; l'interface relit alors l'état.
    When the background check ends, `models.verified` {key, verified} is published so the UI refreshes."""
    from gardien.events import EventBus

    bus = EventBus()
    sub = bus.subscribe()
    target = tmp_path / "models"
    target.mkdir()
    (target / "fake-model.gguf").write_bytes(PAYLOAD)
    mm = _manager(tmp_path, None, bus=bus)
    assert mm.status()["installed"][0]["verified"] is None  # vérification lancée / check started
    assert _verified_events(sub, 1) == [{"type": "models.verified", "key": "test-model", "verified": True}]
    assert mm.status()["installed"][0]["verified"] is True  # mémorisé : plus d'événement / cached: no new event
    assert _verified_events(sub, 1, timeout=0.5) == []
    # Fichier abîmé de la bonne taille : verified passe à False / damaged file of the right size: False.
    other = tmp_path / "b"
    (other / "models").mkdir(parents=True)
    (other / "models" / "fake-model.gguf").write_bytes(bytes(len(PAYLOAD)))
    mm2 = _manager(other, None, bus=bus)
    mm2.status()
    assert _verified_events(sub, 1) == [{"type": "models.verified", "key": "test-model", "verified": False}]
    assert mm2.status()["installed"][0]["verified"] is False
    sub.close()


def _wait_background(mm: ModelManager, timeout: float = 20) -> None:
    deadline = time.monotonic() + timeout
    while mm._background and time.monotonic() < deadline:
        time.sleep(0.02)
    assert not mm._background


def test_a_replaced_model_is_checked_again_in_the_background(tmp_path: Path) -> None:
    """Revue (P2) : la clé de la vérification en arrière-plan est rendue à la fin ; un fichier remplacé (même taille,
    nouvelle date) est revérifié et `models.verified` repart / the background key is released at the end: a replaced
    file (same size, new mtime) is checked again and `models.verified` is published again."""
    from gardien.events import EventBus

    bus = EventBus()
    sub = bus.subscribe()
    target = tmp_path / "models"
    target.mkdir()
    f = target / "fake-model.gguf"
    f.write_bytes(PAYLOAD)
    mm = _manager(tmp_path, None, bus=bus)
    assert mm.status()["installed"][0]["verified"] is None
    assert _verified_events(sub, 1) == [{"type": "models.verified", "key": "test-model", "verified": True}]
    _wait_background(mm)
    st = f.stat()
    f.write_bytes(bytes(len(PAYLOAD)))  # même taille, contenu abîmé / same size, damaged content
    os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
    assert mm.status()["installed"][0]["verified"] is None  # nouvelle date : verdict inconnu / new mtime: unknown
    assert _verified_events(sub, 1) == [{"type": "models.verified", "key": "test-model", "verified": False}]
    assert mm.status()["installed"][0]["verified"] is False
    sub.close()


def test_a_failed_background_check_is_tried_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Une première vérification en échec (OSError : fichier verrouillé…) ne laisse pas verified à None pour de bon :
    elle est relancée une fois le délai passé / a first check that failed (OSError: locked file…) does not leave
    verified at None for good: it is started again once the delay has passed."""
    from gardien.events import EventBus

    bus = EventBus()
    sub = bus.subscribe()
    target = tmp_path / "models"
    target.mkdir()
    (target / "fake-model.gguf").write_bytes(PAYLOAD)
    mm = _manager(tmp_path, None, bus=bus)
    now = [1000.0]
    monkeypatch.setattr(models_mod, "_clock", lambda: now[0])
    real = models_mod.sha256_file
    calls: list[Path] = []

    def flaky(path: Path, **kw: object) -> str:
        calls.append(path)
        if len(calls) == 1:
            raise PermissionError(13, "verrouillé (simulé) / locked (simulated)")
        return real(path, **kw)  # type: ignore[arg-type]

    monkeypatch.setattr(models_mod, "sha256_file", flaky)
    assert mm.status()["installed"][0]["verified"] is None
    _wait_background(mm)
    assert _verified_events(sub, 1, timeout=0.3) == [] and len(calls) == 1  # échec : aucun verdict / no verdict
    now[0] += models_mod.VERIFY_RETRY_S  # délai passé / delay passed
    assert mm.status()["installed"][0]["verified"] is None  # vérification relancée / check started again
    assert _verified_events(sub, 1) == [{"type": "models.verified", "key": "test-model", "verified": True}]
    assert len(calls) == 2 and mm.status()["installed"][0]["verified"] is True
    sub.close()


class _Records(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(record.getMessage())


def test_a_failed_background_check_is_not_retried_at_every_status(tmp_path: Path,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    """Revue (P9) : après un échec (OSError), le même fichier n'est revérifié qu'une fois sa taille ou sa date changée,
    ou le délai passé ; une ligne de journal par épisode d'échec / after a failure (OSError), the same file is checked
    again only once its size or mtime changed or the delay passed; one log line per failure episode."""
    target = tmp_path / "models"
    target.mkdir()
    f = target / "fake-model.gguf"
    f.write_bytes(PAYLOAD)
    mm = _manager(tmp_path, None)
    model = mm.model("test-model")
    now = [1000.0]
    monkeypatch.setattr(models_mod, "_clock", lambda: now[0])
    hashed: list[Path] = []

    def locked(path: Path, **_kw: object) -> str:
        hashed.append(path)
        raise PermissionError(13, "verrouillé (simulé) / locked (simulated)")

    monkeypatch.setattr(models_mod, "sha256_file", locked)
    checks: list[Path] = []
    real_verify = mm.verify_path

    def counting_verify(path: Path, m: ModelFile) -> bool:
        checks.append(path)
        return real_verify(path, m)

    monkeypatch.setattr(mm, "verify_path", counting_verify)
    records = _Records()
    logger = logging.getLogger("gardien.llm.models")
    old_level = logger.level
    logger.addHandler(records)
    logger.setLevel(logging.DEBUG)

    def failures() -> int:
        return sum("background verify failed" in line for line in records.lines)

    def two_statuses() -> None:
        for _ in range(2):
            assert mm.status()["installed"][0]["verified"] is None
            _wait_background(mm)

    try:
        two_statuses()  # deux états de suite : une seule vérification / two statuses in a row: one check
        assert len(checks) == 1 and len(hashed) == 1 and failures() == 1
        now[0] += models_mod.VERIFY_RETRY_S - 1  # pas encore / not yet
        two_statuses()
        assert len(checks) == 1
        now[0] += 1  # délai passé : une de plus, même épisode / delay passed: one more, same episode
        two_statuses()
        assert len(checks) == 2 and failures() == 1
        st = f.stat()  # date changée : une de plus, nouvel épisode / mtime changed: one more, new episode
        os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
        two_statuses()
        assert len(checks) == 3 and failures() == 2
        mm._verify_in_background(f, model)  # rien de changé : pas de vérification / nothing changed: no check
        _wait_background(mm)
        assert len(checks) == 3
        st = f.stat()  # taille changée (même date) : une de plus / size changed (same mtime): one more
        f.write_bytes(PAYLOAD[:-1])
        os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns))
        mm._verify_in_background(f, model)
        _wait_background(mm)
        assert len(checks) == 4 and len(hashed) == 3  # taille fausse : verdict sans empreinte / wrong size: no hash
        assert mm.status()["installed"][0]["verified"] is False
    finally:
        logger.removeHandler(records)
        logger.setLevel(old_level)


def test_status_dir_is_where_a_download_or_an_import_goes(tmp_path: Path) -> None:
    """Contrat C16 : `dir` de l'état, le dossier cible du gestionnaire s'il est donné, sinon `config.models_dir()` ;
    l'état ne le crée pas / the status's `dir`: the manager's target folder if given, else `config.models_dir()`; the
    status does not create it."""
    target = tmp_path / "ailleurs" / "modeles"
    st = ModelManager(search_dirs=[tmp_path / "none"], target_dir=target).status()
    assert st["dir"] == str(target) and not target.exists()
    st = ModelManager(search_dirs=[tmp_path / "none"]).status()  # GARDIEN_HOME (fixture) : son dossier models
    assert st["dir"] == str(tmp_path / "home" / "models") == str(config.models_dir())


def test_status_creates_no_models_folder_when_the_model_is_elsewhere(tmp_path: Path,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    """Revue (P14) : modèle trouvé dans un autre dossier de recherche (portable : `donnees\\models`). L'état et la
    recherche du modèle ne créent pas le dossier cible (un cache absent se lit vide) ; écrire un verdict, importer ou
    télécharger le créent. Model found in another search folder: status and lookup create no target folder (a missing
    cache reads as empty); writing a verdict, an import or a download create it."""
    other = tmp_path / "donnees" / "models"
    other.mkdir(parents=True)
    found = other / "fake-model.gguf"
    found.write_bytes(PAYLOAD)
    target = tmp_path / "application" / "models"
    mm = ModelManager(catalogue={"test-model": _model()}, search_dirs=[target, other], target_dir=target)
    started: list[Path] = []
    monkeypatch.setattr(mm, "_verify_in_background", lambda path, _model: started.append(path))
    st = mm.status()
    assert st["installed"][0]["path"] == str(found) and st["installed"][0]["verified"] is None
    assert started == [found] and st["dir"] == str(target)
    assert mm.installed_path("test-model") == found and mm._read_cache() == {}
    assert not target.exists() and not target.parent.exists()  # rien de créé / nothing created
    assert mm.ensure_verified("test-model") == found  # le verdict s'écrit dans le dossier cible / verdict written
    assert (target / models_mod._VERIFY_CACHE).is_file()
    cible = tmp_path / "cible"
    ModelManager(catalogue={"test-model": _model()}, search_dirs=[cible], target_dir=cible).import_file(found)
    assert (cible / "fake-model.gguf").is_file()  # l'import crée son dossier / the import creates its folder


def test_an_unwritable_cache_never_rehashes_at_every_status(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Le verdict est aussi gardé en mémoire : un `.verified.json` impossible à écrire ne fait pas relire le fichier à
    chaque état / the verdict is also kept in memory: an unwritable cache never re-reads the file at every status."""
    from gardien.events import EventBus

    bus = EventBus()
    sub = bus.subscribe()
    target = tmp_path / "models"
    target.mkdir()
    (target / "fake-model.gguf").write_bytes(PAYLOAD)
    mm = _manager(tmp_path, None, bus=bus)
    calls: list[Path] = []
    real = models_mod.sha256_file

    def counting(path: Path, **kw: object) -> str:
        calls.append(path)
        return real(path, **kw)  # type: ignore[arg-type]

    def unwritable(_path: Path, _data: object) -> None:
        raise PermissionError(13, "lecture seule (simulé) / read-only (simulated)")

    monkeypatch.setattr(models_mod, "sha256_file", counting)
    monkeypatch.setattr(models_mod, "_atomic_write_json", unwritable)
    mm.status()
    assert _verified_events(sub, 1) == [{"type": "models.verified", "key": "test-model", "verified": True}]
    _wait_background(mm)
    for _ in range(3):
        assert mm.status()["installed"][0]["verified"] is True
    _wait_background(mm)
    assert len(calls) == 1 and not (target / ".verified.json").exists()
    sub.close()


def test_status_shape_and_catalogue(tmp_path: Path) -> None:
    st = ModelManager(search_dirs=[tmp_path / "none"], target_dir=tmp_path / "models").status()
    assert st["installed"] == [] and st["selected"] == config.DEFAULT_MODEL
    assert {m["key"] for m in st["catalogue"]} == set(config.MODELS)
    assert set(st["download"]) == {"state", "key", "kind", "received", "total", "speed_bps", "eta_s", "error"}
    assert st["download"]["state"] == "idle"
    with pytest.raises(ModelError):
        ModelManager().start_download("inconnu")


def test_models_manager_is_a_lazy_singleton() -> None:
    assert models_mod.MODELS_MANAGER is models_mod.MODELS_MANAGER
