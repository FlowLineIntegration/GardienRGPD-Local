"""Famille « slides » : .pptx protégé dans son format (samefmt.pptx) / "slides" family: protected same-format .pptx.

Moteur réel, données fictives (tests/samefmt_ooxml_docs.py). Real engine, fictitious data.
"""

from __future__ import annotations

import io
import json
import re
from types import SimpleNamespace

import pytest

import samefmt_ooxml_docs as docs
from gardien import masking
from gardien.samefmt import pptx
from gardien.samefmt.errors import SamefmtError
from gardien.samefmt.types import FAMILY, Unit, map_to_json, unit_from_json
from gardien.sections import split_sections
from test_samefmt_docx import assert_reconverted_lines_anchor, folded_hits

P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
OUT_TYPE = "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"


def protect(data: bytes, ext: str = ".pptx", lang: str = "fr") -> SimpleNamespace:
    conv, anon, job = docs.engine_job(data, ext, lang)
    out, meta = docs.run_worker_protect(data, job)
    return SimpleNamespace(data=data, conv=conv, anon=anon, job=job, out=out, meta=meta,
                           units=[unit_from_json(u) for u in meta["units"]], parts=docs.read_zip(out))


@pytest.fixture(scope="module")
def kitchen() -> SimpleNamespace:
    data, surfaces = docs.kitchen_pptx()
    res = protect(data)
    res.surfaces = surfaces
    return res


@pytest.fixture(scope="module")
def deck() -> SimpleNamespace:
    return protect(docs.deck_pptx())


def markers(texts: list[str]) -> set[str]:
    return {m.group() for t in texts for m in docs.PPTX_MARKER.finditer(t)}


def root_of(res: SimpleNamespace, name: str):  # élément lxml / lxml element
    from lxml import etree

    return etree.fromstring(res.parts[name])


def a_text(res: SimpleNamespace, name: str) -> str:
    return " ".join(t.text or "" for t in root_of(res, name).iter(A + "t") if t.text)


# --- Évier de cuisine / kitchen sink -----------------------------------------------------------------------------

def test_kitchen_sink_has_every_surface(kitchen: SimpleNamespace) -> None:
    assert len(kitchen.surfaces) >= 48
    assert markers(docs.all_texts(kitchen.data)) >= set(kitchen.surfaces)


def test_kitchen_unread_markers_are_absent_everywhere(kitchen: SimpleNamespace) -> None:
    read = markers([kitchen.conv.markdown])
    left = markers(docs.all_texts(kitchen.out)) | markers([kitchen.out.decode("latin-1")])
    unread = set(kitchen.surfaces) - read
    assert len(unread) >= 30
    assert not (left & unread), sorted(left & unread)


def test_kitchen_read_markers_are_masked_or_shown_as_in_protected_md(kitchen: SimpleNamespace) -> None:
    left = markers(docs.all_texts(kitchen.out))
    assert left and left <= markers([kitchen.anon.text]), sorted(left - markers([kitchen.anon.text]))


def test_kitchen_keep_list_hidden_slide_and_masters(kitchen: SimpleNamespace) -> None:
    names = set(kitchen.parts)
    allowed = re.compile(r"\[Content_Types\]\.xml|_rels/\.rels|ppt/(_rels/)?presentation\.xml(\.rels)?|"
                         r"ppt/(slides|slideLayouts|slideMasters|notesSlides|notesMasters|theme)/(_rels/)?"
                         r"[a-zA-Z]+\d+\.xml(\.rels)?|ppt/(presProps|viewProps|tableStyles)\.xml")
    assert all(allowed.fullmatch(n) for n in names), sorted(n for n in names if not allowed.fullmatch(n))
    slides = sorted(n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n))
    assert slides == ["ppt/slides/slide1.xml", "ppt/slides/slide2.xml"]  # la masquée est partie / hidden one gone
    assert "ppt/notesSlides/notesSlide1.xml" in names
    for name in names:
        if name.startswith(("ppt/slideLayouts/", "ppt/slideMasters/", "ppt/notesMasters/")) and name.endswith(".xml"):
            root = root_of(kitchen, name)
            for t in root.iter(A + "t"):
                if t.text:
                    parent = t.getparent()
                    assert parent.tag == A + "fld" and parent.get("type", "").startswith(("slidenum", "datetime"))
    pres = kitchen.parts["ppt/presentation.xml"].decode("utf-8")
    assert "custShow" not in pres and "sectionLst" not in pres and "extLst" not in pres
    assert pres.count("<p:sldId ") == 2


