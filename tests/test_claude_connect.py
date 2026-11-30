"""Branchement à Claude Desktop sur des dossiers temporaires (jamais la vraie configuration) / Claude connection on
temporary folders (never the real configuration)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from gardien import claude_connect as cc


def _env(tmp_path: Path, **extra: str) -> dict[str, str]:
    local, roaming = tmp_path / "Local", tmp_path / "Roaming"
    local.mkdir(exist_ok=True)
    roaming.mkdir(exist_ok=True)
    return {"LOCALAPPDATA": str(local), "APPDATA": str(roaming), **extra}


def _msix(env: dict[str, str], pfn: str = "Claude_fictif0000") -> tuple[Path, Path]:
    local = Path(env["LOCALAPPDATA"])
    (local / "Packages" / pfn / "LocalCache" / "Roaming" / "Claude").mkdir(parents=True)
    live = local / "Claude-Data" / pfn.lower() / cc.CONFIG_NAME
    live.parent.mkdir(parents=True)
    return live, local / "Packages" / pfn / "LocalCache" / "Roaming" / "Claude" / cc.CONFIG_NAME


def test_candidates_in_spec_order(tmp_path: Path) -> None:
    env = _env(tmp_path)
    live, virtual = _msix(env)
    classic = Path(env["APPDATA"]) / "Claude" / cc.CONFIG_NAME
    assert cc.candidate_configs(env) == [live, virtual, classic]
    assert cc.existing_configs(env) == []
    assert cc.claude_desktop_installed(env) is True


def test_connect_merges_and_disconnect_removes_only_our_key(tmp_path: Path) -> None:
    env = _env(tmp_path)
    live, _virtual = _msix(env)
    original = {"coworkUserFilesPath": "C:\\Fictif", "preferences": {"a": True},
                "mcpServers": {"autre": {"command": "autre.exe", "args": ["--x"]}}}
    live.write_text(json.dumps(original), encoding="utf-8")
    status = cc.connect(env)
    assert status["desktop"]["found"]
    assert status["desktop"]["configs"] == [{"path": str(live), "connected": True, "state": "connected"}]
    data = json.loads(live.read_text(encoding="utf-8"))
    assert data["coworkUserFilesPath"] == "C:\\Fictif" and data["preferences"] == {"a": True}
    assert data["mcpServers"]["autre"] == {"command": "autre.exe", "args": ["--x"]}
    entry = data["mcpServers"]["gardien-rgpd"]
    command, args = cc.mcp_command()
    assert entry["command"] == command and entry["args"] == args and Path(command).is_absolute()
    backup = live.with_name(live.name + cc.BACKUP_SUFFIX)
    assert json.loads(backup.read_text(encoding="utf-8")) == original
    assert not list(live.parent.glob("*.tmp"))  # écriture atomique / atomic write

    status = cc.disconnect(env)
    assert status["desktop"]["configs"][0]["connected"] is False
    data = json.loads(live.read_text(encoding="utf-8"))
    assert data == original


def test_moved_or_deleted_program_is_reported_stale(tmp_path: Path) -> None:
    """REL-7 : une entrée qui pointe vers un programme déplacé n'est pas « connectée » / an entry pointing to a moved
    program is not "connected"; connect() repairs it."""
    env = _env(tmp_path)
    live, _virtual = _msix(env)
    command, args = cc.mcp_command()
    moved = str(tmp_path / "Téléchargements" / "GardienRGPD" / cc.MCP_EXE_NAME)
    for entry in ({"command": moved, "args": []}, {"command": command, "args": ["-m", "autre"]},
                  {"command": command, "args": args, "env": {"GARDIEN_HOME": str(tmp_path / "ailleurs")}}):
        live.write_text(json.dumps({"mcpServers": {"gardien-rgpd": entry}}), encoding="utf-8")
        assert cc.entry_state(live, env) == "stale", entry
        assert cc.is_connected(live, env) is False
        assert cc.status(env)["desktop"]["configs"] == [{"path": str(live), "connected": False, "state": "stale"}]
    status = cc.connect(env)  # « Reconnecter » / "Reconnect"
    assert status["desktop"]["configs"] == [{"path": str(live), "connected": True, "state": "connected"}]
    live.write_text(json.dumps({"mcpServers": {"autre": {"command": "x.exe"}}}), encoding="utf-8")
    assert cc.entry_state(live, env) == "disconnected"
    home = tmp_path / "donnees"
    env_home = {**env, "GARDIEN_HOME": str(home)}
    cc.connect(env_home)
    assert cc.entry_state(live, env_home) == "connected" and cc.entry_state(live, env) == "stale"


def test_connect_writes_every_existing_file(tmp_path: Path) -> None:
    env = _env(tmp_path)
    live, virtual = _msix(env)
    classic = Path(env["APPDATA"]) / "Claude" / cc.CONFIG_NAME
    classic.parent.mkdir(parents=True)
    for p in (live, virtual, classic):
        p.write_text("{}", encoding="utf-8")
    cc.connect(env)
    assert all(cc.is_connected(p, env) for p in (live, virtual, classic))


def test_creates_config_when_folder_exists_but_file_does_not(tmp_path: Path) -> None:
    env = _env(tmp_path)
    live, _virtual = _msix(env)
    cc.connect(env)
    assert cc.is_connected(live, env)


def test_invalid_json_is_never_rewritten(tmp_path: Path) -> None:
    env = _env(tmp_path)
    live, _virtual = _msix(env)
    live.write_text("{ pas du json", encoding="utf-8")
    with pytest.raises(cc.ClaudeConfigError) as err:
        cc.connect(env)
    assert err.value.code == "config_invalid"
    assert live.read_text(encoding="utf-8") == "{ pas du json"


def test_claude_not_found(tmp_path: Path) -> None:
    env = _env(tmp_path)
    with pytest.raises(cc.ClaudeConfigError) as err:
        cc.connect(env)
    assert err.value.code == "claude_not_found" and err.value.http_status == 404
    assert cc.status(env)["desktop"] == {"found": False, "configs": []}


def test_claude_code_command_and_env(tmp_path: Path) -> None:
    env = _env(tmp_path)
    command, _args = cc.mcp_command()
    text = cc.claude_code_command(env)
    assert text.startswith("claude mcp add --transport stdio --scope user gardien-rgpd -- ")
    assert f'"{command}"' in text
    home = tmp_path / "Mes données"
    env_home = {**env, "GARDIEN_HOME": str(home)}
    text = cc.claude_code_command(env_home)
    assert f'-e GARDIEN_HOME="{home.resolve()}"' in text
    assert cc.server_entry(env_home)["env"] == {"GARDIEN_HOME": str(home.resolve())}
    assert "env" not in cc.server_entry(env)
