"""Listes de garde Word et PowerPoint, champs, symboles, numéros de page (samefmt.docx, samefmt.pptx, samefmt.align).

Régressions des vérifications de la série précédente (fuites VML, réglages, éléments inconnus, champs gardés,
signet de course, texte des masques ; champ simple et symbole vidés ; pied de page PAGE refusé après « masquer le
passage » ; commentaires PowerPoint non comptés). Moteur réel, données fictives.
Keep-lists for Word and PowerPoint, fields, symbols and page numbers: regressions of the previous round's findings.
Real engine, fictitious data.
"""

from __future__ import annotations

import io
import re
from types import SimpleNamespace

import pytest
from lxml import etree

import samefmt_ooxml_docs as docs
from gardien import masking
from gardien.samefmt import align, docx, pptx
from gardien.samefmt.errors import SamefmtError
from gardien.samefmt.types import FAMILY
from test_samefmt_docx import finalize, folded_hits, protect, text_of, unit_texts

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
INTRO = "Réunion du 3 mars 2026 avec Mme Camille Fictive et M. Laurent Exemple, 12 rue des Lilas, Valbonne."
CONTACT = "Contact : camille.fictive@exemple.fr, 06 98 76 54 32."
SECRETS = ("Camille Fictive", "Laurent Exemple", "camille.fictive@exemple.fr", "06 98 76 54 32")
MARKERS = re.compile(r"Lkq\d+[a-z]*")


def base_body(*extra: str) -> str:
    return docs.para(INTRO) + docs.para(CONTACT) + "".join(extra)


def all_xml(out: bytes) -> str:
    return "\n".join(b.decode("utf-8", "replace") for n, b in docs.read_zip(out).items() if n.endswith(".xml"))


def markers(out: bytes) -> set[str]:
    return {m.group() for t in docs.all_texts(out) for m in MARKERS.finditer(t)}


def section_decision(label: str, needle: str) -> object:
    def decide(sections: list[dict]) -> dict:
        s = next(s for s in sections if needle in s["text"])
        return {s["id"]: {"decision": "mask_section", "label": label}}
    return decide


# --- Word : VML, réglages, éléments inconnus / Word: VML, settings, unknown elements ------------------------------

def test_signature_line_without_preview_becomes_a_placeholder() -> None:
    sig = ('<w:p><w:r><w:t xml:space="preserve">Signature : </w:t></w:r><w:r><w:pict><v:shape id="sig2" '
           'type="#_x0000_t75" style="width:192pt;height:96pt"><o:signatureline v:ext="edit" '
           'id="{0E5D1B12-1111-2222-3333-444455556667}" o:suggestedsigner="Laurent Exemple" '
           'o:suggestedsigner2="Lkq01" o:suggestedsigneremail="camille.fictive@exemple.fr" '
           'signinginstructions="Lkq02" issignatureline="t"/></v:shape></w:pict></w:r></w:p>')
    res = protect(docs.word_package(base_body(sig)))
    assert folded_hits(docs.all_texts(res.out), SECRETS) == []
    assert not markers(res.out) and "signatureline" not in all_xml(res.out)
    assert "Signature : [objet retiré]" in text_of(res, "word/document.xml")
    assert res.meta["removed"]["objects"] == 1


def test_kept_vml_text_box_keeps_only_listed_attributes() -> None:
    gfx = "UEsDBBQABgAIAAAAIQC2gziS/gAAAOEBAAATAAAAW0NvbnRlbnRfVHlwZXNdLnhtbExrcTAz"
    box = ('<w:p><w:r><w:t xml:space="preserve">Encadré : </w:t></w:r><w:r><w:pict><v:shape id="Zone Lkq03" '
           f'o:spid="_x0000_s1026" type="#_x0000_t202" style="width:150pt;height:36pt" o:gfxdata="{gfx}" '
           'alt="Lkq04" o:title="Lkq05" href="https://exemple.fr/Lkq06">'
           '<v:textpath style="font-family:Calibri" string="Lkq07 Laurent Exemple"/><v:textbox><w:txbxContent>'
           + docs.para("Contact Mme Camille Fictive.") + '</w:txbxContent></v:textbox></v:shape></w:pict></w:r></w:p>')
    res = protect(docs.word_package(base_body(box)))
    body = all_xml(res.out)
    assert not markers(res.out) and folded_hits(docs.all_texts(res.out), SECRETS) == []
    for gone in ("gfxdata", "spid", "textpath", "alt=", "o:title", "href"):
        assert gone not in body, gone
    vml = etree.fromstring(res.parts["word/document.xml"]).find(".//{urn:schemas-microsoft-com:vml}shape")
    assert set(vml.attrib) == {"id", "type", "style"} and vml.get("id").startswith("_x0000_s")
    assert re.search(r"Contact Mme \[PERSONNE_\d+\]", text_of(res, "word/document.xml"))
    assert res.meta["removed"]["links"] == 1
    docx.check_structure(res.out, FAMILY[".docx"])


