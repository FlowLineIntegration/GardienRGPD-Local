"""Word (.docx) en texte seul, fait du Markdown de Gardien / text-only Word file made from Gardien's Markdown.

Signature : `build(markdown: str, *, lang: str) -> bytes`. Signature: `build(markdown: str, *, lang: str) -> bytes`.

Le fichier est fait de la version protégée (ou finale) seule : jamais de l'original, aucun fichier lu, rien d'autre que
le texte que l'utilisateur a relu. Titres, paragraphes, gras, italique, listes, tableaux, citations et marques de page
(`<!-- page N -->` → saut de page) sont repris ; les balises [XXX_n] restent telles quelles ; les liens deviennent du
texte (« libellé (adresse) »), comme dans la fenêtre ; aucun lien cliquable, aucune image. Le reste est du texte, les
échappements « \\* » retirés. Le paquet ne garde que [Content_Types], _rels/.rels, le document, les styles, la
numérotation, les réglages (nettoyés : ni identifiants de révision ni document d'origine, et « retirer les informations
personnelles » posé pour Word), la table des polices, le thème et les relations du document ; ni propriétés (le modèle
de python-docx écrit « python-docx » comme auteur), ni customXml, ni miniature. Horodatages fixes : même texte, mêmes
octets. Toute erreur devient `WordExportError` (code `docx_export_failed`, HTTP 409, message bilingue).

The file is made from the protected (or final) version only: never from the original, no file is read, nothing but the
text the user reviewed. Headings, paragraphs, bold, italic, lists, tables, quotes and page markers (page breaks) are
kept; [XXX_n] tags stay as they are; links become text ("label (address)"), as in the window; no clickable link, no
image. Anything else is text, backslash escapes removed. The package keeps only [Content_Types], _rels/.rels, the
document, styles, numbering, settings (cleaned: no revision ids, no source template, and Word's "remove personal
information" set), the font table, the theme and the document relationships; no properties (python-docx's template
writes "python-docx" as the author), no customXml, no thumbnail. Fixed timestamps: same text, same bytes. Any error
becomes `WordExportError` (code `docx_export_failed`, HTTP 409, bilingual message).

Le lecteur Markdown (`parse`, `inline_runs`) est aussi celui de `pdfexport` : il suit celui de la fenêtre
(frontend/src/lib/markdown.ts), pour que le fichier montre ce que l'utilisateur a relu.
The Markdown reader (`parse`, `inline_runs`) is shared with `pdfexport`: it follows the window's reader, so the file
shows what the user reviewed.
"""

from __future__ import annotations

import bisect
import io
import logging
import re
import zipfile
from dataclasses import dataclass

log = logging.getLogger("gardien.wordexport")

NNBSP = chr(0x202F)  # espace fine insécable / narrow no-break space
MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MAX_CHARS = 20_000_000  # texte au-delà : refus clair plutôt qu'une attente sans fin / beyond: a clear refusal
MAX_TABLE_CELLS = 300_000  # cellules de tableau au plus / table cells at most
MAX_DEPTH = 16  # imbrication des citations, listes et emphases / nesting of quotes, lists and emphasis

FAILED_FR = "Le fichier Word n’a pas pu être créé. Exportez le texte (.md ou .txt)."
FAILED_EN = "The Word file could not be created. Export the text (.md or .txt)."
TOO_LONG_FR = (f"Le document est trop long pour un fichier Word en texte seul{NNBSP}: exportez le texte (.md ou "
               ".txt).")
TOO_LONG_EN = "The document is too long for a text-only Word file: export the text (.md or .txt)."


class WordExportError(Exception):
    """Export Word impossible, message bilingue sans donnée du document / Word export failed, bilingual message
    without document data."""

    code = "docx_export_failed"
    http_status = 409

    def __init__(self, fr: str = FAILED_FR, en: str = FAILED_EN) -> None:
        super().__init__(f"{fr} / {en}")
        self.fr = fr
        self.en = en


# --- Lecteur Markdown / Markdown reader ------------------------------------------------------------------------

TAG_RE = re.compile(r"\[([A-Z][A-Z0-9_]*[A-Z0-9])_([1-9][0-9]{0,6})\]")
_HEADING_RE = re.compile(r" {0,3}(#{1,6})(?:[ \t]+|$)")
_CLOSING_HASHES_RE = re.compile(r"[ \t]+#+[ \t]*$")
_HR_RE = re.compile(r" {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$")
_FENCE_RE = re.compile(r" {0,3}(`{3,}|~{3,})")
_QUOTE_RE = re.compile(r" {0,3}> ?")
_LIST_RE = re.compile(r"( *)([-*+]|\d{1,9}[.)])([ \t]+|$)")
_LIST_START_RE = re.compile(r" {0,3}([-*+]|1[.)])[ \t]+\S")
_PAGE_RE = re.compile(r"\s*<!--\s*page\s+(\d{1,9})\s*-->\s*$", re.IGNORECASE)
_TABLE_SEP_RE = re.compile(r"\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$")
_BR_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)
_PUNCT = frozenset("!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~")
# Caractères refusés par XML 1.0 (contrôles, demi-codets, non-caractères) / characters XML 1.0 refuses.
_NOT_XML_RE = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f" + chr(0xD800) + "-" + chr(0xDFFF) + chr(0xFFFE) + chr(0xFFFF)
                         + "]")
