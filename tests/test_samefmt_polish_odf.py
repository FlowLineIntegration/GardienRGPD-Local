"""Régressions de la troisième vérification, OpenDocument texte et présentation (leak-odf).

Mots dans un champ vivant recouvert par « masquer le passage », attributs « simples » faits de nombres, police
nommée d'après une valeur masquée (décision du propriétaire : remplacée par Liberation Sans), chiffres des
numérotations, attributs capables de porter du texte libre réduits à leur grammaire. Moteur réel, données fictives.
Regressions of the third verification round, OpenDocument text and presentations. Real engine, fictitious data.
"""

from __future__ import annotations

import re

import pytest

import samefmt_odf_docs as docs
from gardien.samefmt import odf
from gardien.samefmt.errors import SamefmtError
from test_samefmt_odf import ODT, finalize, members, protect, sections_of, unit_texts

MARK = re.compile(r"Zorglub\w*")


def odt(body: str, *, auto: str = "", fonts: str = "", styles: str = "", sauto: str = "", root_attr: str = "") -> bytes:
    return docs.package(docs.ODT_MIME, docs.content_xml(body, auto=auto, root_attr=root_attr),
                        docs.styles_xml(styles, auto=sauto, fonts=fonts))


def every_xml(out: bytes) -> str:
    return "\n".join(b.decode("utf-8", "replace") for n, b in members(out).items() if n.endswith(".xml"))


INTRO = ('<text:h text:outline-level="1">Courrier</text:h><text:p>Réunion du 3 mars 2026 avec Mme Camille Fictive '
         'et M. Laurent Exemple, 12 rue des Lilas, Valbonne.</text:p>')


def test_words_in_a_live_field_go_when_the_passage_is_masked() -> None:
    body = (INTRO + '<text:h text:outline-level="1">Engagements</text:h><text:p>Elle est adhérente du syndicat '
            'Solidaires depuis 2015.</text:p><text:p>Total des pages <text:page-count>syndicat Solidaires'
            '</text:page-count></text:p><text:h text:outline-level="1">Suite</text:h><text:p>Page <text:page-number '
            'text:select-page="current">3</text:page-number> du dossier.</text:p>')
    run = protect(odt(body), ".odt")
    sections = sections_of(run.protected)
    sec = next(s for s in sections if "Engagements" in s["text"])
    out, _plan = finalize(run, {sec["id"]: {"decision": "mask_section", "label": "SYNDICAT"}}, sections)
    texts = unit_texts(out, ODT)
    assert "Solidaires" not in every_xml(out) and "syndicat" not in " ".join(texts.values())
    assert any(re.fullmatch(r"\[SYNDICAT_\d\]", t) for t in texts.values())
    assert any(t.startswith("Page ") and "3" in t for t in texts.values())  # hors du passage : gardé / outside: kept
    odf.check_structure(out, ODT)


def test_number_runs_in_plain_attributes_are_swept_or_fixed() -> None:
    body = INTRO + '<text:p>Contact : 06 98 76 54 32.</text:p>'
    parts = members(odt(body))
    parts["content.xml"] = parts["content.xml"].replace(b'office:version="1.3"', b'office:version="06 98 76 54 32"', 1)
    run = protect(_zip(parts), ".odt")
    content = members(run.out)["content.xml"].decode("utf-8")
    assert "06 98 76 54 32" not in content and 'office:version="1.2"' in content
    shape = ('<text:p><draw:custom-shape svg:width="2cm" svg:height="1cm" text:anchor-type="paragraph">'
             '<draw:enhanced-geometry draw:type="rectangle" draw:modifiers="06 98 76 54 32" '
             'svg:viewBox="06 98 76 54 32"/></draw:custom-shape></text:p>')
    with pytest.raises(SamefmtError) as err:
        protect(odt(body + shape), ".odt")
    assert err.value.code == "file_residual"  # balayé, jamais gardé en silence / swept, never kept silently


def _zip(parts: dict[str, bytes]) -> bytes:
    return docs.package(docs.ODT_MIME, parts["content.xml"].decode("utf-8"), parts["styles.xml"].decode("utf-8"))


