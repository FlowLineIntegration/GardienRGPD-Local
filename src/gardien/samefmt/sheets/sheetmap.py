"""protected_md → cellules : copie du rendu du moteur qui suit les positions / protected_md → cells: an
offset-tracking copy of the engine's renderer (contract §2.2, §2.4).

`build` rejoue `gdprguardian.tabular._render.render_sheets` (format Markdown) ligne par ligne en notant où chaque
valeur de cellule et chaque nom de feuille est écrit. La carte n'est acceptée que si ce rendu reproduit octet pour
octet celui du moteur et se trouve à la fin de protected_md (étude tabular, md_map p5) ; sinon `file_positions`.
`job_payload` en tire le travail envoyé au processus isolé : chaque cellule (sortie masquée, valeur brute pour le
contrôle des coordonnées, ancrages, mode) et les valeurs masquées du balayage relatif. Le travail contient des
valeurs d'origine : il ne vit qu'en mémoire, le temps de l'import ; la carte stockée n'en garde que des positions.
`build` replays the engine's Markdown renderer line by line, noting where each cell value and sheet name is written.
The map is accepted only if this rendering reproduces the engine's byte for byte and sits at the end of protected_md;
otherwise `file_positions`. `job_payload` turns it into the job sent to the isolated process. The job holds original
values: it lives in memory only, during the import; the stored map keeps offsets only.

Unités (contrat §2.4) / units:
- mode "t" : la tranche de protected_md est le texte de la cellule, aux blancs près (`lead`) ;
- mode "w" : la cellule est rendue (échappement GFM, <br>, libellé de formulaire…) : `render_unit` la rend comme le
  moteur, selon la sorte notée dans la clé (« S0!B4~l ») ;
- mode "m" : noms de feuilles, texte pris dans protected_md.
`render_unit` sert aussi dans le processus isolé (familles sheet, delimited, values).
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Callable
from functools import cache
from typing import Any

from ..errors import SamefmtError
from ..types import MAX_ALT_ANCHORS, Unit

PAYLOAD_VERSION = 1
# Sortes de rendu d'une unité "w" (suffixe de la clé) / rendering kinds of a "w" unit (key suffix).
KIND_CELL = "c"  # cellule de tableau GFM (escape_cell) / GFM table cell
KIND_INLINE = "i"  # texte sur une ligne (fiches, cellules isolées, valeurs de formulaire) / single-line text
KIND_LABEL = "l"  # libellé de formulaire en gras (_label) / bold form label
KIND_PARA = "p"  # premier morceau d'une ligne libre (titre, note) : paragraph / first piece of a free line
KINDS = (KIND_CELL, KIND_INLINE, KIND_LABEL, KIND_PARA)
_KEY_RE = re.compile(r"^S(0|[1-9][0-9]{0,4})(?:!([A-Z]{1,3})([1-9][0-9]{0,7})(?:~([cilp]))?|#name)$")
_NEWLINE_RE = re.compile(r"\r\n|[\r\n\u2028\u2029]")
_PIPE_ESCAPE_RE = re.compile(r"\\(?=\|)")
_LIST_NUMBER_RE = re.compile(r"([0-9]{1,9})[.)]")


# --- Clés des unités / unit keys ---------------------------------------------------------------------------------

@cache
def column_letter(index: int) -> str:
    """0 → « A », 16383 → « XFD » (mémorisé : appelé pour chaque cellule / cached: called for every cell)."""
    letters = ""
    index += 1
    while index > 0:
        index, rest = divmod(index - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


@cache
def column_index(letters: str) -> int:
    """« A » → 0 / "A" → 0 (mémorisé / cached)."""
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n - 1


def cell_key(sheet: int, row: int, col: int, kind: str = KIND_CELL) -> str:
    """Clé d'une cellule (coordonnées absolues, base 0) / key of a cell (absolute, 0-based)."""
    ref = f"S{sheet}!{column_letter(col)}{row + 1}"
    return ref if kind == KIND_CELL else f"{ref}~{kind}"


def name_key(sheet: int) -> str:
    return f"S{sheet}#name"


