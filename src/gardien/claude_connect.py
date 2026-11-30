"""Brancher le serveur MCP sur Claude Desktop, donner la commande pour Claude Code / connect the MCP server.

Claude Desktop lit `claude_desktop_config.json` ; selon la façon dont il a été installé, ce fichier est à l'un de ces
endroits (vérifiés sur un poste avec l'installation MSIX, désormais celle par défaut) :
1. `%LOCALAPPDATA%\\Claude-Data\\<nom de famille du paquet, en minuscules>\\claude_desktop_config.json` ;
2. `%LOCALAPPDATA%\\Packages\\<nom de famille du paquet>\\LocalCache\\Roaming\\Claude\\claude_desktop_config.json` ;
3. `%APPDATA%\\Claude\\claude_desktop_config.json` (installation classique).
Claude Desktop reads `claude_desktop_config.json`; depending on how it was installed, the file is in one of these
places (checked on a computer with the MSIX install, now the default one).

Brancher : ajoute `mcpServers["gardien-rgpd"]` à chaque fichier présent, sans toucher aux autres clés, après une copie
`*.bak-gardien`, par écriture atomique. Débrancher : retire seulement notre clé. Un fichier illisible (JSON invalide)
n'est jamais réécrit. Il faut ensuite quitter complètement Claude et le relancer.
Connect: adds our key to every file present, keeping every other key, after a `*.bak-gardien` copy, atomically.
Disconnect: removes only our key. An unreadable file (invalid JSON) is never rewritten. Claude must then be fully
quit and restarted.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from . import config
from .settings import atomic_write_text

SERVER_KEY = "gardien-rgpd"
CONFIG_NAME = "claude_desktop_config.json"
BACKUP_SUFFIX = ".bak-gardien"
MCP_EXE_NAME = "GardienRGPD-mcp.exe"
NNBSP = chr(0x202F)
RESTART_HINT = {
    "fr": f"Quittez complètement Claude (icône près de l’horloge{NNBSP}: Quitter), puis rouvrez-le.",
    "en": "Fully quit Claude (icon near the clock: Quit), then open it again.",
}


class ClaudeConfigError(Exception):
    """Configuration de Claude impossible à modifier, message bilingue sûr / cannot change Claude's configuration."""

    def __init__(self, code: str, message_fr: str, message_en: str, http_status: int = 409) -> None:
        super().__init__(f"{message_fr} / {message_en}")
        self.code, self.fr, self.en, self.http_status = code, message_fr, message_en, http_status

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "fr": self.fr, "en": self.en}


# --- Commande du serveur / server command --------------------------------------------------------------------------

def mcp_command() -> tuple[str, list[str]]:
    """Programme et arguments qui lancent le serveur MCP / program and arguments that start the MCP server.

    Application installée : `GardienRGPD-mcp.exe`, à côté de `GardienRGPD.exe`. Développement : l'interpréteur du
    projet avec `-m gardien mcp` (python.exe, pas pythonw.exe : le serveur parle sur stdio).
    Installed app: `GardienRGPD-mcp.exe` next to `GardienRGPD.exe`. Development: the project interpreter with
    `-m gardien mcp` (python.exe, not pythonw.exe: the server talks over stdio).
    """
    if config.is_frozen():
        return str(config.exe_dir() / MCP_EXE_NAME), []
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and (exe.parent / "python.exe").is_file():
        exe = exe.parent / "python.exe"
    return str(exe), ["-m", "gardien", "mcp"]


