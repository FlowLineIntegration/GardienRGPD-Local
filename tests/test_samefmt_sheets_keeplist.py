"""Tableurs : listes blanches d'éléments et d'attributs, noms de styles neutres, formats de nombre jugés par suites,
relecture du texte riche, comptes du classeur de valeurs (moteur réel, données fictives) / spreadsheets: element
and attribute keep-lists, neutral style names, number formats judged by runs, rich-text read-back, values-workbook
counts (real engine, fictitious data). Constats du vérificateur « leak-sheets » et « final-ux-docs ».
"""

from __future__ import annotations

import io
import re
import zipfile
from types import SimpleNamespace

import pytest
from lxml import etree

import samefmt_sheet_docs as docs
from _core_support import use_tmp_home
from gardien.samefmt.errors import SamefmtError
from gardien.samefmt.types import FAMILY, VALUES_TARGET

ODF_STYLE = "urn:oasis:names:tc:opendocument:xmlns:style:1.0"
MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
SECRETS = ("laurent", "exemple", "camille", "fictive", "zk")


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    use_tmp_home(tmp_path, monkeypatch)


def _protect(data: bytes, ext: str, target=None) -> SimpleNamespace:
    result, cap, code = docs.capture_doc(data, ext)
    assert code is None, code
    job = docs.protect_job(ext, result, cap, target)
    meta, out = docs.run_protect(None if target is VALUES_TARGET else data, job)
    return SimpleNamespace(result=result, job=job, meta=meta, out=out)


def _readable(data: bytes) -> str:
    """Tout le texte du paquet, avec les noms ODF décodés (« _20_ » → espace), « _ » et « \\ » comme séparateurs /
    every text of the package, ODF names decoded, "_" and "\\" as separators."""
    text = docs.all_text(data)
    text = re.sub(r"_([0-9A-Fa-f]{2})_", lambda m: chr(int(m.group(1), 16)), text)
    return text.replace("_", " ").replace("\\", "").casefold()


def _leaks(data: bytes, reference: str) -> list[str]:
    hay = _readable(data)
    ref = reference.casefold()
    return [w for w in SECRETS if re.search(rf"(?<![a-z]){w}", hay) and not re.search(rf"(?<![a-z]){w}", ref)]


# --- ODS : styles de page et styles nommés d'après une personne / page styles and person-named styles -------------

@pytest.fixture(scope="module")
def ods_run() -> SimpleNamespace:
    return _protect(docs.build_libreoffice_ods(), ".ods")


def test_ods_page_style_named_after_the_sheet_is_renamed(ods_run) -> None:
    """Constat critique : LibreOffice nomme le style de page d'après la feuille (« PageStyle_Laurent_20_Exemple ») ;
    la feuille est masquée, son nom ne doit survivre nulle part / critical finding: the page style is named after
    the sheet; once the sheet is masked, its name must survive nowhere."""
    assert ods_run.meta["ok"], ods_run.meta
    md = ods_run.result.markdown
    assert "Laurent Exemple" not in md and "Feuille : [PERSONNE_" in md  # la feuille est bien masquée / masked
    z = zipfile.ZipFile(io.BytesIO(ods_run.out))
    styles = etree.fromstring(z.read("styles.xml"))
    content = etree.fromstring(z.read("content.xml"))
    masters = [el.get(f"{{{ODF_STYLE}}}name") for el in styles.iter(f"{{{ODF_STYLE}}}master-page")]
    assert masters == ["Default", "PageStyle1"]
    refs = {el.get(f"{{{ODF_STYLE}}}master-page-name") for el in content.iter(f"{{{ODF_STYLE}}}style")} - {None}
    assert refs == {"PageStyle1"}
    assert _leaks(ods_run.out, md) == []
    assert docs.mismatches(ods_run.out, "ods", ods_run.job) == 0


def test_ods_common_style_names_are_neutral_and_references_follow(ods_run) -> None:
    """Constat moyen : un style de cellule nommé « Camille_20_Fictive » / a cell style named after a person."""
    z = zipfile.ZipFile(io.BytesIO(ods_run.out))
    styles = z.read("styles.xml").decode()
    content = z.read("content.xml").decode()
    common = re.findall(r'<style:style style:name="([^"]+)"', styles)
    assert common[0] == "Default" and all(re.fullmatch(r"Default|Style\d+", n) for n in common)
    assert "display-name" not in styles and "display-name" not in content
    parents = set(re.findall(r'style:parent-style-name="([^"]+)"', content))
    assert parents <= set(common) and len(parents) == 2  # « Camille_20_Fictive » → « StyleN », « Default » gardé
    automatic = re.findall(r'<(?:style:style|number:number-style) style:name="([^"]+)"', content)
    assert automatic and all(re.fullmatch(r"(?:ce|co|ro|ta|N)\d+", n) for n in automatic)
    data_refs = set(re.findall(r'style:data-style-name="([^"]+)"', content))
    assert data_refs and data_refs <= set(automatic)


