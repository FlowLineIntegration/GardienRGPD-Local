"""Régressions de la troisième vérification, Word et PowerPoint (leak-ooxml, completeness, office-open).

Marques de conflit de coédition, déclarations d'espaces de noms, attributs typés hors forme, attributs et textes
jamais lus (attributs inconnus, w:t hors des textes lus, VML, style de tableau, césure, puces), numéro de page simple
d'une note, ponctuation après un appel de note, « masquer le passage » et ancrages de rechange, puces de Word, noms de
thème, groupes de zones de texte, mots énumérés, et la décision du propriétaire sur les polices (nom touché remplacé
par Calibri). Moteur réel, données fictives.
Regressions of the third verification round, Word and PowerPoint. Real engine, fictitious data.
"""

from __future__ import annotations

import io
import re
from types import SimpleNamespace

import pytest
from lxml import etree

import samefmt_ooxml_docs as docs
from gardien.samefmt import docx, pptx
from gardien.samefmt.errors import SamefmtError
from gardien.samefmt.types import FAMILY, unit_from_json
from test_samefmt_docx import finalize, folded_hits, protect, text_of, unit_texts

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
INTRO = "Réunion du 3 mars 2026 avec Mme Camille Fictive et M. Laurent Exemple, 12 rue des Lilas, Valbonne."
CONTACT = "Contact : camille.fictive@exemple.fr, 06 98 76 54 32."
SECRETS = ("Camille Fictive", "Laurent Exemple", "camille.fictive@exemple.fr", "06 98 76 54 32")
MARKERS = re.compile(r"Zorglub\w*")


def body(*extra: str) -> str:
    return docs.para(INTRO) + docs.para(CONTACT) + "".join(extra)


def every_xml(out: bytes) -> str:
    return "\n".join(b.decode("utf-8", "replace") for n, b in docs.read_zip(out).items() if n.endswith(".xml"))


def markers(out: bytes) -> set[str]:
    return {m.group() for t in docs.all_texts(out) for m in MARKERS.finditer(every_xml(out) + "\n".join([t]))}


def r(text: str, rpr: str = "") -> str:
    return f'<w:r>{"<w:rPr>" + rpr + "</w:rPr>" if rpr else ""}<w:t xml:space="preserve">{text}</w:t></w:r>'


# --- Marques de conflit / conflict marks ---------------------------------------------------------------------------

def test_conflict_marks_go_with_their_content_and_the_paragraph_stays() -> None:
    para = ('<w:p>' + r("Le planning reste inchangé ")
            + '<w14:conflictIns w:id="91" w:author="Zorglub92 Coauteur" w:date="2026-02-01T10:00:00Z">'
            + r("pour février") + '</w14:conflictIns><w14:conflictDel w:id="93" w:author="Zorglub94 Coauteur" '
            'w:date="2026-02-01T10:00:00Z"><w:r><w:delText>pour mars</w:delText></w:r></w14:conflictDel>' + r(".")
            + '</w:p>')
    res = protect(docs.word_package(body(para, docs.para("La réunion suivante est fixée au 10 mars."))))
    xml = every_xml(res.out)
    assert "conflict" not in xml and "Zorglub" not in xml and "Coauteur" not in xml and "w:author" not in xml
    assert "Le planning reste inchangé ." in text_of(res, "word/document.xml")
    assert res.meta["removed"]["revisions"] == 2 and "unread_text" not in res.meta["removed"]
    assert any("Le planning reste inchangé" in t for t in unit_texts(res.out, res.meta["meta"]))
    docx.check_structure(res.out, FAMILY[".docx"])


# --- Déclarations d'espaces de noms / namespace declarations -------------------------------------------------------

