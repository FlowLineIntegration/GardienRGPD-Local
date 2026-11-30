"""Processus llama-server : réglages, démarrage, partage, objet tâche / llama-server process management."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import psutil
import pytest

from fake_llama_server import FakeLlama
from gardien import config
from gardien.config import ModelFile
from gardien.llm import runtime as rtmod
from gardien.llm.models import ModelManager
from gardien.llm.runtime import LlamaRuntime, RuntimeStartError

FAKE = Path(__file__).resolve().parent / "fake_llama_server.py"
MODEL_BYTES = b"GGUF fake model for tests\n" * 100
HW_BIG = {"physical_cores": 16, "logical_cores": 24, "performance_cores": 8, "ram_total_mb": 32_000}

CHILD = r'''
import json, sys, time
from pathlib import Path
from gardien.config import ModelFile
from gardien.llm.models import ModelManager
from gardien.llm.runtime import LlamaRuntime
cfg = json.loads(sys.argv[1])
m = ModelFile(**cfg["model"])
dirs = [Path(d) for d in cfg["dirs"]]
mm = ModelManager(catalogue={m.key: m}, search_dirs=dirs, target_dir=Path(cfg["target"]))
rt = LlamaRuntime(launcher=cfg["launcher"], models=mm, model_key=m.key, self_test=False)
url, key = rt.ensure_started(timeout=240)
print(json.dumps({"pid": rt.status()["pid"], "url": url}), flush=True)
time.sleep(300)
'''


@pytest.fixture(autouse=True)
def _home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home"
    monkeypatch.setenv("GARDIEN_HOME", str(home))
    return home


@pytest.fixture
def fake_model(tmp_path: Path) -> tuple[ModelFile, ModelManager]:
    d = tmp_path / "models"
    d.mkdir()
    (d / "fake.gguf").write_bytes(MODEL_BYTES)
    m = ModelFile("fake", "fake.gguf", len(MODEL_BYTES), hashlib.sha256(MODEL_BYTES).hexdigest(), "Q5_K_M", "f", "f")
    return m, ModelManager(catalogue={"fake": m}, search_dirs=[d], target_dir=d)


def _launcher(tmp_path: Path, *extra: str) -> list[str]:
    # Interpréteur réel, pas le relais `Scripts\python.exe` d'un venv (qui lancerait un enfant) : le processus lancé
    # est alors bien celui qui écoute, comme llama-server.exe. The real interpreter, not the venv redirector: the
    # spawned process is the listener, like llama-server.exe (the fake server only needs the standard library).
    python = getattr(sys, "_base_executable", None) or sys.executable
    return [python, str(FAKE), "--fake-log", str(tmp_path / "fake.log"), "--fake-load-s", "0.1", *extra]


def _runtime(tmp_path: Path, fake_model: tuple[ModelFile, ModelManager], *extra: str, **kw: object) -> LlamaRuntime:
    m, mm = fake_model
    return LlamaRuntime(launcher=_launcher(tmp_path, *extra), models=mm, model_key=m.key, hw=HW_BIG, **kw)


def _wait_dead(pid: int, timeout: float = 10) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not psutil.pid_exists(pid):
            return True
        try:
            if psutil.Process(pid).status() == psutil.STATUS_ZOMBIE:
                return True
        except psutil.Error:
            return True
        time.sleep(0.1)
    return False


# --- Réglages / settings ----------------------------------------------------------------------------------------
def test_plan_normal_low_memory_and_overrides() -> None:
    p = rtmod.make_plan("auto", HW_BIG)
    assert (p.low_memory, p.threads, p.threads_batch, p.parallel, p.ctx, p.ctx_checkpoints, p.cache_ram_mb) == (
        False, 8, 16, 2, 16384, 8, 2048)  # cœurs performants pour -t, tous les cœurs physiques pour -tb
    assert p.concurrency == 1
    small = {"physical_cores": 4, "logical_cores": 8, "performance_cores": None, "ram_total_mb": 8_000}
    q = rtmod.make_plan("auto", small)
    assert (q.low_memory, q.threads, q.parallel, q.ctx, q.ctx_checkpoints, q.cache_ram_mb) == (True, 4, 1, 8192, 4, 0)
    assert rtmod.make_plan("on", HW_BIG).low_memory is True
    assert rtmod.make_plan("off", small).low_memory is False
    huge = {"physical_cores": 64, "performance_cores": None, "ram_total_mb": 256_000}
    assert rtmod.make_plan("auto", huge).threads == 16 and rtmod.make_plan("auto", huge).threads_batch == 64


def test_args_are_local_cpu_only_and_never_no_mmap() -> None:
    args = rtmod.build_args(Path("m.gguf"), 4321, "clé", rtmod.make_plan("auto", HW_BIG))
    joined = " ".join(args)
    for flag in ("--host 127.0.0.1", "--port 4321", "--api-key clé", "--no-webui", "--device none", "-t 8",
                 "-tb 16", "-fa on", "-nr", "-ctk q8_0", "-ctv q8_0", "-c 16384", "-np 2", "-ctxcp 8",
                 "-cram 2048"):
        assert flag in joined, flag
    assert "--no-mmap" not in args and "--lazy-mode" not in args and "-lv" not in args
    low = " ".join(rtmod.build_args(Path("m.gguf"), 1, "k", rtmod.make_plan("on", HW_BIG)))
    assert "--lazy-mode on --lazy-cache 512M" in low and "-c 8192 -np 1 -ctxcp 4 -cram 0" in low


def test_engine_variables_are_removed_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OLALA_BF16_STATE", "1")
    monkeypatch.setenv("LLAMA_ARG_N_GPU_LAYERS", "99")
    monkeypatch.setenv("LLAMA_API_KEY", "x")
    env = rtmod._clean_env()
    assert not {"OLALA_BF16_STATE", "LLAMA_ARG_N_GPU_LAYERS", "LLAMA_API_KEY"} & set(env)
    assert "PATH" in {k.upper() for k in env}


def test_hardware_reads_cores_and_memory() -> None:
    hw = rtmod.hardware()
    assert hw["physical_cores"] >= 1 and hw["ram_total_mb"] > 0
    assert hw["performance_cores"] is None or 1 <= hw["performance_cores"] <= hw["physical_cores"]


def test_status_reports_missing_pieces(tmp_path: Path, fake_model: tuple[ModelFile, ModelManager]) -> None:
    m, mm = fake_model
    st = LlamaRuntime(binary=tmp_path / "absent.exe", models=mm, model_key=m.key, hw=HW_BIG).status()
    assert st["state"] == "missing_binary"
    empty = ModelManager(catalogue={"fake": m}, search_dirs=[tmp_path / "vide"], target_dir=tmp_path / "vide")
    rt = LlamaRuntime(launcher=_launcher(tmp_path), models=empty, model_key=m.key, hw=HW_BIG)
    st = rt.status()
    assert st["state"] == "missing_model" and st["model"]["sha256"] == m.sha256
    for key in ("state", "model", "low_memory", "threads", "parallel", "ctx", "pid", "port", "error", "rss_mb"):
        assert key in st
    with pytest.raises(RuntimeStartError) as e:
        rt.ensure_started(timeout=5)
    assert e.value.code == "missing_model"


# --- Démarrage, partage, arrêt / start, share, stop -------------------------------------------------------------
def test_start_reuse_and_stop(tmp_path: Path, _home: Path, fake_model: tuple[ModelFile, ModelManager]) -> None:
    rt = _runtime(tmp_path, fake_model)
    url, key = rt.ensure_started(timeout=30)
    try:
        st = rt.status()
        assert st["state"] == "ready" and st["owned"] is True and st["pid"] and url.endswith(f":{st['port']}")
        assert st["self_test"]["ok"] is True  # rendu du gabarit comparé au faux serveur / template compared
        assert rt.ensure_started() == (url, key)  # idempotent
        assert st["parallel"] == 2 and rt.parallelism == 1  # 2 slots partagés, 1 requête à la fois par processus
        info = json.loads((_home / "llm" / "server.json").read_text(encoding="utf-8"))
        assert info["pid"] == st["pid"] and info["port"] == st["port"] and info["api_key"] == key
        assert info["owner_pid"] == os.getpid() and info["model_sha256"] == fake_model[0].sha256
        argv = json.loads((tmp_path / "fake.log").read_text(encoding="utf-8").splitlines()[0])["argv"]
        assert "--no-mmap" not in argv and argv[argv.index("--device") + 1] == "none"
        assert argv[argv.index("--host") + 1] == "127.0.0.1"
        log = (_home / "logs" / "llama-server.log").read_text(encoding="utf-8")
        assert "model loaded" in log
        # Un second gestionnaire (autre processus en vrai) réutilise le serveur / a second manager reuses it.
        other = _runtime(tmp_path, fake_model)
        assert other.ensure_started(timeout=30) == (url, key)
        assert other.status()["owned"] is False and other.status()["pid"] == st["pid"]
        other.stop()  # ne tue pas le serveur d'un autre / does not kill someone else's server
        assert psutil.pid_exists(st["pid"])
    finally:
        rt.stop()
    assert _wait_dead(st["pid"])
    assert not (_home / "llm" / "server.json").exists()
    assert rt.status()["state"] == "stopped"


def test_a_tampered_key_is_not_reused(tmp_path: Path, _home: Path, fake_model: tuple[ModelFile, ModelManager]
                                      ) -> None:
    rt = _runtime(tmp_path, fake_model)
    url, key = rt.ensure_started(timeout=30)
    try:
        path = _home / "llm" / "server.json"
        info = json.loads(path.read_text(encoding="utf-8"))
        for stolen in ("cle-volee", "volée"):  # clé fausse, ou même illisible / wrong or even unreadable key
            path.write_text(json.dumps(info | {"api_key": stolen}), encoding="utf-8")
            other = _runtime(tmp_path, fake_model, self_test=False)
            url2, key2 = other.ensure_started(timeout=30)
            assert url2 != url and key2 not in (key, stolen)  # son propre serveur / its own server
            other.stop()
    finally:
        rt.stop()


def test_server_json_pointing_to_a_foreign_listener_is_not_trusted(
        tmp_path: Path, _home: Path, fake_model: tuple[ModelFile, ModelManager]) -> None:
    """SEC-10 : un server.json écrit par quelqu'un d'autre (pid vivant, bon modèle, /health et /props corrects) n'est
    pas réutilisé si le port n'est pas tenu par ce pid : ni la clé ni un passage ne lui sont envoyés / a planted
    server.json is not reused when the recorded pid does not hold the port: neither the key nor a passage is sent."""
    m, _mm = fake_model
    decoy = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])  # pid vivant / live pid
    try:
        with FakeLlama(api_key="cle-plantee", model_path=f"C:\\x\\{m.file}") as foreign:  # écoute dans CE processus
            info = {"pid": decoy.pid, "pid_create_time": psutil.Process(decoy.pid).create_time(),
                    "port": foreign.port, "api_key": "cle-plantee", "model_sha256": m.sha256, "model_file": m.file}
            (_home / "llm").mkdir(parents=True, exist_ok=True)
            (_home / "llm" / "server.json").write_text(json.dumps(info), encoding="utf-8")
            assert rtmod.listeners(foreign.port) == {os.getpid()}
            assert not rtmod.listener_trusted(decoy.pid, foreign.port, {"python.exe"})
            rt = _runtime(tmp_path, fake_model, self_test=False)
            assert rt.status()["state"] != "ready"  # jamais affiché comme prêt / never shown as ready
            url, key = rt.ensure_started(timeout=30)
            try:
                assert url != foreign.base_url and key != "cle-plantee" and rt.status()["owned"] is True
                assert not any(r.get("auth") == f"Bearer {key}" for r in foreign.requests)
            finally:
                rt.stop()
    finally:
        decoy.kill()


def test_listener_trust_checks_pid_account_and_executable(monkeypatch: pytest.MonkeyPatch) -> None:
    import socket

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(1)
    port = sock.getsockname()[1]
    try:
        me = os.getpid()
        name = psutil.Process().name().lower()
        assert rtmod.listeners(port) == {me}
        assert rtmod.listener_trusted(me, port, {name})
        assert not rtmod.listener_trusted(me, port, {"llama-server.exe"})  # autre exécutable / other executable
        assert not rtmod.listener_trusted(me, port + 1, {name})  # personne n'écoute / nobody listens
        monkeypatch.setattr(rtmod, "_own_username", lambda: "AUTRE\\compte")  # autre compte Windows / other account
        assert not rtmod.listener_trusted(me, port, {name})
        monkeypatch.setattr(rtmod, "listeners", lambda p: None)  # table illisible : pas de confiance / unreadable
        assert not rtmod.listener_trusted(me, port, {name})
    finally:
        sock.close()
    assert LlamaRuntime(launcher=["C:\\py\\python.exe"]).exe_names() == {"python.exe"}
    assert LlamaRuntime().exe_names() == {rtmod.BINARY_NAME.lower()}


def test_dead_server_is_replaced(tmp_path: Path, fake_model: tuple[ModelFile, ModelManager]) -> None:
    rt = _runtime(tmp_path, fake_model, self_test=False)
    rt.ensure_started(timeout=30)
    pid = rt.status()["pid"]
    try:
        psutil.Process(pid).kill()
        assert _wait_dead(pid)
        rt.ensure_started(timeout=30)
        assert rt.status()["pid"] != pid and rt.status()["state"] == "ready"
    finally:
        rt.stop()


def test_start_failure_gives_a_code(tmp_path: Path, fake_model: tuple[ModelFile, ModelManager]) -> None:
    rt = _runtime(tmp_path, fake_model, "--fake-exit", "main: exiting due to model loading error")
    with pytest.raises(RuntimeStartError) as e:
        rt.ensure_started(timeout=30)
    assert e.value.code == "model_load_failed" and " / " in str(e.value)
    st = rt.status()
    assert st["state"] == "error" and st["error"] == "model_load_failed" and st["error_message"]["fr"]


def test_server_dies_with_its_owner_process(tmp_path: Path, fake_model: tuple[ModelFile, ModelManager]) -> None:
    """Objet tâche KILL_ON_JOB_CLOSE : tuer le propriétaire tue le serveur / killing the owner kills the server."""
    m, _ = fake_model
    cfg = {"model": {"key": m.key, "file": m.file, "size": m.size, "sha256": m.sha256, "quant": m.quant,
                     "label_fr": "f", "label_en": "f"},
           "dirs": [str(tmp_path / "models")], "target": str(tmp_path / "models"), "launcher": _launcher(tmp_path)}
    owner = subprocess.Popen([sys.executable, "-c", CHILD, json.dumps(cfg)], stdout=subprocess.PIPE, text=True)
    try:
        line = owner.stdout.readline() if owner.stdout else ""
        server_pid = json.loads(line)["pid"]
        assert psutil.pid_exists(server_pid)
        # Ce processus réutilise le serveur de l'autre / this process reuses the other's server.
        rt = _runtime(tmp_path, fake_model, self_test=False)
        rt.ensure_started(timeout=30)
        assert rt.status()["pid"] == server_pid and rt.status()["owned"] is False
        owner.kill()  # TerminateProcess : aucun code de nettoyage ne tourne / no cleanup code runs
        owner.wait(10)
        assert _wait_dead(server_pid), "llama-server a survécu à son propriétaire / survived its owner"
        # Le serveur disparu, ce processus lance le sien / with the server gone, this process starts its own.
        rt.ensure_started(timeout=30)
        assert rt.status()["owned"] is True and rt.status()["pid"] != server_pid
        rt.stop()
    finally:
        if owner.poll() is None:
            owner.kill()


def test_runtime_is_a_lazy_singleton() -> None:
    assert rtmod.RUNTIME is rtmod.RUNTIME


# --- Vrai moteur / real engine --------------------------------------------------------------------------------
def _real_dirs() -> list[Path]:
    return [Path(os.environ.get("LOCALAPPDATA", "")) / "GardienRGPD" / "models",
            Path(__file__).resolve().parents[1] / ".build" / "model-dl"]


@pytest.mark.llm
def test_real_server_starts_and_dies_with_its_owner(tmp_path: Path) -> None:
    m = config.MODELS[config.DEFAULT_MODEL]
    if not (config.llama_dir() / "llama-server.exe").is_file() or not any(
            (d / m.file).is_file() for d in _real_dirs()):
        pytest.skip("modèle ou llama-server absent / model or llama-server missing")
    cfg = {"model": {"key": m.key, "file": m.file, "size": m.size, "sha256": m.sha256, "quant": m.quant,
                     "label_fr": m.label_fr, "label_en": m.label_en},
           "dirs": [str(d) for d in _real_dirs()], "target": str(tmp_path / "models"), "launcher": None}
    owner = subprocess.Popen([sys.executable, "-c", CHILD, json.dumps(cfg)], stdout=subprocess.PIPE, text=True)
    try:
        line = owner.stdout.readline() if owner.stdout else ""
        server_pid = json.loads(line)["pid"]
        proc = psutil.Process(server_pid)
        assert proc.name().lower() == "llama-server.exe"
        assert proc.nice() == psutil.BELOW_NORMAL_PRIORITY_CLASS
        cmd = proc.cmdline()
        assert "--no-mmap" not in cmd and cmd[cmd.index("--device") + 1] == "none"
        owner.kill()
        owner.wait(10)
        assert _wait_dead(server_pid, 15)
    finally:
        if owner.poll() is None:
            owner.kill()
