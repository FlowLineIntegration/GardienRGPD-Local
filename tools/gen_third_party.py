"""Composants tiers embarqués : tables de THIRD_PARTY.md et textes de licence / bundled third-party components.

- Paquets Python : fermeture des dépendances d'exécution du projet dans `uv.lock` (sans le groupe `dev`), marqueurs
  évalués pour Windows x64 et CPython 3.12 ; licence lue dans les métadonnées installées (`.venv`).
  Python packages: closure of the project's run-time dependencies in `uv.lock` (no `dev` group), markers evaluated for
  Windows x64 and CPython 3.12; licence read from the installed metadata.
- Interface : dépendances d'exécution de `frontend/package-lock.json` (pas les outils de construction).
  UI: run-time dependencies of `frontend/package-lock.json` (not the build tools).

Usage :
  .venv\\Scripts\\python.exe tools\\gen_third_party.py [--write | --check]
  .venv\\Scripts\\python.exe tools\\gen_third_party.py --collect-licenses DOSSIER   (appelé par tools\\build.ps1)
"""

from __future__ import annotations

import json
import re
import shutil
import sys
import tomllib
from collections import deque
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from doc_blocks import mode_from_args, sync  # noqa: E402

DOC = ROOT / "THIRD_PARTY.md"
LOCK = ROOT / "uv.lock"
NPM_LOCK = ROOT / "frontend" / "package-lock.json"
PROJECT = "gardien-rgpd-local"
NNBSP = chr(0x202F)  # espace fine insécable des messages / narrow no-break space of the messages
LICENSE_RE = re.compile(r"(?i)^(licen[cs]e|copying|notice|authors|copyright)")
CLASSIFIER_SHORT = {
    "MIT License": "MIT",
    "BSD License": "BSD",
    "Apache Software License": "Apache",
    "ISC License (ISCL)": "ISC",
    "Python Software Foundation License": "PSF",
    "Mozilla Public License 2.0 (MPL 2.0)": "MPL-2.0",
}


def target_environment() -> dict[str, str]:
    """Marqueurs PEP 508 de la cible : Windows x64, CPython 3.12 / PEP 508 markers of the target."""
    from packaging.markers import default_environment

    env = dict(default_environment())
    env.update({
        "sys_platform": "win32", "platform_system": "Windows", "os_name": "nt", "platform_machine": "AMD64",
        "platform_python_implementation": "CPython", "implementation_name": "cpython",
        "python_version": "3.12", "python_full_version": "3.12.10", "implementation_version": "3.12.10",
        "extra": "",
    })
    return env


def python_closure(lock_path: Path = LOCK) -> list[dict]:
    """Paquets d'exécution : [{name, version, parent}] triés / run-time packages, sorted."""
    from packaging.markers import Marker

    env = target_environment()
    lock = tomllib.loads(lock_path.read_text(encoding="utf-8"))
    packages = {p["name"]: p for p in lock["package"]}

    def deps_of(pkg: dict, extra: str) -> list[dict]:
        """Dépendances de base (extra "") ou d'un extra / base dependencies (extra "") or of one extra."""
        deps = pkg.get("dependencies", []) if not extra else pkg.get("optional-dependencies", {}).get(extra, [])
        return [d for d in deps if "marker" not in d or Marker(d["marker"]).evaluate(env)]

    seen: dict[str, dict] = {}
    visited: set[tuple[str, str]] = set()
    queue: deque[tuple[str, tuple[str, ...], str]] = deque(
        (d["name"], tuple(d.get("extra", ())), PROJECT) for d in deps_of(packages[PROJECT], ""))
    while queue:
        name, extras, parent = queue.popleft()
        pkg = packages[name]
        seen.setdefault(name, {"name": name, "version": pkg["version"], "parent": parent})
        for extra in ("", *extras):
            if (name, extra) in visited:
                continue
            visited.add((name, extra))
            queue.extend((d["name"], tuple(d.get("extra", ())), name) for d in deps_of(pkg, extra))
    return sorted(seen.values(), key=lambda p: p["name"])


def _distribution(name: str) -> metadata.Distribution | None:
    try:
        return metadata.distribution(name)
    except metadata.PackageNotFoundError:
        return None


