"""Famille « sheet » OpenDocument (.ods, .ots) (moteur réel, données fictives) / family "sheet" OpenDocument
(real engine, fictitious data). Contrat §5 G2 : 2, 3, 5 ; addendum A2 (.ots)."""

from __future__ import annotations

import io
import re
import zipfile
from types import SimpleNamespace

import pytest

import samefmt_sheet_docs as docs
from _core_support import use_tmp_home
from gardien.samefmt.sheets import ods
from gardien.samefmt.types import FAMILY, VALUES_TARGET

ODS = docs.build_ods()


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    use_tmp_home(tmp_path, monkeypatch)


@pytest.fixture(scope="module")
def run():
    result, cap, code = docs.capture_doc(ODS, ".ods")
    assert code is None
    job = docs.protect_job(".ods", result, cap)
    meta, out = docs.run_protect(ODS, job)
    assert meta["ok"], meta
    return SimpleNamespace(result=result, job=job, meta=meta, out=out)


def test_round_trip_has_zero_mismatch(run) -> None:
    assert docs.mismatches(run.out, "ods", run.job) == 0
    assert [n for n, _c in docs.reread_cells(run.out, "ods")] == ["(PERSONNE_1)"]


def test_package_mimetype_first_stored_manifest_equals_parts(run) -> None:
    z = zipfile.ZipFile(io.BytesIO(run.out))
    infos = z.infolist()
    assert infos[0].filename == "mimetype" and infos[0].compress_type == zipfile.ZIP_STORED
    assert z.read("mimetype") == b"application/vnd.oasis.opendocument.spreadsheet"
    assert [i.filename for i in infos] == ["mimetype", "content.xml", "styles.xml", "META-INF/manifest.xml"]
    manifest = z.read("META-INF/manifest.xml").decode()
    assert sorted(re.findall(r'full-path="([^"]+)"', manifest)) == ["/", "content.xml", "styles.xml"]
    content = z.read("content.xml").split(b"?>", 1)[1].lstrip(b"\n")
    assert b">\n<" not in content and b"> <" not in content  # jamais mis en forme / never pretty-printed
    assert all(i.date_time == (1980, 1, 1, 0, 0, 0) for i in infos)
    ods.check_structure(run.out, FAMILY[".ods"])


def test_every_planted_value_is_gone(run) -> None:
    text = docs.all_text(run.out).casefold()
    assert [p for p in docs.PLANTED_ODS if p.casefold() in text] == []
    original = docs.all_text(ODS).casefold()
    assert all(p.casefold() in original for p in docs.PLANTED_ODS)
    for value in ("Dupont", "Jean", "0612345678", "612345678", "Leroy", "Yannick", "Marie Martin", "Ginette"):
        assert value.casefold() not in text, value
    content = zipfile.ZipFile(io.BytesIO(run.out)).read("content.xml").decode()
    assert "string-value" not in content and "table:formula" not in content and "annotation" not in content
    assert "named-expressions" not in content and "content-validations" not in content
    assert 'table:visibility="collapse"' in content  # ligne masquée gardée (et masquée) / hidden row kept
    removed = run.meta["removed"]
    assert removed["comments"] == 1 and removed["hidden"] == 1 and removed["links"] == 1
    assert removed["formulas"] == 1 and removed["objects"] == 1 and removed["properties"] == 1


def test_values_and_whitespace_are_kept(run) -> None:
    cells = docs.reread_cells(run.out, "ods")[0][1]
    assert cells[(4, 3)] == "tab\tet\nsaut"  # tabulation et saut de ligne / tab and line break
    assert cells[(1, 2)].startswith("[TEL_")  # nombre masqué devenu texte / masked number now text
    content = zipfile.ZipFile(io.BytesIO(run.out)).read("content.xml").decode()
    assert "Nombrelitteral" not in content and "<number:text> €</number:text>" in content


def test_paragraphs_encode_spaces_like_the_reader() -> None:
    from lxml import etree

    paragraphs = ods.paragraphs("  deux  espaces \tfin \nligne")
    assert [etree.QName(p).localname for p in paragraphs] == ["p", "p"]
    xml = b"".join(etree.tostring(p) for p in paragraphs)
    assert xml.count(b':s ') + xml.count(b":s/>") == 3 and b"tab/>" in xml  # bords et suites en text:s
    run_back = "\n".join(ods._inline_text(p) for p in ods.paragraphs("  deux  espaces \tfin \nligne"))
    assert run_back == "  deux  espaces \tfin \nligne"


def test_template_becomes_a_spreadsheet() -> None:
    data = docs.build_ods(template=True)
    assert FAMILY[".ots"].ext == "ods"
    result, cap, code = docs.capture_doc(data, ".ods")
    assert code is None
    job = docs.protect_job(".ots", result, cap)
    meta, out = docs.run_protect(data, job)
    assert meta["ok"], meta
    assert zipfile.ZipFile(io.BytesIO(out)).read("mimetype") == b"application/vnd.oasis.opendocument.spreadsheet"
    assert docs.mismatches(out, "ods", job) == 0


def test_final_version(run) -> None:
    md = run.result.markdown
    final_md, ops, excerpts = docs.final_ops(md, {"[PERSONNE_1]": {"decision": "mask_excerpts", "excerpts": [
        docs.excerpt("SANTE", "saut")]}})
    meta, final = docs.run_finalize(run.out, run.job, run.meta, final_md, ops, excerpts)
    assert meta["ok"], meta
    cells = docs.reread_cells(final, "ods")[0][1]
    assert re.fullmatch(r"\[SANTE_\d\]", cells[(4, 3)])  # mode « w » : la cellule entière / whole cell
    final_md, ops, excerpts = docs.final_ops(md, {"[PERSONNE_1]": {"decision": "mask_section", "label": "SANTE"}})
    meta, final = docs.run_finalize(run.out, run.job, run.meta, final_md, ops, excerpts)
    assert meta["ok"], meta
    sheets = docs.reread_cells(final, "ods")
    tag = re.fullmatch(r"\((SANTE_\d)\)", sheets[0][0]).group(1)
    assert set(sheets[0][1].values()) == {f"[{tag}]"}
    ods.check_structure(final, FAMILY[".ods"])


def test_fail_closed(run) -> None:
    meta, _out = docs.run_protect(docs.build_xlsx(), run.job)
    assert meta == {"ok": False, "code": "file_kind_mismatch"}
    broken = ODS.replace(b"application/vnd.oasis.opendocument.spreadsheet",
                         b"application/vnd.oasis.opendocument.textdocu", 1)
    meta, _out = docs.run_protect(broken, run.job)
    assert meta["ok"] is False and meta["code"] in ("file_kind_mismatch", "file_unreadable")


def test_values_workbook_fallback(run) -> None:
    result, cap, _code = docs.capture_doc(ODS, ".ods")
    job = docs.protect_job(".ods", result, cap, VALUES_TARGET)
    meta, out = docs.run_protect(None, job)
    assert meta["ok"], meta
    assert docs.mismatches(out, "xlsx", job) == 0
    assert [p for p in docs.PLANTED_ODS if p.casefold() in docs.all_text(out).casefold()] == []
