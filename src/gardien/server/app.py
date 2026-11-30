"""API HTTP locale, flux d'événements et interface / local HTTP API, event stream and UI (SPEC §6, §7).

Sécurité (le serveur n'écoute que 127.0.0.1, sur un port libre) :
- la fenêtre ouvre `/?k=<clé de lancement>` ; une clé valide pose le cookie `gardien_session_<port>` (HttpOnly,
  SameSite=Strict) puis redirige vers `/` ; chaque appel `/api/*` exige ce cookie ;
- chaque connexion doit venir d'un processus du même compte Windows que le serveur (table TCP du système : le
  processus qui a ouvert la connexion du client). Les cookies ne séparent pas les ports : en mode navigateur, la page
  d'un autre utilisateur de l'ordinateur servie sur 127.0.0.1 recevrait notre cookie ; ce contrôle le rend inutile
  hors de la session de l'utilisateur. Limite : un programme lancé sous le même compte Windows n'est pas arrêté
  (il peut de toute façon lire les fichiers de l'utilisateur) ;
- l'en-tête `Host` doit valoir `127.0.0.1:<port>` (contre le DNS rebinding) et, pour toute écriture, `Origin` doit
  valoir `http://127.0.0.1:<port>` (contre les requêtes forgées depuis une autre page) ;
- en-têtes stricts partout (CSP, nosniff, no-referrer, no-store pour l'API) ; erreurs `{"error": {code, fr, en}}`,
  sans jamais recopier une valeur reçue ;
- les chemins reçus passent par `winutil.check_local_path` (aucun partage ni lecteur réseau, aucun accès disque avant) ;
- les fichiers déposés dans la fenêtre sont lus en mémoire, jamais écrits en clair dans un dossier temporaire.
Security (the server listens on 127.0.0.1 only, on a free port): launch key → HttpOnly SameSite=Strict session
cookie `gardien_session_<port>` required by every `/api/*` call; every connection must come from a process of the
server's own Windows account (cookies do not isolate ports: in browser mode another local user's page on 127.0.0.1
would receive our cookie; this check makes it useless outside the user's session; a program running under the same
account is not stopped); `Host` must be `127.0.0.1:<port>` (DNS rebinding) and writes need
`Origin: http://127.0.0.1:<port>` (forged cross-site requests); strict headers everywhere; errors never echo input;
received paths go through `winutil.check_local_path`; dropped files are read in memory, never written in clear to a
temporary folder.

Rien n'est journalisé du contenu, des noms de fichier ni des chemins ; le journal d'accès d'uvicorn est coupé (les
adresses portent la clé de lancement). Nothing about content, file names or paths is logged; uvicorn's access log is
off (URLs carry the launch key).
"""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import json
import logging
import os
import re
import secrets
import socket
import threading
import time
import urllib.parse
from collections import deque
from collections.abc import AsyncIterator, Callable
from pathlib import Path, PurePath, PureWindowsPath
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import cookie_parser

from .. import APP_NAME, APP_NAME_EN, __version__, config, report, taxonomy
from ..events import BUS, EventBus
from . import latest_evaluation, network_status

log = logging.getLogger("gardien.server")

HOST = "127.0.0.1"
COOKIE_PREFIX = "gardien_session"
INSTANCE_HEADER = "x-gardien-instance"
CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; "
       "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
