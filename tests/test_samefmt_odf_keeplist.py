"""Listes de ce qui est gardé des familles OpenDocument (contrat D3, §2.7) : constats de vérification corrigés.

Données fictives (tests/samefmt_odf_docs.py). Chaque test passe par le vrai convertisseur, le vrai moteur et les
cibles du processus isolé appelées dans ce processus (outils de test_samefmt_odf). Couvre : formats de numérotation
(loext:num-list-format, style:num-list-format) en liste et en titres, ODT, ODP et modèles ; attributs, éléments et
espaces de noms étrangers ou hors liste ; renvois (copie de cadre, chaînage, liste continuée, connecteur), plages
d'impression, équations de forme, données de forme, ligne de signature, tabulation de remplissage, condition de
style ; tableau de présentation avec son image de remplacement ; champs vivants (numéro et nombre de pages) jamais
balisés ; nom de style encodé ; free_texts qui rend tout attribut hors de la liste mesurée ; check_structure qui
refuse tout ce qui sort des listes.
Keep-lists of the OpenDocument families: the verifier findings, fixed. Fictitious data, real converter and engine.
"""

from __future__ import annotations

import re

import pytest
from lxml import etree

import samefmt_odf_docs as docs
import test_samefmt_odf as base
from gardien import taxonomy
from gardien.samefmt import align, odf, sweep, worker
from gardien.samefmt.errors import SamefmtError
from gardien.samefmt.types import dump_protect_job

ODT, ODP = base.ODT, base.ODP
NS = odf.NS
TEXT, DRAW, TABLE, STYLE, PRES = base.TEXT, base.DRAW, base.TABLE, base.STYLE, base.PRES
LOEXT, SVG = f"{{{NS['loext']}}}", f"{{{NS['svg']}}}"
KEPT_NS = {NS[p] for p in ("office", "style", "text", "table", "draw", "fo", "svg", "number", "presentation",
                           "smil", "dr3d", "loext", "xml")}
NUM_FORMATS = (f"{STYLE}num-list-format", f"{LOEXT}num-list-format")


def markers(out: bytes) -> list[str]:
    """Marqueurs « KonNN » jamais lus restés dans le paquet / unread "KonNN" markers left in the package."""
    return sorted(set(re.findall(r"kon\d+", base.folded_blob(out))))


def structure_refused(data: bytes, target=ODT) -> bool:
    try:
        odf.check_structure(data, target)
    except SamefmtError as exc:
        return exc.code == "file_structure"
    return False


def with_part(out: bytes, part: str, old: bytes, new: bytes) -> bytes:
    parts = base.members(out)
    assert old in parts[part], old
    return base.rezip({**parts, part: parts[part].replace(old, new, 1)})


def num_formats(out: bytes) -> list[str]:
    return [v for part in ("content.xml", "styles.xml") for el in base.tree(out, part).iter()
            for k, v in el.attrib.items() if k in NUM_FORMATS]


# --- Formats de numérotation / numbering formats ---------------------------------------------------------------------

@pytest.mark.parametrize("build,ext", [(docs.numbering_odt, ".odt"),
                                       (lambda: docs.numbering_odt(docs.ODT_MIME + "-template"), ".ott"),
                                       (docs.numbering_odp, ".odp"),
                                       (lambda: docs.numbering_odp(docs.ODP_MIME + "-template"), ".otp")])
def test_numbering_formats_keep_placeholders_and_drop_free_words(build, ext: str) -> None:
    run = base.protect(build(), ext)
    formats = num_formats(run.out)
    assert formats and all("%1%" in v for v in formats)  # les « %N% » restent / placeholders stay
    for value in formats:  # parties littérales : mots de numérotation seulement / literal parts: numbering words only
        assert all(taxonomy.fold(w) in odf.NUMBERING_WORDS for w in re.findall(r"[^\W\d_]+", value)), value
    level1 = next(el for el in base.tree(run.out, "content.xml").iter(f"{TEXT}list-level-style-number")
                  if el.get(f"{TEXT}level") == "1")
    assert level1.get(f"{LOEXT}num-list-format") == level1.get(f"{STYLE}num-prefix") + "%1%."  # prefix twin
    assert "marchetti" not in base.folded_blob(run.out) and markers(run.out) == []
    base.assert_no_hidden_value(run, run.out)
    if ext in (".odt", ".ott"):  # numérotation des titres et format sans mot libre gardé tel quel / outline numbering
        assert "Article %1%.%2%.%3%" in formats
        outline = base.tree(run.out, "styles.xml").find(f".//{TEXT}outline-level-style")
        assert outline.get(f"{LOEXT}num-list-format") == " 52 %1%"
    assert any("%1%" in t for t in odf.free_texts(run.out, run.target))  # balayé / swept
    odf.check_structure(run.out, run.target)


