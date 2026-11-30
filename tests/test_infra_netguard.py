"""Garde réseau : UDP, résolutions, module C `_socket`, asyncio, processus de conversion / network guard coverage.

Aucune connexion n'est émise : les adresses visées sont des adresses de documentation (RFC 5737) et `example.com`,
refusées avant tout envoi ; les connexions autorisées restent sur 127.0.0.1.
Nothing is sent: targets are documentation addresses and `example.com`, refused before sending; allowed connections
stay on 127.0.0.1.
"""

from __future__ import annotations

import asyncio
import json
import multiprocessing.process
import socket
import subprocess
import sys

import pytest

from gardien import netguard

WINDOWS = sys.platform == "win32"


@pytest.fixture(autouse=True)
def _guard() -> None:
    netguard.install()


def _loopback_udp() -> socket.socket:
    srv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    srv.bind(("127.0.0.1", 0))
    return srv


def test_udp_send_to_internet_is_blocked_and_loopback_allowed() -> None:
    before = netguard.status()["blocked"]
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        with pytest.raises(netguard.NetworkBlocked):
            s.sendto(b"x", ("192.0.2.1", 9))
        with pytest.raises(netguard.NetworkBlocked):
            s.sendto(b"x", 0, ("198.51.100.7", 53))  # forme avec drapeaux / flags form
        with pytest.raises(netguard.NetworkBlocked):
            s.connect(("203.0.113.5", 53))  # UDP « connecté » / connected UDP
        srv = _loopback_udp()
        try:
            s.sendto(b"ok", srv.getsockname())
            srv.settimeout(2)
            assert srv.recvfrom(16)[0] == b"ok"
        finally:
            srv.close()
    assert netguard.status()["blocked"] == before + 3


@pytest.mark.parametrize("call", [
    lambda: socket.gethostbyname("example.com"),
    lambda: socket.gethostbyname_ex("example.com"),
    lambda: socket.gethostbyaddr("192.0.2.1"),
    lambda: socket.getnameinfo(("192.0.2.1", 443), 0),
    lambda: socket.getaddrinfo(b"example.com", 443),
], ids=["gethostbyname", "gethostbyname_ex", "gethostbyaddr", "getnameinfo", "getaddrinfo-bytes"])
def test_every_name_lookup_function_is_blocked(call) -> None:
    before = netguard.status()["blocked"]
    with pytest.raises(netguard.NetworkBlocked):
        call()
    assert netguard.status()["blocked"] == before + 1


def test_getfqdn_is_refused_quietly() -> None:
    """`getfqdn` avale l'erreur et rend le nom tel quel : la recherche inverse est quand même refusée et comptée.
    `getfqdn` swallows the error and returns the name as is: the reverse lookup is still refused and counted."""
    before = netguard.status()["blocked"]
    assert socket.getfqdn("example.com") == "example.com"
    assert netguard.status()["blocked"] == before + 1


def test_local_names_still_resolve() -> None:
    assert socket.gethostbyname("localhost").startswith("127.")
    assert socket.gethostbyname("127.0.0.1") == "127.0.0.1"
    assert socket.getaddrinfo("localhost", 80)
    assert socket.getnameinfo(("127.0.0.1", 80), socket.NI_NUMERICHOST)[0] == "127.0.0.1"


def test_raw_socket_module_is_caught_by_the_audit_hook() -> None:
    """`_socket` (module C) contourne les méthodes Python : le crochet d'audit le rattrape / audit hook catches it."""
    import _socket

    assert netguard.coverage()["audit_hook"] is True
    raw = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
    raw.settimeout(1)
    try:
        with pytest.raises(netguard.NetworkBlocked):
            raw.connect(("192.0.2.1", 443))
    finally:
        raw.close()
    udp = _socket.socket(_socket.AF_INET, _socket.SOCK_DGRAM)
    try:
        with pytest.raises(netguard.NetworkBlocked):
            udp.sendto(b"x", ("192.0.2.1", 9))
    finally:
        udp.close()
    for lookup in (lambda: _socket.getaddrinfo("example.com", 80), lambda: _socket.gethostbyname("example.com"),
                   lambda: _socket.gethostbyaddr("192.0.2.1")):
        with pytest.raises(netguard.NetworkBlocked):
            lookup()
    # Le bouclage passe toujours, même par `_socket` / loopback still works, even through `_socket`.
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen()
    raw = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
    try:
        raw.connect(srv.getsockname())
    finally:
        raw.close()
        srv.close()


def test_allow_network_also_opens_the_audit_hook_for_this_thread_only() -> None:
    import _socket

    with netguard.allow_network("test"):
        _socket.getaddrinfo("localhost", 80)  # autorisé / allowed
    with pytest.raises(netguard.NetworkBlocked):
        _socket.getaddrinfo("example.com", 80)


