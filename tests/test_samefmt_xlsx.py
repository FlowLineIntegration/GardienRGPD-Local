"""Famille « sheet » xlsx et famille « values » (moteur réel, données fictives) / family "sheet" xlsx and family
"values" (real engine, fictitious data). Contrat §5 G2 : 2, 3, 4, 5, 7."""

from __future__ import annotations

import io
import re
import zipfile
from types import SimpleNamespace

import pytest

import samefmt_sheet_docs as docs
from _core_support import use_tmp_home
from gardien.masking import TAG_RE
from gardien.samefmt.types import VALUES_TARGET, Target, unit_from_json

XLSX = docs.build_xlsx()
XLSM = docs.build_xlsm(XLSX)
WHITELIST = re.compile(r"^(\[Content_Types\]\.xml|_rels/\.rels|xl/workbook\.xml|xl/_rels/workbook\.xml\.rels|"
                       r"xl/styles\.xml|xl/theme/theme1\.xml|xl/sharedStrings\.xml|xl/worksheets/sheet\d+\.xml|"
                       r"xl/worksheets/_rels/sheet\d+\.xml\.rels|xl/tables/table\d+\.xml)$")


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    use_tmp_home(tmp_path, monkeypatch)


@pytest.fixture(scope="module")
def clients():
    result, cap, code = docs.capture_doc(XLSX, ".xlsx")
    assert code is None
    job = docs.protect_job(".xlsx", result, cap)
    meta, out = docs.run_protect(XLSX, job)
    assert meta["ok"], meta
    return SimpleNamespace(result=result, job=job, meta=meta, out=out)


def _protect(data: bytes, ext: str, target: Target | None = None) -> SimpleNamespace:
    result, cap, code = docs.capture_doc(data, ext)
    assert code is None, code
    job = docs.protect_job(ext, result, cap, target)
    meta, out = docs.run_protect(None if target is VALUES_TARGET else data, job)
    return SimpleNamespace(result=result, job=job, meta=meta, out=out)


@pytest.mark.parametrize("name", ["clients.xlsx", "clients.xlsm", "offset.xlsx", "edges.xlsx"])
def test_protected_round_trip_has_zero_mismatch(name: str) -> None:
    data = {"clients.xlsx": XLSX, "clients.xlsm": XLSM, "offset.xlsx": docs.build_offset_xlsx(),
            "edges.xlsx": docs.build_edges_xlsx()}[name]
    run = _protect(data, "." + name.rsplit(".", 1)[1])
    assert run.meta["ok"], run.meta
    assert docs.mismatches(run.out, "xlsx", run.job) == 0
    assert all(WHITELIST.match(n) for n in zipfile.ZipFile(io.BytesIO(run.out)).namelist())
    assert run.meta["checks"]["units"] == len(run.meta["units"]) > 0


def test_every_planted_value_is_gone(clients) -> None:
    text = docs.all_text(clients.out).casefold()
    assert [p for p in docs.PLANTED_XLSX if p.casefold() in text] == []
    original = docs.all_text(XLSX).casefold()
    assert all(p.casefold() in original for p in docs.PLANTED_XLSX if p != "Macrovert")  # sanity: they were there
    assert [v for v in docs.MASKED_XLSX if v.casefold() in text] == []
    assert "phonetique" not in text and "abspath" not in text and "filesharing" not in text


def test_kept_layout_and_removed_content(clients) -> None:
    z = zipfile.ZipFile(io.BytesIO(clients.out))
    names = z.namelist()
    assert not [n for n in names if n.startswith(("docProps", "customXml", "xl/comments", "xl/drawings"))]
    sheet1 = z.read("xl/worksheets/sheet1.xml").decode()
    assert '<row r="6" hidden="1">' in sheet1 and 'hidden="1"' in sheet1.split("<sheetData>")[0]  # ligne, colonne
    assert "<f>" not in sheet1 and "<f " not in sheet1  # formules → valeurs / formulas → values
    assert "<v>1309.5</v>" in sheet1
    assert "headerFooter" not in sheet1 and "dataValidations" not in sheet1 and "hyperlink" not in sheet1
    workbook = z.read("xl/workbook.xml").decode()
    assert re.findall(r'<sheet name="([^"]+)"', workbook) == ["Clients", "(PERSONNE_1)", "Double", "Tableau"]
    assert "definedName" not in workbook and "fileSharing" not in workbook and "extLst" not in workbook
    table = z.read("xl/tables/table1.xml").decode()
    assert 'name="Tableau1"' in table and 'name="Nom"' in table
    styles = z.read("xl/styles.xml").decode()
    assert "Peyrolles" not in styles and 'formatCode="0.00"' in styles
    removed = clients.meta["removed"]
    assert removed["comments"] == 1 and removed["hidden"] == 1 and removed["formulas"] == 2
    assert removed["links"] == 1 and removed["properties"] == 1 and removed["rules"] >= 3
    assert z.getinfo("xl/workbook.xml").date_time == (1980, 1, 1, 0, 0, 0)