def parse_key(key: str) -> tuple[int, tuple[int, int] | None, str]:
    """(feuille, (ligne, colonne) ou None pour le nom, sorte) ; lève SamefmtError("file_unchecked_text") /
    (sheet, (row, col) or None for the name, kind)."""
    m = _KEY_RE.match(key or "")
    if m is None:
        raise SamefmtError("file_unchecked_text")
    sheet, letters, number, kind = m.groups()
    if letters is None:
        return int(sheet), None, ""
    return int(sheet), (int(number) - 1, column_index(letters)), kind or KIND_CELL


# --- Rendu d'une unité (identique au moteur) / unit rendering (same as the engine) -------------------------------

def _inline(text: str) -> str:
    return _NEWLINE_RE.sub("<br>", text).strip()


def _gfm_raw(text: str) -> str:
    """`escape_cell` sans le `strip` final / `escape_cell` without its final strip."""
    if "|" in text:
        text = _PIPE_ESCAPE_RE.sub(r"\\\\", text).replace("|", r"\|")
    if "\n" in text or "\r" in text or "\u2028" in text or "\u2029" in text:
        text = _NEWLINE_RE.sub("<br>", text)
    return text


def _escape_cell(text: str) -> str:
    return _gfm_raw(text).strip()


def _label(text: str) -> str:
    return _inline(text).rstrip(" :").replace("*", r"\*") or "?"


def _paragraph(text: str) -> str:
    line = _inline(text)
    if line[:1] in "#>-*+|`~=_<" and line:
        return "\\" + line
    number = _LIST_NUMBER_RE.match(line)
    return f"{number.group(1)}\\{line[number.end(1):]}" if number else line


_RENDER: dict[str, Callable[[str], str]] = {KIND_CELL: _escape_cell, KIND_INLINE: _inline, KIND_LABEL: _label,
                                            KIND_PARA: _paragraph}


def render_unit(text: str, unit: Unit) -> str:
    """Comment le texte de l'unité apparaît dans protected_md : lui-même en mode "t" et "m", rendu du moteur en mode
    "w" (sorte lue dans la clé) / how the unit's text appears in protected_md: itself in modes "t" and "m", the
    engine's rendering in mode "w" (kind read from the key)."""
    if unit.mode != "w":
        return text
    _sheet, cell, kind = parse_key(unit.key)
    if cell is None:
        return text
    return _RENDER[kind](text)


# --- Rendu qui suit les positions / offset-tracking rendering ----------------------------------------------------

class _Pieces:
    """Lignes du rendu et morceaux notés : (ligne, colonne, longueur, feuille, cellule|None, sortie, sorte) /
    rendered lines and recorded pieces."""

    def __init__(self) -> None:
        self.lines: list[str] = []
        self.items: list[tuple[int, int, int, int, tuple[int, int] | None, str, str]] = []

    def add(self, text: str) -> int:
        self.lines.append(text)
        return len(self.lines) - 1

    def piece(self, line: int, col: int, length: int, sheet: int, cell: tuple[int, int] | None, output: str,
              kind: str) -> None:
        if length > 0:
            self.items.append((line, col, length, sheet, cell, output, kind))


def _fragments(parts: list[str], sep: str, convert: Callable[[str], str]) -> tuple[str, list[tuple[int, int]]]:
    """Ligne `sep.join(convert(p))` sans blancs de bord, et la plage de chaque morceau dans cette ligne (bornée par
    le `strip`) / line `sep.join(convert(p))` stripped, and each part's range in it (clipped by the strip)."""
    converted = [convert(p) for p in parts]
    full = sep.join(converted)
    lead = len(full) - len(full.lstrip())
    line = full.strip()
    ranges: list[tuple[int, int]] = []
    pos = 0
    for text in converted:
        start, end = pos - lead, pos + len(text) - lead
        ranges.append((max(0, min(start, len(line))), max(0, min(end, len(line)))))
        pos += len(text) + len(sep)
    return line, ranges


def _insert_at(rendered: str, line: str) -> int | None:
    """Position de la barre d'échappement que `paragraph` a ajoutée à `line` (None : aucune) ; lève si `rendered`
    n'est pas `line` échappée / where `paragraph` inserted its escaping backslash into `line`."""
    if rendered == line:
        return None
    if rendered == "\\" + line:
        return 0
    number = _LIST_NUMBER_RE.match(line)
    if number and rendered == f"{number.group(1)}\\{line[number.end(1):]}":
        return number.end(1)
    raise SamefmtError("file_positions")


