"""Export dans le format du document : familles OpenDocument « odf_text » et « odf_slides » (contrat §2.7, §5 G3).

Données fictives (tests/samefmt_odf_docs.py). Chaque test passe par le vrai convertisseur et le vrai moteur ; les
cibles du processus isolé (worker.protect, worker.finalize) sont appelées dans ce processus, sauf deux tests qui
passent par le vrai bac à sable. Same-format export, ODF families: real converter and engine; the sandbox targets
are called in-process, except two tests that go through the real sandbox.
"""

from __future__ import annotations

import base64
import functools
import io
import json
import os
import re
import time
import zipfile
from dataclasses import dataclass

import pytest
from lxml import etree

import samefmt_odf_docs as docs
from gardien import masking, samefmt, taxonomy
from gardien.engine import ENGINE
from gardien.samefmt import align, odf, sweep, worker
from gardien.samefmt.errors import SamefmtError
from gardien.samefmt.text import anchor_key, same_text
from gardien.samefmt.types import (
    FAMILY,
    FinalJob,
    ProtectJob,
    Unit,
    dump_final_job,
    dump_protect_job,
    map_to_json,
    unit_from_json,
)
from gardien.sections import split_sections
from gardien.settings import Settings

ODT = FAMILY[".odt"]
ODP = FAMILY[".odp"]
NS = odf.NS
TEXT, DRAW, TABLE, STYLE, PRES, MANIFEST = (f"{{{NS[p]}}}" for p in ("text", "draw", "table", "style",
                                                                     "presentation", "manifest"))
PARTS = ["mimetype", "content.xml", "styles.xml", "META-INF/manifest.xml"]


# --- Outils / helpers ----------------------------------------------------------------------------------------------

@dataclass
class Run:
    data: bytes
    ext: str
    md: str
    protected: str
    job: ProtectJob
    out: bytes
    units: list[Unit]
    removed: dict
    meta: dict

    @property
    def target(self):
        return self.job.target


@functools.lru_cache(maxsize=32)
def _convert(data: bytes, ext: str) -> tuple[str, str, tuple]:
    conv = ENGINE.convert(data, "document" + ext)
    anon = ENGINE.anonymize(conv.markdown, Settings())
    return conv.markdown, anon.text, tuple((s["start"], s["end"], s["tag"]) for s in anon.spans)


def job_for(data: bytes, ext: str, lang: str = "fr") -> ProtectJob:
    md, protected, spans = _convert(data, ext)
    return ProtectJob(FAMILY[ext], ext, lang, md, protected, list(spans), [md[s:e] for s, e, _t in spans], None)


def protect(data: bytes, ext: str, lang: str = "fr") -> Run:
    """Cible protect du processus isolé, appelée ici ; un refus lève SamefmtError / the protect target, in-process."""
    job = job_for(data, ext, lang)
    body = worker.protect(data, dump_protect_job(job))
    if not body.meta.get("ok"):
        raise SamefmtError(body.meta["code"])
    return Run(data, ext, job.source_md, job.protected_md, job, base64.b64decode(body.text),
               [unit_from_json(u) for u in body.meta["units"]], body.meta["removed"], body.meta["meta"])


@functools.lru_cache(maxsize=16)
def protected_run(name: str) -> Run:
    builders = {"kitchen_odt": (lambda: docs.kitchen_odt()[0], ".odt"),
                "kitchen_odp": (lambda: docs.kitchen_odp()[0], ".odp"),
                "letter": (docs.letter_odt, ".odt"), "deck": (docs.deck_odp, ".odp")}
    build, ext = builders[name]
    return protect(build(), ext)


def members(out: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(out)) as z:
        return {i.filename: z.read(i) for i in z.infolist()}


def tree(out: bytes, part: str) -> etree._Element:
    return etree.fromstring(members(out)[part])


def nodes_and_attrs(out: bytes) -> tuple[list[str], list[str]]:
    """Tous les textes et toutes les valeurs d'attribut des parties XML / every text and attribute value."""
    texts: list[str] = []
    attrs: list[str] = []
    for name, blob in members(out).items():
        if name == "mimetype":
            continue
        for el in etree.fromstring(blob).iter():
            texts.extend(t for t in (el.text, el.tail) if t)
            attrs.extend(el.attrib.values())
    return texts, attrs


def folded_blob(out: bytes) -> str:
    """Noms et octets de toutes les entrées, repliés / names and bytes of every member, folded."""
    return taxonomy.fold("\n".join(f"{n}\n{b.decode('utf-8', 'replace')}" for n, b in members(out).items()))


