# -*- mode: python ; coding: utf-8 -*-
"""Construction PyInstaller de Gardien RGPD Local / PyInstaller build of GDPR Guardian Local.

Un seul dossier `dist/GardienRGPD/`, deux exécutables qui partagent `_internal/` (schéma vérifié sur ce poste) :
  GardienRGPD.exe       fenêtre (pywebview + WebView2), sans console
  GardienRGPD-mcp.exe   serveur MCP stdio pour Claude, console masquée quand il la possède
One `dist/GardienRGPD/` folder, two executables sharing `_internal/` (pattern verified on this machine).

Lancer de préférence `tools\\build.ps1` ; à la main, depuis la racine du dépôt :
Prefer `tools\\build.ps1`; by hand, from the repository root:
  .venv\\Scripts\\python.exe -m PyInstaller --noconfirm --clean packaging\\GardienRGPD.spec

Points d'attention / things to know:
- `runtime/llama` (llama-server.exe et ses DLL) est ajouté à COLLECT comme DONNÉES, après l'analyse : PyInstaller ne
  le reclasse pas en binaire et ne cherche pas ses dépendances (il les a déjà, compilées avec llvm-mingw).
  `runtime/llama` is added to COLLECT as DATA, after the analysis: PyInstaller neither reclassifies it as binaries nor
  scans its dependencies (they ship with it, built with llvm-mingw).
- Pas d'optimisation du bytecode (`optimize=0`) : les descriptions des outils MCP viennent des docstrings.
  No bytecode optimisation: MCP tool descriptions come from docstrings.
- Variables d'environnement / environment variables: GARDIEN_SPEC_SRC (autre dossier `src`, pour un essai sur une
  copie / another `src` folder, to try on a copy), GARDIEN_SPEC_ALLOW_INCOMPLETE=1 (construire sans interface ni
  moteur local, pour un essai seulement / build without UI or local engine, for a trial only).
"""

import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

PACKAGING = Path(SPECPATH).resolve()  # noqa: F821 (fourni par PyInstaller / provided by PyInstaller)
ROOT = PACKAGING.parent
SRC = Path(os.environ.get("GARDIEN_SPEC_SRC") or ROOT / "src").resolve()
ALLOW_INCOMPLETE = os.environ.get("GARDIEN_SPEC_ALLOW_INCOMPLETE") == "1"

sys.path.insert(0, str(PACKAGING))
import make_version_info  # noqa: E402

VERSION_GUI, VERSION_MCP = make_version_info.write_all(PACKAGING, SRC / "gardien" / "__init__.py")
ICON = PACKAGING / "gardien.ico"


def require(path, what):
    """Arrête la construction si un élément manque (sauf essai) / stop the build if a part is missing (unless trial)."""
    if path.exists():
        return True
    message = f"{what} manquant / missing: {path}"
    if ALLOW_INCOMPLETE:
        print(f"AVERTISSEMENT / WARNING: {message} (GARDIEN_SPEC_ALLOW_INCOMPLETE=1)")
        return False
    raise SystemExit(f"ERREUR / ERROR: {message}. tools\\build.ps1 le construit / builds it.")


def data_toc(src_dir, dest_prefix, *, skip=()):
    """Entrées DATA d'un dossier, récursivement / DATA entries of a folder, recursively."""
    out = []
    for path in sorted(src_dir.rglob("*")):
        if not path.is_file() or path.name in skip or "__pycache__" in path.parts:
            continue
        out.append((os.path.join(dest_prefix, *path.relative_to(src_dir).parts), str(path), "DATA"))
    return out


require(SRC / "gardien" / "cli.py", "gardien/cli.py")
require(SRC / "gardien" / "web" / "index.html", "Interface construite / built UI (npm run build)")
has_llama = require(ROOT / "runtime" / "llama" / "llama-server.exe", "runtime/llama/llama-server.exe")

# --- Paquets chargés dynamiquement (importlib, importlib.resources) / dynamically loaded packages -----------------
# gdprguardian charge ses convertisseurs par importlib et ses données par importlib.resources ; sans
# gdprguardian_core, le moteur repasse en Python pur (8 fois plus lent). Liste vérifiée en amont (rapport moteur, § 8).
# gdprguardian loads converters through importlib and data through importlib.resources; without gdprguardian_core the
# engine silently falls back to pure Python (8x slower). List verified upstream (engine report, § 8).
# certifi : autorités de certification pour le seul téléchargement du modèle / CAs for the one-time model download.
COLLECT_ALL = ("gdprguardian", "gdprguardian_core", "pypdfium2", "pypdfium2_raw", "python_calamine", "webview", "mcp",
               "certifi")
# `mcp.cli` (outil en ligne de commande du SDK) importe typer, absent, et appelle sys.exit(1) : on ne l'explore pas.
# `mcp.cli` (the SDK's command-line tool) imports typer, which is absent, and calls sys.exit(1): never explored.
SKIP_SUBMODULES = {"mcp": ("mcp.cli",)}
pkg_datas, pkg_binaries, pkg_hidden = [], [], []
for package in COLLECT_ALL:
    skipped = SKIP_SUBMODULES.get(package, ())
    datas, binaries, hidden = collect_all(
        package,
        filter_submodules=lambda name, skipped=skipped: not any(name == s or name.startswith(s + ".") for s in skipped),
    )
    pkg_datas += datas
    pkg_binaries += binaries
    pkg_hidden += hidden

