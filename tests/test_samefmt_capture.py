"""Capture cellule par cellule et carte protected_md → cellules (moteur réel, données fictives) / per-cell capture
and protected_md → cells map (real engine, fictitious data). Contrat §5 G2 : 1, 4, 6, 8."""

from __future__ import annotations

import importlib.metadata
import json
from types import SimpleNamespace

import pytest

import samefmt_sheet_docs as docs
from _core_support import use_tmp_home
from gardien.samefmt.errors import SamefmtError
from gardien.samefmt.sheets import capture, sheet_name, sheet_names, sheetmap
from gardien.samefmt.types import PINNED_ENGINE, Unit, map_to_json


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    use_tmp_home(tmp_path, monkeypatch)


def _cases() -> dict[str, bytes]:
    cases = {"clients.xlsx": docs.build_xlsx(), "offset.xlsx": docs.build_offset_xlsx(),
             "edges.xlsx": docs.build_edges_xlsx(), "clients.ods": docs.build_ods()}
    cases["clients.xlsm"] = docs.build_xlsm(cases["clients.xlsx"])
    cases.update(docs.build_csvs())
    return cases


CASES = _cases()


@pytest.mark.parametrize("name", sorted(CASES))
def test_capture_markdown_equals_anonymize_document(name: str) -> None:
    from gdprguardian.documents import anonymize_document

    data = CASES[name]
    ext = "." + name.rsplit(".", 1)[1]
    reference = anonymize_document(data, "document" + ext, docs.anonymizer(), docs.engine_options())
    result, cap, code = docs.capture_doc(data, ext)
    assert code is None and cap is not None
    assert result.markdown == reference.markdown
    assert result.report == {**reference.report, "timings_ms": result.report["timings_ms"]}
    assert result.warnings == reference.warnings and result.kind == reference.kind
    # Chaque cellule non vide lue a sa sortie ; la carte reproduit le rendu du moteur / every cell mapped.
    cells, names = sheetmap.build(cap, result.markdown)
    assert set(names) == {s.index for s in cap.sheets}
    for sheet in cap.sheets:
        for key, cell in sheet.cells.items():
            if cell.output.strip():
                assert (sheet.index, key) in cells, (name, sheet.index, key)


def test_capture_keeps_engine_outputs_per_cell() -> None:
    result, cap, _code = docs.capture_doc(CASES["clients.xlsx"], ".xlsx")
    clients = cap.sheets[0]
    assert [s.name_out for s in cap.sheets] == ["Clients", "[PERSONNE_1]", "Double", "Tableau"]
    assert "Secret" not in [s.name for s in cap.sheets]  # feuille masquée jamais lue / hidden sheet never read
    a4, c4, h4 = clients.cells[(3, 0)], clients.cells[(3, 2)], clients.cells[(3, 7)]
    assert (a4.text, a4.output, a4.role) == ("Dupont", "[PERSONNE_1]", "data")
    assert c4.raw == 612345678.0 and c4.text == "0612345678" and c4.output == "[TEL_1]"  # zéros du moteur
    assert h4.output == "1985"  # date de naissance réduite à l'année / birth date reduced to the year
    assert clients.cells[(5, 0)].output == "[PERSONNE_3]"  # ligne masquée lue et masquée / hidden row masked
    double = cap.sheets[2]
    assert double.cells[(0, 1)].output == "Contact [PERSONNE_12]"  # en-tête parent redécoupé / parent header
    assert double.cells[(1, 1)].output == "Téléphone"
    assert "[PERSONNE_12]" in result.markdown


def test_capture_refuses_incomplete_reads() -> None:
    result, cap, code = docs.capture_doc(CASES["clients.xlsx"], ".xlsx", max_cells=30)
    assert cap is None and code == "file_incomplete_read"
    assert result.markdown  # le texte protégé reste disponible / the protected text stays available
    wide = ("a;" * 16_390 + "b\r\n").encode()
    _result, cap, code = docs.capture_doc(b"Nom;Ville\r\n" + wide, ".csv")
    assert cap is None and code == "file_incomplete_read"