def marker_rx(key: str) -> re.Pattern[str]:
    # « Kod12 » ne doit pas trouver « Kod12b » ; « BaseKod28 » (rubis collé) compte / no prefix match.
    return re.compile(r"(?<![0-9])" + re.escape(taxonomy.fold(key)) + r"(?![0-9a-z])")


def unit_texts(run_or_out, target=None) -> dict[str, str]:
    out, target = (run_or_out.out, run_or_out.target) if isinstance(run_or_out, Run) else (run_or_out, target)
    return {f"{p}#{k}": t for p, k, t in odf.read_units(out, target, {})}


def hidden_values(run: Run) -> list[str]:
    """Valeurs masquées que protected_md ne montre jamais en clair (≥ 3 lettres ou chiffres) / hidden values."""
    values = list(dict.fromkeys(run.md[s:e] for s, e, _t in run.job.spans))
    return [values[i] for i in sweep.relative(values, run.protected, values)]


def assert_no_hidden_value(run: Run, out: bytes) -> None:
    texts, attrs = nodes_and_attrs(out)
    hay = [*texts, *attrs, *(b.decode("utf-8", "replace") for b in members(out).values())]
    values = hidden_values(run)
    assert values, "le document doit masquer quelque chose / the fixture must mask something"
    leaked = sweep.relative(values, run.protected, hay)
    assert not leaked, f"{len(leaked)} valeur(s) masquée(s) visibles / masked values visible"


def reconversion_gaps(out: bytes, ext: str, protected_md: str) -> list[str]:
    """Lignes du Markdown relu (ENGINE.convert) qui ne figurent pas dans protected_md / reconverted lines that do not
    occur in protected_md (placeholders and the converter's own headings aside)."""
    md2 = ENGINE.convert(out, "document" + ext).markdown
    key = anchor_key(protected_md)
    gaps: list[str] = []
    for line in md2.splitlines():
        line = re.sub(r"^## Diapositive \d+( \(masquée\))?( : )?", "", line)
        if not line.strip() or any(p in line for p in align.PLACEHOLDER_TEXTS):
            continue
        if line.strip() in ("### Notes", "## En-têtes et pieds de page"):
            continue
        k = anchor_key(line)
        if k and k not in key:
            gaps.append(line)
    return gaps


def check_package(out: bytes, mime: str) -> None:
    with zipfile.ZipFile(io.BytesIO(out)) as z:
        infos = z.infolist()
        assert [i.filename for i in infos] == PARTS
        assert infos[0].compress_type == zipfile.ZIP_STORED and not infos[0].extra
        assert z.read("mimetype") == mime.encode()
        assert all(i.date_time == (1980, 1, 1, 0, 0, 0) for i in infos)
        manifest = etree.fromstring(z.read("META-INF/manifest.xml"))
    entries = {e.get(MANIFEST + "full-path"): e.get(MANIFEST + "media-type")
               for e in manifest.iter(MANIFEST + "file-entry")}
    assert entries == {"/": mime, "content.xml": "text/xml", "styles.xml": "text/xml"}


def sections_of(protected: str) -> list[dict]:
    return [dict(s.to_dict(), findings=[]) for s in split_sections(protected)]


def excerpt_decision(protected: str, sections: list[dict], excerpt: str, category: str = "SOCIAL") -> dict:
    found = masking.TextIndex(protected).spans(excerpt)
    assert found, excerpt
    start, end = found[0]
    sec = next(s for s in sections if s["start"] <= start < s["end"])
    return {sec["id"]: {"decision": "mask_excerpts",
                        "excerpts": [{"category": category, "text": excerpt, "start": start, "end": end}]}}


def finalize(run: Run, decisions: dict, sections: list[dict]) -> tuple[bytes, masking.FinalPlan]:
    """Cible finalize du processus isolé, appelée ici / the finalize target, in-process."""
    plan = masking.final_plan(run.protected, sections, decisions)
    excerpts = [e["text"] for d in decisions.values() if d["decision"] == "mask_excerpts" for e in d["excerpts"]]
    job = FinalJob(run.target, run.units, run.meta, run.protected, plan.text,
                   [(o.start, o.end, o.tag, o.kind) for o in plan.ops], excerpts)
    body = worker.finalize(run.out, dump_final_job(job))
    if not body.meta.get("ok"):
        raise SamefmtError(body.meta["code"])
    return base64.b64decode(body.text), plan


def refusal(data: bytes | None, target, *, lang: str = "fr", md: str = "", protected: str = "",
            spans: list | None = None) -> str:
    job = ProtectJob(target, "." + target.ext, lang, md, protected, spans or [], [], None)
    with pytest.raises(SamefmtError) as err:
        odf.protect(data, job)
    body = worker.protect(data, dump_protect_job(job))  # même code par la cible du processus isolé / same code
    assert body.meta == {"ok": False, "code": err.value.code}
    return err.value.code