def test_settings_are_rebuilt_from_a_keep_list() -> None:
    settings = (
        '<w:zoom w:percent="100"/><w:attachedSchema w:val="Lkq10"/>'
        '<w:docVars><w:docVar w:name="client" w:val="Lkq11 camille.fictive@exemple.fr"/></w:docVars>'
        '<w:defaultTabStop w:val="708"/><w:characterSpacingControl w:val="doNotCompress"/>'
        '<w:captions><w:caption w:name="Lkq12 Laurent Exemple" w:pos="below" w:numFmt="decimal"/></w:captions>'
        '<w:smartTagType w:namespaceuri="urn:lx" w:name="Contact" w:url="mailto:camille.fictive@exemple.fr"/>'
        '<sl:schemaLibrary xmlns:sl="http://schemas.openxmlformats.org/schemaLibrary/2006/main"><sl:schema '
        'sl:uri="urn:lx" sl:manifestLocation="C:\\Users\\laurent.exemple\\manifest.xml" '
        'sl:schemaLocation="C:\\Users\\Laurent Exemple\\Documents\\schema.xsd"/></sl:schemaLibrary>'
        '<w:activeWritingStyle w:appName="Lkq13" w:lang="fr-FR" w:vendorID="64" w:dllVersion="6" w:nlCheck="1"/>'
        '<w:updateFields w:val="true"/><w:decimalSymbol w:val=","/><w:listSeparator w:val=";"/>')
    res = protect(docs.word_package(base_body(), settings_xml=settings))
    root = etree.fromstring(res.parts["word/settings.xml"])
    names = [etree.QName(el).localname for el in root]
    assert names == ["zoom", "removePersonalInformation", "removeDateAndTime", "defaultTabStop",
                     "characterSpacingControl", "decimalSymbol", "listSeparator"]
    assert not markers(res.out) and folded_hits(docs.all_texts(res.out), SECRETS) == []
    assert "laurent.exemple" not in all_xml(res.out)
    docx.check_structure(res.out, FAMILY[".docx"])


def test_unknown_namespace_elements_go_before_the_units() -> None:
    body = base_body(
        '<w:p><w:r><w:t xml:space="preserve">Texte normal. </w:t></w:r>'
        '<lxu:note xmlns:lxu="urn:lx-unknown">Lkq20 laurent.inconnu@exemple.fr</lxu:note></w:p>',
        '<w:p><w:r><w:t xml:space="preserve">Autre texte. </w:t></w:r>'
        '<w:r><lxu:t xmlns:lxu="urn:lx-unknown">Lkq21</lxu:t></w:r></w:p>',
        '<w:p lxu:ref="Lkq22" xmlns:lxu="urn:lx-unknown"><w:r><w:t>Dernier paragraphe.</w:t></w:r></w:p>')
    res = protect(docs.word_package(body))
    every = all_xml(res.out)
    assert not markers(res.out) and "inconnu" not in every and "<lxu:" not in every and "lxu:ref" not in every
    texts = unit_texts(res.out, res.meta["meta"])
    assert "Texte normal. " in texts and "Autre texte. " in texts and "Dernier paragraphe." in texts
    assert res.meta["removed"]["unread_text"] == 2
    masked = protect(docs.word_package(base_body(
        '<w:p><w:r><w:t xml:space="preserve">Texte normal. </w:t></w:r>'
        '<lxu:note xmlns:lxu="urn:lx-unknown">camille.fictive@exemple.fr</lxu:note></w:p>')))
    assert folded_hits(docs.all_texts(masked.out), SECRETS) == []  # retiré, pas refusé / removed, not refused


def test_kept_page_fields_get_their_canonical_instruction() -> None:
    body = base_body(
        '<w:p><w:r><w:t xml:space="preserve">Page </w:t></w:r><w:fldSimple w:instr=" PAGE \\* Lkq31 ">'
        '<w:r><w:t>1</w:t></w:r></w:fldSimple></w:p>',
        '<w:p><w:r><w:t xml:space="preserve">Page </w:t></w:r>'
        + docs.page_field(' PAGE \\# "laurent.cache@exemple.fr" ') + '</w:p>')
    footer = ('<w:p><w:r><w:t xml:space="preserve">Page </w:t></w:r>' + docs.page_field(" PAGE  \\*  roman  ")
              + '<w:r><w:t xml:space="preserve"> sur </w:t></w:r>'
              '<w:fldSimple w:instr=" NUMPAGES \\* MERGEFORMAT "><w:r><w:t>2</w:t></w:r></w:fldSimple></w:p>')
    res = protect(docs.word_package(body, footer_xml=footer))
    every = all_xml(res.out)
    assert not markers(res.out) and "laurent.cache" not in every
    assert res.meta["removed"]["fields"] == 2  # figés en leur texte / frozen to their text
    foot = res.parts["word/footer1.xml"].decode("utf-8")
    assert '<w:instrText xml:space="preserve"> PAGE \\* roman </w:instrText>' in foot
    assert 'w:instr=" NUMPAGES \\* MERGEFORMAT "' in foot
    assert docx.canonical_field(" page \\* Lkq30 ") is None and docx.canonical_field(" SECTION ") == " SECTION "
    docx.check_structure(res.out, FAMILY[".docx"])


