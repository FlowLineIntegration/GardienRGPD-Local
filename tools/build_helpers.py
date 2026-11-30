"""Petits outils de `tools/build.ps1` / small helpers for `tools/build.ps1`.

Sous-commandes / sub-commands:
  version                      affiche la version de l'application / print the application version
  verify-model GGUF            vérifie taille et SHA-256 contre le catalogue, affiche le nom attendu du fichier /
                               check size and SHA-256 against the catalogue, print the expected file name
  text MODELE SORTIE [--version V]   rend un texte (LISEZMOI…) : {version} remplacé, espaces insécables français,
                               UTF-8 avec BOM, fins de ligne CRLF (Bloc-notes) / render a text: {version} replaced,
                               French no-break spaces, UTF-8 with BOM, CRLF line ends (Notepad)
  zip DOSSIER ARCHIVE          archive ZIP (ZIP64 au-delà de 4 Go, modèle .gguf stocké sans compression) et fichier
                               `.sha256` à côté / ZIP archive (ZIP64 above 4 GB, .gguf stored) plus a `.sha256` file
  scan-paths DOSSIER CHEMIN…   échoue si un fichier du dossier cite l'un de ces chemins (barres / ou \\, casse
                               ignorée, UTF-8 ou UTF-16), y compris dans les archives ZIP et dans l'archive Python des
                               exécutables PyInstaller / fails when a file quotes one of these paths, including inside
                               ZIP archives and the Python archive of PyInstaller executables
  check-tag ÉTIQUETTE          échoue si l'étiquette n'est pas `v<version>` ou si le CHANGELOG n'a pas de section
                               `## <version>` / fails when the tag is not `v<version>` or the changelog lacks its
                               section

Aucune donnée personnelle n'est lue ni écrite ici. No personal data is read or written here.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import sys
import zipfile
from collections.abc import Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packaging"))
sys.path.insert(0, str(ROOT / "src"))

STORED_SUFFIXES = {".gguf", ".zip", ".png", ".jpg", ".woff2"}  # déjà compressés / already compressed
NNBSP = chr(0x202F)  # espace fine insécable des messages / narrow no-break space of the messages


def app_version() -> str:
    from make_version_info import read_meta

    return read_meta()["__version__"]


def sha256_file(path: Path, *, progress: bool = False) -> str:
    """Empreinte SHA-256 en flux, un point par Go sur stderr si demandé / streaming SHA-256, a dot per GB on stderr."""
    h = hashlib.sha256()
    done = 0
    step = 1 << 30
    with path.open("rb") as fh:
        while chunk := fh.read(1 << 22):
            h.update(chunk)
            done += len(chunk)
            if progress and done % step < len(chunk):
                print(".", end="", flush=True, file=sys.stderr)
    if progress:
        print(file=sys.stderr, flush=True)
    return h.hexdigest()


def cmd_version(_: argparse.Namespace) -> int:
    print(app_version())
    return 0


def cmd_verify_model(args: argparse.Namespace) -> int:
    from gardien import config

    path = Path(args.gguf)
    if not path.is_file():
        print(f"ERREUR / ERROR: fichier introuvable / file not found: {path}", file=sys.stderr)
        return 1
    size = path.stat().st_size
    candidates = [m for m in config.MODELS.values() if m.size == size]
    if not candidates:
        print(f"ERREUR / ERROR: taille inconnue du catalogue / size not in the catalogue: {size} octets / bytes",
              file=sys.stderr)
        return 1
    print(f"SHA-256 de / of {path.name} ({size / 1e9:.2f} Go / GB) ", end="", flush=True, file=sys.stderr)
    digest = sha256_file(path, progress=True)
    for model in candidates:
        if model.sha256 == digest:
            print(f"OK{NNBSP}: {model.key} ({model.quant})", file=sys.stderr)
            print(model.file)
            return 0
    print(f"ERREUR / ERROR: empreinte inconnue du catalogue / digest not in the catalogue: {digest}", file=sys.stderr)
    return 1


def french_spaces(text: str) -> str:
    """Espaces insécables de la typographie française (U+00A0, lisible par toutes les polices du Bloc-notes) avant
    : ; ! ? et à l'intérieur des guillemets. French no-break spaces (U+00A0) before : ; ! ? and inside « »."""
    nbsp = chr(0xA0)  # écrite chr(0xA0), jamais en caractère invisible / written chr(0xA0), never invisible
    for mark in (":", ";", "!", "?", "»"):
        text = text.replace(" " + mark, nbsp + mark)
    return text.replace("« ", "«" + nbsp)