# --- Plans de travail : chaque recoin / kitchen sinks: every corner -------------------------------------------------

@pytest.mark.parametrize("name,minimum", [("kitchen_odt", 53), ("kitchen_odp", 25)])
def test_kitchen_sink_unread_markers_gone_read_markers_only_in_units(name: str, minimum: int) -> None:
    surfaces = (docs.kitchen_odt if name == "kitchen_odt" else docs.kitchen_odp)()[1]
    assert len(surfaces) >= minimum
    run = protected_run(name)
    md = taxonomy.fold(run.md)
    drift = [k for k, (_w, read) in surfaces.items() if bool(marker_rx(k).search(md)) != read]
    assert not drift, f"le convertisseur lit autrement / the converter reads differently: {drift}"
    blob = folded_blob(run.out)
    texts, attrs = nodes_and_attrs(run.out)
    folded_attrs = [taxonomy.fold(a) for a in attrs]
    units = "\n".join(taxonomy.fold(t) for t in unit_texts(run).values())
    left = [k for k, (_w, read) in surfaces.items() if not read and marker_rx(k).search(blob)]
    assert not left, f"marqueurs jamais lus restés / unread markers left: {left}"
    assert all(not marker_rx(k).search(a) for k in surfaces for a in folded_attrs)
    for key, (_where, read) in surfaces.items():
        rx = marker_rx(key)
        if read and any(rx.search(taxonomy.fold(t)) for t in texts):
            assert rx.search(units), f"{key} hors d'une unité / outside a unit"
    shown = [k for k, (_w, read) in surfaces.items() if read and marker_rx(k).search(units)]
    assert len(shown) >= minimum // 3  # le texte lu reste en place / read text stays in place
    assert_no_hidden_value(run, run.out)


def test_kitchen_odt_package_rebuilt_from_keep_list() -> None:
    run = protected_run("kitchen_odt")
    check_package(run.out, docs.ODT_MIME)
    assert {"comments", "revisions", "hidden", "links", "fields", "macros", "images", "charts", "formulas",
            "properties"} <= set(run.removed)
    assert run.removed["hidden"] >= 5 and run.removed["revisions"] == 2 and run.removed["properties"] == 1
    content, styles = tree(run.out, "content.xml"), tree(run.out, "styles.xml")
    gone = ("annotation", "tracked-changes", "bookmark", "reference-mark", "alphabetical-index-mark", "toc-mark",
            "user-field-decls", "variable-decls", "sequence-decls", "author-name", "user-field-get",
            "conditional-text", "database-display", "drop-down", "placeholder", "execute-macro", "script", "a",
            "hidden-text", "hidden-paragraph", "section-source", "table-of-content", "index-body", "number", "meta")
    for root in (content, styles):
        names = {etree.QName(el).localname for el in root.iter() if isinstance(el.tag, str)}
        assert not names & {"forms", "scripts", "event-listeners", "image", "object", "title", "desc",
                            "background-image", "fill-image", "font-face-src", "binary-data"}
        assert not {etree.QName(el).localname for el in root.iter(TEXT + "*")} & set(gone)
        assert not any(etree.QName(k).namespace in (NS["xlink"], NS["xhtml"], NS["officeooo"])
                       for el in root.iter() for k in el.attrib)
    # Champs vivants gardés : numéro et nombre de pages / live fields kept: page number and count.
    footer = styles.find(f".//{STYLE}footer")
    assert footer.find(f".//{TEXT}page-number") is not None and footer.find(f".//{TEXT}page-count") is not None
    # Noms génériques, citation renumérotée, puce image devenue puce / generic names, renumbered citation.
    assert all(re.fullmatch(r"Cadre\d+", f.get(DRAW + "name")) for f in content.iter(DRAW + "frame"))
    assert [t.get(TABLE + "name") for t in content.iter(TABLE + "table")] == ["Tableau1"]
    assert all(re.fullmatch(r"Section\d+", s.get(TEXT + "name")) for s in content.iter(TEXT + "section"))
    assert [c.text for c in content.iter(TEXT + "note-citation")] == ["1"]
    assert styles.find(f".//{TEXT}list-level-style-image") is None
    assert styles.find(f".//{TEXT}list-level-style-bullet") is not None
    # Style au nom d'une personne : renommé, renvois suivis / style named after a person: renamed, refs followed.
    assert "marchetti" not in folded_blob(run.out)
    defined = {s.get(STYLE + "name") for s in styles.iter(STYLE + "style")}
    used = {p.get(TEXT + "style-name") for p in content.iter(TEXT + "p") if p.get(TEXT + "style-name")}
    assert used - {"HidP"} <= defined | {s.get(STYLE + "name") for s in content.iter(STYLE + "style")}
    # Objets : cadre de texte visible à la même taille / objects: visible text box, same size.
    placeholders = [p.text for p in content.iter(TEXT + "p") if p.text in align.PLACEHOLDER_TEXTS]
    assert "[image retirée]" in placeholders and "[graphique retiré]" in placeholders
    odf.check_structure(run.out, ODT)


