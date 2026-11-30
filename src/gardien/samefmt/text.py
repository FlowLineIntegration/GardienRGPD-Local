"""Normalisation commune de toutes les comparaisons / the normalisation every comparison uses (contract §2.2).

`norm_map` donne la forme comparable d'un texte (marques Markdown du convertisseur retirées, repli de taxonomy.fold
caractère par caractère, caractères invisibles retirés, espaces réduites) et la position d'origine de chaque caractère
gardé ; `anchor_key` y ajoute l'absorption des lettres collées à une balise ; `same_text` compare un texte du fichier
et une tranche de protected_md. Ce n'est qu'une clé de comparaison : on n'écrit jamais ce texte.
`norm_map` gives the comparable form of a text (the converter's Markdown marks removed, taxonomy.fold char by char,
invisible characters removed, whitespace collapsed) and the origin offset of each kept character; `anchor_key` adds
the absorption of letters glued to a tag; `same_text` compares a file text with a protected_md slice. This is only a
comparison key: it is never written anywhere.
"""

from __future__ import annotations

import re

from .. import taxonomy
from ..masking import TAG_RE

DROP = "\u00ad\u200b\u200c\u200d\u2060\ufeff"  # trait d'union conditionnel, chasses nulles, BOM / soft hyphen, ZW…
_MARKS = frozenset("*`~|")  # emphase, code, barré, tableau / emphasis, code, strike-through, table
_ESCAPABLE = frozenset("\\`*_{}[]()#+-.!|~<>\"'$%&,/:;=?@^")
_GLUE_RE = re.compile(r"\w*(\[[a-z][a-z0-9_]*_[1-9]\d{0,6}\])\w*")
_LT = "&lt;"  # le convertisseur neutralise « <balise » en « &lt;balise » / the converter neutralises "<tag"


def _tag_ranges(s: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in TAG_RE.finditer(s)]


def _strip_walk(s: str) -> tuple[list[str], list[int]]:
    """Caractères gardés de `s` après retrait des marques, et leur position / kept chars and their offsets."""
    tags = _tag_ranges(s)
    chars: list[str] = []
    origin: list[int] = []
    n = len(s)
    i = 0
    t = 0  # balise suivante / next tag
    line_start = True  # rien d'écrit depuis le début de la ligne (hors espaces) / nothing written on this line yet
    while i < n:
        while t < len(tags) and tags[t][1] <= i:
            t += 1
        if t < len(tags) and tags[t][0] <= i < tags[t][1]:  # jamais dans une balise / never inside a tag
            end = tags[t][1]
            chars.extend(s[i:end])
            origin.extend(range(i, end))
            i = end
            line_start = False
            continue
        ch = s[i]
        if ch == "\n":
            chars.append(ch)
            origin.append(i)
            line_start = True
            i += 1
            continue
        if ch == "\\" and i + 1 < n and s[i + 1] in _ESCAPABLE:  # échappement : la barre seule part / escape
            i += 1
            continue
        if ch in _MARKS:
            i += 1
            continue
        if line_start and ch == "#":
            j = i
            while j < n and s[j] == "#":
                j += 1
            if j - i <= 6 and (j == n or s[j] in " \t\n"):
                i = j + 1 if j < n and s[j] in " \t" else j  # l'espace qui suit part aussi / and the space after
                continue
        if line_start and ch == ">":
            i += 2 if i + 1 < n and s[i + 1] == " " else 1
            continue
        if ch == "&" and s.startswith(_LT, i):
            chars.append("<")
            origin.append(i)
            i += len(_LT)
            line_start = False
            continue
        chars.append(ch)
        origin.append(i)
        if not ch.isspace():
            line_start = False
        i += 1
    return chars, origin


def strip_md(s: str) -> str:
    """Retire les marques Markdown que le convertisseur ajoute (*, `, ~, |, # et > en début de ligne) et les barres
    d'échappement, jamais dans une balise / removes the converter's Markdown marks and backslash escapes, never inside
    a TAG_RE match."""
    return "".join(_strip_walk(s or "")[0])


def norm_map(s: str) -> tuple[str, list[int]]:
    """Forme comparable de `s` et position d'origine (dans `s`) de chaque caractère gardé : strip_md, repli
    caractère par caractère (comme masking.fold_with_map), DROP retirés, suites d'espaces → une espace, sans espace
    au début ni à la fin. `len(origins) == len(texte)`.
    Comparable form of `s` and the origin offset (in `s`) of each kept char."""
    stripped, where = _strip_walk(s or "")
    out: list[str] = []
    origin: list[int] = []
    space = True  # supprime les espaces de tête / drops leading spaces
    for ch, pos in zip(stripped, where, strict=True):
        folded = taxonomy.fold(ch) if not ch.isascii() or ch.isupper() else ch
        for c in folded:
            if c in DROP:
                continue
            if c.isspace():
                if not space:
                    out.append(" ")
                    origin.append(pos)
                space = True
                continue
            out.append(c)
            origin.append(pos)
            space = False
    while out and out[-1] == " ":
        out.pop()
        origin.pop()
    return "".join(out), origin


def anchor_key(s: str) -> str:
    """Clé d'ancrage : norm_map, puis les lettres collées à une balise sont absorbées par elle (« [personne_1]cien »
    → « [personne_1] ») / anchor key: norm_map, then letters glued to a tag are absorbed by it."""
    return _GLUE_RE.sub(r"\1", norm_map(s)[0])


def same_text(file_text: str, md_slice: str) -> bool:
    """Le texte du fichier montre-t-il exactement ce que montre la tranche de protected_md (clés d'ancrage égales) /
    does the file text show exactly what the protected_md slice shows (equal anchor keys)."""
    # Textes identiques : clés identiques, sans les calculer (presque toutes les cellules d'un classeur) / identical
    # texts have identical keys; skip computing them (nearly every spreadsheet cell).
    return file_text == md_slice or anchor_key(file_text) == anchor_key(md_slice)


def alnum_count(s: str) -> int:
    """Lettres et chiffres de `s` / letters and digits in `s`."""
    return sum(1 for ch in s if ch.isalnum())


# Forme d'un numéro (ou nombre) de pages affiché : chiffres, chiffres romains ou lettres d'une même casse, sans espace
# intérieure ; tout autre texte d'un champ vivant est du texte libre. Shape of a shown page number: digits, roman
# numerals or same-case letters, no inner space; any other text of a live field is free text.
PAGE_SHAPE = re.compile(r"-?\s?\d{1,6}\s?-?|[ivxlcdm]{1,12}|[IVXLCDM]{1,12}|[a-z]{1,3}|[A-Z]{1,3}")


def page_shaped(text: str) -> bool:
    """Texte vide ou de la forme d'un numéro de page / empty or page-number-shaped text."""
    stripped = (text or "").strip()
    return not stripped or PAGE_SHAPE.fullmatch(stripped) is not None


__all__ = ["DROP", "PAGE_SHAPE", "alnum_count", "anchor_key", "norm_map", "page_shaped", "same_text", "strip_md"]