def cmd_text(args: argparse.Namespace) -> int:
    text = Path(args.template).read_text(encoding="utf-8")
    text = french_spaces(text.replace("{version}", args.version or app_version()))
    text = text.replace("\r\n", "\n").replace("\n", "\r\n")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    tmp.write_bytes(text.encode("utf-8-sig"))
    os.replace(tmp, out)
    print(f"écrit / written: {out}")
    return 0


def cmd_zip(args: argparse.Namespace) -> int:
    src = Path(args.folder).resolve()
    out = Path(args.archive).resolve()
    if not src.is_dir():
        print(f"ERREUR / ERROR: dossier introuvable / folder not found: {src}", file=sys.stderr)
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    files = sorted(p for p in src.rglob("*") if p.is_file())
    total = 0
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as zf:
        for path in files:
            arcname = Path(src.name, path.relative_to(src)).as_posix()
            stored = path.suffix.lower() in STORED_SUFFIXES
            zf.write(path, arcname, compress_type=zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED)
            total += path.stat().st_size
    os.replace(tmp, out)
    digest = sha256_file(out)
    sha_path = out.with_name(out.name + ".sha256")
    sha_path.write_text(f"{digest} *{out.name}\n", encoding="ascii", newline="\n")
    print(f"{out.name}{NNBSP}: {len(files)} fichiers / files, {total / 1e6:.1f} Mo / MB -> "
          f"{out.stat().st_size / 1e6:.1f} Mo")
    print(f"SHA-256 {digest}")
    return 0


SCAN_SKIP_SUFFIXES = {".gguf"}  # poids du modèle, fichier de l'amont vérifié par SHA-256 / upstream model weights
SCAN_MAX_BYTES = 512 * 1024 * 1024


def path_needles(paths: list[str]) -> list[bytes]:
    """Formes cherchées, en minuscules : / et \\, UTF-8 et UTF-16-LE / searched forms, lower-cased."""
    forms: set[str] = set()
    for p in paths:
        p = p.rstrip("\\/")
        if len(p) < 4:  # « C:\\ » seul ne dit rien / a bare drive says nothing
            continue
        forms.update({p, p.replace("\\", "/"), p.replace("/", "\\"), p.replace("\\", "\\\\")})
    needles = {f.lower().encode("utf-8") for f in forms} | {f.lower().encode("utf-16-le") for f in forms}
    return sorted(needles, key=len, reverse=True)


def _blobs(path: Path) -> Iterator[tuple[str, bytes]]:
    """Le fichier, chaque membre d'un ZIP, chaque entrée (PYZ dépliée) d'un exécutable PyInstaller.
    The file, each member of a ZIP, each entry (PYZ unpacked) of a PyInstaller executable."""
    data = path.read_bytes()
    yield "", data
    if data[:4] == b"PK\x03\x04":
        try:
            with zipfile.ZipFile(path) as zf:
                for info in zf.infolist():
                    if not info.is_dir() and info.file_size <= SCAN_MAX_BYTES:
                        yield info.filename, zf.read(info)
        except (zipfile.BadZipFile, OSError, RuntimeError, NotImplementedError):
            pass
    if path.suffix.lower() == ".exe":
        try:
            from PyInstaller.archive.readers import CArchiveReader
        except ImportError:  # PyInstaller absent : fichier brut seulement / raw file only
            return
        try:
            pkg = CArchiveReader(str(path))
        except Exception:  # pas un exécutable PyInstaller / not a PyInstaller executable
            return
        for name, entry in pkg.toc.items():
            try:
                if entry[-1] == "z":  # archive PYZ : modules Python / Python modules
                    pyz = pkg.open_embedded_archive(name)
                    for module in pyz.toc:
                        blob = pyz.extract(module, raw=True)
                        if blob:
                            yield f"{name}:{module}", blob
                else:
                    yield name, pkg.extract(name)
            except Exception:
                continue


