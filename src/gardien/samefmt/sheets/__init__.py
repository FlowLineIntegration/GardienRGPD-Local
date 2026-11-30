"""Tableurs dans leur format : familles « sheet » (xlsx, ods), « delimited » (csv, tsv) et « values » (xls, xlsb →
xlsx de valeurs) / spreadsheets in their own format: families "sheet", "delimited" and "values" (contract §2.2).

Côté processus principal : `capture` (valeurs masquées par le moteur, cellule par cellule) et `sheetmap` (positions
de protected_md → cellules, travail du processus isolé). Côté processus isolé : `xlsx`, `ods`, `delimited`,
`values`, qui suivent le protocole des familles (protect, read_units, render_unit, rewrite, free_texts,
check_structure) et les aides communes de ce module. Les valeurs écrites sont celles du moteur, jamais recalculées ;
chaque fichier écrit est relu par le lecteur du moteur et doit redonner exactement ces valeurs (0 écart).
Main-process side: `capture` and `sheetmap`. Isolated-process side: `xlsx`, `ods`, `delimited`, `values`, which follow
the family protocol, and the shared helpers of this module. The values written are the engine's, never recomputed;
every written file is read back by the engine's reader and must give exactly these values (0 mismatch).
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from time import perf_counter
from typing import Any

from ..errors import SamefmtError
from ..types import MAX_ALT_ANCHORS, ProtectJob, Unit
from .sheetmap import KIND_CELL, KINDS, PAYLOAD_VERSION, cell_key, decode_raw, name_key, parse_key, render_unit

MAX_CELL_TEXT = 32_767  # limite d'Excel par cellule / Excel's per-cell limit
MAX_SHEET_NAME = 31
READ_TIMEOUT_S = 60.0
_SHEET_BAD = re.compile(r"[:\\/?*\[\]\x00-\x1f]")
_MODES = frozenset({"t", "w", ""})
_PLAIN = (str, bool, int, float, type(None))  # valeurs brutes sans étiquette (decode_raw les rend telles quelles)
# Résultat d'une relecture : [(nom de feuille, {(ligne, colonne): texte})] / read-back result.
Reread = list[tuple[str, dict[tuple[int, int], str]]]


@dataclass(slots=True)
class CellJob:
    """Une cellule du travail : sortie du moteur, valeur brute, unité / one cell of the job."""

    row: int
    col: int
    output: str  # texte que le moteur a rendu ; c'est le texte que la relecture doit redonner / expected text
    raw: Any  # valeur d'origine (contrôle des coordonnées seulement) / original value (coordinate check only)
    changed: bool
    pad: int  # zéros ajoutés par le moteur à une cellule inchangée / zero padding of an unchanged cell
    mode: str  # "t" | "w" | "" (aucun ancrage : sortie vide) / no anchor: empty output
    kind: str
    lead: int
    anchors: tuple[tuple[int, int], ...]

    @property
    def shown(self) -> bool:
        """La cellule écrite n'est pas vide pour le lecteur du moteur / the written cell is not empty."""
        return bool(self.output) and not self.output.isspace()


@dataclass
class SheetJob:
    index: int
    source: str  # nom d'origine : sert à retrouver la feuille, jamais écrit / original name, never written
    name: str  # nom masqué tel que protected_md le montre / masked name as protected_md shows it
    anchor: tuple[int, int]
    hidden: bool
    cells: dict[tuple[int, int], CellJob] = field(default_factory=dict)


@dataclass
class SheetsJob:
    kind: str
    lang: str
    language: str
    booleans: tuple[str, str]
    date1904: bool
    md_len: int
    sheets: list[SheetJob]
    dropped: dict[str, int] = field(default_factory=dict)  # comptes « non émis » du moteur / "not emitted" counts


