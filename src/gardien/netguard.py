"""Garde réseau : refuse les connexions et les résolutions de nom vers l'extérieur / network guard.

**Où elle s'installe.** Au démarrage de chaque processus Python de l'application : fenêtre, serveur MCP, ligne de
commande (`gardien.cli.main`, et les lanceurs `packaging/entry_*.py` avant `freeze_support()`), et dans les
processus enfants lancés par `multiprocessing`, dont les processus de conversion de GDPRGuardian : `install()`
enveloppe la cible de chaque `Process.start()`, si bien que l'enfant installe la garde en dépliant sa cible, avant
d'en exécuter une ligne (depuis les sources comme dans les exécutables figés).

**Ce qu'elle refuse**, sauf vers l'ordinateur lui-même (127.0.0.0/8, ::1, « localhost ») :
- les connexions des prises Python : `connect`, `connect_ex`, et les envois UDP adressés (`sendto`, `sendmsg`) ;
- les résolutions de nom : `getaddrinfo`, `gethostbyname`, `gethostbyname_ex`, `gethostbyaddr`, `getnameinfo` ;
- asyncio sous Windows : la boucle « proactor » se connecte sans passer par `socket.connect` (`ConnectEx`) ;
  `IocpProactor.connect` et `IocpProactor.sendto` sont couverts dès le chargement de `asyncio.windows_events` ; la
  boucle « selector » passe par `socket.connect` ;
- en filet, un crochet d'audit (`sys.addaudithook`, impossible à retirer) refuse les mêmes opérations quand elles
  passent directement par le module C `_socket`.
Chaque tentative bloquée est comptée dans son processus (jamais son contenu). Une seule exception, explicite et
demandée par l'utilisateur : le téléchargement unique du modèle, dans `allow_network("motif")`, pour ce fil seulement.

**Ce qu'elle ne couvre pas** : le code natif qui ouvre ses propres connexions sans passer par Python (llama-server,
le runtime WebView2, une bibliothèque C, Rust ou .NET), un processus lancé autrement que par `multiprocessing`, un
enfant `multiprocessing` dont la classe remplace `run()` sans cible.

**Where it is installed.** When each Python process of the app starts (window, MCP server, command line, and the
launchers before `freeze_support()`), and in child processes started by `multiprocessing`, including GDPRGuardian's
conversion workers: `install()` wraps the target of every `Process.start()`, so the child installs the guard while
unpickling its target, before running any of it (from source and in the frozen executables).
**What it refuses**, except towards the computer itself: Python socket connections (`connect`, `connect_ex`,
addressed UDP `sendto`/`sendmsg`); name lookups (`getaddrinfo`, `gethostbyname[_ex]`, `gethostbyaddr`,
`getnameinfo`); asyncio's Windows proactor (`IocpProactor.connect`/`sendto`, which bypass `socket.connect`); and, as
a backstop, an audit hook refuses the same operations made directly through the `_socket` C module. Every blocked
attempt is counted in its own process (never its content). One explicit, user-requested exception: the one-time model
download, inside `allow_network("reason")`, for that thread only.
**What it does not cover**: native code opening its own connections without going through Python (llama-server, the
WebView2 runtime, a C, Rust or .NET library), a process started other than through `multiprocessing`, a
`multiprocessing` child whose class overrides `run()` without a target.
"""

from __future__ import annotations

import contextlib
import importlib.abc
import ipaddress
import multiprocessing.process as _mp_process
import socket
import sys
import threading
from collections.abc import Iterator
from typing import Any, NoReturn

_lock = threading.Lock()
_allowed = threading.local()
_state: dict[str, Any] = {"installed": False, "blocked": 0, "allowed_sessions": 0, "last_blocked_host": None}
_coverage = {"sockets": False, "dns": False, "children": False, "audit_hook": False, "asyncio_proactor": False}

_orig_connect = socket.socket.connect
_orig_connect_ex = socket.socket.connect_ex
_orig_sendto = socket.socket.sendto
_orig_sendmsg = getattr(socket.socket, "sendmsg", None)  # absent sous Windows / missing on Windows
_orig_getaddrinfo = socket.getaddrinfo
_orig_gethostbyname = socket.gethostbyname
_orig_gethostbyname_ex = socket.gethostbyname_ex
_orig_gethostbyaddr = socket.gethostbyaddr
_orig_getnameinfo = socket.getnameinfo
_orig_process_start = _mp_process.BaseProcess.start