def _joined_line(out: _Pieces, sheet: int, cells: list[tuple[tuple[int, int], str]], paragraph: Callable) -> None:
    """Titre ou note : sorties des cellules réunies par « ; », puis `paragraph` / title or note line."""
    texts = [text for _key, text in cells]
    rendered = paragraph(" ; ".join(texts))
    line_no = out.add(rendered)
    line, ranges = _fragments(texts, " ; ", lambda t: _NEWLINE_RE.sub("<br>", t))
    insert = _insert_at(rendered, line)
    if insert is not None and (not ranges or not ranges[0][0] <= insert <= ranges[0][1] or ranges[0][1] == 0):
        raise SamefmtError("file_positions")
    for index, ((key, text), (start, end)) in enumerate(zip(cells, ranges, strict=True)):
        if insert is not None:
            if index == 0:
                end += 1
            else:
                start, end = start + 1, end + 1
        out.piece(line_no, start, end - start, sheet, key, text, KIND_PARA if index == 0 else KIND_INLINE)


def _header_pieces(out: _Pieces, line_no: int, col: int, rendered: str, sheet: int, keys: list, header: str,
                   cells: dict, convert: Callable[[str], str], kind: str) -> None:
    """Morceaux d'un en-tête de colonne : entier, ou parent et enfant d'un en-tête sur deux lignes / pieces of a
    column header: whole, or parent and child of a two-row header."""
    if not keys:
        return
    if all(frag is None for _key, frag in keys):
        for key, _frag in keys:
            out.piece(line_no, col, len(rendered), sheet, key, cells[key].output, kind)
        return
    if sorted(frag for _key, frag in keys) != [0, 1] or header.count(" / ") != 1:
        raise SamefmtError("file_positions")
    parts = header.split(" / ")
    line, ranges = _fragments(parts, " / ", convert)
    if line != rendered:
        raise SamefmtError("file_positions")
    for key, frag in keys:
        start, end = ranges[frag]
        if cells[key].output != parts[frag]:
            raise SamefmtError("file_positions")
        out.piece(line_no, col + start, end - start, sheet, key, parts[frag], kind)


