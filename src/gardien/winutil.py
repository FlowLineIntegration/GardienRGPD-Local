"""Petits outils Windows : instance unique, WebView2, boîtes de message, écran, mémoire, chemins locaux / small
Windows helpers.

Tout passe par `ctypes` et `winreg` (aucune dépendance) ; hors Windows, chaque fonction rend une valeur neutre pour
que les tests et le développement fonctionnent. Les objets tâche (Job Objects) qui tuent llama-server avec son
propriétaire vivent dans `gardien.llm.runtime.JobObject` (écrit par le lot « llm ») : ils ne sont pas dupliqués ici.
Everything goes through `ctypes` and `winreg` (no dependency); outside Windows each function returns a neutral value
so tests and development work. The Job Objects that kill llama-server with its owner live in
`gardien.llm.runtime.JobObject` (written by the "llm" owner): they are not duplicated here.

`check_local_path` est le seul contrôle des chemins reçus de l'extérieur (serveur MCP, API locale) : il refuse les
partages réseau, les chemins de périphérique et les lecteurs réseau AVANT tout accès au disque, car ouvrir un chemin
réseau ferait sortir une connexion SMB ou WebDAV (avec authentification NTLM) que la garde réseau de Python ne voit pas.
`check_local_path` is the single check for paths received from outside (MCP server, local API): it refuses network
shares, device paths and network drives BEFORE any filesystem access, because opening a network path would make an
SMB or WebDAV connection (with NTLM authentication) that Python's network guard cannot see.
"""

from __future__ import annotations

import ctypes
import hashlib
import os
import re
import sys
from pathlib import Path, PureWindowsPath

IS_WINDOWS = sys.platform == "win32"

# Boîtes de message / message boxes (MessageBoxW).
MB_OK = 0x0
MB_OKCANCEL = 0x1
MB_YESNO = 0x4
MB_ICONERROR = 0x10
MB_ICONWARNING = 0x30
MB_ICONINFORMATION = 0x40
MB_DEFBUTTON1 = 0x0
MB_SETFOREGROUND = 0x10000
MB_TOPMOST = 0x40000
IDOK = 1
IDCANCEL = 2
IDYES = 6
IDNO = 7

_ERROR_ALREADY_EXISTS = 183
# Client « Evergreen » du runtime WebView2 (identifiant publié par Microsoft) / WebView2 Evergreen runtime client id.
_WEBVIEW2_CLIENT = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"

if IS_WINDOWS:
    from ctypes import wintypes

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _u32 = ctypes.WinDLL("user32", use_last_error=True)
    _k32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    _k32.CreateMutexW.restype = wintypes.HANDLE
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]
    _k32.CloseHandle.restype = wintypes.BOOL
    _u32.MessageBoxW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT]
    _u32.MessageBoxW.restype = ctypes.c_int
    _u32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    _u32.ShowWindow.restype = wintypes.BOOL
    _u32.IsIconic.argtypes = [wintypes.HWND]
    _u32.IsIconic.restype = wintypes.BOOL
    _u32.SetForegroundWindow.argtypes = [wintypes.HWND]
    _u32.SetForegroundWindow.restype = wintypes.BOOL
    _u32.AllowSetForegroundWindow.argtypes = [wintypes.DWORD]
    _u32.AllowSetForegroundWindow.restype = wintypes.BOOL
    _u32.SystemParametersInfoW.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT]
    _u32.SystemParametersInfoW.restype = wintypes.BOOL
    _k32.GetDriveTypeW.argtypes = [wintypes.LPCWSTR]
    _k32.GetDriveTypeW.restype = wintypes.UINT
    _k32.GetSystemWindowsDirectoryW.argtypes = [wintypes.LPWSTR, wintypes.UINT]
    _k32.GetSystemWindowsDirectoryW.restype = wintypes.UINT


# --- Instance unique / single instance ----------------------------------------------------------------------------

def instance_mutex_name(data_dir: Path) -> str:
    """Un nom par dossier de données : la clé USB portable et le poste ne se gênent pas / one name per data folder."""
    digest = hashlib.sha256(os.path.normcase(str(Path(data_dir).resolve())).encode("utf-8")).hexdigest()[:16]
    return f"Local\\GardienRGPD-{digest}"


