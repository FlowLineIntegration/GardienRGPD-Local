"""Régressions de la quatrième vérification, export dans le format du document (formats-new, office-open).

Symboles (✡, ♿, ☒, lettres cerclées) qui sont des unités et partent avec un passage masqué ; texte jamais lu vidé
même sans lettre ni chiffre ; étiquettes de langue, nombres et couleurs hexadécimales balayés ; renvois de style
pendants ; symboles w:sym d'une police ordinaire ; valeurs numériques des tableurs (marges, version ODF, langue) ;
attributs exigés des tableurs ; fond en image de PowerPoint ; libellés de formulaire avec espace insécable ; styles
renommés d'après un extrait décidé et aiguillage du paquet à la version finale ; formes simples et zones de dessin de
Word ; courses hors des textes lus ; couleurs prédéfinies « lt » et « dk ». Moteur réel, données fictives.
Regressions of the fourth verification round, same-format export. Real engine, fictitious data.
"""

from __future__ import annotations

import io
import re
import zipfile

import pytest
from lxml import etree

import samefmt_odf_docs as od
import samefmt_ooxml_docs as docs
import samefmt_sheet_docs as sdocs
from gardien import masking
from gardien.samefmt import align, docx, odf, pptx
from gardien.samefmt.errors import SamefmtError
from gardien.samefmt.package import rels_name
from gardien.samefmt.sheets import keep, ods, xlsx
from gardien.samefmt.types import FAMILY
from test_samefmt_docx import finalize, protect, text_of, unit_texts
from test_samefmt_ooxml_keeplist import deck_bytes, pprotect
from test_samefmt_pptx import finalize as pfinalize

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
INTRO = "Réunion du 3 mars 2026 avec Mme Camille Fictive et M. Laurent Exemple, 12 rue des Lilas, Valbonne."
CONTACT = "Contact : camille.fictive@exemple.fr, 06 98 76 54 32."
STAR, WHEEL, BALLOT, CRESCENT, CROSS = chr(0x2721), chr(0x267F), chr(0x2612), chr(0x262A), chr(0x271D)
SYMBOLS = (STAR, WHEEL, BALLOT, CRESCENT, CROSS)
CIRCLED = "".join(chr(0x24D0 + ord(c) - ord("a")) for c in "zorglub")  # « zorglub » en lettres cerclées (So)
NBSP, NNBSP = chr(0xA0), chr(0x202F)


def every_xml(out: bytes) -> str:
    return "\n".join(b.decode("utf-8", "replace") for n, b in docs.read_zip(out).items() if n.endswith(".xml"))


def r(text: str, rpr: str = "") -> str:
    return f'<w:r>{"<w:rPr>" + rpr + "</w:rPr>" if rpr else ""}<w:t xml:space="preserve">{text}</w:t></w:r>'


def table(rows: list[tuple[str, str]]) -> str:
    cells = "".join(f'<w:tr><w:tc>{docs.para(a)}</w:tc><w:tc>{docs.para(b)}</w:tc></w:tr>' for a, b in rows)
    return ('<w:tbl><w:tblPr><w:tblW w:w="6000" w:type="dxa"/></w:tblPr><w:tblGrid><w:gridCol w:w="3000"/>'
            '<w:gridCol w:w="3000"/></w:tblGrid>' + cells + '</w:tbl>')


def engagements(sections: list[dict]) -> dict:
    s = next(s for s in sections if "Solidaires" in s["text"])
    return {s["id"]: {"decision": "mask_section", "label": "SYNDICAT"}}


def sp(shape_id: int, text: str, rpr: str = "", fill: str = "") -> str:
    """Zone de texte PowerPoint d'une course / one-run PowerPoint text box."""
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{shape_id}" name="Forme {shape_id}"/><p:cNvSpPr txBox="1"/><p:nvPr/>'
            '</p:nvSpPr><p:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="914400" cy="457200"/></a:xfrm>'
            f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>{fill}</p:spPr><p:txBody><a:bodyPr/><a:lstStyle/><a:p>'
            f'<a:r><a:rPr lang="fr-FR"{rpr}/><a:t>{text}</a:t></a:r></a:p></p:txBody></p:sp>')


def add_shapes(name: str, *shapes: str):
    def edit(parts: dict) -> None:
        xml = parts[name].decode("utf-8") if isinstance(parts[name], bytes) else parts[name]
        parts[name] = xml.replace("</p:spTree>", "".join(shapes) + "</p:spTree>", 1).encode("utf-8")
    return edit


# --- Symboles : des unités, masquées avec le passage (formats-new, critique) ----------------------------------------

def test_symbol_pieces_are_units_and_punctuation_alone_is_not() -> None:
    for text in (STAR, f"{CRESCENT} {CROSS}", CIRCLED, "+", "€", "°", "1"):
        assert align.is_unit_text(text), text
    for text in (".", " . ", "— …", "* * *", f"«{NBSP}»", f"{NNBSP}?", "\t\n", ""):
        assert not align.is_unit_text(text), text
    assert odf._is_unit(STAR) and not odf._is_unit(" — ")