def test_kitchen_objects_become_text_boxes_with_the_same_id(kitchen: SimpleNamespace) -> None:
    slide = root_of(kitchen, "ppt/slides/slide1.xml")
    boxes = {sp.find(f"{P}nvSpPr/{P}cNvPr").get("id"): "".join(t.text or "" for t in sp.iter(A + "t"))
             for sp in slide.iter(P + "sp")}
    assert boxes.get("904") == "[diagramme retiré]" and boxes.get("905") == "[objet retiré]"
    assert "[image retirée]" in boxes.values()
    assert slide.find(f".//{P}pic") is None and slide.find(f".//{P}graphicFrame/{A}graphic//{A}tbl") is not None
    names = [nv.get("name") for nv in slide.iter(P + "cNvPr")]
    assert all(re.fullmatch(r"Forme \d+", n) for n in names), names
    assert all(nv.get("descr") is None and nv.get("title") is None for nv in slide.iter(P + "cNvPr"))
    assert slide.find(f"{P}cSld").get("name") is None
    chart_slide = a_text(kitchen, "ppt/slides/slide2.xml")
    assert "[graphique retiré]" in chart_slide


def test_kitchen_removed_counts(kitchen: SimpleNamespace) -> None:
    from gardien.samefmt.types import REMOVED_KINDS

    removed = kitchen.meta["removed"]
    assert set(removed) <= set(REMOVED_KINDS) and all(type(v) is int and v > 0 for v in removed.values())
    assert removed["properties"] == 1 and removed["hidden"] >= 2 and removed["charts"] == 1
    assert removed["images"] >= 1 and removed["objects"] >= 3 and removed["links"] >= 2


def test_kitchen_reopens_structure_and_reconversion(kitchen: SimpleNamespace) -> None:
    from pptx import Presentation

    prs = Presentation(io.BytesIO(kitchen.out))
    assert len(prs.slides) == 2
    assert prs.slides[0].has_notes_slide and prs.slides[0].notes_slide.notes_text_frame.text == "Kpp04"
    pptx.check_structure(kitchen.out, FAMILY[".pptx"])
    assert_reconverted_lines_anchor(kitchen.out, ".pptx", kitchen.anon.text)


# --- Présentation réaliste / realistic deck ----------------------------------------------------------------------

def test_deck_no_masked_value_anywhere(deck: SimpleNamespace) -> None:
    assert folded_hits(docs.all_texts(deck.out), docs.DECK_SECRETS) == []
    assert folded_hits(docs.all_texts(deck.data), docs.DECK_SECRETS)


def test_deck_runs_table_notes(deck: SimpleNamespace) -> None:
    from pptx import Presentation

    prs = Presentation(io.BytesIO(deck.out))
    s1 = prs.slides[0]
    assert s1.shapes.title.text == "Suivi du dossier de [PERSONNE_1]"
    paras = s1.placeholders[1].text_frame.paragraphs
    assert [p.text for p in paras] == ["Contact : [EMAIL_1]", "Référente : Mme [PERSONNE_2]", "Téléphone : [TEL_1]"]
    assert paras[1].runs[0].text == "Référente : Mme [PERSONNE_2]" and paras[1].runs[1].font.bold
    table = next(sh for sh in s1.shapes if sh.has_table).table
    assert [[c.text for c in r.cells] for r in table.rows] == [
        ["Nom", "Rôle"], ["[PERSONNE_1]", "Demandeur"], ["[PERSONNE_2]", "Référente"]]
    assert s1.notes_slide.notes_text_frame.text == "Rappeler [PERSONNE_2] au [TEL_2] avant la réunion."
    assert [s.shapes.title.text for s in prs.slides] == ["Suivi du dossier de [PERSONNE_1]", "Décision"]


def test_deck_package_and_map(deck: SimpleNamespace) -> None:
    assert not any(n.startswith(("docProps/", "customXml/", "ppt/media/", "ppt/comments")) for n in deck.parts)
    found = pptx.read_units(deck.out, FAMILY[".pptx"], deck.meta["meta"])
    assert [(p, k) for p, k, _t in found] == [(u.part, u.key) for u in deck.units]
    raw = json.dumps(map_to_json(FAMILY[".pptx"], deck.units, deck.meta["meta"], len(deck.anon.text)),
                     ensure_ascii=False)
    assert folded_hits([raw], docs.DECK_SECRETS) == []
    pptx.check_structure(deck.out, FAMILY[".pptx"])
    assert_reconverted_lines_anchor(deck.out, ".pptx", deck.anon.text)


