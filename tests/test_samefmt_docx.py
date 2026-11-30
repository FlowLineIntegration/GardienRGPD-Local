"""Famille « word » : .docx protégé dans son format (samefmt.docx) / "word" family: protected same-format .docx.

Moteur réel, données fictives (tests/samefmt_ooxml_docs.py). Real engine, fictitious data.
"""

from __future__ import annotations

import io
import json
import os
import re
import time
import zipfile
from types import SimpleNamespace

import pytest

import samefmt_ooxml_docs as docs
from gardien import masking
from gardien.engine import ENGINE
from gardien.samefmt import align, docx
from gardien.samefmt.errors import SamefmtError
from gardien.samefmt.text import anchor_key
from gardien.samefmt.types import FAMILY, MAX_ALT_ANCHORS, Unit, map_to_json, unit_from_json
from gardien.sections import split_sections

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
OUT_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
CONVERTER_HEADINGS = re.compile(r"#+ (Zones de texte|En-têtes et pieds de page|Commentaires)")


def protect(data: bytes, ext: str = ".docx", lang: str = "fr") -> SimpleNamespace:
    conv, anon, job = docs.engine_job(data, ext, lang)
    out, meta = docs.run_worker_protect(data, job)
    return SimpleNamespace(data=data, conv=conv, anon=anon, job=job, out=out, meta=meta,
                           units=[unit_from_json(u) for u in meta["units"]], parts=docs.read_zip(out))


@pytest.fixture(scope="module")
def kitchen() -> SimpleNamespace:
    data, surfaces = docs.kitchen_docx()
    res = protect(data)
    res.surfaces = surfaces
    return res


@pytest.fixture(scope="module")
def letter() -> SimpleNamespace:
    return protect(docs.letter_docx())


def markers(texts: list[str]) -> set[str]:
    return {m.group() for t in texts for m in docs.DOCX_MARKER.finditer(t)}


def xml(res: SimpleNamespace, name: str) -> str:
    return res.parts[name].decode("utf-8")


def text_of(res: SimpleNamespace, name: str) -> str:
    from lxml import etree

    root = etree.fromstring(res.parts[name])
    return "".join(t.text or "" for t in root.iter(W + "t"))


def folded_hits(texts: list[str], secrets: tuple[str, ...]) -> list[str]:
    hay = masking.free_text_key("\n".join(texts))
    return [s for s in secrets if masking.key_has_value(hay, s)]


def assert_reconverted_lines_anchor(out: bytes, ext: str, protected_md: str) -> None:
    """Le fichier rendu se relit par le moteur et chaque ligne de sa lecture se retrouve dans protected_md / the
    output reconverts and every line of the reading is found in protected_md."""
    md = ENGINE.convert(out, "document" + ext).markdown
    ref = align.Aligner(protected_md)
    assert md.strip()
    for raw in md.splitlines():
        line = raw.strip()
        for ph in align.PLACEHOLDER_TEXTS:
            line = line.replace(ph, " ")
        line = re.sub(r"^(- |\d+\. )", "", line).strip()
        line = re.sub(r"^#+ Diapositive \d+( \(masquée\))?( : )?", "", line).strip()
        if not anchor_key(line) or CONVERTER_HEADINGS.fullmatch(line) or re.fullmatch(r"[|\s:-]+", line):
            continue
        assert ref.near(line, 0), f"ligne relue absente de protected_md / line not in protected_md: {line!r}"


# --- Évier de cuisine / kitchen sink -----------------------------------------------------------------------------

def test_kitchen_sink_has_every_surface(kitchen: SimpleNamespace) -> None:
    assert len(kitchen.surfaces) >= 84
    assert markers([kitchen.data.decode("latin-1")]) | markers(docs.all_texts(kitchen.data)) >= set(kitchen.surfaces)


def test_kitchen_unread_markers_are_absent_everywhere(kitchen: SimpleNamespace) -> None:
    read = markers([kitchen.conv.markdown])
    left = markers(docs.all_texts(kitchen.out)) | markers([kitchen.out.decode("latin-1")])
    unread = set(kitchen.surfaces) - read
    assert len(unread) >= 60
    assert not (left & unread), sorted(left & unread)


def test_kitchen_read_markers_are_masked_or_shown_as_in_protected_md(kitchen: SimpleNamespace) -> None:
    left = markers(docs.all_texts(kitchen.out))
    shown = markers([kitchen.anon.text])
    assert left, "le corps lu reste / the read body stays"
    assert left <= shown, sorted(left - shown)