def _render(capture: Any) -> _Pieces:
    from gdprguardian.tabular._render import TEXTS, WIDE_COLUMNS, FormView, TableView, inline, paragraph
    from gdprguardian.tabular._render import _label as engine_label
    from gdprguardian.tabular._render import escape_cell as engine_escape

    words = TEXTS.get(capture.language, TEXTS["fr"])
    out = _Pieces()
    for view, so in zip(capture.views, capture.sheets, strict=True):
        cells = so.cells
        suffix = f" ({words['hidden']})" if view.hidden else ""
        head = f"## {words['sheet']} : "
        shown = inline(view.name)
        if not shown:
            raise SamefmtError("file_positions")
        line_no = out.add(f"{head}{shown}{suffix}")
        out.piece(line_no, len(head), len(shown), so.index, None, view.name, "")
        out.add("")
        if view.total_rows > view.shown_rows:
            raise SamefmtError("file_incomplete_read")
        if not view.blocks:
            out.add(words["empty"])
            out.add("")
        if len(view.blocks) != len(so.blocks):
            raise SamefmtError("file_positions")
        several = sum(isinstance(b, TableView) for b in view.blocks) > 1
        number = 0
        for block, info in zip(view.blocks, so.blocks, strict=True):
            if isinstance(block, TableView):
                if info["kind"] != "table":
                    raise SamefmtError("file_positions")
                number += 1
                if several:
                    out.add(f"### {words['table']} {number} ({block.span})")
                    out.add("")
                for title in info["titles"]:
                    _joined_line(out, so.index, title, paragraph)
                    out.add("")
                headers = [h or f"{words['column']} {i + 1}" for i, h in enumerate(block.headers)]
                if len(headers) > WIDE_COLUMNS:
                    labels = [inline(h) for h in headers]
                    for (row_number, row_cells), row_keys in zip(block.rows, info["rows"], strict=True):
                        out.add(f"### {words['row']} {row_number}")
                        out.add("")
                        for i, (label, cell) in enumerate(zip(labels, row_cells, strict=True)):
                            if not cell.strip():
                                continue
                            value = inline(cell)
                            line_no = out.add(f"- {label} : {value}")
                            _header_pieces(out, line_no, 2, label, so.index, info["headers"][i], block.headers[i],
                                           cells, _inline_raw, KIND_INLINE)
                            key = row_keys[i]
                            if key is not None:
                                out.piece(line_no, 2 + len(label) + 3, len(value), so.index, key, cell, KIND_INLINE)
                        out.add("")
                else:
                    rendered = [engine_escape(h) for h in headers]
                    line_no = out.add("| # | " + " | ".join(rendered) + " |")
                    col = 6
                    for i, text in enumerate(rendered):
                        _header_pieces(out, line_no, col, text, so.index, info["headers"][i], block.headers[i],
                                       cells, _gfm_raw, KIND_CELL)
                        col += len(text) + 3
                    out.add("|---:|" + "---|" * len(headers))
                    for (row_number, row_cells), row_keys in zip(block.rows, info["rows"], strict=True):
                        prefix = f"| {row_number} | "
                        escaped = [engine_escape(c) for c in row_cells]
                        line_no = out.add(prefix + " | ".join(escaped) + " |")
                        col = len(prefix)
                        for text, cell, key in zip(escaped, row_cells, row_keys, strict=True):
                            if key is not None:
                                out.piece(line_no, col, len(text), so.index, key, cell, KIND_CELL)
                            col += len(text) + 3
                out.add("")
                for note in info["notes"]:
                    _joined_line(out, so.index, note, paragraph)
                    out.add("")
            elif isinstance(block, FormView):
                if info["kind"] != "form":
                    raise SamefmtError("file_positions")
                out.add(f"### {words['form']} ({block.span})")
                out.add("")
                for title in info["titles"]:
                    _joined_line(out, so.index, title, paragraph)
                    out.add("")
                for (label, value), (lkey, vkey) in zip(block.items, info["pairs"], strict=True):
                    rl, rv = engine_label(label), inline(value)
                    line_no = out.add(f"- **{rl}** : {rv}")
                    if lkey is not None:
                        out.piece(line_no, 4, len(rl), so.index, lkey, label, KIND_LABEL)
                    if vkey is not None:
                        out.piece(line_no, 4 + len(rl) + 5, len(rv), so.index, vkey, value, KIND_INLINE)
                out.add("")
            else:
                if info["kind"] != "text":
                    raise SamefmtError("file_positions")
                out.add(f"### {words['cells']}")
                out.add("")
                for (ref, text), key in zip(block.items, info["items"], strict=True):
                    prefix = f"- {ref} : "
                    value = inline(text)
                    line_no = out.add(prefix + value)
                    out.piece(line_no, len(prefix), len(value), so.index, key, text, KIND_INLINE)
                out.add("")
    return out


def _inline_raw(text: str) -> str:
    return _NEWLINE_RE.sub("<br>", text)


def _direct(output: str, piece: str) -> int | None:
    """`lead` quand la tranche est le texte de la cellule aux blancs de bord près, sinon None / `lead` when the
    slice is the cell text up to edge whitespace, else None."""
    lead = len(output) - len(output.lstrip())
    for start in (0, lead):
        end = start + len(piece)
        if output[start:end] == piece and not output[:start].strip() and not output[end:].strip():
            return start
    return None


def build(capture: Any, protected_md: str) -> tuple[dict, dict]:
    """(cellules, noms) : {(feuille, (ligne, colonne)): [(début, fin, mode, sorte, lead), …]} dans l'ordre de
    protected_md, et {feuille: (début, fin)}. Lève SamefmtError("file_positions") si le rendu ne reproduit pas
    celui du moteur / (cells, names) in protected_md order; raises when the rendering differs from the engine's."""
    from gdprguardian.tabular._render import render_sheets

    out = _render(capture)
    body = "\n".join(out.lines).rstrip()
    reference = "\n".join(render_sheets(capture.views, "markdown", capture.language)).rstrip()
    if body != reference:
        raise SamefmtError("file_positions")
    tail = (protected_md or "").rstrip("\n")
    if not tail.endswith(body):
        raise SamefmtError("file_positions")
    starts: list[int] = []
    pos = len(tail) - len(body)
    for text in out.lines:
        starts.append(pos)
        pos += len(text) + 1
    cells: dict[tuple[int, tuple[int, int]], list[tuple[int, int, str, str, int]]] = {}
    names: dict[int, tuple[int, int]] = {}
    for line, col, length, sheet, cell, output, kind in out.items:
        start = starts[line] + col
        end = start + length
        piece = out.lines[line][col:col + length]
        if end > len(protected_md) or protected_md[start:end] != piece or not piece.strip():
            raise SamefmtError("file_positions")
        if cell is None:
            if sheet in names:
                raise SamefmtError("file_positions")
            names[sheet] = (start, end)
            continue
        lead = _direct(output, piece)
        if lead is not None:
            entry = (start, end, "t", KIND_CELL, lead)
        else:
            # Même règle de blancs des deux côtés : un libellé « Téléphone : » (espace insécable avant le deux-points,
            # comme la saisie française l'écrit) garde son espace insécable dans le rendu du moteur. Same whitespace
            # rule on both sides: a label ending with a no-break space before the colon keeps it in the rendering.
            if _RENDER[kind](output).strip() != piece.strip():
                raise SamefmtError("file_positions")
            entry = (start, end, "w", kind, 0)
        cells.setdefault((sheet, cell), []).append(entry)
    return cells, names