def load_payload(job: ProtectJob) -> SheetsJob:
    """Travail des tableurs, forme vérifiée ; lève SamefmtError("file_positions") / spreadsheet job, shape checked."""
    raw = job.cells
    try:
        if not isinstance(raw, dict) or raw.get("v") != PAYLOAD_VERSION:
            raise ValueError
        md_len = raw["md_len"]
        if type(md_len) is not int or md_len != len(job.protected_md):
            raise ValueError
        booleans = raw["booleans"]
        if not (isinstance(booleans, list) and len(booleans) == 2 and all(isinstance(b, str) for b in booleans)):
            raise ValueError
        sheets: list[SheetJob] = []
        for index, entry in enumerate(raw["sheets"]):
            start, end = entry["anchor"]
            if not (type(start) is int and type(end) is int and 0 <= start < end <= md_len):
                raise ValueError
            sheet = SheetJob(index, str(entry["source"]), str(entry["name"]), (start, end), bool(entry["hidden"]))
            if job.protected_md[start:end] != sheet.name:
                raise ValueError
            cells = sheet.cells
            for row, col, output, value, changed, pad, mode, kind, lead, anchors in entry["cells"]:
                if not (type(row) is int and type(col) is int and row >= 0 and col >= 0 and type(output) is str
                        and type(changed) is bool and type(pad) is int and pad >= 0 and mode in _MODES
                        and (kind in KINDS or (not mode and kind == "")) and type(lead) is int and lead >= 0):
                    raise ValueError
                pairs = []
                for s, e in anchors:
                    s, e = int(s), int(e)
                    if not 0 <= s < e <= md_len:
                        raise ValueError
                    pairs.append((s, e))
                if (not mode) != (not pairs) or len(pairs) > 1 + MAX_ALT_ANCHORS:
                    raise ValueError
                key = (row, col)
                if key in cells:
                    raise ValueError
                cells[key] = CellJob(row, col, output, value if type(value) in _PLAIN else decode_raw(value),
                                     changed, pad, mode, kind, lead, tuple(pairs))
            sheets.append(sheet)
        dropped = raw.get("dropped") or {}
        if not isinstance(dropped, dict) or any(not isinstance(k, str) or type(v) is not int or v < 0
                                                for k, v in dropped.items()):
            raise ValueError
        return SheetsJob(str(raw["kind"]), str(raw.get("lang") or "fr"), str(raw["language"]),
                         (booleans[0], booleans[1]), bool(raw["date1904"]), md_len, sheets, dict(dropped))
    except SamefmtError:
        raise
    except (KeyError, TypeError, ValueError, AttributeError):
        raise SamefmtError("file_positions") from None


# --- Noms de feuilles / sheet names ------------------------------------------------------------------------------

def sheet_name(name: str, used: set[str]) -> str:
    """Nom de feuille accepté par Excel : crochets → parenthèses (« (PERSONNE_1) »), « : \\ / ? * » retirés, sans
    apostrophe au bord, 31 caractères au plus, jamais « History », unique sans tenir compte de la casse.
    A sheet name Excel accepts: brackets → parentheses, forbidden characters removed, ≤ 31 chars, unique."""
    base = (name or "").replace("[", "(").replace("]", ")")
    base = " ".join(_SHEET_BAD.sub("", base).split()).strip("'").strip() or "Feuille"
    base = base[:MAX_SHEET_NAME].rstrip().rstrip("'") or "Feuille"
    if base.casefold() == "history":
        base = "History 1"
    candidate, n = base, 2
    while candidate.casefold() in used:
        suffix = f" ({n})"
        candidate = base[:MAX_SHEET_NAME - len(suffix)].rstrip() + suffix
        n += 1
    used.add(candidate.casefold())
    return candidate


def sheet_names(names: list[str]) -> list[str]:
    used: set[str] = set()
    return [sheet_name(n, used) for n in names]


# --- Texte des cellules / cell text --------------------------------------------------------------------------------

_XML_BAD = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\U0000fffe\U0000ffff]")
_X_ESCAPE = re.compile(r"_(?=x[0-9A-Fa-f]{4}_)")
_X_DECODE = re.compile(r"_x([0-9A-Fa-f]{4})_")


def ox_escape(text: str) -> str:
    """Texte OOXML : « _xHHHH_ » littéral protégé (_x005F_), caractères interdits en XML écrits « _xHHHH_ » /
    OOXML text: literal "_xHHHH_" protected, XML-forbidden characters written as "_xHHHH_"."""
    text = _X_ESCAPE.sub("_x005F_", text)
    return _XML_BAD.sub(lambda m: f"_x{ord(m.group()):04X}_", text)