def test_xlsm_loses_its_macros_and_becomes_xlsx() -> None:
    run = _protect(XLSM, ".xlsm")
    assert run.meta["ok"]
    z = zipfile.ZipFile(io.BytesIO(run.out))
    assert not [n for n in z.namelist() if "vba" in n.lower()]
    types = z.read("[Content_Types].xml").decode()
    assert "spreadsheetml.sheet.main+xml" in types and "macroEnabled" not in types
    assert "Macrovert" not in docs.all_text(run.out)
    assert run.meta["removed"]["macros"] == 1


def test_output_is_deterministic(clients) -> None:
    meta, out = docs.run_protect(XLSX, clients.job)
    assert meta["ok"] and out == clients.out


def test_final_version_excerpt_section_and_sheet_name(clients) -> None:
    md = clients.result.markdown
    final_md, ops, excerpts = docs.final_ops(md, {
        "Clients": {"decision": "mask_excerpts", "excerpts": [docs.excerpt("SANTE", "fidèle"),
                                                              docs.excerpt("FINANCES", "1200.5")]},
        "Double": {"decision": "mask_section", "label": "EVALUATION_RH"},
        "Feuille : [PERSONNE_1]": {"decision": "mask_section", "label": "SANTE"}})
    meta, final = docs.run_finalize(clients.out, clients.job, clients.meta, final_md, ops, excerpts)
    assert meta["ok"], meta
    sheets = docs.reread_cells(final, "xlsx")
    names = [n for n, _c in sheets]
    assert names[0] == "Clients" and names[3] == "Tableau"
    assert re.fullmatch(r"\(SANTE_\d\)", names[1]) and re.fullmatch(r"\(EVALUATION_RH_\d\)", names[2])
    assert all(len(n) <= 31 for n in names) and len({n.casefold() for n in names}) == len(names)
    clients_cells = sheets[0][1]
    assert re.fullmatch(r"Client \[SANTE_\d\], voir \[PERSONNE_2\] au \[TEL_10\]", clients_cells[(3, 6)])
    assert re.fullmatch(r"\[FINANCES_\d\]", clients_cells[(3, 8)])
    assert set(sheets[2][1].values()) == {f"[EVALUATION_RH_{names[2][-2]}]"}  # chaque cellule / every cell
    text = docs.all_text(final)
    assert "fidèle" not in text and "1200.5" not in text and "Garcia" not in text
    final_tags = {m.group(0) for m in TAG_RE.finditer(final_md)}
    for _name, cells in sheets:
        for value in cells.values():
            assert {m.group(0) for m in TAG_RE.finditer(value)} <= final_tags
    assert final_md.count("[SANTE_") >= 1
    again, final2 = docs.run_finalize(clients.out, clients.job, clients.meta, final_md, ops, excerpts)
    assert again["ok"] and final2 == final  # déterministe / deterministic
    assert "xl/tables/table1.xml" in zipfile.ZipFile(io.BytesIO(final)).namelist()


def test_masked_table_passage_drops_the_excel_table_but_keeps_the_cells(clients) -> None:
    final_md, ops, excerpts = docs.final_ops(clients.result.markdown, {
        "Feuille : Tableau": {"decision": "mask_section", "label": "PASSAGE"}})
    meta, final = docs.run_finalize(clients.out, clients.job, clients.meta, final_md, ops, excerpts)
    assert meta["ok"], meta
    z = zipfile.ZipFile(io.BytesIO(final))
    assert not [n for n in z.namelist() if n.startswith("xl/tables/")]  # noms de colonnes en double / duplicates
    assert "tablePart" not in z.read("xl/worksheets/sheet4.xml").decode()
    name, cells = docs.reread_cells(final, "xlsx")[3]
    assert re.fullmatch(r"\(PASSAGE_\d\)", name) and len(cells) == 12 and len(set(cells.values())) == 1


