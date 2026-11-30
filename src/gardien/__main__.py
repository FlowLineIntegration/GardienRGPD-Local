"""`python -m gardien …` : même entrée que l'exécutable / same entry as the executable.

Sous la garde `__main__` : la garde réseau d'abord (`netguard.install()`, qui la transmet aussi aux processus que
lancera `multiprocessing`), puis `freeze_support()`. Un processus de conversion (multiprocessing, « spawn ») ne
réimporte pas ce module : c'est la cible enveloppée par `netguard` qui y installe la garde.
Under the `__main__` guard: the network guard first (`netguard.install()`, which also hands it to the processes
`multiprocessing` will start), then `freeze_support()`. A conversion process (multiprocessing, "spawn") does not
re-import this module: the target wrapped by `netguard` installs the guard there.
"""

from __future__ import annotations

if __name__ == "__main__":
    import multiprocessing
    import sys

    from gardien import netguard

    netguard.install()
    multiprocessing.freeze_support()
    from gardien.cli import main

    sys.exit(main())