def test_numbering_format_drift_is_refused_and_swept() -> None:
    run = base.protect(docs.numbering_odt(), ".odt")
    cleaned = num_formats(run.out)[0].encode()
    drifted = with_part(run.out, "content.xml", b'loext:num-list-format="' + cleaned + b'"',
                        b'loext:num-list-format="Dossier Lucien Marchetti %1%."')
    assert structure_refused(drifted)
    assert sweep.relative(run.job.values, run.protected, odf.free_texts(drifted, ODT))


# --- Attributs, éléments et espaces de noms hors liste / unlisted attributes, elements and namespaces ---------------

def test_foreign_attributes_elements_and_namespaces_are_removed() -> None:
    run = base.protect(docs.foreign_odt(), ".odt")
    assert markers(run.out) == [] and "marchetti" not in base.folded_blob(run.out)
    for part in ("content.xml", "styles.xml"):
        root = base.tree(run.out, part)
        assert set(root.nsmap.values()) <= KEPT_NS
        for el in root.iter():
            assert etree.QName(el).namespace in KEPT_NS
            for name in el.attrib:
                assert etree.QName(name).namespace in KEPT_NS - {NS["loext"]}, name
    # Le paragraphe du bloc étranger, lu par le convertisseur, reste ; le texte du bloc part / the read paragraph stays.
    texts = base.unit_texts(run).values()
    assert "Paragraphe joint au dossier." in texts and "Paragraphe marqué du dossier." in texts
    assert run.removed["unread_text"] >= 1
    assert base.reconversion_gaps(run.out, ".odt", run.protected) == []
    odf.check_structure(run.out, ODT)


@pytest.mark.parametrize("old,new", [
    (b"<text:p>", b'<text:p xmlns:zz="urn:fictif:zz" zz:mail="x">'),  # attribut étranger / foreign attribute
    (b"<text:p>", b'<text:p loext:char-color-theme-index="3">'),  # attribut loext hors liste / unlisted loext
    (b"<text:p>", b'<text:p office:title="x">'),  # attribut office hors liste / unlisted office attribute
    (b"<text:p>", b'<text:p xml:id="Lucien">'),  # identifiant non refait / id not rebuilt
    (b"<text:p>", b'<text:p xml:lang="fr">'),  # attribut xml hors liste / unlisted xml attribute
    (b"<text:p>", b'<text:p xmlns:zz="urn:fictif:Lucien">'),  # déclaration étrangère seule / foreign declaration
    (b"<text:p>", b"<text:bogus/><text:p>"),  # élément OASIS hors liste / unlisted OASIS element
    (b"<text:p>", b"<text:p><text:date>1</text:date>"),  # champ figé ailleurs qu'une page maîtresse ODP
    (b"<text:p>", b'<text:p><draw:frame draw:name="Photo"/>'),  # nom de cadre non générique / non-generic name
    (b"<text:p>", b'<text:p xmlns:x="http://www.w3.org/1999/xlink" x:href="mailto:x@exemple.fr">'),
])
def test_structure_check_refuses_anything_outside_the_keep_lists(old: bytes, new: bytes) -> None:
    run = base.protect(docs.foreign_odt(), ".odt")
    assert not structure_refused(run.out)
    assert structure_refused(with_part(run.out, "content.xml", old, new))


def test_free_texts_return_every_attribute_outside_the_measured_allowlist() -> None:
    run = base.protect(docs.foreign_odt(), ".odt")
    values = run.job.values

    def swept(old: bytes, new: bytes) -> bool:
        data = with_part(run.out, "content.xml", old, new)
        return bool(sweep.relative(values, run.protected, odf.free_texts(data, ODT)))

    assert not swept(b"<text:p>", b"<text:p>")
    # Attribut inconnu d'un espace gardé, police, poids non numérique : balayés / unknown kept-namespace attribute,
    # font name, non-plain weight: swept.
    assert swept(b"<text:p>", b'<text:p text:zz-note="lucien.marchetti@exemple.fr">')
    assert swept(b'fo:font-weight="bold"', b'fo:font-weight="bold" style:font-name="Lucien Marchetti"')
    assert swept(b'fo:font-weight="bold"', b'fo:font-weight="Lucien Marchetti"')
    assert swept(b'style:name="T1"', b'style:name="Lettre_20_Lucien_20_Marchetti"')  # nom encodé / encoded name
    plain = odf.free_texts(run.out, ODT)
    assert "bold" not in plain and "italic" not in plain and "paragraph" not in plain  # liste mesurée / allowlist


# --- Renvois et attributs de dessin / references and drawing attributes ----------------------------------------------