REPLACEMENT = chr(0xFFFD)  # caractère de remplacement / replacement character


@dataclass(frozen=True, slots=True)
class Run:
    """Morceau de texte d'un même style ; `br` : saut de ligne / text piece of one style; `br`: line break."""

    text: str
    bold: bool = False
    italic: bool = False
    code: bool = False
    br: bool = False


Runs = tuple[Run, ...]


@dataclass(frozen=True, slots=True)
class Heading:
    level: int
    runs: Runs


@dataclass(frozen=True, slots=True)
class Para:
    runs: Runs


@dataclass(frozen=True, slots=True)
class ListBlock:
    ordered: bool
    start: int
    delim: str  # "." ou / or ")" ; "" pour une liste à puces / for a bullet list
    items: tuple[tuple[object, ...], ...]  # blocs de chaque élément / blocks of each item


@dataclass(frozen=True, slots=True)
class Table:
    align: tuple[str | None, ...]  # "left" | "center" | "right" | None par colonne / per column
    header: tuple[Runs, ...]
    rows: tuple[tuple[Runs, ...], ...]


@dataclass(frozen=True, slots=True)
class Quote:
    blocks: tuple[object, ...]


@dataclass(frozen=True, slots=True)
class Code:
    text: str


@dataclass(frozen=True, slots=True)
class Rule:
    pass


@dataclass(frozen=True, slots=True)
class PageBreak:
    n: int


def clean_text(text: str) -> str:
    """Fins de ligne LF ; contrôles (sauf tabulation et saut de ligne) en espace, demi-codets en U+FFFD / LF line ends;
    controls (tab and newline aside) become a space, lone surrogates U+FFFD."""
    text = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    return _NOT_XML_RE.sub(lambda m: REPLACEMENT if ord(m.group(0)) >= 0xD800 else " ", text)


def _at(text: str, i: int) -> str | None:
    return text[i] if 0 <= i < len(text) else None


def _is_space(c: str | None) -> bool:
    return c is None or c.isspace()


def _is_word(c: str | None) -> bool:
    return c is not None and c.isalnum()