def test_kitchen_odp_slides_masters_and_hidden_pages() -> None:
    run = protected_run("kitchen_odp")
    check_package(run.out, docs.ODP_MIME)
    content, styles = tree(run.out, "content.xml"), tree(run.out, "styles.xml")
    pages = list(content.iter(DRAW + "page"))
    assert [p.get(DRAW + "name") for p in pages] == ["page1"]  # diapositive cachée retirée / hidden slide removed
    assert run.removed["hidden"] == 1 and run.removed["charts"] == 1 and run.removed["comments"] == 1
    assert content.find(f".//{PRES}settings") is None
    assert not [el for el in content.iter() if etree.QName(el).namespace == NS["anim"]]
    # Pages maîtresses vidées, champs de numéro et de date gardés / masters emptied, number and date fields kept.
    master = styles.find(f".//{STYLE}master-page")
    leftover = [t for el in master.iter() for t in (el.text, el.tail)
                if t and t.strip() and t not in align.PLACEHOLDER_TEXTS]
    assert leftover == []
    assert "[image retirée]" in "".join(master.itertext())  # le logo devient un cadre visible / logo placeholder
    assert master.find(f".//{TEXT}page-number") is not None
    assert master.find(f".//{PRES}date-time") is not None
    # Notes gardées et masquées, déclarations lues gardées / notes kept and masked, read declarations kept.
    texts = unit_texts(run)
    assert any("Kop03" in t and "[PERSONNE_" in t for t in texts.values())
    assert any("Kop70" in t for t in texts.values()) and any("Kop07" in t for t in texts.values())
    fixed = content.find(f".//{PRES}date-time-decl")
    assert fixed is not None and not (fixed.text or "").strip()
    odf.check_structure(run.out, ODP)


# --- Documents réalistes / realistic documents ----------------------------------------------------------------------

def test_letter_masks_like_protected_md_and_keeps_formatting() -> None:
    run = protected_run("letter")
    check_package(run.out, docs.ODT_MIME)
    assert_no_hidden_value(run, run.out)
    blob = folded_blob(run.out)
    for word in ("paul riviere", "lilas", "verifier l'iban", "signature.png", "garnier"):
        assert word not in blob, word
    texts = unit_texts(run)
    assert len(texts) == len(run.units) >= 20
    for u in run.units:  # égalité d'ancrage / anchor equality
        a0s, a0e = u.anchors[0]
        assert same_text(texts[f"{u.part}#{u.key}"], run.protected[a0s:a0e])
    content = tree(run.out, "content.xml")
    # Nom coupé par la mise en forme : masqué en entier, styles des morceaux gardés / name split by formatting.
    recipient = next(p for p in content.iter(TEXT + "p") if p.text and p.text.startswith("M. "))
    spans = recipient.findall(TEXT + "span")
    assert [s.get(TEXT + "style-name") for s in spans] == ["T1", "T2"]
    shown = "".join(recipient.itertext())
    assert "Lu" not in shown and "cien" not in shown and "[PERSONNE_" in shown
    assert recipient.find(TEXT + "line-break") is not None
    # La ponctuation qui suit un appel de note reste (jamais une unité) / punctuation after a note call stays.
    note = content.find(f".//{TEXT}note")
    assert note.tail == "." and note.find(f"{TEXT}note-citation").text == "1"
    # Champ de date figé, numéros de page vivants / date field frozen, page numbers live.
    assert content.find(f".//{TEXT}date") is None and "12 mars 2026" in "".join(content.itertext())
    styles = tree(run.out, "styles.xml")
    assert styles.find(f".//{STYLE}footer//{TEXT}page-number") is not None
    header = "".join(styles.find(f".//{STYLE}header").itertext())
    assert "[PERSONNE_" in header and "[TEL_" in header and "Mairie de Valbonne-sur-Lys" in header
    # Signatures répétées (unité ambiguë) masquées toutes / repeated signatures (ambiguous unit) all masked.
    assert any(len(u.anchors) > 1 for u in run.units)
    assert [t for t in texts.values() if "Garnier" in t] == []
    assert run.removed == {"revisions": 1, "comments": 1, "images": 1, "links": 1, "fields": 2, "properties": 1}
    assert reconversion_gaps(run.out, ".odt", run.protected) == []