MAX_JSON_BYTES = 80 * 1024 * 1024  # un texte collé de 50 Mo, échappé en JSON / a 50 MB pasted text, JSON-escaped
MAX_UPLOAD_FILES = 20
MAX_UPLOAD_TOTAL = 256 * 1024 * 1024
MAX_PATHS = 100
NETWORK_INTERVAL_S = 5.0
PING_INTERVAL_S = 15.0
NNBSP = chr(0x202F)
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".mjs": "text/javascript; "
    "charset=utf-8", ".css": "text/css; charset=utf-8", ".json": "application/json", ".map": "application/json",
    ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
    ".webp": "image/webp", ".ico": "image/x-icon", ".woff2": "font/woff2", ".woff": "font/woff",
    ".ttf": "font/ttf", ".txt": "text/plain; charset=utf-8", ".webmanifest": "application/manifest+json",
}
_SECURITY_HEADERS = (
    (b"content-security-policy", CSP.encode()),
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
    (b"x-frame-options", b"DENY"),
    (b"cross-origin-opener-policy", b"same-origin"),
    (b"cross-origin-resource-policy", b"same-origin"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=(), payment=(), usb=()"),
)


# --- Erreurs / errors -----------------------------------------------------------------------------------------------

class ApiError(Exception):
    """Erreur d'API, message bilingue sûr / API error, safe bilingual message.

    `errors` (contrat C13) : liste par fichier [{index, code, fr, en}] d'un ajout de plusieurs fichiers refusé en
    entier ; absente sinon. C13: per-file list of a multi-file import refused in full; absent otherwise."""

    def __init__(self, status: int, code: str, fr: str, en: str, errors: list[dict] | None = None) -> None:
        super().__init__(code)
        self.status, self.code, self.fr, self.en = status, code, fr, en
        self.errors = errors


def error_body(code: str, fr: str, en: str, errors: list[dict] | None = None) -> dict:
    body: dict[str, Any] = {"code": code, "fr": fr, "en": en}
    if errors is not None:
        body["errors"] = errors
    return {"error": body}


def error_response(status: int, code: str, fr: str, en: str, errors: list[dict] | None = None) -> JSONResponse:
    return JSONResponse(error_body(code, fr, en, errors), status_code=status)


def _err_not_found() -> ApiError:
    return ApiError(404, "not_found", "Document introuvable", "Document not found")


def _err_invalid(what_fr: str = "Requête invalide", what_en: str = "Invalid request") -> ApiError:
    return ApiError(400, "invalid_request", what_fr, what_en)


def _status_for(exc: Exception) -> int:
    status = getattr(exc, "http_status", None)
    return int(status) if isinstance(status, int) and 400 <= status < 600 else 400


def _from_exception(exc: Exception) -> JSONResponse:
    """Erreur connue d'un module de l'application → réponse / known application error → response."""
    from ..engine import EngineError
    from ..settings import SettingsError, describe_error

    if isinstance(exc, ApiError):
        return error_response(exc.status, exc.code, exc.fr, exc.en, exc.errors)
    if isinstance(exc, EngineError):  # PipelineError en hérite / PipelineError inherits from it
        return error_response(_status_for(exc), exc.code, exc.fr, exc.en)
    if isinstance(exc, SettingsError) or type(exc).__name__ == "ValidationError":
        body = describe_error(exc)  # type: ignore[arg-type]
        return error_response(400, body["code"], body["fr"], body["en"])
    code = getattr(exc, "code", None)
    fr, en = getattr(exc, "fr", None), getattr(exc, "en", None)
    if isinstance(code, str) and isinstance(fr, str) and isinstance(en, str):
        name = type(exc).__name__
        status = getattr(exc, "http_status", None)
        if not isinstance(status, int):
            status = {"StoreError": 400 if code == "invalid_id" else 500, "RuntimeStartError": 503,
                      "FeedbackError": 400}.get(name, 409)
            if name == "ModelError":
                status = {"busy": 409, "not_found": 404, "unknown_model": 400, "checksum_mismatch": 422,
                          "disk_full": 507}.get(code, 409)
        return error_response(int(status), code, fr, en)
    log.error("erreur interne / internal error: %s", type(exc).__name__)
    return error_response(500, "internal_error", "Erreur interne de l’application",
                          "Internal application error")


# --- Garde HTTP (ASGI) / HTTP guard -----------------------------------------------------------------------------

def cookie_name(port: int) -> str:
    """Nom du cookie de session, propre au port : deux instances ne se l'écrasent pas / per-port session cookie name."""
    return f"{COOKIE_PREFIX}_{int(port)}"


_me_lock = threading.Lock()
_me: dict[str, str | None] = {}


def _own_account() -> str | None:
    with _me_lock:
        if "user" not in _me:
            try:
                import psutil

                _me["user"] = psutil.Process().username()
            except Exception:
                _me["user"] = None
        return _me["user"]


def peer_account(client_ip: str, client_port: int, server_port: int) -> str | None:
    """Compte Windows du processus qui a ouvert la connexion `client_ip:client_port` → `127.0.0.1:server_port`
    (table TCP du système, sans droit d'administrateur), ou None s'il est introuvable ou illisible (le compte d'un
    autre utilisateur ne se lit pas : refus) / Windows account of the process that opened the client side of the
    connection, or None when not found or unreadable (another user's account cannot be read: refused)."""
    import psutil

    for conn in psutil.net_connections(kind="tcp4"):
        laddr, raddr = conn.laddr, conn.raddr
        if not laddr or not raddr or laddr.port != client_port or raddr.port != server_port:
            continue
        if laddr.ip != client_ip or raddr.ip != HOST:
            continue
        if not conn.pid:
            return None
        try:
            return psutil.Process(conn.pid).username()
        except psutil.Error:
            return None
    return None


class PeerCheck:
    """La connexion vient-elle d'un processus du compte Windows du serveur ? / does the connection come from a
    process of the server's Windows account? Vérifié à chaque requête (une connexion établie ne change pas de
    propriétaire ; un résultat gardé par adresse pourrait servir à un autre processus qui reprend le port)."""

    def __init__(self, server_port: int, *, account_of: Callable[[str, int, int], str | None] | None = None,
                 own_account: Callable[[], str | None] | None = None) -> None:
        self.server_port = int(server_port)
        self._account_of = account_of or peer_account
        self._own = own_account or _own_account
        self._warned = False

    def __call__(self, client: Any) -> bool:
        try:
            ip, port = str(client[0]), int(client[1])
        except (TypeError, ValueError, IndexError):
            return False
        me = self._own()
        try:
            other = self._account_of(ip, port, self.server_port)
        except Exception as exc:
            if not self._warned:
                self._warned = True
                log.warning("propriétaire de la connexion illisible / connection owner unreadable: %s",
                            type(exc).__name__)
            return False
        return bool(me) and other is not None and other.casefold() == me.casefold()


class _Guard:
    """Compte de l'appelant, Host, session, Origin et en-têtes de sécurité pour chaque requête / caller's account,
    Host, session, Origin, headers."""

    def __init__(self, app: Any, *, host: str, origin: str, session_ok: Callable[[str | None], bool],
                 cookie: str, peer_ok: Callable[[Any], bool] | None) -> None:
        self.app = app
        self.host = host
        self.origin = origin
        self.session_ok = session_ok
        self.cookie = cookie
        self.peer_ok = peer_ok

    async def __call__(self, scope: dict, receive: Callable, send: Callable) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path: str = scope.get("path") or "/"
        is_api = path == "/api" or path.startswith("/api/")
        method = str(scope.get("method") or "GET").upper()

        async def send_with_headers(message: dict) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers") or [])
                names = {k.lower() for k, _v in headers}
                for key, value in _SECURITY_HEADERS:
                    if key not in names:
                        headers.append((key, value))
                if is_api and b"cache-control" not in names:
                    headers.append((b"cache-control", b"no-store"))
                message = {**message, "headers": headers}
            await send(message)

        headers = Headers(scope=scope)
        refusal: JSONResponse | None = None
        if self.peer_ok is not None and not await asyncio.to_thread(self.peer_ok, scope.get("client")):
            refusal = error_response(403, "peer_refused", f"Connexion refusée{NNBSP}: elle ne vient pas de votre "
                                     "session Windows", "Connection refused: it does not come from your Windows "
                                     "session")
        elif headers.get("host") != self.host:
            refusal = error_response(400, "bad_host", "Adresse refusée", "Address refused")
        elif is_api:
            cookie = cookie_parser(headers.get("cookie", "")).get(self.cookie)
            if not self.session_ok(cookie):
                refusal = error_response(401, "unauthorized", f"Session expirée{NNBSP}: rouvrez Gardien RGPD Local",
                                         "Session expired: open GDPR Guardian Local again")
            elif method not in SAFE_METHODS and headers.get("origin") != self.origin:
                refusal = error_response(403, "bad_origin", "Origine de la requête refusée", "Request origin refused")
        elif path.startswith("/_instance/"):
            origin = headers.get("origin")
            if origin is not None and origin != self.origin:
                refusal = error_response(403, "bad_origin", "Origine de la requête refusée", "Request origin refused")
        if refusal is not None:
            await refusal(scope, receive, send_with_headers)
            return
        await self.app(scope, receive, send_with_headers)


# --- Pages fixes / fixed pages ------------------------------------------------------------------------------------

_PAGE_STYLE = ("body{font:18px/1.55 system-ui,'Segoe UI',sans-serif;background:#f3f4f6;color:#0e1116;margin:0;"
               "display:grid;place-items:center;min-height:100vh}main{max-width:36em;margin:16px;padding:32px;"
               "background:#fff;border:1px solid #dde0e5}h1{font-size:24px;margin:0 0 16px}p{margin:0 0 12px}"
               "@media (prefers-color-scheme:dark){body{background:#0b0d10;color:#e9ecef}main{background:#121519;"
               "border-color:#272c33}}")


def _page(title: str, paragraphs: list[tuple[str, str]]) -> str:
    body = "".join(f'<p lang="{lang}">{text}</p>' for lang, text in paragraphs)
    return (f'<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width, initial-scale=1"><meta name="referrer" content="no-referrer">'
            f"<title>{title}</title><style>{_PAGE_STYLE}</style></head><body><main><h1>{title}</h1>{body}</main>"
            "</body></html>")


SESSION_PAGE = _page(APP_NAME, [
    ("fr", "Cette page s’ouvre depuis l’application, pas directement dans un navigateur. Fermez cet onglet et "
           "rouvrez Gardien RGPD Local."),
    ("en", "This page opens from the application, not directly in a browser. Close this tab and open GDPR Guardian "
           "Local again."),
])
NO_UI_PAGE = _page(APP_NAME, [
    ("fr", f"L’interface n’est pas construite{NNBSP}: lancez «{NNBSP}npm run build{NNBSP}» dans le dossier "
           "frontend. L’API fonctionne déjà."),
    ("en", "The interface is not built: run \"npm run build\" in the frontend folder. The API already works."),
])


# --- Services (injectables pour les tests) / services (injectable for tests) -----------------------------------

class Services:
    """Accès paresseux aux modules lourds / lazy access to heavy modules."""

    def __init__(self, *, pipeline: Any = None, analyzer: Any = None, runtime: Any = None, models: Any = None,
                 bus: EventBus | None = None) -> None:
        self._pipeline = pipeline
        self._analyzer = analyzer
        self._runtime = runtime
        self._models = models
        self.bus = bus if bus is not None else (getattr(pipeline, "bus", None) or BUS)
        self._lock = threading.Lock()
        self._versions: dict | None = None

    @property
    def pipeline(self) -> Any:
        with self._lock:
            if self._pipeline is None:
                from ..pipeline import get_pipeline

                self._pipeline = get_pipeline()
            return self._pipeline

    @property
    def library(self) -> Any:
        return self.pipeline.library

    @property
    def runtime(self) -> Any:
        if self._runtime is None:
            from ..llm import runtime as _runtime

            self._runtime = _runtime.RUNTIME
        return self._runtime

    @property
    def models(self) -> Any:
        if self._models is None:
            from ..llm import models as _models

            self._models = _models.MODELS_MANAGER
        return self._models

    @property
    def analyzer(self) -> Any:
        if self._analyzer is None:
            from .. import risk

            self._analyzer = risk.ANALYZER
        return self._analyzer

    def engine_versions(self) -> dict:
        if self._versions is None:
            engine = getattr(self.pipeline, "engine", None)
            if engine is None:
                from ..engine import ENGINE as engine
            self._versions = dict(engine.versions())
        return dict(self._versions)

    def models_status(self) -> dict:
        status = dict(self.models.status())
        status.setdefault("catalog", status.get("catalogue"))
        return status


# --- Lecture des corps / body reading -------------------------------------------------------------------------------

async def _read_body(request: Request, limit: int) -> bytes:
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > limit:
        raise ApiError(413, "request_too_large", "Envoi trop volumineux", "Request too large")
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > limit:
            raise ApiError(413, "request_too_large", "Envoi trop volumineux", "Request too large")
    return bytes(body)


async def json_body(request: Request, *, limit: int = MAX_JSON_BYTES) -> dict:
    raw = await _read_body(request, limit)
    if not raw.strip():
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        raise _err_invalid("JSON invalide", "Invalid JSON") from None
    if not isinstance(data, dict):
        raise _err_invalid("Objet JSON attendu", "JSON object expected")
    return data


async def read_multipart(request: Request) -> list[tuple[str, bytes]]:
    """Fichiers d'un envoi multipart, en mémoire seulement / files of a multipart upload, in memory only.

    Champs acceptés : `files[]`, `files`, `file`. Au plus 20 fichiers de 50 Mo (256 Mo en tout).
    Accepted fields: `files[]`, `files`, `file`. At most 20 files of 50 MB (256 MB in all).
    """
    from python_multipart.multipart import MultipartParser, parse_options_header

    from ..engine import MAX_BYTES

    _ctype, params = parse_options_header(request.headers.get("content-type", ""))
    boundary = params.get(b"boundary")
    if not boundary:
        raise _err_invalid("Envoi de fichiers invalide", "Invalid file upload")
    files: list[tuple[str, bytes]] = []
    state: dict[str, Any] = {"name": b"", "value": b"", "headers": {}, "data": bytearray(), "too_large": False,
                             "too_many": False}

    def on_part_begin() -> None:
        state["headers"], state["data"] = {}, bytearray()

    def on_header_field(data: bytes, start: int, end: int) -> None:
        state["name"] += data[start:end]

    def on_header_value(data: bytes, start: int, end: int) -> None:
        state["value"] += data[start:end]

    def on_header_end() -> None:
        state["headers"][bytes(state["name"]).lower()] = bytes(state["value"])
        state["name"], state["value"] = b"", b""

    def on_part_data(data: bytes, start: int, end: int) -> None:
        if state["too_large"]:
            return
        state["data"] += data[start:end]
        if len(state["data"]) > MAX_BYTES:
            state["too_large"] = True
            state["data"] = bytearray()

    def on_part_end() -> None:
        _disp, opts = parse_options_header(state["headers"].get(b"content-disposition", b""))
        field = opts.get(b"name", b"").decode("utf-8", "replace")
        filename = opts.get(b"filename")
        if filename is None or field not in ("files[]", "files", "file"):
            return
        if len(files) >= MAX_UPLOAD_FILES:
            state["too_many"] = True
            return
        name = PureWindowsPath(filename.decode("utf-8", "replace")).name or "document"
        files.append((name, bytes(state["data"])))
        state["data"] = bytearray()

    parser = MultipartParser(boundary, {
        "on_part_begin": on_part_begin, "on_header_field": on_header_field, "on_header_value": on_header_value,
        "on_header_end": on_header_end, "on_part_data": on_part_data, "on_part_end": on_part_end})
    total = 0
    try:
        async for chunk in request.stream():
            total += len(chunk)
            if total > MAX_UPLOAD_TOTAL:
                raise ApiError(413, "request_too_large", "Envoi trop volumineux (256 Mo au plus)",
                               "Upload too large (256 MB at most)")
            parser.write(chunk)
            if state["too_large"]:
                raise ApiError(413, "document_too_large", "Fichier trop volumineux (50 Mo au plus)",
                               "File too large (50 MB at most)")
        parser.finalize()
    except ApiError:
        raise
    except Exception:
        raise _err_invalid("Envoi de fichiers invalide", "Invalid file upload") from None
    if state["too_many"]:
        raise ApiError(413, "too_many_files", f"Trop de fichiers à la fois ({MAX_UPLOAD_FILES} au plus)",
                       f"Too many files at once ({MAX_UPLOAD_FILES} at most)")
    return files


def _abs_local_path(value: Any, purpose: str = "import") -> Path:
    """Chemin absolu d'un disque local, normalisé ; partages, lecteurs réseau et chemins de périphérique refusés avant
    tout accès au disque (ils ouvriraient une connexion SMB ou WebDAV) / absolute local path, normalised; network
    shares, network drives and device paths refused before any disk access.

    `purpose` choisit ce que le message de `network_path` demande (contrat C9) : `import` (copier le fichier ou le
    glisser dans la fenêtre), `model` (le copier : un modèle ne se glisse pas), `export` (choisir un dossier local).
    `purpose` picks what the network_path message asks (C9): import, model or export."""
    from .. import winutil

    try:
        return winutil.check_local_path(value)
    except winutil.LocalPathError as exc:
        if exc.code == "network_path":
            fr, en = {"model": (winutil.NETWORK_MODEL_FR, winutil.NETWORK_MODEL_EN),
                      "export": (winutil.NETWORK_FOLDER_FR, winutil.NETWORK_FOLDER_EN)}.get(
                purpose, (winutil.NETWORK_PATH_FR, winutil.NETWORK_PATH_EN))
            raise ApiError(400, "network_path", fr, en) from None
        raise _err_invalid(exc.fr, exc.en) from None


def _int(value: Any, default: int, low: int, high: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number))


