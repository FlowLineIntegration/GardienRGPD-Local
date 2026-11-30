"""PDF en texte seul (A4), construit depuis le Markdown de Gardien / text-only A4 PDF built from Gardien's Markdown.

Signature (appelée par `Pipeline.export` et `report.export`) / signature (called by both):

    build(markdown: str, *, title: str, lang: str = "fr", final: bool = False) -> bytes

`markdown` : version protégée, ou finale dès qu'une décision existe ; `title` : titre public du document (contrat C10,
`export_title`) ; `lang` : « fr » ou « en » (note d'en-tête, langue du PDF) ; `final` : version finale. Toute erreur
lève `PdfExportError` (code `pdf_export_failed`, HTTP 409, message bilingue sans donnée du document).
`markdown`: protected version, or final once a decision exists; `title`: the document's public title (C10,
`export_title`); `lang`: "fr" or "en" (header note, PDF language); `final`: final version. Any error raises
`PdfExportError` (code `pdf_export_failed`, HTTP 409, bilingual message without document data).

Un PDF NEUF : le fichier d'origine n'est jamais lu ni copié (caviarder un PDF existant n'est pas fiable). Texte
sélectionnable et cherchable : police TrueType de Windows (Segoe UI, sinon Arial) intégrée en sous-ensemble
(CIDFontType2, Identity-H) avec sa table ToUnicode, de sorte que chaque caractère français (U+202F, U+00A0, ’ « » …
œ) survit ; une police dont la licence (OS/2 fsType) interdit l'intégration n'est jamais intégrée. Aucune police
fournie, aucune dépendance : bibliothèque standard seulement. Contenu : titre, note d'en-tête (« Version protégée par
Gardien RGPD — mise en page d’origine non reprise »), titres, paragraphes, listes, tableaux (cellules sur plusieurs
lignes, en-tête répété), citations, marques de page en sauts de page, balises [XXX_n] en texte, numéros de page en
pied (« Page 1 / 3 »). Métadonnées : titre et producteur seulement (ni auteur, ni créateur, ni date) ; même texte,
mêmes octets. Ce n'est pas un PDF/A.
A NEW PDF: the source file is never read nor copied (redacting an existing PDF is not reliable). Selectable,
searchable text: a Windows TrueType font (Segoe UI, else Arial) embedded as a subset with its ToUnicode map, so every
French character survives; a font whose licence (OS/2 fsType) forbids embedding is never embedded. No font shipped,
no dependency: standard library only. Metadata: title and producer only (no author, creator or date); same text,
same bytes. This is not PDF/A.
"""

from __future__ import annotations

import functools
import hashlib
import logging
import os
import re
import stat
import struct
import unicodedata
import zlib
from dataclasses import dataclass, field
from pathlib import Path

from . import APP_NAME, __version__
from .wordexport import Code, Heading, ListBlock, PageBreak, Para, Quote, Rule, Run, Table, parse

log = logging.getLogger("gardien.pdfexport")