def test_namespace_declarations_are_canonical_in_word() -> None:
    data = docs.word_package(body(docs.para("Note de service sur le dossier.")),
                             settings_xml='<w:zoom w:percent="90"/>')
    parts = docs.read_zip(data)
    doc = parts["word/document.xml"].decode("utf-8")
    parts["word/document.xml"] = doc.replace(
        "<w:document ", '<w:document xmlns:cf="mailto:camille.fictive@exemple.fr" '
        'xmlns:zq="urn:Zorglub61:Laurent-Exemple" xmlns:Fictive="http://schemas.microsoft.com/office/word/2010/wordml" '
        'xmlns:mc2="http://schemas.openxmlformats.org/markup-compatibility/2006" ', 1).replace(
        'mc:Ignorable="w14 w15"', 'mc:Ignorable="w14 w15 Fictive Zorglub87"', 1).encode("utf-8")
    res = protect(docs.write_zip(parts))
    xml = every_xml(res.out)
    assert "Zorglub" not in xml and "mailto" not in xml and "xmlns:cf" not in xml and "Fictive=" not in xml
    root = etree.fromstring(res.parts["word/document.xml"])
    assert set(root.nsmap.items()) <= set(docx.CANON_NS.items())
    assert root.get("{http://schemas.openxmlformats.org/markup-compatibility/2006}Ignorable") == "w14 w15"
    assert folded_hits(docs.all_texts(res.out), SECRETS) == []
    docx.check_structure(res.out, FAMILY[".docx"])
    bad = dict(res.parts)
    bad["word/document.xml"] = bad["word/document.xml"].replace(b"<w:document ", b'<w:document xmlns:zq="urn:x" ', 1)
    with pytest.raises(SamefmtError):
        docx.check_structure(docs.write_zip(bad), FAMILY[".docx"])
    assert "urn:x" in docx.free_texts(docs.write_zip(bad), FAMILY[".docx"])


def test_non_canonical_prefix_of_a_kept_namespace_is_rewritten() -> None:
    para = ('<w:p xmlns:Fictive="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><Fictive:r>'
            '<Fictive:t>Note de service.</Fictive:t></Fictive:r></w:p>')
    res = protect(docs.word_package(body(para)))
    assert b"Fictive:" not in res.parts["word/document.xml"]
    assert "Note de service." in unit_texts(res.out, res.meta["meta"])
    docx.check_structure(res.out, FAMILY[".docx"])


# --- Attributs typés et attributs jamais lus / typed attributes and attributes never read ----------------------------

def test_typed_attributes_off_shape_go_instead_of_shipping() -> None:
    paras = (
        docs.para("Note de service.").replace("<w:p>", '<w:p><w:pPr><w:shd w:val="clear" w:color="auto" '
                                              'w:fill="Laurent Exemple"/></w:pPr>', 1),
        '<w:p>' + r("Note de suivi.", '<w:lang w:val="fr-FR" w:eastAsia="Laurent Exemple"/>') + '</w:p>',
        '<w:p xml:lang="camille.fictive@exemple.fr">' + r("Note d’accueil.") + '</w:p>',
        '<w:p data-zq="Zorglub62 laurent.attr@exemple.fr"><w:r w:zqnote="Zorglub63"><w:t>Note finale.</w:t></w:r>'
        '</w:p>')
    res = protect(docs.word_package(body(*paras)))
    xml = every_xml(res.out)
    assert "Zorglub" not in xml and "laurent.attr" not in xml and "data-zq" not in xml
    assert folded_hits(docs.all_texts(res.out), SECRETS) == []
    assert 'w:fill="Laurent' not in xml and 'w:val="fr-FR"' in xml and 'w:val="clear"' in xml
    assert res.meta["removed"]["unread_text"] >= 4
    docx.check_structure(res.out, FAMILY[".docx"])