class _Inline:
    """Éléments en ligne d'un texte, comme `parseInline` de la fenêtre / inline elements, as the window's reader.

    Chaque recherche (crochet, parenthèse, accents graves, délimiteur d'emphase) est en temps quasi constant : un
    paragraphe d'un million de caractères reste linéaire. Every lookup is near constant time: a one-million-character
    paragraph stays linear."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.no_close: dict[tuple[str, int], int] = {}  # (délimiteur, fin) → aucun fermant à partir d'ici
        self.no_fence: dict[str, int] = {}  # accents graves → aucun fermant à partir d'ici / no closing from here
        self._positions: dict[str, list[int]] = {}

    def next_of(self, ch: str, frm: int, to: int) -> int:
        """Première position de `ch` dans [frm, to), ou -1 / first position of `ch` in [frm, to), or -1."""
        positions = self._positions.get(ch)
        if positions is None:
            positions = self._positions[ch] = [m.start() for m in re.finditer(re.escape(ch), self.text)]
        k = bisect.bisect_left(positions, frm)
        return positions[k] if k < len(positions) and positions[k] < to else -1

    def fence_end(self, fence: str, frm: int) -> int:
        """Fin d'un code en ligne : même nombre d'accents graves, ni plus ni moins / closing backtick run."""
        if frm >= self.no_fence.get(fence, len(self.text) + 1):
            return -1
        text, n = self.text, len(fence)
        j = text.find(fence, frm)
        while j >= 0 and _at(text, j + n) == "`":
            j = text.find(fence, j + n + 1)
        if j < 0:
            self.no_fence[fence] = min(frm, self.no_fence.get(fence, frm))
        return j

    def closing(self, frm: int, to: int, delim: str) -> int:
        """Position du délimiteur fermant, ou -1 ; une recherche vaine n'est jamais refaite plus loin (pas de coût
        quadratique) / closing delimiter, or -1; a failed search is never redone further on (no quadratic cost)."""
        key = (delim, to)
        if frm >= self.no_close.get(key, to + 1):
            return -1
        text, k, ch = self.text, len(delim), delim[0]
        j = frm
        while j <= to - k:
            c = text[j]
            if c == "\\":
                j += 2
                continue
            if (c == ch and text.startswith(delim, j) and _at(text, j + k) != ch and _at(text, j - 1) != ch
                    and not _is_space(_at(text, j - 1)) and not (ch == "_" and _is_word(_at(text, j + k)))):
                return j
            j += 1
        self.no_close[key] = min(frm, self.no_close.get(key, frm))
        return -1

    def parse(self, frm: int, to: int, bold: bool, italic: bool, depth: int, out: list[Run]) -> None:
        text = self.text
        buf: list[str] = []

        def flush() -> None:
            if buf:
                out.append(Run("".join(buf).replace("\n", " "), bold, italic))
                buf.clear()

        i = frm
        while i < to:
            ch = text[i]
            if ch == "[":
                m = TAG_RE.match(text, i, to)
                if m:
                    buf.append(m.group(0))  # balise : jamais coupée ni interprétée / tag: never cut nor parsed
                    i = m.end()
                    continue
            if ch == "\\" and i + 1 < to and text[i + 1] in _PUNCT:
                buf.append(text[i + 1])
                i += 2
                continue
            if ch == "\\" and i + 1 < to and text[i + 1] == "\n":
                flush()
                out.append(Run("", br=True))
                i += 2
                continue
            if (ch == "[" or (ch == "!" and _at(text, i + 1) == "[")) and depth < MAX_DEPTH:
                start = i + 1 if ch == "!" else i
                close = self.next_of("]", start + 1, to)
                if close > 0 and _at(text, close + 1) == "(":
                    end = self.next_of(")", close + 2, to)
                    url = re.sub(r' "[^"]*"$', "", text[close + 2:end].strip()) if end > 0 else ""
                    if end > 0 and not re.search(r"\s", url):
                        flush()
                        if ch == "!":
                            buf.append("[")
                            flush()
                        self.parse(start + 1, close, bold, italic, depth + 1, out)
                        if ch == "!":
                            buf.append("]")
                        elif url:
                            buf.append(f" ({url})")  # adresse en texte, jamais cliquable / address as text
                        i = end + 1
                        continue
            if ch == "`":
                n = 1
                while _at(text, i + n) == "`":
                    n += 1
                fence = "`" * n
                j = self.fence_end(fence, i + n)
                if 0 <= j < to:
                    flush()
                    out.append(Run(text[i + n:j].replace("\n", " "), bold, italic, code=True))
                    i = j + n
                    continue
                buf.append(fence)
                i += n
                continue
            if ch in "*_":
                n = 1
                while _at(text, i + n) == ch and n < 3:
                    n += 1
                left_ok = not _is_space(_at(text, i + n)) and not (ch == "_" and _is_word(_at(text, i - 1)))
                if left_ok and depth < MAX_DEPTH:
                    close = self.closing(i + n + 1, to, ch * n)
                    if close > 0:
                        flush()
                        self.parse(i + n, close, bold or n >= 2, italic or n != 2, depth + 1, out)
                        i = close + n
                        continue
                buf.append(ch * n)
                i += n
                continue
            if ch == "<":
                m = _BR_RE.match(text, i, min(to, i + 6))
                if m:
                    flush()
                    out.append(Run("", br=True))
                    i = m.end()
                    continue
            if ch == "\n" and _at(text, i - 1) == " " and _at(text, i - 2) == " ":
                flush()
                out.append(Run("", br=True))
                i += 1
                continue
            buf.append(ch)
            i += 1
        flush()


def inline_runs(text: str) -> Runs:
    """Morceaux stylés d'un texte en ligne, voisins de même style joints / styled pieces, same-style neighbours
    joined."""
    raw: list[Run] = []
    _Inline(text).parse(0, len(text), False, False, 0, raw)
    out: list[Run] = []
    for run in raw:
        if not run.br and not run.text:
            continue
        last = out[-1] if out else None
        if (last is not None and not run.br and not last.br
                and (last.bold, last.italic, last.code) == (run.bold, run.italic, run.code)):
            out[-1] = Run(last.text + run.text, run.bold, run.italic, run.code)
        else:
            out.append(run)
    while out and out[-1].br:
        out.pop()
    return tuple(out)


def runs_text(runs: Runs) -> str:
    """Texte montré d'une suite de morceaux (saut de ligne : « \\n ») / shown text of runs (line break: newline)."""
    return "".join("\n" if r.br else r.text for r in runs)


def _blank(line: str | None) -> bool:
    return line is None or not line.strip()


def _is_table_start(lines: list[str], i: int) -> bool:
    return (i + 1 < len(lines) and "|" in lines[i] and "-" in lines[i + 1]
            and _TABLE_SEP_RE.fullmatch(lines[i + 1]) is not None)


def _starts_block(lines: list[str], i: int) -> bool:
    t = lines[i]
    return bool(_HEADING_RE.match(t) or _HR_RE.fullmatch(t) or _FENCE_RE.match(t) or _QUOTE_RE.match(t)
                or _PAGE_RE.fullmatch(t) or _LIST_START_RE.match(t) or _is_table_start(lines, i))