def scan_paths(folder: Path, paths: list[str]) -> list[str]:
    """Fichiers (et membres) qui citent l'un des chemins / files (and members) quoting one of the paths."""
    needles = path_needles(paths)
    hits: list[str] = []
    if not needles:
        return hits
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        if path.suffix.lower() in SCAN_SKIP_SUFFIXES or path.stat().st_size > SCAN_MAX_BYTES:
            continue
        for member, blob in _blobs(path):
            low = blob.lower()
            if any(n in low for n in needles):
                rel = path.relative_to(folder).as_posix()
                hits.append(f"{rel}!{member}" if member else rel)
    return hits


def cmd_scan_paths(args: argparse.Namespace) -> int:
    folder = Path(args.folder)
    if not folder.is_dir():
        print(f"ERREUR / ERROR: dossier introuvable / folder not found: {folder}", file=sys.stderr)
        return 1
    hits = scan_paths(folder, list(args.paths))
    if hits:
        print(f"ERREUR / ERROR: {len(hits)} fichier(s) citent un chemin du poste de construction / file(s) quote a "
              "build-machine path:")
        for hit in hits:
            print(f"  {hit}")
        return 1
    print("aucun chemin du poste de construction / no build-machine path")
    return 0


def check_tag(tag: str, version: str, changelog: str) -> list[str]:
    """Problèmes entre l'étiquette, `__version__` et le CHANGELOG / mismatches between tag, version and changelog."""
    problems = []
    if tag != f"v{version}":
        problems.append(f"étiquette / tag {tag!r} ≠ v{version} (src/gardien/__init__.py)")
    if not re.search(rf"^## {re.escape(version)}\s*$", changelog, re.M):
        problems.append(f"CHANGELOG.md{NNBSP}: section «{NNBSP}## {version}{NNBSP}» absente / missing")
    return problems


def cmd_check_tag(args: argparse.Namespace) -> int:
    tag = args.tag
    if tag.startswith("refs/tags/"):
        tag = tag[len("refs/tags/"):]
    problems = check_tag(tag, app_version(), (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
    for p in problems:
        print(f"ERREUR / ERROR: {p}", file=sys.stderr)
    if not problems:
        print(f"{tag}{NNBSP}: version et CHANGELOG cohérents / version and changelog match")
    return 1 if problems else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="build_helpers", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("scan-paths")
    p.add_argument("folder")
    p.add_argument("paths", nargs="+")
    p.set_defaults(func=cmd_scan_paths)
    p = sub.add_parser("check-tag")
    p.add_argument("tag")
    p.set_defaults(func=cmd_check_tag)
    sub.add_parser("version").set_defaults(func=cmd_version)
    p = sub.add_parser("verify-model")
    p.add_argument("gguf")
    p.set_defaults(func=cmd_verify_model)
    p = sub.add_parser("text")
    p.add_argument("template")
    p.add_argument("out")
    p.add_argument("--version")
    p.set_defaults(func=cmd_text)
    p = sub.add_parser("zip")
    p.add_argument("folder")
    p.add_argument("archive")
    p.set_defaults(func=cmd_zip)
    return parser


def main(argv: list[str] | None = None) -> int:
    from gardien import console

    console.safe_streams()  # console non UTF-8 : jamais d'exception, espaces lisibles (C21) / never crash (C21)
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