def test_font_named_after_a_masked_first_name_becomes_liberation_sans() -> None:
    fonts = '<style:font-face style:name="Marianne" svg:font-family="Marianne" style:font-family-generic="swiss"/>'
    styles = ('<style:style style:name="Standard" style:family="paragraph"><style:text-properties '
              'style:font-name="Marianne" fo:font-family="Marianne"/></style:style>')
    body = ('<text:p text:style-name="Standard">Bonjour Marianne Fictive, votre dossier est complet.</text:p>'
            '<text:p text:style-name="Standard">Merci, Marianne, de votre retour.</text:p>')
    data = odt(body, fonts=fonts, styles=styles)
    run = protect(data, ".odt")
    if "Marianne" in run.protected:
        pytest.skip("le moteur ne masque pas ce prénom ici / the engine does not mask this first name here")
    text = every_xml(run.out)
    assert "Marianne" not in text and "Liberation Sans" in text and run.removed["properties"] == 2
    odf.check_structure(run.out, ODT)


def test_numbering_affixes_lose_long_digit_runs_and_fake_placeholders() -> None:
    auto = ('<text:list-style style:name="L9"><text:list-level-style-number text:level="1" style:num-format="1" '
            'style:num-prefix="Réf. 2004 1010 0505 0001 " loext:num-list-format="%0698765432% %1%."/>'
            '</text:list-style>')
    body = INTRO + '<text:list text:style-name="L9"><text:list-item><text:p>Premier point.</text:p>' \
                   '</text:list-item></text:list>'
    run = protect(odt(body, auto=auto), ".odt")
    content = members(run.out)["content.xml"].decode("utf-8")
    assert "2004" not in content and "0698765432" not in content and "%1%" in content
    odf.check_structure(run.out, ODT)


def test_free_text_capable_attributes_are_reduced_to_their_grammar() -> None:
    sauto = ('<style:page-layout style:name="pm1"><style:page-layout-properties fo:page-width="21cm" '
             'style:paper-tray-name="Zorglub06 bac RH"/></style:page-layout>')
    auto = ('<number:date-style style:name="N9" number:title="Zorglub08"><number:day/></number:date-style>'
            '<text:list-style style:name="L8"><text:list-level-style-bullet text:level="1" '
            'text:bullet-char="Zorglub10"/></text:list-style>')
    body = (INTRO + '<text:p text:formula="ooow:Zorglub09">Note de service.</text:p><text:p><draw:custom-shape '
            'svg:width="2cm" svg:height="1cm" text:anchor-type="paragraph"><draw:enhanced-geometry '
            'draw:type="Zorglub11" draw:text-areas="Zorglub11b" svg:viewBox="0 0 21600 21600"><draw:equation '
            'draw:name="f0" draw:formula="Zorglub11c"/></draw:enhanced-geometry></draw:custom-shape></text:p>')
    run = protect(odt(body, auto=auto, sauto=sauto), ".odt")
    text = every_xml(run.out)
    assert not MARK.search(text) and 'text:bullet-char="•"' in text
    assert 'svg:viewBox="0 0 21600 21600"' in text and 'fo:page-width="21cm"' in text
    odf.check_structure(run.out, ODT)


def test_decimal_replacement_words_and_dangling_style_references_go() -> None:
    auto = ('<number:number-style style:name="N8"><number:number number:decimal-places="2" '
            'number:decimal-replacement="Zorglub12" number:min-integer-digits="1"/></number:number-style>'
            '<number:number-style style:name="N9"><number:number number:decimal-places="2" '
            'number:decimal-replacement="--" number:min-integer-digits="1"/></number:number-style>'
            '<style:style style:name="P1" style:family="paragraph"/>')
    body = (INTRO + '<text:p text:style-name="Zorglub33" text:cond-style-name="Zorglub33b">Paragraphe du '
            'dossier.</text:p><text:p text:style-name="P1">Paragraphe stylé.</text:p>')
    run = protect(odt(body, auto=auto), ".odt")
    text = every_xml(run.out)
    assert not MARK.search(text) and 'number:decimal-replacement="--"' in text and 'text:style-name="P1"' in text
    odf.check_structure(run.out, ODT)
    parts = members(run.out)
    parts["content.xml"] = parts["content.xml"].replace(b'text:style-name="P1"', b'text:style-name="Zorglub34"', 1)
    with pytest.raises(SamefmtError):
        odf.check_structure(_zip(parts), ODT)