def _table_cells(line: str) -> list[str]:
    """Cellules d'une ligne de tableau, barres échappées respectées / cells of a table row, escaped pipes kept."""
    cells: list[str] = []
    lead = len(line) - len(line.lstrip())
    start = i = lead + 1 if _at(line, lead) == "|" else 0
    while i <= len(line):
        if i == len(line) or (line[i] == "|" and _at(line, i - 1) != "\\"):
            raw = line[start:i]
            if not (i == len(line) and not raw.strip() and cells):
                cells.append(raw.strip())
            start = i + 1
        i += 1
    return cells


def _align(sep: str) -> tuple[str | None, ...]:
    out: list[str | None] = []
    for c in _table_cells(sep):
        if c.startswith(":") and c.endswith(":") and len(c) > 1:
            out.append("center")
        elif c.endswith(":"):
            out.append("right")
        elif c.startswith(":"):
            out.append("left")
        else:
            out.append(None)
    return tuple(out)


def _parse_list(lines: list[str], start: int, depth: int) -> tuple[ListBlock, int]:
    first = _LIST_RE.match(lines[start])
    assert first is not None
    indent = len(first[1])
    ordered = first[2][0].isdigit()
    start_num = int(first[2][:-1]) if ordered else 1
    delim = first[2][-1] if ordered else ""
    items: list[list[str]] = []
    cur: list[str] | None = None
    content_indent = indent + len(first[2]) + 1
    i = start
    while i < len(lines):
        line = lines[i]
        if _blank(line):
            j = i + 1
            while j < len(lines) and _blank(lines[j]):
                j += 1
            if j >= len(lines):
                break
            nxt = lines[j]
            nm = _LIST_RE.match(nxt)
            next_indent = len(nxt) - len(nxt.lstrip())
            if (nm and len(nm[1]) == indent and nm[2][0].isdigit() == ordered) or next_indent >= content_indent:
                if cur is not None:
                    cur.append("")
                i += 1
                continue
            break
        m = _LIST_RE.match(line)
        line_indent = len(line) - len(line.lstrip())
        if m and len(m[1]) == indent:
            if m[2][0].isdigit() != ordered:
                break
            content_indent = indent + len(m[2]) + max(1, len(m[3]))
            cur = [line[m.end():]]
            items.append(cur)
        elif cur is not None and line_indent >= min(content_indent, indent + 2):
            cur.append(line[min(line_indent, content_indent):])
        elif cur is not None and m is None and not _starts_block(lines, i):
            cur.append(line.strip())  # continuation paresseuse / lazy continuation
        else:
            break
        i += 1
    block = ListBlock(ordered, start_num, delim, tuple(tuple(_parse_lines(it, depth + 1)) for it in items))
    return block, max(i, start + 1)


def _parse_lines(lines: list[str], depth: int = 0) -> list[object]:
    out: list[object] = []
    i, n = 0, len(lines)
    nested_ok = depth < MAX_DEPTH  # au-delà, citations et listes sont du texte / beyond, quotes and lists are text
    while i < n:
        t = lines[i]
        if _blank(t):
            i += 1
            continue
        page = _PAGE_RE.fullmatch(t)
        if page:
            out.append(PageBreak(int(page[1])))
            i += 1
            continue
        h = _HEADING_RE.match(t)
        if h:
            content = t[h.end():]
            closing = _CLOSING_HASHES_RE.search(content)
            if closing:
                content = content[:closing.start()]
            out.append(Heading(len(h[1]), inline_runs(content.rstrip())))
            i += 1
            continue
        if _HR_RE.fullmatch(t):
            out.append(Rule())
            i += 1
            continue
        fence = _FENCE_RE.match(t)
        if fence:
            body: list[str] = []
            i += 1
            while i < n and not lines[i].lstrip().startswith(fence[1]):
                body.append(lines[i])
                i += 1
            i += 1
            out.append(Code("\n".join(body)))
            continue
        if nested_ok and _QUOTE_RE.match(t):
            inner: list[str] = []
            while i < n and not _blank(lines[i]):
                m = _QUOTE_RE.match(lines[i])
                if m:
                    inner.append(lines[i][m.end():])
                elif inner:
                    inner.append(lines[i])
                else:
                    break
                i += 1
            out.append(Quote(tuple(_parse_lines(inner, depth + 1))))
            continue
        if _is_table_start(lines, i):
            header = tuple(inline_runs(c) for c in _table_cells(t))
            align = _align(lines[i + 1])
            i += 2
            rows: list[tuple[Runs, ...]] = []
            while i < n and not _blank(lines[i]) and "|" in lines[i]:
                if _PAGE_RE.fullmatch(lines[i]):
                    break
                rows.append(tuple(inline_runs(c) for c in _table_cells(lines[i])))
                i += 1
            out.append(Table(align, header, tuple(rows)))
            continue
        m = _LIST_RE.match(t)
        if nested_ok and m and t[m.end():].strip():
            block, i = _parse_list(lines, i, depth)
            out.append(block)
            continue
        para = [t.strip()]
        i += 1
        while i < n and not _blank(lines[i]) and not _starts_block(lines, i):
            para.append(lines[i].strip())
            i += 1
        out.append(Para(inline_runs("\n".join(para))))
    return out