def test_ods_number_literals_title_foreign_attributes_and_images_are_removed(ods_run) -> None:
    """Constats moyen et bas : texte intercalé, « number:title », suites de littéraux, image de fond, attribut
    étranger / embedded text, number title, literal runs, background image, foreign attribute."""
    content = zipfile.ZipFile(io.BytesIO(ods_run.out)).read("content.xml").decode()
    styles = zipfile.ZipFile(io.BytesIO(ods_run.out)).read("styles.xml").decode()
    assert "number:title" not in content and "embedded-text" in content  # élément gardé, texte vidé / emptied
    assert "<number:text> km</number:text>" in content  # unité courte gardée / short unit kept
    assert "binary-data" not in styles and "background-image" not in styles
    assert "zz:" not in content and "urn:example:zz" not in content
    removed = ods_run.meta["removed"]
    assert removed["images"] == 1 and removed["unread_text"] >= 3
    from gardien.samefmt.sheets import ods

    ods.check_structure(ods_run.out, FAMILY[".ods"])


def test_ods_final_version_keeps_neutral_names(ods_run) -> None:
    final_md, ops, excerpts = docs.final_ops(ods_run.result.markdown, {"]": {"decision": "mask_section",
                                                                              "label": "SANTE"}})
    meta, final = docs.run_finalize(ods_run.out, ods_run.job, ods_run.meta, final_md, ops, excerpts)
    assert meta["ok"], meta
    assert _leaks(final, final_md) == []
    from gardien.samefmt.sheets import ods

    ods.check_structure(final, FAMILY[".ods"])


def test_ods_one_word_sheet_page_style_is_no_longer_refused() -> None:
    """Un nom de feuille d'un mot (« PageStyle_Dupont ») faisait refuser tout le fichier (file_residual) / a one-word
    sheet name used to refuse the whole file."""
    run = _protect(docs.build_libreoffice_ods("Dupont"), ".ods")
    assert run.meta["ok"], run.meta
    styles = zipfile.ZipFile(io.BytesIO(run.out)).read("styles.xml").decode()
    assert "Dupont" not in styles and "PageStyle1" in styles


def test_ods_numbers_only_sheet_can_still_receive_text_at_export() -> None:
    """Sans aucune cellule texte, la déclaration « text » reste : l'export final y écrit des text:p / without any
    text cell, the "text" declaration stays: the final export writes text:p there."""
    floats = "".join(f"<table:table-row>{docs._ods_float(str(r * 10 + c), 'ce2')}"
                     f"{docs._ods_float(str(r * 10 + c + 1), 'ce2')}</table:table-row>" for r in range(1, 4)
                     for c in (0,))

    def numbers(raw: bytes) -> bytes:
        text = raw.decode()
        start = text.index("<table:table-row")
        end = text.index("</table:table>")
        return (text[:start] + floats + text[end:]).encode()

    data = docs.repack(docs.build_libreoffice_ods("Mesures"), {"content.xml": numbers})
    run = _protect(data, ".ods")
    assert run.meta["ok"], run.meta
    content = zipfile.ZipFile(io.BytesIO(run.out)).read("content.xml").decode()
    assert "<text:p" not in content and 'xmlns:text="' in content
    final_md, ops, excerpts = docs.final_ops(run.result.markdown, {"Mesures": {"decision": "mask_section",
                                                                              "label": "FINANCES"}})
    meta, final = docs.run_finalize(run.out, run.job, run.meta, final_md, ops, excerpts)
    assert meta["ok"], meta
    values = set(docs.reread_cells(final, "ods")[0][1].values())
    assert values and all(re.fullmatch(r"\[FINANCES_\d+\]", v) for v in values)


def _first_cell(raw: bytes, attrs: str = "", inner: str = "") -> bytes:
    text = raw.decode()
    text = text.replace("<table:table-cell ", f"<table:table-cell {attrs} ", 1) if attrs else text
    if inner:
        text = text.replace("</text:p>", f"{inner}</text:p>", 1)
    return text.encode()


@pytest.mark.parametrize("edit", [
    {"attrs": 'xmlns:zz="urn:example:zz" zz:contact="camille.fictive@exemple.fr"'},  # attribut étranger
    {"attrs": 'table:content-validation-name="val1"'},  # attribut ODF hors liste / ODF attribute off the list
    {"inner": "<text:span>en plus</text:span>"},  # élément hors liste / element off the list
])
def test_ods_check_structure_refuses_anything_off_the_keep_list(ods_run, edit) -> None:
    from gardien.samefmt.sheets import ods

    tampered = docs.repack(ods_run.out, {"content.xml": lambda raw: _first_cell(raw, **edit)})
    with pytest.raises(SamefmtError) as err:
        ods.check_structure(tampered, FAMILY[".ods"])
    assert err.value.code == "file_structure"