def test_kitchen_keep_list_of_parts(kitchen: SimpleNamespace) -> None:
    names = set(kitchen.parts)
    assert names <= {"[Content_Types].xml", "_rels/.rels", "word/document.xml", "word/_rels/document.xml.rels",
                     "word/styles.xml", "word/stylesWithEffects.xml", "word/settings.xml", "word/numbering.xml",
                     "word/fontTable.xml", "word/theme/theme1.xml", "word/footnotes.xml", "word/endnotes.xml",
                     "word/header1.xml", "word/header2.xml", "word/footer1.xml"}
    assert {"word/header1.xml", "word/header2.xml", "word/footer1.xml", "word/footnotes.xml"} <= names
    assert "word/header3.xml" not in names  # en-tête qu'aucune section n'appelle / header no section calls
    rels = xml(kitchen, "word/_rels/document.xml.rels") + xml(kitchen, "_rels/.rels")
    assert "External" not in rels and "hyperlink" not in rels and "image" not in rels


def test_kitchen_removed_counts(kitchen: SimpleNamespace) -> None:
    from gardien.samefmt.types import REMOVED_KINDS

    removed = kitchen.meta["removed"]
    assert set(removed) <= set(REMOVED_KINDS) and all(type(v) is int and v > 0 for v in removed.values())
    assert removed["properties"] == 1
    assert removed["comments"] == 1
    assert removed["images"] >= 2 and removed["charts"] == 1 and removed["objects"] >= 4
    assert removed["hidden"] >= 2 and removed["revisions"] >= 3 and removed["links"] >= 2
    assert removed["fields"] >= 1 and removed["unread_text"] >= 1


def test_kitchen_placeholders_in_the_settings_language(kitchen: SimpleNamespace) -> None:
    body = text_of(kitchen, "word/document.xml")
    for text in ("[image retirée]", "[graphique retiré]", "[objet retiré]", "[formule retirée]",
                 "[diagramme retiré]"):
        assert text in body
    en = protect(kitchen.data, lang="en")
    assert "[image removed]" in text_of(en, "word/document.xml")
    assert "[image retirée]" not in text_of(en, "word/document.xml")


def test_kitchen_style_holding_a_masked_value_is_renamed(kitchen: SimpleNamespace) -> None:
    styles = xml(kitchen, "word/styles.xml")
    assert "Marchetti" not in styles and "Kdx40" not in styles
    assert 'w:styleId="Perso1"' in styles and "Style perso 1" in styles
    body = xml(kitchen, "word/document.xml")
    assert 'w:rStyle w:val="Perso1"' in body and 'w:val="Cache"' not in body


def test_kitchen_reopens_and_passes_structure(kitchen: SimpleNamespace) -> None:
    from docx import Document

    d = Document(io.BytesIO(kitchen.out))
    assert any(p.text for p in d.paragraphs)
    docx.check_structure(kitchen.out, FAMILY[".docx"])
    assert_reconverted_lines_anchor(kitchen.out, ".docx", kitchen.anon.text)


# --- Lettre réaliste / realistic letter --------------------------------------------------------------------------

def test_letter_no_masked_value_anywhere(letter: SimpleNamespace) -> None:
    assert folded_hits(docs.all_texts(letter.out), docs.LETTER_SECRETS) == []
    assert folded_hits(docs.all_texts(letter.data), docs.LETTER_SECRETS)  # l'original les a / the original has them


def md_line(res: SimpleNamespace, start: str) -> str:
    """Ligne de protected_md (marques retirées) qui commence par `start` : les balises viennent du moteur, jamais
    écrites en dur / the protected_md line starting with `start`: tags come from the engine, never hard-coded."""
    from gardien.samefmt.text import strip_md

    return next(strip_md(line) for line in res.anon.text.splitlines() if strip_md(line).lstrip("- ").startswith(start))


def test_letter_bold_split_name_is_masked_whole_with_run_formatting(letter: SimpleNamespace) -> None:
    from docx import Document

    assert "cien" not in text_of(letter, "word/document.xml")
    d = Document(io.BytesIO(letter.out))
    para = next(p for p in d.paragraphs if "Ateliers" in p.text or "[ORG_1]" in p.text)
    assert para.text == md_line(letter, "Entre la")
    tags = re.findall(r"\[PERSONNE_\d+\]", para.text)
    bold = [r for r in para.runs if r.bold]
    italic = [r for r in para.runs if r.italic]
    assert bold and tags[0] in bold[0].text  # la balise garde la mise en forme du premier morceau / first slot's
    if len(tags) > 1:  # prénom et nom masqués à part : chacun dans sa course / masked apart: each in its run
        assert italic and tags[1] in italic[0].text and italic[0].font.color.rgb is not None