def ox_decode(text: str) -> str:
    return _X_DECODE.sub(lambda m: chr(int(m.group(1), 16)), text)


def check_text(text: str) -> str:
    if len(text) > MAX_CELL_TEXT:
        raise SamefmtError("file_structure")  # Excel tronquerait la cellule / Excel would cut the cell
    return text


# --- Relecture par le lecteur du moteur / read-back with the engine's reader -----------------------------------

def reread(data: bytes, ext: str, booleans: tuple[str, str], *, include_names: bool = True) -> Reread:
    """Relit le fichier écrit avec le lecteur du moteur (calamine, sans bac à sable : on y est déjà) : pour chaque
    feuille, son nom et ses cellules non vides en coordonnées absolues. Lève SamefmtError("file_structure").
    Les mêmes octets relus dans le même travail (écriture, relecture des unités, contrôle de structure) ne sont lus
    qu'une fois : le résultat ne dépend que des octets (deux derniers gardés, jamais modifiés).
    Reads the written file back with the engine's reader: each sheet's name and non-empty cells. The same bytes read
    again in the same job are read once: the result depends on the bytes only (last two kept, never mutated)."""
    key = (hashlib.blake2b(data, digest_size=20).digest(), len(data), ext, tuple(booleans), include_names)
    found = _REREAD.get(key)
    if found is None:
        found = _reread(data, ext, booleans, include_names)
        _REREAD[key] = found
        while len(_REREAD) > 2:
            _REREAD.pop(next(iter(_REREAD)))
    return found


_REREAD: dict[tuple, Reread] = {}


def _reread(data: bytes, ext: str, booleans: tuple[str, str], include_names: bool) -> Reread:
    try:
        from gdprguardian.documents import DocumentOptions
        from gdprguardian.tabular import _reader
        from gdprguardian.tabular._values import texts_of

        deadline = perf_counter() + READ_TIMEOUT_S

        def check_time() -> None:
            if perf_counter() > deadline:
                raise SamefmtError("file_timeout")

        options = DocumentOptions(timeout_s=READ_TIMEOUT_S, sandbox=False)
        package, read = _reader.load(data, "document." + ext, options, check_time, False)
    except SamefmtError:
        raise
    except Exception:
        raise SamefmtError("file_structure") from None
    if read.cell_limit_reached or read.skipped or str(package.kind) not in _KINDS[ext]:
        raise SamefmtError("file_structure")
    out: Reread = []
    for sheet in read.sheets:
        cells: dict[tuple[int, int], str] = {}
        for r, row in enumerate(texts_of(sheet.rows, booleans)):
            for c, text in enumerate(row):
                if text:
                    cells[(sheet.row0 + r, sheet.col0 + c)] = text
        if sheet.total_rows > len(sheet.rows):
            raise SamefmtError("file_structure")
        out.append((sheet.name if include_names else "", cells))
    return out


_KINDS = {"xlsx": ("xlsx",), "ods": ("ods",), "csv": ("csv",), "tsv": ("tsv",)}


def expected_cells(sheet: SheetJob) -> dict[tuple[int, int], str]:
    """Cellules non vides que la relecture doit redonner, avec leur texte / non-empty cells the read-back must give."""
    return {key: cell.output for key, cell in sheet.cells.items() if cell.shown}


def unpad(text: str, pad: int) -> str:
    """Texte vu par le moteur d'une cellule dont il a complété les zéros / engine text of a zero-padded cell."""
    return text.zfill(pad) if pad and text.isdigit() and text.isascii() else text


def verify(got: Reread, sheets: list[SheetJob], names: list[str] | None) -> None:
    """Relecture == attendu (noms et cellules, 0 écart) ; lève SamefmtError("file_structure") / read-back equals
    the expected names and cells, zero mismatch."""
    if len(got) != len(sheets):
        raise SamefmtError("file_structure")
    for (name, cells), sheet, index in zip(got, sheets, range(len(sheets)), strict=True):
        if names is not None and name != names[index]:
            raise SamefmtError("file_structure")
        want = expected_cells(sheet)
        pads = {key: cell.pad for key, cell in sheet.cells.items() if cell.pad}
        seen = {key: unpad(text, pads.get(key, 0)) for key, text in cells.items()}
        if seen != want:
            raise SamefmtError("file_structure")