def test_any_attribute_holding_a_masked_value_refuses_the_file() -> None:
    # Une valeur énumérée hors de la norme (aucun nettoyage ne la retire) / an enumerated value off the standard.
    body = base_body('<w:p><w:pPr><w:jc w:val="Laurent Exemple"/></w:pPr><w:r><w:t>Suite.</w:t></w:r></w:p>')
    data = docs.word_package(body)
    _conv, _anon, job = docs.engine_job(data, ".docx")
    with pytest.raises(SamefmtError) as err:
        docs.run_worker_protect(data, job)
    assert err.value.code == "file_residual"


def test_dangling_style_reference_goes_instead_of_refusing() -> None:
    """Un identifiant de style que styles.xml ne définit pas est du texte libre (formats-new w_numeric_attr) : le
    renvoi part, le fichier est prêt et la valeur n'est nulle part ; le contrôle refuse un renvoi pendant / a style id
    no style defines is free text: the reference goes, the file is ready and the value is nowhere."""
    body = base_body('<w:p><w:pPr><w:pStyle w:val="Laurent Exemple"/></w:pPr><w:r><w:t>Suite.</w:t></w:r></w:p>',
                     '<w:p><w:r><w:rPr><w:rStyle w:val="0698765432"/></w:rPr><w:t>Fin.</w:t></w:r></w:p>')
    res = protect(docs.word_package(body))
    xml = res.parts["word/document.xml"].decode("utf-8")
    assert "pStyle" not in xml and "rStyle" not in xml and "Laurent" not in xml and "0698765432" not in xml
    docx.check_structure(res.out, FAMILY[".docx"])
    bad = dict(res.parts)
    bad["word/document.xml"] = bad["word/document.xml"].replace(
        b"<w:p>", b'<w:p><w:pPr><w:pStyle w:val="Titre1"/></w:pPr>', 1)
    with pytest.raises(SamefmtError):
        docx.check_structure(docs.write_zip(bad), FAMILY[".docx"])


def test_free_texts_skip_only_typed_values_with_their_shape() -> None:
    res = protect(docs.letter_docx())
    texts = docx.free_texts(res.out, FAMILY[".docx"])
    assert "Zone de texte 50" in texts and "Citation soignée" in texts  # noms gardés balayés / kept names swept
    # Un nombre aussi : un numéro masqué y tiendrait / a number too: a masked number would fit.
    assert any(t.isdigit() and len(t) >= 3 for t in texts)
    swept = docx.swept_attribute
    assert swept(W + "pStyle", W + "val", "Courrier") and swept(W + "fldSimple", W + "instr", " PAGE ")
    assert swept("{urn:schemas-microsoft-com:office:office}signatureline",
                 "{urn:schemas-microsoft-com:office:office}suggestedsigner", "Laurent Exemple")
    assert swept(A + "rPr", "bmk", "Laurent Exemple") and swept(W + "smartTagType", W + "url", "mailto:x@exemple.fr")
    # Décision du propriétaire : les noms de polices sont balayés (et remplacés avant) / owner: font names are swept.
    assert swept(W + "rFonts", W + "ascii", "Times New Roman") and swept(A + "latin", "typeface", "Arial")
    # Quatrième vérification : nombres, GUID, langues et couleurs hexadécimales balayés (formats-new) ; seuls les
    # mots de la norme restent hors du balayage / fourth verification: numbers, GUIDs, languages and hex colours are
    # swept; only the standard's words stay out of the sweep.
    assert swept(W + "sz", W + "val", "24") and swept(W + "lang", W + "eastAsia", "ja-JP")
    assert swept(W + "pStyle", W + "val", "0698765432") and swept(A + "rPr", "smtId", "0698765432")
    assert swept(A + "fld", "id", "{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}") and not swept(W + "t", W + "x", " ")
    assert swept(W + "shd", W + "fill", "D9E2F3") and not swept(W + "shd", W + "fill", "auto")
    assert swept(W + "lang", W + "val", "fr-Camille-Fictive")
    # La forme reste contrôlée : une langue à deux variantes n'est pas une étiquette / the shape is still checked.
    assert not docx.typed_value_problem(etree.fromstring(f'<w:lang xmlns:w="{W[1:-1]}" w:val="es-ES_tradnl"/>'))
    for value in ("fr-Camille-Fictive", "ar-Zorglub-4242", "fr-FR-Camille"):
        assert docx.typed_value_problem(etree.fromstring(f'<w:lang xmlns:w="{W[1:-1]}" w:val="{value}"/>'))
    assert swept(W + "lang", W + "eastAsia", "Laurent Exemple")
    assert swept(W + "p", f"{{{docx.XML_NS}}}lang", "camille.fictive@exemple.fr")
    assert swept(A + "rPr", "altLang", "Laurent Exemple") and swept(A + "sysClr", "lastClr", "Laurent Exemple")
    assert not swept(W + "br", W + "type", "page") and swept(W + "br", W + "type", "Laurent Exemple")
    assert not swept(W + "lsdException", W + "name", "heading 1") and swept(W + "lsdException", W + "name",
                                                                              "Laurent Exemple")
    assert not swept(W + "compatSetting", W + "name", "compatibilityMode")
    assert swept(W + "compatSetting", W + "uri", "mailto:camille.fictive@exemple.fr")
    assert swept(W + "sym", W + "font", "Laurent Exemple")


