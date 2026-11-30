"""Chemins reçus de Claude ou de l'interface : aucun partage, lecteur réseau ni lien vers un partage, refusés AVANT tout
accès au disque (SEC-4) / received paths: no share, network drive or link to a share, refused BEFORE any disk access.

Aucune connexion réseau n'est faite : les partages cités n'existent pas (203.0.113.0/24 est réservé à la
documentation) et les contrôles sont vérifiés sans accès disque. No network connection is made.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from gardien import mcp_server, winutil

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows seulement / Windows only")

NETWORK = ("\\\\serveur\\partage\\x.pdf", "//serveur/partage/x.pdf", "/\\serveur\\partage\\x.pdf",
           "\\/serveur/partage/x.pdf", "/\\attacker.example@SSL\\DavWWWRoot\\x.pdf", "/\\203.0.113.7\\s\\x.pdf",
           "\\\\?\\UNC\\serveur\\partage\\x.pdf", "//?/UNC/serveur/partage/x.pdf", "\\\\.\\UNC\\serveur\\s\\x.pdf",
           '"\\\\serveur\\partage\\x.pdf"', "  //serveur/partage/x.pdf")
DEVICE = ("\\\\?\\C:\\Windows\\win.ini", "\\\\.\\pipe\\gardien", "\\\\.\\PhysicalDrive0", "//./C:/x.pdf",
          "\\\\?\\Volume{00000000-0000-0000-0000-000000000000}\\x.pdf")
RELATIVE = ("relatif.pdf", "\\Windows\\win.ini", "C:Windows\\win.ini", ".\\x.pdf", "..\\x.pdf")


@pytest.fixture
def no_disk(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Tout accès disque pendant le contrôle échoue le test / any disk access during the check fails the test."""
    touched: list[str] = []

    def forbidden(path, *a, **k):
        touched.append(str(path))
        raise AssertionError(f"accès disque / disk access: {path}")

    monkeypatch.setattr(winutil.os, "lstat", forbidden)
    monkeypatch.setattr(winutil.os, "readlink", forbidden)
    return touched


@pytest.mark.parametrize("path", NETWORK)
def test_network_paths_refused_without_touching_the_disk(path: str, no_disk: list[str]) -> None:
    with pytest.raises(winutil.LocalPathError) as err:
        winutil.check_local_path(path)
    assert err.value.code == "network_path" and no_disk == []


@pytest.mark.parametrize("path", DEVICE)
def test_device_paths_refused(path: str, no_disk: list[str]) -> None:
    with pytest.raises(winutil.LocalPathError) as err:
        winutil.check_local_path(path)
    assert err.value.code == "invalid_path" and no_disk == []


@pytest.mark.parametrize("path", RELATIVE)
def test_relative_paths_refused(path: str, no_disk: list[str]) -> None:
    with pytest.raises(winutil.LocalPathError) as err:
        winutil.check_local_path(path)
    assert err.value.code == "relative_path"


@pytest.mark.parametrize("value", ["", "   ", None, 3, "C:\\x\x00.pdf", "C:\\" + "a" * 5000])
def test_invalid_values_refused(value: object) -> None:
    with pytest.raises(winutil.LocalPathError) as err:
        winutil.check_local_path(value)
    assert err.value.code == "invalid_path"


def test_local_paths_are_normalised(tmp_path: Path) -> None:
    f = tmp_path / "dossier" / "note.txt"
    f.parent.mkdir()
    f.write_text("fictif", encoding="utf-8")
    mixed = str(f).replace("\\", "/")
    assert winutil.check_local_path(mixed) == f
    assert winutil.check_local_path(f'"{f}"') == f
    assert winutil.check_local_path(str(tmp_path / "dossier" / ".." / "dossier" / "note.txt")) == f
    assert winutil.check_local_path(str(tmp_path / "absent" / "x.pdf")) == tmp_path / "absent" / "x.pdf"


def test_mapped_network_drive_refused(monkeypatch: pytest.MonkeyPatch, no_disk: list[str]) -> None:
    """Lecteur réseau (net use Z: \\\\serveur\\partage) : GetDriveTypeW = DRIVE_REMOTE / mapped network drive."""
    real = winutil.drive_type
    monkeypatch.setattr(winutil, "drive_type", lambda root: winutil.DRIVE_REMOTE if root.upper().startswith("Z:")
                        else real(root))
    with pytest.raises(winutil.LocalPathError) as err:
        winutil.check_local_path("Z:\\dossier\\x.pdf")
    assert err.value.code == "network_path" and no_disk == []
    with pytest.raises(winutil.LocalPathError):
        winutil.check_local_path("z:/dossier/x.pdf")


