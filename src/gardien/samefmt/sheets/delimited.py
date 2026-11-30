"""Famille « delimited » : CSV et TSV réécrits dans leur forme d'origine / family "delimited": CSV and TSV rewritten
in their original form (contract §2.7 CSV/TSV).

Le fichier est décodé et découpé exactement comme le moteur (`_reader.decode_text`, séparateur : tabulation pour
.tsv, sinon `sniff_delimiter`, `csv.reader(strict=False)`), puis réécrit avec le même encodage, la même marque
d'ordre (BOM), le même séparateur, les mêmes fins de ligne, la même dernière fin de ligne, les guillemets partout
quand l'original les mettait partout, et la même longueur de chaque enregistrement. Un champ inchangé est écrit tel
qu'il a été lu (jamais complété de zéros) ; un champ masqué reçoit la sortie du moteur. Décodage avec pertes (octets
remplacés par U+FFFD) ou sortie impossible à encoder : refus. Le dialecte va dans la méta de la carte : aucun texte.
The file is decoded and split exactly as the engine does, then rewritten with the same encoding, BOM, delimiter,
line endings, final newline, quote-all style and record lengths. An unchanged field is written as read (never
zero-padded); a masked field gets the engine's output. Lossy decoding or unencodable output refuses. The dialect
goes in the map's meta: no text.

S'exécute dans le processus isolé seulement / runs in the isolated process only.
"""

from __future__ import annotations

import csv
import io
from typing import Any

from ..errors import SamefmtError
from ..types import ProtectJob, Target, Written
from . import build_units, check_text, edits_by_cell, load_payload, reread, units_from_read, verify
from .sheetmap import render_unit as _render_unit
from .xlsx import check_rewrite

_CODECS = frozenset({"utf-8", "utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be", "cp1252", "iso8859_15"})


def _codec(data: bytes) -> tuple[str, bytes]:
    """(encodage, BOM) exactement comme `_reader.decode_text` choisit / (codec, BOM) as decode_text decides."""
    from gdprguardian.tabular import _reader

    for bom, codec in _reader._BOMS:
        if data.startswith(bom):
            return codec, bom
    try:
        data.decode("utf-8")
        return "utf-8", b""
    except UnicodeDecodeError:
        pass
    encoding = "cp1252"
    from charset_normalizer import from_bytes

    best = from_bytes(data[:_reader._SNIFF_BYTES], cp_isolation=_reader._LEGACY_ENCODINGS).best()
    if best is not None:
        encoding = best.encoding
    return encoding, b""


def _decode(data: bytes, codec: str, bom: bytes) -> str:
    try:
        return data[len(bom):].decode(codec)
    except (UnicodeDecodeError, LookupError):
        raise SamefmtError("file_unreadable") from None  # décodage avec pertes / lossy decoding


def _records(text: str, delimiter: str) -> list[list[str]]:
    try:
        return list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=False))
    except csv.Error:
        raise SamefmtError("file_unreadable") from None


def _serialise(records: list[list[str]], dialect: dict) -> str:
    out = io.StringIO()
    writer = csv.writer(out, delimiter=dialect["delimiter"], lineterminator=dialect["eol"],
                        quoting=csv.QUOTE_ALL if dialect["quote_all"] else csv.QUOTE_MINIMAL)
    for record in records:
        writer.writerow(record)
    body = out.getvalue()
    if not dialect["final_newline"] and body.endswith(dialect["eol"]):
        body = body[: -len(dialect["eol"])]
    return body


def _encode(body: str, dialect: dict) -> bytes:
    try:
        return bytes.fromhex(dialect["bom"]) + body.encode(dialect["codec"])
    except (UnicodeEncodeError, LookupError, ValueError):
        raise SamefmtError("file_structure") from None  # sortie impossible à encoder / unencodable output


def dialect_of(data: bytes, ext: str) -> tuple[dict, list[list[str]]]:
    """Dialecte du fichier (sans texte) et ses enregistrements, comme le moteur les lit / the file's dialect (no
    text) and its records, as the engine reads them."""
    from gdprguardian.tabular import _reader

    text = _reader.decode_text(data)
    codec, bom = _codec(data)
    if codec not in _CODECS or _decode(data, codec, bom) != text:
        raise SamefmtError("file_unreadable")  # le moteur a lu autre chose / the engine read something else
    delimiter = "\t" if ext == "tsv" else _reader.sniff_delimiter(text)
    records = _records(text, delimiter)
    eol = "\r\n" if "\r\n" in text else "\r" if "\r" in text and "\n" not in text else "\n"
    base = {"codec": codec, "bom": bom.hex(), "delimiter": delimiter, "eol": eol,
            "final_newline": text.endswith(("\n", "\r"))}
    fields = sum(len(r) for r in records)
    quote_all = fields > 0 and text.count('"') >= 2 * fields
    for candidate in (quote_all, not quote_all):  # le style qui redonne l'original exact d'abord / exact one first
        if _serialise(records, {**base, "quote_all": candidate}) == text:
            quote_all = candidate
            break
    return {**base, "quote_all": quote_all}, records