def test_letter_headers_tables_footnotes_text_box(letter: SimpleNamespace) -> None:
    from docx import Document

    dossier = md_line(letter, "Dossier").lstrip("- ")
    assert text_of(letter, "word/header1.xml") == dossier + "[image retirée]"
    assert text_of(letter, "word/header2.xml") == dossier
    assert not any(n.startswith("word/_rels/header") or n.startswith("word/media") for n in letter.parts)
    d = Document(io.BytesIO(letter.out))
    cells = [[c.text for c in row.cells] for row in d.tables[0].rows]
    rows = [line for line in letter.anon.text.splitlines() if line.startswith("|") and "---" not in line]
    want = [[c.strip() for c in line.strip("|").split("|")] for line in rows[:3]]
    assert cells == want and cells[0] == ["Nom", "Prénom"] and all("[PERSONNE_" in c for c in cells[1])
    notes = text_of(letter, "word/footnotes.xml")
    assert "[PERSONNE_" in notes and "[EMAIL_" in notes and "odile" not in notes.lower()
    body = xml(letter, "word/document.xml")
    assert "wps:txbx" in body and "Fallback" not in body  # zone de texte moderne gardée / modern box kept
    assert md_line(letter, "Contact urgent") in text_of(letter, "word/document.xml")
    assert 'name="Zone de texte 50"' in body and "descr=" not in body


def test_letter_fields_page_live_author_frozen(letter: SimpleNamespace) -> None:
    footer = xml(letter, "word/footer1.xml")
    assert "fldChar" in footer and " PAGE " in footer
    body = xml(letter, "word/document.xml")
    assert "AUTHOR" not in body and "instrText" not in body
    signed = re.search(r"Rédigé par \[PERSONNE_\d+\]\.", md_line(letter, "Fait à Lyon")).group()
    assert signed in text_of(letter, "word/document.xml")


def test_letter_revisions_accepted_comments_and_links_gone(letter: SimpleNamespace) -> None:
    body = xml(letter, "word/document.xml")
    text = text_of(letter, "word/document.xml")
    assert "le 2 mai 2024" in text and "Lescure" not in body and "Bertrand" not in body
    for tag in ("w:ins ", "w:del ", "w:delText", "commentReference", "commentRangeStart", "w:hyperlink"):
        assert tag not in body
    assert not any(n.startswith(("word/comments", "word/people")) for n in letter.parts)
    assert all("mailto" not in t for t in docs.all_texts(letter.out))
    assert "Photo de" not in body and "[image retirée]" in text


def test_letter_package_metadata_and_settings_cleaned(letter: SimpleNamespace) -> None:
    assert not any(n.startswith(("docProps/", "customXml/")) for n in letter.parts)
    assert not any("thumbnail" in n for n in letter.parts)
    settings = xml(letter, "word/settings.xml")
    assert "<w:removePersonalInformation/>" in settings and "<w:removeDateAndTime/>" in settings
    assert "rsids" not in settings and "attachedTemplate" not in settings and "docId" not in settings
    for name, blob in letter.parts.items():
        if name.endswith(".xml"):
            assert not re.search(rb"w:rsid\w*=|w14:paraId=|w14:textId=", blob), name
    assert all(info.date_time == (1980, 1, 1, 0, 0, 0)
               for info in zipfile.ZipFile(io.BytesIO(letter.out)).infolist())


def test_letter_styles_renamed_only_when_they_hold_a_masked_value(letter: SimpleNamespace) -> None:
    styles = xml(letter, "word/styles.xml")
    assert "Courrier Marchetti" not in styles and "Style perso" in styles
    assert "Citation soignée" in styles


def test_letter_reopens_structure_and_reconversion(letter: SimpleNamespace) -> None:
    from docx import Document

    Document(io.BytesIO(letter.out))
    docx.check_structure(letter.out, FAMILY[".docx"])
    assert_reconverted_lines_anchor(letter.out, ".docx", letter.anon.text)