def test_text_outside_the_read_stories_and_vml_values_go() -> None:
    styles = (f'{docs.HDR}<w:styles {docs.NS}><w:style w:type="paragraph" w:customStyle="1" w:styleId="Remarque">'
              '<w:name w:val="Remarque"/><w:rPr><w:i/></w:rPr><w:r><w:t>Zorglub64 laurent.style@exemple.fr</w:t>'
              '</w:r></w:style></w:styles>')
    settings = ('<w:hdrShapeDefaults><o:shapedefaults v:ext="edit" spidmax="2049"/><v:shape id="s1" '
                'style="width:10pt;height:10pt"><v:textbox><w:txbxContent><w:p><w:r><w:t>Zorglub65 '
                'laurent.reglage@exemple.fr</w:t></w:r></w:p></w:txbxContent></v:textbox></v:shape>'
                '</w:hdrShapeDefaults>')
    vml = ('<w:p><w:r><w:t xml:space="preserve">Encadré : </w:t></w:r><w:r><w:pict><v:shapetype id="Zorglub69" '
           'coordsize="21600,21600" o:spt="202" path="m,l,21600r21600,l21600,xe"><v:stroke joinstyle="miter"/>'
           '<v:path gradientshapeok="t" o:connecttype="rect"/></v:shapetype><v:shape id="Zone 2" type="#Zorglub69" '
           'style="width:150pt;height:36pt;mso-next-textbox:#Zorglub70"><v:fill colors="0 Zorglub71;1 red" '
           'type="gradient"/><v:textbox><w:txbxContent>' + docs.para("Encadré de suivi.")
           + '</w:txbxContent></v:textbox></v:shape></w:pict></w:r></w:p>')
    data = docs.word_package(body(vml), settings_xml=settings)
    parts = docs.read_zip(data)
    parts["word/styles.xml"] = styles.encode("utf-8")
    parts["word/_rels/document.xml.rels"] = parts["word/_rels/document.xml.rels"].replace(
        b"</Relationships>", f'<Relationship Id="rIdSt" Type="{docs.R}/styles" Target="styles.xml"/>'
        '</Relationships>'.encode())
    parts["[Content_Types].xml"] = parts["[Content_Types].xml"].replace(
        b"</Types>", f'<Override PartName="/word/styles.xml" ContentType="{docs.CT}wordprocessingml.styles+xml"/>'
        '</Types>'.encode())
    res = protect(docs.write_zip(parts))
    xml = every_xml(res.out)
    assert "Zorglub" not in xml and "laurent.style" not in xml and "laurent.reglage" not in xml
    assert "mso-next-textbox" not in xml and 'type="#_x0000_t202"' in xml
    assert "Encadré de suivi." in unit_texts(res.out, res.meta["meta"])
    docx.check_structure(res.out, FAMILY[".docx"])


def test_unread_text_in_slides_attributes_table_style_kinsoku_and_bullets_goes() -> None:
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[1])
    s1.shapes.title.text = "Suivi du dossier"
    s1.placeholders[1].text_frame.text = "Note de service pour Mme Camille Fictive."
    tbl = s1.shapes.add_table(2, 2, Inches(0.5), Inches(4.5), Inches(5), Inches(1)).table
    tbl.cell(0, 0).text, tbl.cell(0, 1).text = "Nom", "Rôle"
    tbl.cell(1, 0).text, tbl.cell(1, 1).text = "Laurent Exemple", "Demandeur"
    buf = io.BytesIO()
    prs.save(buf)
    parts = docs.read_zip(buf.getvalue())
    slide = parts["ppt/slides/slide1.xml"].decode("utf-8")
    slide = slide.replace("<p:sld ", '<p:sld xmlns:cf="mailto:camille.fictive@exemple.fr" '
                          'xmlns:zq="urn:Zorglub81:Laurent-Exemple" ', 1)
    slide = re.sub(r"<a:tableStyleId>[^<]*</a:tableStyleId>",
                   "<a:tableStyleId>Zorglub84 laurent.table@exemple.fr</a:tableStyleId>", slide)
    slide = slide.replace("<a:p><a:r>", '<a:p zq="Zorglub82"><a:pPr><a:buChar char="Zorglub83"/></a:pPr><a:r>', 1)
    slide = slide.replace('<a:rPr lang="fr-FR"', '<a:rPr lang="fr-FR" altLang="Laurent Exemple"', 1)
    parts["ppt/slides/slide1.xml"] = slide.encode("utf-8")
    pres = parts["ppt/presentation.xml"].decode("utf-8")
    at = pres.index("<p:defaultTextStyle")
    parts["ppt/presentation.xml"] = (pres[:at] + '<p:kinsoku lang="ja-JP" invalStChars="Zorglub86" '
                                     'invalEndChars="!)"/>' + pres[at:]).encode("utf-8")
    theme = parts["ppt/theme/theme1.xml"].decode("utf-8")
    parts["ppt/theme/theme1.xml"] = re.sub(r'(<a:theme [^>]*name=")[^"]*"', r'\1Thème Zorglub85"', theme,
                                           count=1).encode("utf-8")
    data = docs.write_zip(parts)
    _conv, _anon, job = docs.engine_job(data, ".pptx")
    out, meta = docs.run_worker_protect(data, job)
    xml = every_xml(out)
    assert "Zorglub" not in xml and "laurent.table" not in xml and "kinsoku" not in xml and "zq=" not in xml
    assert "mailto" not in xml and "altLang=" not in xml
    assert folded_hits(docs.all_texts(out), SECRETS) == []
    root = etree.fromstring(docs.read_zip(out)["ppt/slides/slide1.xml"])
    assert set(root.nsmap.items()) <= set(pptx.CANON_NS.items())
    assert root.find(f".//{A}buChar").get("char") == docx.BULLET and root.find(f".//{A}tableStyleId") is None
    assert b'name="Office"' in docs.read_zip(out)["ppt/theme/theme1.xml"]
    assert meta["removed"]["unread_text"] >= 3
    pptx.check_structure(out, FAMILY[".pptx"])


