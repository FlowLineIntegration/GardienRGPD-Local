"""Report des masques du moteur sur le texte d'un fichier / transfer of the engine's masks onto a file's text.

Contrat §2.4. Aucune seconde détection : le texte de chaque unité du fichier (paragraphe Word, paragraphe d'une
diapositive, paragraphe ODF) est retrouvé dans le Markdown du convertisseur (`source_md`), puis les positions que le
moteur a masquées là (`spans`) sont reportées sur les morceaux (`Slot`) de l'unité ; le texte protégé de l'unité est
enfin ancré dans `protected_md`. Une unité introuvable est du texte que le convertisseur n'a jamais lu : elle est
vidée et comptée. Une unité trouvée à plusieurs endroits reçoit les masques de tous ces endroits (l'erreur va
toujours vers le masquage), plus chaque valeur masquée que protected_md ne montre jamais en clair. Recherche par index
de mots : linéaire en taille du document, même pour 20 000 paragraphes.
No second detection: each unit's text is found in the converter's Markdown, the engine's masked ranges there are
moved onto the unit's slots, and the protected unit text is anchored in protected_md. A unit found nowhere is text the
converter never read: emptied and counted. A unit found at several places gets the masks of all of them (errors
always go towards masking), plus every masked value protected_md never shows in clear. Word-index search: linear in
the document size, even for 20,000 paragraphs.

API (G1, utilisée aussi par G3 / also used by G3) :
- `Piece` : liste de (Slot | None, texte) ; un Slot a un attribut `.text` lisible et modifiable ; None est un
  caractère virtuel (tabulation, saut de ligne) qu'on ne réécrit jamais. Un Slot dont `accepts_tag` vaut False
  (résultat d'un champ vivant, trait d'union insécable) peut être vidé mais ne reçoit jamais de balise ; un Slot dont
  `locked` vaut True (champ vivant) fait refuser l'import si une plage du moteur le touche (file_positions).
- `Aligner(md).find(text)` : plages de `md` où se trouve le texte (mots entiers), la première après le curseur
  d'abord ; `near(text, offset)` : la plus proche de `offset` d'abord.
- `masks_for(text, hits, md, spans)` : remplacements [début, fin, balise) dans `text`, union sur toutes les plages.
- `rewrite_piece(piece, repl)` : la balise va dans le morceau du premier caractère remplacé, les autres morceaux
  perdent les caractères recouverts ; la mise en forme de chaque morceau est gardée.
- `Transfer(job_like)` : les quatre étapes du §2.4 pour un document (`place(piece)` rend les ancrages ou None).
"""

from __future__ import annotations

import bisect
import difflib
import re
import unicodedata
from collections.abc import Iterable, Sequence
from typing import Any

from .. import masking
from . import sweep
from .errors import SamefmtError
from .text import _GLUE_RE, anchor_key, norm_map, strip_md
from .types import MAX_ALT_ANCHORS, MIN_SWEEP_ALNUM

W_T = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
_LT = "&lt;"  # neutralisation « <balise » du convertisseur, lue « < » par text.norm_map / read as "<"

# Textes visibles laissés à la place d'un objet retiré, dans la langue des réglages à l'import ; en minuscules, donc
# jamais pris pour une balise (TAG_RE). Visible text left where an object was removed, in the settings language at
# import; lower case, so never taken for a tag.
PLACEHOLDERS: dict[str, dict[str, str]] = {
    "fr": {"image": "[image retirée]", "chart": "[graphique retiré]", "object": "[objet retiré]",
           "math": "[formule retirée]", "diagram": "[diagramme retiré]"},
    "en": {"image": "[image removed]", "chart": "[chart removed]", "object": "[object removed]",
           "math": "[equation removed]", "diagram": "[diagram removed]"},
}
PLACEHOLDER_TEXTS: frozenset[str] = frozenset(t for table in PLACEHOLDERS.values() for t in table.values())
# Sorte de remplacement → compte de REMOVED_KINDS / placeholder kind → REMOVED_KINDS count.
PLACEHOLDER_COUNT = {"image": "images", "chart": "charts", "object": "objects", "math": "objects",
                     "diagram": "objects"}