async def _asyncio_probes() -> dict:
    loop = asyncio.get_running_loop()
    out: dict[str, str] = {}

    async def attempt(name: str, coro) -> None:
        try:
            await coro
            out[name] = "open"
        except netguard.NetworkBlocked:
            out[name] = "blocked"
        except OSError as exc:
            out[name] = type(exc).__name__

    s = socket.socket()
    s.setblocking(False)
    await attempt("sock_connect", asyncio.wait_for(loop.sock_connect(s, ("192.0.2.1", 443)), 2))
    s.close()
    await attempt("open_connection", asyncio.wait_for(asyncio.open_connection("192.0.2.1", 443), 2))
    u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    u.setblocking(False)
    await attempt("sock_sendto", asyncio.wait_for(loop.sock_sendto(u, b"x", ("192.0.2.1", 9)), 2))
    u.close()
    await attempt("datagram_remote", asyncio.wait_for(loop.create_datagram_endpoint(
        asyncio.DatagramProtocol, remote_addr=("192.0.2.1", 9)), 2))
    # Le bouclage reste ouvert / loopback stays open.
    server = await asyncio.start_server(lambda r, w: w.close(), "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    _, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.close()
    server.close()
    out["loopback"] = "open"
    return out


@pytest.mark.parametrize("loop_kind", ["proactor", "selector"])
def test_asyncio_connects_and_sends_are_blocked(loop_kind: str) -> None:
    if loop_kind == "proactor" and not WINDOWS:
        pytest.skip("boucle proactor : Windows seulement / Windows only")
    factory = asyncio.ProactorEventLoop if loop_kind == "proactor" else asyncio.SelectorEventLoop
    loop = factory()
    try:
        out = loop.run_until_complete(_asyncio_probes())
    finally:
        loop.close()
    assert out == {"sock_connect": "blocked", "open_connection": "blocked", "sock_sendto": "blocked",
                   "datagram_remote": "blocked", "loopback": "open"}, out
    if WINDOWS:
        assert netguard.coverage()["asyncio_proactor"] is True


def test_asyncio_imported_after_install_is_covered_too() -> None:
    """Chemin réel de l'application : la garde d'abord, asyncio ensuite / the app's real order: guard, then asyncio."""
    code = (
        "import sys, json\n"
        "assert 'asyncio' not in sys.modules\n"
        "from gardien import netguard\n"
        "netguard.install()\n"
        "import asyncio, socket\n"
        "async def main():\n"
        "    try:\n"
        "        await asyncio.wait_for(asyncio.open_connection('192.0.2.1', 443), 2)\n"
        "        return 'open'\n"
        "    except netguard.NetworkBlocked:\n"
        "        return 'blocked'\n"
        "    except OSError as exc:\n"
        "        return type(exc).__name__\n"
        "print(json.dumps({'result': asyncio.run(main()), 'coverage': netguard.coverage()}))\n"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout.strip().splitlines()[-1])
    assert out["result"] == "blocked"
    assert out["coverage"]["asyncio_proactor"] is WINDOWS


def _probe_in_fresh_worker() -> dict:
    """Sonde dans un vrai processus de conversion de GDPRGuardian, neuf / probe in a fresh, real conversion worker."""
    from gdprguardian.convert._sandbox import SandboxConfig, WorkerPool

    pool = WorkerPool(SandboxConfig(max_idle_workers=0, max_jobs_per_worker=1, memory_mb=0), single_use=True)
    try:
        return pool.call("gardien.netguard:probe", None, (), 120.0)
    finally:
        pool.shutdown()


def test_conversion_worker_has_the_guard() -> None:
    probe = _probe_in_fresh_worker()
    assert probe["installed"] is True, probe
    assert probe["ok"] is True and probe["counted"] == 4, probe
    assert probe["coverage"]["children"] and probe["coverage"]["audit_hook"], probe


def test_conversion_worker_without_the_child_hook_would_be_unguarded(monkeypatch: pytest.MonkeyPatch) -> None:
    """Témoin : sans l'enveloppe de `Process.start`, le processus de conversion n'a pas la garde (le défaut corrigé),
    et la sonde ne tente alors rien. Control: without the `Process.start` wrapper the worker has no guard (the fixed
    defect), and the probe then attempts nothing."""
    monkeypatch.setattr(multiprocessing.process.BaseProcess, "start", netguard._orig_process_start)
    probe = _probe_in_fresh_worker()
    assert probe["installed"] is False and "counted" not in probe


def test_spawned_child_installs_the_guard_before_loading_its_target() -> None:
    """Dépliage : `_child_target()` (garde) passe avant le module de la vraie cible / guard before the target module."""
    import pickle

    wrapped = netguard._GuardedTarget(json.dumps)
    data = pickle.dumps(wrapped)
    assert data.index(b"_child_target") < data.index(b"dumps")
    clone = pickle.loads(data)
    assert clone.target is json.dumps and clone("x") == '"x"'