# --- Champs, ponctuation, puces / fields, punctuation, bullets --------------------------------------------------

def test_page_field_in_a_footnote_gets_a_neutral_text() -> None:
    notes = ('<w:footnote w:id="1"><w:p>' + r("Voir la page ") + '<w:fldSimple w:instr=" PAGE "><w:r>'
             '<w:t>Zorglub88 laurent.renvoi@exemple.fr</w:t></w:r></w:fldSimple></w:p></w:footnote>')
    para = '<w:p>' + r("Texte avec renvoi") + '<w:r><w:footnoteReference w:id="1"/></w:r>' + r(" en bas.") + '</w:p>'
    res = protect(docs.word_package(body(para), footnotes_xml=notes))
    xml = res.parts["word/footnotes.xml"].decode("utf-8")
    assert "Zorglub" not in xml and "renvoi@" not in xml and '<w:t>1</w:t>' in xml and " PAGE " in xml
    docx.check_structure(res.out, FAMILY[".docx"])
    bad = dict(res.parts)
    bad["word/footnotes.xml"] = res.parts["word/footnotes.xml"].replace(b"<w:t>1</w:t>", b"<w:t>Zorglub89</w:t>")
    with pytest.raises(SamefmtError):
        docx.check_structure(docs.write_zip(bad), FAMILY[".docx"])


def test_punctuation_after_a_note_call_is_kept() -> None:
    notes = "".join(f'<w:footnote w:id="{i}"><w:p>' + r(f" Source {i} du rapport annuel.") + '</w:p></w:footnote>'
                    for i in (1, 2))
    ref = '<w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:footnoteReference w:id="{}"/></w:r>'
    paras = ('<w:p>' + r("Le service a été saisi le 4 février 2026") + ref.format(1) + r(".") + '</w:p>',
             '<w:p>' + r("Selon le rapport d’activité") + ref.format(2) + r(", la demande reste ouverte.") + '</w:p>')
    res = protect(docs.word_package(body(*paras), footnotes_xml=notes))
    text = text_of(res, "word/document.xml")
    assert "2026." in text and "la demande reste ouverte." in text
    assert "." not in unit_texts(res.out, res.meta["meta"])  # jamais une unité / never a unit