# --- Travail du processus isolé / isolated-process job ------------------------------------------------------------

def encode_raw(value: Any) -> Any:
    """Valeur brute en JSON : dates et durées étiquetées / raw value as JSON: temporal values tagged."""
    kind = type(value)
    if value is None or kind in (str, bool, int, float):
        return value
    if kind is dt.datetime:
        return {"dt": value.isoformat()}
    if kind is dt.date:
        return {"d": value.isoformat()}
    if kind is dt.time:
        return {"t": value.isoformat()}
    if kind is dt.timedelta:
        return {"td": [value.days, value.seconds, value.microseconds]}
    return str(value)


def decode_raw(value: Any) -> Any:
    """Inverse de `encode_raw` ; lève SamefmtError("file_positions") / inverse of `encode_raw`."""
    if value is None or type(value) in (str, bool, int, float):
        return value
    try:
        ((tag, payload),) = value.items()
        if tag == "dt":
            return dt.datetime.fromisoformat(payload)
        if tag == "d":
            return dt.date.fromisoformat(payload)
        if tag == "t":
            return dt.time.fromisoformat(payload)
        if tag == "td" and isinstance(payload, list) and len(payload) == 3 and all(type(p) is int for p in payload):
            return dt.timedelta(*payload)
    except (AttributeError, TypeError, ValueError):
        pass
    raise SamefmtError("file_positions")


def _pad_width(co: Any, booleans: tuple[str, str]) -> int:
    """Largeur des zéros ajoutés par le moteur à une cellule inchangée (0 : aucun) / zero-padding width the engine
    added to an unchanged cell (0: none)."""
    from gdprguardian.tabular._values import to_text

    base = to_text(co.raw, booleans)
    if base == co.text:
        return 0
    if co.text.isdigit() and co.text.isascii() and base.isdigit() and co.text == base.zfill(len(co.text)):
        return len(co.text)
    raise SamefmtError("file_positions")  # texte du moteur inexpliqué / unexplained engine text


def _removed_parts(original: str, output: str) -> list[str]:
    """Morceaux de `original` que le masquage a retirés (morceaux littéraux de `output` alignés dans l'ordre) ; sans
    alignement, l'original entier / substrings the masking removed; no alignment: the whole original."""
    from gdprguardian.tabular._persons import ANY_PLACEHOLDER_RE

    if output == original:
        return []
    removed: list[str] = []
    pos = 0
    for chunk in ANY_PLACEHOLDER_RE.split(output):
        if not chunk:
            continue
        found = original.find(chunk, pos)
        if found < 0:
            return [original]
        if found > pos:
            removed.append(original[pos:found])
        pos = found + len(chunk)
    if pos < len(original):
        removed.append(original[pos:])
    if not ANY_PLACEHOLDER_RE.search(output):  # généralisée (date → année) : la valeur entière / generalised
        removed.append(original)
    return [r.strip() for r in removed if r.strip()]


def _serial(value: Any, date1904: bool) -> str | None:
    """Numéro de série Excel d'une date seule (jamais écrit, balayé) / Excel serial of a date (swept, never written)."""
    if type(value) is dt.datetime and not (value.hour or value.minute or value.second or value.microsecond):
        value = value.date()
    if type(value) is not dt.date:
        return None
    epoch = dt.date(1904, 1, 1) if date1904 else dt.date(1899, 12, 30)
    days = (value - epoch).days
    return str(days) if days > 0 else None