def test_unknown_error_code_makes_the_sheet_unreadable() -> None:
    result, cap, code = docs.capture_doc(docs.error_code_xlsx(), ".xlsx")
    assert cap is None and code == "file_incomplete_read"
    assert "Gribouillis" not in result.markdown


def test_forged_table_header_refuses() -> None:
    result, cap, code = docs.capture_doc(docs.forged_table_xlsx(), ".xlsx")
    assert cap is None and code == "file_positions"
    assert "Lindqvist" not in result.markdown


def test_two_row_header_masked_across_the_separator_refuses() -> None:
    sheet = SimpleNamespace(texts=[["Contact Robert"], ["Téléphone"]], raw=SimpleNamespace(merged=[]))
    region = SimpleNamespace(header_rows=[0, 1], columns=[0])
    column = SimpleNamespace(column=0, header="Contact Robert / Téléphone")
    put = lambda row, col, output, role: (row, col)  # noqa: E731
    assert capture._header_cells(sheet, region, column, "Contact [PERSONNE_1] / Téléphone", put) == [
        ((0, 0), 0), ((1, 0), 1)]
    with pytest.raises(capture.Unsupported):
        capture._header_cells(sheet, region, column, "[PERSONNE_1] Téléphone", put)
    with pytest.raises(capture.Unsupported):
        capture._header_cells(sheet, region, SimpleNamespace(column=0, header="Autre / Téléphone"), "x / y", put)


def test_version_guard_is_pinned(monkeypatch: pytest.MonkeyPatch) -> None:
    # Échoue dès que le moteur change de version : la capture repose sur son API privée / fails on any upgrade.
    assert importlib.metadata.version("gdprguardian") == "1.0.2" == PINNED_ENGINE
    assert capture.engine_version()[0] == "1.0.2"
    assert capture.engine_ok()
    data = CASES["pipe.csv"]
    reference, _cap, _code = docs.capture_doc(data, ".csv")
    monkeypatch.setattr(capture, "PINNED_ENGINE", "1.0.3")
    capture.engine_ok.cache_clear()
    try:
        assert not capture.engine_ok()
        result, cap, code = docs.capture_doc(data, ".csv")
        assert cap is None and code == "file_engine_version"
        assert result.markdown == reference.markdown  # même résultat que anonymize_document / same result
    finally:
        monkeypatch.undo()
        capture.engine_ok.cache_clear()
    assert capture.engine_ok()


def test_document_errors_propagate_like_anonymize_document() -> None:
    from gdprguardian.documents import DocumentError

    with pytest.raises(DocumentError):
        docs.capture_doc(b"PK\x03\x04 pas un zip", ".xlsx")


def test_sheetmap_refuses_a_markdown_that_is_not_the_engine_rendering() -> None:
    result, cap, _code = docs.capture_doc(CASES["pipe.csv"], ".csv")
    with pytest.raises(SamefmtError) as err:
        sheetmap.job_payload(cap, result.markdown.replace("[PERSONNE_1]", "[PERSONNE_9]", 1), "fr")
    assert err.value.code == "file_positions"
    with pytest.raises(SamefmtError) as err:
        sheetmap.job_payload(None, result.markdown, "fr")
    assert err.value.code == "file_incomplete_read"