def test_word_default_bullets_keep_their_glyph() -> None:
    lvls = "".join(
        f'<w:lvl w:ilvl="{i}"><w:start w:val="1"/><w:numFmt w:val="bullet"/><w:lvlText w:val="{c}"/>'
        f'<w:lvlJc w:val="left"/><w:rPr><w:rFonts w:ascii="{f}" w:hAnsi="{f}" w:hint="default"/></w:rPr></w:lvl>'
        for i, (c, f) in enumerate(((chr(0xF0B7), "Symbol"), ("o", "Courier New"), ("Zorglub", "Arial"))))
    lvls += ('<w:lvl w:ilvl="3"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val="Pièce %4"/></w:lvl>'
             '<w:lvl w:ilvl="4"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val="Article %5"/>'
             '</w:lvl><w:lvl w:ilvl="5"><w:start w:val="1"/><w:numFmt w:val="decimal"/>'
             '<w:lvlText w:val="Réf. 2004 1010 %6"/></w:lvl>')
    numbering = (f'{docs.HDR}<w:numbering {docs.NS}><w:abstractNum w:abstractNumId="0">{lvls}</w:abstractNum>'
                 '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>')
    data = docs.word_package(body(docs.para("Premier point de la liste.").replace(
        "<w:p>", '<w:p><w:pPr><w:numPr><w:ilvl w:val="1"/><w:numId w:val="1"/></w:numPr></w:pPr>', 1)))
    parts = docs.read_zip(data)
    parts["word/numbering.xml"] = numbering.encode("utf-8")
    parts["word/_rels/document.xml.rels"] = parts["word/_rels/document.xml.rels"].replace(
        b"</Relationships>", f'<Relationship Id="rIdNum" Type="{docs.R}/numbering" Target="numbering.xml"/>'
        '</Relationships>'.encode())
    parts["[Content_Types].xml"] = parts["[Content_Types].xml"].replace(
        b"</Types>", f'<Override PartName="/word/numbering.xml" ContentType="{docs.CT}wordprocessingml.numbering+xml"/>'
        '</Types>'.encode())
    res = protect(docs.write_zip(parts))
    root = etree.fromstring(res.parts["word/numbering.xml"])
    texts = [el.get(W + "val") for el in root.iter(W + "lvlText")]
    assert texts == [chr(0xF0B7), "o", docx.BULLET, "%4", "Article %5", ". %6"]
    docx.check_structure(res.out, FAMILY[".docx"])


# --- Groupes de zones de texte / grouped text boxes ----------------------------------------------------------------

def _wsp(i: int, text: str) -> str:
    return (f'<wps:wsp><wps:cNvPr id="{10 + i}" name="Zone de texte {i}"/><wps:cNvSpPr txBox="1"/><wps:spPr>'
            f'<a:xfrm><a:off x="{i * 2000000}" y="0"/><a:ext cx="1800000" cy="600000"/></a:xfrm><a:prstGeom '
            'prst="rect"><a:avLst/></a:prstGeom></wps:spPr><wps:txbx><w:txbxContent>' + docs.para(text)
            + '</w:txbxContent></wps:txbx><wps:bodyPr rot="0" vert="horz" wrap="square" anchor="t"/></wps:wsp>')


def _group(texts: list[str], picture: bool = False) -> str:
    pic = ('<pic:pic><pic:nvPicPr><pic:cNvPr id="30" name="Logo"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill>'
           '<a:blip r:embed="rIdImg"/></pic:blipFill><pic:spPr/></pic:pic>') if picture else ""
    vml = "".join(f'<v:shape id="Zone{i}" type="#_x0000_t202" style="position:absolute;left:{i * 1600};top:0;'
                  f'width:1417;height:472"><v:textbox><w:txbxContent>{docs.para(t)}</w:txbxContent></v:textbox>'
                  '</v:shape>' for i, t in enumerate(texts))
    return ('<w:p><w:r><mc:AlternateContent><mc:Choice Requires="wpg"><w:drawing><wp:anchor distT="0" distB="0" '
            'distL="114300" distR="114300" simplePos="0" relativeHeight="1" behindDoc="0" locked="0" layoutInCell="1" '
            'allowOverlap="1"><wp:simplePos x="0" y="0"/><wp:positionH relativeFrom="column"><wp:posOffset>0'
            '</wp:posOffset></wp:positionH><wp:positionV relativeFrom="paragraph"><wp:posOffset>0</wp:posOffset>'
            '</wp:positionV><wp:extent cx="4000000" cy="600000"/><wp:wrapTopAndBottom/><wp:docPr id="1" '
            'name="Groupe 1"/><wp:cNvGraphicFramePr/><a:graphic><a:graphicData '
            'uri="http://schemas.microsoft.com/office/word/2010/wordprocessingGroup"><wpg:wgp><wpg:cNvGrpSpPr/>'
            '<wpg:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="4000000" cy="600000"/><a:chOff x="0" y="0"/>'
            '<a:chExt cx="4000000" cy="600000"/></a:xfrm></wpg:grpSpPr>'
            + "".join(_wsp(i, t) for i, t in enumerate(texts)) + pic
            + '</wpg:wgp></a:graphicData></a:graphic></wp:anchor></w:drawing></mc:Choice><mc:Fallback><w:pict>'
            '<v:group id="Groupe1" style="position:absolute;width:315pt;height:47pt" coordsize="3150,472">'
            f'{vml}</v:group></w:pict></mc:Fallback></mc:AlternateContent></w:r></w:p>')