_ASYNCIO_WINDOWS = "asyncio.windows_events"
_ENDPOINT_EVENTS = frozenset({"socket.connect", "socket.sendto", "socket.sendmsg"})
_NAME_EVENTS = frozenset({"socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"})
_AUDITED = _ENDPOINT_EVENTS | _NAME_EVENTS | {"socket.getnameinfo"}
NNBSP = chr(0x202F)  # espace fine insécable / narrow no-break space
_CONNECT_MESSAGE = (f"Gardien RGPD{NNBSP}: connexion vers Internet bloquée (l’application fonctionne sans Internet) / "
                    "connection to the Internet blocked (the application works without the Internet)")
_DNS_MESSAGE = (f"Gardien RGPD{NNBSP}: résolution de nom bloquée (l’application fonctionne sans Internet) / "
                "name lookup blocked (the application works without the Internet)")


class NetworkBlocked(PermissionError):
    """Connexion refusée : Gardien RGPD fonctionne hors ligne / connection refused: offline by design."""


# --- Décision / decision ---------------------------------------------------------------------------------------------

def _is_local(address: object, family: int) -> bool:
    if family == getattr(socket, "AF_UNIX", -1):
        return True
    host = address[0] if isinstance(address, tuple) and address else address
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    if not isinstance(host, str):
        return False
    if host.lower() in ("localhost",):
        return True
    try:
        ip = ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        return False  # un nom à résoudre n'est jamais local ici / a name to resolve is never local here
    return ip.is_loopback


def _allowed_now() -> bool:
    return getattr(_allowed, "depth", 0) > 0


def _refuse(host: object, message: str) -> NoReturn:
    with _lock:
        _state["blocked"] += 1
        _state["last_blocked_host"] = str(host)[:80]
    raise NetworkBlocked(message)


def _host_of(address: object) -> object:
    return address[0] if isinstance(address, tuple) and address else address


def _check(sock: Any, address: object) -> None:
    """Point de sortie : adresse de connexion ou d'envoi / endpoint: connect or send address."""
    if _allowed_now():
        return
    if not _is_local(address, getattr(sock, "family", socket.AF_INET)):
        _refuse(_host_of(address), _CONNECT_MESSAGE)


def _check_name(host: object) -> None:
    """Pas de requête DNS hors ligne : un nom de domaine ne quitte pas le poste / no DNS lookup when offline."""
    if _allowed_now() or host is None:
        return
    if not _is_local((host,), socket.AF_INET):
        _refuse(host.decode("ascii", "replace") if isinstance(host, bytes) else host, _DNS_MESSAGE)


# --- Prises et résolutions / sockets and lookups ---------------------------------------------------------------------

def _guarded_connect(self: socket.socket, address: object) -> None:
    _check(self, address)
    return _orig_connect(self, address)


def _guarded_connect_ex(self: socket.socket, address: object) -> int:
    _check(self, address)
    return _orig_connect_ex(self, address)


def _guarded_sendto(self: socket.socket, data: Any, *args: Any) -> int:
    """`sendto(data, address)` ou `sendto(data, flags, address)` : l'adresse est le dernier argument."""
    if args:
        _check(self, args[-1])
    return _orig_sendto(self, data, *args)


def _guarded_sendmsg(self: socket.socket, buffers: Any, *args: Any) -> int:
    """`sendmsg(buffers, ancdata, flags, address)` : l'adresse est le quatrième argument / 4th argument."""
    if len(args) >= 3 and args[2] is not None:
        _check(self, args[2])
    assert _orig_sendmsg is not None
    return _orig_sendmsg(self, buffers, *args)


def _guarded_getaddrinfo(host, *args, **kwargs):
    _check_name(host)
    return _orig_getaddrinfo(host, *args, **kwargs)


def _guarded_gethostbyname(hostname):
    _check_name(hostname)
    return _orig_gethostbyname(hostname)


def _guarded_gethostbyname_ex(hostname):
    _check_name(hostname)
    return _orig_gethostbyname_ex(hostname)


def _guarded_gethostbyaddr(ip_address):
    _check_name(ip_address)
    return _orig_gethostbyaddr(ip_address)


def _guarded_getnameinfo(sockaddr, flags):
    _check_name(_host_of(sockaddr))
    return _orig_getnameinfo(sockaddr, flags)


# --- Filet : crochet d'audit / backstop: audit hook -----------------------------------------------------------------

