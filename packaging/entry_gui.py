"""Point d'entrée de GardienRGPD.exe (fenêtre) / entry point of GardienRGPD.exe (windowed).

Aucun effet de bord à l'import : le bac à sable de conversion de GDPRGuardian relance cet exécutable
(`multiprocessing`, méthode « spawn ») ; chaque enfant exécute ce script depuis le haut jusqu'à `freeze_support()`,
qui lui donne la main. Juste avant, la garde réseau est installée (`gardien.netguard`, sans interface ni autre effet) :
les processus de conversion, ceux qui lisent les documents, l'ont donc aussi. `freeze_support()` doit passer avant
tout le reste, sinon chaque enfant rouvrirait une fenêtre. L'application elle-même n'est importée qu'ensuite, dans
`main()`.
No import-time side effect: GDPRGuardian's conversion sandbox relaunches this executable (`multiprocessing`, "spawn");
each child runs this script from the top down to `freeze_support()`, which takes over. Right before it, the network
guard is installed (`gardien.netguard`, no UI, no other effect): the conversion processes, which read the documents,
have it too. `freeze_support()` must run before anything else, otherwise every child would open a new window. The
application itself is imported only afterwards, in `main()`.
"""

from __future__ import annotations

import multiprocessing
import os
import sys

# Sous-commandes transmises telles quelles (`GardienRGPD.exe selftest` sert au test de fumée de la construction) ;
# tout autre argument, par exemple un fichier déposé sur l'icône, ouvre simplement la fenêtre.
# Sub-commands passed through as is (`GardienRGPD.exe selftest` is used by the build smoke test); any other argument,
# such as a file dropped on the icon, simply opens the window.
PASS_THROUGH = frozenset({"gui", "selftest"})


def gui_argv(argv: list[str]) -> list[str]:
    """Arguments à donner à `gardien.cli.main` / arguments for `gardien.cli.main`."""
    return list(argv) if argv and argv[0] in PASS_THROUGH else ["gui"]


def _ensure_std_streams() -> None:
    """Exécutable fenêtré : stdout/stderr peuvent valoir None / windowed exe: stdout/stderr may be None."""
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))  # noqa: SIM115 (vit tout le processus)


def main() -> int:
    _ensure_std_streams()
    from gardien.cli import main as cli_main  # importé ici, jamais à l'import du module / imported here only

    result = cli_main(gui_argv(sys.argv[1:]))
    return int(result or 0)


if __name__ == "__main__":
    from gardien import netguard  # garde réseau d'abord, enfants compris / network guard first, children included

    netguard.install()
    multiprocessing.freeze_support()
    sys.exit(main())