def test_final_version_without_ops_is_the_protected_file(clients) -> None:
    meta, final = docs.run_finalize(clients.out, clients.job, clients.meta, clients.result.markdown, [], [])
    assert meta["ok"] and final == clients.out


def test_tampered_map_is_refused_at_finalize(clients) -> None:
    units = [unit_from_json(u) for u in clients.meta["units"]]
    shifted = [u if i != 3 else type(u)(u.part, u.key, ((u.anchors[0][0] + 1, u.anchors[0][1] + 1),), u.mode, u.lead)
               for i, u in enumerate(units)]
    meta, _final = docs.run_finalize(clients.out, clients.job, clients.meta, clients.result.markdown, [], [],
                                     units=shifted)
    assert meta == {"ok": False, "code": "file_unchecked_text"}
    meta, _final = docs.run_finalize(clients.out, clients.job, clients.meta, clients.result.markdown, [], [],
                                     units=units[:-1])
    assert meta == {"ok": False, "code": "file_unchecked_text"}


def test_fail_closed_cases(clients) -> None:
    # Contenu qui n'est pas un classeur xlsx / content that is not an xlsx workbook.
    meta, _out = docs.run_protect(docs.build_ods(), clients.job)
    assert meta == {"ok": False, "code": "file_kind_mismatch"}
    # Une cellule non vide que le moteur n'a pas lue / a non-empty cell the engine did not read.
    job = clients.job
    first = job.cells["sheets"][0]
    trimmed = {**job.cells, "sheets": [{**first, "cells": [c for c in first["cells"] if (c[0], c[1]) != (3, 0)]},
                                       *job.cells["sheets"][1:]]}
    meta, _out = docs.run_protect(XLSX, _with_cells(job, trimmed))
    assert meta == {"ok": False, "code": "file_positions"}
    # Une feuille visible absente du travail / a visible sheet missing from the job.
    missing = {**job.cells, "sheets": job.cells["sheets"][:-1]}
    meta, _out = docs.run_protect(XLSX, _with_cells(job, missing))
    assert meta == {"ok": False, "code": "file_incomplete_read"}
    # Coordonnées décalées (valeur brute différente) / shifted coordinates.
    cells = [list(c) for c in first["cells"]]
    for c in cells:
        if (c[0], c[1]) == (3, 1):
            c[3] = "Autre"
    shifted = {**job.cells, "sheets": [{**first, "cells": cells}, *job.cells["sheets"][1:]]}
    meta, _out = docs.run_protect(XLSX, _with_cells(job, shifted))
    assert meta == {"ok": False, "code": "file_structure"}
    # Fichier chiffré (conteneur OLE) / encrypted file (OLE container).
    meta, _out = docs.run_protect(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 600, job)
    assert meta == {"ok": False, "code": "file_unreadable"}
    # Travail abîmé / damaged job.
    meta, _out = docs.run_protect(XLSX, _with_cells(job, {**job.cells, "md_len": 3}))
    assert meta == {"ok": False, "code": "file_positions"}


def _with_cells(job, cells):
    from gardien.samefmt.types import ProtectJob

    return ProtectJob(job.target, job.src_ext, job.lang, job.source_md, job.protected_md, job.spans, job.values,
                      cells)


def test_residual_value_in_a_kept_part_is_refused(clients, monkeypatch: pytest.MonkeyPatch) -> None:
    from gardien.samefmt.sheets import xlsx

    real = xlsx.neutral_numfmt
    monkeypatch.setattr(xlsx, "neutral_numfmt", lambda code: real(code) if "Peyrolles" not in code
                        else '"Dupont "0.00')
    meta, _out = docs.run_protect(XLSX, clients.job)
    assert meta == {"ok": False, "code": "file_residual"}