@pytest.mark.parametrize("change", ["unknown_element", "signature_line", "gfxdata", "settings_child", "rsid",
                                    "text_outside", "page_switch"])
def test_structure_check_refuses_anything_off_the_keep_list(change: str) -> None:
    res = protect(docs.word_package(base_body(), footer_xml='<w:p>' + docs.page_field() + '</w:p>',
                                    settings_xml='<w:zoom w:percent="100"/>'))
    parts = dict(res.parts)
    doc = parts["word/document.xml"].decode("utf-8")
    if change == "unknown_element":
        doc = doc.replace("</w:body>", '<lxu:x xmlns:lxu="urn:lx-unknown"/></w:body>')
    elif change == "signature_line":
        doc = doc.replace("</w:body>", '<w:p><w:r><w:pict><v:shape id="a"><o:signatureline/></v:shape></w:pict>'
                          '</w:r></w:p></w:body>')
    elif change == "gfxdata":
        doc = doc.replace("</w:body>", '<w:p><w:r><w:pict><v:shape id="a" o:gfxdata="UEsDB"/></w:pict></w:r></w:p>'
                          '</w:body>')
    elif change == "settings_child":
        parts["word/settings.xml"] = parts["word/settings.xml"].replace(
            b"</w:settings>", b'<w:docVars><w:docVar w:name="a" w:val="b"/></w:docVars></w:settings>')
    elif change == "rsid":
        doc = doc.replace("<w:p>", '<w:p w:rsidR="00A1B2C3">', 1)
    elif change == "text_outside":
        doc = doc.replace("<w:pgSz ", "<w:pgSz>Lkq40</w:pgSz><w:cols ", 1)
    elif change == "page_switch":
        parts["word/footer1.xml"] = parts["word/footer1.xml"].replace(b" PAGE ", b" PAGE \\* Lkq41 ")
    parts["word/document.xml"] = doc.encode("utf-8")
    with pytest.raises(SamefmtError) as err:
        docx.check_structure(docs.write_zip(parts), FAMILY[".docx"])
    assert err.value.code == "file_structure"


# --- Word : numéro de page vivant et « masquer le passage » / live page number and "mask the passage" ---------------

def page_number_docx(footer_runs: str) -> bytes:
    from docx import Document
    from docx.oxml import parse_xml

    d = Document()
    footer = d.sections[0].footer.paragraphs[0]._p
    for run in re.findall(r"<w:r>.*?</w:r>|<w:fldSimple .*?</w:fldSimple>", footer_runs):
        footer.append(parse_xml(run.replace("<w:r>", f'<w:r xmlns:w="{W[1:-1]}">', 1)
                                .replace("<w:fldSimple ", f'<w:fldSimple xmlns:w="{W[1:-1]}" ', 1)))
    d.add_heading("Compte rendu de suivi", level=1)
    d.add_paragraph(INTRO)
    d.add_heading("Santé", level=2)
    d.add_paragraph("Mme Fictive est suivie pour un diabète depuis 2019 et reste en arrêt de travail.")
    d.add_heading("Engagements", level=2)
    d.add_paragraph("Elle est adhérente du syndicat Solidaires depuis 2015, article 1 du règlement intérieur.")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


@pytest.mark.parametrize("footer", [docs.page_field(),
                                    '<w:fldSimple w:instr=" PAGE "><w:r><w:t>1</w:t></w:r></w:fldSimple>'],
                         ids=["complex", "simple"])