def _part(_index: int, _is_name: bool = False) -> str:
    return ""


def protect(data: bytes | None, job: ProtectJob) -> Written:
    """CSV/TSV protégé dans sa forme d'origine ; lève SamefmtError / protected CSV/TSV in its original form."""
    if not data:
        raise SamefmtError("file_unreadable")
    payload = load_payload(job)
    ext = job.target.ext
    if payload.kind != ext or ext not in ("csv", "tsv") or len(payload.sheets) != 1:
        raise SamefmtError("file_kind_mismatch")
    sheet = payload.sheets[0]
    dialect, records = dialect_of(data, ext)
    seen = 0
    out_records: list[list[str]] = []
    for r, record in enumerate(records):
        row: list[str] = []
        for c, value in enumerate(record):
            cell = sheet.cells.get((r, c))
            if cell is None:
                if value and not value.isspace():
                    raise SamefmtError("file_positions")  # champ que le moteur n'a pas lu / field not read
                row.append(value)
                continue
            seen += 1
            if cell.raw != value:
                raise SamefmtError("file_structure")  # coordonnées décalées / coordinates differ
            row.append(check_text(cell.output) if cell.changed else value)  # inchangé : tel que lu / as read
        out_records.append(row)
    if seen != len(sheet.cells):
        raise SamefmtError("file_structure")
    out = _encode(_serialise(out_records, dialect), dialect)
    verify(reread(out, ext, payload.booleans), payload.sheets, None)
    units, meta = build_units(payload.sheets, _part, None)
    meta.update(dialect)
    meta["booleans"] = list(payload.booleans)
    return Written(out, units, {"properties": 1}, meta)


def read_units(data: bytes, target: Target, meta: dict) -> list[tuple[str, str, str]]:
    booleans = meta.get("booleans") or ["VRAI", "FAUX"]
    if not (isinstance(booleans, list) and len(booleans) == 2):
        raise SamefmtError("file_unchecked_text")
    return units_from_read(reread(data, target.ext, (str(booleans[0]), str(booleans[1]))), meta, _part, None)


def render_unit(text: str, unit: Any) -> str:
    return _render_unit(text, unit)


def _meta_dialect(meta: dict) -> dict:
    try:
        dialect = {"codec": str(meta["codec"]), "bom": str(meta["bom"]), "delimiter": str(meta["delimiter"]),
                   "eol": str(meta["eol"]), "quote_all": bool(meta["quote_all"]),
                   "final_newline": bool(meta["final_newline"])}
    except KeyError:
        raise SamefmtError("file_unchecked_text") from None
    if dialect["codec"] not in _CODECS or dialect["delimiter"] not in (";", "\t", ",", "|") \
            or dialect["eol"] not in ("\r\n", "\r", "\n"):
        raise SamefmtError("file_unchecked_text")
    return dialect


def rewrite(data: bytes, target: Target, meta: dict, edits: dict) -> bytes:
    """Version finale : champs modifiés remplacés, tout le reste écrit tel quel ; relu ensuite, 0 écart / final
    version: edited fields replaced, everything else as is; read back, zero mismatch."""
    dialect = _meta_dialect(meta)
    cells, names = edits_by_cell(edits, _part)
    if names or set(cells) - {0}:
        raise SamefmtError("file_unchecked_text")
    booleans = meta.get("booleans") or ["VRAI", "FAUX"]
    booleans = (str(booleans[0]), str(booleans[1]))
    before = reread(data, target.ext, booleans)
    records = _records(_decode(data, dialect["codec"], bytes.fromhex(dialect["bom"])), dialect["delimiter"])
    for (r, c), text in cells.get(0, {}).items():
        if r >= len(records) or c >= len(records[r]):
            raise SamefmtError("file_unchecked_text")
        records[r][c] = text
    out = _encode(_serialise(records, dialect), dialect)
    check_rewrite(before, cells, [n for n, _c in before], reread(out, target.ext, booleans))
    return out


def free_texts(data: bytes, target: Target) -> list[str]:
    """Le texte entier, décodé comme le moteur (séparateurs et guillemets compris) / the whole decoded text."""
    from gdprguardian.tabular import _reader

    return [_reader.decode_text(data)]


def check_structure(data: bytes, target: Target) -> None:
    """Décodable et lisible par le lecteur du moteur ; lève « file_structure » / decodable and readable."""
    try:
        reread(data, target.ext, ("VRAI", "FAUX"))
    except SamefmtError as exc:
        if exc.code == "file_timeout":
            raise
        raise SamefmtError("file_structure") from None


__all__ = ["check_structure", "dialect_of", "free_texts", "protect", "read_units", "render_unit", "rewrite"]