def _make_audit_hook():
    """Crochet d'audit autonome : il garde ses propres références, pour ne jamais casser le processus, même à
    l'arrêt de l'interpréteur. Self-contained audit hook: it keeps its own references so it never breaks the
    process, even at interpreter shutdown."""
    audited, endpoints, names = _AUDITED, _ENDPOINT_EVENTS, _NAME_EVENTS
    check, check_name, host_of, allowed, blocked = _check, _check_name, _host_of, _allowed, NetworkBlocked

    def hook(event: str, args: tuple) -> None:
        if event not in audited or getattr(allowed, "depth", 0) > 0:
            return
        try:
            if event in endpoints:
                if len(args) >= 2 and args[1] is not None:
                    check(args[0], args[1])
            elif event in names:
                if args:
                    check_name(args[0])
            elif args:  # socket.getnameinfo (sockaddr, flags)
                check_name(host_of(args[0]))
        except blocked:
            raise
        except Exception:  # jamais d'autre erreur depuis le crochet / never any other error from the hook
            return

    return hook


# --- asyncio, boucle « proactor » de Windows / asyncio Windows proactor loop -----------------------------------------

def _patch_proactor(module: Any) -> None:
    """`IocpProactor.connect` (ConnectEx, WSAConnect) et `.sendto` (WSASendTo) ne passent ni par `socket.connect` ni
    par l'audit : on les couvre ici / they bypass both `socket.connect` and the audit events: covered here."""
    proactor = getattr(module, "IocpProactor", None)
    if proactor is None or getattr(proactor.connect, "_gardien_guarded", False):
        return
    orig_connect, orig_sendto = proactor.connect, proactor.sendto

    def connect(self: Any, conn: Any, address: object) -> Any:
        _check(conn, address)
        return orig_connect(self, conn, address)

    def sendto(self: Any, conn: Any, buf: Any, flags: int = 0, addr: object = None) -> Any:
        if addr is not None:
            _check(conn, addr)
        return orig_sendto(self, conn, buf, flags, addr)

    connect._gardien_guarded = sendto._gardien_guarded = True  # type: ignore[attr-defined]
    proactor.connect, proactor.sendto = connect, sendto
    _coverage["asyncio_proactor"] = True


class _PatchingLoader(importlib.abc.Loader):
    """Chargeur d'origine, puis la garde posée sur le module / original loader, then the guard put on the module."""

    def __init__(self, loader: Any) -> None:
        self._loader = loader

    def create_module(self, spec: Any) -> Any:
        return self._loader.create_module(spec)

    def exec_module(self, module: Any) -> None:
        self._loader.exec_module(module)
        _patch_proactor(module)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._loader, name)


class _AsyncioFinder(importlib.abc.MetaPathFinder):
    """Couvre `asyncio.windows_events` dès son chargement, sans l'importer d'avance (les processus de conversion
    n'en ont pas besoin). Covers `asyncio.windows_events` as soon as it loads, without importing it ahead."""

    def find_spec(self, fullname: str, path: Any, target: Any = None) -> Any:
        if fullname != _ASYNCIO_WINDOWS:
            return None
        for finder in sys.meta_path:
            if finder is self or not hasattr(finder, "find_spec"):
                continue
            spec = finder.find_spec(fullname, path, target)
            if spec is not None:
                if spec.loader is not None:
                    spec.loader = _PatchingLoader(spec.loader)
                return spec
        return None


# --- Processus enfants / child processes ------------------------------------------------------------------------------

def _child_target() -> _GuardedTarget:
    """Appelé par pickle dans l'enfant, avant de déplier la vraie cible / called by pickle in the child first."""
    install()
    return _GuardedTarget(None)


class _GuardedTarget:
    """Cible d'un processus enfant qui installe la garde en premier / child process target installing the guard first.

    Dépliée dans l'enfant, elle appelle `_child_target()` (garde installée) avant même de charger le module de la
    vraie cible, transmise ensuite comme état. Unpickled in the child, it calls `_child_target()` (guard installed)
    before the real target's module is even loaded; the target comes afterwards, as state.
    """

    __slots__ = ("target",)

    def __init__(self, target: Any) -> None:
        self.target = target

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        install()  # sans effet si déjà fait (fork, dépliage) / no-op when already done (fork, unpickling)
        return self.target(*args, **kwargs)

    def __reduce__(self) -> tuple:
        return (_child_target, (), self.target)

    def __setstate__(self, state: Any) -> None:
        self.target = state