def test_letter_units_anchor_and_map_holds_no_text(letter: SimpleNamespace) -> None:
    assert letter.meta["checks"]["units"] == len(letter.units) > 10
    found = docx.read_units(letter.out, FAMILY[".docx"], letter.meta["meta"])
    assert [(p, k) for p, k, _t in found] == [(u.part, u.key) for u in letter.units]
    for u in letter.units:
        assert 1 <= len(u.anchors) <= 1 + MAX_ALT_ANCHORS and u.mode == "t" and u.key.startswith("p")
    raw = json.dumps(map_to_json(FAMILY[".docx"], letter.units, letter.meta["meta"], len(letter.anon.text)),
                     ensure_ascii=False)
    assert folded_hits([raw], docs.LETTER_SECRETS) == []
    assert not any(len(t) > 6 and t in raw for _p, _k, t in found)


def test_common_word_features_are_all_read_and_masked() -> None:
    res = protect(docs.features_docx())
    assert res.meta["removed"].get("unread_text", 0) == 0
    texts = [t for _p, _k, t in docx.read_units(res.out, FAMILY[".docx"], res.meta["meta"])]
    assert texts[0] == " J’accepte les conditions de Mme [PERSONNE_1]."
    assert "Nom : [PERSONNE_1] Prénom : [PERSONNE_1]" in texts
    assert "Saut de page avantet après." in texts  # le saut de page ne donne aucun caractère / no character
    assert any(t.startswith("anti") and "[PERSONNE_2] Fictif." in t for t in texts)
    assert texts.count("Signature :") == 2 and "Interne [PERSONNE_1]" in texts
    assert "Voir la figure 2, page 4 du 29/11/2026" in texts
    body = xml(res, "word/document.xml")
    assert "w14:checkbox" in body and "☐" in body and "Accord" not in body  # case gardée / checkbox kept
    assert "Fictif-Exemple" not in body and "TOC" not in body and "_Toc" not in body
    docx.check_structure(res.out, FAMILY[".docx"])


def test_repeated_drawing_ids_are_renumbered() -> None:
    body = docs.text_box_xml(7, "Première note du dossier.") + docs.text_box_xml(7, "Seconde note du dossier.")
    res = protect(docs.simple_docx([], body_xml=body))
    ids = re.findall(r'<wp:docPr id="(\d+)"', xml(res, "word/document.xml"))
    assert len(ids) == 2 and len(set(ids)) == 2
    assert "Première note du dossier." in text_of(res, "word/document.xml")
    docx.check_structure(res.out, FAMILY[".docx"])


def test_determinism_same_input_same_bytes(letter: SimpleNamespace) -> None:
    again, _meta = docs.run_worker_protect(letter.data, letter.job)
    assert again == letter.out


@pytest.mark.parametrize("ext", [".docm", ".dotx", ".dotm"])
def test_template_and_macro_variants_become_a_plain_docx(letter: SimpleNamespace, ext: str) -> None:
    data = docs.as_variant(letter.data, ext)
    res = protect(data, ext)
    ct = xml(res, "[Content_Types].xml")
    assert f'PartName="/word/document.xml" ContentType="{OUT_TYPE}"' in ct
    assert "macroEnabled" not in ct and "template" not in ct and "vbaProject" not in ct
    assert not any("vba" in n.lower() for n in res.parts)
    assert all("MacroSecretKdx99" not in t for t in docs.all_texts(res.out))
    assert res.meta["removed"].get("macros", 0) == (1 if ext.endswith("m") else 0)
    docx.check_structure(res.out, FAMILY[ext])


# --- Version finale / final version ------------------------------------------------------------------------------

def finalize(res: SimpleNamespace, decisions_for: object) -> tuple[bytes, str, masking.FinalPlan]:
    sections = [s.to_dict() for s in split_sections(res.anon.text)]
    for s in sections:
        s["findings"] = []
    decisions = decisions_for(sections)
    plan = masking.final_plan(res.anon.text, sections, decisions)
    ops = [(o.start, o.end, o.tag, o.kind) for o in plan.ops]
    excerpts = [e["text"] for d in decisions.values() for e in d.get("excerpts", [])]
    out = docs.run_worker_finalize(res.out, res.units, res.meta["meta"], res.anon.text, plan.text, ops, excerpts,
                                   res.job.target)
    return out, plan.text, plan


def excerpt(category: str, text: str) -> dict:
    return {"category": category, "text": text, "start": None, "end": None}


def unit_texts(out: bytes, meta: dict) -> list[str]:
    return [t for _p, _k, t in docx.read_units(out, FAMILY[".docx"], meta)]