def test_symbol_only_cells_go_with_a_masked_passage_in_word() -> None:
    body = (docs.para(INTRO) + docs.para("Engagements", "Heading1")
            + docs.para("Elle est adhérente du syndicat Solidaires depuis 2015.")
            + table([("Confession déclarée", STAR), ("Situation de handicap", WHEEL), ("Adhésion confirmée", BALLOT)])
            + docs.para(f"{CRESCENT} {CROSS}"))
    res = protect(docs.word_package(body))
    texts = unit_texts(res.out, res.meta["meta"])
    assert STAR in texts and BALLOT in texts and f"{CRESCENT} {CROSS}" in texts  # des unités / units
    out, final_md, _plan = finalize(res, engagements)
    xml = every_xml(out)
    assert not [s for s in SYMBOLS if s in xml] and not [s for s in SYMBOLS if s in final_md]
    assert "[SYNDICAT_1]" in unit_texts(out, res.meta["meta"])
    docx.check_structure(out, FAMILY[".docx"])


def test_symbol_only_shapes_go_with_a_masked_passage_in_powerpoint() -> None:
    res = pprotect(deck_bytes(add_shapes("ppt/slides/slide2.xml", sp(91, STAR), sp(92, f"{CRESCENT} {WHEEL}"))))
    assert STAR in [t for _p, _k, t in pptx.read_units(res.out, FAMILY[".pptx"], res.meta["meta"])]
    out, _final_md = pfinalize(res, engagements)
    xml = every_xml(out)
    assert not [s for s in (STAR, CRESCENT, WHEEL) if s in xml]
    pptx.check_structure(out, FAMILY[".pptx"])


def test_symbol_only_cells_go_with_a_masked_passage_in_odt() -> None:
    from test_samefmt_odf import finalize as ofinalize
    from test_samefmt_odf import protect as oprotect
    from test_samefmt_odf import sections_of

    cell = '<table:table-cell office:value-type="string"><text:p>{}</text:p></table:table-cell>'
    rows = "".join(f"<table:table-row>{cell.format(a)}{cell.format(b)}</table:table-row>"
                   for a, b in (("Confession déclarée", STAR), ("Situation de handicap", WHEEL),
                                ("Adhésion confirmée", BALLOT)))
    body = (f'<text:p>{INTRO}</text:p><text:h text:outline-level="1">Engagements</text:h>'
            '<text:p>Elle est adhérente du syndicat Solidaires depuis 2015.</text:p>'
            '<table:table table:name="T1"><table:table-column table:number-columns-repeated="2"/>' + rows
            + f'</table:table><text:p>{CRESCENT} {CROSS}</text:p>')
    run = oprotect(od.package(od.ODT_MIME, od.content_xml(body), od.styles_xml()), ".odt")
    sections = sections_of(run.protected)
    out, _plan = ofinalize(run, engagements(sections), sections)
    with zipfile.ZipFile(io.BytesIO(out)) as z:
        content = z.read("content.xml").decode("utf-8")
    assert not [s for s in SYMBOLS if s in content] and "[SYNDICAT_1]" in content
    odf.check_structure(out, FAMILY[".odt"])


# --- Texte jamais lu sans lettre ni chiffre (formats-new, élevé) ----------------------------------------------------

def test_unread_symbols_and_circled_letters_are_emptied_in_word() -> None:
    footnotes = (f'<w:footnote w:id="1"><w:p>{r("Source interne ")}<w:dir w:val="rtl"><w:r><w:t>{CIRCLED}</w:t>'
                 f'</w:r></w:dir><w:dir w:val="rtl"><w:r><w:t>{STAR}</w:t></w:r></w:dir><w:bdo w:val="rtl"><w:r>'
                 '<w:t>…</w:t></w:r></w:bdo></w:p></w:footnote>')
    body = (docs.para(INTRO) + '<w:p>' + r("Visa du service ") + f'<w:dir w:val="rtl"><w:r><w:t>{CIRCLED}</w:t>'
            '</w:r></w:dir>' + r(" transmis.") + '</w:p><w:p>' + r("Texte avec renvoi")
            + '<w:r><w:footnoteReference w:id="1"/></w:r>' + r(".") + '</w:p>')
    res = protect(docs.word_package(body, footnotes_xml=footnotes))
    xml = every_xml(res.out)
    assert CIRCLED not in xml and STAR not in xml and "…" not in res.parts["word/footnotes.xml"].decode("utf-8")
    assert res.meta["removed"]["unread_text"] >= 3
    # Le « . » lu après l'appel de note reste / the "." read after the note call stays.
    assert any(t.text == "." for t in etree.fromstring(res.parts["word/document.xml"]).iter(W + "t"))
    docx.check_structure(res.out, FAMILY[".docx"])


# --- Langues, nombres, couleurs (formats-new, critique) -------------------------------------------------------------