def placeholder_text(kind: str, lang: str) -> str:
    """Texte de remplacement d'un objet retiré / placeholder text of a removed object."""
    return PLACEHOLDERS["en" if lang == "en" else "fr"].get(kind) or PLACEHOLDERS["fr"]["object"]


SOURCE_HITS = 64  # endroits du Markdown source dont on réunit les masques / source places whose masks are united
_MAX_DIFF = 4000  # au-delà, pas d'alignement de secours caractère par caractère / no fallback char alignment beyond
_TOKEN_RE = re.compile(r"\w+")

Piece = list[tuple[Any, str]]


def is_word(ch: str) -> bool:
    """Caractère de mot (lettre, chiffre, « _ »), comme `\\w` / word character, like `\\w`."""
    return ch.isalnum() or ch == "_"


def key_map(s: str) -> tuple[str, list[int]]:
    """`text.anchor_key(s)` et la position d'origine (dans `s`) de chaque caractère de la clé / the anchor key of `s`
    and the origin offset of each of its characters. `key_map(s)[0] == anchor_key(s)`."""
    key, origin = norm_map(s)
    if "[" not in key:
        return key, origin
    out: list[str] = []
    org: list[int] = []
    pos = 0
    for m in _GLUE_RE.finditer(key):
        out.append(key[pos:m.start()])
        org.extend(origin[pos:m.start()])
        out.append(m.group(1))
        org.extend(origin[m.start(1):m.end(1)])
        pos = m.end()
    out.append(key[pos:])
    org.extend(origin[pos:])
    return "".join(out), org


def _end_of(md: str, last: int) -> int:
    """Fin (exclue) du caractère source de position `last` (« &lt; » compte pour un) / end of the source char."""
    return last + (len(_LT) if md.startswith(_LT, last) else 1)


# --- Recherche / search ------------------------------------------------------------------------------------------

