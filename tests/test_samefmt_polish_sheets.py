"""Régressions de la troisième vérification, tableurs (leak-sheets, completeness, office-open).

Valeurs d'attributs énumérés ou numériques hors forme, propriétés des morceaux de texte riche, texte hors de ses
parents, valeurs des cellules ODS, polices nommées d'après une valeur masquée (décision du propriétaire : remplacées,
jamais refusées), mots d'unité des formats de nombre. Moteur réel, données fictives.
Regressions of the third verification round, spreadsheets. Real engine, fictitious data.
"""

from __future__ import annotations

import io
import re
import zipfile

import pytest

import samefmt_sheet_docs as docs
from _core_support import use_tmp_home
from gardien.samefmt.sheets import keep, ods, xlsx
from gardien.samefmt.types import FAMILY

MARK = re.compile(r"Zorglub\w*")
IDENT = ("Camille Fictive", "Laurent Exemple", "camille.fictive@exemple.fr")


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    use_tmp_home(tmp_path, monkeypatch)


def protect(data: bytes, ext: str) -> tuple[dict, bytes | None, object]:
    result, cap, code = docs.capture_doc(data, ext)
    assert code is None, code
    job = docs.protect_job(ext, result, cap)
    meta, out = docs.run_protect(data, job)
    return meta, out, job


def every_xml(out: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(out)) as z:
        return "\n".join(z.read(n).decode("utf-8", "replace") for n in z.namelist() if n.endswith(".xml"))


ROWS = ('<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
        '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2" t="s"><v>3</v></c></row>'
        '<row r="3"><c r="A3" t="s"><v>4</v></c><c r="B3" t="s"><v>5</v></c></row>')
SST = ["<si><t>Nom</t></si>", "<si><t>Note</t></si>", "<si><t>Camille Fictive</t></si>",
       "<si><t>Dossier complet</t></si>", "<si><t>Laurent Exemple</t></si>", "<si><t>En attente</t></si>"]


def styles(font: str = "Calibri", extra_xf: str = "") -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/'
        f'2006/main"><fonts count="1"><font><sz val="11"/><name val="{font}"/></font></fonts>'
        '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/>'
        '</fill></fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        f'<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>{extra_xf}</cellXfs>'
        '</styleSheet>')


# --- xlsx : valeurs typées, texte riche, parents / typed values, rich text, parents -------------------------------

def test_xlsx_enumerated_and_numeric_values_off_shape_go() -> None:
    xf = ('<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment '
          'horizontal="Camille Fictive" vertical="Zorglub01"/><protection locked="Zorglub02"/></xf>')
    data = docs.styled_xlsx(ROWS, SST, styles(extra_xf=xf))
    data = docs.repack(data, {"xl/worksheets/sheet1.xml": lambda b: b.replace(
        b"<sheetData>", b'<sheetViews><sheetView view="Zorglub03" zoomScale="Laurent Exemple" workbookViewId="0"/>'
        b'</sheetViews><sheetData>').replace(
        b"</sheetData>", b'</sheetData><pageMargins left="0.7" right="0.7" top="0.75" bottom="0.75" header="0.3" '
        b'footer="Zorglub04"/><pageSetup paperHeight="Laurent Exemple" paperWidth="210mm" orientation="landscape"/>')})
    meta, out, _job = protect(data, ".xlsx")
    assert meta["ok"], meta
    text = every_xml(out)
    assert not MARK.search(text) and "Fictive" not in text and "Laurent" not in text
    assert 'paperWidth="210mm"' in text and 'orientation="landscape"' in text
    xlsx.check_structure(out, FAMILY[".xlsx"])


