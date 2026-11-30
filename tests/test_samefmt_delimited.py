"""Famille « delimited » : CSV et TSV dans leur forme d'origine (moteur réel, données fictives) / family
"delimited": CSV and TSV in their original form (real engine, fictitious data). Contrat §5 G2 : 1, 2, 4, 5."""

from __future__ import annotations

import re

import pytest

import samefmt_sheet_docs as docs
from _core_support import use_tmp_home
from gardien.samefmt.sheets import delimited
from gardien.samefmt.types import FAMILY

CSVS = docs.build_csvs()
SECRETS = ("Dupont", "jean.dupont@example.com", "0612345678", "06 98 76 54 32", "Marie Martin", "Durand",
           "paul.durand@example.net")


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    use_tmp_home(tmp_path, monkeypatch)


def _protect(name: str, data: bytes | None = None):
    data = CSVS[name] if data is None else data
    ext = "." + name.rsplit(".", 1)[1]
    result, cap, code = docs.capture_doc(data, ext)
    assert code is None, code
    job = docs.protect_job(ext, result, cap)
    meta, out = docs.run_protect(data, job)
    return result, job, meta, out


@pytest.mark.parametrize("name", sorted(CSVS))
def test_round_trip_keeps_the_dialect(name: str) -> None:
    from gdprguardian.tabular import _reader

    data = CSVS[name]
    _result, job, meta, out = _protect(name)
    assert meta["ok"], meta
    ext = name.rsplit(".", 1)[1]
    assert docs.mismatches(out, ext, job) == 0
    dialect, _records = delimited.dialect_of(data, ext)
    again, _records = delimited.dialect_of(out, ext)
    assert again == dialect  # encodage, BOM, séparateur, fins de ligne, guillemets / codec, BOM, delimiter…
    assert {k: meta["meta"][k] for k in dialect} == dialect
    for bom in (b"\xef\xbb\xbf", b"\xff\xfe"):
        assert out.startswith(bom) == data.startswith(bom)
    text = _reader.decode_text(out)
    assert [v for v in SECRETS if v in text] == []
    assert "1 234,50" in text  # champ inchangé écrit tel quel / unchanged field written as read
    original = _reader.decode_text(data)
    assert len(text.splitlines()) == len(original.splitlines())
    assert meta["removed"] == {"properties": 1}


def test_quote_all_and_line_endings_are_kept() -> None:
    _result, _job, meta, out = _protect("comma_utf8bom.csv")
    assert meta["ok"]
    assert out.startswith(b'\xef\xbb\xbf"Nom","Pr') and b"\r\n" not in out
    _result, _job, meta, out = _protect("semicolon_cp1252.csv")
    assert out.startswith("Nom;Prénom".encode("cp1252")) and out.endswith(b"\r\n")
    assert '"Ligne\nsur deux"'.encode("cp1252") in out


def test_record_lengths_and_final_newline_are_kept() -> None:
    data = "Nom;Téléphone;Ville\r\nDupont;0612345678\r\nMartin;0698765432;Lyon;extra".encode()
    _result, job, meta, out = _protect("short.csv", data)
    assert meta["ok"], meta
    lines = out.decode().split("\r\n")
    assert [line.count(";") for line in lines] == [2, 1, 3]
    assert not out.endswith(b"\r\n")
    assert docs.mismatches(out, "csv", job) == 0


def test_lossy_decoding_is_refused() -> None:
    data = b"\xef\xbb\xbfNom;Ville\r\nDupont;Ly\xffon\r\n"  # octet invalide après un BOM UTF-8 / invalid byte
    result, cap, code = docs.capture_doc(data, ".csv")
    assert code is None and "�" in result.markdown
    job = docs.protect_job(".csv", result, cap)
    meta, _out = docs.run_protect(data, job)
    assert meta == {"ok": False, "code": "file_unreadable"}


def test_final_version_excerpt_and_section() -> None:
    result, job, meta, out = _protect("semicolon_cp1252.csv")
    md = result.markdown
    final_md, ops, excerpts = docs.final_ops(md, {"document": {"decision": "mask_excerpts", "excerpts": [
        docs.excerpt("SANTE", "rappeler")]}})
    fmeta, final = docs.run_finalize(out, job, meta, final_md, ops, excerpts)
    assert fmeta["ok"], fmeta
    text = final.decode("cp1252")
    assert "rappeler" not in text
    assert re.search(r'"Dit ""urgent""; \[SANTE_\d\] \[PERSONNE_2\]"', text)
    assert final.startswith("Nom;Prénom".encode("cp1252")) and final.endswith(b"\r\n")
    final_md, ops, excerpts = docs.final_ops(md, {"document": {"decision": "mask_section", "label": "SANTE"}})
    fmeta, final = docs.run_finalize(out, job, meta, final_md, ops, excerpts)
    assert fmeta["ok"], fmeta
    cells = docs.reread_cells(final, "csv")[0][1]
    assert len(set(cells.values())) == 1 and re.fullmatch(r"\[SANTE_\d\]", next(iter(cells.values())))
    assert len(cells) == 20  # chaque champ, structure gardée / every field, structure kept
    delimited.check_structure(final, FAMILY[".csv"])


def test_tsv_always_uses_tab() -> None:
    _result, _job, meta, out = _protect("tab.tsv")
    assert meta["ok"] and meta["meta"]["delimiter"] == "\t"
    assert out.split(b"\r\n")[0] == "Nom\tPrénom\tTéléphone\tEmail\tCommentaire".encode()


def test_fail_closed_on_a_different_file() -> None:
    _result, job, meta, _out = _protect("pipe.csv")
    assert meta["ok"]
    other = CSVS["pipe.csv"].replace(b"Dupont", b"Dupond")
    meta, _out = docs.run_protect(other, job)
    assert meta == {"ok": False, "code": "file_structure"}
    meta, _out = docs.run_protect(CSVS["pipe.csv"] + b"Ajout|x|y|z|w\r\n", job)
    assert meta == {"ok": False, "code": "file_positions"}