class Aligner:
    """Recherche du texte des unités dans un Markdown, dans l'ordre du document / finds unit texts in a Markdown, in
    document order.

    La clé du Markdown (`key_map`) est calculée une fois, avec un index de ses mots ; une recherche prend le mot le
    plus rare du texte cherché et vérifie seulement ses positions. The Markdown's key is computed once, with an index
    of its words; a search takes the rarest word of the needle and checks only its positions.
    """

    def __init__(self, md: str, *, max_hits: int = 1 + MAX_ALT_ANCHORS) -> None:
        self.md = md or ""
        self.key, self.origin = key_map(self.md)
        self.max_hits = max(1, int(max_hits))
        self.cursor = 0  # position dans la clé / offset in the key
        self._postings: dict[str, list[int]] | None = None

    def _index(self) -> dict[str, list[int]]:
        if self._postings is None:
            postings: dict[str, list[int]] = {}
            for m in _TOKEN_RE.finditer(self.key):
                postings.setdefault(m.group(), []).append(m.start())
            self._postings = postings
        return self._postings

    def seek(self, md_offset: int) -> None:
        """Place le curseur sur la position `md_offset` du Markdown / moves the cursor to a Markdown offset."""
        self.cursor = bisect.bisect_left(self.origin, max(0, int(md_offset)))

    def _ok(self, pos: int, needle: str) -> bool:
        key = self.key
        if not key.startswith(needle, pos):
            return False
        end = pos + len(needle)
        if is_word(needle[0]) and pos > 0 and is_word(key[pos - 1]):
            return False
        return not (is_word(needle[-1]) and end < len(key) and is_word(key[end]))

    def _candidates(self, needle: str) -> tuple[list[int], bool]:
        """Positions possibles (triées) et si elles sont déjà vérifiées / possible positions, and whether checked."""
        tokens = [(m.group(), m.start()) for m in _TOKEN_RE.finditer(needle)]
        if not tokens:
            return [], False
        postings = self._index()
        best: list[int] | None = None
        offset = 0
        for tok, off in tokens:
            found = postings.get(tok)
            if found is None:
                return [], True
            if best is None or len(found) < len(best):
                best, offset = found, off
        assert best is not None
        return ([p - offset for p in best] if offset else best), False

    def positions(self, needle: str) -> list[int]:
        """Positions (dans la clé) du texte normalisé `needle`, rangées : la première après le curseur, puis les
        autres dans l'ordre, `max_hits` au plus / key positions of `needle`, first after the cursor first."""
        if not needle:
            return []
        cands, checked = self._candidates(needle)
        if checked and not cands:
            return []
        limit = self.max_hits
        if not cands and not checked:  # aucun mot (ponctuation seule) : recherche directe / no word: direct scan
            return self._scan(needle, limit)
        first: int | None = None
        start = bisect.bisect_left(cands, self.cursor)
        for p in cands[start:]:
            if p >= 0 and self._ok(p, needle):
                first = p
                break
        others: list[int] = []
        for p in cands:
            if len(others) >= limit - (1 if first is not None else 0):
                break
            if p == first or p < 0:
                continue
            if self._ok(p, needle):
                others.append(p)
        return ([first] if first is not None else []) + others

    def _scan(self, needle: str, limit: int) -> list[int]:
        key = self.key
        first = None
        p = key.find(needle, self.cursor)
        while p >= 0:
            if self._ok(p, needle):
                first = p
                break
            p = key.find(needle, p + 1)
        others: list[int] = []
        p = key.find(needle)
        while p >= 0 and len(others) < limit - (1 if first is not None else 0):
            if p != first and self._ok(p, needle):
                others.append(p)
            p = key.find(needle, p + 1)
        return ([first] if first is not None else []) + others

    def near(self, text: str, md_offset: int) -> list[tuple[int, int]]:
        """Plages de `md` où se trouve le texte (mots entiers), la plus proche de `md_offset` d'abord, puis les
        autres par distance croissante, `max_hits` au plus ; le curseur ne bouge pas / md ranges of the text, the
        closest to `md_offset` first, then by growing distance; the cursor does not move."""
        needle = key_map(text)[0]
        return [self.range_of(p, len(needle)) for p in self.near_key(needle, md_offset)]

    def near_key(self, needle: str, md_offset: int) -> list[int]:
        """`near` sur une clé déjà calculée ; rend des positions de la clé / `near` on a computed key; key positions."""
        if not needle:
            return []
        target = bisect.bisect_left(self.origin, max(0, int(md_offset)))
        cands, checked = self._candidates(needle)
        if checked and not cands:
            return []
        if not cands and not checked:
            saved, self.cursor = self.cursor, 0
            try:
                cands = sorted(self._scan(needle, 1 << 30))
            finally:
                self.cursor = saved
        found: list[int] = []
        right = bisect.bisect_left(cands, target)
        left = right - 1
        while len(found) < self.max_hits and (left >= 0 or right < len(cands)):
            take_right = left < 0 or (right < len(cands) and cands[right] - target <= target - cands[left])
            p = cands[right] if take_right else cands[left]
            if take_right:
                right += 1
            else:
                left -= 1
            if p >= 0 and self._ok(p, needle):
                found.append(p)
        return found

    def range_of(self, pos: int, length: int) -> tuple[int, int]:
        """Plage du Markdown couverte par la clé [pos, pos+length) / Markdown range covered by key[pos:pos+length]."""
        return self.origin[pos], _end_of(self.md, self.origin[pos + length - 1])

    def find(self, text: str) -> list[tuple[int, int]]:
        """Plages de `md` où `anchor_key(text)` se trouve en mots entiers : la première après le curseur d'abord
        (ordre du document), puis les autres ; avance le curseur ; [] : introuvable / md ranges where the text occurs
        on word boundaries, the first after the cursor first; advances the cursor; [] = not found."""
        needle = key_map(text)[0]
        return [self.range_of(p, len(needle)) for p in self.locate(needle)]

    def locate(self, needle: str) -> list[int]:
        """`find` sur une clé déjà calculée ; rend des positions de la clé et avance le curseur / `find` on a computed
        key; returns key positions and advances the cursor."""
        found = self.positions(needle)
        if found and found[0] >= self.cursor:
            self.cursor = found[0] + len(needle)
        return found

    def masks_at(self, text: str, tkey: str, torg: list[int], found: Sequence[int],
                 spans: SpanIndex) -> list[tuple[int, int, str]]:
        """`masks_for` sur des positions de la clé (`key[p:p+len(tkey)] == tkey`) : les caractères s'apparient
        exactement, sans renormaliser le Markdown / `masks_for` on key positions: characters pair exactly, without
        normalising the Markdown again."""
        n = len(tkey)
        out: list[tuple[int, int, str]] = []
        for p in found:
            ms, me = self.range_of(p, n)
            covered = spans.overlapping(ms, me)
            if not covered:
                continue
            md_pos = self.origin[p:p + n]
            for s, e, tag in covered:
                lo = bisect.bisect_left(md_pos, s)
                hi = bisect.bisect_left(md_pos, e)
                if hi <= lo:
                    continue
                t_lo, t_hi = extend_to_words(text, min(torg[lo:hi]), max(torg[lo:hi]) + 1)
                began_before = s < ms and bool(key_map(self.md[s:ms])[0])
                out.append((t_lo, t_hi, "" if began_before else tag))
        return merge_repl(out)


