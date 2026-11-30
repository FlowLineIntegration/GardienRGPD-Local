"""Vrai classeur Excel 97-2003 (.xls, BIFF8) fictif écrit à la main, pour la famille « values » / a genuine,
hand-written BIFF8 .xls workbook (fictitious values) for the "values" family.

Conteneur Compound File v3 (secteurs de 512 octets, une FAT, un flux « Workbook » de 4 096 octets au moins pour rester
hors du mini-flux), enregistrements BOF, CODEPAGE, WINDOW1, FONT, XF, BOUNDSHEET8, SST, EOF, puis par feuille BOF,
DIMENSIONS, LABELSST ou NUMBER, WINDOW2, EOF. Les textes sont en UTF-16.
Compound File v3 container (512-byte sectors, one FAT, a "Workbook" stream of at least 4,096 bytes to stay out of the
mini stream); the usual BIFF8 records; strings in UTF-16.
"""

from __future__ import annotations

import struct

FREESECT = 0xFFFFFFFF
ENDOFCHAIN = 0xFFFFFFFE
FATSECT = 0xFFFFFFFD
NOSTREAM = 0xFFFFFFFF
OLE_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def _rec(rtype: int, payload: bytes) -> bytes:
    assert len(payload) <= 8224
    return struct.pack("<HH", rtype, len(payload)) + payload


def _bof(dt: int) -> bytes:
    return _rec(0x0809, struct.pack("<HHHHII", 0x0600, dt, 0x0DBB, 0x07CC, 0x00000041, 0x00000006))


def _ustr16(s: str) -> bytes:  # XLUnicodeString, longueur sur 2 octets / 2-byte length
    return struct.pack("<HB", len(s), 1) + s.encode("utf-16-le")


def _ustr8(s: str) -> bytes:  # ShortXLUnicodeString
    return struct.pack("<BB", len(s), 1) + s.encode("utf-16-le")


def _font(name: str = "Arial") -> bytes:
    return _rec(0x0031, struct.pack("<HHHHHBBBB", 200, 0, 0x7FFF, 400, 0, 0, 0, 0, 0) + _ustr8(name))


def _xf(style: bool) -> bytes:
    flags = 0x0001 | (0x0004 | 0xFFF0 if style else 0)  # verrouillé, style / locked, style
    return _rec(0x00E0, struct.pack("<HHH", 0, 0, flags) + bytes(14))


def build_xls(sheets: list[tuple[str, list[list[object]]]]) -> bytes:
    """`sheets` : [(nom, lignes)] ; une cellule est un texte (chaîne partagée), un nombre ou None / a cell is a
    string (shared string), a number or None."""
    strings: list[str] = []
    index: dict[str, int] = {}
    total = 0
    for _name, rows in sheets:
        for row in rows:
            for v in row:
                if isinstance(v, str):
                    total += 1
                    if v not in index:
                        index[v] = len(strings)
                        strings.append(v)

    def sheet_stream(rows: list[list[object]]) -> bytes:
        ncols = max((len(r) for r in rows), default=0)
        out = _bof(0x0010) + _rec(0x0200, struct.pack("<IIHHH", 0, len(rows), 0, ncols, 0))
        for r, row in enumerate(rows):
            for c, v in enumerate(row):
                if v is None:
                    continue
                if isinstance(v, str):
                    out += _rec(0x00FD, struct.pack("<HHHI", r, c, 15, index[v]))
                else:
                    out += _rec(0x0203, struct.pack("<HHHd", r, c, 15, float(v)))
        out += _rec(0x023E, struct.pack("<HHHHHHHHH", 0x06B6, 0, 0, 64, 0, 0, 0, 0, 0))
        return out + _rec(0x000A, b"")

    sst = struct.pack("<II", total, len(strings)) + b"".join(_ustr16(s) for s in strings)
    head = _bof(0x0005) + _rec(0x0042, struct.pack("<H", 1200))
    head += _rec(0x003D, struct.pack("<HHHHHHHHH", 0, 0, 0x4000, 0x2000, 0x0038, 0, 0, 1, 600))
    head += b"".join(_font() for _ in range(4)) + b"".join(_xf(i < 15) for i in range(16))
    bodies = [sheet_stream(rows) for _name, rows in sheets]
    bound_len = sum(len(_rec(0x0085, struct.pack("<IBB", 0, 0, 0) + _ustr8(name))) for name, _rows in sheets)
    tail = _rec(0x00FC, sst) + _rec(0x000A, b"")
    offset = len(head) + bound_len + len(tail)
    bounds = b""
    for (name, _rows), body in zip(sheets, bodies, strict=True):
        bounds += _rec(0x0085, struct.pack("<IBB", offset, 0, 0) + _ustr8(name))
        offset += len(body)
    return _cfb("Workbook", head + bounds + tail + b"".join(bodies))