def server_env(env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Variables à transmettre : le dossier de données s'il a été choisi (GARDIEN_HOME) / env to pass on."""
    env = os.environ if env is None else env
    home = env.get("GARDIEN_HOME")
    return {"GARDIEN_HOME": str(Path(home).resolve())} if home else {}


def server_entry(env: Mapping[str, str] | None = None) -> dict[str, Any]:
    command, args = mcp_command()
    entry: dict[str, Any] = {"command": command, "args": list(args)}
    extra = server_env(env)
    if extra:
        entry["env"] = extra
    return entry


def _quote(arg: str) -> str:
    return f'"{arg}"' if (not arg or any(c in arg for c in " \t&()^;,'")) else arg


def claude_code_command(env: Mapping[str, str] | None = None) -> str:
    """Commande à coller dans un terminal pour Claude Code / command to paste in a terminal for Claude Code."""
    command, args = mcp_command()
    parts = ["claude", "mcp", "add", "--transport", "stdio", "--scope", "user"]
    for key, value in server_env(env).items():
        parts += ["-e", f"{key}={_quote(value)}" if " " in value else f"{key}={value}"]
    parts += [SERVER_KEY, "--", f'"{command}"', *(_quote(a) for a in args)]
    return " ".join(parts)


# --- Fichiers de Claude Desktop / Claude Desktop files ----------------------------------------------------------

def _package_families(local: Path) -> list[str]:
    """Noms de famille des paquets MSIX de Claude (« Claude_pzs8sxrjxfjjc ») / MSIX package family names."""
    names: list[str] = []
    packages = local / "Packages"
    try:
        for p in sorted(packages.iterdir()):
            if p.is_dir() and p.name.lower().startswith("claude_"):
                names.append(p.name)
    except OSError:
        pass
    data = local / "Claude-Data"
    try:
        for p in sorted(data.iterdir()):
            if p.is_dir() and p.name.lower().startswith("claude_") and \
                    p.name.lower() not in (n.lower() for n in names):
                names.append(p.name)
    except OSError:
        pass
    return names


def candidate_configs(env: Mapping[str, str] | None = None) -> list[Path]:
    """Tous les emplacements possibles, dans l'ordre de la SPEC §10 / every possible location, in SPEC §10 order."""
    env = os.environ if env is None else env
    local = Path(env.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    roaming = Path(env.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    families = _package_families(local)
    out: list[Path] = []
    for pfn in families:
        out.append(local / "Claude-Data" / pfn.lower() / CONFIG_NAME)
    for pfn in families:
        out.append(local / "Packages" / pfn / "LocalCache" / "Roaming" / "Claude" / CONFIG_NAME)
    out.append(roaming / "Claude" / CONFIG_NAME)
    seen: set[str] = set()
    unique: list[Path] = []
    for p in out:
        key = os.path.normcase(str(p))
        if key not in seen:
            seen.add(key)
            unique.append(p)
    return unique


def existing_configs(env: Mapping[str, str] | None = None) -> list[Path]:
    return [p for p in candidate_configs(env) if p.is_file()]


def _targets(env: Mapping[str, str] | None) -> list[Path]:
    """Fichiers à modifier : ceux qui existent, sinon le premier dont le dossier existe / files to change."""
    found = existing_configs(env)
    if found:
        return found
    for p in candidate_configs(env):
        if p.parent.is_dir():
            return [p]
    return []


def _read(path: Path) -> dict:
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return {}
    except OSError:
        raise ClaudeConfigError("config_unreadable", "Fichier de configuration de Claude illisible",
                                "Claude configuration file unreadable") from None
    if not raw.strip():
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        raise ClaudeConfigError(
            "config_invalid", f"Le fichier de configuration de Claude n’est pas un JSON valide{NNBSP}: il n’a pas été "
            "modifié", "Claude's configuration file is not valid JSON: it was not changed") from None
    if not isinstance(data, dict):
        raise ClaudeConfigError("config_invalid", f"Configuration de Claude inattendue{NNBSP}: elle n’a pas été "
                                "modifiée", "Unexpected Claude configuration: it was not changed")
    return data


def _write(path: Path, data: dict) -> None:
    if path.is_file():
        shutil.copy2(path, path.with_name(path.name + BACKUP_SUFFIX))
    atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def _is_ours(entry: Any) -> bool:
    return isinstance(entry, dict) and isinstance(entry.get("command"), str)


def _same_path(a: str, b: str) -> bool:
    try:
        return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))
    except (TypeError, ValueError):
        return False


def entry_current(entry: Any, env: Mapping[str, str] | None = None) -> bool:
    """L'entrée lance-t-elle bien CE serveur MCP ? Même programme (qui existe), mêmes arguments, même dossier de
    données / does the entry start THIS MCP server: same (existing) program, same arguments, same data folder?"""
    if not _is_ours(entry):
        return False
    expected = server_entry(env)
    command = str(entry["command"])
    if not _same_path(command, expected["command"]) or not os.path.isfile(command):
        return False
    if [str(a) for a in entry.get("args") or []] != list(expected["args"]):
        return False
    home = (entry.get("env") or {}).get("GARDIEN_HOME") if isinstance(entry.get("env"), dict) else None
    wanted = expected.get("env", {}).get("GARDIEN_HOME")
    if bool(home) != bool(wanted):
        return False
    return not (home and wanted and not _same_path(str(home), wanted))


def entry_state(path: Path, env: Mapping[str, str] | None = None) -> str:
    """« connected » (entrée à jour), « stale » (notre entrée, mais l'application a été déplacée ou le dossier de
    données a changé : Claude ne peut plus lancer le serveur, il faut reconnecter) ou « disconnected » / "connected",
    "stale" (our entry, but the app was moved or the data folder changed: reconnect) or "disconnected"."""
    try:
        data = _read(path)
    except ClaudeConfigError:
        return "disconnected"
    servers = data.get("mcpServers")
    entry = servers.get(SERVER_KEY) if isinstance(servers, dict) else None
    if not _is_ours(entry):
        return "disconnected"
    return "connected" if entry_current(entry, env) else "stale"


def is_connected(path: Path, env: Mapping[str, str] | None = None) -> bool:
    return entry_state(path, env) == "connected"


def claude_desktop_installed(env: Mapping[str, str] | None = None) -> bool:
    env = os.environ if env is None else env
    local = Path(env.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    roaming = Path(env.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    return bool(_package_families(local)) or (roaming / "Claude").is_dir()


def claude_code_available() -> bool:
    """La commande `claude` est-elle sur le PATH ? (rien n'est lancé) / is `claude` on PATH? (nothing is run)."""
    return shutil.which("claude") is not None


def status(env: Mapping[str, str] | None = None) -> dict:
    """État pour l'interface (SPEC §6 GET /api/claude) / status for the UI.

    Chaque fichier : `connected` (vrai seulement si l'entrée lance ce serveur-ci) et `state` (connected | stale |
    disconnected) ; « stale » : l'interface propose « Reconnecter », que `connect()` corrige en réécrivant l'entrée.
    Each file: `connected` (true only when the entry starts this very server) and `state`; "stale" → offer Reconnect.
    """
    command, _args = mcp_command()
    configs = []
    for p in existing_configs(env):
        state = entry_state(p, env)
        configs.append({"path": str(p), "connected": state == "connected", "state": state})
    return {
        "desktop": {"found": bool(configs) or claude_desktop_installed(env), "configs": configs},
        "code": {"command": claude_code_command(env), "available": claude_code_available()},
        "mcp_exe": command,
        "entry": server_entry(env),
        "restart_hint": RESTART_HINT,
    }


def connect(env: Mapping[str, str] | None = None) -> dict:
    """Ajoute notre serveur à chaque configuration de Claude Desktop / adds our server to every configuration."""
    targets = _targets(env)
    if not targets:
        raise ClaudeConfigError(
            "claude_not_found", f"Claude Desktop est introuvable sur cet ordinateur{NNBSP}: installez-le, ouvrez-le "
            "une fois, puis réessayez", "Claude Desktop was not found on this computer: install it, open it once, "
            "then try again", 404)
    entry = server_entry(env)
    loaded = [(p, _read(p)) for p in targets]  # tout lire avant d'écrire / read everything before writing
    for path, data in loaded:
        servers = data.get("mcpServers")
        if servers is None:
            servers = {}
        if not isinstance(servers, dict):
            raise ClaudeConfigError("config_invalid", f"Configuration de Claude inattendue{NNBSP}: elle n’a pas été "
                                    "modifiée", "Unexpected Claude configuration: it was not changed")
        servers[SERVER_KEY] = entry
        data["mcpServers"] = servers
        _write(path, data)
    return status(env)


def disconnect(env: Mapping[str, str] | None = None) -> dict:
    """Retire seulement notre serveur / removes only our server."""
    for path in existing_configs(env):
        data = _read(path)
        servers = data.get("mcpServers")
        if isinstance(servers, dict) and SERVER_KEY in servers:
            del servers[SERVER_KEY]
            _write(path, data)
    return status(env)