def masked_values(capture: Any) -> list[str]:
    """Valeurs masquées par le moteur (morceaux retirés des cellules et des noms, nombres et dates d'origine des
    cellules masquées), pour le balayage relatif / values the engine masked, for the relative sweep."""
    from gdprguardian.tabular._values import float_text

    values: dict[str, None] = {}

    def add(text: str) -> None:
        text = str(text).strip()
        if text:
            values.setdefault(text, None)

    for so in capture.sheets:
        for part in _removed_parts(so.name, so.name_out):
            add(part)
        for co in so.cells.values():
            if co.output == co.text:
                continue
            for part in _removed_parts(co.text, co.output):
                add(part)
            raw = co.raw
            if type(raw) is float:
                add(float_text(raw))
                add(repr(raw).removesuffix(".0"))
            elif type(raw) is int:
                add(str(raw))
            elif type(raw) is str and raw != co.text:
                add(raw)
            serial = _serial(raw, capture.date1904)
            if serial is not None:
                add(serial)
    return list(values)


def job_payload(capture: Any, protected_md: str, lang: str) -> dict:
    """Travail des familles tableur pour le processus isolé (ProtectJob.cells) ; `values` sert aussi au balayage
    relatif (ProtectJob.values). Lève SamefmtError / spreadsheet families' job for the isolated process.

    {"v", "kind", "lang", "language", "booleans", "date1904", "md_len", "values",
     "sheets": [{"source", "name", "anchor", "hidden", "cells": [[ligne, colonne, sortie, brute, modifiée, zéros,
                 mode, sorte, lead, ancrages], …]}],
     "dropped": {genre du moteur: nombre}}  (comptes « non émis » : le classeur de valeurs dit ce qu'il ne reprend
     pas / "not emitted" counts: the values workbook says what it leaves out)
    `source` (nom d'origine) et `brute` (valeur d'origine) ne servent qu'à reconnaître les feuilles et cellules du
    fichier ; ils ne sont jamais écrits ni stockés / used only to recognise the file's sheets and cells.
    """
    if capture is None:
        raise SamefmtError("file_incomplete_read")
    try:
        cells, names = build(capture, protected_md)
    except SamefmtError:
        raise
    except Exception:
        raise SamefmtError("file_positions") from None
    sheets: list[dict] = []
    for so in capture.sheets:
        anchor = names.get(so.index)
        if anchor is None:
            raise SamefmtError("file_positions")
        rows: list[list[Any]] = []
        for (row, col), co in sorted(so.cells.items()):
            changed = co.output != co.text
            pad = 0 if changed else _pad_width(co, capture.booleans)
            pieces = cells.get((so.index, (row, col)), [])
            if pieces:
                first = pieces[0]
                mode, kind, lead = first[2], first[3], first[4]
                anchors: list[list[int]] = [[first[0], first[1]]]
                for start, end, *_rest in pieces[1:]:
                    if len(anchors) > MAX_ALT_ANCHORS:
                        break
                    if [start, end] not in anchors:
                        anchors.append([start, end])
            else:
                mode, kind, lead, anchors = "", "", 0, []
            rows.append([row, col, co.output, encode_raw(co.raw), changed, pad, mode, kind, lead, anchors])
        sheets.append({"source": so.name, "name": protected_md[anchor[0]:anchor[1]], "anchor": list(anchor),
                       "hidden": so.hidden, "cells": rows})
    dropped = {str(k): int(v) for k, v in (getattr(capture, "dropped", None) or {}).items()
               if isinstance(v, int) and v > 0}
    return {"v": PAYLOAD_VERSION, "kind": capture.kind, "lang": "en" if lang == "en" else "fr",
            "language": capture.language, "booleans": list(capture.booleans), "date1904": capture.date1904,
            "md_len": len(protected_md or ""), "values": masked_values(capture), "sheets": sheets,
            "dropped": dropped}


__all__ = ["KINDS", "PAYLOAD_VERSION", "build", "cell_key", "column_index", "column_letter", "decode_raw",
           "encode_raw", "job_payload", "masked_values", "name_key", "parse_key", "render_unit"]