def test_grouped_text_boxes_are_kept_as_text() -> None:
    res = protect(docs.word_package(body(_group(["Référente : Mme Camille Fictive", "Suivi : M. Laurent Exemple"]),
                                         docs.para("Mme Fictive est suivie depuis 2019."))))
    texts = unit_texts(res.out, res.meta["meta"])
    assert any(re.fullmatch(r"Référente : Mme \[PERSONNE_\d+\]", t) for t in texts)
    assert any(t.startswith("Suivi : M. [PERSONNE_") for t in texts)
    assert "objet retiré" not in text_of(res, "word/document.xml") and "objects" not in res.meta["removed"]
    assert folded_hits(docs.all_texts(res.out), SECRETS) == []
    docx.check_structure(res.out, FAMILY[".docx"])


def test_grouped_text_boxes_lose_only_their_picture() -> None:
    data = docs.word_package(body(), header_xml=_group(["Mairie de Valbonne", "Service social"], picture=True))
    parts = docs.read_zip(data)
    res = protect(docs.write_zip(parts))
    header = text_of(res, "word/header1.xml")
    assert "Mairie de Valbonne" in header and "Service social" in header and "objet retiré" not in header
    assert res.meta["removed"]["images"] == 1 and b"pic:pic" not in res.parts["word/header1.xml"]
    docx.check_structure(res.out, FAMILY[".docx"])


# --- Mots énumérés, polices / enumerated words, fonts --------------------------------------------------------------

def test_surname_equal_to_an_enumerated_word_is_not_refused() -> None:
    paras = (docs.para("Courrier adressé à Mme Agathe Page, 12 rue des Lilas, Valbonne."),
             docs.para("Mme Page est convoquée le 3 mars 2026 à la commission."),
             '<w:p><w:r><w:br w:type="page"/></w:r></w:p>',
             docs.para("Elle est adhérente du syndicat Solidaires depuis 2015."))
    res = protect(docs.word_package("".join(paras)))
    assert "[PERSONNE_" in "".join(unit_texts(res.out, res.meta["meta"]))
    assert b'w:type="page"' in res.parts["word/document.xml"]


