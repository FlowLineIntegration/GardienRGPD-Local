"""Fenêtre de bureau sans fenêtre : filtres d'adresses et de chemins, instance unique, WebView2 / desktop helpers.

Aucune fenêtre n'est ouverte ici (voir le rapport de vérification pour l'essai réel de pywebview).
No window is opened here (see the verification report for the real pywebview run).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from _core_support import use_tmp_home
from gardien import desktop, winutil


def test_external_url_allowlist() -> None:
    ok = ("https://github.com/FlowLineIntegration/GDPRGuardian/issues/new?template=4-autre.yml&title=x",
          "https://github.com/flowlineintegration/gdprguardian/security/advisories/new",
          "https://huggingface.co/OVHaiLLM/Olala-v1.0-mini-7A1B-GGUF")
    refused = ("http://github.com/FlowLineIntegration/GDPRGuardian/issues", "https://github.com/autre/depot/issues",
               "https://github.com.evil.example/FlowLineIntegration/GDPRGuardian/",
               "https://user@github.com/FlowLineIntegration/GDPRGuardian/", "https://github.com:444/FlowLineIntegration/"
               "GDPRGuardian/", "file:///C:/Windows/win.ini", "javascript:alert(1)",
               "https://huggingface.co/autre/modele", "https://github.com/FlowLineIntegration/GDPRGuardian/ x", "")
    assert all(desktop.external_url_allowed(u) for u in ok)
    assert not any(desktop.external_url_allowed(u) for u in refused)
    assert not desktop.external_url_allowed("https://github.com/FlowLineIntegration/GDPRGuardian/" + "a" * 9000)


def test_safe_filename() -> None:
    assert desktop.safe_filename("Bulletin_[PERSONNE_1].pdf", "md") == "Bulletin_[PERSONNE_1].md"
    assert desktop.safe_filename(r"..\..\Windows\system32\x", "html") == "x.html"
    assert desktop.safe_filename('a<b>:c"d|e?f*', "txt") == "a_b_c_d_e_f_.txt"
    assert desktop.safe_filename("", "json") == "document.json"
    assert desktop.safe_filename("rapport.html", "html") == "rapport.html"


def test_reveal_allowlist_and_native_functions_without_window(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = use_tmp_home(tmp_path, monkeypatch)
    app = desktop.Desktop()
    funcs = {f.__name__: f for f in desktop.native_api(app)}
    assert tuple(funcs) == desktop.NATIVE_FUNCTIONS
    outside = tmp_path / "ailleurs" / "secret.txt"
    outside.parent.mkdir()
    outside.write_text("fictif", encoding="utf-8")
    assert app.reveal_allowed(home / "logs")
    assert not app.reveal_allowed(outside)
    assert funcs["revealInExplorer"](str(outside)) is False
    assert funcs["revealInExplorer"]("relatif") is False
    app.allow_reveal(outside)
    assert app.reveal_allowed(outside)
    assert funcs["openExternal"]("https://evil.example/") is False
    assert funcs["pickFiles"]() == [] and funcs["saveFile"]("x", "md") is None  # pas de fenêtre / no window
    assert funcs["saveFile"]("x", "exe") is None


@pytest.fixture
def profile(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Profil local fictif (Path.home() lit USERPROFILE sous Windows, HOME ailleurs) / fictitious local profile."""
    home = tmp_path / "profil"
    home.mkdir()
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("HOME", str(home))
    return home


