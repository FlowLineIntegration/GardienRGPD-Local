"""Processus llama-server local, un seul par poste / local llama-server process, one per computer.

Le moteur (fork llama.cpp d'OVHai, CPU seulement) écoute sur 127.0.0.1, sur un port libre, avec une clé aléatoire.
Il est lancé sans fenêtre, à priorité « inférieure à la normale » (l'ordinateur reste réactif), et rattaché à un
objet tâche Windows (Job Object) avec KILL_ON_JOB_CLOSE : il meurt avec le processus qui l'a lancé, même tué
brutalement. L'interface et le serveur MCP le partagent par `data_dir()/llm/server.json` (+ un verrou) : un
processus réutilise un serveur sain (pid vivant, même modèle, `/health` et clé valides), sinon il lance le sien.

The engine (OVHai's llama.cpp fork, CPU only) listens on 127.0.0.1, on a free port, with a random key. It is started
without a window, at "below normal" priority (the computer stays responsive), and assigned to a Windows Job Object
with KILL_ON_JOB_CLOSE: it dies with the process that started it, even when that one is killed. The UI and the MCP
server share it through `data_dir()/llm/server.json` (+ a lock): a process reuses a healthy server (live pid, same
model, valid `/health` and key), otherwise it starts its own.

Confiance dans un serveur : `server.json` peut avoir été écrit par quelqu'un d'autre (dossier de données portable sur
une clé ou un dossier partagé) et un autre programme peut prendre le port libre avant llama-server. Avant d'envoyer la
clé ou un passage, on vérifie donc dans la table TCP du système que le seul processus qui écoute sur ce port est bien
celui attendu, qu'il tourne sous le même compte Windows que nous et que son exécutable est llama-server.
Trust: `server.json` may have been written by someone else and another program may take the free port first; before
sending the key or a passage, the system TCP table must show that the only listener on the port is the expected
process, running under our Windows account, and that its executable is llama-server.

Réglages (vérifiés sur notre construction) : `--device none` (jamais de GPU : Olala quantifié y donne NaN), jamais
`--no-mmap`, `-fa on -nr -ctk q8_0 -ctv q8_0`, fils = cœurs physiques (cœurs performants sur un processeur hybride),
16 Go de contexte et 2 slots, ou mode économe en mémoire (< 12 Go de RAM) : `--lazy-mode on`, 1 slot.
Settings (checked on our build): never a GPU, never `--no-mmap`; threads = physical cores (performance cores on a
hybrid CPU); 16k context and 2 slots, or the low-memory mode (< 12 GB RAM): lazy mode, 1 slot.

La sortie du serveur va dans `data_dir()/logs/llama-server.log` (1 Mo × 3) ; à la verbosité par défaut elle ne
contient jamais le texte des documents. The server output goes to a rotating log; at default verbosity it never
contains document text.
"""

from __future__ import annotations

import atexit
import contextlib
import ctypes
import json
import logging
import logging.handlers
import os
import secrets
import socket
import struct
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import httpx
import psutil

from gardien import config

if TYPE_CHECKING:
    from gardien.config import ModelFile
    from gardien.llm.models import ModelManager

log = logging.getLogger("gardien.llm.runtime")

HOST = "127.0.0.1"
NNBSP = chr(0x202F)  # espace fine insécable / narrow no-break space
LOW_MEMORY_RAM_MB = 12 * 1024
MAX_THREADS = 16
BINARY_NAME = "llama-server.exe" if sys.platform == "win32" else "llama-server"
CREATE_NO_WINDOW = 0x08000000
BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
# Variables qui changeraient le comportement du moteur à notre insu (ex. OLALA_BF16_STATE dégrade les longues
# générations) / variables that would silently change the engine's behaviour.
_ENV_DROP_PREFIXES = ("LLAMA_", "OLALA_", "GGML_", "HF_")