# --- Plages masquées / masked ranges -----------------------------------------------------------------------------

class SpanIndex:
    """Plages masquées du moteur (début, fin, balise), triées, avec recherche des recouvrements et projection vers
    protected_md / the engine's masked ranges, sorted, with overlap lookup and projection onto protected_md."""

    def __init__(self, spans: Iterable[Sequence[Any]]) -> None:
        rows = sorted(((int(s[0]), int(s[1]), str(s[2])) for s in spans), key=lambda r: (r[0], r[1]))
        self.spans = rows
        self.starts = [r[0] for r in rows]
        self.reach: list[int] = []  # plus grande fin jusqu'ici / largest end so far
        top = -1
        for r in rows:
            top = max(top, r[1])
            self.reach.append(top)
        ends = sorted((r[1], len(r[2]) - (r[1] - r[0])) for r in rows)
        self._ends = [e for e, _d in ends]
        self._delta: list[int] = []
        total = 0
        for _e, d in ends:
            total += d
            self._delta.append(total)

    def overlapping(self, lo: int, hi: int) -> list[tuple[int, int, str]]:
        """Plages qui recouvrent [lo, hi), dans l'ordre / ranges overlapping [lo, hi), in order."""
        i = bisect.bisect_left(self.starts, hi) - 1
        out: list[tuple[int, int, str]] = []
        while i >= 0 and self.reach[i] > lo:
            row = self.spans[i]
            if row[1] > lo:
                out.append(row)
            i -= 1
        out.reverse()
        return out

    def project(self, offset: int) -> int:
        """Position approchée de `offset` (source_md) dans protected_md / approximate protected_md offset."""
        i = bisect.bisect_right(self._ends, offset)
        return offset + (self._delta[i - 1] if i else 0)


_INDEX_CACHE: list[Any] = [None, None]  # [liste, index] : la dernière liste de plages vue / last spans list seen


def _span_index(spans: Any) -> SpanIndex:
    if isinstance(spans, SpanIndex):
        return spans
    if _INDEX_CACHE[0] is not spans:
        _INDEX_CACHE[0], _INDEX_CACHE[1] = spans, SpanIndex(spans)
    return _INDEX_CACHE[1]