def test_language_tags_holding_names_go_in_word_and_powerpoint() -> None:
    body = (docs.para(INTRO)
            + '<w:p>' + r("Note complémentaire au dossier.", '<w:lang w:val="fr-Camille-Fictive" '
                          'w:eastAsia="fr-Laurent-Exemple" w:bidi="ar-Zorglub-4242"/>') + '</w:p>'
            + '<w:p><w:r><w:t xml:lang="fr-Camille-Fictive" xml:space="preserve">Note de suivi.</w:t></w:r></w:p>'
            + '<w:p>' + r("Nota en español.", '<w:lang w:val="es-ES_tradnl"/>') + '</w:p>')
    res = protect(docs.word_package(body))
    xml = every_xml(res.out)
    assert "Camille-Fictive" not in xml and "Laurent-Exemple" not in xml and "Zorglub" not in xml
    assert 'w:val="es-ES_tradnl"' in xml and res.meta["removed"]["unread_text"] >= 3
    docx.check_structure(res.out, FAMILY[".docx"])
    deck = pprotect(deck_bytes(add_shapes("ppt/slides/slide1.xml", sp(90, "Note de service.",
                                                                       ' altLang="fr-Camille-Fictive"'))))
    assert "Camille-Fictive" not in every_xml(deck.out)
    pptx.check_structure(deck.out, FAMILY[".pptx"])


def test_numbers_in_free_attributes_never_ship_a_masked_phone() -> None:
    res = pprotect(deck_bytes(add_shapes("ppt/slides/slide1.xml", sp(93, "Portable personnel : 0698765432."),
                                         sp(94, "Suite du dossier.", ' smtId="0698765432"'))))
    xml = every_xml(res.out)
    assert "0698765432" not in xml and "smtId" not in xml
    pptx.check_structure(res.out, FAMILY[".pptx"])
    assert docx.swept_attribute(W + "w", W + "w", "0698765432")  # un nombre est balayé / a number is swept


def test_drawingml_preset_colours_keep_their_dk_and_lt_forms() -> None:
    fill = ('<a:solidFill><a:prstClr val="ltGray"/></a:solidFill><a:ln><a:solidFill><a:prstClr val="dkBlue"/>'
            '</a:solidFill></a:ln>')
    res = pprotect(deck_bytes(add_shapes("ppt/slides/slide1.xml", sp(95, "Encadré gris clair.", fill=fill))))
    xml = res.parts["ppt/slides/slide1.xml"].decode("utf-8")
    assert 'val="ltGray"' in xml and 'val="dkBlue"' in xml and "unread_text" not in res.meta["removed"]
    for ok in ("ltGray", "dkBlue", "medBlue", "darkSlateGray", "black"):
        assert docx._typed_ok("preset", ok), ok
    assert not docx._typed_ok("preset", "camilleFictive")


# --- Symboles w:sym d'une police ordinaire (formats-new, critique) --------------------------------------------------

def test_sym_letters_in_an_ordinary_font_go() -> None:
    def syms(word: str) -> str:
        return "".join(f'<w:r><w:sym w:font="Arial" w:char="{ord(c):04X}"/></w:r>' for c in word)

    header = '<w:p>' + r("Service ") + syms("Zorglub") + r(" ") + syms("Camille") + '</w:p>'
    body = (docs.para(INTRO) + '<w:p>' + r("Signature : ") + syms("Fictive") + r(" .") + syms("Zorglub") + '</w:p>'
            + '<w:p>' + r("Case ") + '<w:r><w:sym w:font="Wingdings" w:char="F0FE"/></w:r>' + r(" cochée.") + '</w:p>')
    res = protect(docs.word_package(body, header_xml=header))
    assert b'w:font="Arial"' not in res.parts["word/document.xml"]
    assert b"<w:sym " not in res.parts["word/header1.xml"]
    assert res.parts["word/document.xml"].count(b"<w:sym ") == 1  # Wingdings, lu par le convertisseur / read
    assert res.meta["removed"]["unread_text"] >= 2
    docx.check_structure(res.out, FAMILY[".docx"])
    bad = dict(res.parts)
    bad["word/header1.xml"] = bad["word/header1.xml"].replace(
        b"</w:p>", b'<w:r><w:sym w:font="Wingdings" w:char="F0FE"/></w:r></w:p>', 1)
    with pytest.raises(SamefmtError):
        docx.check_structure(docs.write_zip(bad), FAMILY[".docx"])


# --- Tableurs : nombres, version, langue, attributs exigés (formats-new critique, office-open bas) ---------------

ROWS = ('<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
        '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2" t="s"><v>3</v></c></row>'
        '<row r="3"><c r="A3" t="s"><v>4</v></c><c r="B3" t="s"><v>5</v></c></row>')
SST = ["<si><t>Nom</t></si>", "<si><t>Téléphone</t></si>", "<si><t>Camille Fictive</t></si>",
       "<si><t>06 98 76 54 32</t></si>", "<si><t>Laurent Exemple</t></si>", "<si><t>0698765432</t></si>"]