@pytest.mark.parametrize("passage", ["article 1", "En-têtes et pieds de page"])
def test_page_number_footer_survives_mask_section(footer: str, passage: str) -> None:
    res = protect(page_number_docx(footer))
    out, final_md, _plan = finalize(res, section_decision("SYNDICAT", passage))
    foot = docs.read_zip(out)["word/footer1.xml"].decode("utf-8")
    assert "[" not in foot and ">1</w:t>" in foot  # aucune balise, le numéro reste / no tag, the number stays
    assert ("fldChar" in foot and " PAGE " in foot) or 'w:instr=" PAGE "' in foot  # champ vivant / live field
    assert "[SYNDICAT_1]" in final_md
    if passage == "article 1":
        assert "[SYNDICAT_1]" in unit_texts(out, res.meta["meta"])
    docx.check_structure(out, FAMILY[".docx"])


def test_rewrite_piece_leaves_a_live_field_only_unit_alone() -> None:
    t = etree.Element(W + "t")
    t.text = "1"
    piece: align.Piece = [(docx._FieldSlot(t), "1")]
    align.rewrite_piece(piece, [(0, 1, "[SYNDICAT_1]")])
    assert t.text == "1"


# --- Word : champ simple, appel de note dans un champ, symboles / simple field, note reference, symbols -----------

def test_simple_field_in_a_body_paragraph_is_its_own_unit() -> None:
    body = (docs.para("Compte rendu")
            + '<w:p><w:r><w:t xml:space="preserve">Paragraphe A : courrier pour </w:t></w:r>'
            '<w:fldSimple w:instr=" MERGEFIELD Civilite "><w:r><w:t>Madame</w:t></w:r></w:fldSimple>'
            '<w:r><w:t xml:space="preserve"> Camille Fictive, suivie depuis 2019 à Valbonne.</w:t></w:r></w:p>'
            + docs.para("Paragraphe D : rien de particulier pour Laurent Exemple ce jour-là."))
    res = protect(docs.word_package(body))
    assert "unread_text" not in res.meta["removed"] and res.meta["removed"]["fields"] == 1
    texts = unit_texts(res.out, res.meta["meta"])
    assert any(t.startswith("Paragraphe A : courrier pour") and "suivie depuis 2019" in t for t in texts)
    assert texts[-1] == "Madame"  # listé à part, comme le convertisseur / listed apart, as the converter does
    doc = res.parts["word/document.xml"].decode("utf-8")
    assert "MERGEFIELD" not in doc and "Civilite" not in doc and "fldSimple" not in doc
    para = text_of(res, "word/document.xml")
    assert "courrier pour Madame [PERSONNE_" in para and "Camille" not in para
    out, _final_md, _plan = finalize(res, section_decision("SYNDICAT", "Paragraphe A"))
    assert "Paragraphe A" not in text_of(SimpleNamespace(parts=docs.read_zip(out)), "word/document.xml")
    docx.check_structure(out, FAMILY[".docx"])


def test_note_reference_inside_a_field_instruction_is_kept() -> None:
    body = base_body(
        '<w:p><w:r><w:t xml:space="preserve">Lien : </w:t></w:r><w:r><w:fldChar w:fldCharType="begin"/></w:r>'
        '<w:r><w:instrText>HYPERLINK "</w:instrText></w:r><w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr>'
        '<w:footnoteReference w:id="1"/></w:r><w:r><w:instrText>https://exemple.fr/fiche"</w:instrText></w:r>'
        '<w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>Camille Fictive</w:t></w:r>'
        '<w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>')
    notes = ('<w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p></w:footnote>'
             '<w:footnote w:id="0" w:type="continuationSeparator"><w:p><w:r><w:continuationSeparator/></w:r></w:p>'
             '</w:footnote><w:footnote w:id="1"><w:p><w:r><w:footnoteRef/></w:r><w:r><w:t xml:space="preserve"> '
             'Source : dossier transmis par Laurent Exemple.</w:t></w:r></w:p></w:footnote>')
    res = protect(docs.word_package(body, footnotes_xml=notes))
    assert "unread_text" not in res.meta["removed"]
    doc = res.parts["word/document.xml"].decode("utf-8")
    assert '<w:footnoteReference w:id="1"/>' in doc and "exemple.fr/fiche" not in doc
    assert "Lien : [PERSONNE_" in text_of(res, "word/document.xml")
    assert "Source : dossier transmis par [PERSONNE_" in text_of(res, "word/footnotes.xml")


