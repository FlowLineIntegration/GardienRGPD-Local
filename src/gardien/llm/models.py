"""Fichiers du modèle Olala : état, téléchargement, import / Olala model files: status, download, import.

Le modèle (6 à 7 Go) n'est jamais livré avec le code : l'utilisateur le télécharge une fois, à sa demande, depuis
Hugging Face (dépôt et révision épinglés dans `config`), ou importe un fichier qu'il possède déjà (clé USB). C'est
la seule connexion réseau de l'application, ouverte par `netguard.allow_network(...)` dans les seuls fils du
téléchargement. Chaque fichier est vérifié (taille + SHA-256 du catalogue) ; le résultat est mémorisé, indexé par
taille et date de modification, pour ne pas relire 6 Go à chaque démarrage.

The model (6 to 7 GB) never ships with the code: the user downloads it once, on request, from Hugging Face (repo and
revision pinned in `config`), or imports a file they already have (USB key). This is the application's only network
connection, opened by `netguard.allow_network(...)` in the download threads only. Every file is checked (size +
catalogue SHA-256); the result is remembered, keyed by size and modification time, so 6 GB are not re-read at every
start.

Téléchargement : 4 connexions HTTP parallèles par plages (`Range`), segments de 64 Mio distribués dans l'ordre (le
fichier se remplit d'avant en arrière, sans écriture de zéros inutile sous NTFS), reprise après coupure ou annulation
(`.part` + `.part.json`), vitesse et temps restant, contrôle SHA-256, renommage atomique.
Download: 4 parallel HTTP Range connections, 64 MiB segments handed out in order, resumable (`.part` +
`.part.json`), speed and ETA, SHA-256 check, atomic rename.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import math
import os
import shutil
import ssl
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx

from gardien import __version__, config, netguard
from gardien.config import ModelFile

log = logging.getLogger("gardien.llm.models")

NETWORK_REASON = "téléchargement du modèle Olala"
CONNECTIONS = 4
SEGMENT_SIZE = 64 * 2**20
_IO_CHUNK = 2**20
_HASH_CHUNK = 8 * 2**20
_DISK_MARGIN = 256 * 2**20
_VERIFY_CACHE = ".verified.json"
_USER_AGENT = f"GardienRGPD/{__version__}"  # aucune donnée personnelle / no personal data
_RETRIES = 6
# Après une vérification en arrière-plan en échec (OSError : fichier verrouillé, accès refusé), le même fichier n'est
# revérifié qu'une fois sa taille ou sa date changée, ou ce délai passé. After a background check failed (OSError:
# locked file, access denied), the same file is checked again only once its size or mtime changed or this delay passed.
VERIFY_RETRY_S = 60.0
_clock = time.monotonic  # remplacé par les tests / replaced by tests

MESSAGES: dict[str, tuple[str, str]] = {
    "unknown_model": ("Ce fichier ne correspond à aucun modèle Olala connu (taille différente).",
                      "This file matches no known Olala model (different size)."),
    "not_found": ("Fichier introuvable.", "File not found."),
    "checksum_mismatch": ("Le fichier est abîmé ou incomplet (empreinte SHA-256 différente).",
                          "The file is damaged or incomplete (SHA-256 mismatch)."),
    "disk_full": ("Espace disque insuffisant pour le modèle.", "Not enough disk space for the model."),
    "network_error": ("Le téléchargement a échoué (réseau). Vous pourrez le reprendre plus tard.",
                      "The download failed (network). You can resume it later."),
    "http_error": ("Le serveur de téléchargement a refusé la demande.", "The download server refused the request."),
    "busy": ("Un téléchargement ou un import est déjà en cours.", "A download or an import is already running."),
    "io_error": ("Écriture du fichier impossible.", "Could not write the file."),
}


class ModelError(RuntimeError):
    """Erreur avec code et message bilingue / error with a code and a bilingual message."""

    def __init__(self, code: str) -> None:
        fr, en = MESSAGES.get(code, ("Erreur inattendue.", "Unexpected error."))
        super().__init__(f"{fr} / {en}")
        self.code, self.fr, self.en = code, fr, en

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "fr": self.fr, "en": self.en}


def _error_dict(code: str) -> dict[str, str]:
    return ModelError(code).as_dict()


def _publish(kind: str, **data: Any) -> None:
    """Événement sur le bus de l'application s'il existe / event on the app bus if it exists."""
    try:
        from gardien.events import BUS  # module du cœur, écrit en parallèle / core module
    except Exception:  # bus absent (tests, outils) / no bus
        return
    try:
        BUS.publish(kind, **data)
    except Exception:  # un abonné défaillant n'arrête pas le téléchargement / a failing subscriber
        log.debug("event publish failed: %s", kind)


def selected_key() -> str:
    """Modèle choisi dans les réglages, sinon celui par défaut / model chosen in settings, else the default."""
    key = config.DEFAULT_MODEL
    try:
        from gardien.settings import load_settings  # module du cœur / core module

        key = str(getattr(load_settings(), "model_key", key) or key)
    except Exception:  # réglages absents ou illisibles / settings missing or unreadable
        pass
    return key if key in config.MODELS else config.DEFAULT_MODEL


def sha256_file(path: Path, *, progress: Callable[[int], None] | None = None,
                cancel: threading.Event | None = None) -> str:
    """Empreinte SHA-256 d'un fichier, lue par blocs de 8 Mio / SHA-256 of a file, read in 8 MiB blocks."""
    h = hashlib.sha256()
    done = 0
    with open(path, "rb", buffering=0) as f:
        while True:
            if cancel is not None and cancel.is_set():
                raise InterruptedError("cancelled")
            block = f.read(_HASH_CHUNK)
            if not block:
                break
            h.update(block)
            done += len(block)
            if progress is not None:
                progress(done)
    return h.hexdigest()