def test_payload_anchors_point_at_the_rendered_text() -> None:
    result, cap, _code = docs.capture_doc(CASES["clients.xlsx"], ".xlsx")
    md = result.markdown
    payload = sheetmap.job_payload(cap, md, "fr")
    assert payload["md_len"] == len(md) and payload["kind"] == "xlsx"
    modes = set()
    for sheet in payload["sheets"]:
        start, end = sheet["anchor"]
        assert md[start:end] == sheet["name"] and md[start - len("## Feuille : "):start] == "## Feuille : "
        for row, col, output, _raw, _changed, _pad, mode, kind, lead, anchors in sheet["cells"]:
            if not output.strip():
                continue
            modes.add((mode, kind))
            s, e = anchors[0]
            unit = Unit("p", sheetmap.cell_key(0, row, col, kind if mode == "w" else "c"), tuple(map(tuple, anchors)),
                        mode, lead)
            assert sheetmap.render_unit(output, unit).strip() == md[s:e].strip() or md[s:e] == output[lead:lead + e - s]
    assert ("t", "c") in modes and ("w", "l") in modes  # cellules directes et libellés de formulaire / labels
    # Valeurs masquées pour le balayage relatif : morceaux retirés, nombres et dates d'origine / swept values.
    values = set(payload["values"])
    assert {"Dupont", "612345678", "Marie Martin", "31118", "1985-03-12"} <= values
    assert "Client fidèle, voir" not in values


def test_render_unit_kinds() -> None:
    def unit(kind: str, mode: str = "w") -> Unit:
        return Unit("p", sheetmap.cell_key(0, 0, 0, kind), ((0, 1),), mode, 0)

    assert sheetmap.render_unit("a|b\nc", unit("c")) == r"a\|b<br>c"
    assert sheetmap.render_unit(" Nom * : ", unit("l")) == r"Nom \*"
    assert sheetmap.render_unit("# titre", unit("p")) == r"\# titre"
    assert sheetmap.render_unit("1. point", unit("p")) == r"1\. point"
    assert sheetmap.render_unit("x\ny", unit("i")) == "x<br>y"
    assert sheetmap.render_unit("x\ny", unit("c", "t")) == "x\ny"
    assert sheetmap.parse_key("S2!AB10~l") == (2, (9, 27), "l")
    assert sheetmap.parse_key("S0#name") == (0, None, "")
    with pytest.raises(SamefmtError):
        sheetmap.parse_key("S0!A0")


def test_sheet_names_are_sanitised_unique_and_short() -> None:
    assert sheet_names(["[PERSONNE_1]", "[personne_1]", "History", "a:b/c?d*e\\f"]) == [
        "(PERSONNE_1)", "(personne_1) (2)", "History 1", "abcdef"]
    long = "Clients de [PERSONNE_12] et [PERSONNE_13] région Est"
    names = sheet_names([long, long, long])
    assert all(len(n) <= 31 for n in names) and len({n.casefold() for n in names}) == 3
    assert "[" not in "".join(names) and "]" not in "".join(names)
    used: set[str] = set()
    assert sheet_name("'' ", used) == "Feuille" and sheet_name("Feuille", used) == "Feuille (2)"


def test_map_holds_no_cell_text() -> None:
    from gardien.samefmt.types import FAMILY

    result, cap, _code = docs.capture_doc(CASES["clients.xlsx"], ".xlsx")
    job = docs.protect_job(".xlsx", result, cap)
    meta, out = docs.run_protect(docs.build_xlsx(), job)
    assert meta["ok"] and out
    from gardien.samefmt.types import unit_from_json

    units = [unit_from_json(u) for u in meta["units"]]
    stored = json.dumps(map_to_json(FAMILY[".xlsx"], units, meta["meta"], len(result.markdown)), ensure_ascii=False)
    texts = set()
    for sheet in job.cells["sheets"]:
        texts.add(sheet["name"])
        texts.add(sheet["source"])
        for _row, _col, output, raw, *_rest in sheet["cells"]:
            texts.add(output)
            texts.add(str(raw))
    texts |= set(job.values)
    leaks = sorted(t for t in texts if sum(ch.isalnum() for ch in t) >= 3 and t in stored and not t.isdigit())
    assert leaks == [], leaks
    numbers = sorted(t for t in texts if t.isdigit() and len(t) >= 5 and t in stored)
    assert numbers == [], numbers