def test_references_follow_the_renamed_targets_or_go() -> None:
    run = base.protect(docs.references_odt(), ".odt")
    assert markers(run.out) == [] and "marchetti" not in base.folded_blob(run.out)
    content, styles = base.tree(run.out, "content.xml"), base.tree(run.out, "styles.xml")
    frames = list(content.iter(f"{DRAW}frame"))
    names = [f.get(f"{DRAW}name") for f in frames]
    assert all(re.fullmatch(r"Cadre\d+", n) for n in names)
    # Copie : renvoi vers le nouveau nom, ou retiré sans cible ; chaînage suivi / copy-of remapped or dropped.
    copies = [f.get(f"{DRAW}copy-of") for f in frames if f.find(f".//{TEXT}p") is not None]
    assert copies.count(names[0]) == 1 and all(c in (None, names[0]) for c in copies)
    assert frames[0].find(f"{DRAW}text-box").get(f"{DRAW}chain-next-name") == names[1]
    table = content.find(f".//{TABLE}table")
    assert table.get(f"{TABLE}name") == "Tableau1" and table.get(f"{TABLE}print-ranges") is None
    # Liste continuée : l'identifiant refait est suivi, un renvoi sans cible part / continued list follows the new id.
    lists = list(content.iter(f"{TEXT}list"))
    xml_id = "{http://www.w3.org/XML/1998/namespace}id"
    assert [li.get(xml_id) for li in lists] == ["id1", "id2", None]
    assert [li.get(f"{TEXT}continue-list") for li in lists] == [None, "id1", None]
    # Équations de forme : noms gardés (« ?f0 ») ; données et moteur de forme retirés / equation names kept.
    assert [e.get(f"{DRAW}name") for e in content.iter(f"{DRAW}equation")] == ["f0", "f1", "f2"]
    shape = content.find(f".//{DRAW}custom-shape")
    assert shape.get(f"{DRAW}data") is None and shape.get(f"{DRAW}engine") is None and shape.get(f"{DRAW}name") is None
    # Ligne de signature : cadre visible / signature line: visible placeholder.
    assert content.find(f".//{LOEXT}signatureline") is None
    assert "[image retirée]" in "".join(content.itertext()) and run.removed["images"] == 1
    # Tabulation de remplissage sans lettre ; condition de style libre retirée / leader without letters; free
    # condition removed.
    assert styles.find(f".//{STYLE}tab-stop").get(f"{STYLE}leader-text") == "."
    assert [m.get(f"{STYLE}condition") for m in styles.iter(f"{STYLE}map")] == ["outline-level()=1"]
    base.assert_no_hidden_value(run, run.out)
    odf.check_structure(run.out, ODT)


def test_encoded_style_name_holding_a_masked_value_is_renamed() -> None:
    run = base.protect(docs.encoded_style_odt(), ".odt")
    assert "marchetti" not in base.folded_blob(run.out)
    styles = base.tree(run.out, "styles.xml")
    renamed = [s.get(f"{STYLE}name") for s in styles.iter(f"{STYLE}style")]
    used = [p.get(f"{TEXT}style-name") for p in base.tree(run.out, "content.xml").iter(f"{TEXT}p")
            if p.get(f"{TEXT}style-name")]
    assert used and set(used) <= set(renamed) and all(re.fullmatch(r"Style\d+", u) for u in used)


# --- Tableau de présentation / presentation table --------------------------------------------------------------------

def test_presentation_table_frame_keeps_its_table_and_drops_the_replacement_image() -> None:
    run = base.protect(docs.table_frame_odp(), ".odp")
    content = base.tree(run.out, "content.xml")
    frame = content.find(f".//{TABLE}table/..")
    assert frame.tag == f"{DRAW}frame"
    assert [etree.QName(c).localname for c in frame] == ["table"]  # image et textes de remplacement partis
    cells = ["".join(c.itertext()) for c in content.iter(f"{TABLE}table-cell")]
    assert cells[:2] == ["Nom", "Téléphone"] and cells[2].startswith("[PERSONNE_") and cells[3].startswith("[TEL_")
    assert not any(t in "".join(content.itertext()) for t in align.PLACEHOLDER_TEXTS)
    assert "images" not in run.removed  # l'aperçu du tableau n'est pas une image du document / preview not counted
    # Calque nommé par l'utilisateur : nom générique, renvoi suivi ; renvoi sans calque retiré / user layer: generic
    # name, reference followed; reference without a layer removed.
    layers = [la.get(f"{DRAW}name") for la in base.tree(run.out, "styles.xml").iter(f"{DRAW}layer")]
    assert layers == ["layout", "Calque1"]
    assert [f.get(f"{DRAW}layer") for f in content.iter(f"{DRAW}frame")] == [None, "Calque1"]
    assert markers(run.out) == [] and "marchetti" not in base.folded_blob(run.out)
    assert base.reconversion_gaps(run.out, ".odp", run.protected) == []
    odf.check_structure(run.out, ODP)