def test_xlsx_rich_run_properties_are_checked_and_swept() -> None:
    sst = list(SST)
    sst[3] = ('<si><r><rPr><rFont val="Zorglub10"/><u val="Zorglub11"/><b/></rPr><t xml:space="preserve">Dossier '
              '</t></r><r><rPr><sz val="11"/><rFont val="Calibri"/></rPr><t>complet</t></r></si>')
    meta, out, _job = protect(docs.styled_xlsx(ROWS, sst, styles()), ".xlsx")
    assert meta["ok"], meta
    shared = zipfile.ZipFile(io.BytesIO(out)).read("xl/sharedStrings.xml").decode("utf-8")
    assert "Zorglub11" not in shared and "<u/>" in shared and 'rFont val="Calibri"' in shared
    assert "Zorglub10" in xlsx.free_texts(out, FAMILY[".xlsx"])  # nom de police balayé / font name swept
    bad = docs.repack(out, {"xl/sharedStrings.xml": lambda b: b.replace(b"<b/>", b'<u val="Zorglub12"/>', 1)})
    with pytest.raises(Exception):  # noqa: B017 - SamefmtError("file_structure")
        xlsx.check_structure(bad, FAMILY[".xlsx"])


def test_xlsx_text_outside_cells_goes() -> None:
    data = docs.styled_xlsx(ROWS, SST, styles())
    data = docs.repack(data, {"xl/worksheets/sheet1.xml": lambda b: b.replace(
        b"<sheetData>", b'<sheetPr><is><t>Zorglub20</t></is></sheetPr><sheetViews><sheetView workbookViewId="0">'
        b'<t>Zorglub21</t></sheetView></sheetViews><cols><col min="1" max="2" width="20"><v>Zorglub22</v></col>'
        b'</cols><sheetData>')})
    meta, out, _job = protect(data, ".xlsx")
    assert meta["ok"], meta
    assert not MARK.search(every_xml(out)) and meta["removed"]["unread_text"] >= 3
    sheet = zipfile.ZipFile(io.BytesIO(out)).read("xl/worksheets/sheet1.xml")
    bad = docs.repack(out, {"xl/worksheets/sheet1.xml": lambda b: b.replace(
        b"<sheetData>", b"<sheetPr><is><t>x</t></is></sheetPr><sheetData>", 1)})
    assert b"<sheetPr><is>" not in sheet
    with pytest.raises(Exception):  # noqa: B017 - SamefmtError("file_structure")
        xlsx.check_structure(bad, FAMILY[".xlsx"])


def test_structured_values_and_parents_in_the_keep_list() -> None:
    words = keep.words("solid none")
    assert keep.structured("0.06pt solid #000000", words) and keep.structured("A1:B2 C3", words)
    assert keep.structured("PT12H30M00S", words) and keep.structured("2026-03-04T10:00:00", words)
    assert not keep.structured("Laurent Exemple", words) and not keep.structured("true Zorglub", words)
    assert xlsx.value_ok(f"{{{xlsx.NS}}}alignment", "horizontal", "center")
    assert not xlsx.value_ok(f"{{{xlsx.NS}}}alignment", "horizontal", "Camille Fictive")
    assert xlsx.value_ok(f"{{{xlsx.NS}}}name", "val", "Times New Roman")  # police : balayée / font: swept


# --- ODS : valeurs typées, parents, cellules / typed values, parents, cells ---------------------------------------

def _ods(edit_content: object = None, edit_styles: object = None) -> bytes:
    data = docs.build_libreoffice_ods()
    edits = {}
    if edit_content is not None:
        edits["content.xml"] = edit_content
    if edit_styles is not None:
        edits["styles.xml"] = edit_styles
    return docs.repack(data, edits)


def test_ods_enumerated_values_off_shape_go() -> None:
    data = _ods(lambda b: b.replace(
        b'style:writing-mode="lr-tb" zz:contact', b'style:writing-mode="lr-tb" table:tab-color="Zorglub30" '
        b'table:align="Laurent Exemple" zz:contact').replace(
        b'fo:background-color="#ffff00"', b'fo:background-color="#ffff00" fo:border="Zorglub31 solid"'))
    meta, out, _job = protect(data, ".ods")
    assert meta["ok"], meta
    text = every_xml(out)
    assert not MARK.search(text) and 'table:align="Laurent' not in text and "Zorglub31" not in text
    ods.check_structure(out, FAMILY[".ods"])