def test_deck_masks_slides_notes_and_removes_hidden_slide() -> None:
    run = protected_run("deck")
    check_package(run.out, docs.ODP_MIME)
    assert_no_hidden_value(run, run.out)
    blob = folded_blob(run.out)
    assert "paul riviere" not in blob and "document interne" not in blob and "marchetti" not in blob
    content = tree(run.out, "content.xml")
    assert len(list(content.iter(DRAW + "page"))) == 2
    notes = ["".join(n.itertext()) for n in content.iter(PRES + "notes")]
    assert len(notes) == 2 and all("[PERSONNE_" in n for n in notes) and "[TEL_" in notes[1]
    cells = ["".join(c.itertext()) for c in content.iter(TABLE + "table-cell")]
    assert cells[:2] == ["Nom", "Montant"] and cells[2].startswith("[PERSONNE_") and cells[3] == "450 €"
    assert "[image retirée]" in "".join(content.itertext())
    assert reconversion_gaps(run.out, ".odp", run.protected) == []


def test_templates_become_documents() -> None:
    for build, ext, mime in ((docs.template_ott, ".ott", docs.ODT_MIME), (docs.template_otp, ".otp", docs.ODP_MIME)):
        run = protect(build(), ext)
        assert FAMILY[ext].ext in ("odt", "odp")
        check_package(run.out, mime)
        assert "[PERSONNE_" in "".join(unit_texts(run).values())


def test_placeholders_follow_the_settings_language() -> None:
    run = protect(docs.letter_odt(), ".odt", lang="en")
    assert "[image removed]" in "".join(tree(run.out, "content.xml").itertext())
    assert "[image retirée]" not in "".join(tree(run.out, "content.xml").itertext())


def test_chained_frames_and_header_logo() -> None:
    body = ('<text:p>Encadré :<draw:frame draw:name="Premier Fournier" svg:width="5cm" svg:height="2cm" '
            'text:anchor-type="paragraph"><draw:text-box draw:chain-next-name="Second Fournier"><text:p>Dossier suivi '
            'par Mme Hélène Garnier, 04 65 71 33 90.</text:p></draw:text-box></draw:frame><draw:frame '
            'draw:name="Second Fournier" svg:width="5cm" svg:height="2cm" text:anchor-type="paragraph">'
            '<draw:text-box/></draw:frame></text:p>')
    master = ('<style:master-page style:name="Standard"><style:header><text:p>Mairie<draw:frame draw:name="Logo" '
              'svg:width="2cm" svg:height="1cm" text:anchor-type="as-char"><draw:image xlink:href="Pictures/l.png"/>'
              '</draw:frame> de Valbonne-sur-Lys</text:p></style:header></style:master-page>')
    data = docs.package(docs.ODT_MIME, docs.content_xml(body), docs.styles_xml(master=master),
                        extra={"Pictures/l.png": b"\x89PNG fictive"})
    run = protect(data, ".odt")
    content, styles = tree(run.out, "content.xml"), tree(run.out, "styles.xml")
    frames = list(content.iter(DRAW + "frame"))
    assert [f.get(DRAW + "name") for f in frames] == ["Cadre1", "Cadre2"]
    assert frames[0].find(DRAW + "text-box").get(DRAW + "chain-next-name") == "Cadre2"
    assert "fournier" not in folded_blob(run.out)
    header = styles.find(f".//{STYLE}header/{TEXT}p")
    assert header.text == "Mairie" and header.find(f".//{TEXT}p").text == "[image retirée]"
    assert header.find(DRAW + "frame").tail == " de Valbonne-sur-Lys"
    assert run.removed["images"] == 1
    odf.check_structure(run.out, ODT)


def test_output_is_deterministic_and_map_holds_no_text() -> None:
    first = protect(docs.letter_odt(), ".odt")
    again = protect(docs.letter_odt(), ".odt")
    assert first.out == again.out
    raw = json.dumps(map_to_json(ODT, first.units, first.meta, len(first.protected)), ensure_ascii=False)
    folded = taxonomy.fold(raw)
    for value in {first.md[s:e] for s, e, _t in first.job.spans}:
        assert taxonomy.fold(value) not in folded
    for text in unit_texts(first).values():
        if len(text.strip()) >= 4:
            assert taxonomy.fold(text.strip()) not in folded


def test_reopen_parse_and_reconvert_kitchen_sinks() -> None:
    for name, ext in (("kitchen_odt", ".odt"), ("kitchen_odp", ".odp")):
        run = protected_run(name)
        for part, blob in members(run.out).items():
            if part != "mimetype":
                etree.fromstring(blob)  # XML bien formé / well-formed XML
        assert reconversion_gaps(run.out, ext, run.protected) == []


# --- Version finale / final version ---------------------------------------------------------------------------------