def licence_of(name: str, version: str) -> str:
    """Licence déclarée par le paquet installé / licence declared by the installed package."""
    dist = _distribution(name)
    if dist is None:
        return "non installé ici / not installed here"
    md = dist.metadata
    if dist.version != version:
        return f"version installée {dist.version} ≠ {version} / installed version differs"
    expr = (md.get("License-Expression") or "").strip()
    if expr:
        return expr
    text = (md.get("License") or "").strip()
    classifiers = sorted({CLASSIFIER_SHORT.get(c.split(" :: ")[-1], c.split(" :: ")[-1])
                          for c in md.get_all("Classifier") or [] if c.startswith("License ::")})
    if text and len(text) <= 60 and "\n" not in text and text.upper() != "UNKNOWN":
        return text
    if classifiers:
        return ", ".join(classifiers)
    guessed = _licence_from_file(dist)
    if guessed:
        return f"{guessed} (d’après le texte / from the text)"
    if text:
        return "voir le texte / see text"
    return "non déclarée / not declared"


_TEXT_PATTERNS = (("MIT License", "MIT"), ("Apache License", "Apache-2.0"), ("BSD 3-Clause", "BSD-3-Clause"),
                  ("Redistribution and use in source and binary forms", "BSD"), ("ISC License", "ISC"))


def _licence_from_file(dist: metadata.Distribution) -> str | None:
    """Licence reconnue au début du fichier de licence du paquet / licence recognised at the top of its text."""
    for f in dist.files or []:
        if f.parts and f.parts[0].endswith(".dist-info") and LICENSE_RE.match(f.parts[-1]):
            try:
                head = Path(str(dist.locate_file(f))).read_text(encoding="utf-8", errors="replace")[:600]
            except OSError:
                continue
            for needle, spdx in _TEXT_PATTERNS:
                if needle in head:
                    return spdx
    return None


def npm_closure(lock_path: Path = NPM_LOCK) -> list[dict]:
    """Dépendances d'exécution de l'interface : [{name, version, license, parent}] / UI run-time dependencies."""
    if not lock_path.is_file():
        return []
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    entries = lock.get("packages", {})
    root = entries.get("", {})
    seen: dict[str, dict] = {}
    queue = deque((name, "frontend") for name in root.get("dependencies", {}))
    while queue:
        name, parent = queue.popleft()
        if name in seen:
            continue
        entry = entries.get(f"node_modules/{name}", {})
        seen[name] = {"name": name, "version": entry.get("version", "?"), "license": entry.get("license", "?"),
                      "parent": parent}
        queue.extend((dep, name) for dep in entry.get("dependencies", {}))
    return sorted(seen.values(), key=lambda p: p["name"])


def _lock_version(name: str) -> str:
    lock = tomllib.loads(LOCK.read_text(encoding="utf-8"))
    return next((p["version"] for p in lock["package"] if p["name"] == name), "?")


def render_python() -> str:
    rows = [
        "| Paquet / package | Version | Licence déclarée / declared licence | Requis par / required by |",
        "|---|---|---|---|",
        "| CPython (interpréteur embarqué / bundled interpreter) | 3.12 | PSF-2.0 | PyInstaller |",
        f"| PyInstaller (chargeur des .exe / executables' bootloader) | {_lock_version('pyinstaller')} | "
        "GPL-2.0-or-later avec exception pour le chargeur / with bootloader exception | construction / build |",
    ]
    for p in python_closure():
        rows.append(f"| {p['name']} | {p['version']} | {licence_of(p['name'], p['version'])} | {p['parent']} |")
    return "\n".join(rows) + "\n"


def render_frontend() -> str:
    rows = ["| Paquet / package | Version | Licence | Requis par / required by |", "|---|---|---|---|"]
    rows += [f"| {p['name']} | {p['version']} | {p['license']} | {p['parent']} |" for p in npm_closure()]
    return "\n".join(rows) + "\n"


def _copy(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)