NNBSP = chr(0x202F)  # espace fine insécable / narrow no-break space
NBSP, THIN, NBHYPHEN, HYPHEN = chr(0xA0), chr(0x2009), chr(0x2011), chr(0x2010)
BULLETS = (chr(0x2022), chr(0x2013))  # • puis – selon la profondeur / • then – by depth
MIME = "application/pdf"
PAGE_W, PAGE_H = 595.276, 841.89  # A4 en points / A4 in points
MARGIN = 56.69  # 2 cm
BOTTOM = MARGIN + 14  # zone du pied de page / footer zone
MAX_CHARS = 20_000_000
MAX_PAGES = 3000  # environ 25 s de mise en page au plus / about 25 s of layout at most
MAX_COLUMNS = 10  # colonnes d'un tableau par page au plus / table columns per page at most
MAX_INDENT = PAGE_W / 2  # retrait des citations et listes imbriquées au plus / nested indentation at most
MAX_FONT_BYTES = 64 * 1024 * 1024
# Familles de polices de Windows, par ordre de préférence : normal, gras, italique, gras italique.
# Windows font families, in order of preference: regular, bold, italic, bold italic.
FONT_FAMILIES: tuple[tuple[str, tuple[str, str, str, str]], ...] = (
    ("Segoe UI", ("segoeui.ttf", "segoeuib.ttf", "segoeuii.ttf", "segoeuiz.ttf")),
    ("Arial", ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf")),
)
# Glyphe de remplacement quand la police n'a pas le caractère ; la table ToUnicode garde le caractère d'origine.
# Stand-in glyph when the font lacks the character; the ToUnicode map keeps the original character.
GLYPH_FALLBACKS = {NNBSP: (THIN, NBSP, " "), THIN: (NNBSP, " "), NBSP: (" ",), NBHYPHEN: (HYPHEN, "-"),
                   HYPHEN: ("-",), chr(0x2007): (" ",)}
# Extension de fichier retirée du titre affiché / file extension dropped from the shown title.
_TITLE_EXT_RE = re.compile(r"\.(?:pdf|docx|docm|dotx|dotm|doc|dot|odt|ott|fodt|rtf|html?|xhtml|eml|mhtml?|msg|txt|"
                           r"text|md|markdown|xlsx|xlsm|xlsb|xls|ods|ots|fods|csv|tsv|pptx|pptm|ppsx|potx|ppt|pps|"
                           r"pot|odp|otp|fodp|odg|otg)$", re.IGNORECASE)
_TOKEN_RE = re.compile(r" +|[^ ]+")  # seule U+0020 coupe une ligne : U+00A0 et U+202F collent / only U+0020 breaks
_LANG = {"fr": "fr-FR", "en": "en-GB"}

NOTES = {
    ("fr", False): "Version protégée par Gardien RGPD — mise en page d’origine non reprise",
    ("fr", True): "Version finale protégée par Gardien RGPD — mise en page d’origine non reprise",
    ("en", False): "Protected by Gardien RGPD — original layout not kept",
    ("en", True): "Final version, protected by Gardien RGPD — original layout not kept",
}
# Les messages ne citent que des exports que le menu montre toujours (le texte .md et .txt) / the messages only name
# exports the menu always shows (.md and .txt text).
FAILED_FR = "Le fichier PDF n’a pas pu être créé. Exportez le texte (.md ou .txt)."
FAILED_EN = "The PDF file could not be created. Export the text (.md or .txt)."
NO_FONT_FR = (f"Le fichier PDF n’a pas pu être créé{NNBSP}: aucune police de Windows utilisable (Segoe UI ou Arial) "
              "n’a été trouvée. Exportez le texte (.md ou .txt).")
NO_FONT_EN = ("The PDF file could not be created: no usable Windows font (Segoe UI or Arial) was found. Export the "
              "text (.md or .txt).")
TOO_LONG_FR = (f"Le document est trop long pour un fichier PDF ({MAX_PAGES} pages au plus){NNBSP}: exportez le "
               "texte (.md ou .txt).")
TOO_LONG_EN = f"The document is too long for a PDF file ({MAX_PAGES} pages at most): export the text (.md or .txt)."


class PdfExportError(Exception):
    """Export PDF impossible, message bilingue sans donnée du document / PDF export failed, bilingual message
    without document data."""

    code = "pdf_export_failed"
    http_status = 409

    def __init__(self, fr: str = FAILED_FR, en: str = FAILED_EN) -> None:
        super().__init__(f"{fr} / {en}")
        self.fr = fr
        self.en = en


def num(v: float) -> str:
    """Nombre PDF court et stable / short, stable PDF number."""
    if v == int(v):
        return str(int(v))
    return f"{v:.2f}".rstrip("0").rstrip(".")


# --- TrueType ------------------------------------------------------------------------------------------------------

def _checksum(data: bytes) -> int:
    data += b"\0" * (-len(data) % 4)
    return sum(struct.unpack(f">{len(data) // 4}I", data)) & 0xFFFFFFFF


class TrueTypeFont:
    """Ce qu'il faut d'une police TrueType pour l'intégrer : métriques, cmap, sous-ensemble / just enough of a
    TrueType font for embedding: metrics, cmap, subsetting. Lève ValueError / raises ValueError."""

    KEEP = ("head", "hhea", "maxp", "hmtx", "loca", "glyf", "cvt ", "fpgm", "prep", "cmap", "OS/2", "post", "name")

    def __init__(self, data: bytes) -> None:
        try:
            self._read(data)
        except (struct.error, IndexError, KeyError, ZeroDivisionError) as exc:
            raise ValueError(f"police illisible / unreadable font: {type(exc).__name__}") from None

    def _read(self, data: bytes) -> None:
        if data[:4] not in (b"\x00\x01\x00\x00", b"true"):
            raise ValueError("police TrueType attendue / TrueType font expected")
        self.data = data
        count = struct.unpack(">H", data[4:6])[0]
        self.tables: dict[str, bytes] = {}
        for i in range(count):
            tag, _chk, off, length = struct.unpack(">4sIII", data[12 + 16 * i:28 + 16 * i])
            self.tables[tag.decode("latin-1")] = data[off:off + length]
        if "glyf" not in self.tables or "loca" not in self.tables:
            raise ValueError("contours glyf absents / glyf outlines missing")
        head, hhea, os2 = self.tables["head"], self.tables["hhea"], self.tables["OS/2"]
        self.fs_type = struct.unpack(">H", os2[8:10])[0]
        # Licence de la police : intégration restreinte (bit 1 sans les bits 2 ou 3) ou bitmap seul (bit 9) : refus.
        # Font licence: restricted embedding (bit 1 without bits 2 or 3) or bitmap only (bit 9): refused.
        if (self.fs_type & 0x0002 and not self.fs_type & 0x000C) or self.fs_type & 0x0200:
            raise ValueError("la licence de la police interdit son intégration / the font licence forbids embedding")
        self.upm = struct.unpack(">H", head[18:20])[0]
        if not 16 <= self.upm <= 16384:
            raise ValueError("unitsPerEm")
        self.bbox = struct.unpack(">4h", head[36:44])
        self.loca_long = struct.unpack(">h", head[50:52])[0] == 1
        self.ascent, self.descent = struct.unpack(">hh", hhea[4:8])
        metrics = struct.unpack(">H", hhea[34:36])[0]
        self.num_glyphs = struct.unpack(">H", self.tables["maxp"][4:6])[0]
        if not 0 < metrics <= self.num_glyphs:
            raise ValueError("hmtx")
        hmtx = self.tables["hmtx"]
        adv = list(struct.unpack(f">{metrics * 2}H", hmtx[:4 * metrics])[::2])
        self.advances = adv + [adv[-1]] * (self.num_glyphs - metrics)
        version = struct.unpack(">H", os2[0:2])[0]
        self.cap_height = struct.unpack(">h", os2[88:90])[0] if version >= 2 and len(os2) >= 90 else self.ascent
        self.weight = struct.unpack(">H", os2[4:6])[0]
        self.italic = struct.unpack(">i", self.tables["post"][4:8])[0] / 65536
        self.ps_name = re.sub(r"[^A-Za-z0-9-]", "", self._name(6) or "Font") or "Font"
        self.cmap = self._cmap()

    def _name(self, wanted: int) -> str | None:
        t = self.tables.get("name", b"")
        if len(t) < 6:
            return None
        _fmt, count, soff = struct.unpack(">HHH", t[:6])
        for i in range(count):
            pid, _eid, _lang, nid, length, noff = struct.unpack(">6H", t[6 + 12 * i:18 + 12 * i])
            if nid == wanted:
                raw = t[soff + noff:soff + noff + length]
                return raw.decode("utf-16-be", "replace") if pid in (0, 3) else raw.decode("latin-1")
        return None

    def _cmap(self) -> dict[int, int]:
        t = self.tables["cmap"]
        count = struct.unpack(">H", t[2:4])[0]
        best = None
        for i in range(count):
            pid, eid, off = struct.unpack(">HHI", t[4 + 8 * i:12 + 8 * i])
            fmt = struct.unpack(">H", t[off:off + 2])[0]
            if (pid, eid, fmt) in ((3, 10, 12), (0, 4, 12), (0, 6, 12)):
                best = (off, 12)
            elif (pid, eid, fmt) in ((3, 1, 4), (0, 3, 4)) and (best is None or best[1] != 12):
                best = (off, 4)
        if best is None:
            raise ValueError("cmap Unicode absente / no Unicode cmap")
        start, fmt = best
        mapping: dict[int, int] = {}
        if fmt == 4:
            seg2 = struct.unpack(">H", t[start + 6:start + 8])[0]
            n = seg2 // 2
            ends = struct.unpack(f">{n}H", t[start + 14:start + 14 + seg2])
            p = start + 16 + seg2
            starts = struct.unpack(f">{n}H", t[p:p + seg2])
            deltas = struct.unpack(f">{n}h", t[p + seg2:p + 2 * seg2])
            ro_pos = p + 2 * seg2
            ranges = struct.unpack(f">{n}H", t[ro_pos:ro_pos + seg2])
            for k in range(n):
                for c in range(starts[k], ends[k] + 1):
                    if c == 0xFFFF:
                        continue
                    if ranges[k] == 0:
                        g = (c + deltas[k]) & 0xFFFF
                    else:
                        gp = ro_pos + 2 * k + ranges[k] + 2 * (c - starts[k])
                        g = struct.unpack(">H", t[gp:gp + 2])[0]
                        g = (g + deltas[k]) & 0xFFFF if g else 0
                    if 0 < g < self.num_glyphs:
                        mapping[c] = g
        else:
            groups = struct.unpack(">I", t[start + 12:start + 16])[0]
            for k in range(groups):
                s, e, g = struct.unpack(">III", t[start + 16 + 12 * k:start + 28 + 12 * k])
                if e - s > 0x10FFFF:
                    raise ValueError("cmap")
                for c in range(s, min(e, 0x10FFFF) + 1):
                    gid = g + c - s
                    if 0 < gid < self.num_glyphs:
                        mapping[c] = gid
        return mapping

    def subset(self, used: set[int]) -> bytes:
        """Mêmes numéros de glyphes, contours gardés pour les seuls glyphes utilisés (et leurs composants) / same glyph
        ids, outlines kept only for the glyphs used (and their components)."""
        if self.fs_type & 0x0100:  # « pas de sous-ensemble » : la police entière / "no subsetting": the whole font
            return self.data
        n = self.num_glyphs
        loca, glyf = self.tables["loca"], self.tables["glyf"]
        offs = (struct.unpack(f">{n + 1}I", loca[:4 * (n + 1)]) if self.loca_long
                else [2 * o for o in struct.unpack(f">{n + 1}H", loca[:2 * (n + 1)])])
        keep, stack = {0} | used, list({0} | used)
        while stack:
            g = stack.pop()
            chunk = glyf[offs[g]:offs[g + 1]] if g < n else b""
            if len(chunk) >= 10 and struct.unpack(">h", chunk[:2])[0] < 0:  # glyphe composé / composite glyph
                p = 10
                while p + 4 <= len(chunk):
                    flags, comp = struct.unpack(">HH", chunk[p:p + 4])
                    p += 4 + (4 if flags & 0x0001 else 2)
                    p += 2 if flags & 0x0008 else 4 if flags & 0x0040 else 8 if flags & 0x0080 else 0
                    if comp < n and comp not in keep:
                        keep.add(comp)
                        stack.append(comp)
                    if not flags & 0x0020:
                        break
        new_glyf, new_loca = bytearray(), []
        for g in range(n):
            new_loca.append(len(new_glyf))
            if g in keep:
                new_glyf += glyf[offs[g]:offs[g + 1]]
                new_glyf += b"\0" * (-len(new_glyf) % 4)
        new_loca.append(len(new_glyf))
        head = bytearray(self.tables["head"])
        head[8:12] = b"\0\0\0\0"
        head[50:52] = struct.pack(">h", 1)
        tables = {"head": bytes(head), "loca": struct.pack(f">{n + 1}I", *new_loca), "glyf": bytes(new_glyf),
                  "post": b"\x00\x03\x00\x00" + self.tables["post"][4:32]}  # format 3 : sans noms / no glyph names
        for tag in self.KEEP:
            if tag not in tables and tag in self.tables:
                tables[tag] = self.tables[tag]
        return _sfnt(tables)


def _sfnt(tables: dict[str, bytes]) -> bytes:
    tags = sorted(tables)
    count = len(tags)
    selector = max(i for i in range(16) if 2 ** i <= count)
    search = 16 * 2 ** selector
    out = bytearray(struct.pack(">IHHHH", 0x00010000, count, search, selector, count * 16 - search))
    offset, body, head_at = 12 + 16 * count, bytearray(), 0
    for tag in tags:
        data = tables[tag]
        if tag == "head":
            head_at = offset + len(body)
        out += struct.pack(">4sIII", tag.encode("latin-1"), _checksum(data), offset + len(body), len(data))
        body += data + b"\0" * (-len(data) % 4)
    out += body
    out[head_at + 8:head_at + 12] = struct.pack(">I", (0xB1B0AFBA - _checksum(bytes(out))) & 0xFFFFFFFF)
    return bytes(out)


def font_dir() -> Path:
    """Dossier des polices de Windows (%WINDIR%\\Fonts) ; un chemin réseau n'est jamais lu / Windows font folder; a
    network path is never read."""
    root = os.environ.get("WINDIR") or os.environ.get("SYSTEMROOT") or r"C:\Windows"
    if not re.match(r"[A-Za-z]:[\\/]", root):
        root = r"C:\Windows"
    return Path(root) / "Fonts"


@functools.lru_cache(maxsize=16)
def _parsed_font(path: str, size: int, mtime_ns: int) -> TrueTypeFont:
    del size, mtime_ns  # clés du cache : un fichier changé est relu / cache keys: a changed file is read again
    return TrueTypeFont(Path(path).read_bytes())


def _font(path: Path) -> TrueTypeFont | None:
    try:
        info = path.stat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FONT_BYTES:
            return None
        return _parsed_font(str(path), info.st_size, info.st_mtime_ns)
    except (OSError, ValueError):
        return None


def choose_fonts() -> tuple[str, list[TrueTypeFont]]:
    """Famille retenue et ses quatre styles (normal, gras, italique, gras italique), un style absent remplacé par le
    plus proche ; lève PdfExportError sans police utilisable / chosen family and its four styles, a missing style
    replaced by the nearest; raises PdfExportError without a usable font."""
    folder = font_dir()
    for family, files in FONT_FAMILIES:
        regular = _font(folder / files[0])
        if regular is None:
            continue
        bold = _font(folder / files[1]) or regular
        italic = _font(folder / files[2]) or regular
        bold_italic = _font(folder / files[3]) or (bold if bold is not regular else italic)
        return family, [regular, bold, italic, bold_italic]
    raise PdfExportError(NO_FONT_FR, NO_FONT_EN)


class EmbeddedFont:
    """Police telle que la mise en page la voit : un CID par caractère utilisé / font as the layout sees it."""

    def __init__(self, ttf: TrueTypeFont) -> None:
        self.ttf = ttf
        self.cids: dict[str, int] = {}
        self.gids: list[int] = [0]  # rang = CID ; le CID 0 ne sert jamais / index = CID; CID 0 is never used
        self.chars: list[str] = [""]
        self._adv: dict[str, float] = {}

    def cid(self, ch: str) -> int:
        cid = self.cids.get(ch)
        if cid is None:
            gid = self.ttf.cmap.get(ord(ch))
            if not gid:
                decomposed = unicodedata.normalize("NFKD", ch)
                for alt in (*GLYPH_FALLBACKS.get(ch, ()), decomposed[:1], "?"):
                    gid = self.ttf.cmap.get(ord(alt)) if len(alt) == 1 else None
                    if gid:
                        break
            if len(self.gids) > 0xFFFF:
                raise PdfExportError()
            cid = self.cids[ch] = len(self.gids)
            self.gids.append(gid or 0)
            self.chars.append(ch)
        return cid

    def advance(self, ch: str) -> float:
        adv = self._adv.get(ch)
        if adv is None:
            adv = self._adv[ch] = self.ttf.advances[self.gids[self.cid(ch)]] * 1000 / self.ttf.upm
        return adv

    def width(self, text: str, size: float) -> float:
        return sum(map(self.advance, text)) * size / 1000

    def encode(self, text: str) -> str:
        return "<" + "".join(f"{self.cid(c):04X}" for c in text) + ">"


# --- Mise en page / layout -----------------------------------------------------------------------------------------

Piece = tuple[str, int]  # (texte, style 0-3) ; style -1 : saut de ligne / (text, style 0-3); style -1: line break


def _style(run: Run, bold: bool = False) -> int:
    return (1 if run.bold or bold else 0) | (2 if run.italic else 0)


def _pieces(runs: tuple[Run, ...], *, bold: bool = False) -> list[Piece]:
    return [("\n", -1) if r.br else (r.text.replace("\t", " "), _style(r, bold)) for r in runs]


@dataclass
class Page:
    ops: list[tuple] = field(default_factory=list)
    texts: list[str] = field(default_factory=list)  # textes dessinés, dans l'ordre / drawn texts, in order


class Layout:
    def __init__(self, fonts: list[EmbeddedFont], note: str) -> None:
        self.fonts = fonts
        self.note = note
        self.pages: list[Page] = []
        self.body_since_break = False
        self.pending_page = False
        self.new_page()

    def new_page(self) -> None:
        if len(self.pages) >= MAX_PAGES:
            raise PdfExportError(TOO_LONG_FR, TOO_LONG_EN)
        self.page = Page()
        self.pages.append(self.page)
        self.y = PAGE_H - MARGIN
        self.text(MARGIN, PAGE_H - 30, [(self.note, 0)], 7.5, 0.42)  # note d'en-tête / header note
        self.body_since_break = False

    @property
    def at_top(self) -> bool:
        return self.y >= PAGE_H - MARGIN - 0.01

    def ensure(self, h: float) -> None:
        if self.y - h < BOTTOM and not self.at_top:
            self.new_page()

    def width(self, pieces: list[Piece], size: float) -> float:
        return sum(self.fonts[s].width(t, size) for t, s in pieces if s >= 0)

    def wrap(self, pieces: list[Piece], size: float, max_w: float) -> list[list[Piece]]:
        lines: list[list[Piece]] = []
        cur: list[Piece] = []
        cur_w = 0.0
        max_w = max(max_w, 12.0)

        def flush(force: bool = False) -> None:
            nonlocal cur, cur_w
            while cur and cur[-1][0].startswith(" "):
                cur.pop()
            if cur or force:
                merged: list[Piece] = []
                for t, s in cur:
                    if merged and merged[-1][1] == s:
                        merged[-1] = (merged[-1][0] + t, s)
                    else:
                        merged.append((t, s))
                lines.append(merged)
            cur, cur_w = [], 0.0

        for text, style in pieces:
            if style < 0:
                flush(force=True)
                continue
            font = self.fonts[style]
            for tok in _TOKEN_RE.findall(text):
                w = font.width(tok, size)
                if tok[0] == " ":
                    if cur:
                        cur.append((tok, style))
                        cur_w += w
                    continue
                if cur_w + w > max_w and cur:
                    flush()
                if w > max_w:  # mot plus long que la ligne (IBAN, adresse) : coupé / longer than the line: cut
                    chunk: list[str] = []
                    chunk_w = 0.0
                    for c in tok:
                        a = font.advance(c) * size / 1000
                        if chunk and chunk_w + a > max_w:
                            cur = [("".join(chunk), style)]
                            flush()
                            chunk, chunk_w = [], 0.0
                        chunk.append(c)
                        chunk_w += a
                    tok, w = "".join(chunk), chunk_w
                cur.append((tok, style))
                cur_w += w
        flush()
        return lines

    def text(self, x: float, baseline: float, pieces: list[Piece], size: float, gray: float = 0.0) -> None:
        self.page.ops.append(("text", x, baseline, size, pieces, gray))
        self.page.texts.append("".join(t for t, _s in pieces))

    def lines(self, x: float, pieces: list[Piece], size: float, leading: float, *, gray: float = 0.0,
              keep: float = 0.0, align: str | None = None, right: float = PAGE_W - MARGIN) -> None:
        wrapped = self.wrap(pieces, size, right - x)
        self.ensure(min(len(wrapped), 2) * leading + keep)
        for line in wrapped:
            self.ensure(leading)
            shift = 0.0
            if align in ("center", "right"):
                spare = right - x - self.width(line, size)
                shift = max(spare, 0.0) / (2 if align == "center" else 1)
            if line:
                self.text(x + shift, self.y - size * 0.95 - (leading - size) * 0.35, line, size, gray)
            self.y -= leading
        self.body_since_break = True

    def title(self, title: str) -> None:
        self.lines(MARGIN, [(title, 1)], 18.0, 22.5)
        self.y -= 4
        self.page.ops.append(("rect", MARGIN, self.y, PAGE_W - 2 * MARGIN, 0.8, 0.25, None))
        self.y -= 14
        self.body_since_break = False

    def heading(self, x: float, level: int, runs: tuple[Run, ...]) -> None:
        size = {1: 16.0, 2: 13.5, 3: 11.5}.get(level, 10.5)
        if not self.at_top:
            self.y -= size * 0.8
        self.lines(x, _pieces(runs, bold=True), size, size * 1.25, gray=0.1, keep=3 * 14.2)
        self.y -= size * 0.35

    def paragraph(self, x: float, runs: tuple[Run, ...], *, gray: float = 0.0) -> None:
        self.lines(x, _pieces(runs), 10.5, 14.2, gray=gray)
        self.y -= 6

    def code(self, x: float, text: str) -> None:
        for line in text.split("\n"):
            if not line.strip():
                self.ensure(12.0)
                self.y -= 12.0
                continue
            lead = len(line) - len(line.lstrip(" "))
            shown = NBSP * lead + line[lead:].replace("\t", "    ")  # retrait gardé / indentation kept
            self.lines(x + 8, [(shown, 0)], 9.0, 12.0, gray=0.15)
        self.y -= 6

    def rule(self) -> None:
        self.ensure(16)
        self.y -= 8
        self.page.ops.append(("rect", MARGIN, self.y, PAGE_W - 2 * MARGIN, 0.6, 0.6, None))
        self.y -= 8
        self.body_since_break = True

    def list_block(self, x: float, block: ListBlock, depth: int, gray: float) -> None:
        size, leading = 10.5, 14.2
        indent = min(x + 16 * min(depth, 8), MAX_INDENT)
        for k, item in enumerate(block.items):
            label = f"{block.start + k}{block.delim}" if block.ordered else BULLETS[depth % 2]
            label_w = self.width([(label, 0)], size)
            text_x = indent + (label_w + 5 if block.ordered else 13)
            labelled = False
            for b in item:
                if isinstance(b, Para) and not labelled:
                    wrapped = self.wrap(_pieces(b.runs), size, PAGE_W - MARGIN - text_x)
                    self.ensure(min(max(len(wrapped), 1), 2) * leading)
                    baseline = self.y - size * 0.95 - (leading - size) * 0.35
                    self.text(indent + (0 if block.ordered else 3), baseline, [(label, 0)], size, gray)
                    for line in wrapped:
                        self.ensure(leading)
                        if line:
                            self.text(text_x, self.y - size * 0.95 - (leading - size) * 0.35, line, size, gray)
                        self.y -= leading
                    if not wrapped:
                        self.y -= leading
                    self.y -= 2
                    labelled = True
                    self.body_since_break = True
                elif isinstance(b, ListBlock):
                    self.list_block(x, b, depth + 1, gray)
                else:
                    if not labelled:
                        self.ensure(leading)
                        baseline = self.y - size * 0.95 - (leading - size) * 0.35
                        self.text(indent + (0 if block.ordered else 3), baseline, [(label, 0)], size, gray)
                        self.y -= leading
                        labelled = True
                    self.blocks([b], text_x, depth + 1, gray)
            if not labelled:
                self.ensure(leading)
                baseline = self.y - size * 0.95 - (leading - size) * 0.35
                self.text(indent + (0 if block.ordered else 3), baseline, [(label, 0)], size, gray)
                self.y -= leading + 2
        self.y -= 4

    def table(self, block: Table) -> None:
        total = max([len(block.header), *(len(r) for r in block.rows)], default=0)
        # Tableau large : un tableau par groupe de colonnes, comme une impression de tableur sur plusieurs pages.
        # Wide table: one table per column group, as a spreadsheet printed across pages.
        for first in range(0, total, MAX_COLUMNS):
            cols = slice(first, first + MAX_COLUMNS)
            self._table(Table(block.align[cols], block.header[cols], tuple(r[cols] for r in block.rows)),
                        min(MAX_COLUMNS, total - first))

    def _table(self, block: Table, n: int) -> None:
        size, leading, pad = (9.0, 11.6, 3.5) if n <= 6 else (8.0, 10.4, 3.0)
        rows = [block.header, *block.rows]
        cells = [[_pieces(r[j], bold=k == 0) if j < len(r) else [] for j in range(n)] for k, r in enumerate(rows)]
        avail = PAGE_W - 2 * MARGIN
        natural, minimum = [0.0] * n, [0.0] * n
        for row in cells:
            for j, pieces in enumerate(row):
                natural[j] = max(natural[j], self.width(pieces, size) + 2 * pad)
                for text, style in pieces:
                    if style < 0:
                        continue
                    for word in text.split(" "):
                        if word:
                            w = self.fonts[style].width(word, size) + 2 * pad
                            minimum[j] = max(minimum[j], min(w, avail / n))
        if sum(natural) <= avail:
            widths = [w * avail / sum(natural) for w in natural] if sum(natural) else [avail / n] * n
        else:
            widths = [max(min(w, avail / n), m) for w, m in zip(natural, minimum, strict=True)]
            scale = avail / sum(widths)
            if scale < 1:
                widths = [w * scale for w in widths]
            else:
                rest = avail - sum(widths)
                grow = [max(w0 - w, 0) for w0, w in zip(natural, widths, strict=True)]
                widths = [w + rest * g / sum(grow) for w, g in zip(widths, grow, strict=True)] if sum(grow) \
                    else widths
        xs = [MARGIN + sum(widths[:j]) for j in range(n)]
        wrapped = [[self.wrap(c, size, widths[j] - 2 * pad) for j, c in enumerate(row)] for row in cells]
        aligns = [block.align[j] if j < len(block.align) else None for j in range(n)]
        # En-tête répété après un saut de page, s'il est court / header row repeated after a page break, if short.
        repeat = max(len(c) for c in wrapped[0]) <= 6
        self.y -= 2

        def draw(row_lines: list[list[list[Piece]]], header: bool) -> None:
            remaining = [list(c) for c in row_lines]
            while True:
                need = max(1, max(len(c) for c in remaining))
                fit = int((self.y - BOTTOM - 2 * pad) // leading)
                if fit < min(need, 2) and not self.at_top:
                    self.new_page()
                    if not header and repeat:
                        draw(wrapped[0], True)
                    continue
                take = max(1, min(need, fit))
                h = take * leading + 2 * pad
                if header:
                    self.page.ops.append(("rect", MARGIN, self.y - h, avail, h, 0.92, None))
                for j, lines in enumerate(remaining):
                    for li, line in enumerate(lines[:take]):
                        if not line:
                            continue
                        shift = 0.0
                        if aligns[j] in ("center", "right"):
                            spare = widths[j] - 2 * pad - self.width(line, size)
                            shift = max(spare, 0.0) / (2 if aligns[j] == "center" else 1)
                        self.text(xs[j] + pad + shift, self.y - pad - li * leading - size * 0.9, line, size)
                    self.page.ops.append(("rect", xs[j], self.y - h, widths[j], h, None, 0.55))
                remaining = [c[take:] for c in remaining]
                self.y -= h
                if not any(remaining):
                    break

        for k in range(len(rows)):
            draw(wrapped[k], k == 0)
        self.y -= 8
        self.body_since_break = True

    def blocks(self, blocks: list[object] | tuple[object, ...], x: float = MARGIN, depth: int = 0,
               gray: float = 0.0) -> None:
        previous = None
        x = min(x, MAX_INDENT)
        for b in blocks:
            if isinstance(previous, ListBlock) and not isinstance(b, ListBlock):
                self.y -= 2
            if isinstance(b, PageBreak):
                # Nouvelle page au prochain contenu : ni page blanche, ni page vide en fin / new page at the next
                # content: no blank page, no empty last page.
                self.pending_page = self.pending_page or self.body_since_break
                previous = b
                continue
            if self.pending_page:
                self.pending_page = False
                self.new_page()
            if isinstance(b, Heading):
                self.heading(x, b.level, b.runs)
            elif isinstance(b, Para):
                self.paragraph(x, b.runs, gray=gray)
            elif isinstance(b, ListBlock):
                self.list_block(x, b, depth, gray)
            elif isinstance(b, Table):
                self.table(b)
            elif isinstance(b, Quote):
                self.blocks(b.blocks, x + 16, depth, 0.3)
            elif isinstance(b, Code):
                self.code(x, b.text)
            elif isinstance(b, Rule):
                self.rule()
            previous = b


# --- Objets PDF / PDF objects --------------------------------------------------------------------------------------

class Pdf:
    def __init__(self) -> None:
        self.objects: list[bytes | None] = []

    def reserve(self) -> int:
        self.objects.append(None)
        return len(self.objects)

    def add(self, body: str | bytes, ref: int | None = None) -> int:
        ref = ref or self.reserve()
        self.objects[ref - 1] = body.encode("latin-1") if isinstance(body, str) else body
        return ref

    def stream(self, data: bytes, extra: str = "") -> int:
        packed = zlib.compress(data, 9)
        return self.add(f"<< /Length {len(packed)} /Filter /FlateDecode{extra} >>\nstream\n".encode("latin-1")
                        + packed + b"\nendstream")

    def serialize(self, root: int, info: int) -> bytes:
        out = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for i, body in enumerate(self.objects, 1):
            if body is None:
                raise ValueError("objet réservé non écrit / reserved object not written")
            offsets.append(len(out))
            out += f"{i} 0 obj\n".encode("ascii") + body + b"\nendobj\n"
        xref = len(out)
        out += f"xref\n0 {len(self.objects) + 1}\n0000000000 65535 f \n".encode("ascii")
        out += b"".join(f"{o:010d} 00000 n \n".encode("ascii") for o in offsets)
        doc_id = hashlib.md5(bytes(out), usedforsecurity=False).hexdigest().upper()
        out += (f"trailer\n<< /Size {len(self.objects) + 1} /Root {root} 0 R /Info {info} 0 R "
                f"/ID [<{doc_id}> <{doc_id}>] >>\nstartxref\n{xref}\n%%EOF\n").encode("ascii")
        return bytes(out)


def _text_string(text: str) -> str:
    """Chaîne PDF en UTF-16BE (hexadécimal) / PDF text string, UTF-16BE hex."""
    return "<FEFF" + text.encode("utf-16-be").hex().upper() + ">"


def _tounicode(chars: list[str]) -> bytes:
    entries = [f"<{cid:04X}> <{ch.encode('utf-16-be').hex().upper()}>" for cid, ch in enumerate(chars) if cid]
    body = ["/CIDInit /ProcSet findresource begin", "12 dict begin", "begincmap",
            "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def",
            "/CMapName /Adobe-Identity-UCS def", "/CMapType 2 def",
            "1 begincodespacerange", "<0000> <FFFF>", "endcodespacerange"]
    for k in range(0, len(entries), 100):
        chunk = entries[k:k + 100]
        body += [f"{len(chunk)} beginbfchar", *chunk, "endbfchar"]
    body += ["endcmap", "CMapName currentdict /CMap defineresource pop", "end", "end"]
    return "\n".join(body).encode("ascii")


def _embedded_font(pdf: Pdf, font: EmbeddedFont) -> int:
    ttf = font.ttf
    used = set(font.gids[1:])
    program = ttf.subset(used)
    digest = hashlib.sha256(ttf.ps_name.encode() + repr(sorted(used)).encode()).digest()
    name = "".join(chr(65 + b % 26) for b in digest[:6]) + "+" + ttf.ps_name
    k = 1000 / ttf.upm
    file_ref = pdf.stream(program, f" /Length1 {len(program)}")
    descriptor = pdf.add(
        f"<< /Type /FontDescriptor /FontName /{name} /Flags 32 /FontBBox [{' '.join(num(v * k) for v in ttf.bbox)}] "
        f"/ItalicAngle {num(ttf.italic)} /Ascent {num(ttf.ascent * k)} /Descent {num(ttf.descent * k)} "
        f"/CapHeight {num(ttf.cap_height * k)} /StemV {120 if ttf.weight >= 600 else 80} /FontFile2 {file_ref} 0 R >>")
    widths = " ".join(num(round(ttf.advances[g] * k)) for g in font.gids[1:])
    cid_to_gid = pdf.stream(b"".join(struct.pack(">H", g) for g in font.gids))
    cid_font = pdf.add(
        f"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /{name} /CIDSystemInfo << /Registry (Adobe) "
        f"/Ordering (Identity) /Supplement 0 >> /FontDescriptor {descriptor} 0 R /DW 1000 /W [1 [{widths}]] "
        f"/CIDToGIDMap {cid_to_gid} 0 R >>")
    to_unicode = pdf.stream(_tounicode(font.chars))
    return pdf.add(f"<< /Type /Font /Subtype /Type0 /BaseFont /{name} /Encoding /Identity-H "
                   f"/DescendantFonts [{cid_font} 0 R] /ToUnicode {to_unicode} 0 R >>")


@dataclass(frozen=True)
class Rendered:
    """PDF et texte dessiné de chaque page, dans l'ordre (pour les contrôles) / PDF and each page's drawn text."""

    pdf: bytes
    pages: tuple[str, ...]
    family: str


def display_title(title: str) -> str:
    """Titre montré : sans extension de fichier, « document » s'il est vide / shown title: no file extension."""
    text = " ".join(str(title or "").split())
    text = _TITLE_EXT_RE.sub("", text).strip() or "document"
    return text[:300]


def _clean(markdown: str) -> str:
    return unicodedata.normalize("NFC", str(markdown or ""))


def render(markdown: str, *, title: str, lang: str = "fr", final: bool = False) -> Rendered:
    """Mise en page et PDF ; lève PdfExportError / layout and PDF; raises PdfExportError."""
    lang = lang if lang in _LANG else "fr"
    text = _clean(markdown)
    if len(text) > MAX_CHARS:
        raise PdfExportError(TOO_LONG_FR, TOO_LONG_EN)
    family, ttfs = choose_fonts()
    by_font: dict[int, EmbeddedFont] = {}
    fonts = [by_font.setdefault(id(t), EmbeddedFont(t)) for t in ttfs]
    shown_title = display_title(_clean(title))
    layout = Layout(fonts, NOTES[(lang, bool(final))])
    layout.title(shown_title)
    layout.blocks(parse(text))
    total = len(layout.pages)
    for number, page in enumerate(layout.pages, 1):
        footer: list[Piece] = [(f"Page {number} / {total}", 0)]
        x = (PAGE_W - layout.width(footer, 8)) / 2
        page.ops.append(("text", x, 28.0, 8.0, footer, 0.42))
        page.texts.append(footer[0][0])

    names = {id(f): f"F{k}" for k, f in enumerate(dict.fromkeys(fonts), 1)}
    used: dict[int, EmbeddedFont] = {}
    streams: list[bytes] = []
    for page in layout.pages:
        ops: list[str] = []
        for op in page.ops:
            if op[0] == "rect":
                _, x, y, w, h, fill, stroke = op
                if fill is not None:
                    ops.append(f"{num(fill)} g {num(x)} {num(y)} {num(w)} {num(h)} re f 0 g")
                if stroke is not None:
                    ops.append(f"{num(stroke)} G 0.5 w {num(x)} {num(y)} {num(w)} {num(h)} re S 0 G")
                continue
            _, x, y, size, pieces, gray = op
            parts = [f"BT {num(gray)} g"]
            for k, (piece, style) in enumerate(pieces):
                font = fonts[style]
                used[id(font)] = font
                parts.append(f"/{names[id(font)]} {num(size)} Tf")
                if k == 0:
                    parts.append(f"{num(x)} {num(y)} Td")
                parts.append(font.encode(piece) + " Tj")
            parts.append("ET")
            ops.append(" ".join(parts))
        streams.append("\n".join(ops).encode("ascii"))

    pdf = Pdf()
    catalog, pages_ref = pdf.reserve(), pdf.reserve()
    font_refs = {names[key]: _embedded_font(pdf, font) for key, font in used.items()}
    resources = "<< /Font << " + " ".join(f"/{n} {ref} 0 R" for n, ref in sorted(font_refs.items())) + " >> >>"
    page_refs = []
    for data in streams:
        content = pdf.stream(data)
        page_refs.append(pdf.add(f"<< /Type /Page /Parent {pages_ref} 0 R /MediaBox [0 0 {num(PAGE_W)} "
                                 f"{num(PAGE_H)}] /Resources {resources} /Contents {content} 0 R >>"))
    pdf.add(f"<< /Type /Pages /Kids [{' '.join(f'{r} 0 R' for r in page_refs)}] /Count {len(page_refs)} >>",
            pages_ref)
    pdf.add(f"<< /Type /Catalog /Pages {pages_ref} 0 R /Lang ({_LANG[lang]}) /ViewerPreferences "
            "<< /DisplayDocTitle true >> >>", catalog)
    # Titre et producteur seulement : ni auteur, ni créateur, ni date / title and producer only.
    info = pdf.add(f"<< /Title {_text_string(shown_title)} /Producer {_text_string(f'{APP_NAME} {__version__}')} >>")
    return Rendered(pdf.serialize(catalog, info), tuple("\n".join(p.texts) for p in layout.pages), family)


def build(markdown: str, *, title: str, lang: str = "fr", final: bool = False) -> bytes:
    """PDF A4 en texte seul de la version donnée (protégée ou finale) / text-only A4 PDF of the given version.
    Lève `PdfExportError` / raises `PdfExportError`."""
    try:
        return render(markdown, title=title, lang=lang, final=final).pdf
    except PdfExportError:
        raise
    except Exception as exc:
        log.warning("export PDF impossible / PDF export failed: %s", type(exc).__name__)
        raise PdfExportError() from None