def test_number_format_literals_are_neutralised() -> None:
    from gardien.samefmt.sheets.xlsx import neutral_numfmt

    assert neutral_numfmt('"Dossier Peyrolles "0.00') == "0.00"
    assert neutral_numfmt('#,##0.00\\ "€"') == '#,##0.00\\ "€"'  # unité courte gardée / short unit kept
    # Le symbole et l'espace collé forment une seule suite affichée, retirée en entier / the symbol and the adjacent
    # space form one shown run, removed whole.
    assert neutral_numfmt("[$Dupont-40C] 0") == "[$-40C]0"
    assert neutral_numfmt('[$€-40C] 0') == '[$€-40C] 0'
    assert neutral_numfmt('"Confidentiel"') == "General"
    assert neutral_numfmt("dd/mm/yyyy") == "dd/mm/yyyy"
    assert neutral_numfmt('0" km"') == '0" km"'


@pytest.mark.parametrize(("code", "want"), [
    # Caractères échappés un par un : jugés ensemble (constat « high » du vérificateur) / escaped one by one.
    (r"0\ \C\a\m\i\l\l\e\ \F\i\c\t\i\v\e", "0"),
    (r"0\ \Z\k\b\s\l\a\s\h", "0"),
    (r"0\ \Z\k\d\x\f", "0"),
    # Chaque section, la section du zéro vidée devient « General » / every section; an emptied one is "General".
    (r"#,##0;[Red]\-#,##0;\Z\k\z\e\r\o", r"#,##0;[Red]\-#,##0;General"),
    (r'"Do"\s\s\i\e\r" Fictive "0', "0"),  # guillemets et échappements côte à côte / quoted and escaped together
    (r'"Ca"[Red]"mille"0', "[Red]0"),  # un crochet sans affichage ne coupe pas la suite / hidden bracket
    ('"Cam"0"ill"0"e"', "00"),  # au plus quatre lettres littérales par section / four literal letters at most
    ('"Ti"0"to"', '"Ti"0"to"'),
    (r"0\6\1\2\3\4\5\6\7\8", "0"),  # chiffres échappés : jamais une unité / escaped digits: never a unit
    ("0612345678", "0"),  # chiffres 1 à 9 sans guillemets : affichés tels quels, donc retirés / shown, so removed
    ("[Zkbracket]0", "0"),  # crochet inconnu retiré / unknown bracket removed
    # Formats ordinaires gardés / ordinary formats kept.
    (r'_-* #,##0.00\ "€"_-;\-* #,##0.00\ "€"_-;_-* "-"??\ "€"_-;_-@_-',
     r'_-* #,##0.00\ "€"_-;\-* #,##0.00\ "€"_-;_-* "-"??\ "€"_-;_-@_-'),
    ('00" "00" "00" "00" "00', '00" "00" "00" "00" "00'),
    ('d "de" mmmm "de" yyyy', 'd "de" mmmm "de" yyyy'),
    ('[h]" h "mm" min"', '[h]" h "mm" min"'),
    ("[$-40C]dddd d mmmm yyyy", "[$-40C]dddd d mmmm yyyy"),
    ("# ?/4", "# ?/4"),
    ("0.00E+00", "0.00E+00"),
    ("hh:mm AM/PM", "hh:mm AM/PM"),
    (";;;", "General"),
])
def test_number_format_literal_runs(code: str, want: str) -> None:
    from gardien.samefmt.sheets.xlsx import format_literals, neutral_numfmt

    assert neutral_numfmt(code) == want
    if "Fictive" in code:  # le texte affiché, réuni, va au balayage / the joined shown text goes to the sweep
        assert any("Fictive" in t for t in format_literals(code))


def test_ooxml_escapes_round_trip() -> None:
    from gardien.samefmt.sheets import ox_decode, ox_escape

    for text in ("a_x0041_b", "c\x01d", "_x005F_", "plain", "e\rf"):
        assert ox_decode(ox_escape(text)) == text
    rows = ('<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
            '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2" t="s"><v>3</v></c></row>'
            '<row r="3"><c r="A3" t="s"><v>4</v></c><c r="B3" t="s"><v>5</v></c></row>')
    sst = ["<si><t>Nom</t></si>", "<si><t>Remarque</t></si>", "<si><t>Dupont</t></si>",
           "<si><t>a_x005F_x0041_b</t></si>", "<si><t>Martin</t></si>", "<si><t>c_x0001_d</t></si>"]
    data = docs.handmade_xlsx(rows, sst)
    run = _protect(data, ".xlsx")
    assert run.meta["ok"], run.meta
    assert docs.mismatches(run.out, "xlsx", run.job) == 0
    cells = docs.reread_cells(run.out, "xlsx")[0][1]
    outputs = {(r, c): out for r, c, out, *_rest in run.job.cells["sheets"][0]["cells"]}
    assert cells[(1, 1)] == outputs[(1, 1)] and cells[(2, 1)] == outputs[(2, 1)]
    assert "a_x0041_b" in cells.values() or "_x0041_" not in outputs[(1, 1)]