def test_repeated_shape_ids_are_renumbered(deck: SimpleNamespace) -> None:
    parts = docs.read_zip(deck.data)
    slide = parts["ppt/slides/slide3.xml"].decode("utf-8")
    ids = re.findall(r'<p:cNvPr id="(\d+)"', slide)
    parts["ppt/slides/slide3.xml"] = slide.replace(f'<p:cNvPr id="{ids[-1]}"', f'<p:cNvPr id="{ids[-2]}"').encode()
    res = protect(docs.write_zip(parts))
    out_ids = [el.get("id") for el in root_of(res, "ppt/slides/slide2.xml").iter(P + "cNvPr")]
    assert len(out_ids) == len(set(out_ids)) == len(ids)
    pptx.check_structure(res.out, FAMILY[".pptx"])


def test_determinism_same_input_same_bytes(deck: SimpleNamespace) -> None:
    again, _meta = docs.run_worker_protect(deck.data, deck.job)
    assert again == deck.out


@pytest.mark.parametrize("ext", [".pptm", ".ppsx", ".potx"])
def test_variants_become_a_plain_pptx(deck: SimpleNamespace, ext: str) -> None:
    from dataclasses import replace

    data = docs.as_variant(deck.data, ext)
    if ext == ".pptm":
        res = protect(data, ext)
    else:
        # python-pptx (dans le convertisseur) refuse les types « slideshow » et « template » : le travail vient de la
        # lecture du même contenu en .pptx / python-pptx (in the converter) refuses these content types: the job
        # comes from reading the same content as a .pptx.
        job = replace(deck.job, target=FAMILY[ext], src_ext=ext)
        out, meta = docs.run_worker_protect(data, job)
        res = SimpleNamespace(out=out, meta=meta, parts=docs.read_zip(out))
    ct = res.parts["[Content_Types].xml"].decode("utf-8")
    assert f'PartName="/ppt/presentation.xml" ContentType="{OUT_TYPE}"' in ct
    assert "macroEnabled" not in ct and "slideshow" not in ct and "template" not in ct
    assert not any("vba" in n.lower() for n in res.parts)
    assert all("MacroSecretKdx99" not in t for t in docs.all_texts(res.out))
    assert res.meta["removed"].get("macros", 0) == (1 if ext == ".pptm" else 0)
    pptx.check_structure(res.out, FAMILY[ext])


# --- Version finale / final version ------------------------------------------------------------------------------

def finalize(res: SimpleNamespace, decide: object) -> tuple[bytes, str]:
    sections = [s.to_dict() for s in split_sections(res.anon.text)]
    for s in sections:
        s["findings"] = []
    decisions = decide(sections)
    plan = masking.final_plan(res.anon.text, sections, decisions)
    ops = [(o.start, o.end, o.tag, o.kind) for o in plan.ops]
    excerpts = [e["text"] for d in decisions.values() for e in d.get("excerpts", [])]
    out = docs.run_worker_finalize(res.out, res.units, res.meta["meta"], res.anon.text, plan.text, ops, excerpts,
                                   res.job.target)
    return out, plan.text


def test_final_excerpt_in_speaker_notes(deck: SimpleNamespace) -> None:
    from pptx import Presentation

    def decide(sections: list[dict]) -> dict:
        s = next(s for s in sections if "avant la réunion" in s["text"])
        return {s["id"]: {"decision": "mask_excerpts", "excerpts": [
            {"category": "VIE_PRIVEE", "text": "la réunion", "start": None, "end": None}]}}

    out, final_md = finalize(deck, decide)
    prs = Presentation(io.BytesIO(out))
    assert prs.slides[0].notes_slide.notes_text_frame.text == "Rappeler [PERSONNE_2] au [TEL_2] avant [VIE_PRIVEE_1]."
    assert "[VIE_PRIVEE_1]" in final_md