ERRORS: dict[str, tuple[str, str]] = {
    "missing_binary": ("Le moteur local (llama-server) est absent de l’installation.",
                       "The local engine (llama-server) is missing from the installation."),
    "missing_model": ("Le modèle Olala n’est pas installé.", "The Olala model is not installed."),
    "model_invalid": ("Le fichier du modèle est abîmé (empreinte SHA-256 différente).",
                      "The model file is damaged (SHA-256 mismatch)."),
    "spawn_failed": ("Impossible de lancer le moteur local.", "Could not start the local engine."),
    "model_load_failed": ("Le moteur local n’a pas pu charger le modèle.",
                          "The local engine could not load the model."),
    "out_of_memory": (f"Mémoire insuffisante pour le modèle{NNBSP}: activez l’économie de mémoire (Réglages › IA "
                      "locale).",
                      "Not enough memory for the model: turn on memory saving (Settings › Local AI)."),
    "bind_failed": ("Le moteur local n’a pas pu ouvrir son port.", "The local engine could not open its port."),
    "exited": ("Le moteur local s’est arrêté.", "The local engine stopped."),
    "timeout": ("Le moteur local n’a pas démarré à temps.", "The local engine did not start in time."),
}


class RuntimeStartError(RuntimeError):
    """Démarrage impossible, avec un code / start failure, with a code."""

    def __init__(self, code: str) -> None:
        fr, en = ERRORS.get(code, ("Erreur du moteur local.", "Local engine error."))
        super().__init__(f"{fr} / {en}")
        self.code, self.fr, self.en = code, fr, en


def _publish(kind: str, **data: Any) -> None:
    try:
        from gardien.events import BUS  # module du cœur / core module
    except Exception:  # bus absent / no bus
        return
    try:
        BUS.publish(kind, **data)
    except Exception:  # un abonné défaillant n'arrête rien / a failing subscriber stops nothing
        log.debug("event publish failed: %s", kind)


# --- Matériel / hardware --------------------------------------------------------------------------------------------
def performance_cores() -> int | None:
    """Nombre de cœurs performants d'un processeur hybride, None s'il est homogène / P-cores of a hybrid CPU.

    GetLogicalProcessorInformationEx(RelationProcessorCore) : une entrée par cœur physique, avec sa classe
    d'efficacité ; les cœurs de la classe la plus haute sont les cœurs performants.
    One record per physical core with its efficiency class; the highest class holds the performance cores.
    """
    if sys.platform != "win32":
        return None
    try:
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        fn = k32.GetLogicalProcessorInformationEx
        fn.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)]
        fn.restype = wintypes.BOOL
        length = wintypes.DWORD(0)
        fn(0, None, ctypes.byref(length))
        if not length.value:
            return None
        buf = ctypes.create_string_buffer(length.value)
        if not fn(0, buf, ctypes.byref(length)):
            return None
        raw = buf.raw[: length.value]
        classes: list[int] = []
        off = 0
        while off + 10 <= len(raw):
            relationship, size = struct.unpack_from("<II", raw, off)
            if size == 0:
                break
            if relationship == 0:  # RelationProcessorCore ; EfficiencyClass à +9 / at +9
                classes.append(raw[off + 9])
            off += size
    except (OSError, AttributeError, ValueError):
        return None
    if not classes or len(set(classes)) == 1:
        return None
    return classes.count(max(classes))


_hw_cache: dict | None = None