def test_final_excerpt_across_runs_keeps_run_formatting() -> None:
    run = protected_run("letter")
    sections = sections_of(run.protected)
    out, plan = finalize(run, excerpt_decision(run.protected, sections, "porte sur une demande"), sections)
    tag = plan.ops[0].tag
    para = next(p for p in tree(out, "content.xml").iter(TEXT + "p") if p.text == "Votre dossier ")
    span = para.find(TEXT + "span")
    assert span.get(TEXT + "style-name") == "T1" and span.text == tag and span.tail == " d’allocation logement."
    assert "porte sur une" not in "".join(tree(out, "content.xml").itertext())
    odf.check_structure(out, ODT)
    assert reconversion_gaps(out, ".odt", plan.text) == []


def test_final_excerpt_across_two_paragraphs() -> None:
    run = protected_run("letter")
    sections = sections_of(run.protected)
    out, plan = finalize(run, excerpt_decision(run.protected, sections, "Monsieur, Votre dossier"), sections)
    tag = plan.ops[0].tag
    before, after = unit_texts(run), unit_texts(out, ODT)
    changed = {k: (before[k], after[k]) for k in before if before[k] != after[k]}
    rest = " porte sur une demande d’allocation logement."
    assert list(changed.values()) == [("Monsieur,", tag), ("Votre dossier" + rest, rest)]


def test_final_mask_section_on_table_gives_one_tag_per_cell() -> None:
    run = protected_run("letter")
    sections = sections_of(run.protected)
    table_at = run.protected.index("| Nom |")
    sec = next(s for s in sections if s["start"] <= table_at < s["end"])
    out, plan = finalize(run, {sec["id"]: {"decision": "mask_section", "label": "PASSAGE"}}, sections)
    tag = plan.ops[0].tag
    content = tree(out, "content.xml")
    rows = list(content.iter(TABLE + "table-row"))
    assert len(rows) == 3 and all(len(r.findall(TABLE + "table-cell")) == 3 for r in rows)
    cells = ["".join(c.itertext()) for c in content.iter(TABLE + "table-cell")]
    assert cells == [tag] * 8 + ["—"]  # un tiret seul ne porte rien : gardé / a lone dash holds nothing: kept
    assert_section_rule(run, out, sec, tag, plan.text)
    assert tag in plan.text


LIVE_DIGITS = re.compile(r"(?: \d+)+")  # champs vivants gardés après la balise / live fields kept after the tag


def assert_section_rule(run: Run, out: bytes, sec: dict, tag: str, final_md: str) -> None:
    """Règle d'union d'un passage masqué : toute unité dont l'ancrage principal touche le passage devient la balise
    (suivie du texte de ses champs vivants, numéro et nombre de pages) ; une unité touchée par un ancrage de rechange
    seulement la devient aussi, sauf si final_md montre encore son texte en clair ; les autres ne changent pas / union
    rule: a unit whose primary anchor touches the passage becomes the tag; one touched only through an alternate
    anchor too, unless final_md still shows its text; the others do not change."""
    from gardien.samefmt.text import anchor_key

    before, after = unit_texts(run), unit_texts(out, run.target)
    final_key = anchor_key(final_md)
    assert list(after) == list(before)
    for u in run.units:
        key = f"{u.part}#{u.key}"
        primary = u.anchors[0][0] < sec["end"] and sec["start"] < u.anchors[0][1]
        touched = any(a < sec["end"] and sec["start"] < b for a, b in u.anchors)
        shown = re.search(r"(?<!\w)" + re.escape(anchor_key(before[key])) + r"(?!\w)", final_key) is not None
        if touched and not primary and shown:
            assert after[key] == before[key], key  # rechange seulement, encore montré / alternate only, still shown
        elif touched and after[key] != tag:
            assert after[key].startswith(tag) and LIVE_DIGITS.fullmatch(after[key][len(tag):]), key
        else:
            assert after[key] == (tag if touched else before[key]), key


def test_final_mask_section_on_headers_and_footers_passage() -> None:
    run = protected_run("letter")
    sections = sections_of(run.protected)
    sec = next(s for s in sections if (s.get("heading") or "").startswith("En-têtes"))
    out, plan = finalize(run, {sec["id"]: {"decision": "mask_section", "label": "PASSAGE"}}, sections)
    tag = plan.ops[0].tag
    assert_section_rule(run, out, sec, tag, plan.text)
    before, after = unit_texts(run), unit_texts(out, ODT)
    # Le pied de page garde ses champs vivants « page 1 sur 1 » : la balise les précède / the footer keeps its live
    # fields, the tag comes before them.
    assert [v for k, v in after.items() if k.startswith("styles.xml#")] == [tag, tag, f"{tag} 1 1"]
    assert sum(1 for k, v in after.items() if k.startswith("content.xml#") and v == before[k]) >= 15
    styles = tree(out, "styles.xml")  # le numéro de page reste un champ, sans balise / the page number stays a field
    for live in ("page-number", "page-count"):
        field = styles.find(f".//{STYLE}footer//{TEXT}{live}")
        assert field is not None and field.text == "1"
    odf.check_structure(out, ODT)