def _content_disposition(filename: str) -> str:
    ascii_name = re.sub(r"[^A-Za-z0-9._\-\[\] ]+", "_", filename).strip() or "export"
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{urllib.parse.quote(filename, safe='')}"


def _sse(event: dict) -> str:
    return "data: " + json.dumps(event, ensure_ascii=False, separators=(",", ":"), default=str) + "\n\n"


# --- Application -----------------------------------------------------------------------------------------------

def create_app(launch_key: str, port: int, *, pipeline: Any = None, analyzer: Any = None, runtime: Any = None,
               models: Any = None, bus: EventBus | None = None, dev: bool = False, instance_token: str | None = None,
               on_focus: Callable[[], None] | None = None, web_root: Path | None = None,
               peer_check: bool | Callable[[Any], bool] = True) -> FastAPI:
    """Application FastAPI de l'interface (SPEC §6) / the UI's FastAPI application.

    `launch_key` : clé de lancement (adresse `/?k=`) ; `port` : port d'écoute (pour Host, Origin et le nom du cookie).
    `peer_check` : contrôle du compte Windows de chaque connexion (True : `PeerCheck` ; False seulement pour les tests
    sans vraie connexion TCP ; ou une fonction `client → bool`). Les autres paramètres servent aux tests et à la fenêtre
    de bureau (signal « au premier plan » d'une seconde instance).
    `launch_key`: launch key (`/?k=` URL); `port`: listening port (Host, Origin, cookie name). `peer_check`: Windows
    account check of every connection (False only for tests without a real TCP connection). The others serve tests and
    the desktop window ("bring to front" signal from a second instance).
    """
    if not launch_key or len(launch_key) < 16:
        raise ValueError("clé de lancement trop courte / launch key too short")
    services = Services(pipeline=pipeline, analyzer=analyzer, runtime=runtime, models=models, bus=bus)
    session = secrets.token_urlsafe(32)
    host = f"{HOST}:{int(port)}"
    origin = f"http://{host}"
    cookie = cookie_name(port)
    peer_ok: Callable[[Any], bool] | None
    if peer_check is True:
        peer_ok = PeerCheck(int(port))
    elif callable(peer_check):
        peer_ok = peer_check
    else:
        peer_ok = None
    root_dir = Path(web_root) if web_root is not None else config.web_dir()

    def key_ok(value: str | None) -> bool:
        return bool(value) and hmac.compare_digest(str(value).encode("utf-8"), launch_key.encode("utf-8"))

    def session_ok(value: str | None) -> bool:
        return bool(value) and hmac.compare_digest(str(value).encode("utf-8"), session.encode("utf-8"))

    app = FastAPI(title=APP_NAME, version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.services = services
    app.state.port = int(port)
    app.state.dev = dev
    app.state.recent_exports = deque(maxlen=50)
    app.state.session_ok = session_ok
    app.state.cookie_name = cookie

    # -- erreurs / errors --
    @app.exception_handler(ApiError)
    async def _api_error(_request: Request, exc: ApiError) -> JSONResponse:
        return error_response(exc.status, exc.code, exc.fr, exc.en, exc.errors)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        if exc.status_code == 404:
            return error_response(404, "not_found", "Introuvable", "Not found")
        if exc.status_code == 405:
            return error_response(405, "method_not_allowed", "Méthode non permise", "Method not allowed")
        return error_response(exc.status_code, f"http_{exc.status_code}", "Requête refusée", "Request refused")

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_request: Request, _exc: RequestValidationError) -> JSONResponse:
        return error_response(400, "invalid_request", "Requête invalide", "Invalid request")

    @app.exception_handler(Exception)
    async def _any_error(_request: Request, exc: Exception) -> JSONResponse:
        return _from_exception(exc)

    def call(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """Appel d'un module ; ses erreurs connues deviennent des ApiError / calls a module, mapping its errors."""
        try:
            return fn(*args, **kwargs)
        except ApiError:
            raise
        except Exception as exc:
            response = _from_exception(exc)
            body = json.loads(response.body)["error"]
            raise ApiError(response.status_code, body["code"], body["fr"], body["en"]) from None

    async def acall(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        return await run_in_threadpool(call, fn, *args, **kwargs)

    def journal(action: str, **details: Any) -> None:
        with contextlib.suppress(Exception):
            services.library.journal(action, source="app", **details)

    def summary_or_404(doc_id: str) -> dict:
        summary = services.library.get(doc_id)
        if summary is None:
            raise _err_not_found()
        return summary

    # -- état / status --
    @app.get("/api/status")
    def get_status() -> dict:
        stats = services.library.stats()
        try:
            analyzer_info = services.analyzer.info()
        except Exception:
            analyzer_info = None
        return {
            "app": {"name": APP_NAME, "name_en": APP_NAME_EN, "version": __version__},
            "engine": services.engine_versions(),
            "llm": call(services.runtime.status),
            "models": call(services.models_status),
            "network": network_status(),
            "library": {"documents": int(stats.get("documents") or 0), "bytes": int(stats.get("bytes") or 0)},
            "data_dir": str(config.data_dir()),
            "portable": config.is_portable(),
            "storage": config.storage_status(),
            "analyzer": analyzer_info,
            "evaluation": latest_evaluation(),
            "dev": bool(dev),
        }

    @app.get("/api/taxonomy")
    def get_taxonomy(lang: str = "fr") -> dict:
        from ..engine import TAG_DESCRIPTIONS
        from ..settings import DISABLE_LABELS, DISABLEABLE

        lang = "en" if lang == "en" else "fr"
        seen: set[int] = set()
        engine_labels = []
        for label, desc in TAG_DESCRIPTIONS.items():
            if id(desc) in seen or label in taxonomy.BY_CODE or label == "PASSAGE":
                continue  # alias anglais ou second niveau / English alias or second level
            seen.add(id(desc))
            engine_labels.append({"label": label, "fr": desc["fr"], "en": desc["en"]})
        # Catégories que le mode personnalisé peut laisser visibles (valeurs de `disable`) / categories the custom
        # mode can leave visible (values of `disable`).
        disableable = [{"name": name, **DISABLE_LABELS[name]} for name in DISABLEABLE]
        return {"categories": taxonomy.as_public_dict(lang), "levels": taxonomy.LEVEL_LABELS,
                "version": taxonomy.TAXONOMY_VERSION, "engine_labels": engine_labels, "disableable": disableable}

    # -- réglages / settings --
    @app.get("/api/settings")
    def get_settings() -> dict:
        from ..settings import load_settings

        return load_settings().model_dump(mode="json")

    def _retention_of(settings: Any) -> tuple[bool, int]:
        return bool(settings.keep_original), int(settings.retention_days)

    @app.put("/api/settings")
    async def put_settings(request: Request) -> dict:
        """Contrat C6 : quand « Garder l'original » ou la durée de conservation change, elle s'applique tout de suite
        aux originaux déjà gardés (`pipeline.apply_retention`, qui efface ce qui est échu ; l'interface a demandé
        confirmation avant, avec GET /api/originals/impact). C6: a retention change applies at once to originals
        already kept (the UI asked for confirmation first, with GET /api/originals/impact)."""
        from ..settings import load_settings, save_settings

        patch = await json_body(request, limit=1024 * 1024)
        before = _retention_of(await acall(load_settings))
        value = await acall(save_settings, patch)
        journal("settings", keys=sorted(str(k) for k in patch))
        if _retention_of(value) != before:
            try:
                await acall(services.pipeline.apply_retention, value)
            except ApiError as exc:  # réglage enregistré ; la boucle de maintenance réessaiera / saved; retried later
                log.warning("conservation non appliquée tout de suite / retention not applied at once: %s", exc.code)
        return value.model_dump(mode="json")

    @app.get("/api/originals/impact")
    def get_originals_impact(keep_original: str | None = None, retention_days: str | None = None) -> dict:
        """Contrat C6 : ce que ces réglages feraient aux originaux déjà gardés s'ils étaient enregistrés : `kept`
        (originaux gardés aujourd'hui) et `erased_now` (ceux qui seraient effacés aussitôt). Paramètres validés comme
        les réglages. C6: what these settings would do to originals already kept: `kept` and `erased_now`."""
        from ..settings import Settings

        if keep_original is None or retention_days is None:
            raise _err_invalid("Paramètres keep_original et retention_days attendus",
                               "keep_original and retention_days parameters expected")
        chosen = call(Settings.model_validate, {"keep_original": keep_original, "retention_days": retention_days})
        days = int(chosen.retention_days) if chosen.keep_original else 0  # 0 : plus gardé / no longer kept
        impact = call(services.library.original_impact, days)
        return {"kept": int(impact.get("kept") or 0), "erased_now": int(impact.get("erased_now") or 0)}

    # -- documents --
    @app.get("/api/documents")
    def list_documents(q: str = "", status: str | None = None, risk: str | None = None, limit: int = 200,
                       offset: int = 0) -> dict:
        lib = services.library
        limit, offset = _int(limit, 200, 0, 1000), _int(offset, 0, 0, 10**9)
        query = (q or "")[:200]
        return {"items": lib.list(query=query, status=status, risk=risk, limit=limit, offset=offset),
                "total": lib.count(query=query, status=status, risk=risk)}

    def _import_items(ids: list[str], errors: list[dict]) -> dict:
        items = [s for s in (services.library.get(i) for i in ids) if s is not None]
        out: dict[str, Any] = {"items": items}
        if errors:
            out["errors"] = errors
        return out

    def _import_many(jobs: list[Callable[[], str]]) -> dict:
        """Ajout de fichiers un par un. Au moins un ajouté : 200, `items` et, s'il y a des refus, `errors`. Aucun
        ajouté : l'erreur du premier refus (statut et code) ; pour plusieurs fichiers, son corps porte aussi la liste
        par fichier `errors` [{index, code, fr, en}] (contrat C13), y compris pour un chemin refusé par son contrôle
        (réseau, relatif : contrat C18). Files added one by one. At least one added: 200, `items` and, when some were
        refused, `errors`. None added: the first refusal's error (status and code); for several files its body also
        carries the per-file `errors` list (C13), a path refused by its own check included (C18)."""
        ids: list[str] = []
        errors: list[dict] = []
        first: ApiError | None = None
        for index, job in enumerate(jobs):
            try:
                ids.append(call(job))
            except ApiError as exc:
                first = first or exc
                errors.append({"index": index, "code": exc.code, "fr": exc.fr, "en": exc.en})
        if not ids and first is not None:
            if len(jobs) > 1:
                raise ApiError(first.status, first.code, first.fr, first.en, errors=errors)
            raise first
        return _import_items(ids, errors)

    @app.post("/api/documents/import")
    async def import_documents(request: Request) -> dict:
        pipe = services.pipeline
        ctype = request.headers.get("content-type", "").lower()
        if ctype.startswith("multipart/form-data"):
            files = await read_multipart(request)
            if not files:
                raise _err_invalid("Aucun fichier reçu", "No file received")
            jobs = [(lambda d=data, n=name: pipe.import_bytes(d, n, source="app")) for name, data in files]
            return await run_in_threadpool(_import_many, jobs)
        body = await json_body(request)
        if "paths" in body:
            paths = body.get("paths")
            if not isinstance(paths, list) or not paths or len(paths) > MAX_PATHS:
                raise _err_invalid("Liste de fichiers invalide", "Invalid file list")
            # Contrat C18 : le contrôle de chaque chemin (réseau, relatif, invalide) se fait dans son propre ajout,
            # avant tout accès au disque ; un chemin refusé devient une entrée de `errors` (C13) sans arrêter les
            # autres.
            # C18: each path is checked inside its own job, before any disk access; a refused path becomes one entry
            # of `errors` (C13) and does not stop the valid ones.
            jobs = [(lambda p=p: pipe.import_path(_abs_local_path(p), source="app")) for p in paths]
            return await run_in_threadpool(_import_many, jobs)
        if "text" in body:
            text, title = body.get("text"), body.get("title")
            if not isinstance(text, str) or (title is not None and not isinstance(title, str)):
                raise _err_invalid("Texte invalide", "Invalid text")
            doc_id = await acall(pipe.import_text, text, title=(title or None), source="paste")
            return _import_items([doc_id], [])
        raise _err_invalid("Fichiers, chemins ou texte attendus", "Files, paths or text expected")

    @app.get("/api/documents/{doc_id}")
    def get_document(doc_id: str) -> dict:
        detail = call(services.pipeline.detail, doc_id)
        if detail is None:
            raise _err_not_found()
        return detail

    @app.get("/api/documents/{doc_id}/original")
    def get_original(doc_id: str) -> dict:
        summary_or_404(doc_id)
        view = call(services.pipeline.original, doc_id)
        if view is None:
            raise ApiError(404, "original_unavailable", "L’original n’est pas gardé pour ce document",
                           "The original is not kept for this document")
        with contextlib.suppress(Exception):
            services.library.journal("original_view", doc_id=doc_id, source="app")
        return view

    @app.post("/api/documents/{doc_id}/analyze")
    async def analyze(doc_id: str, request: Request) -> dict:
        """Corps vide : reprise des passages sans résultat valide du modèle ; {"all": true} : tout réanalyser
        (contrat C1) / empty body: resume; {"all": true}: re-analyse every section."""
        body = await json_body(request, limit=256 * 1024)
        ids = body.get("section_ids")
        if ids is not None and (not isinstance(ids, list) or not all(isinstance(i, str) for i in ids)):
            raise _err_invalid("Liste de passages invalide", "Invalid passage list")
        everything = body.get("all", False)
        if not isinstance(everything, bool):
            raise _err_invalid()
        extra = {"all_sections": True} if everything else {}
        await acall(services.pipeline.analyze, doc_id, ids or None, source="app", **extra)
        return summary_or_404(doc_id)

    @app.post("/api/documents/{doc_id}/cancel")
    async def cancel(doc_id: str) -> dict:
        summary_or_404(doc_id)
        await acall(services.pipeline.cancel_analysis, doc_id, source="app")
        return summary_or_404(doc_id)

    @app.post("/api/documents/{doc_id}/decisions")
    async def decide(doc_id: str, request: Request) -> dict:
        body = await json_body(request, limit=64 * 1024)
        section_id, decision, note = body.get("section_id"), body.get("decision"), body.get("note")
        if not isinstance(section_id, str) or not isinstance(decision, str) or \
                (note is not None and not isinstance(note, str)):
            raise _err_invalid("Décision invalide", "Invalid decision")
        summary_or_404(doc_id)
        return await acall(services.pipeline.decide, doc_id, section_id, decision, note, source="app")

    @app.post("/api/documents/{doc_id}/apply-recommendations")
    async def apply_recommendations(doc_id: str) -> dict:
        """409 `analysis_running` tant que l'analyse est en file ou en cours (contrat C3) / 409 while analysing."""
        summary = summary_or_404(doc_id)
        if summary.get("status") in ("queued", "analyzing"):
            raise ApiError(409, "analysis_running", f"Analyse en cours{NNBSP}: attendez la fin pour appliquer les "
                           "recommandations", "Analysis running: wait for it to finish before applying the "
                           "recommendations")
        return await acall(services.pipeline.apply_recommendations, doc_id, source="app")

    def _write_export(target: Path, data: bytes) -> None:
        tmp = target.with_name(f".{target.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp")
        try:
            with open(tmp, "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, target)
        except OSError:
            with contextlib.suppress(OSError):
                tmp.unlink()
            raise ApiError(409, "export_write_failed", f"Écriture impossible à cet endroit{NNBSP}: choisissez un "
                           "autre dossier", "Cannot write there: choose another folder") from None

    def _refuse_vault(target: Path) -> None:
        vault = (config.data_dir() / "vault").resolve()
        if target.resolve().is_relative_to(vault):
            raise ApiError(400, "forbidden_folder", "Ce dossier est réservé à l’application",
                           "This folder is reserved for the application")

    @app.post("/api/documents/{doc_id}/export", response_model=None)
    async def export(doc_id: str, request: Request) -> Response | dict:
        """Formats de `report.EXPORT_FORMATS` ; l'extension du fichier écrit vient du nom donné par le serveur (« file »
        donne .docx, .xlsx…), ajoutée au chemin choisi s'il ne l'a pas ; le coffre est refusé avant et après. Erreurs
        409 du pipeline telles quelles (`file_unavailable`, `file_final_failed`, `final_changed`, `docx_export_failed`,
        `pdf_export_failed`…). Formats of `report.EXPORT_FORMATS`; the written file's extension comes from the server's
        file name ("file" gives .docx, .xlsx…), appended to the chosen path when missing; the vault is refused before
        and after. The pipeline's 409 errors pass through."""
        body = await json_body(request, limit=64 * 1024)
        fmt = body.get("format")
        if not isinstance(fmt, str) or fmt not in report.EXPORT_FORMATS:
            raise ApiError(400, "invalid_format", "Format d’export inconnu", "Unknown export format")
        summary_or_404(doc_id)
        raw_path = body.get("path")
        target: Path | None = None
        if raw_path is not None:
            target = _abs_local_path(raw_path, "export")
            if not target.parent.is_dir():
                raise ApiError(400, "folder_not_found", "Dossier introuvable", "Folder not found")
            _refuse_vault(target)
        data, filename, mime = await acall(services.pipeline.export, doc_id, fmt, source="app")
        if target is None:
            # Content-Type tel que le pipeline le donne : Starlette ajouterait sinon « charset=utf-8 » à un CSV/TSV
            # gardé dans son encodage d'origine (cp1252, UTF-16…). Content-Type as the pipeline gives it: Starlette
            # would otherwise add "charset=utf-8" to a CSV/TSV kept in its original encoding.
            return Response(content=data, headers={"Content-Type": mime,
                                                   "Content-Disposition": _content_disposition(filename)})
        suffix = PurePath(str(filename)).suffix.lower()
        if not re.fullmatch(r"\.[a-z0-9]{1,8}", suffix):
            suffix = f".{fmt}" if fmt != "file" else ""
        if suffix and target.suffix.lower() != suffix:
            target = target.with_name(target.name + suffix)
        _refuse_vault(target)  # le nom a pu changer (lien vers le coffre) / the name may have changed (link to it)
        await run_in_threadpool(_write_export, target, data)
        app.state.recent_exports.append(os.path.normcase(str(target.resolve())))
        return {"path": str(target)}

    @app.delete("/api/documents/{doc_id}", status_code=204, response_model=None)
    async def delete_document(doc_id: str) -> Response:
        summary_or_404(doc_id)
        await acall(services.pipeline.delete, doc_id, source="app")
        return Response(status_code=204)

    @app.delete("/api/documents")
    async def delete_all(confirm: str = "") -> dict:
        if confirm != "TOUT-EFFACER":
            raise ApiError(400, "confirmation_required", f"Confirmation manquante{NNBSP}: tapez TOUT-EFFACER",
                           "Missing confirmation: type TOUT-EFFACER")
        deleted = await acall(services.pipeline.delete_all, source="app")
        return {"deleted": int(deleted)}

    # -- registre / journal --
    @app.get("/api/journal")
    def get_journal(limit: int = 200, offset: int = 0) -> dict:
        lib = services.library
        items = lib.journal_list(limit=_int(limit, 200, 0, 1000), offset=_int(offset, 0, 0, 10**9))
        titles: dict[str, str | None] = {}
        for item in items:
            doc_id = item.get("doc_id")
            if doc_id and doc_id not in titles:
                summary = lib.get(doc_id)
                titles[doc_id] = summary["title"] if summary else None
            item["doc_title"] = titles.get(doc_id) if doc_id else None
        return {"items": items, "total": lib.journal_count()}

    @app.get("/api/journal.csv")
    def get_journal_csv() -> Response:
        text = services.library.journal_csv()
        return Response(content=text.encode("utf-8"), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="registre-gardien-rgpd.csv"'})

    # -- IA locale / local AI --
    llm_start = {"thread": None}

    def _start_llm() -> None:
        try:
            services.runtime.ensure_started()
        except Exception as exc:
            fr, en = getattr(exc, "fr", None), getattr(exc, "en", None)
            log.warning("IA locale non démarrée / local AI not started: %s %s", type(exc).__name__,
                        getattr(exc, "code", ""))
            if isinstance(fr, str) and isinstance(en, str):
                services.bus.publish("toast", level="error", fr=fr, en=en)

    @app.get("/api/llm")
    def get_llm() -> dict:
        return call(services.runtime.status)

    @app.post("/api/llm/start")
    def post_llm_start() -> dict:
        thread = llm_start["thread"]
        if thread is None or not thread.is_alive():
            thread = threading.Thread(target=_start_llm, name="gardien-llm-start", daemon=True)
            llm_start["thread"] = thread
            thread.start()
        time.sleep(0.05)  # laisse l'état passer à « starting » / lets the state become "starting"
        return call(services.runtime.status)

    @app.post("/api/llm/stop")
    def post_llm_stop() -> dict:
        call(services.runtime.stop)
        return call(services.runtime.status)

    @app.get("/api/models")
    def get_models() -> dict:
        return call(services.models_status)

    @app.post("/api/models/download")
    async def post_models_download(request: Request) -> dict:
        body = await json_body(request, limit=4096)
        key = body.get("key")
        if not isinstance(key, str) or key not in config.MODELS:
            raise ApiError(400, "unknown_model", "Modèle inconnu", "Unknown model")
        await acall(services.models.start_download, key)
        journal("model_download", key=key, state="started")
        return call(services.models_status)

    @app.post("/api/models/cancel")
    def post_models_cancel() -> dict:
        call(services.models.cancel_download)
        return call(services.models_status)

    def _import_model(path: Path) -> None:
        try:
            result = services.models.import_file(path, copy=True)
        except Exception as exc:
            fr, en = getattr(exc, "fr", None), getattr(exc, "en", None)
            log.warning("import du modèle en échec / model import failed: %s %s", type(exc).__name__,
                        getattr(exc, "code", ""))
            if isinstance(fr, str) and isinstance(en, str):
                services.bus.publish("toast", level="error", fr=fr, en=en)
            return
        journal("model_import", key=str(result.get("key")))
        services.bus.publish("toast", level="success", fr="IA locale installée et vérifiée.",
                             en="Local AI installed and verified.")

    @app.post("/api/models/import")
    async def post_models_import(request: Request) -> dict:
        body = await json_body(request, limit=8192)
        path = _abs_local_path(body.get("path"), "model")
        if not path.is_file():
            raise ApiError(404, "not_found", "Fichier introuvable", "File not found")
        busy = services.models.download_status().get("state") in ("running", "verifying")
        if busy:
            raise ApiError(409, "busy", "Un téléchargement ou un import est déjà en cours",
                           "A download or an import is already running")
        threading.Thread(target=_import_model, args=(path,), name="gardien-model-import", daemon=True).start()
        await asyncio.sleep(0.05)
        return call(services.models_status)

    # -- retours / feedback --
    @app.get("/api/feedback/templates")
    def get_feedback_templates(lang: str = "fr") -> dict:
        from .. import feedback

        return feedback.templates(lang)

    @app.post("/api/feedback/check")
    async def post_feedback_check(request: Request) -> dict:
        from .. import feedback

        body = await json_body(request, limit=512 * 1024)
        engine = getattr(services.pipeline, "engine", None)
        return await acall(feedback.check, str(body.get("template") or ""), body.get("fields"), engine=engine)

    @app.post("/api/feedback/url")
    async def post_feedback_url(request: Request) -> dict:
        from .. import feedback
        from ..settings import load_settings

        body = await json_body(request, limit=512 * 1024)
        lang = body.get("lang") if body.get("lang") in ("fr", "en") else load_settings().language
        return await acall(feedback.build_url, str(body.get("template") or ""), body.get("fields"), lang=lang)

    # -- Claude --
    @app.get("/api/claude")
    def get_claude() -> dict:
        from .. import claude_connect

        return call(claude_connect.status)

    @app.post("/api/claude/connect")
    def post_claude_connect() -> dict:
        from .. import claude_connect

        result = call(claude_connect.connect)
        journal("claude_connect", configs=len(result["desktop"]["configs"]))
        return result

    @app.post("/api/claude/disconnect")
    def post_claude_disconnect() -> dict:
        from .. import claude_connect

        result = call(claude_connect.disconnect)
        journal("claude_disconnect")
        return result

    # -- événements / events (SSE) --
    @app.get("/api/events")
    async def events(request: Request) -> StreamingResponse:
        async def stream() -> AsyncIterator[str]:
            yield "retry: 3000\n\n"
            source = services.bus.stream(heartbeat=1.0)
            try:
                yield _sse({"type": "network.status", "network": await asyncio.to_thread(network_status)})
                last_net = last_ping = time.monotonic()
                async for event in source:
                    if event.get("type") != "ping":
                        yield _sse(event)
                    now = time.monotonic()
                    if now - last_net >= NETWORK_INTERVAL_S:
                        last_net = now
                        yield _sse({"type": "network.status", "network": await asyncio.to_thread(network_status)})
                    if now - last_ping >= PING_INTERVAL_S:
                        last_ping = now
                        yield ": ping\n\n"
            finally:
                import anyio

                with anyio.CancelScope(shield=True), contextlib.suppress(Exception):
                    await source.aclose()

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    # -- instance unique (fenêtre de bureau) / single instance (desktop window) --
    @app.post("/_instance/focus")
    def instance_focus(request: Request) -> dict:
        token = request.headers.get(INSTANCE_HEADER, "")
        if not instance_token or not hmac.compare_digest(token.encode("utf-8"), instance_token.encode("utf-8")):
            raise ApiError(403, "forbidden", "Refusé", "Refused")
        if on_focus is not None:
            on_focus()
        return {"ok": True}

    # -- interface / UI --
    def _index() -> Response:
        index = root_dir / "index.html"
        if not index.is_file():
            return HTMLResponse(NO_UI_PAGE, headers={"Cache-Control": "no-store"})
        return Response(index.read_bytes(), media_type=CONTENT_TYPES[".html"], headers={"Cache-Control": "no-store"})

    @app.get("/", response_model=None)
    def root(request: Request, k: str | None = None) -> Response:
        if k is not None and key_ok(k):
            response = RedirectResponse("/", status_code=303)
            response.set_cookie(cookie, session, httponly=True, samesite="strict", path="/")
            response.headers["Cache-Control"] = "no-store"
            return response
        if not session_ok(request.cookies.get(cookie)):
            return HTMLResponse(SESSION_PAGE, status_code=401, headers={"Cache-Control": "no-store"})
        return _index()

    @app.get("/{path:path}", response_model=None)
    def static(path: str, request: Request) -> Response:
        if path == "api" or path.startswith("api/"):
            raise ApiError(404, "not_found", "Introuvable", "Not found")
        if ":" in path or "\\" in path or "\x00" in path:
            raise ApiError(404, "not_found", "Introuvable", "Not found")
        root_resolved = root_dir.resolve()
        target = (root_dir / path).resolve()
        if target.is_relative_to(root_resolved) and target.is_file():
            ctype = CONTENT_TYPES.get(target.suffix.lower(), "application/octet-stream")
            cache = "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
            if target.suffix.lower() == ".html":
                if not session_ok(request.cookies.get(cookie)):
                    return HTMLResponse(SESSION_PAGE, status_code=401, headers={"Cache-Control": "no-store"})
                cache = "no-store"
            return Response(target.read_bytes(), media_type=ctype, headers={"Cache-Control": cache})
        if Path(path).suffix:  # fichier absent : pas de page HTML à sa place / missing file: no HTML instead
            raise ApiError(404, "not_found", "Introuvable", "Not found")
        if not session_ok(request.cookies.get(cookie)):
            return HTMLResponse(SESSION_PAGE, status_code=401, headers={"Cache-Control": "no-store"})
        return _index()

    app.add_middleware(_Guard, host=host, origin=origin, session_ok=session_ok, cookie=cookie, peer_ok=peer_ok)
    return app


# --- Service HTTP dans un fil / HTTP service in a thread -------------------------------------------------------

def bind_socket(port: int = 0) -> socket.socket:
    """Prise d'écoute sur 127.0.0.1 (port libre si 0), exclusive / listening socket on 127.0.0.1, exclusive."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):  # Windows : personne d'autre sur ce port / nobody else on it
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    try:
        sock.bind((HOST, int(port)))
        sock.listen(128)
    except OSError:
        sock.close()
        raise
    sock.set_inheritable(False)
    return sock


class ServerHandle:
    """Serveur uvicorn en arrière-plan / background uvicorn server."""

    def __init__(self, server: Any, thread: threading.Thread | None, port: int) -> None:
        self.server = server
        self.thread = thread
        self.port = port

    @property
    def base_url(self) -> str:
        return f"http://{HOST}:{self.port}"

    def stop(self, timeout: float = 5.0) -> None:
        self.server.should_exit = True
        if self.thread is not None:
            self.thread.join(timeout)
            if self.thread.is_alive():
                self.server.force_exit = True
                self.thread.join(2.0)


def make_server(app: Any) -> Any:
    import uvicorn

    cfg = uvicorn.Config(app, log_config=None, access_log=False, lifespan="off", ws="none",
                         timeout_graceful_shutdown=2, server_header=False, date_header=False,
                         proxy_headers=False, log_level="warning")
    return uvicorn.Server(cfg)


def start_server(app: Any, sock: socket.socket, *, wait: float = 15.0) -> ServerHandle:
    """Sert `app` sur `sock` dans un fil, rend quand il écoute / serves `app` on `sock` in a thread."""
    server = make_server(app)
    port = int(sock.getsockname()[1])
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, name="gardien-http", daemon=True)
    thread.start()
    deadline = time.monotonic() + wait
    while not server.started and thread.is_alive() and time.monotonic() < deadline:
        time.sleep(0.02)
    if not server.started:
        server.should_exit = True
        raise RuntimeError("serveur HTTP non démarré / HTTP server did not start")
    return ServerHandle(server, thread, port)