_ssl_lock = threading.Lock()
_ssl_ctx: ssl.SSLContext | None = None


def _ssl_context() -> ssl.SSLContext:
    """Magasin de certificats de Windows + certifi, chargé une fois / Windows store + certifi, loaded once.

    Le magasin du système accepte un proxy d'entreprise à racine maison ; certifi couvre un Windows dont le magasin
    n'est pas à jour. The system store accepts a corporate proxy root; certifi covers an outdated Windows store.
    """
    global _ssl_ctx
    with _ssl_lock:
        if _ssl_ctx is None:
            ctx = ssl.create_default_context()
            with contextlib.suppress(ImportError, OSError, ssl.SSLError):
                import certifi

                ctx.load_verify_locations(certifi.where())
            _ssl_ctx = ctx
        return _ssl_ctx


def _norm(path: Path) -> str:
    return os.path.normcase(str(path.resolve()))


def _atomic_write_json(path: Path, data: object) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


@contextlib.contextmanager
def _file_lock(path: Path) -> Iterator[bool]:
    """Verrou inter-processus non bloquant (libéré à la mort du processus) / non-blocking cross-process lock."""
    fh = open(path, "a+b")  # noqa: SIM115 - fermé dans finally / closed in finally
    locked = False
    try:
        if os.name == "nt":
            import msvcrt

            try:
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                locked = True
            except OSError:
                locked = False
        else:  # pragma: no cover - développement hors Windows
            import fcntl

            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked = True
            except OSError:
                locked = False
        yield locked
    finally:
        if locked and os.name == "nt":
            import msvcrt

            with contextlib.suppress(OSError):
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        fh.close()


class _NoRange(Exception):
    """Le serveur ignore l'en-tête Range / the server ignores the Range header."""


class _Job:
    """État partagé d'un téléchargement par segments / shared state of a segmented download."""

    def __init__(self, model: ModelFile, url: str, part: Path, segment: int, done: list[int] | None) -> None:
        self.model, self.url, self.part, self.segment = model, url, part, segment
        self.n = max(1, math.ceil(model.size / segment))
        self.done = done if done is not None and len(done) == self.n else [0] * self.n
        self.lock = threading.Lock()
        self.next = 0
        self.stop = threading.Event()  # annulation ou échec / cancel or failure
        self.failure: ModelError | None = None
        self.no_range = False

    def bounds(self, i: int) -> tuple[int, int]:
        start = i * self.segment
        return start, min(start + self.segment, self.model.size)

    def take(self) -> int | None:
        with self.lock:
            while self.next < self.n:
                i = self.next
                self.next += 1
                s, e = self.bounds(i)
                if self.done[i] < e - s:
                    return i
            return None

    def received(self) -> int:
        with self.lock:
            return sum(self.done)

    def fail(self, err: ModelError) -> None:
        with self.lock:
            if self.failure is None:
                self.failure = err
        self.stop.set()


