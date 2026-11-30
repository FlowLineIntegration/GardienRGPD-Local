"""Fenêtre de bureau : pywebview (WebView2) sur le serveur local / desktop window: pywebview (WebView2) on the server.

Démarrage : instance unique (une seconde ouverture ramène la fenêtre au premier plan), serveur HTTP local sur un port
libre, préchauffage du moteur et du bac à sable, llama-server lancé d'avance si le modèle est installé et que la
mémoire le permet (la première analyse est alors rapide), puis la fenêtre. Sans WebView2 (pywebview se replierait
en silence sur Internet Explorer), une boîte de message explique comment l'installer et propose d'ouvrir
l'application dans le navigateur. À la fermeture : la chaîne s'arrête, notre llama-server aussi, puis le bac à sable.
Start-up: single instance (a second launch brings the window to the front), local HTTP server on a free port, engine
and sandbox prewarm, llama-server started ahead when the model is installed and memory allows, then the window.
Without WebView2 (pywebview would silently fall back to Internet Explorer), a message box explains how to install
it and offers to open the app in the browser. On close: the pipeline stops, then our llama-server, then the sandbox.

pywebview 6.2.1 injecte son pont dans toute page chargée, et son répartiteur (`webview.util.js_bridge_call`) résout
un nom reçu de la page en parcourant les attributs de `js_api`, soulignés compris (`_host.window.gui.os.system`) :
un objet donné comme `js_api` exposerait tout ce qu'il atteint. D'où :
- `js_api` est un objet scellé sans aucun attribut, et les quatre fonctions natives sont des fonctions isolées
  enregistrées par `window.expose` (recherche par nom exact, sans parcours) ; elles ne rendent que des valeurs JSON ;
- toute navigation hors de `http://127.0.0.1:<port>/` est annulée (CoreWebView2 NavigationStarting et
  FrameNavigationStarting) : un lien glissé dans la fenêtre, une redirection ou une URL `file://` n'y chargent rien ;
- une demande de nouvelle fenêtre (`window.open`, lien `target=_blank`) passe par la même liste blanche que
  `openExternal` (https, pages GitHub du dépôt et OVHai sur Hugging Face), jamais directement à ShellExecute ;
- si ces gardes ne peuvent pas être posées, la fenêtre se ferme (repli navigateur proposé) ;
- les boîtes de dialogue s'exécutent sur le fil de la fenêtre (les appels du pont arrivent sur des fils de travail,
  pywebview #1823).
pywebview 6.2.1 injects its bridge into every loaded page and resolves a page-supplied name by walking `js_api`'s
attributes, underscores included. Hence: a sealed `js_api` with no attribute and four isolated functions registered
with `window.expose` (exact-name lookup); every navigation outside our origin cancelled; new-window requests through
the `openExternal` allow-list; the window closes if the guards cannot be installed; dialogs on the window thread.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import urllib.parse
from collections.abc import Callable
from pathlib import Path, PureWindowsPath
from typing import Any

from . import APP_NAME, config, winutil

log = logging.getLogger("gardien.desktop")

WINDOW_SIZE = (1440, 920)
MIN_SIZE = (1100, 720)
BACKGROUND = {"light": "#f3f4f6", "dark": "#0b0d10"}
INSTANCE_FILE = "instance.json"
NNBSP = chr(0x202F)
WEBVIEW2_DOWNLOAD = "https://developer.microsoft.com/microsoft-edge/webview2/"
# Arguments de WebView2 qui réduisent ses échanges avec Microsoft (mises à jour de composants, rapports, SmartScreen,
# traduction…). La variable d'environnement prime sur la propriété posée par pywebview : sa valeur
# (« ElasticOverscroll ») est donc reprise ici. Le compteur « connexions sortantes » de l'interface reste la mesure.
# WebView2 arguments that reduce its traffic with Microsoft. The environment variable takes precedence over the
# property pywebview sets, so its value is repeated here. The UI's "outbound connections" counter remains the measure.
WEBVIEW2_FEATURES_OFF = ("ElasticOverscroll", "msSmartScreenProtection", "AutofillServerCommunication",
                         "OptimizationHints", "OptimizationGuideModelDownloading", "MediaRouter", "Translate",
                         "msEdgeTranslate", "InterestFeedContentSuggestions", "CertificateTransparencyComponentUpdater")
WEBVIEW2_ARGS = ("--disable-background-networking", "--disable-component-update", "--disable-domain-reliability",
                 "--disable-sync", "--no-pings", "--disable-client-side-phishing-detection",
                 "--disable-crash-reporter", "--no-first-run", "--disable-features=" + ",".join(WEBVIEW2_FEATURES_OFF))
# Types de la boîte « Enregistrer sous », par extension du fichier exporté / "Save as" types, by file extension.
EXPORT_TYPES = {"md": "Markdown (*.md)", "txt": "Texte (*.txt)", "html": "Rapport HTML (*.html)",
                "json": "Données JSON (*.json)", "csv": "Tableur CSV (*.csv)", "tsv": "Tableur TSV (*.tsv)",
                "docx": "Document Word (*.docx)", "pptx": "Présentation PowerPoint (*.pptx)",
                "xlsx": "Classeur Excel (*.xlsx)", "odt": "Texte OpenDocument (*.odt)",
                "odp": "Présentation OpenDocument (*.odp)", "ods": "Classeur OpenDocument (*.ods)",
                "pdf": "Document PDF (*.pdf)"}
_BAD_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')

MSG_NO_WEBVIEW2 = (
    f"Gardien RGPD Local a besoin de «{NNBSP}Microsoft Edge WebView2{NNBSP}», un composant gratuit de Windows, pour "
    "afficher sa fenêtre. Il n’est pas installé sur cet ordinateur.\n\n"
    f"Pour l’installer{NNBSP}: ouvrez {WEBVIEW2_DOWNLOAD} et téléchargez le «{NNBSP}Evergreen Bootstrapper{NNBSP}» "
    "(programme officiel de Microsoft), ou laissez Windows Update l’installer. Relancez ensuite Gardien RGPD Local.\n\n"
    f"En attendant, voulez-vous ouvrir Gardien RGPD Local dans votre navigateur{NNBSP}? Tout reste sur cet "
    "ordinateur.\n\n"
    "— GDPR Guardian Local needs \"Microsoft Edge WebView2\", a free Windows component, to show its window; it is not "
    f"installed. To install it, open {WEBVIEW2_DOWNLOAD} (Evergreen Bootstrapper) or let Windows Update install it, "
    "then restart. Meanwhile, open GDPR Guardian Local in your browser? Everything stays on this computer."
)
MSG_NO_DOTNET = (
    "Gardien RGPD Local a besoin de .NET Framework 4.6.2 ou plus récent (inclus dans Windows 10 et 11, ou par Windows "
    f"Update) pour afficher sa fenêtre.\n\nVoulez-vous ouvrir Gardien RGPD Local dans votre navigateur{NNBSP}? Tout "
    "reste sur cet ordinateur.\n\n— GDPR Guardian Local needs .NET Framework 4.6.2 or later (part of Windows 10 and "
    "11, or via Windows Update). Open GDPR Guardian Local in your browser? Everything stays on this computer."
)
MSG_WINDOW_FAILED = (
    f"La fenêtre de Gardien RGPD Local n’a pas pu s’ouvrir.\n\nVoulez-vous l’ouvrir dans votre navigateur{NNBSP}? "
    "Tout reste sur cet ordinateur.\n\n— The GDPR Guardian Local window could not open. Open it in your browser? "
    "Everything stays on this computer."
)
MSG_BROWSER_RUNNING = (
    "Gardien RGPD Local est ouvert dans votre navigateur. Gardez ce message ouvert pendant que vous "
    f"travaillez{NNBSP}: cliquez sur OK pour quitter l’application.\n\n— GDPR Guardian Local is open in your browser. "
    "Keep this "
    "message open while you work: click OK to quit the application."
)
MSG_ALREADY_OPEN = (
    f"Gardien RGPD Local est déjà ouvert{NNBSP}: regardez dans la barre des tâches.\n\n— GDPR Guardian Local is "
    "already open: look in the taskbar."
)


# --- Petits outils / small helpers -------------------------------------------------------------------------------

def _shell_documents() -> Path | None:
    """Dossier « Documents » déclaré dans le registre (redirections de OneDrive ou de l'entreprise comprises), sans
    aucun accès disque : il peut être sur un partage ou un lecteur réseau / the registry's Documents folder, read
    without any disk access: it may be on a network share or drive."""
    if sys.platform != "win32":
        return None
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
            value, _kind = winreg.QueryValueEx(key, "Personal")
    except OSError:
        return None
    text = os.path.expandvars(str(value or "")).strip()
    return Path(text) if text else None


def documents_dir() -> Path:
    """Dossier « Documents » de l'utilisateur, tel que Windows le déclare (peut être sur le réseau) / the user's
    Documents folder as Windows declares it (it may be on the network)."""
    return _shell_documents() or Path.home() / "Documents"


def _local_folder(path: Path) -> Path | None:
    """`path` s'il est un dossier d'un disque local ; jugé par `winutil.check_local_path` AVANT tout accès disque (un
    partage ou un lecteur réseau ne reçoit aucune connexion) / `path` when it is a folder on a local disk, judged
    before any disk access (a share or network drive is never contacted)."""
    try:
        local = winutil.check_local_path(str(path))
    except winutil.LocalPathError:
        return None
    try:
        return local if local.is_dir() else None
    except OSError:
        return None


def dialog_dir() -> Path:
    """Dossier d'ouverture des boîtes « Ouvrir » et « Enregistrer sous » (contrat C9) : « Documents » s'il est local,
    sinon le dossier local du profil de l'utilisateur. Un fichier choisi sur le réseau serait refusé (`network_path`),
    et ouvrir la boîte dans un dossier réseau ferait déjà une connexion SMB. Start folder of the Open and Save as
    dialogs (C9): Documents when local, otherwise the user's local profile folder; a file picked on the network would
    be refused, and opening the dialog in a network folder would already connect to it."""
    for candidate in (documents_dir(), Path.home()):
        local = _local_folder(candidate)
        if local is not None:
            return local
    anchor = Path(winutil.windows_dir()).anchor  # « C:\\ » : toujours local / always local
    return Path(anchor) if anchor else Path.home()


def safe_filename(name: str, fmt: str) -> str:
    """Nom proposé pour un export : sans chemin ni caractère interdit, avec l'extension / suggested export name."""
    base = PureWindowsPath(str(name or "")).name
    base = _BAD_NAME.sub("_", base).strip(" .") or "document"
    base = base[:150]
    return base if base.lower().endswith(f".{fmt}") else f"{Path(base).stem or 'document'}.{fmt}"


def external_url_allowed(url: str) -> bool:
    """Seules les pages GitHub du dépôt configuré et celles d'OVHai sur Hugging Face / only allowed pages."""
    if not isinstance(url, str) or len(url) > 8192 or any(c in url for c in "\r\n\t\x00 "):
        return False
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    if parts.scheme != "https" or parts.username or parts.password or parts.port is not None:
        return False
    host = (parts.hostname or "").lower()
    path = parts.path.lower()
    if host == "github.com":
        return path.startswith(f"/{config.GITHUB_REPO.lower()}/")
    if host == "huggingface.co":
        return path.startswith("/ovhaillm/")
    return False


def navigation_allowed(uri: str, origin: str) -> bool:
    """Navigation permise dans la fenêtre : seulement les pages de notre serveur (`origin` =
    `http://127.0.0.1:<port>`) et les objets « blob: » qu'elles créent / only our server's pages (and their blobs)."""
    if not isinstance(uri, str) or not uri or len(uri) > 65536 or any(c in uri for c in "\r\n\t\x00"):
        return False
    if uri[:5].lower() == "blob:":
        uri = uri[5:]
    try:
        parts = urllib.parse.urlsplit(uri)
        port = parts.port
    except ValueError:
        return False
    if parts.scheme != "http" or parts.username or parts.password or parts.hostname != "127.0.0.1":
        return False
    return f"http://127.0.0.1:{port}" == origin


def _scheme(uri: str) -> str:
    """Schéma seul, pour le journal (jamais l'adresse entière) / scheme only, for the log (never the full URL)."""
    head = str(uri).split(":", 1)[0].lower()
    return head if head.isalpha() and len(head) <= 16 else "?"


class WindowGuard:
    """Gardes de navigation de la fenêtre WebView2, posées avant le premier chargement / navigation guards of the
    WebView2 window, installed before the first load.

    `install(form)` s'exécute sur le fil de la fenêtre dans l'événement `before_show` de pywebview, juste après la
    création du contrôle WebView2 et avant la fin de son initialisation asynchrone : la navigation est filtrée dès la
    première page, et la méthode `on_new_window_request` de pywebview (abonnée à l'initialisation) est remplacée par
    la nôtre. Runs on the window thread in pywebview's `before_show`, right after the WebView2 control is created and
    before its asynchronous initialisation completes.
    """

    def __init__(self, origin: str, *, opener: Callable[[str], bool] | None = None) -> None:
        self.origin = origin
        self.installed = False
        self.refused = 0
        self._opener = opener

    def on_navigation_starting(self, _sender: Any, args: Any) -> None:
        try:
            uri = str(args.Uri)
        except Exception:
            uri = ""
        if not navigation_allowed(uri, self.origin):
            args.Cancel = True
            self.refused += 1
            log.warning("navigation refusée dans la fenêtre / navigation refused in the window (%s)", _scheme(uri))

    def on_new_window(self, _sender: Any, args: Any) -> None:
        args.Handled = True  # jamais de seconde fenêtre WebView2 / never a second WebView2 window
        try:
            uri = str(args.Uri)
        except Exception:
            uri = ""
        if external_url_allowed(uri):
            (self._opener or open_in_browser)(uri)
        else:
            self.refused += 1
            log.warning("nouvelle fenêtre refusée / new window refused (%s)", _scheme(uri))

    def on_ready(self, sender: Any, args: Any) -> None:
        if not getattr(args, "IsSuccess", False):
            return
        try:
            sender.CoreWebView2.FrameNavigationStarting += self.on_navigation_starting
        except Exception as exc:
            log.error("garde des cadres non posée / frame guard not installed: %s", type(exc).__name__)

    def install(self, form: Any) -> None:
        browser = form.browser
        control = browser.webview
        if not hasattr(browser, "on_new_window_request"):
            raise RuntimeError("pywebview inattendu / unexpected pywebview")
        browser.on_new_window_request = self.on_new_window  # lu par pywebview à l'initialisation / read at init
        control.NavigationStarting += self.on_navigation_starting
        control.CoreWebView2InitializationCompleted += self.on_ready
        self.installed = True


class _SealedApi:
    """`js_api` donné à pywebview : aucun attribut, rien à parcourir depuis la page (pas même `__class__`) / the
    `js_api` given to pywebview: no attribute at all, nothing a page can walk (not even `__class__`)."""

    __slots__ = ()

    def __getattribute__(self, name: str) -> Any:
        raise AttributeError(name)

    def __dir__(self) -> list[str]:
        return []


def _norm(path: Path | str) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


def configure_webview2_environment() -> None:
    """Arguments de WebView2, posés avant le lancement / WebView2 arguments, set before start."""
    os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = " ".join(WEBVIEW2_ARGS)


def window_geometry() -> tuple[tuple[int, int], tuple[int, int]]:
    """Taille et taille minimale, ramenées à l'écran / size and minimum size, fitted to the screen."""
    width, height = WINDOW_SIZE
    min_w, min_h = MIN_SIZE
    area = winutil.work_area()
    if area:
        width, height = min(width, max(640, area[0] - 32)), min(height, max(480, area[1] - 32))
        min_w, min_h = min(min_w, width), min(min_h, height)
    return (width, height), (min_w, min_h)


def background_color() -> str:
    try:
        from .settings import load_settings

        theme = load_settings().theme
    except Exception:
        theme = "system"
    if theme == "system":
        theme = "dark" if winutil.apps_use_dark_theme() else "light"
    return BACKGROUND.get(theme, BACKGROUND["light"])


# --- API native de la fenêtre / window native API ----------------------------------------------------------------

NATIVE_FUNCTIONS = ("pickFiles", "saveFile", "openExternal", "revealInExplorer")


def native_api(host: Desktop) -> tuple[Callable[..., Any], ...]:
    """`window.pywebview.api` : quatre fonctions isolées pour `window.expose` (noms en camelCase imposés par le contrat,
    SPEC §6). Le pont les trouve par leur nom exact ; rien d'autre (ni `host`, ni la fenêtre) n'est atteignable depuis
    la page, et chacune ne rend qu'une valeur JSON. Four isolated functions for `window.expose`: the bridge finds them
    by exact name; nothing else (not `host`, not the window) is reachable from the page; each returns JSON only."""

    def pickFiles(kind: str = "documents") -> list[str]:
        """Choix d'un ou plusieurs fichiers ; liste vide si annulé / pick files; empty list when cancelled."""
        from .engine import SUPPORTED_EXTENSIONS

        docs = "Documents pris en charge (" + ";".join(f"*{e}" for e in sorted(SUPPORTED_EXTENSIONS)) + ")"
        model = "Modèle Olala (*.gguf)"
        everything = "Tous les fichiers (*.*)"
        types = (model, docs, everything) if kind == "model" else (docs, model, everything)
        result = host.file_dialog("open", directory=str(dialog_dir()), allow_multiple=kind != "model",
                                  file_types=types)
        paths = [str(p) for p in (result or ()) if p]
        log.info("choix de fichiers / files picked: %d", len(paths))
        return paths

    def saveFile(defaultName: str = "document", format: str = "md") -> str | None:
        """Chemin d'enregistrement choisi, ou None ; `format` est l'extension du fichier exporté (md, docx, xlsx…),
        ajoutée au nom choisi s'il ne l'a pas / chosen save path, or None; `format` is the exported file's extension,
        appended to the chosen name when missing."""
        fmt = str(format or "md").lower()
        if fmt not in EXPORT_TYPES:
            return None
        name = safe_filename(defaultName, fmt)
        result = host.file_dialog("save", directory=str(dialog_dir()), save_filename=name,
                                  file_types=(EXPORT_TYPES[fmt],))
        if not result:
            return None
        path = result[0] if isinstance(result, list | tuple) else result
        if not path:
            return None
        chosen = Path(str(path))
        if chosen.suffix.lower() != f".{fmt}":
            chosen = chosen.with_name(chosen.name + f".{fmt}")
        host.allow_reveal(chosen)
        return str(chosen)

    def openExternal(url: str) -> bool:
        """Ouvre une page autorisée dans le navigateur de l'utilisateur / opens an allowed page in the browser."""
        if not external_url_allowed(url):
            log.warning("adresse externe refusée / external URL refused")
            return False
        return open_in_browser(url)

    def revealInExplorer(path: str) -> bool:
        """Montre un fichier exporté ou le dossier de données dans l'Explorateur / shows a file in Explorer."""
        if not isinstance(path, str) or not path or len(path) > 4096 or '"' in path:
            return False
        target = Path(path)
        if not target.is_absolute() or not host.reveal_allowed(target):
            log.warning("affichage dans l’Explorateur refusé / reveal refused")
            return False
        try:
            if target.is_dir():  # chemin vérifié ci-dessus / path checked above
                os.startfile(str(target))  # type: ignore[attr-defined]
            elif target.is_file():
                reveal_file(target)
            else:
                return False
        except OSError:
            return False
        return True

    return pickFiles, saveFile, openExternal, revealInExplorer


def explorer_path() -> str:
    """Chemin absolu de l'Explorateur : jamais cherché dans le dossier courant ni celui de l'application / absolute
    path of Explorer: never searched in the current or application folder."""
    return os.path.join(winutil.windows_dir(), "explorer.exe")


def reveal_file(target: Path) -> None:
    """Explorateur ouvert sur le dossier de `target`, fichier sélectionné / Explorer with the file selected."""
    explorer = explorer_path()
    subprocess.Popen(f'"{explorer}" /select,"{target}"', executable=explorer)  # chemin absolu / absolute path


def open_in_browser(url: str) -> bool:
    """Navigateur par défaut de l'utilisateur (aucune connexion faite par l'application) / default browser."""
    try:
        if sys.platform == "win32":
            os.startfile(url)  # type: ignore[attr-defined]
        else:  # pragma: no cover - développement hors Windows
            import webbrowser

            webbrowser.open(url)
    except OSError:
        return False
    return True


# --- Application de bureau / desktop application -------------------------------------------------------------------

class Desktop:
    """Serveur local + fenêtre ; une instance par processus / local server + window; one per process."""

    def __init__(self, *, debug: bool = False, hidden: bool = False) -> None:
        self.debug = debug
        self.hidden = hidden
        self.key = secrets.token_urlsafe(32)
        self.instance_token = secrets.token_urlsafe(32)
        self.mode = "window"
        self.window: Any = None
        self.app: Any = None
        self.server: Any = None
        self.url = ""
        self.origin = ""
        self._reveal: set[str] = set()
        self._closed = threading.Event()
        self.guard: WindowGuard | None = None
        self._guard_failed = False

    # -- serveur / server --
    def start_server(self) -> str:
        from .server.app import bind_socket, create_app, start_server

        sock = bind_socket(0)
        port = int(sock.getsockname()[1])
        self.app = create_app(self.key, port, instance_token=self.instance_token, on_focus=self.focus)
        self.server = start_server(self.app, sock)
        self.origin = f"http://127.0.0.1:{port}"
        self.url = f"{self.origin}/?k={self.key}"
        self._write_instance(port)
        log.info("serveur local prêt / local server ready port=%d", port)
        return self.url

    def _instance_path(self) -> Path:
        return config.data_dir() / INSTANCE_FILE

    def _write_instance(self, port: int) -> None:
        from .settings import atomic_write_text

        with contextlib.suppress(OSError):
            atomic_write_text(self._instance_path(), json.dumps(
                {"pid": os.getpid(), "port": port, "token": self.instance_token, "started_at": time.time()}))

    def _remove_instance(self) -> None:
        with contextlib.suppress(OSError, ValueError):
            path = self._instance_path()
            if json.loads(path.read_text(encoding="utf-8")).get("pid") == os.getpid():
                path.unlink()

    # -- préchauffage / prewarm --
    def prewarm(self) -> None:
        """Moteur, bac à sable et bibliothèque ; llama-server si le modèle est là et la mémoire suffit / engine,
        sandbox and library; llama-server when the model is installed and memory allows."""

        def run() -> None:
            t0 = time.perf_counter()
            try:
                from .engine import ENGINE
                from .pipeline import get_pipeline

                ENGINE.prewarm()
                get_pipeline()
                from . import risk
                from .llm import runtime as _runtime

                rt = _runtime.RUNTIME
                if not risk.ANALYZER.available():
                    log.info("IA locale non installée, pas de démarrage anticipé / local AI not installed")
                    return
                if rt.plan().low_memory:
                    log.info("mode économe en mémoire, llama-server démarrera à la demande / low memory: on demand")
                    return
                rt.ensure_started(timeout=600)
                log.info("llama-server prêt d’avance / ready ahead en %.0f ms", (time.perf_counter() - t0) * 1000)
                log.info("invite mise en cache / prompt prefix cached en %d ms", risk.ANALYZER.warm_up())
            except Exception as exc:
                log.warning("préchauffage incomplet / prewarm incomplete: %s %s", type(exc).__name__,
                            getattr(exc, "code", ""))

        threading.Thread(target=run, name="gardien-desktop-prewarm", daemon=True).start()

    # -- fenêtre / window --
    def _form(self) -> Any:
        try:
            from webview.platforms.winforms import BrowserView

            return BrowserView.instances.get(self.window.uid)
        except Exception:
            return None

    def on_ui_thread(self, fn: Any) -> Any:
        """Exécute `fn` sur le fil de la fenêtre et attend son résultat (pywebview #1823) / runs `fn` on the window
        thread and waits for its result."""
        form = self._form()
        try:
            needs = bool(form is not None and form.InvokeRequired)
        except Exception:
            needs = False
        if not needs:
            return fn()
        from System import Action  # chargé par pywebview (pythonnet) / loaded by pywebview

        box: dict[str, Any] = {}

        def run() -> None:
            try:
                box["value"] = fn()
            except BaseException as exc:  # renvoyée au fil appelant / re-raised in the calling thread
                box["error"] = exc

        form.Invoke(Action(run))
        if "error" in box:
            raise box["error"]
        return box.get("value")

    def file_dialog(self, kind: str, *, directory: str, allow_multiple: bool = False, save_filename: str = "",
                    file_types: tuple[str, ...] = ()) -> Any:
        import webview

        if self.window is None:
            return None
        # pywebview attend l'événement « shown » dans create_file_dialog : on l'attend ici, sur le fil de travail,
        # pour ne jamais bloquer le fil de la fenêtre. pywebview waits for "shown" inside create_file_dialog: wait for
        # it here, on the worker thread, so the window thread is never blocked.
        if not self.window.events.shown.wait(10):
            return None
        dialog = webview.FileDialog.SAVE if kind == "save" else webview.FileDialog.OPEN
        return self.on_ui_thread(lambda: self.window.create_file_dialog(
            dialog, directory=directory, allow_multiple=allow_multiple, save_filename=save_filename,
            file_types=file_types))

    def allow_reveal(self, path: Path) -> None:
        self._reveal.add(_norm(path))

    def reveal_allowed(self, path: Path) -> bool:
        target = _norm(path)
        data = _norm(config.data_dir())
        if target == data or target.startswith(data + os.sep):
            return True
        exported = set(getattr(getattr(self.app, "state", None), "recent_exports", ()) or ())
        return target in self._reveal or target in exported

    def focus(self) -> None:
        """Signal d'une seconde instance : fenêtre au premier plan / second instance signal: bring to front."""
        if self.mode == "browser":
            open_in_browser(self.url)
            return
        form = self._form()
        hwnd = 0
        with contextlib.suppress(Exception):
            hwnd = int(form.Handle.ToInt64()) if form is not None else 0
        if hwnd:
            winutil.bring_to_front(hwnd)

    def _icon(self) -> str | None:
        for candidate in (config.bundle_dir() / "packaging" / "gardien.ico", config.bundle_dir() / "gardien.ico"):
            if candidate.is_file():
                return str(candidate)
        return None

    def create_window(self) -> Any:
        """Fenêtre pywebview (non affichée) : `js_api` scellé, quatre fonctions exposées, garde de navigation posée à
        `before_show` / pywebview window (not shown yet): sealed `js_api`, four exposed functions, navigation guard
        installed at `before_show`."""
        import webview

        webview.settings["ALLOW_FILE_URLS"] = False
        webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
        webview.settings["ALLOW_DOWNLOADS"] = True  # registre CSV : boîte « Enregistrer sous » / CSV journal
        size, min_size = window_geometry()
        window = webview.create_window(
            APP_NAME, url=self.url, js_api=_SealedApi(), width=size[0], height=size[1], min_size=min_size,
            background_color=background_color(), text_select=True, zoomable=True, hidden=self.hidden)
        window.expose(*native_api(self))
        guard = WindowGuard(self.origin)
        self.guard = guard

        def before_show(window: Any) -> None:  # fil de la fenêtre, avant tout chargement / window thread
            try:
                from webview.platforms.winforms import BrowserView

                guard.install(BrowserView.instances[window.uid])
            except Exception as exc:
                log.error("garde de navigation non posée / navigation guard not installed: %s", type(exc).__name__)

        window.events.before_show += before_show
        window.events.closed += lambda *a: self._closed.set()
        return window

    def open_window(self, *, on_started: Any = None) -> None:
        """Crée la fenêtre et lance la boucle (bloquant) ; lève RuntimeError si la garde de navigation n'a pas pu être
        posée (la fenêtre est alors fermée aussitôt) / creates the window and runs the loop (blocking); raises when the
        navigation guard could not be installed (the window is then closed at once)."""
        configure_webview2_environment()
        import webview

        self.window = self.create_window()
        storage = config.data_dir() / "webview2"
        storage.mkdir(parents=True, exist_ok=True)

        def started(window: Any) -> None:
            window.events.before_show.wait(60)
            if self.guard is None or not self.guard.installed:
                self._guard_failed = True
                log.error("fenêtre fermée, garde de navigation absente / window closed: no navigation guard")
                with contextlib.suppress(Exception):
                    window.destroy()
                return
            renderer = getattr(getattr(window, "gui", None), "renderer", None) or getattr(webview, "renderer", None)
            log.info("fenêtre ouverte / window open renderer=%s", renderer)
            if on_started is not None:
                on_started(window)

        webview.start(started, self.window, private_mode=True, storage_path=str(storage), debug=self.debug,
                      icon=self._icon())
        if self._guard_failed:
            raise RuntimeError("garde de navigation absente / navigation guard missing")

    def shutdown(self) -> None:
        """Arrête la chaîne, notre llama-server, le bac à sable, le serveur / stops everything we own."""
        t0 = time.perf_counter()
        with contextlib.suppress(Exception):
            from . import pipeline as _pipeline

            if _pipeline._pipeline is not None:
                _pipeline._pipeline.shutdown(timeout=3.0)
        with contextlib.suppress(Exception):
            from .llm import runtime as _runtime

            if _runtime._runtime is not None:
                _runtime._runtime.stop()  # seulement le nôtre / ours only
        with contextlib.suppress(Exception):
            if "gdprguardian.convert" in sys.modules:
                from gdprguardian.convert import shutdown_sandbox

                shutdown_sandbox()
        if self.server is not None:
            with contextlib.suppress(Exception):
                self.server.stop(timeout=3.0)
        self._remove_instance()
        log.info("application fermée / app closed en %.0f ms", (time.perf_counter() - t0) * 1000)

    def browser_fallback(self, message: str) -> int:
        """Sans fenêtre : propose le navigateur, garde le serveur jusqu'à « OK » / no window: offer the browser."""
        choice = winutil.message_box(message, APP_NAME, winutil.MB_YESNO | winutil.MB_ICONWARNING)
        if choice != winutil.IDYES:
            return 0
        self.mode = "browser"
        open_in_browser(self.url)
        winutil.message_box(MSG_BROWSER_RUNNING, APP_NAME, winutil.MB_OK | winutil.MB_ICONINFORMATION)
        return 0

    def run(self) -> int:
        self.start_server()
        self.prewarm()
        try:
            if winutil.IS_WINDOWS and winutil.webview2_version() is None:
                log.warning("WebView2 absent, repli navigateur proposé / WebView2 missing: browser offered")
                return self.browser_fallback(MSG_NO_WEBVIEW2)
            if winutil.IS_WINDOWS and not winutil.dotnet_framework_ok():
                log.warning(".NET Framework 4.6.2 absent, repli navigateur / missing: browser offered")
                return self.browser_fallback(MSG_NO_DOTNET)
            try:
                self.open_window()
            except Exception as exc:
                log.error("fenêtre impossible / window failed: %s", type(exc).__name__)
                return self.browser_fallback(MSG_WINDOW_FAILED)
            return 0
        finally:
            self.shutdown()


def signal_running_instance() -> bool:
    """Demande à l'instance déjà ouverte de passer au premier plan / asks the running instance to come forward."""
    try:
        info = json.loads((config.data_dir() / INSTANCE_FILE).read_text(encoding="utf-8"))
        port, token, pid = int(info["port"]), str(info["token"]), int(info["pid"])
    except (OSError, ValueError, KeyError, TypeError):
        return False
    winutil.allow_set_foreground(pid)
    try:
        import httpx

        with httpx.Client(trust_env=False, timeout=3.0) as client:
            r = client.post(f"http://127.0.0.1:{port}/_instance/focus", headers={"X-Gardien-Instance": token})
        return r.status_code == 200
    except Exception:
        return False


def data_dir_denied(exc: config.DataDirDenied) -> int:
    """Contrat C12 : le dossier des données appartient à un autre compte Windows ; boîte de message bilingue, puis
    sortie (code 2), sans trace d'erreur / C12: the data folder belongs to another Windows account; bilingual message
    box, then exit (code 2), with no traceback."""
    log.info("démarrage arrêté / start-up stopped: %s", exc.code)
    winutil.message_box(f"{exc.fr}\n\n— {exc.en}", APP_NAME, winutil.MB_OK | winutil.MB_ICONERROR)
    return 2


def run(*, debug: bool = False) -> int:
    """Point d'entrée de `gardien gui` / entry point of `gardien gui`."""
    try:
        config.check_data_dir_access()  # avant tout accès au dossier (contrat C12) / before any access to it
    except config.DataDirDenied as exc:
        return data_dir_denied(exc)
    lock = winutil.SingleInstance(winutil.instance_mutex_name(config.data_dir()))
    if not lock.acquired:
        if not signal_running_instance():
            winutil.message_box(MSG_ALREADY_OPEN, APP_NAME, winutil.MB_OK | winutil.MB_ICONINFORMATION)
        return 0
    try:
        return Desktop(debug=debug).run()
    finally:
        lock.release()