def extend_to_words(text: str, start: int, end: int) -> tuple[int, int]:
    """[start, end) étendue aux limites de mots de `text` et aux balises qu'elle touche / extended to the word
    boundaries of `text` and to the tags it touches (never cut a tag)."""
    while 0 < start < len(text) and is_word(text[start - 1]) and is_word(text[start]):
        start -= 1
    while 0 < end < len(text) and is_word(text[end - 1]) and is_word(text[end]):
        end += 1
    for m in masking.TAG_RE.finditer(text):
        if m.start() < start < m.end():
            start = m.start()
        if m.start() < end < m.end():
            end = m.end()
    return start, end


def merge_repl(repl: Iterable[tuple[int, int, str]]) -> list[tuple[int, int, str]]:
    """Plages triées et disjointes ; à recouvrement, la balise de la première l'emporte, une balise l'emporte sur un
    retrait (« ») / sorted, disjoint ranges; on overlap the first one's tag wins, and a tag wins over a removal."""
    out: list[list[Any]] = []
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
    return [(s, e, t) for s, e, t in out]


def _pairs(skey: str, sorg: list[int], tkey: str, torg: list[int]) -> list[tuple[int, int]]:
    """(position md relative, position texte) des caractères de clé appariés / paired key characters."""
    if skey == tkey:
        return list(zip(sorg, torg, strict=True))
    if len(skey) > _MAX_DIFF or len(tkey) > _MAX_DIFF:
        return []
    matcher = difflib.SequenceMatcher(None, skey, tkey, autojunk=False)
    return [(sorg[b.a + k], torg[b.b + k]) for b in matcher.get_matching_blocks() for k in range(b.size)]


def masks_for(text: str, hits: Sequence[tuple[int, int]], md: str, spans: Any) -> list[tuple[int, int, str]]:
    """Remplacements [début, fin) de `text` → balise : union, sur TOUTES les plages `hits` de `md`, des plages
    masquées qui y tombent, reportées par les origines de norm_map, étendues aux mots de `text`, réunies (balise de
    la première). Une plage commencée avant l'unité (dans l'unité précédente) n'y laisse qu'un retrait (« »).
    `spans` : (début, fin, balise) sur `md`, liste ou SpanIndex.
    Replacements in `text`: union over ALL hits of the masked ranges inside them, mapped through norm_map origins,
    extended to the words of `text`, merged (first tag). A range that began before the unit leaves only a removal."""
    index = _span_index(spans)
    tkey, torg = key_map(text)
    if not tkey:
        return []
    out: list[tuple[int, int, str]] = []
    for ms, me in hits:
        covered = index.overlapping(ms, me)
        if not covered:
            continue
        skey, sorg = key_map(md[ms:me])
        pairs = _pairs(skey, sorg, tkey, torg)
        if not pairs:  # alignement impossible : l'unité entière, par sûreté / no alignment: the whole unit
            out.append((0, len(text), covered[0][2]))
            continue
        md_pos = [ms + p for p, _t in pairs]
        for s, e, tag in covered:
            lo = bisect.bisect_left(md_pos, s)
            hi = bisect.bisect_left(md_pos, e)
            if hi <= lo:
                continue
            t_lo = pairs[lo][1]
            t_hi = max(t for _p, t in pairs[lo:hi]) + 1
            t_lo = min(t_lo, min(t for _p, t in pairs[lo:hi]))
            t_lo, t_hi = extend_to_words(text, t_lo, t_hi)
            began_before = s < ms and bool(key_map(md[s:ms])[0])
            out.append((t_lo, t_hi, "" if began_before else tag))
    return merge_repl(out)


# --- Réécriture / rewriting --------------------------------------------------------------------------------------

def piece_text(piece: Piece) -> str:
    """Texte actuel du morceau (morceaux relus, caractères virtuels gardés) / current text of the piece."""
    return "".join(ch if slot is None else (slot.text or "") for slot, ch in piece)


def _accepts(slot: Any) -> bool:
    return slot is not None and getattr(slot, "accepts_tag", True)