def test_ods_text_outside_cells_and_formats_goes() -> None:
    data = _ods(lambda b: b.replace(
        b'table:default-cell-style-name="Default"/>', b'table:default-cell-style-name="Default"><text:p>Zorglub40'
        b'</text:p></table:table-column>').replace(
        b'<style:style style:name="co1" style:family="table-column">', b'<style:style style:name="co1" '
        b'style:family="table-column"><number:text>Zorglub41</number:text>'))
    meta, out, _job = protect(data, ".ods")
    assert meta["ok"], meta
    assert not MARK.search(every_xml(out)) and meta["removed"]["unread_text"] >= 2
    ods.check_structure(out, FAMILY[".ods"])


# --- Polices (décision du propriétaire) / fonts (owner's decision) ----------------------------------------------

def _people_xlsx(first: str, font: str) -> bytes:
    import xlsxwriter

    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True})
    fmt = wb.add_format({"font_name": font})
    ws = wb.add_worksheet("Agents")
    rows = [["Nom", "Prénom", "Ville"], ["Durand", first, "Antibes"], ["Petit", "Laurent", "Valbonne"],
            ["Moreau", "Camille", "Vence"]]
    for r, row in enumerate(rows):
        for c, v in enumerate(row):
            ws.write_string(r, c, v, fmt)
    wb.close()
    return buf.getvalue()


@pytest.mark.parametrize(("first", "font"), [("Marianne", "Marianne"), ("Shruti", "Calibri")])
def test_xlsx_font_named_after_a_masked_first_name_becomes_calibri(first: str, font: str) -> None:
    data = _people_xlsx(first, font)
    meta, out, job = protect(data, ".xlsx")
    assert first not in job.protected_md  # le moteur masque le prénom / the engine masks the first name
    assert meta["ok"], meta
    assert first not in every_xml(out) and "Calibri" in every_xml(out)
    assert meta["removed"]["properties"] == 2
    xlsx.check_structure(out, FAMILY[".xlsx"])


def test_ods_font_named_after_a_masked_first_name_becomes_liberation_sans() -> None:
    data = _ods(lambda b: b.replace(
        b"<office:automatic-styles>", b'<office:font-face-decls><style:font-face style:name="Marianne" '
        b'svg:font-family="Marianne" style:font-family-generic="swiss"/></office:font-face-decls>'
        b"<office:automatic-styles>", 1).replace(
        b'style:data-style-name="N101">', b'style:data-style-name="N101"><style:text-properties '
        b'style:font-name="Marianne"/>', 1).replace(b">Camille Fictive<", b">Marianne<").replace(
        b">Nom<", b">Pr\xc3\xa9nom<"))
    meta, out, job = protect(data, ".ods")
    if "Marianne" in job.protected_md:
        pytest.skip("le moteur ne masque pas ce prénom ici / the engine does not mask this first name here")
    assert meta["ok"], meta
    text = every_xml(out)
    assert "Marianne" not in text and "Liberation Sans" in text and meta["removed"]["properties"] == 2
    ods.check_structure(out, FAMILY[".ods"])


# --- Formats de nombre / number formats -------------------------------------------------------------------------

@pytest.mark.parametrize(("code", "kept"), [('0" jours"', True), ('"N° "0', True), ('0" personnes"', True),
                                            ('0" mois"', True), ('0" Camille Fictive"', False),
                                            ('"Réf. "@', True), ('0" Zorglub jours"', False)])
def test_number_format_unit_words_are_kept(code: str, kept: bool) -> None:
    assert (xlsx.neutral_numfmt(code) == code) is kept
