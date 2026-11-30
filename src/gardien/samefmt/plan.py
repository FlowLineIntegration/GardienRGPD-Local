"""Opérations de la version finale → modifications par unité / final-version operations → per-unit edits (§2.2).

`apply(units, texts, ops, protected_md, render)` place chaque opération de `masking.final_plan` (positions dans
protected_md) sur les unités du fichier qu'elle recouvre :
- mode "t" : la partie recouverte de l'ancrage principal est reportée dans le texte de l'unité (origines de
  norm_map des deux côtés, ou position exacte quand le texte de l'unité reproduit la tranche à `lead` près), étendue
  aux limites de mots ; la balise va dans l'unité qui contient le début de l'opération (sinon la première recouverte),
  les caractères recouverts des autres unités sont retirés ;
- mode "w" : toute opération qui touche l'ancrage remplace l'unité entière par la balise de la première ;
- mode "m" : le texte de base est protected_md[ancrage] (noms de feuilles), report exact ;
- opération de passage (« section ») : toute unité dont un ancrage (principal ou de rechange) la touche devient la
  balise entière (une balise par cellule, structure gardée) ;
- une opération qui ne touche aucune unité est ignorée (texte ajouté par le convertisseur, ou retiré, D4).
Rend seulement les unités qui changent, indexées par `unit_id(part, key)`.
Places each final_plan operation (offsets in protected_md) on the units of the file it covers; mode "t" maps the
covered part of the primary anchor into the unit text and extends it to word boundaries, the tag going into the unit
holding the op's start (else the first covered one) and covered characters of the others being removed; mode "w"
replaces the whole unit; mode "m" takes its base from protected_md; a section op turns every unit with an anchor
touching it into the tag; an op touching no unit is ignored. Returns only the units that change.
"""

from __future__ import annotations

import difflib
import re
from bisect import bisect_left, bisect_right
from collections.abc import Callable

from ..masking import TAG_RE
from .text import anchor_key, norm_map
from .types import Edit, Unit

Op = tuple[int, int, str, str]


def _is_word(ch: str) -> bool:
    return ch.isalnum() or ch == "_"


def _extend(base: str, start: int, end: int) -> tuple[int, int]:
    """Étend [start, end) aux limites de mots et aux balises qu'elle touche / extends to word and tag boundaries."""
    while start > 0 and start < len(base) and _is_word(base[start - 1]) and _is_word(base[start]):
        start -= 1
    while 0 < end < len(base) and _is_word(base[end - 1]) and _is_word(base[end]):
        end += 1
    for m in TAG_RE.finditer(base):  # jamais une balise coupée / never cut a tag
        if m.start() < start < m.end():
            start = m.start()
        if m.start() < end < m.end():
            end = m.end()
    return start, end


class _Mapper:
    """Positions de protected_md (dans l'ancrage principal) → positions du texte de base d'une unité / protected_md
    offsets (inside the primary anchor) → offsets in a unit's base text."""

    def __init__(self, base: str, unit: Unit, protected_md: str) -> None:
        a0s, a0e = unit.anchors[0]
        self.a0s = a0s
        md_slice = protected_md[a0s:a0e]
        self.exact: int | None = None
        lead = unit.lead if unit.mode == "t" else 0
        if unit.mode == "m" or base[lead:lead + len(md_slice)] == md_slice:
            self.exact = lead
            self.length = len(md_slice)
            return
        nm, om = norm_map(md_slice)
        nf, of = norm_map(base)
        points: dict[int, int] = {}  # position md (relative) → position base / md offset → base offset
        if nm == nf:
            pairs = zip(om, of, strict=True)
        else:  # lettres absorbées par une balise : alignement des formes / glue absorbed: align the two forms
            matcher = difflib.SequenceMatcher(None, nm, nf, autojunk=False)
            pairs = ((om[b.a + k], of[b.b + k]) for b in matcher.get_matching_blocks() for k in range(b.size))
        for mpos, bpos in pairs:
            points.setdefault(mpos, bpos)
        # Positions md triées, pour une recherche par dichotomie / sorted md offsets, for a binary search.
        self.keys = sorted(points)
        self.values = [points[k] for k in self.keys]

    def cover(self, s: int, e: int) -> tuple[int, int] | None:
        """[s, e) de protected_md → plage recouverte du texte de base, ou None / covered base range, or None."""
        lo, hi = s - self.a0s, e - self.a0s
        if self.exact is not None:
            lo, hi = max(lo, 0), min(hi, self.length)
            return (self.exact + lo, self.exact + hi) if hi > lo else None
        i, j = bisect_left(self.keys, lo), bisect_left(self.keys, hi)
        if j <= i:
            return None
        hit = self.values[i:j]
        return min(hit), max(hit) + 1


class _Index:
    """Plages triées par début, avec le maximum courant des fins : les plages qui touchent [s, e) se trouvent par
    dichotomie au lieu d'un parcours de toutes les unités (4 000 cellules modifiées : 48 s → moins d'une seconde).
    Ranges sorted by start with the running maximum of their ends: the ranges touching [s, e) are found by binary
    search instead of scanning every unit."""

    def __init__(self, ranges: list[tuple[int, int, int]]) -> None:
        ranges.sort()
        self.ranges = ranges
        self.starts = [r[0] for r in ranges]
        self.maxend: list[int] = []
        top = -1
        for r in ranges:
            top = max(top, r[1])
            self.maxend.append(top)

    def touching(self, s: int, e: int) -> list[int]:
        """Valeurs (indices d'unités) des plages qui recouvrent [s, e), dans l'ordre des plages / values of the
        ranges overlapping [s, e), in range order."""
        hi = bisect_left(self.starts, e)  # début < e / start < e
        lo = bisect_right(self.maxend, s, 0, hi)  # avant lo, toutes les fins <= s / before lo, every end <= s
        return [r[2] for r in self.ranges[lo:hi] if r[1] > s]


