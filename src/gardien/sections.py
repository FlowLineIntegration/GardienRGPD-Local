"""Découpage du Markdown protégé en passages / splitting the protected Markdown into passages.

Un passage (section) est l'unité que le modèle local lit et que l'utilisateur décide de masquer. Règles :
- un titre (`#` à `######`) ouvre un passage ;
- les paragraphes (séparés par une ligne vide) sont regroupés jusqu'à ≈ 900 caractères, jamais plus de 1 600 ; un
  paragraphe trop long est coupé en fin de phrase (sinon en fin de ligne, puis sur un espace, jamais dans une balise) ;
- un tableau trop long est coupé par lignes ; chaque morceau répète l'en-tête du tableau dans `text`, mais ses
  positions ne couvrent que ses propres lignes ;
- les marqueurs `<!-- page N -->` donnent la page du début du passage et sont retirés de `text`.
Hors en-tête répété, `text == strip_page_markers(markdown[start:end])`. Les passages se suivent sans se chevaucher et
couvrent tout caractère visible du document.

A passage (section) is the unit the local model reads and the user decides to mask. Headings start a passage;
paragraphs are merged up to ≈ 900 characters, never beyond 1,600 (long ones are cut at sentence ends, else line ends,
else a space, never inside a tag); long tables are cut by rows, each chunk repeating the header in `text` while its
offsets cover its own rows only; `<!-- page N -->` markers give the page of the passage start and are removed from
`text`. Except for a repeated header, `text == strip_page_markers(markdown[start:end])`. Passages follow each other
without overlap and cover every visible character of the document.
"""

from __future__ import annotations

import bisect
import re
from dataclasses import asdict, dataclass

SOFT_MAX = 900
HARD_MAX = 1600
_MIN_PIECE = 200  # un morceau coupé fait au moins ceci / a cut piece is at least this long
_MAX_HEADING = 300  # au-delà, un « titre » est traité comme un paragraphe / beyond, a "heading" is a paragraph

PAGE_RE = re.compile(r"<!--\s*page\s+(\d{1,6})\s*-->", re.IGNORECASE)
# Marqueur seul sur sa ligne : retiré avec sa fin de ligne / own-line marker: removed with its line end.
_PAGE_LINE_RE = re.compile(r"^[ \t]*<!--\s*page\s+\d{1,6}\s*-->[ \t]*(?:\r?\n|$)", re.IGNORECASE | re.MULTILINE)
_HEADING_RE = re.compile(r"^[ ]{0,3}(#{1,6})(?:[ \t]+(.*?))?[ \t]*$")
_TABLE_LINE_RE = re.compile(r"^[ \t]*\|")
_TABLE_SEP_RE = re.compile(r"^[ \t]*\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)*\|?[ \t]*$")
_FENCE_RE = re.compile(r"^[ ]{0,3}(`{3,}|~{3,})")
_TAG_RE = re.compile(r"\[[A-Z][A-Z0-9_]*[A-Z0-9]_[1-9][0-9]{0,6}\]")
_SENTENCE_END_RE = re.compile(r"[.!?…;:][\"'»”)\]]*(?=\s)")
_SPACE_RE = re.compile(r"\s+")


@dataclass
class Section:
    id: str
    index: int
    start: int
    end: int
    text: str
    heading: str | None
    page: int | None

    def to_dict(self) -> dict:
        return asdict(self)


def strip_page_markers(text: str) -> str:
    """Retire les marqueurs de page (et la fin de ligne d'un marqueur seul) / removes page markers."""
    return PAGE_RE.sub("", _PAGE_LINE_RE.sub("", text))


@dataclass
class _Block:
    kind: str  # "heading" | "para" | "table"
    start: int
    end: int
    title: str | None = None
    rows: list[tuple[int, int]] | None = None


@dataclass
class _Piece:
    start: int
    end: int
    prefix: str = ""  # en-tête de tableau répété / repeated table header
    alone: bool = False  # ne se fusionne pas / never merged


def _lines(md: str) -> list[tuple[int, int, str]]:
    """(début, fin du contenu, contenu) de chaque ligne / (start, content end, content) of each line."""
    out: list[tuple[int, int, str]] = []
    pos = 0
    n = len(md)
    while pos < n:
        nl = md.find("\n", pos)
        end = n if nl < 0 else nl
        content_end = end - 1 if end > pos and md[end - 1] == "\r" else end
        out.append((pos, content_end, md[pos:content_end]))
        pos = n if nl < 0 else nl + 1
    return out