@pytest.fixture(scope="module")
def split_runs() -> SimpleNamespace:
    # La couleur ne donne aucune marque Markdown : l'extrait est retrouvé à cheval sur les deux courses (une course
    # en gras au milieu d'un mot casserait l'extrait dans le Markdown, et build_final masquerait tout le passage).
    # Colour gives no Markdown mark: the excerpt is found across both runs.
    body = ('<w:p><w:r><w:t xml:space="preserve">Le diagnostic de dia</w:t></w:r><w:r><w:rPr>'
            '<w:color w:val="1F4E79"/></w:rPr><w:t xml:space="preserve">bète sévère est confirmé pour Mme Camille '
            'Fictif-Exemple.</w:t></w:r></w:p>'
            '<w:p><w:r><w:t>Elle a rendez-vous au service de</w:t></w:r></w:p>'
            '<w:p><w:r><w:t>cardiologie le 3 mars.</w:t></w:r></w:p>')
    return protect(docs.simple_docx([], body_xml=body))


def test_final_excerpt_across_runs(split_runs: SimpleNamespace) -> None:
    def decide(sections: list[dict]) -> dict:
        return {sections[0]["id"]: {"decision": "mask_excerpts", "excerpts": [excerpt("SANTE", "diabète sévère")]}}

    out, final_md, _plan = finalize(split_runs, decide)
    texts = unit_texts(out, split_runs.meta["meta"])
    assert texts[0].startswith("Le diagnostic de [SANTE_1] est confirmé")
    assert "[SANTE_1]" in final_md and "diab" not in " ".join(texts)
    from docx import Document

    runs = Document(io.BytesIO(out)).paragraphs[0].runs
    assert runs[0].text == "Le diagnostic de [SANTE_1]"
    assert runs[1].font.color.rgb is not None and runs[1].text.startswith(" est confirmé")


def test_final_excerpt_across_two_paragraphs(split_runs: SimpleNamespace) -> None:
    def decide(sections: list[dict]) -> dict:
        return {sections[0]["id"]: {"decision": "mask_excerpts",
                                    "excerpts": [excerpt("SANTE", "service de cardiologie")]}}

    out, final_md, _plan = finalize(split_runs, decide)
    texts = unit_texts(out, split_runs.meta["meta"])
    assert "rendez-vous au [SANTE_1]" in texts[1]
    assert texts[2].strip() == "le 3 mars." and "cardiologie" not in " ".join(texts)
    assert "[SANTE_1]" in final_md