def test_font_named_after_a_masked_value_is_replaced_by_calibri_in_word() -> None:
    fonts = (f'{docs.HDR}<w:fonts {docs.NS}><w:font w:name="Marianne"><w:altName w:val="Marianne"/>'
             '<w:panose1 w:val="02000000000000000000"/></w:font><w:font w:name="Calibri"/></w:fonts>')
    run = ('<w:r><w:rPr><w:rFonts w:ascii="Marianne" w:hAnsi="Marianne"/></w:rPr><w:t xml:space="preserve">{}</w:t>'
           '</w:r>')
    paras = ('<w:p>' + run.format("Bonjour Marianne Fictive, votre dossier est complet.") + '</w:p>',
             '<w:p>' + run.format("Merci, Marianne, de votre retour.") + '</w:p>',
             '<w:p><w:r><w:sym w:font="Marianne" w:char="F0FE"/></w:r>' + r(" coché.") + '</w:p>')
    data = docs.word_package("".join(paras))
    parts = docs.read_zip(data)
    parts["word/fontTable.xml"] = fonts.encode("utf-8")
    parts["word/_rels/document.xml.rels"] = parts["word/_rels/document.xml.rels"].replace(
        b"</Relationships>", f'<Relationship Id="rIdF" Type="{docs.R}/fontTable" Target="fontTable.xml"/>'
        '</Relationships>'.encode())
    parts["[Content_Types].xml"] = parts["[Content_Types].xml"].replace(
        b"</Types>", f'<Override PartName="/word/fontTable.xml" ContentType="{docs.CT}wordprocessingml.fontTable+xml"/>'
        '</Types>'.encode())
    data = docs.write_zip(parts)
    _conv, anon, job = docs.engine_job(data, ".docx")
    assert "Marianne" not in anon.text  # le moteur masque le prénom seul / the engine masks the first name alone
    out, meta = docs.run_worker_protect(data, job)
    xml = every_xml(out)
    assert "Marianne" not in xml and 'w:ascii="Calibri"' in xml
    assert xml.count('<w:font w:name="Calibri"') == 1 and meta["removed"]["properties"] == 2
    # Le symbole dans une police ordinaire (jamais lu par le convertisseur) part, compté (quatrième vérification) /
    # the symbol in an ordinary font (never read by the converter) goes, counted (fourth verification).
    assert "<w:sym " not in xml and meta["removed"]["unread_text"] == 1
    docx.check_structure(out, FAMILY[".docx"])


def test_font_named_after_a_masked_value_is_replaced_by_calibri_in_powerpoint() -> None:
    from pptx import Presentation

    prs = Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[1])
    s1.shapes.title.text = "Courrier"
    tf = s1.placeholders[1].text_frame
    tf.text = "Bonjour Marianne Fictive, votre dossier est complet."
    tf.paragraphs[0].runs[0].font.name = "Marianne"
    tf.add_paragraph().text = "Merci, Marianne, de votre retour."
    buf = io.BytesIO()
    prs.save(buf)
    data = buf.getvalue()
    _conv, anon, job = docs.engine_job(data, ".pptx")
    assert "Marianne" not in anon.text
    out, meta = docs.run_worker_protect(data, job)
    assert "Marianne" not in every_xml(out) and 'typeface="Calibri"' in every_xml(out)
    assert meta["removed"]["properties"] == 2
    pptx.check_structure(out, FAMILY[".pptx"])


# --- « Masquer le passage » et ancrages de rechange / mask_section and alternate anchors ------------------------------

def _table(rows: list[tuple[str, str]]) -> str:
    cells = "".join(f'<w:tr><w:tc><w:tcPr><w:tcW w:w="3000" w:type="dxa"/></w:tcPr>{docs.para(a)}</w:tc>'
                    f'<w:tc><w:tcPr><w:tcW w:w="3000" w:type="dxa"/></w:tcPr>{docs.para(b)}</w:tc></w:tr>'
                    for a, b in rows)
    return ('<w:tbl><w:tblPr><w:tblW w:w="6000" w:type="dxa"/></w:tblPr><w:tblGrid><w:gridCol w:w="3000"/>'
            '<w:gridCol w:w="3000"/></w:tblGrid>' + cells + '</w:tbl>')


def test_mask_section_leaves_answers_repeated_outside_the_passage() -> None:
    doc = (docs.para("Situation", "Heading1") + _table([("Question", "Réponse"), ("Logement stable", "Oui"),
                                                       ("Véhicule personnel", "Non")])
           + docs.para("Visa du référent : M. Laurent Exemple.")
           + docs.para("Engagements", "Heading1") + docs.para("Elle est adhérente du syndicat Solidaires.")
           + _table([("Mandat électif", "Oui"), ("Permanence", "Non")])
           + docs.para("Visa du référent : M. Laurent Exemple."))
    res = protect(docs.word_package(doc))

    def decide(sections: list[dict]) -> dict:
        s = next(s for s in sections if "Engagements" in s["text"])
        return {s["id"]: {"decision": "mask_section", "label": "SYNDICAT"}}

    out, final_md, _plan = finalize(res, decide)
    texts = unit_texts(out, res.meta["meta"])
    assert "Logement stable" in texts and texts.count("Oui") == 1 and texts.count("Non") == 1
    assert "| Logement stable | Oui |" in final_md
    assert "Mandat électif" not in texts and "Solidaires" not in " ".join(texts)
    assert sum(1 for t in texts if t.startswith("Visa du référent")) == 1  # la ligne d'avant reste / first stays