def rewrite_piece(piece: Piece, repl: Sequence[tuple[int, int, str]]) -> None:
    """Réécrit les morceaux d'une unité : [début, fin) → balise ; la balise va dans le morceau qui tient le premier
    caractère remplacé (sinon le suivant, sinon le précédent), les autres morceaux perdent les caractères recouverts ;
    la mise en forme de chaque morceau est gardée ; xml:space="preserve" sur w:t. Les caractères virtuels (None)
    restent. Une unité faite seulement de résultats de champs vivants (numéro de page) ne reçoit aucune balise et reste
    telle quelle. Lève SamefmtError("file_positions") si une balise ne trouve aucun autre morceau.
    Rewrites the slots of a unit: the tag goes into the slot holding the first replaced char (else the next, else the
    previous), the other slots lose the covered chars; formatting kept; virtual chars stay."""
    if not repl:
        return
    owner: list[int] = []  # index du morceau de chaque caractère, -1 = virtuel / slot index of each char, -1 = virtual
    chars: list[str] = []
    for i, (slot, ch) in enumerate(piece):
        value = ch if slot is None else (slot.text or "")
        chars.extend(value)
        owner.extend([-1 if slot is None else i] * len(value))
    streams: dict[int, list[str]] = {i: [] for i, (slot, _c) in enumerate(piece) if slot is not None}
    ordered = merge_repl(repl)
    n = len(chars)
    j = 0
    i = 0
    while i < n:
        if j < len(ordered) and i >= ordered[j][0]:
            s, e, tag = ordered[j]
            e = min(e, n)
            target = _target(piece, owner, s, e) if tag else -1
            if target is None:  # seulement des champs vivants : rien ne change / only live fields: nothing changes
                for k in range(i, e):
                    if owner[k] >= 0:
                        streams[owner[k]].append(chars[k])
            elif tag:
                streams[target].append(tag)
            i = max(i, e)
            j += 1
            continue
        k = owner[i]
        if k >= 0:
            streams[k].append(chars[i])
        i += 1
    for k, stream in streams.items():
        slot = piece[k][0]
        value = "".join(stream)
        if (slot.text or "") != value:
            slot.text = value
            if getattr(slot, "tag", None) == W_T:
                slot.set(XML_SPACE, "preserve")


def _target(piece: Piece, owner: list[int], s: int, e: int) -> int | None:
    """Morceau qui reçoit la balise ; None quand l'unité n'a que des résultats de champs vivants (numéro de page) : un
    numéro de page ne tient jamais de donnée personnelle, il ne reçoit pas de balise et reste vivant. Lève
    SamefmtError("file_positions") si aucun morceau ne l'accepte autrement / slot receiving the tag; None when the unit
    only holds live-field results (page number), which never receive a tag and stay live."""
    for k in owner[s:e]:
        if k >= 0 and _accepts(piece[k][0]):
            return k
    for k in owner[e:]:
        if k >= 0 and _accepts(piece[k][0]):
            return k
    for k in reversed(owner[:s]):
        if k >= 0 and _accepts(piece[k][0]):
            return k
    for k, (slot, _c) in enumerate(piece):  # unité sans caractère : premier morceau qui accepte / first accepting slot
        if _accepts(slot):
            return k
    slots = [slot for slot, _c in piece if slot is not None]
    if slots and all(getattr(slot, "locked", False) for slot in slots):
        return None
    raise SamefmtError("file_positions")


def covers_locked(piece: Piece, repl: Sequence[tuple[int, int, str]]) -> bool:
    """Une plage touche-t-elle un caractère non blanc d'un morceau verrouillé (`locked`, résultat d'un champ vivant)
    ou d'un caractère virtuel non blanc / does a range touch a non-blank char of a locked slot (live field result) or
    of a non-blank virtual char."""
    pos = 0
    spans = sorted((s, e) for s, e, _t in repl)
    for slot, ch in piece:
        value = ch if slot is None else (slot.text or "")
        locked = slot is None or bool(getattr(slot, "locked", False))
        if locked and value.strip():
            lo, hi = pos, pos + len(value)
            for s, e in spans:
                if s < hi and lo < e and value[max(s, lo) - lo:min(e, hi) - lo].strip():
                    return True
        pos += len(value)
    return False