def test_ods_check_structure_refuses_a_style_name_that_is_not_neutral(ods_run) -> None:
    from gardien.samefmt.sheets import ods

    tampered = docs.repack(ods_run.out, {"styles.xml": lambda raw: raw.replace(b'"PageStyle1"', b'"Notes"')})
    with pytest.raises(SamefmtError):
        ods.check_structure(tampered, FAMILY[".ods"])


def test_ods_free_texts_decode_odf_names(ods_run) -> None:
    """Un nom encodé (« Camille_20_Fictive ») est aussi rendu décodé au balayage / encoded names are swept decoded."""
    from gardien.samefmt import sweep
    from gardien.samefmt.sheets import ods

    tampered = docs.repack(ods_run.out, {"styles.xml": lambda raw: raw.replace(
        b'<office:font-face-decls/>', b'').replace(b'"PageStyle1"', b'"PageStyle_5f_Laurent_20_Exemple"')})
    texts = ods.free_texts(tampered, FAMILY[".ods"])
    assert any("Laurent Exemple" in t for t in texts)
    assert sweep.relative(["Laurent Exemple"], "rien", texts) == [0]


# --- XLSX : formats de nombre, styles intégrés, texte riche / number formats, built-in styles, rich text ----------

@pytest.fixture(scope="module")
def numfmt_run() -> SimpleNamespace:
    return _protect(docs.build_numfmt_xlsx(), ".xlsx")


def test_xlsx_backslash_number_formats_are_neutralised_everywhere(numfmt_run) -> None:
    """Constat élevé : « \\C\\a\\m\\i\\l\\l\\e » passait lettre par lettre ; aussi dans les dxf et dans chaque
    section / backslash-escaped literals passed letter by letter; also in dxf formats and every section."""
    assert numfmt_run.meta["ok"], numfmt_run.meta
    styles = zipfile.ZipFile(io.BytesIO(numfmt_run.out)).read("xl/styles.xml").decode()
    codes = dict(re.findall(r'numFmtId="(\d+)" formatCode="([^"]*)"', styles))
    assert codes == {"164": "0", "165": "#,##0;[Red]\\-#,##0;General", "166": "0\\ &quot;km&quot;", "170": "0"}
    assert _leaks(numfmt_run.out, numfmt_run.result.markdown) == []
    assert docs.mismatches(numfmt_run.out, "xlsx", numfmt_run.job) == 0
    assert numfmt_run.meta["removed"]["unread_text"] >= 3


def test_xlsx_style_names_and_extensions(numfmt_run) -> None:
    """Constat bas : un style intégré gardait son nom ; un style personnel nommé d'après une personne / a built-in
    style kept its name; a personal style named after a person."""
    styles = zipfile.ZipFile(io.BytesIO(numfmt_run.out)).read("xl/styles.xml").decode()
    assert re.findall(r'<cellStyle name="([^"]+)"', styles) == ["Normal", "Style 1"]
    assert "extLst" not in styles and "x14ac" not in styles and "mc:" not in styles
    from gardien.samefmt.sheets import xlsx

    xlsx.check_structure(numfmt_run.out, FAMILY[".xlsx"])


@pytest.mark.parametrize(("part", "old", "new"), [
    ("xl/styles.xml", b"<cellStyles", b'<colors><mruColors><color rgb="FF000000"/></mruColors></colors><extLst/>'
                                      b"<cellStyles"),
    ("xl/worksheets/sheet1.xml", b'<row r="1"', b'<row xmlns:x14ac="urn:x" x14ac:dyDescent="0.25" r="1"'),
    ("xl/worksheets/sheet1.xml", b"<sheetData>", b"<sheetData><row r=\"9\"><c r=\"A9\"><f>1+1</f><v>2</v></c></row>"),
])
def test_xlsx_check_structure_refuses_anything_off_the_keep_list(numfmt_run, part, old, new) -> None:
    from gardien.samefmt.sheets import xlsx

    tampered = docs.repack(numfmt_run.out, {part: lambda raw: raw.replace(old, new, 1)})
    assert tampered != numfmt_run.out
    with pytest.raises(SamefmtError) as err:
        xlsx.check_structure(tampered, FAMILY[".xlsx"])
    assert err.value.code == "file_structure"


