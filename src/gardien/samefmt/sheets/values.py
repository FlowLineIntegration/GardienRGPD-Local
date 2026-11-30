"""Famille « values » : classeur .xlsx des valeurs des cellules seulement / family "values": an .xlsx workbook of the
cell values only (contract D1, §2.7).

Pour les anciens formats (.xls, .xlsb), et en repli quand la mise en page d'un .xlsx/.xlsm/.ods ne peut pas être
refaite (`file_structure`, `file_unreadable`, `file_kind_mismatch`). Aucun fichier d'entrée n'est lu (`data` vaut
None) : le classeur est écrit depuis le travail du moteur, une feuille par feuille émise, aux mêmes coordonnées, les
valeurs masquées en texte, les nombres et booléens inchangés en valeurs, les dates en texte, sans aucun style repris.
For old formats (.xls, .xlsb), and as the fallback when a layout rebuild refuses. No input file is read: the
workbook is written from the engine's job, one sheet per emitted sheet, at the same coordinates, masked values as
text, unchanged numbers and booleans as values, dates as text, no style carried over.

S'exécute dans le processus isolé seulement / runs in the isolated process only.
"""

from __future__ import annotations

from typing import Any

from ..errors import SamefmtError
from ..types import ProtectJob, Target, Written
from . import build_units, load_payload, reread, sheet_names, verify
from . import xlsx as _xlsx

_STYLES = (
    b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    b'<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    b'<fonts count="1"><font><sz val="11"/><name val="Calibri"/><family val="2"/></font></fonts>'
    b'<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/>'
    b'</fill></fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
    b'<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
    b'<cellXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/></cellXfs>'
    b'<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>'
)
_MAX_ROWS, _MAX_COLS = 1_048_576, 16_384
# Comptes « non émis » du moteur → genres retirés du message (types.REMOVED_KINDS) / the engine's "not emitted"
# counts → removed kinds of the note.
_DROPPED_KINDS = {"hidden_sheets": "hidden", "chart_sheets": "charts", "charts": "charts", "images": "images",
                  "embedded_objects": "objects", "slicers": "objects", "rich_data": "objects",
                  "formulas": "formulas", "pivot_caches": "pivots", "external_links": "links",
                  "hyperlinks": "links", "connections": "links", "defined_names": "rules",
                  "revisions": "revisions", "headers_footers": "unread_text"}


def removed_counts(dropped: dict[str, int]) -> dict[str, int]:
    """Ce que le classeur de valeurs ne reprend pas, d'après les comptes du moteur : tout ce que le moteur n'a pas
    émis, plus la mise en forme (« formatting ») et les propriétés du fichier / what the values workbook leaves out,
    from the engine's counts: everything the engine did not emit, plus the formatting and the file properties."""
    out: dict[str, int] = {}
    for key, kind in _DROPPED_KINDS.items():
        if dropped.get(key, 0) > 0:
            out[kind] = out.get(kind, 0) + int(dropped[key])
    comments = max(int(dropped.get("comments", 0)), int(dropped.get("threaded_comments", 0)))
    if comments > 0:
        out["comments"] = comments
    if dropped.get("drawings", 0) > 0 and not any(out.get(k) for k in ("images", "charts", "objects")):
        out["objects"] = int(dropped["drawings"])
    if dropped.get("vba_projects", 0) > 0 or dropped.get("macro_sheets", 0) > 0:
        out["macros"] = 1
    out["formatting"] = 1
    out["properties"] = 1
    return out


def _sheet(cells: dict[tuple[int, int], Any]) -> bytes:
    """Feuille écrite en texte XML (rapide sur les grands classeurs) / sheet written as XML text (fast on large
    workbooks)."""
    out = ["<?xml version='1.0' encoding='UTF-8' standalone='yes'?>\n",
           f'<worksheet xmlns="{_xlsx.NS}" xmlns:r="{_xlsx.R_NS}"><sheetData>']
    current_row = -1
    for (row, col), cell in sorted(cells.items()):
        if not cell.shown:
            continue
        if row >= _MAX_ROWS or col >= _MAX_COLS:
            raise SamefmtError("file_structure")  # au-delà de la grille d'Excel / beyond Excel's grid
        if row != current_row:
            out.append(("</row>" if current_row >= 0 else "") + f'<row r="{row + 1}">')
            current_row = row
        ref = _xlsx.ref_of(row, col)
        raw = cell.raw
        if not cell.changed and not cell.pad and type(raw) is bool:
            out.append(f'<c r="{ref}" t="b"><v>{"1" if raw else "0"}</v></c>')
        elif not cell.changed and not cell.pad and type(raw) in (int, float) and raw == raw \
                and raw not in (float("inf"), float("-inf")):
            out.append(f'<c r="{ref}"><v>{repr(raw) if type(raw) is float else str(raw)}</v></c>')
        else:  # texte : valeur masquée, chaîne, date, nombre complété de zéros / text
            out.append(f'<c r="{ref}" t="inlineStr"><is>{_xlsx._plain_xml(cell.output)}</is></c>')
    if current_row >= 0:
        out.append("</row>")
    out.append("</sheetData></worksheet>")
    return "".join(out).encode("utf-8")


def protect(data: bytes | None, job: ProtectJob) -> Written:
    """Classeur de valeurs ; `data` n'est jamais lu / values workbook; `data` is never read."""
    payload = load_payload(job)
    names = sheet_names([s.name for s in payload.sheets])
    if not payload.sheets:
        raise SamefmtError("file_structure")
    sheets = [(name, _sheet(sheet.cells), []) for sheet, name in zip(payload.sheets, names, strict=True)]
    out = _xlsx.assemble(sheets, [], None, _STYLES, None, date1904=False)
    verify(reread(out, "xlsx", payload.booleans), payload.sheets, names)
    units, meta = build_units(payload.sheets, _xlsx._cell_part, _xlsx._name_part)
    meta["booleans"] = list(payload.booleans)
    meta["sheets"] = len(payload.sheets)
    return Written(out, units, removed_counts(payload.dropped), meta)


def read_units(data: bytes, target: Target, meta: dict) -> list[tuple[str, str, str]]:
    return _xlsx.read_units(data, target, meta)


def render_unit(text: str, unit: Any) -> str:
    return _xlsx.render_unit(text, unit)


def rewrite(data: bytes, target: Target, meta: dict, edits: dict) -> bytes:
    return _xlsx.rewrite(data, target, meta, edits)


def free_texts(data: bytes, target: Target) -> list[str]:
    return _xlsx.free_texts(data, target)


def check_structure(data: bytes, target: Target) -> None:
    _xlsx.check_structure(data, target)


__all__ = ["check_structure", "free_texts", "protect", "read_units", "removed_counts", "render_unit", "rewrite"]