REPO_LICENSES = ROOT / "licenses"
# Textes tenus dans le dépôt pour du code embarqué sans paquet propre : ils doivent exister, sinon la construction
# échoue. Texts kept in the repository for bundled code without its own package: they must exist or the build fails.
REQUIRED_REPO_TEXTS = (
    "gdprguardian/LICENSE",          # moteur du premier niveau / first-level engine
    "olala/LICENSE", "olala/NOTICE",  # modèle / model
    "fonts/LICENSE.txt",              # GR Sans, GR Mono
    "winpthreads/COPYING.txt",        # libwinpthread-1.dll (MIT et BSD-3-Clause)
    "webview2/LICENSE.txt",           # SDK WebView2 de Microsoft, dans la roue pywebview / inside the pywebview wheel
)


def repo_python_text(name: str, version: str) -> Path | None:
    """Texte tenu dans le dépôt pour une roue qui n'en livre pas (`licenses/python/<nom>-<version>/`) ; lié à la
    version, pour qu'une mise à jour oblige à le revoir. Repository-held text for a wheel that ships none, tied to the
    version so that an upgrade forces a review."""
    folder = REPO_LICENSES / "python" / f"{name}-{version}"
    files = sorted(f for f in folder.iterdir() if f.is_file()) if folder.is_dir() else []
    return folder if files else None


def collect_licenses(out: Path) -> int:
    """Copie les textes de licence des composants embarqués ; code 1 si l'un manque / copy the licence texts of
    bundled components; exit code 1 when one is missing."""
    missing: list[str] = []
    count = 0
    names = [(p["name"], p["version"]) for p in python_closure()] + [("pyinstaller", _lock_version("pyinstaller"))]
    for name, version in names:
        dist = _distribution(name)
        found = 0
        for f in (dist.files or []) if dist else []:
            parts = f.parts
            if not parts or not parts[0].endswith(".dist-info"):
                continue
            in_dir = len(parts) > 2 and parts[1] in ("licenses", "license_files", "sboms")
            if in_dir or LICENSE_RE.match(parts[-1]):
                src = Path(str(dist.locate_file(f)))
                if src.is_file():
                    _copy(src, out / "python" / f"{name}-{version}" / Path(*parts[1:]))
                    found += 1
        if not found and (held := repo_python_text(name, version)) is not None:
            for f in sorted(p for p in held.iterdir() if p.is_file()):
                _copy(f, out / "python" / f"{name}-{version}" / f.name)
                found += 1
        count += found
        if not found:
            missing.append(f"python:{name}")
    for rel in REQUIRED_REPO_TEXTS:
        if not (REPO_LICENSES / rel).is_file():
            missing.append(f"licenses/{rel}")
    cpython = Path(sys.base_prefix) / "LICENSE.txt"
    if cpython.is_file():
        _copy(cpython, out / "python" / "CPython-3.12" / "LICENSE.txt")
        count += 1
    else:
        missing.append("python:CPython")
    node_modules = ROOT / "frontend" / "node_modules"
    for p in npm_closure():
        pkg_dir = node_modules / p["name"]
        files = [f for f in pkg_dir.iterdir() if f.is_file() and LICENSE_RE.match(f.name)] if pkg_dir.is_dir() else []
        for f in files:
            _copy(f, out / "frontend" / f"{p['name'].replace('/', '__')}-{p['version']}" / f.name)
        count += len(files)
        if not files:
            missing.append(f"frontend:{p['name']}")
    print(f"{count} textes de licence copiés / licence texts copied -> {out}")
    if missing:
        print("ERREUR / ERROR: sans texte de licence / no licence text: " + ", ".join(missing) + f"{NNBSP}; ajoutez-le "
              "dans licenses/python/<paquet>-<version>/ / add it under licenses/python/<package>-<version>/")
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if str(ROOT / "src") not in sys.path:
        sys.path.insert(0, str(ROOT / "src"))
    from gardien import console

    console.safe_streams()  # console non UTF-8 : jamais d'exception, espaces lisibles (C21) / never crash (C21)
    if "--collect-licenses" in args:
        i = args.index("--collect-licenses")
        if i + 1 >= len(args):
            print("dossier attendu / folder expected", file=sys.stderr)
            return 2
        return collect_licenses(Path(args[i + 1]))
    return sync(DOC, {"python": render_python(), "frontend": render_frontend()}, mode=mode_from_args(args))


if __name__ == "__main__":
    sys.exit(main())