@pytest.fixture(scope="module")
def table_doc() -> SimpleNamespace:
    from docx import Document

    d = Document()
    d.add_heading("Partie A", level=1)
    d.add_paragraph("Introduction du dossier de Mme Camille Fictif-Exemple.")
    d.add_heading("Tableau des suivis", level=1)
    t = d.add_table(rows=3, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text = "Date", "Suivi"
    t.cell(1, 0).text, t.cell(1, 1).text = "3 mars", "Consultation de cardiologie"
    t.cell(2, 0).text, t.cell(2, 1).text = "9 avril", "Bilan sanguin"
    d.add_heading("Partie C", level=1)
    d.add_paragraph("Conclusion sans donnée sensible.")
    buf = io.BytesIO()
    d.save(buf)
    return protect(buf.getvalue())


def test_final_mask_section_on_a_table_one_tag_per_cell(table_doc: SimpleNamespace) -> None:
    from docx import Document

    def decide(sections: list[dict]) -> dict:
        s = next(s for s in sections if "Tableau des suivis" in s["text"])
        return {s["id"]: {"decision": "mask_section", "label": "SANTE"}}

    out, final_md, _plan = finalize(table_doc, decide)
    d = Document(io.BytesIO(out))
    assert len(d.tables) == 1 and len(d.tables[0].rows) == 3
    for row in d.tables[0].rows:
        assert [c.text for c in row.cells] == ["[SANTE_1]", "[SANTE_1]"]
    heads = [p.text for p in d.paragraphs if p.style.name.startswith("Heading")]
    assert heads == ["Partie A", "[SANTE_1]", "Partie C"]
    assert "cardiologie" not in " ".join(unit_texts(out, table_doc.meta["meta"]))
    assert "Conclusion sans donnée sensible." in [p.text for p in d.paragraphs]
    assert "[SANTE_1]" in final_md


def test_final_mask_section_on_synthetic_headers_passage(letter: SimpleNamespace) -> None:
    def decide(sections: list[dict]) -> dict:
        s = next(s for s in sections if "En-têtes et pieds de page" in s["text"])
        return {s["id"]: {"decision": "mask_section", "label": "PASSAGE"}}

    out, final_md, _plan = finalize(letter, decide)
    parts = docs.read_zip(out)
    from lxml import etree

    def part_text(name: str) -> str:
        return "".join(t.text or "" for t in etree.fromstring(parts[name]).iter(W + "t"))

    assert part_text("word/header1.xml") == "[PASSAGE_1][image retirée]"
    assert part_text("word/header2.xml") == "[PASSAGE_1]"
    # L'unité entière devient la balise : son numéro de page part, au lieu de rester vivant et collé à la balise (comme
    # final_md, qui ne montre que la balise) / the whole unit becomes the tag: its page field goes, as in final_md.
    assert part_text("word/footer1.xml") == "[PASSAGE_1]"
    assert b" PAGE " not in parts["word/footer1.xml"] and b"fldChar" not in parts["word/footer1.xml"]
    tags = {m.group() for t in unit_texts(out, letter.meta["meta"]) for m in masking.TAG_RE.finditer(t)}
    allowed = {m.group() for m in masking.TAG_RE.finditer(final_md + letter.anon.text)}
    assert tags <= allowed


def test_final_op_on_synthetic_heading_only_is_ignored(letter: SimpleNamespace) -> None:
    heading = "En-têtes et pieds de page"
    start = letter.anon.text.index(heading)
    ops = [(start, start + len(heading), "[PASSAGE_1]", "excerpt")]
    out = docs.run_worker_finalize(letter.out, letter.units, letter.meta["meta"], letter.anon.text,
                                   letter.anon.text, ops, [], letter.job.target)
    assert out == letter.out


def test_final_no_decision_keeps_every_byte(letter: SimpleNamespace) -> None:
    out = docs.run_worker_finalize(letter.out, letter.units, letter.meta["meta"], letter.anon.text,
                                   letter.anon.text, [], [], letter.job.target)
    assert out == letter.out


# --- Refus / fail closed -----------------------------------------------------------------------------------------

def family_code(data: bytes, job: object) -> str:
    with pytest.raises(SamefmtError) as err:
        docx.protect(data, job)
    return err.value.code


@pytest.fixture(scope="module")
def small() -> SimpleNamespace:
    return protect(docs.simple_docx(["Bonjour Mme Camille Fictif-Exemple, votre dossier est complet."]))


@pytest.mark.parametrize("doc_xml", [
    '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///C:/Windows/win.ini">]><w:document '
    f'xmlns:w="{W[1:-1]}"><w:body><w:p><w:r><w:t>&e;</w:t></w:r></w:p></w:body></w:document>',
    '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">]>'
    f'<w:document xmlns:w="{W[1:-1]}"><w:body><w:p><w:r><w:t>&b;</w:t></w:r></w:p></w:body></w:document>',
    f'<!DOCTYPE x><w:document xmlns:w="{W[1:-1]}"><w:body/></w:document>',
    f'<w:document xmlns:w="{W[1:-1]}"><w:body>' + "<w:p>" * 300 + "</w:p>" * 300 + "</w:body></w:document>",
], ids=["xxe", "entity_bomb", "bare_doctype", "depth_300"])
def test_unsafe_xml_is_refused(small: SimpleNamespace, doc_xml: str) -> None:
    data = docs.with_member(small.data, "word/document.xml", doc_xml)
    assert family_code(data, small.job) == "file_unreadable"


def test_zip_bomb_encrypted_and_garbage_are_refused(small: SimpleNamespace) -> None:
    bomb = docs.with_member(small.data, "word/media/zero.bin", b"\x00" * (4 << 20))
    assert family_code(bomb, small.job) == "file_unreadable"
    assert family_code(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 600, small.job) == "file_unreadable"
    assert family_code(b"not a zip at all", small.job) == "file_unreadable"


def test_content_that_is_not_word_is_refused(small: SimpleNamespace) -> None:
    assert family_code(docs.odt_bytes(), small.job) == "file_kind_mismatch"
    deck = docs.deck_pptx()
    assert family_code(deck, small.job) == "file_kind_mismatch"
    wrong = docs.read_zip(small.data)
    wrong["[Content_Types].xml"] = wrong["[Content_Types].xml"].replace(b"document.main+xml", b"styles+xml")
    assert family_code(docs.write_zip(wrong), small.job) == "file_kind_mismatch"


def test_span_crossing_a_live_field_is_refused() -> None:
    body = ('<w:p><w:r><w:t xml:space="preserve">Écrire à jean.fictif@</w:t></w:r>'
            '<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve"> PAGE </w:instrText>'
            '</w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>exemple.fr</w:t></w:r>'
            '<w:r><w:fldChar w:fldCharType="end"/></w:r><w:r><w:t xml:space="preserve"> sans tarder.</w:t></w:r>'
            '</w:p>')
    data = docs.simple_docx([], body_xml=body)
    conv, _anon, job = docs.engine_job(data, ".docx")
    assert "jean.fictif@exemple.fr" in conv.markdown
    assert any(conv.markdown[s:e].startswith("jean.fictif@") for s, e, _t in job.spans)
    assert family_code(data, job) == "file_positions"


def test_unbalanced_fields_lose_their_codes() -> None:
    body = ('<w:p><w:r><w:t xml:space="preserve">Index : </w:t></w:r><w:r><w:rPr><w:vanish/></w:rPr><w:fldChar '
            'w:fldCharType="begin"/></w:r><w:r><w:instrText> XE "Fictif-Exemple" </w:instrText></w:r>'
            '<w:r><w:fldChar w:fldCharType="end"/></w:r><w:r><w:t xml:space="preserve">voir le dossier.</w:t></w:r>'
            '</w:p><w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText> AUTHOR </w:instrText>'
            '</w:r><w:r><w:t>Camille Fictif-Exemple</w:t></w:r></w:p>')
    res = protect(docs.simple_docx([], body_xml=body))
    out = xml(res, "word/document.xml")
    assert "instrText" not in out and "fldChar" not in out and "Fictif" not in out
    assert "Index : voir le dossier." in text_of(res, "word/document.xml")
    docx.check_structure(res.out, FAMILY[".docx"])


def test_tampered_map_at_finalize_is_refused(letter: SimpleNamespace) -> None:
    shifted = [Unit(u.part, u.key, ((u.anchors[0][0] + 3, u.anchors[0][1] + 3),), u.mode) if i == 2 else u
               for i, u in enumerate(letter.units)]
    reordered = [letter.units[1], letter.units[0], *letter.units[2:]]
    renamed = [Unit("word/header9.xml", u.key, u.anchors) if i == 0 else u for i, u in enumerate(letter.units)]
    for units in (shifted, reordered, renamed, letter.units[:-1]):
        with pytest.raises(SamefmtError) as err:
            docs.run_worker_finalize(letter.out, units, letter.meta["meta"], letter.anon.text, letter.anon.text,
                                     [], [], letter.job.target)
        assert err.value.code == "file_unchecked_text"


def test_rewrite_refuses_an_edit_whose_base_drifted(letter: SimpleNamespace) -> None:
    from gardien.samefmt.types import Edit, unit_id

    u = letter.units[0]
    with pytest.raises(SamefmtError) as err:
        docx.rewrite(letter.out, FAMILY[".docx"], letter.meta["meta"],
                     {unit_id(u.part, u.key): Edit("texte qui n'est pas celui du fichier", ((0, 5, "[X_1]"),))})
    assert err.value.code == "file_unchecked_text"


def with_kept_part(data: bytes, name: str, short: str, ctype: str, xml_text: str) -> bytes:
    parts = docs.read_zip(data)
    parts[f"word/{name}"] = xml_text.encode("utf-8")
    parts["word/_rels/document.xml.rels"] = docs.rels([("rId1", f"{docs.R}/{short}", name, False)]).encode("utf-8")
    parts["[Content_Types].xml"] = parts["[Content_Types].xml"].replace(
        b"</Types>", f'<Override PartName="/word/{name}" ContentType="{ctype}"/></Types>'.encode())
    return docs.write_zip(parts)


def test_style_holding_a_masked_value_is_renamed_not_refused(small: SimpleNamespace) -> None:
    styles = (f'{docs.HDR}<w:styles xmlns:w="{W[1:-1]}"><w:style w:type="table" w:styleId="T1">'
              '<w:name w:val="Tableau Camille Fictif-Exemple"/></w:style></w:styles>')
    data = with_kept_part(small.data, "styles.xml", "styles", f"{docs.CT}wordprocessingml.styles+xml", styles)
    out, _meta = docs.run_worker_protect(data, small.job)
    assert b"Fictif" not in docs.read_zip(out)["word/styles.xml"]


def test_residual_value_in_a_kept_attribute_is_refused(small: SimpleNamespace) -> None:
    doc = docs.read_zip(small.data)["word/document.xml"].decode("utf-8")
    doc = doc.replace("<w:p>", '<w:p><w:pPr><w:jc w:val="Courrier Camille Fictif-Exemple"/></w:pPr>', 1)
    data = docs.with_member(small.data, "word/document.xml", doc)
    with pytest.raises(SamefmtError) as err:
        docs.run_worker_protect(data, small.job)
    assert err.value.code == "file_residual"


def test_reserved_word_names_off_their_list_go_not_refused(small: SimpleNamespace) -> None:
    """Style latent ou réglage de compatibilité hors des noms de Word (leak-ooxml w_skip_lsd, w_skip_compat) : l'élément
    part, le fichier n'est plus refusé et la valeur ne reste nulle part / a latent style or compatibility setting off
    Word's names goes; the file is no longer refused and the value is nowhere."""
    styles = (f'{docs.HDR}<w:styles xmlns:w="{W[1:-1]}"><w:latentStyles w:count="3"><w:lsdException '
              'w:name="Camille Fictif-Exemple" w:uiPriority="9"/><w:lsdException w:name="Normal (Web)"/>'
              '<w:lsdException w:name="heading 1" w:qFormat="1"/></w:latentStyles></w:styles>')
    data = with_kept_part(small.data, "styles.xml", "styles", f"{docs.CT}wordprocessingml.styles+xml", styles)
    out, meta = docs.run_worker_protect(data, small.job)
    blob = docs.read_zip(out)["word/styles.xml"]
    assert b"Fictif" not in blob and b"Normal (Web)" in blob and b"heading 1" in blob
    assert meta["removed"]["unread_text"] == 1
    docx.check_structure(out, FAMILY[".docx"])


def test_theme_and_scheme_names_become_neutral_not_refused(small: SimpleNamespace) -> None:
    """Un thème nommé d'après une valeur masquée ne fait plus refuser le fichier : ses noms deviennent « Office »
    (leak-ooxml w_theme_name, w_theme_marker) / a theme named after a masked value no longer refuses the file."""
    theme = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><a:theme xmlns:a="http://schemas.openxmlformats.'
             'org/drawingml/2006/main" name="Thème de Camille Fictif-Exemple"><a:themeElements><a:clrScheme '
             'name="Couleurs Kdx90"/><a:fontScheme name="Polices Fictif-Exemple"/><a:fmtScheme name="Kdx91"/>'
             '</a:themeElements></a:theme>')
    data = with_kept_part(small.data, "theme/theme1.xml", "theme",
                          "application/vnd.openxmlformats-officedocument.theme+xml", theme)
    out, _meta = docs.run_worker_protect(data, small.job)
    blob = docs.read_zip(out)["word/theme/theme1.xml"]
    assert b"Fictif" not in blob and b"Kdx9" not in blob and blob.count(b'name="Office"') == 4
    docx.check_structure(out, FAMILY[".docx"])