def _blocks(md: str) -> list[_Block]:
    blocks: list[_Block] = []
    para: list[int] | None = None  # [start, end]
    table: list[tuple[int, int]] | None = None
    fence: tuple[str, int] | None = None  # (caractère, longueur) / (char, length)

    def close_para() -> None:
        nonlocal para
        if para is not None:
            blocks.append(_Block("para", para[0], para[1]))
            para = None

    def close_table() -> None:
        nonlocal table
        if table is None:
            return
        rows = table
        table = None
        if len(rows) >= 2 and _TABLE_SEP_RE.match(_content(rows[1])):
            blocks.append(_Block("table", rows[0][0], rows[-1][1], rows=rows))
        else:  # des « | » sans ligne de séparation : un simple paragraphe / pipes without separator: a paragraph
            blocks.append(_Block("para", rows[0][0], rows[-1][1]))

    def _content(row: tuple[int, int]) -> str:
        return md[row[0]:row[1]]

    for start, end, content in _lines(md):
        if fence is not None:  # bloc de code : tout jusqu'à la clôture / code block: everything up to the closing fence
            assert para is not None
            para[1] = end
            m = _FENCE_RE.match(content)
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1] and not content.strip(" `~"):
                fence = None
                close_para()
            continue
        stripped = content.strip()
        if not stripped:
            close_para()
            close_table()
            continue
        if PAGE_RE.fullmatch(stripped):
            close_para()
            close_table()
            continue
        m = _FENCE_RE.match(content)
        if m:
            close_table()
            close_para()
            para = [start, end]
            fence = (m.group(1)[0], len(m.group(1)))
            continue
        m = _HEADING_RE.match(content)
        if m and len(content) <= _MAX_HEADING:
            close_para()
            close_table()
            title = (m.group(2) or "").strip()
            title = re.sub(r"[ \t]+#+$", "", title).strip()
            blocks.append(_Block("heading", start, end, title=strip_page_markers(title).strip() or None))
            continue
        if _TABLE_LINE_RE.match(content):
            close_para()
            if table is None:
                table = []
            table.append((start, end))
            continue
        close_table()
        if para is None:
            para = [start, end]
        else:
            para[1] = end
    close_para()
    close_table()
    return blocks


class _Tags:
    """Balises d'un bloc, pour ne jamais couper dedans / a block's tags, never cut inside one."""

    def __init__(self, md: str, start: int, end: int) -> None:
        spans = [(m.start(), m.end()) for m in _TAG_RE.finditer(md, max(0, start - 40), min(len(md), end + 40))]
        self.starts = [s for s, _e in spans]
        self.ends = [e for _s, e in spans]

    def inside(self, pos: int) -> tuple[int, int] | None:
        i = bisect.bisect_right(self.starts, pos) - 1
        if i >= 0 and self.starts[i] < pos < self.ends[i]:
            return self.starts[i], self.ends[i]
        return None


def _split_span(md: str, start: int, end: int, limit: int = HARD_MAX, target: int = SOFT_MAX) -> list[_Piece]:
    """Coupe [start, end) en morceaux ≤ `limit` / cuts [start, end) into pieces ≤ `limit`."""
    pieces: list[_Piece] = []
    tags = _Tags(md, start, end)
    s = start
    while end - s > limit:
        lo, hi = s + _MIN_PIECE, s + limit
        aim = s + target
        cut = -1
        for finder in (_newline_cuts, _sentence_cuts, _space_cuts):
            candidates = [c for c in finder(md, lo, hi) if tags.inside(c) is None]
            if candidates:
                cut = min(candidates, key=lambda c: (abs(c - aim), c))
                break
        if cut < 0:  # aucun espace : coupe franche hors balise / no space at all: hard cut outside tags
            cut = hi
            tag = tags.inside(cut)
            if tag is not None:
                cut = tag[0] if tag[0] > s else tag[1]
        piece_end = cut
        while piece_end > s and md[piece_end - 1].isspace():
            piece_end -= 1
        if piece_end > s:
            pieces.append(_Piece(s, piece_end))
        nxt = cut
        while nxt < end and md[nxt].isspace():
            nxt += 1
        s = nxt
    if s < end:
        pieces.append(_Piece(s, end))
    return pieces