def test_ods_refuses_xml_forbidden_characters() -> None:
    from gardien.samefmt.errors import SamefmtError
    from gardien.samefmt.sheets import ods

    with pytest.raises(SamefmtError) as err:
        ods.paragraphs("a\x01b")
    assert err.value.code == "file_structure"  # le repli « valeurs » l'écrit en _x0001_ / the fallback writes it


def test_values_workbook_from_the_cell_map(clients) -> None:
    run = _protect(XLSX, ".xlsx", VALUES_TARGET)
    assert run.meta["ok"], run.meta
    assert docs.mismatches(run.out, "xlsx", run.job) == 0
    z = zipfile.ZipFile(io.BytesIO(run.out))
    assert sorted(z.namelist()) == sorted(["[Content_Types].xml", "_rels/.rels", "xl/workbook.xml",
                                           "xl/_rels/workbook.xml.rels", "xl/styles.xml"] +
                                          [f"xl/worksheets/sheet{i}.xml" for i in range(1, 5)])
    sheet1 = z.read("xl/worksheets/sheet1.xml").decode()
    assert 't="inlineStr"' in sheet1 and "<v>1200.5</v>" in sheet1 and ' s="' not in sheet1
    text = docs.all_text(run.out).casefold()
    assert [p for p in docs.PLANTED_XLSX if p.casefold() in text] == []
    assert [v for v in docs.MASKED_XLSX if v.casefold() in text] == []
    names = [n for n, _c in docs.reread_cells(run.out, "xlsx")]
    assert names == ["Clients", "(PERSONNE_1)", "Double", "Tableau"]
    # Ancien format (.xls, .xlsb) : même écriture, aucun fichier lu / old formats: same writer, no file read.
    xls_job = _with_cells(run.job, {**run.job.cells, "kind": "xls"})
    meta, out = docs.run_protect(None, xls_job)
    assert meta["ok"] and out == run.out
    # Version finale du classeur de valeurs / final version of the values workbook.
    final_md, ops, excerpts = docs.final_ops(run.result.markdown, {
        "Clients": {"decision": "mask_excerpts", "excerpts": [docs.excerpt("SANTE", "fidèle")]}})
    fmeta, final = docs.run_finalize(run.out, run.job, run.meta, final_md, ops, excerpts)
    assert fmeta["ok"], fmeta
    assert "fidèle" not in docs.all_text(final)


def test_full_path_through_the_sandbox(clients) -> None:
    """Le vrai processus isolé importe et exécute la famille, et le repli « valeurs » fonctionne / the real
    isolated process runs the family, and the values fallback works."""
    from gardien import samefmt

    _result, cap, code = docs.capture_doc(XLSX, ".xlsx")
    converted = SimpleNamespace(markdown=clients.result.markdown, capture=cap, capture_code=code)
    outcome = samefmt.protect(XLSX, ".xlsx", converted=converted, anonymized=None,
                              protected_md=clients.result.markdown, lang="fr")
    assert outcome.state == "ready" and outcome.file.target.ext == "xlsx" and outcome.file.target.layout
    assert outcome.file.data == clients.out
    fallback = samefmt.protect(docs.build_ods(), ".xlsx", converted=converted, anonymized=None,
                               protected_md=clients.result.markdown, lang="fr")
    assert fallback.state == "ready" and fallback.file.target == VALUES_TARGET
    refused = samefmt.protect(XLSX, ".xlsx", converted=SimpleNamespace(capture=None, capture_code="file_positions"),
                              anonymized=None, protected_md=clients.result.markdown, lang="fr")
    assert refused.state == "unavailable" and refused.code == "file_positions"