# Nos modules, même importés tard ou par nom ; uvicorn choisit ses boucles et protocoles à l'exécution.
# Our modules, even when imported late or by name; uvicorn picks its loops and protocols at run time.
HIDDEN = sorted(set(pkg_hidden + collect_submodules("gardien") + collect_submodules("uvicorn")))

# Fichiers du paquet gardien autres que le code : `web/` (interface Vite) → `gardien/web`, textes de référence…
# Package files other than code: `web/` (Vite UI) → `gardien/web`, reference texts…
GARDIEN_DATA = [
    (str(path), os.path.join("gardien", *path.parent.relative_to(SRC / "gardien").parts))
    for path in sorted((SRC / "gardien").rglob("*"))
    if path.is_file() and path.suffix not in (".py", ".pyc", ".pyo") and "__pycache__" not in path.parts
]

EXCLUDES = [
    "tkinter", "_tkinter", "unittest", "test", "pydoc_data", "lib2to3", "idlelib",
    "matplotlib", "IPython", "jupyter_client", "notebook",
    "setuptools", "pkg_resources", "pip",
    "pytest", "_pytest", "PyInstaller",
    "mcp.cli", "typer",
]
# Pillow N'EST PAS exclu : python-pptx (lecture des .pptx) l'importe. Pillow is NOT excluded: python-pptx needs it.


def analysis(script):
    return Analysis(  # noqa: F821
        [str(PACKAGING / script)],
        pathex=[str(SRC)],
        binaries=pkg_binaries,
        datas=pkg_datas + GARDIEN_DATA,
        hiddenimports=HIDDEN,
        hookspath=[],
        runtime_hooks=[],
        excludes=EXCLUDES,
        noarchive=False,
        optimize=0,
    )


a_gui = analysis("entry_gui.py")
a_mcp = analysis("entry_mcp.py")

# Métadonnées d'installation propres au poste de construction, jamais livrées : `direct_url.json` donne le chemin local
# de la roue (file:///…/vendor/wheels/…), `uv_cache.json` l'état du cache d'uv. `tools/build.ps1` vérifie ensuite
# qu'aucun fichier ne cite le chemin du dépôt ni le profil de l'utilisateur.
# Install metadata specific to the build machine, never shipped: `direct_url.json` holds the wheel's local path,
# `uv_cache.json` the uv cache state. `tools/build.ps1` then checks that no file quotes the repository path or the
# user profile.
BUILD_HOST_FILES = {"direct_url.json", "uv_cache.json"}


def without_build_host_files(toc):
    return [entry for entry in toc if os.path.basename(entry[0]) not in BUILD_HOST_FILES]


a_gui.datas = without_build_host_files(a_gui.datas)
a_mcp.datas = without_build_host_files(a_mcp.datas)
pyz_gui = PYZ(a_gui.pure)  # noqa: F821
pyz_mcp = PYZ(a_mcp.pure)  # noqa: F821

exe_gui = EXE(  # noqa: F821
    pyz_gui,
    a_gui.scripts,
    [],
    exclude_binaries=True,  # onedir : les binaires vont dans COLLECT / onedir: binaries go to COLLECT
    name="GardienRGPD",
    console=False,  # fenêtre, sans console / windowed, no console
    icon=str(ICON),
    version=str(VERSION_GUI),
    contents_directory="_internal",
    upx=False,
    strip=False,
)
exe_mcp = EXE(  # noqa: F821
    pyz_mcp,
    a_mcp.scripts,
    [],
    exclude_binaries=True,
    name="GardienRGPD-mcp",
    console=True,  # stdio JSON-RPC exige le chargeur console / stdio JSON-RPC needs the console bootloader
    # Masque la console seulement quand l'exécutable la possède (lancé par Claude Desktop ou par double-clic) ; sans
    # effet depuis un terminal. Le double-clic affiche un message (entry_mcp.py) au lieu d'attendre en silence.
    # Hides the console only when the executable owns it (started by Claude Desktop or by a double-click); no effect
    # from a terminal. A double-click shows a message (entry_mcp.py) instead of waiting silently.
    hide_console="hide-early",
    icon=str(ICON),
    version=str(VERSION_MCP),
    contents_directory="_internal",
    upx=False,
    strip=False,
)

# --- Données ajoutées après l'analyse (jamais reclassées) / data added after the analysis (never reclassified) -----
EXTRA = []
if has_llama:
    # llama-bench n'est pas utile à l'application / llama-bench is not needed by the application.
    EXTRA += data_toc(ROOT / "runtime" / "llama", os.path.join("runtime", "llama"),
                      skip=("llama-bench.exe", "libllama-bench-impl.dll"))
EXTRA += data_toc(ROOT / "licenses", "licenses")
EXTRA += [("THIRD_PARTY.md", str(ROOT / "THIRD_PARTY.md"), "DATA"), ("LICENSE", str(ROOT / "LICENSE"), "DATA")]

coll = COLLECT(  # noqa: F821
    exe_gui, a_gui.binaries, a_gui.datas,
    exe_mcp, a_mcp.binaries, a_mcp.datas,
    EXTRA,
    strip=False,
    upx=False,
    name="GardienRGPD",
)
