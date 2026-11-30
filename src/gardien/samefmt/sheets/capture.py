"""Capture, cellule par cellule, des valeurs masquées par le moteur tableur / per-cell capture of the spreadsheet
engine's masked values (contract §2.2, D2).

Le moteur (`gdprguardian.tabular._pipeline._Job`, version épinglée 1.0.2) masque un classeur entier avec sa propre
portée et ne rend que du Markdown. `CaptureJob` en hérite et ne surcharge que `_markdown` : il garde les vues
(`SheetView`) et les feuilles préparées (`_Sheet`) d'où le Markdown est rendu. Aucun masquage n'est refait ici : chaque
valeur vient des vues du moteur, ou de `job.outputs` exactement comme `_Job._cell` (vérifié contre les titres et notes
rendus). Seules les coordonnées sont tenues. Le Markdown rendu est identique à `anonymize_document` (étude tabular p1).
Tout ce qui ne colle pas rend un code (refus, le fichier n'est pas créé), jamais une exception : l'import continue,
avec ses exports en texte.

The engine masks a whole workbook with its own scope and returns Markdown only. `CaptureJob` subclasses it and
overrides `_markdown` only, keeping the views and prepared sheets the Markdown is rendered from. Nothing is masked
again here: every value comes from the engine's views, or from `job.outputs` exactly as `_Job._cell` does. Only
coordinates are bookkept. Anything that does not fit gives a code (a refusal: no file), never an exception.

S'exécute dans le processus principal, comme le `_Job` du moteur (les cellules sont lues dans le bac à sable par
`load_sandboxed`) ; aucun fichier n'est analysé ici. Rien du document n'est journalisé : des codes seulement.
Runs in the main process, like the engine's `_Job` (cells are read in the sandbox by `load_sandboxed`); no file is
parsed here. Nothing from the document is logged: codes only.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from functools import cache
from pathlib import PurePath
from typing import Any

from ..types import PINNED_ENGINE

log = logging.getLogger("gardien.samefmt")

# Méthodes du `_Job` épinglé dont dépend la capture / methods of the pinned `_Job` the capture relies on.
_JOB_METHODS = ("run", "_markdown", "_view", "_table_view", "_cell", "_kept", "_prepare", "_table", "_form",
                "_joined", "_segment", "_emit")
_RENDER_NAMES = ("TEXTS", "WIDE_COLUMNS", "FormView", "SheetView", "TableView", "TextView", "escape_cell", "inline",
                 "paragraph", "_label", "render_sheets")
# Lecture incomplète : la même absence toucherait le classeur de valeurs (jamais de repli) / incomplete read.
_INCOMPLETE = ("oversized_sheets", "unreadable_sheets", "cell_limit_sheets", "truncated_rows")
_FORMATS = ("markdown",)


class Unsupported(Exception):
    """La capture ne peut pas être vérifiée (refus) ; `code` est un code de errors.REASONS / cannot be checked."""

    def __init__(self, code: str = "file_positions") -> None:
        super().__init__(code)
        self.code = code


@dataclass
class CellOut:
    """Une cellule lue et masquée par le moteur / one cell read and masked by the engine."""

    text: str  # texte vu par le moteur (après `_pad`) / text the engine saw (after `_pad`)
    output: str  # valeur rendue dans le Markdown / value rendered in the Markdown
    raw: Any  # valeur brute lue par calamine (str, float, bool, date…) / raw value read by calamine
    role: str  # header / data / total / title / note / form-label / form-value / text


@dataclass
class SheetOut:
    """Une feuille émise et ses cellules (coordonnées absolues, base 0) / one emitted sheet and its cells."""

    index: int
    name: str  # nom d'origine (jamais écrit) / original name (never written)
    name_out: str  # nom masqué par le moteur / name masked by the engine
    hidden: bool
    row0: int
    col0: int
    total_rows: int
    shown_rows: int
    cells: dict[tuple[int, int], CellOut] = field(default_factory=dict)
    # Une entrée par région, dans l'ordre du rendu (sheetmap) / one entry per region, in rendering order.
    blocks: list[dict] = field(default_factory=list)


@dataclass
class Capture:
    """Ce que sheetmap doit savoir pour placer protected_md sur les cellules / what sheetmap needs.

    Contient des valeurs d'origine (`CellOut.raw`, `CellOut.text`) : ne vit que le temps de l'import, en mémoire,
    jamais stockée ni journalisée. Holds original values: lives only during the import, in memory, never stored.
    """

    kind: str  # type de classeur du moteur : xlsx, xlsm, xls, xlsb, ods, csv, tsv / engine workbook kind
    language: str  # langue des textes du rendu (« fr », « en ») / language of the rendering's words
    booleans: tuple[str, str]  # textes des booléens vus par le moteur / boolean texts the engine saw
    date1904: bool
    views: list[Any]  # SheetView du moteur / the engine's SheetViews
    sheets: list[SheetOut]
    skipped: dict[str, int] = field(default_factory=dict)  # feuilles non émises (masquées…) / sheets not emitted
    # Comptes « non émis » du moteur (commentaires, formules, feuilles masquées…), des nombres seulement /
    # the engine's "not emitted" counts (comments, formulas, hidden sheets…), numbers only.
    dropped: dict[str, int] = field(default_factory=dict)


# --- Garde de version / version guard ----------------------------------------------------------------------------

def engine_version() -> tuple[str | None, str | None]:
    """(gdprguardian, gdprguardian-core) installés ; core None quand le noyau natif est absent / installed versions."""
    try:
        import gdprguardian

        main = getattr(gdprguardian, "__version__", None)
    except Exception:
        return None, None
    try:
        from importlib.metadata import PackageNotFoundError, version

        try:
            core: str | None = version("gdprguardian-core")
        except PackageNotFoundError:
            core = None
    except Exception:
        core = None
    return main, core


@cache
def engine_ok() -> bool:
    """Moteur à la version épinglée et API privées présentes (`_Job`, rendu, valeurs) / engine at the pinned
    version with the private APIs present. Le noyau natif peut manquer (repli Python du moteur, comme
    samefmt.engine_supported) / the native core may be missing."""
    main, core = engine_version()
    if main != PINNED_ENGINE or core not in (None, PINNED_ENGINE):
        return False
    try:
        from gdprguardian.tabular import _pipeline, _render, _values

        job = getattr(_pipeline, "_Job", None)
        if not isinstance(job, type) or any(not callable(getattr(job, name, None)) for name in _JOB_METHODS):
            return False
        if any(not hasattr(_render, name) for name in _RENDER_NAMES):
            return False
        return all(callable(getattr(_values, name, None)) for name in ("texts_of", "column_letter", "to_text"))
    except Exception:
        return False


@cache
def _capture_class() -> type:
    """Sous-classe du `_Job` épinglé, créée à la demande (l'import de ce module ne dépend pas de l'API privée) /
    subclass of the pinned `_Job`, created on demand."""
    from gdprguardian.tabular import _pipeline

    class CaptureJob(_pipeline._Job):  # type: ignore[name-defined,misc]
        """`_Job` qui garde les vues rendues ; sortie identique / `_Job` keeping the rendered views; same output."""

        captured: tuple | None = None

        def _markdown(self, views, sheets, package, read):  # type: ignore[no-untyped-def]
            self.captured = (views, sheets, package, read)
            return super()._markdown(views, sheets, package, read)

    return CaptureJob


# --- Point d'entrée / entry point --------------------------------------------------------------------------------

def run(data: bytes, neutral_name: str, anonymizer: Any, options: Any) -> tuple[Any, Capture | None, str | None]:
    """Classeur → (résultat, capture, code). Le résultat est celui de `anonymize_document` (même Markdown, même
    rapport) ; une DocumentError du moteur remonte comme avec lui. Un problème de capture ne lève jamais : capture
    None et un code (« file_engine_version », « file_incomplete_read », « file_positions », « file_internal »).
    Workbook → (result, capture, code). The result is `anonymize_document`'s; an engine DocumentError propagates as
    with it. A capture problem never raises: capture None and a code."""
    suffix = PurePath(str(neutral_name).replace("\\", "/")).suffix.lower()
    neutral = "document" + suffix  # comme anonymize_workbook / as anonymize_workbook does
    if not engine_ok():
        from gdprguardian.documents import anonymize_document

        log.info("capture tableur indisponible / spreadsheet capture unavailable: code=file_engine_version")
        return anonymize_document(data, neutral, anonymizer, options), None, "file_engine_version"
    if len(data) > options.max_bytes:  # même garde, même message que anonymize_document / same guard and message
        from gdprguardian.documents import DocumentTooLargeError

        raise DocumentTooLargeError(f"Fichier trop volumineux / file too large (> {options.max_bytes} octets/bytes)")
    job = _capture_class()(data, neutral, anonymizer, options)
    result = job.run()  # DocumentError : remonte comme anonymize_document / propagates like anonymize_document
    try:
        capture = _build(job, options)
    except Unsupported as exc:
        log.info("capture tableur refusée / spreadsheet capture refused: code=%s", exc.code)
        return result, None, exc.code
    except Exception as exc:  # jamais un échec d'import à cause de la capture / never fails the import
        log.warning("capture tableur en échec / spreadsheet capture failed: %s", type(exc).__name__)
        return result, None, "file_internal"
    return result, capture, None


def _build(job: Any, options: Any) -> Capture:
    if job.captured is None:
        raise Unsupported("file_internal")
    views, sheets, package, read = job.captured
    if read.cell_limit_reached or any(read.skipped.get(key) for key in _INCOMPLETE):
        raise Unsupported("file_incomplete_read")
    if any(view.total_rows > view.shown_rows for view in views):
        raise Unsupported("file_incomplete_read")
    if getattr(options, "table_format", "markdown") not in _FORMATS:
        raise Unsupported("file_positions")
    language = job.language
    booleans = ("VRAI", "FAUX") if language == "fr" else ("TRUE", "FALSE")
    out = [_sheet_map(job, index, view, sheet) for index, (view, sheet)
           in enumerate(zip(views, sheets, strict=True))]
    if len({s.name for s in out}) != len(out):
        raise Unsupported("file_positions")  # deux feuilles de même nom : coordonnées ambiguës / ambiguous names
    dropped: dict[str, int] = {}
    for counts in (getattr(package, "dropped", None) or {}, read.skipped):
        for key, value in counts.items():
            if isinstance(value, int) and value > 0:
                dropped[str(key)] = dropped.get(str(key), 0) + int(value)
    return Capture(str(package.kind), language, booleans, bool(getattr(package, "date1904", False)), list(views),
                   out, {str(k): int(v) for k, v in read.skipped.items() if v}, dropped)


# --- Carte des cellules / cell map -------------------------------------------------------------------------------

def _plain_cell(job: Any, sheet: Any, row: int, column: int) -> str:
    """`_Job._cell` sans `_emit` (aucun effet de bord sur les comptes) / `_Job._cell` without the tally."""
    text = sheet.texts[row][column]
    index = sheet.cells.get((row, column))
    return job.outputs[index] if index is not None else text


def _sheet_map(job: Any, number: int, view: Any, sheet: Any) -> SheetOut:
    from gdprguardian.tabular._render import FormView, TableView, TextView
    from gdprguardian.tabular._values import column_letter

    raw = sheet.raw
    so = SheetOut(number, raw.name, view.name, bool(raw.hidden), raw.row0, raw.col0, view.total_rows,
                  view.shown_rows)
    if len(view.blocks) != len(sheet.regions):
        raise Unsupported()

    def put(row: int, col: int, output: str, role: str) -> tuple[int, int]:
        key = (raw.row0 + row, raw.col0 + col)
        found = so.cells.get(key)
        if found is not None and found.output != output:
            raise Unsupported()  # une cellule, deux sorties / one cell, two outputs
        so.cells[key] = CellOut(sheet.texts[row][col], output, raw.rows[row][col], role)
        return key

    def joined(rows: list[int], rendered: list[str], columns: list[int], role: str) -> list[list]:
        lines = []
        if len(rows) != len(rendered):
            raise Unsupported()
        for row, text in zip(rows, rendered, strict=True):
            parts = [(c, _plain_cell(job, sheet, row, c)) for c in columns if sheet.texts[row][c]]
            if " ; ".join(p for _, p in parts) != text:
                raise Unsupported()  # titre ou note recomposé différent / rebuilt title or note differs
            lines.append([(put(row, c, p, role), p) for c, p in parts])
        return lines

    for index, (region, block) in enumerate(zip(sheet.regions, view.blocks, strict=True)):
        if region.kind == "table":
            if not isinstance(block, TableView):
                raise Unsupported()
            columns = sheet.columns[index]
            if len(columns) != len(block.headers):
                raise Unsupported()
            info: dict[str, Any] = {"kind": "table",
                                    "titles": joined(region.title_rows, block.titles, region.columns, "title"),
                                    "notes": joined(region.note_rows, block.notes, region.columns, "note"),
                                    "headers": [], "rows": []}
            so.blocks.append(info)
            for column, header_out in zip(columns, block.headers, strict=True):
                info["headers"].append(_header_cells(sheet, region, column, header_out, put))
            for number_row, cells in block.rows:
                row = number_row - raw.row0 - 1
                if not 0 <= row < len(sheet.texts) or (cells and len(cells) != len(columns)):
                    raise Unsupported()
                role = "total" if row in region.total_rows else "data"
                keys: list[tuple[int, int] | None] = []
                for column, value in zip(columns, cells, strict=True):
                    if sheet.texts[row][column.column] or value:
                        keys.append(put(row, column.column, value, role))
                    else:
                        keys.append(None)
                info["rows"].append(keys)
        elif region.kind == "form":
            if not isinstance(block, FormView):
                raise Unsupported()
            if not len(sheet.fields[index]) == len(block.items) == len(region.pairs):
                raise Unsupported()
            info = {"kind": "form", "titles": joined(region.title_rows, block.titles, region.columns, "title"),
                    "pairs": []}
            so.blocks.append(info)
            for (row, lcol, vcol), (label_out, value_out) in zip(region.pairs, block.items, strict=True):
                lkey = put(row, lcol, label_out, "form-label") if sheet.texts[row][lcol] else None
                vkey = put(row, vcol, value_out, "form-value") if sheet.texts[row][vcol] else None
                info["pairs"].append((lkey, vkey))
        else:
            if not isinstance(block, TextView):
                raise Unsupported()
            coords = [(r, c) for r in region.data_rows for c in region.columns if sheet.texts[r][c]]
            if len(coords) != len(block.items):
                raise Unsupported()
            info = {"kind": "text", "items": []}
            so.blocks.append(info)
            for (r, c), (ref, value) in zip(coords, block.items, strict=True):
                if ref != f"{column_letter(raw.col0 + c)}{raw.row0 + r + 1}":
                    raise Unsupported()
                info["items"].append(put(r, c, value, "text"))
    # Toute cellule non vide de la grille doit avoir sa sortie / every non-empty grid cell must be mapped.
    for r, row in enumerate(sheet.texts):
        for c, text in enumerate(row):
            if text and (raw.row0 + r, raw.col0 + c) not in so.cells:
                raise Unsupported()
    return so


def _header_cells(sheet: Any, region: Any, column: Any, header_out: str, put: Any) -> list[tuple[tuple[int, int], Any]]:
    """Cellule(s) d'en-tête d'une colonne : [(clé, fragment)], fragment None (en-tête entier), 0 (parent) ou 1
    (enfant). Les en-têtes sur deux lignes (« Parent / Enfant ») sont redécoupés et vérifiés.
    Header cell(s) of a column: [(key, fragment)], fragment None (whole header), 0 (parent) or 1 (child). Two-row
    headers ("Parent / Child") are split back and verified."""
    col = column.column
    if len(region.header_rows) == 1:
        row = region.header_rows[0]
        text = sheet.texts[row][col]
        if not text:  # en-tête vide : le nom vu par le moteur n'est pas dans la cellule / empty header cell
            return []
        if text.strip() != column.header:
            # En-tête lu ailleurs (nom de colonne d'un tableau Excel forgé) / header read elsewhere (forged table).
            raise Unsupported()
        return [(put(row, col, header_out, "header"), None)]
    if not region.header_rows:
        return []
    if len(region.header_rows) != 2:
        raise Unsupported()
    prow, crow = region.header_rows
    raw = sheet.raw
    spans = [(left, right) for top, left, _bottom, right in raw.merged if top == prow and right > left]
    child = sheet.texts[crow][col].strip()
    if spans:  # propriétaire de la fusion, sinon la cellule elle-même (comme `_join_headers`) / merge owner
        covering = [left for left, right in spans if left <= col <= right]
        owner = min(covering) if covering else (col if sheet.texts[prow][col].strip() else None)
    else:  # recopie vers la droite / forward fill to the right
        left_cols = [c for c in region.columns if c <= col and sheet.texts[prow][c].strip()]
        owner = left_cols[-1] if left_cols else None
    parent = sheet.texts[prow][owner].strip() if owner is not None else ""
    joined_in = f"{parent} / {child}" if parent and child and parent != child else child or parent
    if joined_in != column.header:
        raise Unsupported()
    if parent and child and parent != child:
        if header_out.count(" / ") != 1 or " / " in parent or " / " in child:
            raise Unsupported()  # masquage à cheval sur « / » / masking across the " / " separator
        p_out, c_out = header_out.split(" / ")
        return [(put(prow, owner, p_out, "header"), 0), (put(crow, col, c_out, "header"), 1)]
    keys: list[tuple[tuple[int, int], Any]] = []
    if child:
        keys.append((put(crow, col, header_out, "header"), None))
    if parent:
        keys.append((put(prow, owner, header_out, "header"), None))
    return keys


__all__ = ["Capture", "CellOut", "SheetOut", "Unsupported", "engine_ok", "engine_version", "run"]