def _merge(repl: list[tuple[int, int, str]]) -> tuple[tuple[int, int, str], ...]:
    """Plages triées et disjointes ; à recouvrement, une balise l'emporte sur un retrait / sorted, disjoint ranges;
    on overlap a tag wins over a removal."""
    out: list[list] = []
    for s, e, tag in sorted(repl, key=lambda r: (r[0], -r[1])):
        if e <= s:
            continue
        if out and s < out[-1][1]:
            last = out[-1]
            last[1] = max(last[1], e)
            if not last[2] and tag:
                last[2] = tag
            continue
        out.append([s, e, tag])
    return tuple((s, e, t) for s, e, t in out)


def _shown(base: str, final_key: str) -> bool:
    """final_md montre-t-il ce texte en clair (clé d'ancrage, mots entiers) / does final_md show this text in clear."""
    key = anchor_key(base).strip()
    if not key:
        return True
    return re.search(r"(?<!\w)" + re.escape(key) + r"(?!\w)", final_key) is not None


def apply(units: list[Unit], texts: dict[str, str], ops: list[Op], protected_md: str,
          render: Callable[[str, Unit], str], final_md: str | None = None) -> dict[str, Edit]:
    """Modifications par unité (`unit_id` → Edit) pour les opérations `ops` (début, fin, balise, sorte) de
    masking.final_plan / per-unit edits for the final_plan operations. `render` (la `render_unit` de la famille) n'est
    pas nécessaire au report ; elle reste dans la signature du contrat. `render` is kept for the contract.
    Avec `final_md`, une unité qu'un passage masqué ne touche que par un ancrage de rechange (son ancrage principal
    hors de tout passage masqué) garde son texte quand final_md le montre encore en clair : « Oui », un pied de page
    répété, une formule de fin, que la version relue garde ailleurs, ne prennent pas la balise du passage. With
    `final_md`, a unit a masked passage touches only through an alternate anchor keeps its text when final_md still
    shows it in clear."""
    _ = render
    bases: dict[str, str] = {}
    for u in units:
        if u.mode == "m":
            a0s, a0e = u.anchors[0]
            bases[u.uid] = protected_md[a0s:a0e]
        else:
            bases[u.uid] = texts.get(u.uid, "")
    # Ancrages principaux triés (début, fin, rang) ; tous les ancrages pour la règle d'union des passages.
    # Primary anchors sorted (start, end, rank); every anchor for the section union rule.
    primary = _Index([(u.anchors[0][0], u.anchors[0][1], i) for i, u in enumerate(units) if u.anchors])
    every = _Index([(a[0], a[1], i) for i, u in enumerate(units) for a in u.anchors])
    mappers: dict[str, _Mapper] = {}
    repl: dict[str, list[tuple[int, int, str]]] = {}

    def mapper(u: Unit) -> _Mapper:
        found = mappers.get(u.uid)
        if found is None:
            found = mappers[u.uid] = _Mapper(bases[u.uid], u, protected_md)
        return found

    # Unités dont l'ancrage principal est dans un passage masqué / units whose primary anchor is in a masked passage.
    in_section = {i for s, e, _t, k in ops if k == "section" and e > s for i in primary.touching(s, e)}
    final_key = anchor_key(final_md) if final_md is not None else None
    for start, end, tag, kind in sorted(ops, key=lambda o: (o[0], o[1])):
        if end <= start:
            continue
        if kind == "section":
            for i in dict.fromkeys(every.touching(start, end)):
                u = units[i]
                if not bases[u.uid]:
                    continue
                if final_key is not None and i not in in_section and _shown(bases[u.uid], final_key):
                    continue  # ancrage de rechange seulement, texte encore montré / alternate only, still shown
                repl.setdefault(u.uid, []).append((0, len(bases[u.uid]), tag))
            continue
        touched: list[tuple[Unit, tuple[int, int] | None]] = []
        for i in primary.touching(start, end):
            u = units[i]
            if not bases[u.uid]:
                continue
            if u.mode == "w":
                touched.append((u, (0, len(bases[u.uid]))))
                continue
            covered = mapper(u).cover(start, end)
            if covered is not None:
                touched.append((u, _extend(bases[u.uid], *covered)))
        if not touched:
            continue
        holders = {u.uid for u, _c in touched if u.anchors[0][0] <= start < u.anchors[0][1]}
        if not holders:  # la balise va dans la première unité recouverte / the tag goes into the first one
            first = touched[0][0].anchors[0]
            holders = {u.uid for u, _c in touched if u.anchors[0] == first}
        for u, covered in touched:
            s, e = covered
            whole = u.mode == "w"
            repl.setdefault(u.uid, []).append((s, e, tag if (whole or u.uid in holders) else ""))
    out: dict[str, Edit] = {}
    for uid, ranges in repl.items():
        merged = _merge(ranges)
        if merged:
            out[uid] = Edit(bases[uid], merged)
    return out


__all__ = ["Op", "apply"]