def test_symbols_are_read_like_the_converter() -> None:
    def sym(font: str, char: str) -> str:
        return f'<w:r><w:sym w:font="{font}" w:char="{char}"/></w:r>'

    body = base_body(
        '<w:p><w:r><w:t xml:space="preserve">Situation familiale : </w:t></w:r>' + sym("Wingdings", "F0A8")
        + '<w:r><w:t xml:space="preserve"> mariée </w:t></w:r>' + sym("Wingdings", "F0FE")
        + '<w:r><w:t xml:space="preserve"> célibataire</w:t></w:r></w:p>',
        '<w:p><w:r><w:t xml:space="preserve">Orientation </w:t></w:r>' + sym("Symbol", "F0AE")
        + '<w:r><w:t xml:space="preserve"> Mme Camille Fictive est orientée vers le service social.</w:t></w:r></w:p>')
    header = ('<w:p><w:r><w:t xml:space="preserve">Fiche </w:t></w:r>' + sym("Wingdings", "F0A8")
              + '<w:r><w:t xml:space="preserve"> de liaison</w:t></w:r></w:p>')
    res = protect(docs.word_package(body, header_xml=header))
    # L'en-tête n'a aucun caractère pour le symbole : le convertisseur ne le lit pas, il part, compté (quatrième
    # vérification) / the header reader gives the symbol no character: never read, it goes, counted.
    assert res.meta["removed"]["unread_text"] == 1 and b"<w:sym " not in res.parts["word/header1.xml"]
    texts = unit_texts(res.out, res.meta["meta"])
    assert any(t.startswith("Situation familiale :") and t.endswith("célibataire") for t in texts)
    assert any(t.startswith("Orientation ") and "[PERSONNE_" in t and t.endswith("service social.") for t in texts)
    assert "Fiche  de liaison" in texts  # en-tête : aucun caractère pour le symbole / header: no character
    assert res.parts["word/document.xml"].count(b"<w:sym ") == 3
    docx.check_structure(res.out, FAMILY[".docx"])


# --- PowerPoint -----------------------------------------------------------------------------------------------------

def deck_bytes(edit: object = None) -> bytes:
    """Présentation fictive de deux diapositives, retouchée en XML par `edit(parts)` / fictitious two-slide deck."""
    from pptx import Presentation

    prs = Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[1])
    s1.shapes.title.text = "Suivi de Mme Camille Fictive"
    s1.placeholders[1].text_frame.text = CONTACT
    s1.notes_slide.notes_text_frame.text = "Rappeler M. Laurent Exemple au 06 98 76 54 32."
    s2 = prs.slides.add_slide(prs.slide_layouts[1])
    s2.shapes.title.text = "Engagements"
    s2.placeholders[1].text_frame.text = "Elle est adhérente du syndicat Solidaires depuis 2015."
    s2.notes_slide.notes_text_frame.text = "Délégué syndical : M. Laurent Exemple."
    buf = io.BytesIO()
    prs.save(buf)
    parts: dict[str, bytes | str] = dict(docs.read_zip(buf.getvalue()))
    if edit is not None:
        edit(parts)
    return docs.write_zip(parts)


def ptext(parts: dict, name: str) -> str:
    v = parts[name]
    return v.decode("utf-8") if isinstance(v, bytes) else v


def pprotect(data: bytes) -> SimpleNamespace:
    from test_samefmt_pptx import protect as protect_pptx

    return protect_pptx(data)


def shape(id_: int, inner: str, nvpr: str = "", rpr: str = "") -> str:
    """Zone de texte d'une diapositive ; `inner` est un texte ou le XML d'un paragraphe / a slide text box."""
    runs = inner if inner.startswith("<") else f'<a:r><a:rPr lang="fr-FR"{rpr}/><a:t>{inner}</a:t></a:r>'
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{id_}" name="Zone"/><p:cNvSpPr txBox="1"/><p:nvPr>{nvpr}</p:nvPr>'
            '</p:nvSpPr><p:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="914400" cy="300000"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr><p:txBody><a:bodyPr/><a:lstStyle/>'
            f'<a:p>{runs}</a:p></p:txBody></p:sp>')


def test_run_bookmark_attribute_is_dropped() -> None:
    def edit(parts: dict) -> None:
        name = "ppt/slides/slide1.xml"
        parts[name] = ptext(parts, name).replace(
            "</p:spTree>", shape(905, "Signet", rpr=' bmk="Laurent Exemple"') + shape(906, "Voir", rpr=' bmk="Lkq50"')
            + "</p:spTree>", 1)

    res = pprotect(deck_bytes(edit))
    assert "bmk=" not in all_xml(res.out) and not markers(res.out)
    assert folded_hits(docs.all_texts(res.out), SECRETS) == []
    pptx.check_structure(res.out, FAMILY[".pptx"])