def sheet_protect(data: bytes, ext: str) -> tuple[dict, bytes | None]:
    result, cap, code = sdocs.capture_doc(data, ext)
    assert code is None, code
    return sdocs.run_protect(data, sdocs.protect_job(ext, result, cap))


def styles_xml(font: str = '<sz val="11"/><name val="Calibri"/>') -> str:
    return ('<?xml version="1.0" encoding="UTF-8"?><styleSheet xmlns="http://schemas.openxmlformats.org/'
            f'spreadsheetml/2006/main"><fonts count="1"><font>{font}</font></fonts><fills count="2"><fill>'
            '<patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
            '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
            '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
            '<cellXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/></cellXfs>'
            '</styleSheet>')


def test_structured_values_refuse_number_runs_and_free_numbers() -> None:
    words = frozenset({"solid"})
    for bad in ("06 98 76 54 32", "0698765432", "33698765432", "06.98 76.54 32", "06987654"):
        assert not keep.structured(bad, words), bad
    for good in ("0.7", "12.75pt", "0.0008in 0.0138in 0.0008in", "0.06pt solid #000000", "-0.249977111117893",
                 "1048576", "21600000", "A1:B3", "2026-03-03", "50%"):
        assert keep.structured(good, words), good
    assert keep.structured("000000", words, colour=True) and keep.structured("1500000000", words, data=True)
    assert keep.long_number("0698765432") and not keep.long_number("12345")


def test_xlsx_numeric_attributes_never_ship_a_masked_phone_and_keep_required_ones() -> None:
    after = ('<pageMargins left="0.7" right="0.7" top="0.75" bottom="0.75" header="06 98 76 54 32" footer="0.3"/>'
             '<pageSetup paperSize="9" horizontalDpi="0698765432"/>')
    data = sdocs.styled_xlsx(ROWS, SST, styles_xml())
    data = sdocs.repack(data, {"xl/worksheets/sheet1.xml": lambda b: b.replace(b"</sheetData>", b"</sheetData>"
                                                                                + after.encode())})
    meta, out = sheet_protect(data, ".xlsx")
    assert meta["ok"], meta
    sheet = docs.read_zip(out)["xl/worksheets/sheet1.xml"].decode("utf-8")
    assert "06 98 76 54 32" not in sheet and "0698765432" not in sheet
    margins = re.search(r"<pageMargins[^>]*/>", sheet).group(0)
    assert all(f' {a}="' in margins for a in ("left", "right", "top", "bottom", "header", "footer"))
    assert 'header="0.3"' in margins and 'paperSize="9"' in sheet
    xlsx.check_structure(out, FAMILY[".xlsx"])


def test_xlsx_required_attributes_off_shape_take_their_default_or_the_element_goes() -> None:
    font = '<sz val="11"/><name val="Calibri"/><family val="Zorglub11"/><scheme val="Camille Fictive"/>'
    after = ('<pageMargins left="0.7" right="0.7" top="0.75" bottom="0.75" header="0.3" footer="Zorglub12"/>'
             '<ignoredErrors><ignoredError sqref="Laurent Exemple" numberStoredAsText="1"/></ignoredErrors>')
    data = sdocs.styled_xlsx(ROWS, SST, styles_xml(font))
    data = sdocs.repack(data, {"xl/worksheets/sheet1.xml": lambda b: b.replace(b"</sheetData>", b"</sheetData>"
                                                                                + after.encode())})
    meta, out = sheet_protect(data, ".xlsx")
    assert meta["ok"], meta
    parts = {n: b.decode("utf-8") for n, b in docs.read_zip(out).items() if n.endswith(".xml")}
    styles, sheet = parts["xl/styles.xml"], parts["xl/worksheets/sheet1.xml"]
    assert "<family" not in styles and "<scheme" not in styles and "Zorglub" not in styles + sheet
    assert 'footer="0.3"' in sheet and "ignoredError" not in sheet and "Laurent" not in sheet
    xlsx.check_structure(out, FAMILY[".xlsx"])
    bare = etree.fromstring(f'<worksheet xmlns="{xlsx.NS}"><pageMargins left="0.7" right="0.7" top="0.75" '
                            'bottom="0.75" header="0.3"/></worksheet>')
    with pytest.raises(SamefmtError):
        keep.check(bare, xlsx.SHEET_SCHEMA)


OO = "urn:oasis:names:tc:opendocument:xmlns:"
ODS_NS = (f'xmlns:office="{OO}office:1.0" xmlns:table="{OO}table:1.0" xmlns:text="{OO}text:1.0" '
          f'xmlns:style="{OO}style:1.0" xmlns:fo="{OO}xsl-fo-compatible:1.0" xmlns:number="{OO}datastyle:1.0"')
ODS_MIME = "application/vnd.oasis.opendocument.spreadsheet"


