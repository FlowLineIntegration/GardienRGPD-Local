"""Point d'entrée de GardienRGPD-mcp.exe (console, stdio) / entry point of GardienRGPD-mcp.exe (console, stdio).

C'est Claude (Claude Desktop, Claude Code) qui lance ce programme et lui parle en JSON-RPC sur l'entrée et la sortie
standard : rien ne doit être écrit sur stdout avant le serveur. La garde réseau s'installe en premier, puis
`freeze_support()` passe (le bac à sable de conversion relance cet exécutable : chaque processus de conversion
exécute ce script jusqu'à `freeze_support()`, garde comprise). Lancé par un double-clic, il n'attend pas en silence :
un message explique qu'il faut ouvrir GardienRGPD.exe.
Claude (Claude Desktop, Claude Code) starts this program and talks JSON-RPC to it over stdin/stdout: nothing may be
written to stdout before the server. The network guard is installed first, then `freeze_support()` runs (the
conversion sandbox relaunches this executable: each conversion process runs this script down to `freeze_support()`,
guard included). Started by a double-click, it does not wait silently: a message says to open GardienRGPD.exe instead.
"""

from __future__ import annotations

import multiprocessing
import sys

# Sous-commandes de console transmises telles quelles (ex. `GardienRGPD-mcp.exe selftest` dans un terminal, pour
# l'assistance) ; sans argument, ou avec tout autre argument : le serveur MCP.
# Console sub-commands passed through as is (e.g. `GardienRGPD-mcp.exe selftest` in a terminal, for support);
# without arguments, or with any other argument: the MCP server.
PASS_THROUGH = frozenset({"mcp", "selftest", "analyze", "eval"})

NNBSP = chr(0x202F)  # espace fine insécable des textes français / narrow no-break space of French text
DOUBLE_CLICK_TITLE = "Gardien RGPD Local"
DOUBLE_CLICK_MESSAGE = (
    f"Ce programme est le serveur MCP de Gardien RGPD Local{NNBSP}: c’est Claude qui le lance, pas vous.\n"
    "Pour utiliser l’application, ouvrez GardienRGPD.exe, dans le même dossier.\n\n"
    "This program is the MCP server of GDPR Guardian Local: Claude starts it, not you.\n"
    "To use the application, open GardienRGPD.exe, in the same folder."
)


def mcp_argv(argv: list[str]) -> list[str]:
    """Arguments à donner à `gardien.cli.main` / arguments for `gardien.cli.main`."""
    return list(argv) if argv and argv[0] in PASS_THROUGH else ["mcp"]


def started_by_double_click() -> bool:
    """Vrai si l'exécutable figé possède seul sa console et lit le clavier (double-clic dans l'Explorateur).

    Lancé par Claude, l'entrée standard est un tube ; lancé depuis un terminal, la console est partagée avec lui.
    Dans le doute, faux : ne jamais gêner Claude.
    True if the frozen executable alone owns its console and reads the keyboard (double-click in Explorer). Started
    by Claude, stdin is a pipe; started from a terminal, the console is shared with it. When in doubt, false: never
    get in Claude's way.
    """
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return False
    try:
        if sys.stdin is None or not sys.stdin.isatty():
            return False
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetConsoleProcessList.argtypes = [ctypes.POINTER(wintypes.DWORD), wintypes.DWORD]
        kernel32.GetConsoleProcessList.restype = wintypes.DWORD
        pids = (wintypes.DWORD * 8)()
        return kernel32.GetConsoleProcessList(pids, len(pids)) == 1
    except (OSError, ValueError, AttributeError):
        return False


def _explain_and_quit() -> int:
    try:
        import ctypes

        mb_ok, mb_iconinformation, mb_setforeground = 0x0, 0x40, 0x10000
        ctypes.WinDLL("user32").MessageBoxW(None, DOUBLE_CLICK_MESSAGE, DOUBLE_CLICK_TITLE,
                                            mb_ok | mb_iconinformation | mb_setforeground)
    except (OSError, AttributeError):
        pass
    return 0


def main() -> int:
    argv = sys.argv[1:]
    if not argv and started_by_double_click():
        return _explain_and_quit()
    from gardien.cli import main as cli_main  # importé ici, jamais à l'import du module / imported here only

    result = cli_main(mcp_argv(argv))
    return int(result or 0)


if __name__ == "__main__":
    from gardien import netguard  # garde réseau d'abord, enfants compris / network guard first, children included

    netguard.install()
    multiprocessing.freeze_support()
    sys.exit(main())