# --- Bac à sable réel / real sandbox ------------------------------------------------------------------------------

def test_through_the_real_sandbox(letter: SimpleNamespace) -> None:
    from gardien import samefmt

    outcome = samefmt.protect(letter.data, ".docx", converted=letter.conv, anonymized=letter.anon,
                              protected_md=letter.anon.text, lang="fr")
    assert outcome.state == "ready", outcome.code
    assert outcome.file.data == letter.out
    assert outcome.file.map["family"] == "word" and outcome.file.map["ext"] == "docx"
    final = samefmt.finalize(outcome.file.data, outcome.file.map, protected_md=letter.anon.text,
                             final_md=letter.anon.text, ops=[], excerpts=[])
    assert final == letter.out


@pytest.mark.slow
@pytest.mark.skipif(not os.environ.get("GARDIEN_SLOW_TESTS"), reason="lent : GARDIEN_SLOW_TESTS=1 / slow")
def test_twenty_thousand_paragraphs_under_fifteen_seconds() -> None:
    data = docs.big_docx(20_000)
    _conv, _anon, job = docs.engine_job(data, ".docx")
    t0 = time.perf_counter()
    out, meta = docs.run_worker_protect(data, job)
    elapsed = time.perf_counter() - t0
    assert meta["checks"]["units"] == 20_000
    assert elapsed < 15.0, elapsed
    assert "Fictif-Exemple" not in out.decode("latin-1")