def parse(markdown: str) -> list[object]:
    """Blocs du Markdown de Gardien (Heading, Para, ListBlock, Table, Quote, Code, Rule, PageBreak) / blocks."""
    return _parse_lines(clean_text(markdown).split("\n"))


def table_cells(blocks: list[object]) -> int:
    """Nombre de cellules des tableaux, citations et listes comprises / number of table cells, nested ones included."""
    total = 0
    for b in blocks:
        if isinstance(b, Table):
            total += len(b.header) + sum(len(r) for r in b.rows)
        elif isinstance(b, Quote):
            total += table_cells(list(b.blocks))
        elif isinstance(b, ListBlock):
            total += sum(table_cells(list(item)) for item in b.items)
    return total


# --- Word ---------------------------------------------------------------------------------------------------------

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PR_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
_OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
# Parties gardées : (chemin, type de relation depuis le document, type de contenu) / kept parts.
KEPT_PARTS = (
    ("word/styles.xml", _OFFICE + "styles",
     "application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"),
    ("word/numbering.xml", _OFFICE + "numbering",
     "application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"),
    ("word/settings.xml", _OFFICE + "settings",
     "application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"),
    ("word/fontTable.xml", _OFFICE + "fontTable",
     "application/vnd.openxmlformats-officedocument.wordprocessingml.fontTable+xml"),
    ("word/theme/theme1.xml", _OFFICE + "theme", "application/vnd.openxmlformats-officedocument.theme+xml"),
)
MAIN_PART = "word/document.xml"
MAIN_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
# Réglages retirés (comme pour le fichier dans son format) / settings removed (as for the same-format file).
_SETTINGS_DROP = ("attachedTemplate", "mailMerge", "docVars", "rsids", "saveThroughXslt", "attachedSchema",
                  "trackRevisions", "documentProtection", "writeProtection", "savePreviewPicture", "proofState",
                  "removePersonalInformation", "removeDateAndTime")
MAX_COLUMNS = 63  # colonnes d'un tableau Word au plus ; au-delà, tableaux successifs / Word's column limit
PAGE_W, PAGE_H, MARGIN = 11906, 16838, 1418  # A4, marges de 2,5 cm (vingtièmes de point) / A4, 2.5 cm margins
TEXT_W = PAGE_W - 2 * MARGIN
_LANG = {"fr": "fr-FR", "en": "en-GB"}
_BULLETS = (chr(0x2022), chr(0x2013))  # • puis – en alternance / alternating • and –
ZIP_DATE = (1980, 1, 1, 0, 0, 0)


def _w(tag: str) -> str:
    return f"{{{W_NS}}}{tag}"