def test_masters_layouts_and_notes_keep_neutral_field_text_only() -> None:
    def edit(parts: dict) -> None:
        lay = "ppt/slideLayouts/slideLayout2.xml"
        parts[lay] = ptext(parts, lay).replace("</p:spTree>", shape(
            960, '<a:fld id="{CCCC1111-2222-3333-4444-555566667777}" type="datetimeFigureOut"><a:rPr lang="fr-FR"/>'
            '<a:t>Lkq60 laurent.date@exemple.fr</a:t></a:fld>') + shape(961, "Lkq61 texte ajouté au modèle")
            + "</p:spTree>", 1)
        mst = "ppt/slideMasters/slideMaster1.xml"
        parts[mst] = re.sub(r'(<a:fld [^>]*type="slidenum"[^>]*>.*?<a:t>)[^<]*(</a:t>)', r"\g<1>Lkq62\2",
                            ptext(parts, mst), count=1, flags=re.S)
        notes = next(n for n in parts if re.fullmatch(r"ppt/notesSlides/notesSlide\d+\.xml", n))
        parts[notes] = ptext(parts, notes).replace("</p:spTree>", shape(
            952, '<a:fld id="{AAAA1111-2222-3333-4444-555566667777}" type="slidenum"><a:rPr lang="fr-FR"/>'
            '<a:t>Lkq63 laurent.numero@exemple.fr</a:t></a:fld>', nvpr='<p:ph type="sldNum" sz="quarter" idx="5"/>')
            + "</p:spTree>", 1)

    res = pprotect(deck_bytes(edit))
    assert not markers(res.out) and "laurent." not in all_xml(res.out)
    for name, blob in res.parts.items():
        if re.match(r"ppt/(slideLayouts|slideMasters|notesMasters|notesSlides)/\w+\.xml$", name):
            root = etree.fromstring(blob)
            fields = [t.text for t in root.iter(A + "t") if t.getparent().tag == A + "fld" and t.text]
            assert set(fields) <= {pptx._NEUTRAL_FIELD["slidenum"]}, (name, fields)
    assert res.meta["removed"]["unread_text"] >= 1  # la zone ajoutée au modèle / the shape added to the layout
    pptx.check_structure(res.out, FAMILY[".pptx"])


def test_comments_sections_and_custom_shows_are_counted() -> None:
    p188 = "http://schemas.microsoft.com/office/powerpoint/2018/8/main"
    ns = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/'
          'officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')

    def edit(parts: dict) -> None:
        parts["ppt/comments/comment1.xml"] = (f'{docs.HDR}<p:cmLst {ns}><p:cm authorId="0" idx="1"><p:pos x="1" y="1"/>'
                                              '<p:text>Lkq70 avis</p:text></p:cm></p:cmLst>')
        parts["ppt/comments/modernComment_1.xml"] = (
            f'{docs.HDR}<p188:cmLst xmlns:p188="{p188}" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            '<p188:cm id="{B0000000-0000-0000-0000-000000000001}" authorId="{A0000000-0000-0000-0000-000000000001}">'
            '<p188:txBody><a:bodyPr/><a:p><a:r><a:t>Lkq71</a:t></a:r></a:p></p188:txBody></p188:cm></p188:cmLst>')
        rels = "ppt/slides/_rels/slide1.xml.rels"
        parts[rels] = ptext(parts, rels).replace(
            "</Relationships>", f'<Relationship Id="rIdC1" Type="{docs.R}/comments" Target="../comments/comment1.xml"/>'
            '<Relationship Id="rIdC2" Type="http://schemas.microsoft.com/office/2018/10/relationships/comments" '
            'Target="../comments/modernComment_1.xml"/></Relationships>')
        ct = ptext(parts, "[Content_Types].xml")
        parts["[Content_Types].xml"] = ct.replace("</Types>", (
            f'<Override PartName="/ppt/comments/comment1.xml" ContentType="{docs.CT}presentationml.comments+xml"/>'
            '<Override PartName="/ppt/comments/modernComment_1.xml" '
            'ContentType="application/vnd.ms-powerpoint.comments+xml"/></Types>'))
        pres = ptext(parts, "ppt/presentation.xml")
        rid = re.search(r'<p:sldId [^>]*r:id="(rId\d+)"', pres).group(1)
        parts["ppt/presentation.xml"] = pres.replace("</p:presentation>", (
            f'<p:custShowLst><p:custShow name="Lkq72" id="0"><p:sldLst><p:sld r:id="{rid}"/></p:sldLst></p:custShow>'
            '</p:custShowLst><p:extLst><p:ext uri="{521415D9-36F7-43E2-AB2F-B90AF26B5E84}"><p14:sectionLst '
            'xmlns:p14="http://schemas.microsoft.com/office/powerpoint/2010/main"><p14:section name="Lkq73" '
            'id="{CCCC0000-0000-0000-0000-000000000001}"><p14:sldIdLst/></p14:section><p14:section name="Lkq74" '
            'id="{CCCC0000-0000-0000-0000-000000000002}"><p14:sldIdLst/></p14:section></p14:sectionLst></p:ext>'
            '</p:extLst></p:presentation>'))

    res = pprotect(deck_bytes(edit))
    assert res.meta["removed"]["comments"] == 2
    assert res.meta["removed"]["unread_text"] == 3  # deux sections, un diaporama personnalisé / 2 sections, 1 show
    assert not markers(res.out) and not any(n.startswith("ppt/comments") for n in res.parts)
    pptx.check_structure(res.out, FAMILY[".pptx"])