def test_final_slide_passage_ignores_the_converter_heading() -> None:
    run = protected_run("deck")
    sections = sections_of(run.protected)
    sec = next(s for s in sections if "Diapositive 2" in (s.get("heading") or ""))
    out, plan = finalize(run, {sec["id"]: {"decision": "mask_section", "label": "PASSAGE"}}, sections)
    tag = plan.ops[0].tag
    assert_section_rule(run, out, sec, tag, plan.text)
    after = unit_texts(out, ODP)
    touched = [u for u in run.units if any(a < sec["end"] and sec["start"] < b for a, b in u.anchors)]
    assert len(touched) >= 4
    tags = {m.group(0) for t in after.values() for m in masking.TAG_RE.finditer(t)}
    allowed = {m.group(0) for m in masking.TAG_RE.finditer(plan.text + run.protected)}
    assert tags <= allowed
    odf.check_structure(out, ODP)


def test_final_without_decision_edits_nothing() -> None:
    run = protected_run("kitchen_odt")
    sections = sections_of(run.protected)
    out, _plan = finalize(run, {}, sections)
    assert out == run.out


# --- Refus / fail-closed -------------------------------------------------------------------------------------------

@pytest.mark.parametrize("builder,code", [
    (docs.xxe_odt, "file_unreadable"), (docs.bomb_odt, "file_unreadable"), (docs.deep_odt, "file_unreadable"),
    (docs.encrypted_odt, "file_unreadable"), (lambda: docs.CFB, "file_unreadable"),
    (lambda: b"pas un zip", "file_unreadable"), (docs.presentation_as_odt, "file_kind_mismatch"),
    (docs.spreadsheet_as_odt, "file_kind_mismatch"), (docs.docx_bytes, "file_kind_mismatch"),
])
def test_hostile_or_mismatched_text_documents_are_refused(builder, code: str) -> None:
    assert refusal(builder(), ODT) == code


def test_kind_is_checked_against_the_family() -> None:
    assert refusal(docs.letter_odt(), ODP) == "file_kind_mismatch"
    assert refusal(docs.deck_odp(), ODT) == "file_kind_mismatch"
    assert refusal(None, ODT) == "file_unreadable"


def test_span_without_tag_is_refused() -> None:
    job = job_for(docs.letter_odt(), ".odt")
    spans = [(s, e, "None" if i == 0 else t) for i, (s, e, t) in enumerate(job.spans)]
    assert refusal(docs.letter_odt(), ODT, md=job.source_md, protected=job.protected_md, spans=spans) == \
        "file_positions"


def test_finalize_refuses_a_drifted_map_or_file() -> None:
    run = protected_run("letter")
    sections = sections_of(run.protected)
    decisions = excerpt_decision(run.protected, sections, "porte sur une demande")
    plan = masking.final_plan(run.protected, sections, decisions)
    ops = [(o.start, o.end, o.tag, o.kind) for o in plan.ops]

    def code(data: bytes, units: list[Unit]) -> str:
        job = FinalJob(run.target, units, run.meta, run.protected, plan.text, ops, ["porte sur une demande"])
        body = worker.finalize(data, dump_final_job(job))
        return body.meta.get("code", "ok")

    assert code(run.out, run.units) == "ok"
    assert code(run.out, run.units[:-1]) == "file_unchecked_text"  # unité en moins / one unit missing
    shifted = [Unit(u.part, u.key, ((u.anchors[0][0] + 1, u.anchors[0][1] + 1),)) for u in run.units]
    assert code(run.out, shifted) == "file_unchecked_text"
    parts = members(run.out)
    parts["content.xml"] = parts["content.xml"].replace(b"Votre dossier ", b"Notre dossier ")
    assert code(rezip(parts), run.units) == "file_unchecked_text"


def rezip(parts: dict[str, bytes], *, order: list[str] | None = None, stored: bool = True) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name in order or list(parts):
            kind = zipfile.ZIP_STORED if name == "mimetype" and stored else zipfile.ZIP_DEFLATED
            z.writestr(zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0)), parts[name], compress_type=kind)
    return buf.getvalue()