def _esc(text: str) -> str:
    """Texte d'un élément XML échappé (le texte est déjà nettoyé par `clean_text`) / XML element text, escaped."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


_CODE_FONT = '<w:rFonts w:ascii="Consolas" w:hAnsi="Consolas" w:cs="Consolas"/>'
_PAGE_BREAK = '<w:p><w:r><w:br w:type="page"/></w:r></w:p>'


class _Writer:
    """Corps du document écrit en texte WordprocessingML, lu en une fois (rapide même pour un grand tableau) ; seule
    la numérotation est modifiée en éléments. Document body written as WordprocessingML text, parsed once (fast even
    for a large table); only the numbering part is edited as elements."""

    def __init__(self, numbering, etree) -> None:
        self.etree = etree
        self.numbering = numbering
        self.parts: list[str] = []
        self.abstract: dict[str, int] = {}
        ids = [int(e.get(_w("abstractNumId"))) for e in numbering.iter(_w("abstractNum"))]
        self.next_abstract = max(ids, default=-1) + 1
        nums = [int(e.get(_w("numId"))) for e in numbering.iter(_w("num"))]
        self.next_num = max(nums, default=0) + 1
        self.pending_break = False
        self.emitted = False

    # -- éléments de la numérotation / numbering elements --
    def el(self, parent, tag: str, **attrs: object):
        node = self.etree.SubElement(parent, _w(tag))
        for k, v in attrs.items():
            node.set(_w(k), str(v))
        return node

    def add(self, xml: str) -> None:
        """Bloc ajouté au corps ; un saut de page en attente d'abord / block added to the body; a pending page break
        first."""
        if self.pending_break and self.emitted:
            self.parts.append(_PAGE_BREAK)
        self.pending_break = False
        self.parts.append(xml)
        self.emitted = True

    def document_xml(self) -> bytes:
        """word/document.xml entier : les blocs, puis la page A4 et ses marges / the whole main part: the blocks,
        then the A4 page and its margins."""
        if not self.emitted:
            self.add("<w:p/>")
        return (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:document xmlns:w="{W_NS}"><w:body>'
                f'{"".join(self.parts)}<w:sectPr><w:pgSz w:w="{PAGE_W}" w:h="{PAGE_H}"/><w:pgMar w:top="{MARGIN}" '
                f'w:right="{MARGIN}" w:bottom="{MARGIN}" w:left="{MARGIN}" w:header="709" w:footer="709" '
                'w:gutter="0"/><w:cols w:space="720"/><w:docGrid w:linePitch="360"/></w:sectPr></w:body>'
                "</w:document>").encode()

    def paragraph(self, runs: Runs, *, style: str | None = None, num: tuple[int, int] | None = None,
                  indent: int | None = None, jc: str | None = None, border: bool = False, bold: bool = False) -> str:
        ppr = []
        if style:
            ppr.append(f'<w:pStyle w:val="{style}"/>')
        if num:
            ppr.append(f'<w:numPr><w:ilvl w:val="{num[0]}"/><w:numId w:val="{num[1]}"/></w:numPr>')
        if border:
            ppr.append('<w:pBdr><w:bottom w:val="single" w:sz="6" w:space="1" w:color="auto"/></w:pBdr>')
        if indent is not None:
            ppr.append(f'<w:ind w:left="{indent}"/>')
        if jc:
            ppr.append(f'<w:jc w:val="{jc}"/>')
        out = ["<w:p>"]
        if ppr:
            out.append(f"<w:pPr>{''.join(ppr)}</w:pPr>")
        out.extend(self.run(r, bold=bold) for r in runs if r.br or r.text)
        out.append("</w:p>")
        return "".join(out)

    @staticmethod
    def run(run: Run, *, bold: bool = False) -> str:
        rpr = ""
        if run.code or run.bold or bold or run.italic:
            rpr = (f"<w:rPr>{_CODE_FONT if run.code else ''}{'<w:b/>' if run.bold or bold else ''}"
                   f"{'<w:i/>' if run.italic else ''}</w:rPr>")
        if run.br:
            return f"<w:r>{rpr}<w:br/></w:r>"
        body = "<w:tab/>".join(f'<w:t xml:space="preserve">{_esc(piece)}</w:t>' if piece else ""
                               for piece in run.text.split("\t"))
        return f"<w:r>{rpr}{body}</w:r>"

    # -- numérotation / numbering --
    def _abstract_for(self, kind: str) -> int:
        if kind in self.abstract:
            return self.abstract[kind]
        aid = self.next_abstract
        self.next_abstract += 1
        node = self.etree.Element(_w("abstractNum"))
        node.set(_w("abstractNumId"), str(aid))
        self.el(node, "multiLevelType", val="hybridMultilevel")
        for lvl in range(9):
            level = self.el(node, "lvl", ilvl=lvl)
            self.el(level, "start", val=1)
            if kind == "bullet":
                self.el(level, "numFmt", val="bullet")
                self.el(level, "lvlText", val=_BULLETS[lvl % 2])
            else:
                self.el(level, "numFmt", val="decimal")
                self.el(level, "lvlText", val=f"%{lvl + 1}{kind}")
            self.el(level, "lvlJc", val="left")
            self.el(self.el(level, "pPr"), "ind", left=360 * (lvl + 2), hanging=360)
        existing = list(self.numbering.iter(_w("abstractNum")))
        if existing:
            existing[-1].addnext(node)
        else:
            first = next(iter(self.numbering.iter(_w("num"))), None)
            if first is not None:
                first.addprevious(node)
            else:
                self.numbering.append(node)
        self.abstract[kind] = aid
        return aid

    def new_num(self, block: ListBlock, depth: int) -> int:
        aid = self._abstract_for(block.delim if block.ordered else "bullet")
        nid = self.next_num
        self.next_num += 1
        num = self.etree.Element(_w("num"))
        num.set(_w("numId"), str(nid))
        self.el(num, "abstractNumId", val=aid)
        if block.ordered:
            self.el(self.el(num, "lvlOverride", ilvl=depth), "startOverride", val=block.start)
        cleanup = self.numbering.find(_w("numIdMacAtCleanup"))
        if cleanup is not None:
            cleanup.addprevious(num)
        else:
            self.numbering.append(num)
        return nid

    # -- blocs / blocks --
    def blocks(self, blocks: list[object] | tuple[object, ...], *, depth: int = 0, quote: bool = False,
               indent: int | None = None) -> None:
        for b in blocks:
            if isinstance(b, PageBreak):
                self.pending_break = True
            elif isinstance(b, Heading):
                self.add(self.paragraph(b.runs, style=f"Heading{min(max(b.level, 1), 6)}"))
            elif isinstance(b, Para):
                self.add(self.paragraph(b.runs, style="Quote" if quote else None, indent=indent))
            elif isinstance(b, Code):
                runs: list[Run] = []
                for k, line in enumerate(b.text.split("\n")):
                    if k:
                        runs.append(Run("", br=True))
                    runs.append(Run(line, code=True))
                self.add(self.paragraph(tuple(runs), indent=indent))
            elif isinstance(b, Rule):
                self.add(self.paragraph((), border=True))
            elif isinstance(b, Quote):
                self.blocks(b.blocks, depth=depth, quote=True, indent=indent)
            elif isinstance(b, ListBlock):
                self.list_block(b, min(depth, 8), quote)
            elif isinstance(b, Table):
                self.table(b)

    def list_block(self, block: ListBlock, depth: int, quote: bool) -> None:
        nid = self.new_num(block, depth)
        left = 360 * (depth + 2)
        for item in block.items:
            numbered = False
            for b in item:
                if isinstance(b, Para) and not numbered:
                    self.add(self.paragraph(b.runs, style="ListParagraph", num=(depth, nid)))
                    numbered = True
                elif isinstance(b, ListBlock):
                    self.list_block(b, min(depth + 1, 8), quote)
                else:
                    if not numbered:  # élément sans texte d'abord : numéro sur une ligne vide / number on its own
                        self.add(self.paragraph((), style="ListParagraph", num=(depth, nid)))
                        numbered = True
                    self.blocks([b], depth=depth + 1, quote=quote, indent=left)
            if not numbered:
                self.add(self.paragraph((), style="ListParagraph", num=(depth, nid)))

    def table(self, block: Table) -> None:
        total = max([len(block.header), *(len(r) for r in block.rows)], default=0)
        # Plus de colonnes que Word n'en accepte : un tableau par groupe de colonnes / more columns than Word accepts:
        # one table per column group.
        for first in range(0, total, MAX_COLUMNS):
            cols = slice(first, first + MAX_COLUMNS)
            self._table(Table(block.align[cols], block.header[cols], tuple(r[cols] for r in block.rows)),
                        min(MAX_COLUMNS, total - first))

    def _table(self, block: Table, ncols: int) -> None:
        width = max(TEXT_W // ncols, 1)
        out = ['<w:tbl><w:tblPr><w:tblStyle w:val="TableGrid"/><w:tblW w:w="5000" w:type="pct"/>'
               '<w:tblLook w:val="04A0" w:firstRow="1" w:lastRow="0" w:firstColumn="0" w:lastColumn="0" '
               'w:noHBand="0" w:noVBand="1"/></w:tblPr><w:tblGrid>', f'<w:gridCol w:w="{width}"/>' * ncols,
               "</w:tblGrid>"]
        cell = f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/></w:tcPr>'
        jcs = [a if a in ("center", "right") else None for a in (*block.align, *([None] * ncols))][:ncols]
        for k, row in enumerate((block.header, *block.rows)):
            out.append("<w:tr><w:trPr><w:tblHeader/></w:trPr>" if k == 0 else "<w:tr>")
            for j in range(ncols):
                runs = row[j] if j < len(row) else ()
                out.append(f"{cell}{self.paragraph(runs, jc=jcs[j], bold=k == 0)}</w:tc>")
            out.append("</w:tr>")
        out.append("</w:tbl>")
        self.add("".join(out))
        self.add(self.paragraph(()))  # paragraphe après le tableau : jamais deux tableaux collés / no merged tables


def _strip_tracking(root) -> None:
    """Identifiants de révision (w:rsid*) et de paragraphe (w14:paraId, textId) retirés / revision and paragraph ids
    removed."""
    for el in list(root.iter()):
        if not isinstance(el.tag, str):
            continue
        if el.tag in (_w("rsid"), _w("rsids")) and el.getparent() is not None:
            el.getparent().remove(el)
            continue
        for key in list(el.attrib):
            local = key.rsplit("}", 1)[-1]
            if local.startswith("rsid") or local in ("paraId", "textId"):
                del el.attrib[key]


def _clean_settings(root, lang: str, etree) -> None:
    for name in _SETTINGS_DROP:
        for el in list(root.iter(_w(name))):
            el.getparent().remove(el)
    for el in list(root.iter()):
        if isinstance(el.tag, str) and el.tag.rsplit("}", 1)[-1] == "docId":
            el.getparent().remove(el)
    for el in root.iter(_w("themeFontLang")):
        el.set(_w("val"), _LANG[lang])
    # Word retire l'auteur des commentaires et révisions ajoutés plus tard (ordre du schéma : après writeProtection,
    # view, zoom) / Word strips the author from later comments and revisions (schema order).
    at = 0
    for k, child in enumerate(root):
        if child.tag in (_w("writeProtection"), _w("view"), _w("zoom")):
            at = k + 1
    for k, name in enumerate(("removePersonalInformation", "removeDateAndTime")):
        root.insert(at + k, etree.Element(_w(name)))


def _rels_xml(rels: list[tuple[str, str, str]]) -> bytes:
    body = "".join(f'<Relationship Id="{rid}" Type="{rtype}" Target="{target}"/>' for rid, rtype, target in rels)
    return (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="{PR_NS}">{body}'
            "</Relationships>").encode()


def _content_types_xml() -> bytes:
    overrides = [(f"/{MAIN_PART}", MAIN_TYPE), *((f"/{part}", ctype) for part, _rel, ctype in KEPT_PARTS)]
    body = "".join(f'<Override PartName="{name}" ContentType="{ctype}"/>' for name, ctype in overrides)
    return (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Types xmlns="{CT_NS}">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            f'<Default Extension="xml" ContentType="application/xml"/>{body}</Types>').encode()


def write_zip(entries: list[tuple[str, bytes]]) -> bytes:
    """Zip déterministe : ordre donné, date fixe (1980-01-01), compression deflate / deterministic zip."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries:
            info = zipfile.ZipInfo(name, ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 0
            info.external_attr = 0
            z.writestr(info, data)
    return buf.getvalue()


def _verify_part(data: bytes, etree, *, main: bool) -> None:
    """Contrôle d'une partie écrite : ni identifiant de révision ou de document, ni (dans le corps) référence de
    relation (lien, image, en-tête) / check of a written part: no revision or document id, no relationship reference
    in the body (link, image, header)."""
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=True)
    root = etree.fromstring(data, parser)
    if root.xpath("boolean(//*[local-name()='docId' or local-name()='rsid' or local-name()='rsids'] | "
                  "//@*[starts-with(local-name(), 'rsid')])"):
        raise WordExportError()
    if main and root.xpath("boolean(//@*[namespace-uri()=$ns])", ns=R_NS):
        raise WordExportError()