# --- Unités / units ------------------------------------------------------------------------------------------------

def build_units(sheets: list[SheetJob], cell_part: Any, name_part: Any) -> tuple[list[Unit], dict]:
    """Unités du fichier écrit (pour chaque feuille : son nom si `name_part`, puis ses cellules non vides, lignes
    puis colonnes) et la méta sans texte (zéros, sortes de rendu) / units of the written file and the text-free meta.
    Une cellule écrite sans ancrage refuse (« file_positions ») / a written cell without an anchor refuses."""
    units: list[Unit] = []
    pads: dict[str, int] = {}
    kinds: dict[str, str] = {}
    for sheet in sheets:
        index = sheet.index
        if name_part is not None:
            units.append(Unit(name_part(index), name_key(index), (sheet.anchor,), "m", 0))
        part = cell_part(index)
        for (row, col), cell in sorted(sheet.cells.items()):
            output = cell.output
            if not output or output.isspace():  # cellule vide pour le lecteur / empty for the reader
                continue
            mode = cell.mode
            if not cell.anchors or mode not in ("t", "w"):
                raise SamefmtError("file_positions")
            base = cell_key(index, row, col)
            kind = cell.kind if mode == "w" else KIND_CELL
            if kind != KIND_CELL:
                kinds[base] = kind
                key = f"{base}~{kind}"
            else:
                key = base
            if cell.pad:
                pads[base] = cell.pad
            units.append(Unit(part, key, cell.anchors, mode, cell.lead if mode == "t" else 0))
    return units, {"pad": pads, "kinds": kinds}


def units_from_read(got: Reread, meta: dict, cell_part: Any, name_part: Any) -> list[tuple[str, str, str]]:
    """(partie, clé, texte) des unités d'un fichier relu, dans l'ordre de `build_units` / units of a read-back
    file, in `build_units` order."""
    pads = meta.get("pad") or {}
    kinds = meta.get("kinds") or {}
    if not isinstance(pads, dict) or not isinstance(kinds, dict):
        raise SamefmtError("file_unchecked_text")
    out: list[tuple[str, str, str]] = []
    for index, (name, cells) in enumerate(got):
        if name_part is not None:
            out.append((name_part(index), name_key(index), name))
        part = cell_part(index)
        for (row, col) in sorted(cells):
            base = cell_key(index, row, col)
            kind = kinds.get(base, KIND_CELL) if kinds else KIND_CELL
            pad = pads.get(base, 0) if pads else 0
            if kind not in KINDS or type(pad) is not int:
                raise SamefmtError("file_unchecked_text")
            text = cells[(row, col)]
            out.append((part, base if kind == KIND_CELL else f"{base}~{kind}", unpad(text, pad) if pad else text))
    return out


def edits_by_cell(edits: dict, part_of: Any) -> tuple[dict[int, dict[tuple[int, int], str]], dict[int, str]]:
    """Modifications (unit_id → Edit) → {feuille: {(ligne, colonne): texte}} et {feuille: nom} / edits by cell."""
    cells: dict[int, dict[tuple[int, int], str]] = {}
    names: dict[int, str] = {}
    parts: dict[tuple[int, bool], str] = {}
    for uid, edit in edits.items():
        part, sep, key = str(uid).partition("\x00")
        if not sep:
            raise SamefmtError("file_unchecked_text")
        sheet, cell, _kind = parse_key(key)
        where = (sheet, cell is None)
        expected = parts.get(where)
        if expected is None:
            expected = parts[where] = part_of(sheet, cell is None)
        if part != expected:
            raise SamefmtError("file_unchecked_text")
        text = edit.apply()
        if cell is None:
            names[sheet] = text
        else:
            cells.setdefault(sheet, {})[cell] = check_text(text)
    return cells, names


__all__ = ["MAX_CELL_TEXT", "MAX_SHEET_NAME", "CellJob", "SheetJob", "SheetsJob", "build_units", "check_text",
           "edits_by_cell", "expected_cells", "load_payload", "ox_decode", "ox_escape", "render_unit", "reread",
           "sheet_name", "sheet_names", "units_from_read", "unpad", "verify"]