def test_final_mask_section_on_a_slide_keeps_table_cells(deck: SimpleNamespace) -> None:
    from pptx import Presentation

    def decide(sections: list[dict]) -> dict:
        s = next(s for s in sections if "Suivi du dossier" in s["text"])
        return {s["id"]: {"decision": "mask_section", "label": "RECOUPEMENT"}}

    out, final_md = finalize(deck, decide)
    prs = Presentation(io.BytesIO(out))
    s1 = prs.slides[0]
    table = next(sh for sh in s1.shapes if sh.has_table).table
    assert len(table.rows) == 3
    assert {c.text for r in table.rows for c in r.cells} == {"[RECOUPEMENT_1]"}
    assert s1.shapes.title.text == "[RECOUPEMENT_1]"
    assert "Rappeler" in s1.notes_slide.notes_text_frame.text  # autre passage / another passage
    assert prs.slides[1].placeholders[1].text_frame.text == "Le dossier de [PERSONNE_1] est accepté."
    tags = {m.group() for _p, _k, t in pptx.read_units(out, FAMILY[".pptx"], deck.meta["meta"])
            for m in masking.TAG_RE.finditer(t)}
    assert tags <= {m.group() for m in masking.TAG_RE.finditer(final_md + deck.anon.text)}


# --- Refus / fail closed -----------------------------------------------------------------------------------------

def family_code(data: bytes, job: object) -> str:
    with pytest.raises(SamefmtError) as err:
        pptx.protect(data, job)
    return err.value.code


def test_content_that_is_not_powerpoint_is_refused(deck: SimpleNamespace) -> None:
    assert family_code(docs.letter_docx(), deck.job) == "file_kind_mismatch"
    assert family_code(docs.odt_bytes(), deck.job) == "file_kind_mismatch"
    assert family_code(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 600, deck.job) == "file_unreadable"


def test_missing_slide_part_is_refused(deck: SimpleNamespace) -> None:
    parts = docs.read_zip(deck.data)
    del parts["ppt/slides/slide1.xml"]
    assert family_code(docs.write_zip(parts), deck.job) == "file_unreadable"


def test_doctype_in_a_slide_is_refused(deck: SimpleNamespace) -> None:
    bad = docs.with_member(deck.data, "ppt/slides/slide1.xml",
                           '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///C:/Windows/win.ini">]>'
                           f'<p:sld xmlns:p="{P[1:-1]}">&e;</p:sld>')
    assert family_code(bad, deck.job) == "file_unreadable"


def test_tampered_map_at_finalize_is_refused(deck: SimpleNamespace) -> None:
    shifted = [Unit(u.part, u.key, ((u.anchors[0][0] + 5, u.anchors[0][1] + 5),)) if i == 1 else u
               for i, u in enumerate(deck.units)]
    for units in (shifted, deck.units[1:], [*deck.units[:1], *deck.units[2:]]):
        with pytest.raises(SamefmtError) as err:
            docs.run_worker_finalize(deck.out, units, deck.meta["meta"], deck.anon.text, deck.anon.text, [], [],
                                     deck.job.target)
        assert err.value.code == "file_unchecked_text"
    with pytest.raises(SamefmtError) as err:
        docs.run_worker_finalize(deck.out, deck.units, {}, deck.anon.text, deck.anon.text, [], [], deck.job.target)
    assert err.value.code == "file_unchecked_text"


def test_equation_inside_a_paragraph_becomes_a_placeholder(deck: SimpleNamespace) -> None:
    parts = docs.read_zip(deck.data)
    slide = parts["ppt/slides/slide3.xml"].decode("utf-8")
    math = ('<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
            '<mc:Choice xmlns:a14="http://schemas.microsoft.com/office/drawing/2010/main" Requires="a14"><a14:m>'
            '<m:oMathPara xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"><m:oMath><m:r>'
            '<m:t>SecretFormuleKpp77</m:t></m:r></m:oMath></m:oMathPara></a14:m></mc:Choice><mc:Fallback><a:r>'
            '<a:t>SecretRepliKpp78</a:t></a:r></mc:Fallback></mc:AlternateContent>')
    parts["ppt/slides/slide3.xml"] = re.sub(r"(<a:p>)(<a:r>)", r"\1" + math.replace("\\", "\\\\") + r"\2", slide,
                                            count=1).encode("utf-8")
    data = docs.write_zip(parts)
    res = protect(data)
    texts = docs.all_texts(res.out)
    assert not any("Kpp77" in t or "Kpp78" in t for t in texts)
    assert "[formule retirée]" in " ".join(texts)


# --- Bac à sable réel / real sandbox ------------------------------------------------------------------------------

def test_through_the_real_sandbox(deck: SimpleNamespace) -> None:
    from gardien import samefmt

    outcome = samefmt.protect(deck.data, ".pptx", converted=deck.conv, anonymized=deck.anon,
                              protected_md=deck.anon.text, lang="fr")
    assert outcome.state == "ready", outcome.code
    assert outcome.file.data == deck.out and outcome.file.map["family"] == "slides"
