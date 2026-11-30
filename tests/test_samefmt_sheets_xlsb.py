"""Vrai classeur binaire .xlsb écrit par Excel, de l'import à l'export final, par le vrai Pipeline (FakeAnalyzer,
données fictives) / a genuine Excel-written .xlsb, from import to final export, through the real Pipeline.
Jusqu'ici aucun .xlsb réel n'avait été lu (constat « missed » du critique) / no real .xlsb had ever been read."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest

import samefmt_sheet_docs as docs
from _core_support import FakeAnalyzer, use_tmp_home
from gardien.engine import ENGINE
from gardien.events import EventBus
from gardien.pipeline import Pipeline
from gardien.samefmt.types import FAMILY, VALUES_TARGET
from gardien.settings import Settings
from gardien.store import Library
from samefmt_xls_docs import XLSB_MARKER, suivi_xlsb

XLSB = suivi_xlsb()
SECRETS = ("Camille Fictive", "Laurent Exemple", "camille.fictive@exemple.fr", "laurent.exemple@exemple.fr",
           "06 98 76 54 32", "698765432")


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    use_tmp_home(tmp_path, monkeypatch)


def test_fixture_is_a_small_excel_binary_workbook() -> None:
    assert len(XLSB) < 20_000
    z = zipfile.ZipFile(io.BytesIO(XLSB))
    names = z.namelist()
    assert "xl/workbook.bin" in names and "xl/worksheets/sheet1.bin" in names and "xl/comments1.bin" in names
    assert b"Microsoft Excel" in z.read("docProps/app.xml")
    assert FAMILY[".xlsb"] == VALUES_TARGET


def test_xlsb_values_workbook_in_process() -> None:
    result, cap, code = docs.capture_doc(XLSB, ".xlsb")
    assert code is None, code
    assert cap.kind == "xlsb" and [s.name for s in cap.sheets] == ["Suivi"]  # feuille masquée non lue / hidden
    job = docs.protect_job(".xlsb", result, cap)
    meta, out = docs.run_protect(None, job)
    assert meta["ok"], meta
    assert docs.mismatches(out, "xlsx", job) == 0
    removed = meta["removed"]
    assert removed["hidden"] == 1 and removed["comments"] == 1 and removed["properties"] == 1
    assert removed["formatting"] == 1
    text = docs.all_text(out)
    assert XLSB_MARKER not in text and not [s for s in SECRETS if s in text]


def test_xlsb_through_the_real_pipeline(tmp_path: Path) -> None:
    library = Library(tmp_path / "lib")
    pipe = Pipeline(library, ENGINE, FakeAnalyzer(), EventBus(maxsize=100000), settings_loader=Settings,
                    maintenance=False)
    try:
        doc_id = pipe.import_bytes(XLSB, "suivi fictif.xlsb")
        pipe.wait(doc_id, until="analyzed", timeout=180)
        pipe.wait(doc_id, until="file", timeout=180)
        detail = pipe.detail(doc_id)
        fe = detail["file_export"]
        assert fe["state"] == "ready" and fe["ext"] == "xlsx" and fe["layout"] is False, fe
        assert fe["removed"]["hidden"] == 1 and fe["removed"]["comments"] == 1
        protected = detail["protected_markdown"]
        blob, name, _mime = pipe.export(doc_id, "file")
        assert name.endswith(".xlsx")
        text = docs.all_text(blob)
        assert XLSB_MARKER not in text and not [s for s in SECRETS if s in text and s not in protected]
        flagged = [s for s in detail["sections"] if s["findings"]]
        assert flagged  # « diabète », « syndicat »
        pipe.decide(doc_id, flagged[-1]["id"], "mask_section")
        final, _name, _mime = pipe.export(doc_id, "file")
        final_md = library.get_text(doc_id, "final_md") or ""
        cells = docs.reread_cells(final, "xlsx")[0][1]
        hidden_words = [w for w in ("syndicat", "diabète") if w not in final_md]
        assert hidden_words  # le passage masqué en contenait un / the masked passage held one
        assert not [v for v in cells.values() if any(w in v for w in hidden_words)]
        assert XLSB_MARKER not in docs.all_text(final)
    finally:
        pipe.shutdown()
        library.close()