@pytest.mark.parametrize(("left", "refused"), [("[SYNDICAT_1] Solidaires", True), ("[SYNDICAT_1] 3", False),
                                               ("[SYNDICAT_1] iv", False)])
def test_finalize_refuses_words_left_in_a_unit_turned_into_a_tag(monkeypatch: pytest.MonkeyPatch, left: str,
                                                                  refused: bool) -> None:
    """Contrôle générique de la version finale (leak-odf n20, p06) : une unité devenue entièrement une balise ne
    garde que des balises et des numéros de page / generic finalize check: a unit turned entirely into a tag keeps
    only tags and page numbers."""
    from gardien.samefmt import worker
    from gardien.samefmt.types import FinalJob, Unit, dump_final_job

    protected = "Avant. Elle est adhérente du syndicat Solidaires. Après."
    s, e = protected.index("Elle"), protected.index(" Après")
    state = {"text": protected[s:e]}

    class Fam:  # famille factice dont la réécriture laisse `left` / fake family whose rewrite leaves `left`
        @staticmethod
        def read_units(data: bytes, target: object, meta: dict) -> list[tuple[str, str, str]]:
            return [("p", "k", state["text"])]

        @staticmethod
        def render_unit(text: str, unit: object) -> str:
            return text

        @staticmethod
        def rewrite(data: bytes, target: object, meta: dict, edits: dict) -> bytes:
            state["text"] = left
            return data + b"."

        @staticmethod
        def free_texts(data: bytes, target: object) -> list[str]:
            return []

        @staticmethod
        def check_structure(data: bytes, target: object) -> None:
            return None

    monkeypatch.setattr(worker, "family_module", lambda target: Fam)
    final_md = protected[:s] + "[SYNDICAT_1]" + protected[e:]
    job = FinalJob(FAMILY[".docx"], [Unit("p", "k", ((s, e),))], {}, protected, final_md,
                   [(s, e, "[SYNDICAT_1]", "section")], [])
    if refused:
        with pytest.raises(SamefmtError) as err:
            worker._finalize(b"data", dump_final_job(job))
        assert err.value.code == "file_residual"
    else:
        assert worker._finalize(b"data", dump_final_job(job)).meta["ok"] is True


def test_units_meta_round_trip_is_unchanged() -> None:
    res = protect(docs.word_package(body()))
    assert [unit_from_json(u).uid for u in res.meta["units"]] == [u.uid for u in res.units]


@pytest.fixture(scope="module")
def footer_letter() -> SimpleNamespace:
    page = docs.page_field()
    footer = ('<w:p>' + r("Délégué syndicat : M. Laurent Exemple") + '</w:p><w:p>' + r("Page ") + page + r(" sur ")
              + '<w:fldSimple w:instr=" NUMPAGES "><w:r><w:t>1</w:t></w:r></w:fldSimple></w:p>')
    return protect(docs.word_package(body(docs.para("Elle est adhérente du syndicat Solidaires.")),
                                     footer_xml=footer))


def test_footer_page_fields_go_when_the_whole_unit_becomes_the_tag(footer_letter: SimpleNamespace) -> None:
    def decide(sections: list[dict]) -> dict:
        s = next(s for s in sections if "En-têtes et pieds de page" in s["text"])
        return {s["id"]: {"decision": "mask_section", "label": "SYNDICAT"}}

    out, _final_md, _plan = finalize(footer_letter, decide)
    footer = docs.read_zip(out)["word/footer1.xml"]
    text = "".join(t.text or "" for t in etree.fromstring(footer).iter(W + "t"))
    assert "Laurent" not in text and "fldChar" not in footer.decode() and b"NUMPAGES" not in footer
    assert set(re.findall(r"\[[A-Z_0-9]+\]", text)) == {"[SYNDICAT_1]"}