# --- Valeurs masquées que protected_md ne montre jamais / masked values protected_md never shows ---------------------

class HiddenValues:
    """Valeurs masquées (≥ MIN_SWEEP_ALNUM lettres ou chiffres) que protected_md ne montre jamais en clair, chacune
    avec la balise de sa première plage dans l'ordre du document ; `masks(text)` les trouve dans un texte (repliées,
    mots entiers, « _ - . » valant des espaces) / masked values protected_md never shows in clear, each with the tag of
    its first range in document order; `masks(text)` finds them in a text."""

    def __init__(self, source_md: str, protected_md: str, spans: Sequence[tuple[int, int, str]]) -> None:
        self._args = (source_md, protected_md, spans)
        self._rx: re.Pattern[str] | None = None
        self._tags: dict[str, str] = {}
        self._ready = False

    def _build(self) -> None:
        self._ready = True
        source_md, protected_md, spans = self._args
        first: dict[str, str] = {}
        values: list[str] = []
        for s, e, tag in sorted(spans, key=lambda r: (r[0], r[1])):
            value = strip_md(source_md[s:e])
            if sum(1 for ch in value if ch.isalnum()) < MIN_SWEEP_ALNUM:
                continue
            key = masking.free_text_key(value)
            if not key or key in first:
                continue
            first[key] = tag
            values.append(value)
        if not values:
            return
        hidden = sweep.relative(values, protected_md, ["\n".join(values)])
        keys = sorted({masking.free_text_key(values[i]) for i in hidden}, key=lambda k: (-len(k), k))
        if not keys:
            return
        self._tags = {k: first[k] for k in keys}
        body = "|".join("[\\s_.\\-]+".join(re.escape(t) for t in k.split(" ")) for k in keys)
        self._rx = re.compile(r"(?<![^\W_])(?:" + body + r")(?![^\W_])")

    def masks(self, text: str) -> list[tuple[int, int, str]]:
        if not self._ready:
            self._build()
        if self._rx is None or not text:
            return []
        folded, origin = masking.fold_with_map(text)
        out: list[tuple[int, int, str]] = []
        for m in self._rx.finditer(folded):
            if m.end() <= m.start():
                continue
            key = masking.free_text_key(m.group())
            tag = self._tags.get(key)
            if tag is None:
                continue
            start, end = extend_to_words(text, origin[m.start()], origin[m.end() - 1] + 1)
            out.append((start, end, tag))
        return out


# --- Les quatre étapes / the four steps --------------------------------------------------------------------------