def _newline_cuts(md: str, lo: int, hi: int) -> list[int]:
    out = []
    pos = md.find("\n", lo, hi)
    while pos >= 0:
        out.append(pos)
        pos = md.find("\n", pos + 1, hi)
    return out


def _sentence_cuts(md: str, lo: int, hi: int) -> list[int]:
    return [m.end() for m in _SENTENCE_END_RE.finditer(md, lo, hi)]


def _space_cuts(md: str, lo: int, hi: int) -> list[int]:
    return [m.start() for m in _SPACE_RE.finditer(md, lo, hi)]


def _table_pieces(md: str, block: _Block) -> list[_Piece]:
    rows = block.rows or []
    if block.end - block.start <= HARD_MAX:
        return [_Piece(block.start, block.end)]
    if rows[1][1] - rows[0][0] > HARD_MAX:  # en-tête géant : coupé comme un paragraphe / giant header: as a paragraph
        return [_Piece(p.start, p.end, alone=True) for p in _split_span(md, block.start, block.end)]
    header = md[rows[0][0]:rows[1][1]]
    repeat = len(header) <= HARD_MAX // 2
    budget = HARD_MAX - (len(header) + 1 if repeat else 0)
    pieces: list[_Piece] = []
    body = rows[2:]
    # Premier morceau : en-tête d'origine + lignes / first chunk: the original header + rows.
    first_start, first_end = rows[0][0], rows[1][1]
    i = 0
    while i < len(body) and body[i][1] - first_start <= HARD_MAX:
        first_end = body[i][1]
        i += 1
    pieces.append(_Piece(first_start, first_end, alone=True))
    while i < len(body):
        row_s, row_e = body[i]
        if row_e - row_s > budget:  # ligne géante : coupée comme un paragraphe / giant row: cut like a paragraph
            pieces.extend(_Piece(p.start, p.end, alone=True) for p in _split_span(md, row_s, row_e))
            i += 1
            continue
        chunk_end = row_e
        i += 1
        while i < len(body) and body[i][1] - row_s <= budget:
            chunk_end = body[i][1]
            i += 1
        pieces.append(_Piece(row_s, chunk_end, prefix=header + "\n" if repeat else "", alone=True))
    return pieces


def split_sections(markdown: str) -> list[Section]:
    """Passages du document, dans l'ordre / the document's passages, in order."""
    md = markdown or ""
    markers = [(m.start(), int(m.group(1))) for m in PAGE_RE.finditer(md)]
    marker_pos = [p for p, _n in markers]

    def page_at(pos: int) -> int | None:
        i = bisect.bisect_right(marker_pos, pos) - 1
        return markers[i][1] if i >= 0 else None

    groups: list[dict] = []  # {start, end, prefix, heading, has_content, alone}
    current: dict | None = None
    heading: str | None = None

    def flush() -> None:
        nonlocal current
        if current is not None:
            groups.append(current)
            current = None

    for block in _blocks(md):
        if block.kind == "heading":
            flush()
            heading = block.title
            current = {"start": block.start, "end": block.end, "prefix": "", "heading": heading,
                       "has_content": False, "alone": False}
            continue
        if block.kind == "table":
            pieces = _table_pieces(md, block)
        elif block.end - block.start > HARD_MAX:
            pieces = _split_span(md, block.start, block.end)
        else:
            pieces = [_Piece(block.start, block.end)]
        for piece in pieces:
            if current is not None and not piece.prefix and not current["alone"]:
                limit = SOFT_MAX if current["has_content"] else HARD_MAX
                if piece.end - current["start"] <= limit:
                    current["end"] = piece.end
                    current["has_content"] = True
                    current["alone"] = piece.alone
                    continue
            flush()
            current = {"start": piece.start, "end": piece.end, "prefix": piece.prefix, "heading": heading,
                       "has_content": True, "alone": piece.alone or bool(piece.prefix)}
    flush()

    sections: list[Section] = []
    for g in groups:
        body = strip_page_markers(md[g["start"]:g["end"]])
        if not body.strip():
            continue
        index = len(sections)
        sections.append(Section(id=f"s{index + 1:04d}", index=index, start=g["start"], end=g["end"],
                                text=g["prefix"] + body, heading=g["heading"], page=page_at(g["start"])))
    return sections