def test_structure_check_refuses_damaged_outputs() -> None:
    run = protected_run("kitchen_odt")
    parts = members(run.out)
    odf.check_structure(run.out, ODT)

    def refused(data: bytes) -> bool:
        try:
            odf.check_structure(data, ODT)
        except SamefmtError as exc:
            return exc.code == "file_structure"
        return False

    assert refused(rezip(parts, stored=False))  # mimetype compressé / compressed mimetype
    assert refused(rezip(parts, order=["content.xml", "mimetype", "styles.xml", "META-INF/manifest.xml"]))
    assert refused(rezip({**parts, "meta.xml": b"<office:document-meta/>"}))
    assert refused(rezip({**parts, "mimetype": docs.ODT_MIME.encode() + b"-template"}))
    manifest = parts["META-INF/manifest.xml"].replace(b'manifest:full-path="styles.xml"', b'manifest:full-path="x.xml"')
    assert refused(rezip({**parts, "META-INF/manifest.xml": manifest}))
    stray = parts["styles.xml"].replace(b"<office:styles>", b"<office:styles><text:p>Lucien</text:p>", 1)
    assert refused(rezip({**parts, "styles.xml": stray}))
    note = parts["content.xml"].replace(b"</office:text>", b"<office:annotation><text:p>x</text:p>"
                                        b"</office:annotation></office:text>")
    assert refused(rezip({**parts, "content.xml": note}))
    link = parts["content.xml"].replace(b"<text:p>", b'<text:p xlink:href="https://exemple.fr/">', 1)
    assert refused(rezip({**parts, "content.xml": link}))
    assert not refused(rezip(parts))  # le même paquet, rezippé, reste accepté / the same package stays accepted


def test_relative_sweep_refuses_a_value_left_in_a_free_text() -> None:
    run = protected_run("letter")
    parts = members(run.out)
    # Un nom masqué glissé dans un nom de style : free_texts le rend, le balayage le voit / swept as free text.
    styles = parts["styles.xml"].replace(b'style:name="Standard"', b'style:name="Standard" '
                                         b'style:display-name="Courrier Lucien Marchetti"', 1)
    data = rezip({**parts, "styles.xml": styles})
    hay = odf.free_texts(data, ODT)
    assert sweep.relative(run.job.values, run.protected, hay)


# --- Bac à sable réel, et durée / real sandbox, and timing -----------------------------------------------------------

def test_real_sandbox_protect_and_finalize_letter() -> None:
    data = docs.letter_odt()
    conv = ENGINE.convert(data, "document.odt")
    anon = ENGINE.anonymize(conv.markdown, Settings())
    outcome = samefmt.protect(data, ".odt", converted=conv, anonymized=anon, protected_md=anon.text, lang="fr")
    assert outcome.state == "ready", outcome.code
    assert outcome.file.target == ODT and outcome.file.removed["properties"] == 1
    assert outcome.file.checks["units"] == len(outcome.file.map["units"])
    sections = sections_of(anon.text)
    decisions = excerpt_decision(anon.text, sections, "porte sur une demande")
    plan = masking.final_plan(anon.text, sections, decisions)
    final = samefmt.finalize(outcome.file.data, outcome.file.map, protected_md=anon.text, final_md=plan.text,
                             ops=[(o.start, o.end, o.tag, o.kind) for o in plan.ops],
                             excerpts=["porte sur une demande"])
    assert plan.ops[0].tag in "".join(tree(final, "content.xml").itertext())
    check_package(final, docs.ODT_MIME)


def test_real_sandbox_protect_deck() -> None:
    data = docs.deck_odp()
    conv = ENGINE.convert(data, "document.odp")
    anon = ENGINE.anonymize(conv.markdown, Settings())
    outcome = samefmt.protect(data, ".otp", converted=conv, anonymized=anon, protected_md=anon.text, lang="en")
    assert outcome.state == "ready", outcome.code
    assert outcome.file.target.ext == "odp" and "hidden" in outcome.file.removed


def test_two_thousand_paragraphs_stay_fast() -> None:
    data = docs.big_odt(2000)
    job = job_for(data, ".odt")
    t0 = time.perf_counter()
    body = worker.protect(data, dump_protect_job(job))
    assert body.meta.get("ok"), body.meta
    assert time.perf_counter() - t0 < 8.0


@pytest.mark.slow
@pytest.mark.skipif(not os.environ.get("GARDIEN_SLOW_TESTS"), reason="lent : GARDIEN_SLOW_TESTS=1 / slow")
def test_twenty_thousand_paragraphs_under_fifteen_seconds() -> None:
    data = docs.big_odt(20000)
    job = job_for(data, ".odt")
    t0 = time.perf_counter()
    body = worker.protect(data, dump_protect_job(job))
    assert body.meta.get("ok"), body.meta
    assert time.perf_counter() - t0 < 15.0