class Transfer:
    """Étapes 1 à 4 du §2.4 pour un document : `place(piece)` masque le morceau et rend ses ancrages dans
    protected_md (principal d'abord, MAX_ALT_ANCHORS de rechange au plus), ou None s'il ne reste rien du morceau.
    Lève SamefmtError("file_positions") (plage sans balise, champ traversé) ou ("file_unchecked_text") (texte protégé
    introuvable dans protected_md : une erreur de report, jamais une fuite).
    Steps 1-4 of §2.4 for one document: `place(piece)` masks the piece and returns its anchors in protected_md, or
    None when nothing is left of it."""

    def __init__(self, source_md: str, protected_md: str, spans: Iterable[Sequence[Any]]) -> None:
        rows: list[tuple[int, int, str]] = []
        for span in spans:
            s, e, tag = span[0], span[1], span[2]
            if not tag or not isinstance(tag, str) or not masking.TAG_RE.fullmatch(tag):
                raise SamefmtError("file_positions")
            s, e = int(s), int(e)
            if not 0 <= s < e <= len(source_md):
                raise SamefmtError("file_positions")
            rows.append((s, e, tag))
        self.source_md = source_md
        self.protected_md = protected_md
        self.spans = SpanIndex(rows)
        self.src = Aligner(source_md, max_hits=SOURCE_HITS)
        self.dst = Aligner(protected_md)
        self.hidden = HiddenValues(source_md, protected_md, self.spans.spans)
        self.unread = 0
        self.ambiguous = 0
        self.units = 0

    def place(self, piece: Piece) -> tuple[tuple[int, int], ...] | None:
        text = piece_text(piece)
        if not is_unit_text(text):
            # Blanc ou ponctuation seule (le « . » après un appel de note) : jamais une unité, gardé tel quel ; ses
            # occurrences dans le Markdown sont partout, l'union de leurs masques l'effacerait à tort. Un symbole
            # (✡, ☒) est une unité. Whitespace or punctuation only (the "." after a note call): never a unit, kept
            # as is. A symbol is a unit.
            return None
        tkey, torg = key_map(text)
        found = self.src.locate(tkey)
        if not found:  # le convertisseur n'a jamais lu ce texte : retiré / never read by the converter: removed
            rewrite_piece(piece, [(0, len(text), "")])
            self.unread += 1
            return None
        repl = self.src.masks_at(text, tkey, torg, found, self.spans)
        if len(found) > 1:
            self.ambiguous += 1
            repl = merge_repl([*repl, *self.hidden.masks(text)])
        new, nkey = text, tkey
        if repl:
            if covers_locked(piece, repl):
                raise SamefmtError("file_positions")
            rewrite_piece(piece, repl)
            new = piece_text(piece)
            nkey = key_map(new)[0]
        if not nkey or not is_unit_text(new):
            return None  # rien, ou ponctuation seule après le masquage : pas une unité / nothing or punctuation left
        anchors: list[tuple[int, int]] = []
        for pos in self.dst.near_key(nkey, self.spans.project(self.src.origin[found[0]])):
            a = self.dst.range_of(pos, len(nkey))
            # L'ancrage principal est vérifié comme le fera le processus isolé ; les autres viennent de la même clé.
            # The primary anchor is checked as the worker will; the others come from the same key.
            if not anchors and anchor_key(self.protected_md[a[0]:a[1]]) != nkey:
                continue
            anchors.append(a)
        if not anchors:
            raise SamefmtError("file_unchecked_text")
        self.units += 1
        return tuple(anchors[:1 + MAX_ALT_ANCHORS])


def has_key(text: str) -> bool:
    """`bool(anchor_key(text))`, vite : une lettre ou un chiffre suffit / `bool(anchor_key(text))`, fast: one letter or
    digit is enough."""
    return any(ch.isalnum() for ch in text) or bool(anchor_key(text))


def _inert(ch: str) -> bool:
    """Ponctuation (P*), séparateur ou blanc (Z*), caractère de contrôle ou invisible (Cc, Cf) / punctuation,
    separator or blank, control or invisible character."""
    cat = unicodedata.category(ch)
    return cat[0] in "PZ" or cat in ("Cc", "Cf")


def is_unit_text(text: str) -> bool:
    """Un morceau est une unité dès qu'il porte autre chose que de la ponctuation, des blancs ou des caractères
    invisibles : une lettre, un chiffre, mais aussi un symbole (✡, ♿, ☒, lettres cerclées « ⓩ ») qui peut dire une
    donnée de l'article 9 ou épeler un mot. Seule la ponctuation (le « . » après un appel de note, « — ») reste telle
    quelle, jamais alignée (règle commune à Word, PowerPoint et ODF) / a piece is a unit as soon as it holds anything
    but punctuation, blanks or invisible characters: a letter, a digit, and also a symbol (which may state Art. 9 data
    or spell a word). Only punctuation stays as is, never aligned."""
    return any(not _inert(ch) for ch in text)


__all__ = ["PLACEHOLDERS", "PLACEHOLDER_COUNT", "PLACEHOLDER_TEXTS", "SOURCE_HITS", "Aligner",
           "HiddenValues", "Piece", "SpanIndex", "Transfer", "covers_locked", "extend_to_words", "has_key",
           "is_unit_text", "is_word",
           "key_map", "masks_for", "merge_repl", "piece_text", "placeholder_text", "rewrite_piece"]