def _guarded_start(self: _mp_process.BaseProcess) -> None:
    target = getattr(self, "_target", None)
    if target is not None and not isinstance(target, _GuardedTarget):
        self._target = _GuardedTarget(target)  # type: ignore[attr-defined]
    return _orig_process_start(self)


# --- API -------------------------------------------------------------------------------------------------------------

def install() -> None:
    """Active la garde dans ce processus et ses futurs enfants (idempotent) / enable the guard here and in future
    children (idempotent)."""
    with _lock:
        if _state["installed"]:
            return
        socket.socket.connect = _guarded_connect  # type: ignore[method-assign]
        socket.socket.connect_ex = _guarded_connect_ex  # type: ignore[method-assign]
        socket.socket.sendto = _guarded_sendto  # type: ignore[method-assign,assignment]
        if _orig_sendmsg is not None:
            socket.socket.sendmsg = _guarded_sendmsg  # type: ignore[method-assign,assignment]
        _coverage["sockets"] = True
        socket.getaddrinfo = _guarded_getaddrinfo  # type: ignore[assignment]
        socket.gethostbyname = _guarded_gethostbyname  # type: ignore[assignment]
        socket.gethostbyname_ex = _guarded_gethostbyname_ex  # type: ignore[assignment]
        socket.gethostbyaddr = _guarded_gethostbyaddr  # type: ignore[assignment]
        socket.getnameinfo = _guarded_getnameinfo  # type: ignore[assignment]
        _coverage["dns"] = True
        _mp_process.BaseProcess.start = _guarded_start  # type: ignore[method-assign]
        _coverage["children"] = True
        sys.addaudithook(_make_audit_hook())
        _coverage["audit_hook"] = True
        if sys.platform == "win32":
            module = sys.modules.get(_ASYNCIO_WINDOWS)
            if module is not None:
                _patch_proactor(module)
            else:
                sys.meta_path.insert(0, _AsyncioFinder())
        _state["installed"] = True


@contextlib.contextmanager
def allow_network(reason: str) -> Iterator[None]:
    """Autorise le réseau pour ce fil seulement, le temps du bloc / allow network for this thread, for the block."""
    if not reason:
        raise ValueError("un motif est obligatoire / a reason is required")
    _allowed.depth = getattr(_allowed, "depth", 0) + 1
    with _lock:
        _state["allowed_sessions"] += 1
    try:
        yield
    finally:
        _allowed.depth -= 1


def status() -> dict:
    with _lock:
        return dict(_state)


def coverage() -> dict:
    """Ce que la garde couvre dans ce processus / what the guard covers in this process."""
    with _lock:
        return dict(_coverage)


def probe() -> dict:
    """Vérifie la garde de ce processus sans rien envoyer : une connexion TCP, un envoi UDP et deux résolutions vers
    des adresses de documentation (RFC 5737) et `example.com`, chacune refusée avant toute émission. Sans garde, rien
    n'est tenté. Sert à `selftest`, ici et dans un processus de conversion.
    Checks this process's guard without sending anything: a TCP connection, a UDP send and two lookups towards
    documentation addresses and `example.com`, each refused before anything is sent. Without the guard, nothing is
    attempted. Used by `selftest`, here and in a conversion process."""
    result: dict[str, Any] = {"installed": bool(_state["installed"]), "coverage": coverage(), "connect_blocked": False,
                              "udp_blocked": False, "dns_blocked": False, "gethostbyname_blocked": False}
    if not result["installed"]:
        return result
    before = _state["blocked"]

    def refused(action: Any) -> bool:
        try:
            action()
        except NetworkBlocked:
            return True
        except OSError:
            return False
        return False

    def connect() -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(1)
            s.connect(("192.0.2.1", 443))  # TEST-NET-1, jamais routée / never routed

    def udp() -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.sendto(b"\0", ("198.51.100.1", 9))  # TEST-NET-2

    result["connect_blocked"] = refused(connect)
    result["udp_blocked"] = refused(udp)
    result["dns_blocked"] = refused(lambda: socket.getaddrinfo("example.com", 443))
    result["gethostbyname_blocked"] = refused(lambda: socket.gethostbyname("example.com"))
    result["counted"] = _state["blocked"] - before
    result["ok"] = all(result[k] for k in ("connect_blocked", "udp_blocked", "dns_blocked", "gethostbyname_blocked"))
    return result