def test_xlsx_free_texts_give_format_literals_and_font_names(numfmt_run) -> None:
    from gardien.samefmt import sweep
    from gardien.samefmt.sheets import xlsx

    tampered = docs.repack(numfmt_run.out, {"xl/styles.xml": lambda raw: raw.replace(
        b'formatCode="0"', b'formatCode="0\\ \\F\\i\\c\\t\\i\\v\\e"', 1).replace(
        b'<name val="Calibri"/>', b'<name val="Laurent Exemple"/>', 1)})
    texts = xlsx.free_texts(tampered, FAMILY[".xlsx"])
    assert sweep.relative(["Fictive", "Laurent Exemple"], "rien", texts) == [0, 1]


def test_xlsx_rich_cell_with_spaces_at_run_edges_keeps_the_layout() -> None:
    """Constat final-ux : xml:space="preserve" était retiré des morceaux riches, la relecture différait et tout le
    classeur perdait sa mise en page / xml:space was stripped from rich runs and the workbook fell back to values."""
    from gardien import samefmt

    data = docs.build_rich_spaces_xlsx()
    run = _protect(data, ".xlsx")
    assert run.meta["ok"], run.meta
    assert docs.mismatches(run.out, "xlsx", run.job) == 0
    cells = docs.reread_cells(run.out, "xlsx")[0][1]
    assert cells[(1, 1)] == "Elle a des dettes importantes envers sa banque."
    sst = zipfile.ZipFile(io.BytesIO(run.out)).read("xl/sharedStrings.xml").decode()
    assert "<b/>" in sst and 'xml:space="preserve"' in sst  # mise en forme gardée / formatting kept
    _result, cap, code = docs.capture_doc(data, ".xlsx")
    converted = SimpleNamespace(markdown=run.result.markdown, capture=cap, capture_code=code)
    outcome = samefmt.protect(data, ".xlsx", converted=converted, anonymized=None,
                              protected_md=run.result.markdown, lang="fr")
    assert outcome.state == "ready" and outcome.file.target.ext == "xlsx" and outcome.file.target.layout


def test_xml_text_escaping_matches_the_parser() -> None:
    from gardien.samefmt.sheets.xlsx import _plain_xml

    for text in ("a\rb", "<&>", " bord ", "x\ty\nz", 'gu"il'):
        t = etree.fromstring(f'<si xmlns="{MAIN}">{_plain_xml(text)}</si>'.encode())[0]
        assert t.text == text


# --- Classeur de valeurs / values workbook ------------------------------------------------------------------------

def test_values_workbook_says_what_it_leaves_out() -> None:
    """Constat final-ux : le classeur de valeurs disait seulement « propriétés » / the values workbook only said
    "properties"."""
    run = _protect(docs.build_xlsx(), ".xlsx", VALUES_TARGET)
    assert run.meta["ok"], run.meta
    removed = run.meta["removed"]
    assert removed["comments"] == 1 and removed["hidden"] == 1 and removed["properties"] == 1
    assert removed["formatting"] == 1 and removed.get("formulas", 0) >= 1 and removed.get("rules", 0) >= 1
    assert set(run.job.cells["dropped"]) and all(type(v) is int for v in run.job.cells["dropped"].values())


def test_removed_counts_mapping() -> None:
    from gardien.samefmt.sheets.values import removed_counts

    assert removed_counts({}) == {"formatting": 1, "properties": 1}
    got = removed_counts({"comments": 2, "threaded_comments": 3, "hidden_sheets": 1, "vba_projects": 1,
                          "drawings": 2, "document_properties": 2, "headers_footers": 1, "hyperlinks": 1})
    assert got == {"comments": 3, "hidden": 1, "macros": 1, "objects": 2, "unread_text": 1, "links": 1,
                   "formatting": 1, "properties": 1}


# --- Liste blanche, unités / keep-list, units --------------------------------------------------------------------

def test_keep_clean_drops_unlisted_content_and_keeps_tails() -> None:
    from gardien.samefmt.sheets import keep

    sch = keep.schema({}, {"p": "a", "s": ""}, texts=("p",))
    root = etree.fromstring(b'<p a="1" b="2">x<s/>y<q>secret</q>z<s c="3"/>w</p>')
    assert keep.clean(root, sch) == 1
    assert etree.tostring(root) == b'<p a="1">x<s/>yz<s/>w</p>'
    keep.check(root, sch)
    with pytest.raises(SamefmtError):
        keep.check(etree.fromstring(b"<p><q/></p>"), sch)
    with pytest.raises(SamefmtError):
        keep.check(etree.fromstring(b"<s>texte</s>"), keep.schema({}, {"s": ""}))


def test_reread_of_the_same_bytes_is_shared(numfmt_run) -> None:
    from gardien.samefmt.sheets import reread

    first = reread(numfmt_run.out, "xlsx", ("VRAI", "FAUX"))
    assert reread(numfmt_run.out, "xlsx", ("VRAI", "FAUX")) is first
    assert reread(numfmt_run.out, "xlsx", ("TRUE", "FALSE")) == first  # mêmes cellules / same cells