def _record_disk(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Chemins touchés par lstat et stat pendant le test / paths touched by lstat and stat during the test."""
    import os

    touched: list[str] = []
    real_lstat, real_stat = os.lstat, os.stat

    def lstat(path, *a, **k):
        touched.append(str(path))
        return real_lstat(path, *a, **k)

    def stat(path, *a, **k):
        touched.append(str(path))
        return real_stat(path, *a, **k)

    monkeypatch.setattr(os, "lstat", lstat)
    monkeypatch.setattr(os, "stat", stat)
    return touched


def test_dialogs_never_start_in_a_network_folder(profile: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
                                                ) -> None:
    """C9 : « Documents » redirigé vers un partage ou un lecteur réseau → la boîte s'ouvre dans le profil local, sans
    jamais toucher le partage (un fichier choisi là serait refusé) / Documents redirected to the network: the dialog
    opens in the local profile, and the share is never touched."""
    for remote in ("\\\\203.0.113.7\\maisons\\alice\\Documents", "//203.0.113.7/maisons/alice/Documents"):
        monkeypatch.setattr(desktop, "_shell_documents", lambda r=remote: Path(r))
        touched = _record_disk(monkeypatch)
        assert desktop.dialog_dir() == profile
        assert not any("203.0.113.7" in p for p in touched), touched
    if sys.platform == "win32":  # lecteur réseau (H: mappé) / mapped network drive
        real = winutil.drive_type
        monkeypatch.setattr(winutil, "drive_type", lambda root: winutil.DRIVE_REMOTE if root.upper().startswith("H:")
                            else real(root))
        monkeypatch.setattr(desktop, "_shell_documents", lambda: Path("H:\\Documents"))
        touched = _record_disk(monkeypatch)
        assert desktop.dialog_dir() == profile and not any(p.upper().startswith("H:") for p in touched)
    local_docs = tmp_path / "Documents locaux"
    local_docs.mkdir()
    monkeypatch.setattr(desktop, "_shell_documents", lambda: local_docs)
    assert desktop.dialog_dir() == local_docs  # local : gardé / local: kept
    monkeypatch.setattr(desktop, "_shell_documents", lambda: tmp_path / "absent")
    assert desktop.dialog_dir() == profile  # absent : le profil / missing: the profile


def test_pick_and_save_dialogs_open_in_the_local_folder(profile: Path, tmp_path: Path,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    use_tmp_home(tmp_path, monkeypatch)
    monkeypatch.setattr(desktop, "_shell_documents", lambda: Path("\\\\203.0.113.7\\maisons\\alice\\Documents"))
    app = desktop.Desktop()
    opened: list[tuple[str, dict]] = []
    monkeypatch.setattr(app, "file_dialog", lambda kind, **kw: opened.append((kind, kw)) or [])
    funcs = {f.__name__: f for f in desktop.native_api(app)}
    assert funcs["pickFiles"]() == [] and funcs["pickFiles"]("model") == []
    assert funcs["saveFile"]("rapport", "html") is None
    assert [k for k, _kw in opened] == ["open", "open", "save"]
    assert all(kw["directory"] == str(profile) for _k, kw in opened)


def test_save_dialog_takes_the_file_extension_and_appends_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch
                                                             ) -> None:
    """Export dans le format du document : `saveFile` reçoit l'extension du fichier (docx, xlsx…), propose le bon
    type et l'ajoute au nom choisi s'il ne l'a pas / same-format export: `saveFile` gets the file extension, offers
    the right type and appends it to the chosen name when missing."""
    use_tmp_home(tmp_path, monkeypatch)
    app = desktop.Desktop()
    answers: list[str] = []
    seen: list[dict] = []

    def dialog(kind: str, **kw: object) -> list[str]:
        seen.append({"kind": kind, **kw})
        return [answers[-1]]

    monkeypatch.setattr(app, "file_dialog", dialog)
    save = {f.__name__: f for f in desktop.native_api(app)}["saveFile"]
    for ext in ("docx", "xlsx", "pptx", "odt", "ods", "odp", "csv", "tsv", "pdf", "md", "txt", "html", "json"):
        answers.append(str(tmp_path / f"sortie_{ext}"))
        path = save("Note de [PERSONNE_1] - version protégée", ext)
        assert path == str(tmp_path / f"sortie_{ext}.{ext}"), ext
        assert seen[-1]["kind"] == "save" and seen[-1]["file_types"] == (desktop.EXPORT_TYPES[ext],)
        assert seen[-1]["save_filename"] == f"Note de [PERSONNE_1] - version protégée.{ext}"
        assert app.reveal_allowed(Path(path))  # « Afficher dans l'Explorateur » / "Show in Explorer"
    answers.append(str(tmp_path / "Rapport.DOCX"))
    assert save("Rapport", "DOCX") == str(tmp_path / "Rapport.DOCX")  # extension déjà là / already there
    answers.append(str(tmp_path / "classeur.docx"))
    assert save("classeur", "xlsx") == str(tmp_path / "classeur.docx.xlsx")  # jamais le mauvais type / never wrong
    calls = len(seen)
    for refused in ("file", "exe", "../docx", "doc", "docx "):
        assert save("x", refused) is None
    assert len(seen) == calls  # aucune boîte pour un type inconnu / no dialog for an unknown type
    assert desktop.EXPORT_TYPES["docx"] == "Document Word (*.docx)"
    assert desktop.EXPORT_TYPES["pdf"] == "Document PDF (*.pdf)"
    assert desktop.EXPORT_TYPES["tsv"] == "Tableur TSV (*.tsv)"
    assert all(label.endswith(f"(*.{ext})") for ext, label in desktop.EXPORT_TYPES.items())


def test_reveal_runs_explorer_by_absolute_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """SEC-12 : jamais « explorer.exe » cherché dans le dossier courant / never searched in the current folder."""
    use_tmp_home(tmp_path, monkeypatch)
    calls: list[tuple] = []
    monkeypatch.setattr(desktop.subprocess, "Popen", lambda *a, **k: calls.append((a, k)))
    app = desktop.Desktop()
    reveal = {f.__name__: f for f in desktop.native_api(app)}["revealInExplorer"]
    exported = tmp_path / "dossier avec espace" / "rapport.md"
    exported.parent.mkdir()
    exported.write_text("fictif", encoding="utf-8")
    app.allow_reveal(exported)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "explorer.exe").write_bytes(b"MZ")  # binaire planté dans le dossier courant / planted binary
    assert reveal(str(exported)) is True
    (cmd,), kwargs = calls[0]
    explorer = kwargs["executable"]
    assert Path(explorer).is_absolute() and Path(explorer).name.lower() == "explorer.exe"
    assert Path(explorer).parent != tmp_path and Path(explorer).is_file()
    assert cmd == f'"{explorer}" /select,"{exported}"'
    assert reveal('C:\\x"y.md') is False  # pas de guillemet dans la ligne de commande / no quote injection


# --- Pont pywebview et navigation (SEC-2, SEC-3) / pywebview bridge and navigation ---------------------------------

@pytest.fixture
def bridge_window(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Vraie fenêtre pywebview (jamais affichée) construite comme dans l'application / real, never shown window."""
    webview = pytest.importorskip("webview")
    home = use_tmp_home(tmp_path, monkeypatch)
    app = desktop.Desktop()
    app.origin, app.url = "http://127.0.0.1:50999", "http://127.0.0.1:50999/?k=cle-fictive"
    window = app.create_window()
    returned: list[str] = []
    window.evaluate_js = lambda script, *a, **k: returned.append(script)  # pas de moteur web / no web engine
    try:
        yield window, returned, home, app
    finally:
        if window in webview.windows:
            webview.windows.remove(window)


def _call(window, name: str, params: list, returned: list[str], wait: float = 2.0) -> str | None:
    import time

    from webview.util import js_bridge_call

    before = len(returned)
    js_bridge_call(window, name, params, "1")
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline and len(returned) == before:
        time.sleep(0.01)
    return returned[before] if len(returned) > before else None


def test_bridge_exposes_only_the_four_functions(bridge_window, caplog: pytest.LogCaptureFixture) -> None:
    """SEC-2 : depuis la page, aucun chemin « _host… », « __class__… » ni autre attribut ne se résout / from the
    page, no attribute path resolves (the probe reached `_host.window.gui.os.system` before the fix)."""
    import logging

    window, returned, _home, _app = bridge_window
    assert sorted(window._functions) == sorted(desktop.NATIVE_FUNCTIONS)
    caplog.set_level(logging.ERROR, logger="pywebview")
    for name in ("_host", "_host.window", "_host.window.gui.os.system", "_host.app.state.services.pipeline.original",
                 "_host.reveal_allowed", "__class__", "__class__.__base__.__subclasses__", "__init__",
                 "pickFiles.__globals__", "revealInExplorer.__closure__", "window", "app", "os.system"):
        assert _call(window, name, [], returned, wait=0.2) is None, name
        assert f"Function {name}() does not exist" in caplog.text, name
    # Une fonction légitime répond, avec une valeur JSON seulement / a legitimate function answers with JSON only.
    result = _call(window, "revealInExplorer", ["relatif"], returned)
    assert result is not None and "{value: 'false'}" in result
    result = _call(window, "openExternal", ["https://evil.example/"], returned)
    assert result is not None and "{value: 'false'}" in result


def test_navigation_allowlist() -> None:
    origin = "http://127.0.0.1:50999"
    ok = ("http://127.0.0.1:50999/", "http://127.0.0.1:50999/?k=cle", "http://127.0.0.1:50999/documents/d_0",
          "blob:http://127.0.0.1:50999/1b4e28ba-2fa1-11d2-883f-0016d3cca427")
    refused = ("https://github.com/FlowLineIntegration/GDPRGuardian", "http://127.0.0.1:51000/",
               "http://localhost:50999/", "file:///C:/Users/x/Downloads/piege.html", "file://attacker/share/x.exe",
               "http://127.0.0.1:50999@evil.example/", "http://user@127.0.0.1:50999/", "about:blank",
               "data:text/html,<script>1</script>", "javascript:alert(1)", "ms-settings:privacy", "",
               "blob:https://evil.example/x", "http://127.0.0.1:50999\n/", "https://127.0.0.1:50999/")
    assert all(desktop.navigation_allowed(u, origin) for u in ok)
    assert not any(desktop.navigation_allowed(u, origin) for u in refused)


class _Event:
    def __init__(self) -> None:
        self.handlers: list = []

    def __iadd__(self, handler):  # comme un événement .NET sous pythonnet / like a .NET event under pythonnet
        self.handlers.append(handler)
        return self


class _Args:
    def __init__(self, uri: str, success: bool = True) -> None:
        self.Uri, self.Cancel, self.Handled, self.IsSuccess = uri, False, False, success


def test_window_guard_cancels_foreign_navigation_and_filters_new_windows() -> None:
    """SEC-3 : un lien glissé, une redirection ou `file://` sont annulés ; `window.open` passe par la liste blanche
    d'`openExternal`, jamais par ShellExecute directement / dropped links, redirects and file:// are cancelled;
    window.open goes through the openExternal allow-list."""
    opened: list[str] = []
    guard = desktop.WindowGuard("http://127.0.0.1:50999", opener=lambda u: opened.append(u) or True)

    class Core:
        FrameNavigationStarting = _Event()

    class Control:
        NavigationStarting = _Event()
        CoreWebView2InitializationCompleted = _Event()
        CoreWebView2 = Core()

    class Browser:
        webview = Control()

        def on_new_window_request(self, sender, args):  # celui de pywebview : webbrowser.open(…) / pywebview's
            raise AssertionError("ShellExecute direct / direct ShellExecute")

    class Form:
        browser = Browser()

    form = Form()
    guard.install(form)
    assert guard.installed
    nav = form.browser.webview.NavigationStarting.handlers[0]
    for uri, cancelled in (("http://127.0.0.1:50999/?k=cle", False), ("https://evil.example/page", True),
                           ("file:///C:/Users/x/Downloads/piege.html", True), ("http://127.0.0.1:50999/", False)):
        args = _Args(uri)
        nav(None, args)
        assert args.Cancel is cancelled, uri
    # Initialisation terminée : la garde des cadres est posée / frame guard installed once ready.
    ready = form.browser.webview.CoreWebView2InitializationCompleted.handlers[0]
    ready(form.browser.webview, _Args("", success=True))
    frame_args = _Args("https://evil.example/frame")
    Core.FrameNavigationStarting.handlers[0](None, frame_args)
    assert frame_args.Cancel is True
    # pywebview s'abonne à `browser.on_new_window_request` à l'initialisation : c'est désormais la nôtre.
    new_window = form.browser.on_new_window_request
    for uri in ("file://attacker/share/x.exe", "ms-msdt:/id x", "https://evil.example/", "http://github.com/x"):
        args = _Args(uri)
        new_window(None, args)
        assert args.Handled is True and uri not in opened
    good = "https://github.com/FlowLineIntegration/GDPRGuardian/issues/new"
    args = _Args(good)
    new_window(None, args)
    assert args.Handled is True and opened == [good]
    assert guard.refused >= 5


def test_window_guard_refuses_an_unexpected_renderer() -> None:
    class OtherRenderer:  # imite un autre moteur (MSHTML) / mimics another renderer
        webview = object()

    class Form:
        browser = OtherRenderer()

    guard = desktop.WindowGuard("http://127.0.0.1:50999")
    with pytest.raises(RuntimeError):  # la fenêtre se fermera / the window will close
        guard.install(Form())
    assert not guard.installed


def test_create_window_installs_the_guard_before_show(bridge_window, monkeypatch: pytest.MonkeyPatch) -> None:
    window, _returned, _home, app = bridge_window
    assert len(window.events.before_show) == 1 and app.guard is not None and not app.guard.installed
    assert window._js_api is not None and dir(window._js_api) == []
    assert getattr(window._js_api, "__class__", None) is None


def test_webview2_args_and_geometry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", raising=False)
    desktop.configure_webview2_environment()
    import os

    args = os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"]
    assert "--disable-background-networking" in args and "ElasticOverscroll" in args
    assert args.count("--disable-features=") == 1
    size, min_size = desktop.window_geometry()
    assert min_size[0] <= size[0] <= 1440 and min_size[1] <= size[1] <= 920


@pytest.mark.skipif(sys.platform != "win32", reason="Windows seulement / Windows only")
def test_single_instance_mutex_and_webview2(tmp_path: Path) -> None:
    name = winutil.instance_mutex_name(tmp_path)
    assert name.startswith("Local\\GardienRGPD-") and name != winutil.instance_mutex_name(tmp_path / "autre")
    first = winutil.SingleInstance(name)
    second = winutil.SingleInstance(name)
    try:
        assert first.acquired and not second.acquired
    finally:
        second.release()
        first.release()
    third = winutil.SingleInstance(name)
    assert third.acquired
    third.release()
    version = winutil.webview2_version()
    assert version is None or version.count(".") == 3
    assert winutil.memory_mb() > 0 and winutil.physical_cores() >= 1


def test_signal_without_running_instance(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    use_tmp_home(tmp_path, monkeypatch)
    assert desktop.signal_running_instance() is False


@pytest.mark.parametrize("portable", [True, False])
def test_run_shows_a_message_box_when_the_data_folder_is_denied(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                                portable: bool) -> None:
    """Contrat C12 : boîte de message bilingue, code 2, rien d'autre (ni instance unique, ni serveur, ni fenêtre) /
    C12: bilingual message box, code 2, nothing else (no single instance, no server, no window)."""
    from gardien import APP_NAME, config

    use_tmp_home(tmp_path, monkeypatch)

    def denied() -> None:
        raise config.DataDirDenied(portable)

    def never(*_a: object, **_k: object) -> None:
        raise AssertionError("rien ne doit démarrer / nothing may start")

    shown: list[tuple[str, str, int]] = []
    monkeypatch.setattr(config, "check_data_dir_access", denied)
    monkeypatch.setattr(winutil, "SingleInstance", never)
    monkeypatch.setattr(desktop, "Desktop", never)
    monkeypatch.setattr(winutil, "message_box", lambda text, title, flags=0: shown.append((text, title, flags)) or 1)
    assert desktop.run() == 2
    text = config.DATA_DIR_DENIED_PORTABLE if portable else config.DATA_DIR_DENIED
    assert shown == [(f"{text['fr']}\n\n— {text['en']}", APP_NAME, winutil.MB_OK | winutil.MB_ICONERROR)]