def test_text_frame_keeps_its_text_and_counts_a_dropped_object() -> None:
    page = ('<draw:page draw:name="p1" draw:master-page-name="Default">' + docs._frame("title", "Suivi du dossier")
            + '<draw:frame draw:name="X" svg:width="5cm" svg:height="2cm" svg:x="1cm" svg:y="5cm"><draw:text-box>'
              '<text:p>Note pour M. Lucien Marchetti.</text:p></draw:text-box><draw:object xlink:href="./Object 1"/>'
              '</draw:frame></draw:page>')
    data = docs.package(docs.ODP_MIME, docs.content_xml(page, kind="presentation"),
                        docs.styles_xml(master='<style:master-page style:name="Default"/>'))
    run = base.protect(data, ".odp")
    assert run.removed.get("objects") == 1 and "images" not in run.removed
    assert base.tree(run.out, "content.xml").find(f".//{DRAW}object") is None
    assert any(t.startswith("Note pour M. [PERSONNE_") for t in base.unit_texts(run).values())
    odf.check_structure(run.out, ODP)


# --- Champs vivants / live fields ------------------------------------------------------------------------------------

def test_page_number_footer_never_receives_a_tag_and_stays_live() -> None:
    run = base.protect(docs.pagenum_odt(), ".odt")
    sections = base.sections_of(run.protected)
    assert len(sections) >= 4
    footer_key = next(k for k, v in base.unit_texts(run).items() if k.startswith("styles.xml#"))
    footer = next(u for u in run.units if f"{u.part}#{u.key}" == footer_key)
    reached = [s for s in sections if any(a < s["end"] and s["start"] < b for a, b in footer.anchors)]
    assert len(reached) >= 2  # l'union atteint ce pied de page depuis plusieurs passages / the union reaches it
    for sec in sections:  # chaque passage masqué en entier, l'en-tête et le pied de page compris / every passage
        out, plan = base.finalize(run, {sec["id"]: {"decision": "mask_section", "label": "PASSAGE"}}, sections)
        field = base.tree(out, "styles.xml").find(f".//{STYLE}footer//{TEXT}page-number")
        assert field is not None and field.text == "1" and len(field) == 0, sec["heading"]
        assert base.unit_texts(out, ODT)[footer_key] == "1"
        assert plan.ops[0].tag not in "".join(base.tree(out, "styles.xml").itertext())
        odf.check_structure(out, ODT)


def test_live_fields_keep_their_text_beside_the_tag() -> None:
    run = base.protect(docs.pagenum_odt('Suivi CCAS — page <text:page-number text:select-page="current">1'
                                        '</text:page-number> sur <text:page-count>1</text:page-count>'), ".odt")
    sections = base.sections_of(run.protected)
    sec = next(s for s in sections if (s.get("heading") or "").startswith("En-têtes"))
    out, plan = base.finalize(run, {sec["id"]: {"decision": "mask_section", "label": "PASSAGE"}}, sections)
    tag = plan.ops[0].tag
    footer = base.tree(out, "styles.xml").find(f".//{STYLE}footer/{TEXT}p")
    assert footer.text == tag + " "
    assert [(etree.QName(c).localname, c.text) for c in footer] == [("page-number", "1"), ("page-count", "1")]
    assert "".join(footer.itertext()) == f"{tag} 1 1"
    odf.check_structure(out, ODT)


def test_masked_value_inside_a_live_field_is_refused() -> None:
    data = docs.pagenum_odt('Suivi par <text:page-number text:select-page="current">Lucien Marchetti'
                            '</text:page-number>')
    job = base.job_for(data, ".odt")
    assert "Lucien Marchetti" in job.values  # le convertisseur lit le texte en cache / the converter reads it
    body = worker.protect(data, dump_protect_job(job))
    assert body.meta == {"ok": False, "code": "file_positions"}


# --- Plans de travail : toujours prêts, rien hors des listes / kitchen sinks: still ready, nothing outside -----------

@pytest.mark.parametrize("name,target", [("kitchen_odt", ODT), ("kitchen_odp", ODP), ("letter", ODT),
                                         ("deck", ODP)])
def test_kitchen_sinks_and_documents_stay_within_the_keep_lists(name: str, target) -> None:
    run = base.protected_run(name)
    for part in ("content.xml", "styles.xml"):
        root = base.tree(run.out, part)
        assert set(root.nsmap.values()) <= KEPT_NS
        assert all(etree.QName(n).namespace in KEPT_NS for el in root.iter() for n in el.attrib)
    hay = odf.free_texts(run.out, target)
    assert not sweep.relative(run.job.values, run.protected, hay)
    odf.check_structure(run.out, target)