def _repackage(saved: bytes, etree, main: bytes) -> bytes:
    """Paquet reconstruit à partir de la liste des parties gardées du modèle et du document écrit ; relations et types
    de contenu réécrits / package rebuilt from the template's kept parts and the written document; relationships and
    content types rewritten."""
    with zipfile.ZipFile(io.BytesIO(saved)) as z:
        names = set(z.namelist())
        parts = {name: z.read(name) for name in (p for p, _r, _c in KEPT_PARTS) if name in names}
    if len(parts) != len(KEPT_PARTS):
        raise WordExportError()
    parts[MAIN_PART] = main
    for name, data in parts.items():
        _verify_part(data, etree, main=name == MAIN_PART)
    rels = [(f"rId{k}", rtype, part.removeprefix("word/")) for k, (part, rtype, _c) in enumerate(KEPT_PARTS, 1)]
    entries = [("[Content_Types].xml", _content_types_xml()),
               ("_rels/.rels", _rels_xml([("rId1", _OFFICE + "officeDocument", MAIN_PART)])),
               (MAIN_PART, main), ("word/_rels/document.xml.rels", _rels_xml(rels))]
    entries += [(part, parts[part]) for part, _r, _c in KEPT_PARTS]
    return write_zip(entries)


def build(markdown: str, *, lang: str = "fr") -> bytes:
    """Fichier Word (.docx) en texte seul du Markdown donné (version protégée ou finale) / text-only Word file of the
    given Markdown (protected or final version). Lève `WordExportError` / raises `WordExportError`."""
    lang = lang if lang in _LANG else "fr"
    text = str(markdown or "")
    if len(text) > MAX_CHARS:
        raise WordExportError(TOO_LONG_FR, TOO_LONG_EN)
    try:
        blocks = parse(text)
        if table_cells(blocks) > MAX_TABLE_CELLS:
            raise WordExportError(TOO_LONG_FR, TOO_LONG_EN)
        import docx
        from lxml import etree

        doc = docx.Document()  # modèle : styles, numérotation, réglages, polices, thème / template parts
        writer = _Writer(doc.part.numbering_part.element, etree)
        writer.blocks(blocks)
        main = writer.document_xml()
        styles = doc.styles.element
        for el in styles.iter(_w("lang")):
            el.set(_w("val"), _LANG[lang])
        _clean_settings(doc.settings.element, lang, etree)
        for root in (styles, doc.settings.element, writer.numbering):
            _strip_tracking(root)
        buf = io.BytesIO()
        doc.save(buf)
        return _repackage(buf.getvalue(), etree, main)
    except WordExportError:
        raise
    except Exception as exc:
        log.warning("export Word impossible / Word export failed: %s", type(exc).__name__)
        raise WordExportError() from None