def test_unknown_elements_and_alternate_content_leave_the_slides() -> None:
    def edit(parts: dict) -> None:
        name = "ppt/slides/slide1.xml"
        x = ptext(parts, name).replace("</p:spTree>", shape(
            906, '<a:r><a:t>Texte normal.</a:t></a:r><lxu:note xmlns:lxu="urn:lx-unknown">Lkq80 '
            'laurent.inconnu@exemple.fr</lxu:note>') + "</p:spTree>", 1)
        parts[name] = x.replace("</p:sld>", (
            '<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
            '<mc:Choice xmlns:p14="http://schemas.microsoft.com/office/powerpoint/2010/main" Requires="p14">'
            '<p:transition spd="slow" p14:dur="2000"><p14:prism/></p:transition></mc:Choice><mc:Fallback>'
            '<p:transition spd="slow"><p:fade/></p:transition></mc:Fallback></mc:AlternateContent></p:sld>'))

    res = pprotect(deck_bytes(edit))
    slide = res.parts["ppt/slides/slide1.xml"].decode("utf-8")
    assert not markers(res.out) and "inconnu" not in slide and "AlternateContent" not in slide and "p14:" not in slide
    assert '<p:transition spd="slow"><p:fade/></p:transition>' in slide
    assert "Texte normal." in [t for _p, _k, t in pptx.read_units(res.out, FAMILY[".pptx"], res.meta["meta"])]
    assert res.meta["removed"]["unread_text"] == 1
    pptx.check_structure(res.out, FAMILY[".pptx"])


def test_hidden_first_slide_does_not_cut_the_notes_from_their_slide() -> None:
    from pptx import Presentation

    def edit(parts: dict) -> None:
        # La diapositive 1 masquée, avec l'identifiant de relation rId2 que les notes donnent à leur diapositive.
        # Slide 1 hidden, holding relationship id rId2, the id notes give their slide.
        name = "ppt/slides/slide1.xml"
        parts[name] = ptext(parts, name).replace("<p:sld ", '<p:sld show="0" ', 1)
        rels = ptext(parts, "ppt/_rels/presentation.xml.rels")
        old = re.search(r'Id="(rId\d+)"[^>]*Target="slides/slide1.xml"', rels).group(1)
        if old != "rId2":
            swap = {"rId2": "rIdTMP", old: "rId2"}
            for part in ("ppt/_rels/presentation.xml.rels", "ppt/presentation.xml"):
                text = ptext(parts, part)
                for a, b in swap.items():
                    text = text.replace(f'"{a}"', f'"{b}"')
                parts[part] = text.replace('"rIdTMP"', f'"{old}"')

    data = deck_bytes(edit)
    res = pprotect(data)
    prs = Presentation(io.BytesIO(res.out))
    assert len(prs.slides) == 1 and prs.slides[0].shapes.title.text == "Engagements"
    rels = {n: b.decode("utf-8") for n, b in res.parts.items() if n.startswith("ppt/notesSlides/_rels/")}
    assert rels and all("../slides/slide" in r for r in rels.values())
    pptx.check_structure(res.out, FAMILY[".pptx"])


@pytest.mark.parametrize("change", ["bmk", "unknown", "presentation_child", "master_text"])
def test_pptx_structure_check_refuses_anything_off_the_keep_list(change: str) -> None:
    res = pprotect(deck_bytes())
    parts = dict(res.parts)
    if change == "bmk":
        parts["ppt/slides/slide1.xml"] = parts["ppt/slides/slide1.xml"].replace(b"<a:r>", b'<a:r><a:rPr bmk="x"/>', 1)
    elif change == "unknown":
        parts["ppt/slides/slide1.xml"] = parts["ppt/slides/slide1.xml"].replace(
            b"</p:spTree>", b'<lxu:x xmlns:lxu="urn:lx-unknown"/></p:spTree>')
    elif change == "presentation_child":
        parts["ppt/presentation.xml"] = parts["ppt/presentation.xml"].replace(
            b"</p:presentation>", b'<p:custShowLst/></p:presentation>')
    elif change == "master_text":
        name = "ppt/slideMasters/slideMaster1.xml"
        parts[name] = parts[name].replace(b"</a:p>", b"<a:r><a:t>Lkq90</a:t></a:r></a:p>", 1)
    with pytest.raises(SamefmtError) as err:
        pptx.check_structure(docs.write_zip(parts), FAMILY[".pptx"])
    assert err.value.code == "file_structure"


def test_final_mask_section_on_a_cleaned_deck() -> None:
    from test_samefmt_pptx import finalize as finalize_pptx

    res = pprotect(deck_bytes())
    out, final_md = finalize_pptx(res, section_decision("SYNDICAT", "syndicat"))
    tags = {m.group() for _p, _k, t in pptx.read_units(out, FAMILY[".pptx"], res.meta["meta"])
            for m in masking.TAG_RE.finditer(t)}
    assert "[SYNDICAT_1]" in tags and tags <= {m.group() for m in masking.TAG_RE.finditer(final_md + res.anon.text)}