class SingleInstance:
    """Mutex nommé gardé toute la vie du processus / named mutex held for the whole process lifetime.

    Jamais pour le serveur MCP : Claude Desktop et Claude Code lancent chacun le leur.
    Never for the MCP server: Claude Desktop and Claude Code each start their own.
    """

    def __init__(self, name: str) -> None:
        self.name = name
        self._handle: int | None = None
        self.acquired = True
        if not IS_WINDOWS:
            return
        handle = _k32.CreateMutexW(None, False, name)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        if ctypes.get_last_error() == _ERROR_ALREADY_EXISTS:
            _k32.CloseHandle(handle)
            self.acquired = False
            return
        self._handle = int(handle)

    def release(self) -> None:
        if self._handle is not None:
            _k32.CloseHandle(self._handle)
            self._handle = None


# --- WebView2 -------------------------------------------------------------------------------------------------------

def webview2_version() -> str | None:
    """Version du runtime WebView2 installé, ou None / installed WebView2 runtime version, or None.

    pywebview 6 se replie en silence sur MSHTML (Internet Explorer 11) quand il ne trouve pas WebView2 : l'application
    vérifie donc elle-même, comme lui (clé `pv` d'EdgeUpdate, machine puis utilisateur).
    pywebview 6 silently falls back to MSHTML (IE11) when WebView2 is missing: the app checks by itself, like it does.
    """
    if not IS_WINDOWS:
        return None
    import winreg

    for root, path in ((winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\WOW6432Node\\" + _WEBVIEW2_CLIENT),
                       (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\" + _WEBVIEW2_CLIENT),
                       (winreg.HKEY_CURRENT_USER, "Software\\" + _WEBVIEW2_CLIENT)):
        try:
            with winreg.OpenKey(root, path) as key:
                value, _kind = winreg.QueryValueEx(key, "pv")
        except OSError:
            continue
        if isinstance(value, str) and value and value != "0.0.0.0":
            return value
    return None


def dotnet_framework_ok() -> bool:
    """.NET Framework 4.6.2 ou plus (exigé par pywebview pour WebView2) / 4.6.2+ (needed by pywebview)."""
    if not IS_WINDOWS:
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full") as key:
            release, _kind = winreg.QueryValueEx(key, "Release")
    except OSError:
        return False
    return isinstance(release, int) and release >= 394802


def apps_use_dark_theme() -> bool:
    """Thème sombre des applications Windows / Windows "apps" dark theme."""
    if not IS_WINDOWS:
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            value, _kind = winreg.QueryValueEx(key, "AppsUseLightTheme")
    except OSError:
        return False
    return value == 0


# --- Fenêtres / windows ---------------------------------------------------------------------------------------------

def message_box(text: str, title: str, flags: int = MB_OK | MB_ICONINFORMATION) -> int:
    """Boîte de message native ; rend le bouton choisi (IDOK, IDYES…) / native message box; returns the button."""
    if not IS_WINDOWS:
        return IDCANCEL
    return int(_u32.MessageBoxW(None, text, title, flags | MB_SETFOREGROUND))


def allow_set_foreground(pid: int) -> bool:
    """Autorise `pid` à passer au premier plan (appelé par la seconde instance) / let `pid` take the foreground."""
    if not IS_WINDOWS:
        return False
    return bool(_u32.AllowSetForegroundWindow(int(pid)))


def bring_to_front(hwnd: int) -> bool:
    """Restaure la fenêtre si elle est réduite et la met au premier plan / restore if minimised, bring to front."""
    if not IS_WINDOWS or not hwnd:
        return False
    sw_restore, sw_show = 9, 5
    _u32.ShowWindow(hwnd, sw_restore if _u32.IsIconic(hwnd) else sw_show)
    return bool(_u32.SetForegroundWindow(hwnd))


def work_area() -> tuple[int, int] | None:
    """Largeur et hauteur utiles de l'écran principal, en pixels logiques (96 ppp) / usable primary screen size in
    logical pixels (96 dpi), or None."""
    if not IS_WINDOWS:
        return None
    rect = wintypes.RECT()
    spi_getworkarea = 0x0030
    if not _u32.SystemParametersInfoW(spi_getworkarea, 0, ctypes.byref(rect), 0):
        return None
    width, height = rect.right - rect.left, rect.bottom - rect.top
    scale = 1.0
    try:
        if _u32.IsProcessDPIAware():
            scale = _u32.GetDpiForSystem() / 96.0
    except (AttributeError, OSError):
        scale = 1.0
    if scale <= 0:
        scale = 1.0
    return int(width / scale), int(height / scale)


def windows_dir() -> str:
    """Dossier de Windows (`GetSystemWindowsDirectoryW`, pas une variable d'environnement) / Windows folder."""
    if IS_WINDOWS:
        buf = ctypes.create_unicode_buffer(300)
        n = int(_k32.GetSystemWindowsDirectoryW(buf, 300))
        if 0 < n < 300 and buf.value:
            return buf.value
    return os.environ.get("SYSTEMROOT") or r"C:\Windows"


# --- Chemins locaux / local paths -----------------------------------------------------------------------------------

DRIVE_UNKNOWN = 0
DRIVE_NO_ROOT_DIR = 1
DRIVE_REMOTE = 4
MAX_PATH_CHARS = 4096
MAX_LINK_DEPTH = 8
_REPARSE_POINT = 0x400  # FILE_ATTRIBUTE_REPARSE_POINT
_DRIVE_RE = re.compile(r"^[A-Za-z]:$")


# Contrat C9 : ce que l'utilisateur doit faire d'un fichier sur un lecteur réseau (import par chemin refusé, le
# glisser dans la fenêtre l'envoie en mémoire) / contract C9: what the user should do with a file on a network drive.
NETWORK_PATH_FR = ("Ce fichier est sur un lecteur réseau. Copiez-le d’abord sur cet ordinateur, ou glissez-le dans la "
                   "fenêtre.")
NETWORK_PATH_EN = "This file is on a network drive. Copy it to this computer first, or drag it into the window."
# Import du modèle (choisi par chemin seulement) et dossier d'export / model import (by path only) and export folder.
NETWORK_MODEL_FR = "Ce fichier est sur un lecteur réseau. Copiez-le d’abord sur cet ordinateur."
NETWORK_MODEL_EN = "This file is on a network drive. Copy it to this computer first."
NETWORK_FOLDER_FR = "Ce dossier est sur un lecteur réseau. Choisissez un dossier de cet ordinateur."
NETWORK_FOLDER_EN = "This folder is on a network drive. Choose a folder on this computer."
_PATH_MESSAGES = {
    "network_path": (NETWORK_PATH_FR, NETWORK_PATH_EN),
    "relative_path": ("Chemin absolu attendu", "Absolute path expected"),
    "invalid_path": ("Chemin invalide", "Invalid path"),
}


class LocalPathError(ValueError):
    """Chemin refusé avant tout accès au disque / path refused before any filesystem access.

    `code` : `invalid_path` (vide, trop long, chemin de périphérique `\\\\?\\` ou `\\\\.\\`, boucle de liens, élément
    illisible), `relative_path` (pas absolu) ou `network_path` (partage UNC, lecteur réseau, lien vers un partage) ;
    `fr` / `en` : le message pour l'utilisateur (C9 pour `network_path`).
    `code`: invalid_path, relative_path or network_path; `fr` / `en`: the user message (C9 for network_path).
    """

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code
        self.fr, self.en = _PATH_MESSAGES.get(code, _PATH_MESSAGES["invalid_path"])


def drive_type(root: str) -> int:
    """Type du lecteur (`GetDriveTypeW`, table locale : aucune connexion) / drive type (local table, no connection)."""
    if not IS_WINDOWS:
        return DRIVE_UNKNOWN
    return int(_k32.GetDriveTypeW(root))


def _starts_with_two_separators(text: str) -> bool:
    return len(text) >= 2 and text[0] in "\\/" and text[1] in "\\/"


def _classify_double_slash(text: str) -> str:
    """`\\\\serveur\\partage`, `/\\serveur`, `\\\\?\\UNC\\…` → réseau ; `\\\\?\\C:`, `\\\\.\\pipe` → périphérique."""
    norm = text.replace("/", "\\")
    if norm[:4] in ("\\\\?\\", "\\\\.\\"):
        return "network_path" if norm[4:8].upper() == "UNC\\" else "invalid_path"
    return "network_path"


def _drive_problem(drive: str) -> str | None:
    if not _DRIVE_RE.match(drive):
        return "network_path" if drive.startswith(("\\\\", "//")) else "invalid_path"
    if drive_type(drive + "\\") == DRIVE_REMOTE:  # lecteur réseau (net use, WebDAV) / mapped network drive
        return "network_path"
    return None


def _link_target_problem(target: str, link: str, depth: int) -> str | None:
    """Cible d'un lien symbolique ou d'une jonction, jugée sans la suivre / link target, judged without following."""
    text = target
    for prefix in ("\\\\?\\", "\\??\\"):
        if text.startswith(prefix):
            rest = text[len(prefix):]
            if rest[:4].upper() == "UNC\\":
                return "network_path"
            if rest[:7].lower() == "volume{":  # point de montage d'un volume / volume mount point
                root = "\\\\?\\" + rest.split("\\", 1)[0] + "\\"
                return "network_path" if drive_type(root) == DRIVE_REMOTE else None
            text = rest
            break
    if _starts_with_two_separators(text):
        return "network_path"
    if not PureWindowsPath(text).is_absolute():  # relative au dossier du lien / relative to the link's folder
        text = os.path.join(os.path.dirname(link), text)
    return _walk_problem(os.path.abspath(text), depth + 1)


def _walk_problem(full: str, depth: int) -> str | None:
    """Lecteur, puis chaque élément du chemin depuis la racine, avec `lstat` (qui ne suit pas le dernier lien) : un lien
    ou une jonction vers un partage est refusé avant d'être traversé. Drive, then each component from the root with
    `lstat`: a link or junction to a share is refused before it is traversed."""
    if depth > MAX_LINK_DEPTH:
        return "invalid_path"
    pure = PureWindowsPath(full)
    problem = _drive_problem(pure.drive)
    if problem:
        return problem
    current = pure.anchor
    for part in pure.parts[1:]:
        current = os.path.join(current, part)
        try:
            st = os.lstat(current)
        except (FileNotFoundError, NotADirectoryError):
            return None  # élément absent : rien au-delà ne peut être un lien / missing: nothing beyond can be a link
        except OSError:
            # Élément présent mais illisible (accès refusé…) : la suite du chemin ne peut pas être jugée, et un lien
            # vers un partage y serait suivi plus tard ; refus. Present but unreadable (access denied…): the rest
            # cannot be judged, and a link to a share there would be followed later; refused.
            return "invalid_path"
        if not getattr(st, "st_file_attributes", 0) & _REPARSE_POINT:
            continue
        try:
            target = os.readlink(current)
        except (OSError, ValueError):
            continue  # point d'analyse qui n'est pas un lien (fichier OneDrive…) / not a link (cloud file…)
        problem = _link_target_problem(target, current, depth)
        if problem:
            return problem
    return None


def check_local_path(value: object) -> Path:
    """Chemin absolu sur un disque local, normalisé (`GetFullPathNameW`, simple calcul sur la chaîne) ; lève
    `LocalPathError` sans jamais toucher un partage réseau / absolute path on a local disk, normalised by a pure
    string operation; raises `LocalPathError` without ever touching a network share.

    Refusés : tout chemin commençant par deux séparateurs, quel que soit leur mélange (`\\\\h\\s`, `//h/s`, `/\\h\\s`,
    `\\/h/s`, `\\\\?\\UNC\\…`, `\\\\.\\…`), un lecteur réseau (`GetDriveTypeW` = DRIVE_REMOTE), un lien ou une jonction
    vers un partage. Refused: any path starting with two separators of any mix, a network drive, a link to a share.
    """
    if not isinstance(value, str):
        raise LocalPathError("invalid_path")
    text = value.strip().strip('"').strip()
    if not text or len(text) > MAX_PATH_CHARS or "\x00" in text:
        raise LocalPathError("invalid_path")
    if _starts_with_two_separators(text):
        raise LocalPathError(_classify_double_slash(text))
    if not IS_WINDOWS:  # pragma: no cover - développement hors Windows
        path = Path(text)
        if not path.is_absolute():
            raise LocalPathError("relative_path")
        return path
    if not PureWindowsPath(text).is_absolute():
        raise LocalPathError("relative_path")
    full = os.path.abspath(text)
    if _starts_with_two_separators(full):  # nom réservé devenu « \\.\CON »… / reserved name turned device path
        raise LocalPathError(_classify_double_slash(full))
    problem = _walk_problem(full, 0)
    if problem:
        raise LocalPathError(problem)
    return Path(full)


# --- Matériel / hardware --------------------------------------------------------------------------------------------

def memory_mb() -> int:
    """Mémoire vive totale (Mo) / total RAM (MB)."""
    try:
        import psutil

        return int(psutil.virtual_memory().total // 2**20)
    except Exception:  # psutil absent ou refusé / missing or denied
        return 0


def physical_cores() -> int:
    """Cœurs physiques (au moins 1) / physical cores (at least 1)."""
    try:
        import psutil

        return int(psutil.cpu_count(logical=False) or max(1, (os.cpu_count() or 2) // 2))
    except Exception:
        return max(1, (os.cpu_count() or 2) // 2)