def ods_bytes(rows: list[list[str]], *, version: str = "1.2", auto: str = "", styles_auto: str = "") -> bytes:
    cell = '<table:table-cell office:value-type="string"><text:p>{}</text:p></table:table-cell>'
    body = "".join("<table:table-row>" + "".join(cell.format(c) for c in row) + "</table:table-row>" for row in rows)
    content = (f'<?xml version="1.0" encoding="UTF-8"?><office:document-content {ODS_NS} office:version="{version}">'
               f'<office:automatic-styles>{auto}</office:automatic-styles><office:body><office:spreadsheet>'
               '<table:table table:name="Suivi"><table:table-column table:number-columns-repeated="2"/>'
               f'{body}</table:table></office:spreadsheet></office:body></office:document-content>')
    styles = (f'<?xml version="1.0" encoding="UTF-8"?><office:document-styles {ODS_NS} office:version="1.2">'
              f'<office:automatic-styles>{styles_auto}</office:automatic-styles></office:document-styles>')
    manifest = ('<?xml version="1.0" encoding="UTF-8"?><manifest:manifest xmlns:manifest="urn:oasis:names:tc:'
                'opendocument:xmlns:manifest:1.0" manifest:version="1.2"><manifest:file-entry manifest:full-path="/" '
                f'manifest:media-type="{ODS_MIME}"/><manifest:file-entry manifest:full-path="content.xml" '
                'manifest:media-type="text/xml"/><manifest:file-entry manifest:full-path="styles.xml" '
                'manifest:media-type="text/xml"/></manifest:manifest>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), ODS_MIME)
        for name, text in (("content.xml", content), ("styles.xml", styles), ("META-INF/manifest.xml", manifest)):
            z.writestr(name, text, zipfile.ZIP_DEFLATED)
    return buf.getvalue()


ODS_ROWS = [["Nom", "Téléphone"], ["Camille Fictive", "06 98 76 54 32"], ["Laurent Exemple", "suivi en cours"]]


def test_ods_version_margins_and_language_tags_never_ship_a_masked_value() -> None:
    layout = ('<style:page-layout style:name="pm1"><style:page-layout-properties style:writing-mode="lr-tb" '
              'fo:margin-left="06 98 76 54 32"/></style:page-layout>')
    lang = ('<number:number-style style:name="N1" number:rfc-language-tag="fr-Laurent-Exemple">'
            '<number:number number:decimal-places="0" number:min-integer-digits="1"/></number:number-style>')
    meta, out = sheet_protect(ods_bytes(ODS_ROWS, version="06 98 76 54 32", auto=lang, styles_auto=layout), ".ods")
    assert meta["ok"], meta
    parts = {n: b.decode("utf-8") for n, b in docs.read_zip(out).items() if n.endswith(".xml")}
    blob = "\n".join(parts.values())
    assert "06 98 76 54 32" not in blob and "Laurent-Exemple" not in blob
    assert 'office:version="1.2"' in parts["content.xml"] and 'manifest:version="1.2"' in parts["META-INF/manifest.xml"]
    ods.check_structure(out, FAMILY[".ods"])
    assert not ods.value_ok("x", f"{{{OO}datastyle:1.0}}rfc-language-tag", "fr-Laurent-Exemple")
    assert ods.value_ok("x", f"{{{OO}datastyle:1.0}}rfc-language-tag", "sr-Latn-RS")


# --- ODF : chiffres d'une valeur mesurée (formats-new, critique) ----------------------------------------------------

def test_odt_dotted_phone_in_a_measured_attribute_is_swept() -> None:
    from test_samefmt_odf import protect as oprotect

    assert not odf._plain(odf._q("fo:margin-left"), "06.98 76.54 32")
    assert not odf._plain(odf._q("fo:margin-right"), "0698.7654 32") and odf._plain(odf._q("fo:margin-left"), "2cm")
    auto = ('<style:style style:name="P1" style:family="paragraph"><style:paragraph-properties '
            'fo:margin-left="06.98 76.54 32"/></style:style>')
    body = f'<text:p>{INTRO}</text:p><text:p text:style-name="P1">{CONTACT}</text:p>'
    with pytest.raises(SamefmtError) as err:
        oprotect(od.package(od.ODT_MIME, od.content_xml(body, auto=auto), od.styles_xml()), ".odt")
    assert err.value.code == "file_residual"


# --- Libellés de formulaire avec espace insécable (office-open, moyen) ---------------------------------------------

@pytest.mark.parametrize("space", [NBSP, NNBSP])
def test_form_labels_with_a_no_break_space_before_the_colon(space: str) -> None:
    labels = [f"Nom{space}:", f"Téléphone{space}:", f"Courriel{space}:", f"Suivi{space}:"]
    values = ["Camille Fictive", "06 98 76 54 32", "camille.fictive@exemple.fr", "suivie pour un diabète"]
    sst = [f"<si><t>{t}</t></si>" for pair in zip(labels, values, strict=True) for t in pair]
    rows = "".join(f'<row r="{i + 1}"><c r="A{i + 1}" t="s"><v>{2 * i}</v></c><c r="B{i + 1}" t="s"><v>{2 * i + 1}'
                   '</v></c></row>' for i in range(4))
    data = sdocs.handmade_xlsx(rows, sst)
    result, cap, code = sdocs.capture_doc(data, ".xlsx")
    assert code is None and "Formulaire" in result.markdown
    meta, out = sdocs.run_protect(data, sdocs.protect_job(".xlsx", result, cap))  # n'échoue plus / no longer fails
    assert meta["ok"], meta
    xlsx.check_structure(out, FAMILY[".xlsx"])
    oresult, ocap, ocode = sdocs.capture_doc(ods_bytes([[a, b] for a, b in zip(labels, values, strict=True)]), ".ods")
    assert ocode is None
    ometa, _oout = sdocs.run_protect(ods_bytes([[a, b] for a, b in zip(labels, values, strict=True)]),
                                     sdocs.protect_job(".ods", oresult, ocap))
    assert ometa["ok"], ometa


# --- Version finale : styles et aiguillage (office-open, moyen) -----------------------------------------------------

def test_final_excerpt_in_a_style_name_and_in_the_plumbing_is_not_refused() -> None:
    styles = (f'{docs.HDR}<w:styles xmlns:w="{W[1:-1]}"><w:style w:type="paragraph" w:customStyle="1" '
              'w:styleId="Adressedelexpditeur"><w:name w:val="Adresse de l’expéditeur"/></w:style></w:styles>')
    body = ('<w:p><w:pPr><w:pStyle w:val="Adressedelexpditeur"/></w:pPr>' + r("Courrier de Mme Camille Fictive.")
            + '</w:p>' + docs.para("Le document de suivi précise son adresse et ses besoins de santé."))
    data = docs.simple_docx([], body_xml=body)
    parts = docs.read_zip(data)
    parts["word/styles.xml"] = styles.encode("utf-8")
    parts["word/_rels/document.xml.rels"] = docs.rels([("rId1", f"{docs.R}/styles", "styles.xml", False)]).encode()
    parts["[Content_Types].xml"] = parts["[Content_Types].xml"].replace(
        b"</Types>", f'<Override PartName="/word/styles.xml" ContentType="{docs.CT}wordprocessingml.styles+xml"/>'
        '</Types>'.encode())
    res = protect(docs.write_zip(parts))

    def decide(sections: list[dict]) -> dict:
        s = next(s for s in sections if "adresse" in s["text"])
        return {s["id"]: {"decision": "mask_excerpts", "excerpts": [
            {"category": "VIE_PRIVEE", "text": "adresse", "start": None, "end": None},
            {"category": "VIE_PRIVEE", "text": "document", "start": None, "end": None}]}}

    out, final_md, _plan = finalize(res, decide)  # refusé avant (file_residual) / refused before
    styles_out = docs.read_zip(out)["word/styles.xml"].decode("utf-8")
    assert "Adresse" not in styles_out and "Style perso" in styles_out
    doc_out = docs.read_zip(out)["word/document.xml"].decode("utf-8")
    assert re.search(r'w:pStyle w:val="Perso\d+"', doc_out)
    assert "adresse" not in final_md and "[VIE_PRIVEE_" in final_md
    docx.check_structure(out, FAMILY[".docx"])
    # L'aiguillage n'est pas balayé contre les extraits, le texte du document l'est toujours / the plumbing is not
    # swept against the excerpts, the document's text always is.
    hay = docx.final_texts(out, FAMILY[".docx"])
    assert "word/document.xml" not in hay and "/word/document.xml" not in hay
    assert "word/document.xml" in docx.free_texts(out, FAMILY[".docx"])


def test_final_excerpt_in_an_odf_style_name_is_renamed_not_refused() -> None:
    from test_samefmt_odf import finalize as ofinalize
    from test_samefmt_odf import protect as oprotect
    from test_samefmt_odf import sections_of

    style = ('<style:style style:name="Adresse_20_exp" style:display-name="Adresse de l’expéditeur" '
             'style:family="paragraph"/>')
    body = (f'<text:p text:style-name="Adresse_20_exp">{INTRO}</text:p>'
            '<text:p>Le courrier précise son adresse et ses besoins de santé.</text:p>')
    run = oprotect(od.package(od.ODT_MIME, od.content_xml(body), od.styles_xml(style)), ".odt")
    sections = sections_of(run.protected)
    sec = next(s for s in sections if "adresse" in s["text"])
    decisions = {sec["id"]: {"decision": "mask_excerpts", "excerpts": [
        {"category": "VIE_PRIVEE", "text": "adresse", "start": None, "end": None}]}}
    out, plan = ofinalize(run, decisions, sections)  # refusé avant (file_residual) / refused before
    with zipfile.ZipFile(io.BytesIO(out)) as z:
        styles, content = z.read("styles.xml").decode("utf-8"), z.read("content.xml").decode("utf-8")
    assert "Adresse" not in styles and "Adresse" not in content and "[VIE_PRIVEE_1]" in plan.text
    odf.check_structure(out, FAMILY[".odt"])


# --- Formes simples, zones de dessin, courses hors des textes lus (office-open, bas et détail) --------------------

def _anchor(doc_pr: int, graphic: str) -> str:
    return ('<wp:anchor distT="0" distB="0" distL="0" distR="0" simplePos="0" relativeHeight="1" behindDoc="0" '
            'locked="0" layoutInCell="1" allowOverlap="1"><wp:simplePos x="0" y="0"/><wp:positionH '
            'relativeFrom="column"><wp:posOffset>0</wp:posOffset></wp:positionH><wp:positionV relativeFrom="paragraph">'
            '<wp:posOffset>0</wp:posOffset></wp:positionV><wp:extent cx="914400" cy="457200"/><wp:wrapNone/>'
            f'<wp:docPr id="{doc_pr}" name="Forme {doc_pr}"/><a:graphic>{graphic}</a:graphic></wp:anchor>')


def plain_shape(doc_pr: int, geom: str = "rect") -> str:
    graphic = ('<a:graphicData uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"><wps:wsp>'
               '<wps:cNvSpPr/><wps:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="914400" cy="457200"/></a:xfrm>'
               f'<a:prstGeom prst="{geom}"><a:avLst/></a:prstGeom></wps:spPr><wps:bodyPr/></wps:wsp></a:graphicData>')
    return ('<w:r><mc:AlternateContent><mc:Choice Requires="wps"><w:drawing>' + _anchor(doc_pr, graphic)
            + '</w:drawing></mc:Choice><mc:Fallback><w:pict><v:rect id="r1" style="position:absolute;width:72pt;'
            'height:36pt"/></w:pict></mc:Fallback></mc:AlternateContent></w:r>')


def test_plain_shapes_in_alternate_content_are_kept_not_replaced() -> None:
    body = docs.para(INTRO) + '<w:p>' + plain_shape(5) + r("Réunion du 3 mars, suite.") + '</w:p>'
    header = '<w:p>' + plain_shape(6, "line") + r("Dossier suivi par le service.") + '</w:p>'
    res = protect(docs.word_package(body, header_xml=header))
    xml = every_xml(res.out)
    assert "[objet retiré]" not in xml and "objects" not in res.meta["removed"] and "mc:Fallback" not in xml
    assert res.parts["word/document.xml"].count(b"<wps:wsp>") == 1
    assert res.parts["word/header1.xml"].count(b"<wps:wsp>") == 1
    assert text_of(res, "word/document.xml").endswith("Réunion du 3 mars, suite.")
    docx.check_structure(res.out, FAMILY[".docx"])


def test_drawing_canvas_keeps_its_text_box_as_text() -> None:
    wpc = "http://schemas.microsoft.com/office/word/2010/wordprocessingCanvas"
    note = "Note du canevas : appeler Mme Camille Fictive au 06 98 76 54 32."
    graphic = (f'<a:graphicData uri="{wpc}"><wpc:wpc xmlns:wpc="{wpc}"><wpc:bg/><wpc:whole/><wps:wsp>'
               '<wps:cNvSpPr txBox="1"/><wps:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="914400" cy="457200"/>'
               '</a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></wps:spPr><wps:txbx><w:txbxContent>'
               + docs.para(note) + '</w:txbxContent></wps:txbx><wps:bodyPr/></wps:wsp><pic:pic><pic:nvPicPr>'
               '<pic:cNvPr id="9" name="Image"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip/></pic:blipFill>'
               '<pic:spPr/></pic:pic></wpc:wpc></a:graphicData>')
    fallback = ('<w:pict><v:group id="g1" style="position:absolute;width:72pt;height:36pt" coordsize="21600,21600">'
                '<v:shape id="s1" style="position:absolute;width:21600;height:21600"><v:textbox><w:txbxContent>'
                + docs.para(note) + '</w:txbxContent></v:textbox></v:shape></v:group></w:pict>')
    body = (docs.para(INTRO) + '<w:p><w:r><mc:AlternateContent><mc:Choice Requires="wpc"><w:drawing>'
            + _anchor(7, graphic) + f'</w:drawing></mc:Choice><mc:Fallback>{fallback}</mc:Fallback>'
            '</mc:AlternateContent></w:r></w:p>')
    res = protect(docs.word_package(body))
    xml = res.parts["word/document.xml"].decode("utf-8")
    assert "[objet retiré]" not in xml and "<wpc:wpc>" in xml and "mc:Fallback" not in xml
    texts = unit_texts(res.out, res.meta["meta"])
    assert any(t.startswith("Note du canevas : appeler") and "[PERSONNE_" in t for t in texts)
    assert "pic:pic" not in xml and res.meta["removed"]["images"] == 1 and "objects" not in res.meta["removed"]
    assert "Camille Fictive" not in xml and "06 98 76 54 32" not in xml
    docx.check_structure(res.out, FAMILY[".docx"])


def test_runs_outside_the_read_stories_go_with_their_element() -> None:
    styles = (f'{docs.HDR}<w:styles xmlns:w="{W[1:-1]}"><w:style w:type="paragraph" w:customStyle="1" '
              'w:styleId="Remarque"><w:name w:val="Remarque"/><w:rPr><w:i/></w:rPr><w:r><w:t>Zorglub64</w:t></w:r>'
              '</w:style></w:styles>')
    data = docs.simple_docx([INTRO, "Note de service."])
    parts = docs.read_zip(data)
    parts["word/styles.xml"] = styles.encode("utf-8")
    parts["word/_rels/document.xml.rels"] = docs.rels([("rId1", f"{docs.R}/styles", "styles.xml", False)]).encode()
    parts["[Content_Types].xml"] = parts["[Content_Types].xml"].replace(
        b"</Types>", f'<Override PartName="/word/styles.xml" ContentType="{docs.CT}wordprocessingml.styles+xml"/>'
        '</Types>'.encode())
    res = protect(docs.write_zip(parts))
    out_styles = res.parts["word/styles.xml"].decode("utf-8")
    assert "<w:r>" not in out_styles and "<w:t" not in out_styles and "Zorglub" not in out_styles
    assert res.meta["removed"]["unread_text"] >= 1
    docx.check_structure(res.out, FAMILY[".docx"])
    bad = dict(res.parts)
    bad["word/styles.xml"] = bad["word/styles.xml"].replace(b"</w:style>", b"<w:r><w:t/></w:r></w:style>", 1)
    with pytest.raises(SamefmtError):
        docx.check_structure(docs.write_zip(bad), FAMILY[".docx"])


# --- PowerPoint : fond en image (office-open, élevé) ----------------------------------------------------------------

def test_picture_backgrounds_become_a_theme_colour_and_keep_a_fill() -> None:
    from pptx import Presentation

    bg = ('<p:bg><p:bgPr><a:blipFill dpi="0" rotWithShape="1"><a:blip r:embed="rIdBg"/><a:srcRect/><a:stretch>'
          '<a:fillRect/></a:stretch></a:blipFill><a:effectLst/></p:bgPr></p:bg>')

    def edit(parts: dict) -> None:
        for name in ("ppt/slides/slide1.xml", "ppt/slideLayouts/slideLayout1.xml"):
            xml = parts[name].decode("utf-8") if isinstance(parts[name], bytes) else parts[name]
            parts[name] = re.sub(r"(<p:cSld[^>]*>)", r"\1" + bg, xml, count=1).encode("utf-8")
            rels = rels_name(name)
            rx = parts[rels].decode("utf-8") if isinstance(parts[rels], bytes) else parts[rels]
            parts[rels] = rx.replace("</Relationships>", f'<Relationship Id="rIdBg" Type="{docs.R}/image" '
                                     'Target="../media/fond.png"/></Relationships>').encode("utf-8")
        parts["ppt/media/fond.png"] = docs.png("Zorglub fond")
        ct = parts["[Content_Types].xml"]
        ct = ct.decode("utf-8") if isinstance(ct, bytes) else ct
        if 'Extension="png"' not in ct:
            ct = ct.replace("<Default ", '<Default Extension="png" ContentType="image/png"/><Default ', 1)
        parts["[Content_Types].xml"] = ct.encode("utf-8")

    res = pprotect(deck_bytes(edit))
    for name in ("ppt/slides/slide1.xml", "ppt/slideLayouts/slideLayout1.xml"):
        root = etree.fromstring(res.parts[name])
        bgpr = root.find(f"{P}cSld/{P}bg/{P}bgPr")
        assert bgpr is not None and bgpr.find(f"{A}solidFill/{A}schemeClr").get("val") == "bg1", name
        assert bgpr.find(f"{A}blipFill") is None
    assert res.meta["removed"]["images"] >= 2 and not any(n.startswith("ppt/media/") for n in res.parts)
    pptx.check_structure(res.out, FAMILY[".pptx"])
    assert len(Presentation(io.BytesIO(res.out)).slides) == 2
    bad = dict(res.parts)
    bad["ppt/slides/slide1.xml"] = re.sub(rb"<a:solidFill><a:schemeClr val=\"bg1\"/></a:solidFill>", b"",
                                          bad["ppt/slides/slide1.xml"], count=1)
    with pytest.raises(SamefmtError):
        pptx.check_structure(docs.write_zip(bad), FAMILY[".pptx"])


def test_masked_tags_of_the_final_symbol_case_come_from_the_plan() -> None:
    """Les balises du fichier final viennent de final_md ou de protected_md (contrôle générique inchangé) / the final
    file's tags come from final_md or protected_md."""
    body = (docs.para(INTRO) + docs.para("Engagements", "Heading1")
            + docs.para("Elle est adhérente du syndicat Solidaires depuis 2015.") + table([("Mandat", STAR)]))
    res = protect(docs.word_package(body))
    out, final_md, _plan = finalize(res, engagements)
    tags = {m.group() for t in unit_texts(out, res.meta["meta"]) for m in masking.TAG_RE.finditer(t)}
    assert tags <= {m.group() for m in masking.TAG_RE.finditer(final_md + res.anon.text)}
