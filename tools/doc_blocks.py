"""Blocs générés dans la documentation / generated blocks in the documentation.

Un bloc est délimité par `<!-- nom:debut -->` et `<!-- nom:fin -->` ; seul son contenu est remplacé, le texte écrit à
la main autour ne bouge pas. A block sits between `<!-- name:debut -->` and `<!-- name:fin -->`; only its content is
replaced, the hand-written text around it stays.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path


def _pattern(name: str) -> re.Pattern[str]:
    return re.compile(rf"(<!-- {re.escape(name)}:debut -->\n)(.*?)(<!-- {re.escape(name)}:fin -->)", re.S)


def read_block(text: str, name: str) -> str:
    m = _pattern(name).search(text)
    if not m:
        raise ValueError(f"bloc absent / block missing: <!-- {name}:debut --> … <!-- {name}:fin -->")
    return m.group(2)


def replace_block(text: str, name: str, content: str) -> str:
    """Remplace le contenu d'un bloc (une seule occurrence) / replace a block's content (single occurrence)."""
    pattern = _pattern(name)
    if len(pattern.findall(text)) != 1:
        raise ValueError(f"il faut exactement un bloc / exactly one block needed: {name}")
    body = content if content.endswith("\n") else content + "\n"
    return pattern.sub(lambda m: m.group(1) + body + m.group(3), text)


def sync(path: Path, blocks: dict[str, str], *, mode: str) -> int:
    """mode « print » : affiche ; « write » : met à jour ; « check » : code 1 si périmé.
    mode "print": show; "write": update; "check": exit code 1 if stale."""
    if mode == "print":
        for content in blocks.values():
            sys.stdout.write(content if content.endswith("\n") else content + "\n")
        return 0
    text = path.read_text(encoding="utf-8")
    new = text
    for name, content in blocks.items():
        new = replace_block(new, name, content)
    if mode == "check":
        if new != text:
            print(f"PÉRIMÉ / STALE: {path} — relancer avec --write / rerun with --write", file=sys.stderr)
            return 1
        print(f"à jour / up to date: {path}")
        return 0
    if new != text:
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(new, encoding="utf-8", newline="\n")
        os.replace(tmp, path)
        print(f"mis à jour / updated: {path}")
    else:
        print(f"déjà à jour / already up to date: {path}")
    return 0


def mode_from_args(args: list[str]) -> str:
    if "--write" in args:
        return "write"
    if "--check" in args:
        return "check"
    return "print"