def _cfb(name: str, stream: bytes) -> bytes:
    if len(stream) < 4096:  # hors du mini-flux : l'appelant ajoute des lignes / outside the mini stream: add rows
        raise ValueError("Workbook stream must be at least 4096 bytes")
    nsect = (len(stream) + 511) // 512
    assert 2 + nsect <= 128
    fat = [FATSECT, ENDOFCHAIN] + [3 + i for i in range(nsect - 1)] + [ENDOFCHAIN]
    fat += [FREESECT] * (128 - len(fat))
    header = OLE_SIGNATURE + bytes(16) + struct.pack("<HHHHH", 0x003E, 0x0003, 0xFFFE, 9, 6) + bytes(6)
    header += struct.pack("<IIIIIIIII", 0, 1, 1, 0, 4096, ENDOFCHAIN, 0, ENDOFCHAIN, 0)
    header += struct.pack("<I", 0) + struct.pack("<I", FREESECT) * 108
    assert len(header) == 512

    def entry(ename: str, etype: int, child: int, start: int, size: int) -> bytes:
        raw = (ename + "\x00").encode("utf-16-le") if ename else b""
        e = raw.ljust(64, b"\x00") + struct.pack("<HBB", len(raw), etype, 1 if ename else 0)
        e += struct.pack("<III", NOSTREAM, NOSTREAM, child) + bytes(36) + struct.pack("<IQ", start, size)
        assert len(e) == 128
        return e

    directory = entry("Root Entry", 5, 1, ENDOFCHAIN, 0) + entry(name, 2, NOSTREAM, 2, len(stream))
    directory += entry("", 0, NOSTREAM, 0, 0) * 2
    return header + struct.pack("<128I", *fat) + directory + stream.ljust(nsect * 512, b"\x00")


def suivi_xls() -> bytes:
    """Classeur de suivi fictif : deux feuilles de personnes et une feuille de mesures / fictitious tracking book."""
    people = [["Nom", "Courriel", "Téléphone", "Note"],
              ["Camille Fictive", "camille.fictive@exemple.fr", "06 98 76 54 32", "suivie pour un diabète"],
              ["Laurent Exemple", "laurent.exemple@exemple.fr", "07 11 22 33 44", "RAS"]]
    union = [["Nom", "Engagement"], ["Camille Fictive", "adhérente du syndicat Solidaires"]]
    measures = [["Mesure", "Valeur"]] + [[f"m{i}", i * 1.5] for i in range(260)]
    return build_xls([("Suivi", people), ("Engagements", union), ("Mesures", measures)])


XLS_SECRETS = ("Camille Fictive", "camille.fictive@exemple.fr", "06 98 76 54 32", "laurent.exemple@exemple.fr")

# Vrai classeur binaire .xlsb écrit par Microsoft Excel (365, par COM, instance neuve et cachée) : feuille « Suivi »
# (noms, courriels, téléphone en texte et en nombre, montant, formule, date, cellule en partie en gras), feuille
# masquée « Archive », commentaire et propriétés portant le marqueur « Zorglub ». Valeurs fictives ; le nom du compte
# Windows (auteur du commentaire, lastModifiedBy) et le dossier d'enregistrement qu'Excel écrit ont été remplacés, à
# longueur égale, par des valeurs fictives, les dates par 2026-01-01 (Excel l'ouvre sans réparation). 8 434 octets.
# A genuine .xlsb written by Excel; fictitious values; the Windows account name and save folder Excel writes were
# replaced, at the same length, with fictitious ones (Excel opens it without repair).
XLSB_SHA256 = "a05d380bea317987ee7c0b44d95795ec81df9f647bd91127a1c2a96713618a18"
XLSB_MARKER = "Zorglub"
_XLSB_B64 = (
    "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"
    "BgAAAAASABIAxQQAABccAAAAAA=="
)


def suivi_xlsb() -> bytes:
    """Le classeur .xlsb écrit par Excel (voir plus haut), vérifié par son empreinte / the Excel-written .xlsb,
    checked by its digest."""
    import base64
    import hashlib

    data = base64.b64decode("".join(_XLSB_B64))
    if hashlib.sha256(data).hexdigest() != XLSB_SHA256:
        raise ValueError("fixture .xlsb abîmée / damaged .xlsb fixture")
    return data