class ModelManager:
    """Catalogue, fichiers présents, téléchargement et import / catalogue, present files, download and import."""

    def __init__(self, *, catalogue: dict[str, ModelFile] | None = None, search_dirs: list[Path] | None = None,
                 target_dir: Path | None = None, url_for: Callable[[ModelFile], str] | None = None,
                 connections: int = CONNECTIONS, segment_size: int = SEGMENT_SIZE, bus: Any = None) -> None:
        self._bus = bus  # None : bus de l'application (`gardien.events.BUS`) / None: the app bus
        self._catalogue = catalogue
        self._search_dirs = search_dirs
        self._target_dir = target_dir
        self._url_for = url_for or (lambda m: m.url)
        self._connections = max(1, connections)
        self._segment = max(64 * 1024, segment_size)
        self._lock = threading.RLock()
        self._verify_locks: dict[str, threading.Lock] = {}
        self._background: set[str] = set()  # vérifications en cours / checks running
        # Dernier échec par fichier : ((taille, mtime) ou None, heure) / last failure per file: (stamp, time).
        self._failed: dict[str, tuple[tuple[int, int] | None, float]] = {}
        self._memo: dict[str, dict] = {}  # verdicts de ce processus / this process's verdicts
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_publish = 0.0
        self._dl: dict[str, Any] = self._idle()

    # -- emplacements / locations --------------------------------------------------------------------------------
    @property
    def catalogue(self) -> dict[str, ModelFile]:
        return self._catalogue if self._catalogue is not None else config.MODELS

    def search_dirs(self) -> list[Path]:
        return list(self._search_dirs) if self._search_dirs is not None else config.model_search_dirs()

    def target_dir(self) -> Path:
        d = self._target_dir if self._target_dir is not None else config.models_dir()
        d.mkdir(parents=True, exist_ok=True)
        return d

    def target_path(self) -> Path:
        """Le dossier de `target_dir()` sans le créer (contrat C16 : `dir` de l'état) / the `target_dir()` folder,
        without creating it (C16: the status's `dir`)."""
        return self._target_dir if self._target_dir is not None else config.models_target()

    def model(self, key: str | None = None) -> ModelFile:
        key = key or self.selected()
        if key not in self.catalogue:
            raise ModelError("unknown_model")
        return self.catalogue[key]

    def selected(self) -> str:
        key = selected_key()
        if key in self.catalogue:
            return key
        return config.DEFAULT_MODEL if config.DEFAULT_MODEL in self.catalogue else next(iter(self.catalogue))

    # -- cache de vérification / verification cache --------------------------------------------------------------
    def _cache_path(self, *, create: bool = False) -> Path:
        """`.verified.json` du dossier cible. Le dossier n'est créé que pour écrire un verdict (`create=True`) : lire
        l'état, ou chercher le modèle dans un autre dossier, ne crée rien (un cache absent se lit vide).
        The target folder's cache file. The folder is created only to write a verdict: reading the status, or finding
        the model in another folder, creates nothing (a missing cache reads as empty)."""
        return (self.target_dir() if create else self.target_path()) / _VERIFY_CACHE

    def _read_cache(self) -> dict[str, dict]:
        try:
            data = json.loads(self._cache_path().read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    @staticmethod
    def _matches(entry: Any, st: os.stat_result, model: ModelFile) -> bool:
        return (isinstance(entry, dict) and entry.get("size") == st.st_size and entry.get("mtime_ns") == st.st_mtime_ns
                and entry.get("expected") == model.sha256)

    def _cached(self, path: Path, model: ModelFile) -> bool | None:
        """True/False si déjà vérifié tel quel (taille + mtime), None sinon / cached verdict or None.

        Le fichier `.verified.json` d'abord, puis les verdicts de ce processus : un dossier où le cache ne peut pas
        être écrit ne fait jamais relire 6 Go à chaque état. The `.verified.json` file first, then this process's
        verdicts: a folder where the cache cannot be written never makes every status re-read 6 GB."""
        try:
            st = path.stat()
        except OSError:
            return None
        key = _norm(path)
        entry = self._read_cache().get(key)
        if not self._matches(entry, st, model):
            with self._lock:
                entry = self._memo.get(key)
        return bool(entry.get("ok")) if self._matches(entry, st, model) else None

    def _remember(self, path: Path, model: ModelFile, digest: str) -> bool:
        st = path.stat()
        ok = st.st_size == model.size and digest == model.sha256
        entry = {"key": model.key, "size": st.st_size, "mtime_ns": st.st_mtime_ns, "expected": model.sha256,
                 "sha256": digest, "ok": ok, "checked_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
        with self._lock:
            self._memo[_norm(path)] = entry
            data = self._read_cache()
            data[_norm(path)] = entry
            with contextlib.suppress(OSError):
                _atomic_write_json(self._cache_path(create=True), data)
        return ok

    def verify_path(self, path: Path, model: ModelFile) -> bool:
        """Vérifie taille + SHA-256 (une seule fois par fichier inchangé) / check size + SHA-256 once."""
        cached = self._cached(path, model)
        if cached is not None:
            return cached
        try:
            if path.stat().st_size != model.size:
                return False
        except OSError:
            return False
        with self._lock:
            vlock = self._verify_locks.setdefault(_norm(path), threading.Lock())
        with vlock:
            cached = self._cached(path, model)
            if cached is not None:
                return cached
            t0 = time.perf_counter()
            digest = sha256_file(path)
            ok = self._remember(path, model, digest)
            log.info("model verify key=%s ok=%s ms=%d", model.key, ok, (time.perf_counter() - t0) * 1000)
            return ok

    def _emit(self, kind: str, **data: Any) -> None:
        if self._bus is None:
            _publish(kind, **data)
            return
        try:
            self._bus.publish(kind, **data)
        except Exception:  # un abonné défaillant n'arrête rien / a failing subscriber stops nothing
            log.debug("event publish failed: %s", kind)

    def _verify_in_background(self, path: Path, model: ModelFile) -> None:
        """Empreinte d'un modèle installé pas encore vérifié ; à la fin (`verified` passe de None à True ou False),
        l'événement `models.verified` {key, verified} part sur le bus : l'interface relit alors l'état (contrat C7).
        Hashes an installed, not yet verified model; when done, `models.verified` {key, verified} is published so the
        UI refreshes its status (C7).

        Après un échec (OSError : fichier verrouillé, accès refusé), le même fichier n'est revérifié qu'une fois sa
        taille ou sa date changée, ou `VERIFY_RETRY_S` passé ; une seule ligne de journal par épisode d'échec. After a
        failure (OSError), the same file is checked again only once its size or mtime changed or `VERIFY_RETRY_S`
        passed; one log line per failure episode."""
        key = _norm(path)
        try:
            st = path.stat()
            stamp: tuple[int, int] | None = (st.st_size, st.st_mtime_ns)
        except OSError:
            stamp = None
        with self._lock:
            if key in self._background:
                return
            failed = self._failed.get(key)
            if failed is not None and failed[0] == stamp and _clock() - failed[1] < VERIFY_RETRY_S:
                return  # échec récent, fichier inchangé : pas encore / recent failure, unchanged file: not yet
            self._background.add(key)

        def run() -> None:
            # La clé est rendue à la fin, quelle que soit l'issue : un fichier remplacé (nouvelle date) est vérifié au
            # prochain état ; après un échec (OSError), voir plus haut. The key is released at the end, whatever the
            # outcome: a replaced file is checked at the next status; after a failure, see above.
            try:
                verified = self.verify_path(path, model)
            except OSError:  # fichier disparu ou illisible : rien de conclu / file gone or unreadable: no verdict
                with self._lock:
                    previous = self._failed.get(key)
                    self._failed[key] = (stamp, _clock())
                if previous is None or previous[0] != stamp:
                    log.warning("model background verify failed key=%s (next try in %ds or when the file changes)",
                                model.key, VERIFY_RETRY_S)
                return
            finally:
                with self._lock:
                    self._background.discard(key)
            with self._lock:
                self._failed.pop(key, None)
            self._emit("models.verified", key=model.key, verified=bool(verified))

        threading.Thread(target=run, name="gardien-model-verify", daemon=True).start()

    # -- état / status ---------------------------------------------------------------------------------------------
    def _candidates(self, model: ModelFile) -> list[Path]:
        out: list[Path] = []
        for d in self.search_dirs():
            p = d / model.file
            try:
                present = p.is_file()
            except OSError:  # dossier illisible (accès refusé…) : on passe au suivant / unreadable folder: next one
                present = False
            if present and p not in out:
                out.append(p)
        return out

    def installed_path(self, key: str | None = None, *, verify: bool = False) -> Path | None:
        """Chemin du modèle s'il est présent et non rejeté / path of the model if present and not rejected.

        `verify=True` calcule l'empreinte si elle n'est pas encore connue (une seule fois, ≈ 10 s pour 6 Go) ;
        sinon un fichier de la bonne taille, pas encore vérifié, est accepté (la vérification suit en arrière-plan).
        `verify=True` hashes the file if not known yet (once); otherwise a right-sized, not yet verified file is
        accepted (verification follows in the background).
        """
        model = self.model(key)
        for p in self._candidates(model):
            try:
                if p.stat().st_size != model.size:
                    continue
            except OSError:
                continue
            cached = self._cached(p, model)
            if cached is False:
                continue
            if cached is None and verify and not self.verify_path(p, model):
                continue
            return p
        return None

    def ensure_verified(self, key: str | None = None) -> Path | None:
        """Chemin d'un modèle vérifié (calcule l'empreinte au besoin) / path of a verified model (hash if needed)."""
        return self.installed_path(key, verify=True)

    def status(self) -> dict:
        """État pour l'interface (sans calcul lourd) / status for the UI (no heavy work).

        `dir` (contrat C16) : le dossier où va un téléchargement ou un import, sans le créer / the folder a download
        or an import goes to, not created here."""
        installed: list[dict] = []
        for model in self.catalogue.values():
            for p in self._candidates(model):
                try:
                    size = p.stat().st_size
                except OSError:
                    continue
                verified = self._cached(p, model) if size == model.size else False
                if verified is None:
                    self._verify_in_background(p, model)
                installed.append({"key": model.key, "file": model.file, "path": str(p), "size": size,
                                  "verified": verified})
        catalogue = [{"key": m.key, "file": m.file, "size": m.size, "sha256": m.sha256, "quant": m.quant,
                      "label_fr": m.label_fr, "label_en": m.label_en} for m in self.catalogue.values()]
        return {"installed": installed, "selected": self.selected(), "catalogue": catalogue,
                "download": self.download_status(), "dir": str(self.target_path())}

    @staticmethod
    def _idle() -> dict[str, Any]:
        return {"state": "idle", "key": None, "kind": None, "received": 0, "total": 0, "speed_bps": 0,
                "eta_s": None, "error": None}

    def download_status(self) -> dict:
        with self._lock:
            return dict(self._dl)

    def _set(self, *, force: bool = False, **fields: Any) -> None:
        with self._lock:
            self._dl.update(fields)
            snapshot = dict(self._dl)
            now = time.monotonic()
            if not force and now - self._last_publish < 0.5:
                return
            self._last_publish = now
        self._emit("download.progress", download=snapshot)

    # -- téléchargement / download ---------------------------------------------------------------------------------
    def start_download(self, key: str) -> None:
        """Lance le téléchargement en arrière-plan (idempotent) / start the download in the background."""
        model = self.model(key)
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                if self._dl.get("key") == key and self._dl.get("kind") == "download":
                    return
                raise ModelError("busy")
            self._cancel = threading.Event()
            self._dl = self._idle() | {"state": "running", "key": key, "kind": "download", "total": model.size}
            self._thread = threading.Thread(target=self._download_main, args=(model, self._cancel),
                                            name="gardien-model-download", daemon=True)
            self._thread.start()
        self._emit("download.progress", download=self.download_status())

    def cancel_download(self) -> None:
        """Annule ; le fichier partiel est gardé pour reprendre / cancel; the partial file is kept to resume."""
        self._cancel.set()

    def wait(self, timeout: float | None = None) -> dict:
        """Attend la fin du travail en cours (tests, ligne de commande) / wait for the running job."""
        t = self._thread
        if t is not None:
            t.join(timeout)
        return self.download_status()

    def _download_main(self, model: ModelFile, cancel: threading.Event) -> None:
        t0 = time.perf_counter()
        try:
            final = self.target_dir() / model.file
            existing = self.installed_path(model.key)
            if existing is not None:
                self._set(force=True, state="verifying", received=0, total=model.size)
                if self.verify_path(existing, model):
                    self._set(force=True, state="done", received=model.size, total=model.size, speed_bps=0,
                              eta_s=0)
                    return
                self._set(force=True, state="running", received=0, total=model.size)
            with _file_lock(final.with_name(model.file + ".lock")) as locked:
                if not locked:
                    raise ModelError("busy")
                self._download_locked(model, final, cancel)
        except ModelError as err:
            self._set(force=True, state="error", error=err.as_dict(), speed_bps=0, eta_s=None)
            log.warning("model download error key=%s code=%s", model.key, err.code)
        except InterruptedError:
            self._set(force=True, state="cancelled", speed_bps=0, eta_s=None)
            log.info("model download cancelled key=%s", model.key)
        except OSError:
            self._set(force=True, state="error", error=_error_dict("io_error"), speed_bps=0, eta_s=None)
            log.warning("model download io error key=%s", model.key)
        else:
            if self.download_status()["state"] == "done":
                log.info("model download done key=%s s=%.1f", model.key, time.perf_counter() - t0)

    def _download_locked(self, model: ModelFile, final: Path, cancel: threading.Event) -> None:
        part = final.with_name(model.file + ".part")
        meta_path = final.with_name(model.file + ".part.json")
        url = self._url_for(model)
        done = self._resume_state(model, url, part, meta_path)
        if done is None:
            free = shutil.disk_usage(final.parent).free
            if free < model.size + _DISK_MARGIN:
                raise ModelError("disk_full")
            with open(part, "wb") as f:
                f.truncate(model.size)  # réservation sans écrire de zéros / reserve without writing zeros
        job = _Job(model, url, part, self._segment, done)
        self._save_meta(job, meta_path)
        self._set(force=True, state="running", received=job.received(), total=model.size)

        self._run_workers(job, cancel, meta_path)
        if job.no_range and job.failure is None and not cancel.is_set():
            log.info("model download: server ignores Range, single connection")
            job = _Job(model, url, part, model.size, None)  # un seul segment, sans reprise / one segment
            self._run_workers(job, cancel, meta_path, connections=1, ranged=False)
        self._save_meta(job, meta_path)
        if cancel.is_set():
            raise InterruptedError("cancelled")
        if job.failure is not None:
            raise job.failure
        if job.received() != model.size:
            raise ModelError("network_error")

        self._set(force=True, state="verifying", received=0, total=model.size, speed_bps=0, eta_s=None)
        try:
            digest = sha256_file(part, progress=lambda n: self._set(received=n), cancel=cancel)
        except InterruptedError:
            raise
        if digest != model.sha256:
            for p in (part, meta_path):
                with contextlib.suppress(OSError):
                    p.unlink()
            raise ModelError("checksum_mismatch")
        os.replace(part, final)
        with contextlib.suppress(OSError):
            meta_path.unlink()
        self._remember(final, model, digest)
        self._set(force=True, state="done", received=model.size, total=model.size, speed_bps=0, eta_s=0)

    def _resume_state(self, model: ModelFile, url: str, part: Path, meta_path: Path) -> list[int] | None:
        """Segments déjà reçus si la reprise est sûre, sinon None / received segments if resuming is safe."""
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if (meta.get("sha256") != model.sha256 or meta.get("size") != model.size
                    or meta.get("segment") != self._segment or part.stat().st_size != model.size):
                return None
            done = [int(x) for x in meta.get("done", [])]
            if len(done) != max(1, math.ceil(model.size / self._segment)):
                return None
            return done
        except (OSError, ValueError, TypeError):
            return None

    def _save_meta(self, job: _Job, meta_path: Path) -> None:
        with job.lock:
            done = list(job.done)
        with contextlib.suppress(OSError):
            fd = os.open(job.part, os.O_RDWR | getattr(os, "O_BINARY", 0))
            try:
                os.fsync(fd)  # données sur disque avant de les déclarer reçues / data on disk first
            finally:
                os.close(fd)
        _atomic_write_json(meta_path, {"file": job.model.file, "size": job.model.size, "sha256": job.model.sha256,
                                       "segment": job.segment, "done": done,
                                       "ranged": not job.no_range, "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S")})

    def _run_workers(self, job: _Job, cancel: threading.Event, meta_path: Path, *, connections: int | None = None,
                     ranged: bool = True) -> None:
        n = connections or min(self._connections, job.n)
        threads = [threading.Thread(target=self._worker, args=(job, cancel, ranged), daemon=True,
                                    name=f"gardien-model-dl-{i}") for i in range(n)]
        for t in threads:
            t.start()
        last_bytes, last_t, speed, last_save = job.received(), time.monotonic(), 0.0, time.monotonic()
        while alive := [t for t in threads if t.is_alive()]:
            alive[0].join(0.2)
            if cancel.is_set():
                job.stop.set()
            now, got = time.monotonic(), job.received()
            if now - last_t >= 1.0:
                inst = (got - last_bytes) / (now - last_t)
                speed = inst if speed == 0 else 0.7 * speed + 0.3 * inst
                last_bytes, last_t = got, now
                eta = int((job.model.size - got) / speed) if speed > 1 else None
                self._set(received=got, speed_bps=int(speed), eta_s=eta)
            else:
                self._set(received=got)
            if now - last_save >= 5.0:
                self._save_meta(job, meta_path)
                last_save = now

    def _worker(self, job: _Job, cancel: threading.Event, ranged: bool) -> None:
        headers = {"User-Agent": _USER_AGENT, "Accept-Encoding": "identity"}
        try:
            with netguard.allow_network(NETWORK_REASON), \
                    httpx.Client(follow_redirects=True, headers=headers, verify=_ssl_context(),
                                 timeout=httpx.Timeout(30.0, connect=20.0)) as http, \
                    open(job.part, "r+b", buffering=0) as f:
                while not job.stop.is_set() and not cancel.is_set():
                    i = job.take()
                    if i is None:
                        return
                    self._fetch_segment(http, f, job, i, cancel, ranged)
        except _NoRange:
            with job.lock:
                job.no_range = True
            job.stop.set()
        except ModelError as err:
            job.fail(err)
        except OSError:
            job.fail(ModelError("io_error"))

    def _fetch_segment(self, http: httpx.Client, f: Any, job: _Job, i: int, cancel: threading.Event,
                       ranged: bool) -> None:
        seg_start, seg_end = job.bounds(i)
        for attempt in range(_RETRIES):
            with job.lock:
                if not ranged:  # sans Range, la réponse repart de l'octet 0 : le segment aussi / restart from 0
                    job.done[i] = 0
                pos = seg_start + job.done[i]
            if pos >= seg_end:
                return
            req_headers = {"Range": f"bytes={pos}-{seg_end - 1}"} if ranged else {}
            try:
                with http.stream("GET", job.url, headers=req_headers) as r:
                    if ranged and r.status_code == 200:
                        raise _NoRange()
                    if r.status_code not in (200, 206):
                        if 400 <= r.status_code < 500 and r.status_code not in (408, 429):
                            raise ModelError("http_error")
                        raise httpx.HTTPStatusError("retry", request=r.request, response=r)
                    if ranged and not r.headers.get("content-range", "").startswith(f"bytes {pos}-"):
                        raise ModelError("http_error")
                    for chunk in r.iter_bytes(_IO_CHUNK):
                        if job.stop.is_set() or cancel.is_set():
                            return
                        room = seg_end - pos
                        chunk = chunk[:room]
                        f.seek(pos)
                        f.write(chunk)
                        pos += len(chunk)
                        with job.lock:
                            job.done[i] += len(chunk)
                        if pos >= seg_end:
                            return
            except (httpx.TransportError, httpx.HTTPStatusError):
                if attempt == _RETRIES - 1:
                    raise ModelError("network_error") from None
                if cancel.wait(min(15.0, 2.0 ** attempt)):
                    return
        raise ModelError("network_error")

    # -- import -------------------------------------------------------------------------------------------------
    def import_file(self, path: Path, *, copy: bool = True) -> dict:
        """Importe un .gguf fourni par l'utilisateur / import a user-provided .gguf.

        Taille et SHA-256 comparées au catalogue ; copie (ou déplacement si `copy=False`) dans `models_dir()`.
        Size and SHA-256 checked against the catalogue; copied (or moved when `copy=False`) into `models_dir()`.
        Lève `ModelError` (code + message bilingue) / raises `ModelError`.
        """
        src = Path(path)
        if not src.is_file():
            raise ModelError("not_found")
        size = src.stat().st_size
        matches = [m for m in self.catalogue.values() if m.size == size]
        if not matches:
            raise ModelError("unknown_model")
        model = next((m for m in matches if m.file.lower() == src.name.lower()), matches[0])
        dest = self.target_dir() / model.file
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                raise ModelError("busy")
            self._cancel = threading.Event()
            self._dl = self._idle() | {"state": "verifying", "key": model.key, "kind": "import", "total": size}
        cancel = self._cancel
        try:
            in_place = any(_norm(src) == _norm(d / model.file) for d in self.search_dirs())
            if in_place or (not copy and _same_volume(src, dest.parent)):
                digest = sha256_file(src, progress=lambda n: self._set(received=n), cancel=cancel)
                if digest != model.sha256:
                    raise ModelError("checksum_mismatch")
                if not in_place:
                    os.replace(src, dest)
                final = src if in_place else dest
            else:
                final = self._copy_verified(src, dest, model, cancel)
                if not copy:
                    with contextlib.suppress(OSError):
                        src.unlink()
            self._remember(final, model, model.sha256)
        except ModelError as err:
            self._set(force=True, state="error", error=err.as_dict())
            raise
        except InterruptedError:
            self._set(force=True, state="cancelled")
            raise
        self._set(force=True, state="done", received=size, total=size)
        log.info("model import done key=%s copied=%s", model.key, copy)
        return {"key": model.key, "file": model.file, "path": str(final), "size": size, "sha256": model.sha256,
                "verified": True}

    def _copy_verified(self, src: Path, dest: Path, model: ModelFile, cancel: threading.Event) -> Path:
        if shutil.disk_usage(dest.parent).free < model.size + _DISK_MARGIN:
            raise ModelError("disk_full")
        tmp = dest.with_name(dest.name + ".import.part")
        h = hashlib.sha256()
        done = 0
        self._set(force=True, state="running")
        try:
            with open(src, "rb", buffering=0) as fi, open(tmp, "wb") as fo:
                while True:
                    if cancel.is_set():
                        raise InterruptedError("cancelled")
                    block = fi.read(_HASH_CHUNK)
                    if not block:
                        break
                    h.update(block)
                    fo.write(block)
                    done += len(block)
                    self._set(received=done)
                fo.flush()
                os.fsync(fo.fileno())
            if h.hexdigest() != model.sha256:
                raise ModelError("checksum_mismatch")
            os.replace(tmp, dest)
        except BaseException:
            with contextlib.suppress(OSError):
                tmp.unlink()
            raise
        return dest


def _same_volume(a: Path, b: Path) -> bool:
    return os.path.splitdrive(str(a.resolve()))[0].lower() == os.path.splitdrive(str(b.resolve()))[0].lower()


_singleton_lock = threading.Lock()
_manager: ModelManager | None = None


def __getattr__(name: str) -> Any:
    """`MODELS_MANAGER` paresseux / lazy `MODELS_MANAGER` (PEP 562)."""
    global _manager
    if name == "MODELS_MANAGER":
        with _singleton_lock:
            if _manager is None:
                _manager = ModelManager()
            return _manager
    raise AttributeError(name)