def test_real_drive_type_of_the_system_drive() -> None:
    system = os.environ.get("SYSTEMDRIVE", "C:") + "\\"
    assert winutil.drive_type(system) not in (winutil.DRIVE_REMOTE, winutil.DRIVE_NO_ROOT_DIR)


def test_link_targets_to_shares_are_refused_without_following() -> None:
    lt = winutil._link_target_problem
    here = "C:\\Users\\x\\lien"
    for target in ("\\\\?\\UNC\\203.0.113.7\\s", "\\??\\UNC\\serveur\\s", "\\\\serveur\\s", "//serveur/s"):
        assert lt(target, here, 0) == "network_path", target
    assert lt("\\\\?\\C:\\Windows", here, 0) is None
    assert lt("..\\Windows", "C:\\Users\\lien", 0) is None
    assert lt("C:\\Windows", here, winutil.MAX_LINK_DEPTH) == "invalid_path"  # boucle de liens / link loop


def test_symlink_to_a_share_is_refused(tmp_path: Path) -> None:
    """Lien symbolique vers un partage (créé sans réseau ; il faut le droit de créer des liens) / symlink to a share."""
    link = tmp_path / "partage"
    try:
        os.symlink("\\\\203.0.113.7\\partage", link, target_is_directory=True)
    except OSError:
        pytest.skip("création de lien symbolique non autorisée / symlink creation not allowed")
    with pytest.raises(winutil.LocalPathError) as err:
        winutil.check_local_path(str(link / "x.pdf"))
    assert err.value.code == "network_path"


def test_junction_to_a_local_folder_is_accepted(tmp_path: Path) -> None:
    import _winapi

    real = tmp_path / "reel"
    real.mkdir()
    (real / "note.txt").write_text("fictif", encoding="utf-8")
    junction = tmp_path / "jonction"
    _winapi.CreateJunction(str(real), str(junction))
    assert winutil.check_local_path(str(junction / "note.txt")) == junction / "note.txt"


@pytest.mark.parametrize("path", NETWORK[:6])
def test_mcp_refuses_network_paths(path: str, no_disk: list[str]) -> None:
    from mcp.server.mcpserver.exceptions import ToolError

    with pytest.raises(ToolError, match="network_path"):
        mcp_server._check_path(path)
    assert no_disk == []


def test_mcp_network_message_says_what_to_do(monkeypatch: pytest.MonkeyPatch, no_disk: list[str]) -> None:
    """C9 : le message dit quoi faire (copier le fichier ou le glisser dans la fenêtre), puis la consigne pour Claude
    / C9: the message says what to do, then the rule for Claude. Lecteur réseau compris / mapped drive too."""
    from mcp.server.mcpserver.exceptions import ToolError

    real = winutil.drive_type
    monkeypatch.setattr(winutil, "drive_type", lambda root: winutil.DRIVE_REMOTE if root.upper().startswith("H:")
                        else real(root))
    for path in ("\\\\203.0.113.7\\partage\\x.pdf", "H:\\Mes documents\\x.pdf"):
        with pytest.raises(ToolError) as err:
            mcp_server._check_path(path)
        text = str(err.value)
        assert text.startswith("network_path: ") and winutil.NETWORK_PATH_FR in text and winutil.NETWORK_PATH_EN in text
        assert "list_documents" in text and "never open the file yourself" in text
    assert no_disk == []


def test_mcp_path_errors(tmp_path: Path) -> None:
    from mcp.server.mcpserver.exceptions import ToolError

    with pytest.raises(ToolError, match="invalid_path"):
        mcp_server._check_path("relatif.pdf")
    with pytest.raises(ToolError, match="invalid_path"):
        mcp_server._check_path("\\\\?\\C:\\Windows\\win.ini")
    with pytest.raises(ToolError, match="file_not_found"):
        mcp_server._check_path(str(tmp_path / "absent.pdf"))
    ok = tmp_path / "note.txt"
    ok.write_text("fictif", encoding="utf-8")
    assert mcp_server._check_path(str(ok).replace("\\", "/")) == ok