def hardware() -> dict:
    """Cœurs et mémoire de l'ordinateur (lus une fois) / cores and memory of the computer (read once)."""
    global _hw_cache
    if _hw_cache is None:
        physical = psutil.cpu_count(logical=False) or max(1, (os.cpu_count() or 2) // 2)
        _hw_cache = {"physical_cores": physical, "logical_cores": psutil.cpu_count() or physical,
                     "performance_cores": performance_cores(),
                     "ram_total_mb": psutil.virtual_memory().total // 2**20}
    return dict(_hw_cache)


@dataclass(frozen=True)
class Plan:
    """Réglages du serveur pour cet ordinateur / server settings for this computer."""

    low_memory: bool
    threads: int
    threads_batch: int
    parallel: int  # slots du serveur (-np) : l'interface et le MCP s'en partagent / server slots, shared by UI + MCP
    ctx: int
    ctx_checkpoints: int
    cache_ram_mb: int
    # Requêtes simultanées utiles pour un même processus. Mesuré (16 cœurs, 8 performants) : 2 requêtes à la fois
    # n'analysent pas plus de passages par minute (35 s contre 28 à 36 s pour 18 passages) et doublent l'attente de
    # chacun ; la lecture de l'invite, qui domine, ne profite pas du parallélisme. Useful concurrent requests per
    # process: measured, 2 at a time gave no throughput gain and doubled each passage's latency.
    concurrency: int = 1


def make_plan(low_memory: str = "auto", hw: dict | None = None) -> Plan:
    """`low_memory` : "auto" (RAM < 12 Go), "on" ou "off" / "auto" (RAM < 12 GB), "on" or "off"."""
    hw = hw or hardware()
    physical = max(1, int(hw.get("physical_cores") or 1))
    perf = hw.get("performance_cores")
    gen_threads = int(perf) if perf else physical
    low = low_memory == "on" or (low_memory != "off" and int(hw.get("ram_total_mb") or 0) < LOW_MEMORY_RAM_MB)
    threads = max(1, min(MAX_THREADS, gen_threads))
    if low:
        return Plan(True, threads, physical, parallel=1, ctx=8192, ctx_checkpoints=4, cache_ram_mb=0)
    return Plan(False, threads, physical, parallel=2, ctx=16384, ctx_checkpoints=8, cache_ram_mb=2048)


def build_args(model_path: Path, port: int, api_key: str, plan: Plan) -> list[str]:
    """Arguments de llama-server (sans l'exécutable) / llama-server arguments (without the executable)."""
    args = ["-m", str(model_path), "--host", HOST, "--port", str(port), "--api-key", api_key, "--no-webui",
            "--offline", "--no-slots", "--device", "none", "-t", str(plan.threads), "-tb", str(plan.threads_batch),
            "-fa", "on", "-nr", "-ctk", "q8_0", "-ctv", "q8_0"]
    if plan.low_memory:
        args += ["--lazy-mode", "on", "--lazy-cache", "512M"]
    args += ["-c", str(plan.ctx), "-np", str(plan.parallel), "-ctxcp", str(plan.ctx_checkpoints),
             "-cram", str(plan.cache_ram_mb)]
    return args


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((HOST, 0))
        return int(s.getsockname()[1])


def _clean_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if not k.upper().startswith(_ENV_DROP_PREFIXES)}


# --- Objet tâche Windows / Windows Job Object --------------------------------------------------------------------
class JobObject:
    """Tâche Windows qui tue ses processus quand on la ferme (ou quand son créateur meurt).

    Windows job that kills its processes when closed (or when its creator dies): the handle is not inheritable,
    so the kernel closes it with the owner process.
    """

    _KILL_ON_JOB_CLOSE = 0x00002000
    _DIE_ON_UNHANDLED_EXCEPTION = 0x00000400  # pas de boîte de dialogue d'erreur cachée / no hidden crash dialog
    _EXTENDED_LIMIT_INFORMATION = 9

    def __init__(self) -> None:
        self._handle: int | None = None
        if sys.platform != "win32":
            return
        from ctypes import wintypes

        class Basic(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]

        class Io(ctypes.Structure):
            _fields_ = [(n, ctypes.c_uint64) for n in ("ReadOperationCount", "WriteOperationCount",
                                                       "OtherOperationCount", "ReadTransferCount",
                                                       "WriteTransferCount", "OtherTransferCount")]

        class Extended(ctypes.Structure):
            _fields_ = [("BasicLimitInformation", Basic), ("IoInfo", Io), ("ProcessMemoryLimit", ctypes.c_size_t),
                        ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                        ("PeakJobMemoryUsed", ctypes.c_size_t)]

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k32.SetInformationJobObject.restype = wintypes.BOOL
        k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        k32.AssignProcessToJobObject.restype = wintypes.BOOL
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        k32.CloseHandle.restype = wintypes.BOOL
        self._k32 = k32
        handle = k32.CreateJobObjectW(None, None)
        if not handle:
            raise OSError(ctypes.get_last_error(), "CreateJobObjectW")
        info = Extended()
        info.BasicLimitInformation.LimitFlags = self._KILL_ON_JOB_CLOSE | self._DIE_ON_UNHANDLED_EXCEPTION
        if not k32.SetInformationJobObject(handle, self._EXTENDED_LIMIT_INFORMATION, ctypes.byref(info),
                                           ctypes.sizeof(info)):
            err = ctypes.get_last_error()
            k32.CloseHandle(handle)
            raise OSError(err, "SetInformationJobObject")
        self._handle = int(handle)

    def assign(self, process_handle: int) -> bool:
        if self._handle is None:
            return False
        return bool(self._k32.AssignProcessToJobObject(self._handle, int(process_handle)))

    def close(self) -> None:
        """Ferme la tâche : ses processus meurent / close the job: its processes die."""
        if self._handle is not None:
            self._k32.CloseHandle(self._handle)
            self._handle = None


# --- Journal du serveur / server log ----------------------------------------------------------------------------
_LOG_PATTERNS: tuple[tuple[str, str], ...] = (
    ("exiting due to model loading error", "model_load_failed"),
    ("failed to load model", "model_load_failed"),
    ("couldn't bind", "bind_failed"),
    ("failed to allocate", "out_of_memory"),
    ("out of memory", "out_of_memory"),
    ("bad_alloc", "out_of_memory"),
)


def _server_logger() -> logging.Handler:
    logs = config.data_dir() / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(logs / "llama-server.log", maxBytes=1_000_000, backupCount=3,
                                                   encoding="utf-8", delay=True)
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    return handler


def _pump_output(proc: subprocess.Popen, sink: dict) -> None:
    """Recopie la sortie du serveur dans son journal et repère les erreurs connues / copy output, spot errors."""
    handler = _server_logger()
    try:
        assert proc.stdout is not None
        for raw in iter(proc.stdout.readline, b""):
            line = raw.decode("utf-8", "replace").rstrip()
            if not line:
                continue
            low = line.lower()
            for pattern, code in _LOG_PATTERNS:
                if pattern in low and sink.get("error") is None:
                    sink["error"] = code
            if "model loaded" in low:
                sink["loaded"] = True
            handler.handle(logging.makeLogRecord({"msg": line[:2000], "levelno": logging.INFO,
                                                  "levelname": "INFO", "name": "llama-server"}))
    except (OSError, ValueError):
        pass
    finally:
        handler.close()


# --- Petits appels HTTP locaux / small local HTTP calls --------------------------------------------------------
_http_lock = threading.Lock()
_http: httpx.Client | None = None


def _client() -> httpx.Client:
    global _http
    with _http_lock:
        if _http is None:
            _http = httpx.Client(trust_env=False, follow_redirects=False, verify=False)  # HTTP sur 127.0.0.1 seulement
        return _http


def _health(port: int, timeout: float = 2.0) -> int | None:
    """Code HTTP de GET /health, None si personne n'écoute / status of GET /health, None if nobody listens."""
    try:
        return _client().get(f"http://{HOST}:{port}/health", timeout=timeout).status_code
    except httpx.HTTPError:
        return None


def _props(port: int, api_key: str, timeout: float = 5.0) -> dict | None:
    try:
        r = _client().get(f"http://{HOST}:{port}/props", headers={"Authorization": f"Bearer {api_key}"},
                          timeout=timeout)
    except (httpx.HTTPError, UnicodeError, ValueError):  # server.json abîmé ou modifié / damaged or edited file
        return None
    if r.status_code != 200:
        return None
    try:
        data = r.json()
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


_me_lock = threading.Lock()
_me: dict[str, str | None] = {}


def _own_username() -> str | None:
    with _me_lock:
        if "user" not in _me:
            try:
                _me["user"] = psutil.Process().username()
            except psutil.Error:
                _me["user"] = None
        return _me["user"]


def listeners(port: int) -> set[int] | None:
    """Pids qui écoutent sur 127.0.0.1:`port` (ou 0.0.0.0:`port`), d'après la table TCP du système ; None si elle est
    illisible / pids listening on the port per the system TCP table; None when it cannot be read."""
    try:
        conns = psutil.net_connections(kind="tcp4")
    except (psutil.Error, OSError):
        return None
    return {int(c.pid or 0) for c in conns if c.status == psutil.CONN_LISTEN and c.laddr
            and c.laddr.port == int(port) and c.laddr.ip in (HOST, "0.0.0.0")}


def listener_trusted(pid: int, port: int, exe_names: set[str]) -> bool:
    """Le seul processus qui écoute sur `port` est `pid`, sous notre compte Windows, et son exécutable s'appelle comme
    attendu / the only listener on `port` is `pid`, under our Windows account, with the expected executable name."""
    if listeners(port) != {int(pid)}:
        return False
    try:
        proc = psutil.Process(int(pid))
        me = _own_username()
        if not me or proc.username().casefold() != me.casefold():
            return False
        return Path(proc.exe()).name.lower() in exe_names
    except (psutil.Error, OSError, ValueError):
        return False


def _pid_matches(pid: int, create_time: float | None) -> bool:
    """Le processus existe et c'est bien le même (pas un pid recyclé) / process exists and is the same one."""
    try:
        p = psutil.Process(int(pid))
        if create_time is not None and abs(p.create_time() - float(create_time)) > 1.0:
            return False
        return p.is_running() and p.status() != psutil.STATUS_ZOMBIE
    except (psutil.Error, ValueError, TypeError):
        return False


@contextlib.contextmanager
def _start_lock(path: Path, deadline: float) -> Iterator[None]:
    """Verrou inter-processus bloquant jusqu'à `deadline` / cross-process lock, blocking until `deadline`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(path, "a+b")  # noqa: SIM115 - fermé dans finally / closed in finally
    locked = False
    try:
        while True:
            try:
                if os.name == "nt":
                    import msvcrt

                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                else:  # pragma: no cover
                    import fcntl

                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked = True
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise RuntimeStartError("timeout") from None
                time.sleep(0.2)
        yield
    finally:
        if locked and os.name == "nt":
            import msvcrt

            with contextlib.suppress(OSError):
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        fh.close()


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    os.replace(tmp, path)


# --- Gestionnaire / manager -----------------------------------------------------------------------------------------
class LlamaRuntime:
    """Démarre, partage, surveille et arrête llama-server / starts, shares, watches and stops llama-server."""

    def __init__(self, *, binary: Path | None = None, launcher: list[str] | None = None,
                 models: ModelManager | None = None, state_dir: Path | None = None,
                 low_memory: str | None = None, model_key: str | None = None, self_test: bool = True,
                 hw: dict | None = None) -> None:
        self._binary = binary
        self._launcher = launcher  # tests : faux serveur / tests: fake server
        self._models = models
        self._state_dir = state_dir
        self._low_memory = low_memory
        self._model_key = model_key
        self._do_self_test = self_test
        self._hw = hw
        self._start_mutex = threading.RLock()  # un démarrage à la fois / one start at a time
        self._state_lock = threading.Lock()  # lecture rapide de l'état / quick state reads
        self._proc: subprocess.Popen | None = None
        self._job: JobObject | None = None
        self._sink: dict = {}
        self._endpoint: dict | None = None
        self._owned = False
        self._state = "stopped"
        self._error: str | None = None
        self._suspect = False
        self._self_test: dict | None = None
        self._foreign_cache: tuple[float, dict | None] = (0.0, None)
        self._atexit = False

    # -- configuration -------------------------------------------------------------------------------------------
    def configure(self, *, low_memory: str | None = None, model_key: str | None = None) -> None:
        """Réglages choisis par l'utilisateur ; pris en compte au prochain démarrage / used at the next start."""
        if low_memory is not None:
            self._low_memory = low_memory
        if model_key is not None:
            self._model_key = model_key

    @property
    def binary(self) -> Path:
        return self._binary or config.llama_dir() / BINARY_NAME

    def binary_present(self) -> bool:
        return bool(self._launcher) or self.binary.is_file()

    def exe_names(self) -> set[str]:
        """Nom attendu de l'exécutable du serveur (llama-server, ou le lanceur des tests) / expected executable name."""
        return {Path(self._launcher[0]).name.lower()} if self._launcher else {BINARY_NAME.lower()}

    def models(self) -> ModelManager:
        if self._models is None:
            from gardien.llm import models as _models

            self._models = _models.MODELS_MANAGER
        return self._models

    def state_dir(self) -> Path:
        d = self._state_dir or config.data_dir() / "llm"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _settings_value(self, name: str, default: str) -> str:
        try:
            from gardien.settings import load_settings  # module du cœur / core module

            return str(getattr(load_settings(), name, default) or default)
        except Exception:  # réglages absents / no settings
            return default

    def model_key(self) -> str:
        if self._model_key:
            return self._model_key
        return self.models().selected()

    def low_memory_setting(self) -> str:
        value = self._low_memory or self._settings_value("low_memory", "auto")
        return value if value in ("auto", "on", "off") else "auto"

    def plan(self) -> Plan:
        return make_plan(self.low_memory_setting(), self._hw)

    @property
    def parallelism(self) -> int:
        """Requêtes simultanées utiles pour ce processus (≤ slots du serveur) / useful concurrent requests."""
        plan = self.plan()
        ep = self._endpoint
        slots = ep["parallel"] if ep and isinstance(ep.get("parallel"), int) else plan.parallel
        return max(1, min(slots, plan.concurrency))

    # -- état / status -------------------------------------------------------------------------------------------
    def _model_info(self, model: ModelFile) -> dict:
        return {"key": model.key, "file": model.file, "quant": model.quant, "size": model.size,
                "sha256": model.sha256}

    def status(self) -> dict:
        """État pour l'interface (rapide, ne démarre rien) / status for the UI (fast, starts nothing)."""
        plan = self.plan()
        out: dict[str, Any] = {"state": "stopped", "model": None, "low_memory": plan.low_memory,
                               "threads": plan.threads, "parallel": plan.parallel, "ctx": plan.ctx, "pid": None,
                               "port": None, "error": None, "error_message": None, "rss_mb": None,
                               "owned": False, "self_test": None}
        try:
            model = self.models().model(self.model_key())
        except Exception:  # catalogue sans ce modèle / unknown model
            model = None
        if model is not None:
            out["model"] = self._model_info(model)
        if not self.binary_present():
            out["state"] = "missing_binary"
            return out
        if model is None or self.models().installed_path(model.key) is None:
            out["state"] = "missing_model"
            return out
        with self._state_lock:
            ep, state, error, owned = self._endpoint, self._state, self._error, self._owned
            out["self_test"] = self._self_test
        if ep is None and state not in ("starting", "error"):
            ep = self._foreign_status(model)
            if ep is not None:
                state, owned = "ready", False
        out["state"] = state
        out["owned"] = owned
        if error:
            out["error"] = error
            fr, en = ERRORS.get(error, ("Erreur du moteur local.", "Local engine error."))
            out["error_message"] = {"fr": fr, "en": en}
        if ep:
            out.update(pid=ep.get("pid"), port=ep.get("port"), parallel=ep.get("parallel", out["parallel"]),
                       ctx=ep.get("ctx", out["ctx"]), threads=ep.get("threads", out["threads"]),
                       low_memory=ep.get("low_memory", out["low_memory"]))
            with contextlib.suppress(psutil.Error, TypeError, ValueError):
                # Mémoire propre au moteur (octets privés sous Windows) : le fichier du modèle, projeté en mémoire,
                # n'y est pas compté (il est relu du disque au besoin). Engine-private memory (Windows private
                # bytes); the memory-mapped model file is not counted (it is paged in from disk as needed).
                mi = psutil.Process(int(ep["pid"])).memory_info()
                out["rss_mb"] = int(getattr(mi, "private", mi.rss) // 2**20)
        return out

    def _foreign_status(self, model: ModelFile) -> dict | None:
        """Serveur d'un autre processus, sain (cache 2 s) / healthy server of another process (2 s cache)."""
        at, cached = self._foreign_cache
        if time.monotonic() - at < 2.0:
            return cached
        info = self._read_server_json()
        found = None
        pid, port = -1, 0
        with contextlib.suppress(KeyError, TypeError, ValueError):
            pid, port = int(info["pid"]), int(info["port"])  # type: ignore[index]
        if (info and info.get("model_sha256") == model.sha256
                and _pid_matches(pid, info.get("pid_create_time"))
                and listener_trusted(pid, port, self.exe_names())
                and _health(port, timeout=0.5) == 200):
            found = info
        self._foreign_cache = (time.monotonic(), found)
        return found

    def _server_json(self) -> Path:
        return self.state_dir() / "server.json"

    def _read_server_json(self) -> dict | None:
        try:
            data = json.loads(self._server_json().read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else None
        except (OSError, ValueError):
            return None

    def _set_state(self, state: str, error: str | None = None) -> None:
        with self._state_lock:
            changed = (state, error) != (self._state, self._error)
            self._state, self._error = state, error
        if changed:
            _publish("llm.status", status=self.status())

    # -- démarrage / start ----------------------------------------------------------------------------------------
    def ensure_started(self, timeout: float = 180) -> tuple[str, str]:
        """(base_url, api_key) d'un serveur prêt ; idempotent / of a ready server; idempotent.

        Lève `RuntimeStartError` (code + message bilingue) / raises `RuntimeStartError`.
        """
        deadline = time.monotonic() + timeout
        with self._start_mutex:
            ep = self._endpoint
            if ep is not None and self._state == "ready":
                if self._usable(ep):
                    return self._url(ep), ep["api_key"]
                self._drop_endpoint()
            if not self.binary_present():
                self._set_state("missing_binary")
                raise RuntimeStartError("missing_binary")
            models = self.models()
            model = models.model(self.model_key())
            path = models.ensure_verified(model.key)
            if path is None:
                code = "model_invalid" if models.installed_path(model.key) is None and any(
                    (d / model.file).is_file() for d in models.search_dirs()) else "missing_model"
                self._set_state("missing_model" if code == "missing_model" else "error",
                                None if code == "missing_model" else code)
                raise RuntimeStartError(code)
            ep = self._try_reuse(model, deadline)
            if ep is None:
                with _start_lock(self.state_dir() / "server.lock", deadline):
                    ep = self._try_reuse(model, deadline)
                    if ep is None:
                        ep = self._spawn(model, path, deadline)
            with self._state_lock:
                self._endpoint = ep
                self._owned = self._proc is not None and ep.get("pid") == self._proc.pid
                self._suspect = False
            self._set_state("ready")
            if self._do_self_test:
                self._run_self_test(ep)
            return self._url(ep), ep["api_key"]

    @staticmethod
    def _url(ep: dict) -> str:
        return f"http://{HOST}:{int(ep['port'])}"

    def _usable(self, ep: dict) -> bool:
        if self._owned and self._proc is not None:
            alive = self._proc.poll() is None
        else:
            alive = _pid_matches(ep.get("pid", -1), ep.get("pid_create_time"))
        if not alive:
            return False
        if self._suspect:
            if _health(int(ep["port"])) != 200:
                return False
            self._suspect = False
        return True

    def invalidate(self) -> None:
        """Signale un échec de connexion : le serveur sera revérifié / report a connection failure."""
        self._suspect = True

    def _drop_endpoint(self) -> None:
        if self._owned:
            self._cleanup_own()
        with self._state_lock:
            self._endpoint, self._owned = None, False
        self._set_state("stopped")

    def _try_reuse(self, model: ModelFile, deadline: float) -> dict | None:
        info = self._read_server_json()
        if not info or info.get("model_sha256") != model.sha256:
            return None
        try:
            pid, port, key = int(info["pid"]), int(info["port"]), str(info["api_key"])
        except (KeyError, TypeError, ValueError):
            return None
        if self._proc is not None and self._proc.pid == pid and self._proc.poll() is None:
            return None  # notre propre serveur : géré par _spawn / our own server
        while True:
            if not _pid_matches(pid, info.get("pid_create_time")):
                return None
            if not listener_trusted(pid, port, self.exe_names()):  # avant tout envoi de la clé / before the key
                log.warning("server.json ignoré, le port n’est pas tenu par le llama-server attendu / ignored, "
                            "the port is not held by the expected llama-server")
                return None
            code = _health(port)
            if code == 200:
                break
            if code == 503 and time.monotonic() < deadline:
                self._set_state("starting")
                time.sleep(0.5)  # un autre processus charge le modèle / another process is loading
                continue
            return None
        props = _props(port, key)
        if props is None or Path(str(props.get("model_path", ""))).name != model.file:
            return None
        log.info("llama-server reused pid=%s owner=%s", pid, info.get("owner_pid"))
        return info

    def _spawn(self, model: ModelFile, path: Path, deadline: float) -> dict:
        plan = self.plan()
        last = "spawn_failed"
        for _attempt in range(2):  # un second port si le premier vient d'être pris / a second port on a race
            # Clé hexadécimale (256 bits) : jamais de « - » en tête, qu'un analyseur d'arguments prendrait pour une
            # option / hex key (256 bits): never a leading "-" that an argument parser would read as an option.
            port, key = free_port(), secrets.token_hex(32)
            cmd = [*(self._launcher or [str(self.binary)]), *build_args(path, port, key, plan)]
            cwd = str(self.binary.parent) if self.binary.parent.is_dir() else None
            self._set_state("starting")
            try:
                proc = subprocess.Popen(  # binaire et arguments maîtrisés / controlled command
                    cmd, cwd=cwd, env=_clean_env(), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT, close_fds=True,
                    creationflags=(CREATE_NO_WINDOW | BELOW_NORMAL_PRIORITY_CLASS) if sys.platform == "win32" else 0)
            except OSError:
                self._set_state("error", "spawn_failed")
                raise RuntimeStartError("spawn_failed") from None
            job = JobObject()
            if not job.assign(int(getattr(proc, "_handle", 0) or 0)) and sys.platform == "win32":
                log.warning("llama-server not assigned to the job object")
            sink: dict = {}
            threading.Thread(target=_pump_output, args=(proc, sink), name="gardien-llama-log", daemon=True).start()
            with self._state_lock:
                self._proc, self._job, self._sink = proc, job, sink
            try:
                create_time = psutil.Process(proc.pid).create_time()
            except psutil.Error:
                create_time = None
            ep = {"pid": proc.pid, "pid_create_time": create_time, "port": port, "api_key": key,
                  "model_key": model.key, "model_file": model.file, "model_sha256": model.sha256,
                  "owner_pid": os.getpid(), "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                  "exe": cmd[0], **{k: v for k, v in asdict(plan).items() if k in (
                      "low_memory", "threads", "parallel", "ctx")}}
            _write_json(self._server_json(), ep)
            if not self._atexit:
                atexit.register(self._at_exit)
                self._atexit = True
            t0 = time.perf_counter()
            while True:
                if proc.poll() is not None:
                    time.sleep(0.2)  # laisser le journal se vider / let the log drain
                    last = sink.get("error") or "exited"
                    break
                code = _health(port, timeout=1.0)
                if code == 200:
                    held = listeners(port)
                    if held is not None and held != {proc.pid}:  # un autre programme a pris le port / port taken
                        log.warning("port de llama-server pris par un autre processus / port taken by another process")
                        last = "bind_failed"
                        break
                    if held is None:
                        log.warning("table TCP illisible, propriétaire du port non vérifié / TCP table unreadable")
                    log.info("llama-server ready pid=%s s=%.1f threads=%s parallel=%s ctx=%s low_memory=%s",
                             proc.pid, time.perf_counter() - t0, plan.threads, plan.parallel, plan.ctx,
                             plan.low_memory)
                    return ep
                if time.monotonic() >= deadline:
                    last = "timeout"
                    break
                time.sleep(0.25)
            self._cleanup_own()
            if last != "bind_failed":
                break
        log.warning("llama-server start failed code=%s", last)
        self._set_state("error", last)
        raise RuntimeStartError(last)

    def _run_self_test(self, ep: dict) -> None:
        from gardien.llm.olala import OlalaClient

        client = OlalaClient(base_url=self._url(ep), api_key=ep["api_key"])
        try:
            result = client.self_test()
        finally:
            client.close()
        with self._state_lock:
            self._self_test = result
        if result.get("ok"):
            log.info("olala self-test ok")
        else:
            log.warning("olala self-test failed template_match=%s first_diff=%s turns_match=%s injection_safe=%s "
                        "error=%s", result.get("template_match"), result.get("first_diff"),
                        result.get("turns_match"), result.get("injection_safe"), result.get("error"))

    # -- arrêt / stop -------------------------------------------------------------------------------------------
    def _cleanup_own(self) -> None:
        with self._state_lock:
            proc, job = self._proc, self._job
            self._proc, self._job = None, None
        if proc is not None:
            with contextlib.suppress(OSError):
                proc.terminate()
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                with contextlib.suppress(OSError):
                    proc.kill()
            info = self._read_server_json()
            if info and info.get("pid") == proc.pid:
                with contextlib.suppress(OSError):
                    self._server_json().unlink()
            if proc.stdout is not None:
                with contextlib.suppress(OSError):
                    proc.stdout.close()
        if job is not None:
            job.close()

    def _at_exit(self) -> None:
        with contextlib.suppress(Exception):
            self._cleanup_own()

    def stop(self) -> None:
        """Arrête notre serveur ; celui d'un autre processus n'est que délaissé / stop ours; leave others' alone."""
        with self._start_mutex:
            self._cleanup_own()
            with self._state_lock:
                self._endpoint, self._owned, self._self_test = None, False, None
            self._foreign_cache = (0.0, None)
            self._set_state("stopped")


_singleton_lock = threading.Lock()
_runtime: LlamaRuntime | None = None


def __getattr__(name: str) -> Any:
    """`RUNTIME` paresseux / lazy `RUNTIME` (PEP 562)."""
    global _runtime
    if name == "RUNTIME":
        with _singleton_lock:
            if _runtime is None:
                _runtime = LlamaRuntime()
            return _runtime
    raise AttributeError(name)
