"""Noyau de l'export dans le format du document / same-format export core (contract §2.2, §5 G4).

Normalisation (text), table des cibles, report des opérations (plan), balayages (sweep), protocole du processus isolé
avec une famille factice (worker, en ligne), carte d'ancrage. Aucun vrai fichier Office ici : les familles ont leurs
propres tests. Normalisation, target table, plan, sweeps, worker protocol with a fake family (in process), anchor map.
"""

from __future__ import annotations

import base64
import json
import sys
import types as pytypes

import pytest

from gardien import masking
from gardien.samefmt import errors, plan, sweep, text, worker
from gardien.samefmt import types as T
from gardien.samefmt.errors import SamefmtError

NNBSP = chr(0x202F)
SHY = chr(0x00AD)
ZWSP = chr(0x200B)


# --- text ---------------------------------------------------------------------------------------------------------

def test_strip_md_removes_marks_and_escapes_never_inside_a_tag() -> None:
    assert text.strip_md("**Jean** *Dupont* `code` ~~x~~") == "Jean Dupont code x"
    assert text.strip_md("## Titre\n> cité\n| a | b |") == "Titre\ncité\n a  b "
    assert text.strip_md(r"a\_b \*c\* 1\. [PERSONNE_1]") == "a_b c 1. [PERSONNE_1]"
    assert text.strip_md("06 98 **76 54 32") == "06 98 76 54 32"
    assert text.strip_md("&lt;img src") == "<img src"
    assert text.strip_md("#1 en tête") == "#1 en tête"  # pas un titre / not a heading


def test_norm_map_folds_drops_invisible_and_collapses_spaces() -> None:
    s = f"  Élise{SHY}Du{ZWSP}pont \n\t **née**  "
    norm, origin = text.norm_map(s)
    assert norm == "elisedupont nee"
    assert len(origin) == len(norm)
    assert s[origin[0]] == "É" and s[origin[-1]] == "e"
    assert text.norm_map("") == ("", [])


def test_anchor_key_absorbs_letters_glued_to_a_tag() -> None:
    md = "**[PERSONNE_1]***cien [PERSONNE_2]*"
    assert text.anchor_key(md) == "[personne_1] [personne_2]"
    assert text.same_text("[PERSONNE_1] [PERSONNE_2]", md)
    assert text.same_text("M. [PERSONNE_1], née", "M. **[PERSONNE_1]**, née")
    assert not text.same_text("M. Dupont", "M. [PERSONNE_1]")
    assert not text.same_text("Jean Dupont", "Jean")
    acute = chr(0x0301)  # accent aigu combinant / combining acute accent
    assert text.same_text(f"Du{SHY}rand a{acute}", "Durand á")  # trait d'union conditionnel, accent décomposé


# --- types ----------------------------------------------------------------------------------------------------------

def test_target_table_follows_the_contract() -> None:
    from gardien import samefmt

    for ext in (".docx", ".docm", ".dotx", ".dotm"):
        assert samefmt.target_for(ext) == T.Target("word", "docx", True)
    for ext in (".pptx", ".pptm", ".ppsx", ".potx"):
        assert samefmt.target_for(ext).ext == "pptx"
    assert samefmt.target_for(".ott") == T.Target("odf_text", "odt", True)
    assert samefmt.target_for("otp").family == "odf_slides"
    assert samefmt.target_for(".XLSM") == T.Target("sheet", "xlsx", True)
    assert samefmt.target_for(".ots") == T.Target("sheet", "ods", True)
    assert samefmt.target_for(".tsv") == T.Target("delimited", "tsv", True)
    assert samefmt.target_for(".xlsb") == T.Target("values", "xlsx", False)
    for ext in (".pdf", ".rtf", ".html", ".eml", ".msg", ".odg", ".otg", ".fodt", ".txt", ".md", ""):
        assert samefmt.target_for(ext) is None
    assert samefmt.text_docx_offered(".pdf") and samefmt.text_docx_offered(".otg")
    assert samefmt.text_docx_offered(".doc") and samefmt.text_docx_offered(".fodp")
    assert not samefmt.text_docx_offered(".docx") and not samefmt.text_docx_offered(".txt")
    assert set(T.ENABLED_FAMILIES) <= {"word", "slides", "odf_text", "odf_slides", "sheet", "delimited", "values"}
    assert set(T.MIME) >= {t.ext for t in T.FAMILY.values()}


def test_map_round_trip_holds_offsets_only() -> None:
    units = [T.Unit("word/document.xml", "p0", ((0, 4),)), T.Unit("word/header1.xml", "p0", ((5, 9), (10, 14))),
             T.Unit("", "S0#name", ((20, 25),), "m", 0), T.Unit("word/document.xml", "p1", ((30, 33),), "w", 2)]
    raw = T.map_to_json(T.Target("word", "docx", True), units, {"sheets": 2}, 40)
    assert raw["v"] == T.FORMAT_VERSION and raw["parts"] == ["word/document.xml", "word/header1.xml", ""]
    target, back, meta, md_len = T.map_from_json(json.loads(json.dumps(raw)))
    assert back == units and target.family == "word" and meta == {"sheets": 2} and md_len == 40
    assert len({u.uid for u in units}) == len(units)  # clés répétées d'une partie à l'autre / keys repeat per part
    # Version 1 (écrivains d'avant les listes à garder) et version inconnue refusées / version 1 and unknown refused.
    for broken in ({**raw, "v": 1}, {**raw, "v": T.FORMAT_VERSION + 1}, {**raw, "units": [[9, "p0", [[0, 1]], "t", 0]]},
                   {**raw, "units": [[0, "p0", [[3, 1]], "t", 0]]}, {**raw, "units": [[0, "p0", [], "t", 0]]},
                   {**raw, "units": [[0, "p0", [[0, 1]], "x", 0]]}):
        with pytest.raises(ValueError):
            T.map_from_json(broken)


def test_jobs_round_trip_through_json() -> None:
    job = T.ProtectJob(T.Target("sheet", "xlsx", True), ".xlsx", "fr", "", "md", [(0, 1, "[X_1]")], ["v"],
                       {"cells": []})
    assert T.load_protect_job(T.dump_protect_job(job)) == job
    final = T.FinalJob(T.Target("word", "docx", True), [T.Unit("a", "p0", ((0, 2),))], {}, "ab", "[S_1]",
                       [(0, 2, "[S_1]", "excerpt")], ["ab"])
    assert T.load_final_job(T.dump_final_job(final)) == final


def test_reasons_are_bilingual_with_french_typography() -> None:
    assert errors.CODES[0] == "file_not_supported" and "file_internal" in errors.CODES
    for code, (fr, en) in errors.REASONS.items():
        assert fr and en and code.islower()
        assert " :" not in fr and " ;" not in fr and "'" not in fr  # U+202F et ’ / NNBSP and ’
        for word in ("anonym", "sûr", "sécuris", "safe", "secure"):
            assert word not in fr.lower() and word not in en.lower()
    err = SamefmtError("file_residual")
    assert err.code == "file_residual" and err.as_dict()["en"] == errors.REASONS["file_residual"][1]
    assert errors.reason("nope")["code"] == "file_internal"
    assert NNBSP in errors.REASONS["older_document"][0]


# --- package ----------------------------------------------------------------------------------------------------

def _zip(parts: dict[str, bytes]) -> bytes:
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, blob in parts.items():
            z.writestr(name, blob)
    return buf.getvalue()


@pytest.mark.parametrize("blob", [
    b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;&a;">]><x>&b;</x>',
    b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///C:/Windows/win.ini">]><x>&e;</x>',
    b"<!DOCTYPE x><x/>",
    b"<a>" * 300 + b"</a>" * 300,
    b"<a><b>pas ferm",
])
def test_parse_xml_refuses_dtd_entities_depth_and_garbage(blob: bytes) -> None:
    from gardien.samefmt import package

    with pytest.raises(SamefmtError) as err:
        package.parse_xml(blob)
    assert err.value.code == "file_unreadable"


def test_open_package_uses_the_converter_guards() -> None:
    from gardien.samefmt import package

    ok = package.open_package(_zip({"[Content_Types].xml": b'<Types xmlns="%s"/>' % package.CT_NS.encode(),
                                    "word/document.xml": b"<w><t>Jean</t></w>"}))
    assert ok.has("WORD/document.xml") and ok.xml("word/document.xml").findtext("t") == "Jean"
    assert ok.read("absent.xml") is None and ok.xml("absent.xml") is None
    bad = [b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(600),  # paquet chiffré (OLE) / encrypted package
           b"pas un zip",
           _zip({"a.xml": b"<!DOCTYPE a><a/>"}),  # DTD dans une entrée / DTD in a member
           _zip({"big.xml": b"<a>" + b" " * (40 << 20) + b"</a>"})]  # taux de compression anormal / zip bomb ratio
    for data in bad:
        with pytest.raises(SamefmtError) as err:
            package.open_package(data)
        assert err.value.code == "file_unreadable"


def test_opc_helpers_and_deterministic_zip() -> None:
    import zipfile

    from gardien.samefmt import package

    rels = (b'<Relationships xmlns="%s"><Relationship Id="rId1" Type="http://x/officeDocument" '
            b'Target="word/document.xml"/><Relationship Id="rId2" Type="http://x/hyperlink" Target="mailto:a@b.fr" '
            b'TargetMode="External"/></Relationships>' % package.PR_NS.encode())
    doc_rels = (b'<Relationships xmlns="%s"><Relationship Id="rId5" Type="http://x/styles" Target="styles.xml"/>'
                b"</Relationships>" % package.PR_NS.encode())
    pkg = package.open_package(_zip({"_rels/.rels": rels, "word/_rels/document.xml.rels": doc_rels,
                                     "word/document.xml": b"<d/>", "word/styles.xml": b"<s/>"}))
    top = package.read_rels(pkg, "")
    assert [(r["short"], r["target"], r["external"]) for r in top] == [
        ("officeDocument", "word/document.xml", False), ("hyperlink", "mailto:a@b.fr", True)]
    inner = package.read_rels(pkg, "word/document.xml")
    assert inner[0]["target"] == "word/styles.xml" and package.rels_name("word/document.xml") == \
        "word/_rels/document.xml.rels"
    assert b'Target="styles.xml"' in package.rels_xml("word/document.xml", inner)
    with pytest.raises(SamefmtError):
        package.rels_xml("", top)  # jamais une relation externe / never an external relationship
    ct = package.content_types_xml({"word/document.xml": "application/x-main"})
    assert b'PartName="/word/document.xml"' in ct and b'Extension="rels"' in ct
    with pytest.raises(SamefmtError):
        package.content_types_xml({"word/x.bin": ""})
    entries = [("mimetype", b"application/vnd.oasis.opendocument.text", True), ("content.xml", b"<c/>" * 50, False)]
    one, two = package.write_zip(entries), package.write_zip(entries)
    assert one == two
    with zipfile.ZipFile(__import__("io").BytesIO(one)) as z:
        infos = z.infolist()
    assert [i.filename for i in infos] == ["mimetype", "content.xml"]
    assert infos[0].compress_type == zipfile.ZIP_STORED and infos[1].compress_type == zipfile.ZIP_DEFLATED
    assert all(i.date_time == (1980, 1, 1, 0, 0, 0) for i in infos)
    with pytest.raises(SamefmtError):
        package.write_zip([("a.xml", b"", False), ("A.xml", b"", False)])


# --- plan -------------------------------------------------------------------------------------------------------

def _id(*names: str) -> list[str]:
    return [T.unit_id("d", n) for n in names]


def test_plan_excerpt_inside_a_unit_extends_to_word_boundaries() -> None:
    md = "Il a un **diabète** depuis 2019.\n\nFin."
    unit = T.Unit("d", "p0", ((0, md.index("\n")),))
    base = "Il a un diabète depuis 2019."
    s = md.index("diab") + 2  # milieu de mot / mid-word
    edits = plan.apply([unit], {unit.uid: base}, [(s, s + 3, "[SANTE_1]", "excerpt")], md, lambda t, u: t)
    edit = edits[unit.uid]
    assert edit.apply() == "Il a un [SANTE_1] depuis 2019."


def test_plan_excerpt_across_units_puts_the_tag_in_the_first() -> None:
    md = "Mme Jeanne\n\nDupont est là.\n\nFin."
    u0 = T.Unit("d", "p0", ((0, 10),))
    u1 = T.Unit("d", "p1", ((12, 26),))
    texts = {u0.uid: "Mme Jeanne", u1.uid: "Dupont est là."}
    ops = [(4, 18, "[PERSONNE_9]", "excerpt")]
    edits = plan.apply([u1, u0], texts, ops, md, lambda t, u: t)
    assert edits[u0.uid].apply() == "Mme [PERSONNE_9]"
    assert edits[u1.uid].apply() == " est là."
    # une opération qui ne commence dans aucune unité : la première recouverte / no unit holds the start
    edits = plan.apply([u0, u1], texts, [(11, 18, "[X_1]", "excerpt")], md, lambda t, u: t)
    assert list(edits) == [u1.uid] and edits[u1.uid].apply() == "[X_1] est là."


def test_plan_section_union_over_alternates_and_modes() -> None:
    md = "| Nom | Mal |\n|---|---|\n| Jean | diabète |\n\nAutre Jean."
    cell = md.index("diabète")
    u_name = T.Unit("x", "S0!A2", ((md.index("Jean"), md.index("Jean") + 4),))
    u_ill = T.Unit("x", "S0!B2", ((cell, cell + 7),), "w")
    u_alt = T.Unit("x", "S0!C9", ((md.rindex("Jean"), md.rindex("Jean") + 4), (md.index("Jean"),
                                                                               md.index("Jean") + 4)))
    u_out = T.Unit("x", "S0!D1", ((2, 5),))
    texts = {u_name.uid: "Jean", u_ill.uid: "diabète", u_alt.uid: "Jean", u_out.uid: "Nom"}
    start = md.index("| Jean")
    ops = [(start, md.index("\n\nAutre"), "[PASSAGE_1]", "section")]
    edits = plan.apply([u_name, u_ill, u_alt, u_out], texts, ops, md, lambda t, u: t)
    assert {k: e.apply() for k, e in edits.items()} == {u_name.uid: "[PASSAGE_1]", u_ill.uid: "[PASSAGE_1]",
                                                        u_alt.uid: "[PASSAGE_1]"}


def test_plan_mode_w_and_mode_m_and_lead() -> None:
    md = "## Feuille : Clients Dupont\n\n| 1 | a\\|b Dupont |\n\n- A1 : x Dupont"
    name_at = md.index("Clients")
    u_sheet = T.Unit("x", "S0#name", ((name_at, name_at + 14),), "m")
    w_at = md.index("a\\|b")
    u_w = T.Unit("x", "S0!A1", ((w_at, w_at + 11),), "w")
    t_at = md.index("x Dupont")
    u_t = T.Unit("x", "S0!A2", ((t_at, t_at + 8),), "t", 2)
    texts = {u_w.uid: "a|b Dupont", u_t.uid: "  x Dupont", u_sheet.uid: "ignored"}
    d = [m.start() for m in __import__("re").finditer("Dupont", md)]
    ops = [(i, i + 6, "[PERSONNE_1]", "excerpt") for i in d]
    edits = plan.apply([u_sheet, u_w, u_t], texts, ops, md, lambda t, u: t)
    assert edits[u_sheet.uid].base == "Clients Dupont"
    assert edits[u_sheet.uid].apply() == "Clients [PERSONNE_1]"
    assert edits[u_w.uid].apply() == "[PERSONNE_1]"
    assert edits[u_t.uid].apply() == "  x [PERSONNE_1]"


def test_plan_ignores_ops_on_no_unit_and_keeps_tags_whole() -> None:
    md = "## En-têtes et pieds de page\n\nM. [PERSONNE_1] vient."
    at = md.index("M.")
    unit = T.Unit("d", "p0", ((at, len(md)),))
    texts = {unit.uid: "M. [PERSONNE_1] vient."}
    assert plan.apply([unit], texts, [(0, 10, "[PASSAGE_1]", "section")], md, lambda t, u: t) == {}
    tag_at = md.index("[PERSONNE_1]")
    edits = plan.apply([unit], texts, [(tag_at + 3, tag_at + 6, "[X_1]", "excerpt")], md, lambda t, u: t)
    assert edits[unit.uid].apply() == "M. [X_1] vient."


def test_plan_glued_letters_map_through_the_alignment() -> None:
    md = "Signé **[PERSONNE_1]***cien Marchetti* hier."
    unit = T.Unit("d", "p0", ((0, len(md)),))
    base = "Signé [PERSONNE_1] [PERSONNE_2] hier."
    assert text.same_text(base, md.replace("Marchetti", "[PERSONNE_2]"))
    s = md.index("[PERSONNE_1]")
    edits = plan.apply([unit], {unit.uid: base}, [(s, md.index("cien") + 4, "[RECOUPEMENT_1]", "excerpt")], md,
                       lambda t, u: t)
    assert edits[unit.uid].apply().startswith("Signé [RECOUPEMENT_1]")


def _apply_by_scan(units: list, texts: dict, ops: list, md: str) -> dict:
    """Copie figée de plan.apply avant l'index des ancrages (parcours de toutes les unités pour chaque opération) /
    frozen copy of plan.apply before the anchor index (every unit scanned for each op)."""
    def overlaps(a: tuple[int, int], s: int, e: int) -> bool:
        return a[0] < e and s < a[1]

    bases = {u.uid: (md[u.anchors[0][0]:u.anchors[0][1]] if u.mode == "m" else texts.get(u.uid, "")) for u in units}
    order = sorted(range(len(units)), key=lambda i: (units[i].anchors[0][0], units[i].anchors[0][1], i))
    mappers: dict = {}
    repl: dict = {}
    for start, end, tag, kind in sorted(ops, key=lambda o: (o[0], o[1])):
        if end <= start:
            continue
        if kind == "section":
            for i in order:
                u = units[i]
                if any(overlaps(a, start, end) for a in u.anchors) and bases[u.uid]:
                    repl.setdefault(u.uid, []).append((0, len(bases[u.uid]), tag))
            continue
        touched = []
        for i in order:
            u = units[i]
            if not overlaps(u.anchors[0], start, end) or not bases[u.uid]:
                continue
            if u.mode == "w":
                touched.append((u, (0, len(bases[u.uid]))))
                continue
            m = mappers.get(u.uid) or mappers.setdefault(u.uid, plan._Mapper(bases[u.uid], u, md))
            if m.exact is not None:
                covered = m.cover(start, end)
            else:  # parcours de tous les points, comme avant la dichotomie / every point scanned, as before
                lo, hi = start - m.a0s, end - m.a0s
                hit = [b for k, b in zip(m.keys, m.values, strict=True) if lo <= k < hi]
                covered = (min(hit), max(hit) + 1) if hit else None
            if covered is not None:
                touched.append((u, plan._extend(bases[u.uid], *covered)))
        if not touched:
            continue
        holders = [u.uid for u, _c in touched if u.anchors[0][0] <= start < u.anchors[0][1]]
        if not holders:
            first = touched[0][0].anchors[0]
            holders = [u.uid for u, _c in touched if u.anchors[0] == first]
        for u, (s, e) in touched:
            repl.setdefault(u.uid, []).append((s, e, tag if (u.mode == "w" or u.uid in holders) else ""))
    return {uid: T.Edit(bases[uid], merged) for uid, ranges in repl.items() if (merged := plan._merge(ranges))}


def test_plan_anchor_index_gives_the_same_edits_as_a_full_scan() -> None:
    """L'index des ancrages (dichotomie) rend exactement les modifications du parcours complet, ancrages qui se
    recouvrent, copies et ancrages de rechange compris / the anchor index gives exactly the full scan's edits."""
    import random

    rng = random.Random(20261129)
    words = ["Jean", "Dupont", "diabète", "**Rose**", "rue", "des", "*Lilas*", "le", "3", "mars", "Paris", "x"]
    for _round in range(40):
        md = " ".join(rng.choice(words) for _ in range(300))
        bounds = sorted({0, len(md), *(m.start() for m in __import__("re").finditer(" ", md))})
        units, texts = [], {}
        for n in range(rng.randint(5, 60)):
            i = rng.randrange(len(bounds) - 1)
            j = min(len(bounds) - 1, i + rng.randint(1, 8))
            s, e = bounds[i] + (1 if bounds[i] else 0), bounds[j]
            if e <= s:
                continue
            alts = []
            for _a in range(rng.randint(0, 3)):
                k = rng.randrange(len(bounds) - 1)
                a_s, a_e = bounds[k] + (1 if bounds[k] else 0), bounds[min(len(bounds) - 1, k + 2)]
                if a_e > a_s:
                    alts.append((a_s, a_e))
            mode = rng.choice(["t", "t", "t", "w", "m"])
            u = T.Unit("d" if n % 2 else "h", f"p{n}", ((s, e), *alts), mode)
            units.append(u)
            texts[u.uid] = md[s:e].replace("*", "")  # marques retirées : correspondance par norm_map / marks gone
        ops = []
        for _o in range(rng.randint(1, 40)):
            s = rng.randrange(len(md) - 1)
            e = min(len(md), s + rng.randint(1, 80))
            ops.append((s, e, f"[X_{rng.randint(1, 9)}]", rng.choice(["excerpt", "excerpt", "section"])))
        got = plan.apply(units, texts, ops, md, lambda t, u: t)
        assert got == _apply_by_scan(units, texts, ops, md)


def test_plan_many_cells_and_many_ops_stay_fast() -> None:
    """20 000 cellules modifiées : bien sous le budget du travailleur (120 s ; 152 s avant l'index) / 20,000 edited
    cells: well under the worker budget."""
    import time

    cells = [f"Valeur{n:05d}" for n in range(20000)]
    md = "\n".join(cells)
    units, texts, ops, at = [], {}, [], 0
    for n, cell in enumerate(cells):
        u = T.Unit("xl/worksheets/sheet1.xml", f"S0!A{n + 1}", ((at, at + len(cell)),))
        units.append(u)
        texts[u.uid] = cell
        ops.append((at, at + len(cell), f"[PERSONNE_{n + 1}]", "excerpt"))
        at += len(cell) + 1
    t0 = time.perf_counter()
    edits = plan.apply(units, texts, ops, md, lambda t, u: t)
    assert time.perf_counter() - t0 < 10
    assert len(edits) == 20000 and edits[units[7].uid].apply() == "[PERSONNE_8]"


# --- sweep ------------------------------------------------------------------------------------------------------

def test_relative_sweep_accepts_what_protected_md_shows_and_refuses_the_rest() -> None:
    reference = "La société Martin Frères SA, rue Saint-Martin. Mme [PERSONNE_1]."
    values = ["Martin", "Jeanne Martin", "Lu", "06 98 **76 54 32", "Jeanne"]
    assert sweep.relative(values, reference, ["Martin Frères SA", "Saint-Martin"]) == []
    assert sweep.relative(values, reference, ["Mme Jeanne Martin."]) == [1, 4]
    assert sweep.relative(values, reference, ["appel au 06 98 76 54 32"]) == [3]
    assert sweep.relative(values, reference, ["Lu"]) == []  # moins de 3 caractères / too short
    assert sweep.relative(values, reference, ["JEANNE_MARTIN.pdf"]) == [1, 4]
    assert sweep.relative([], reference, ["x"]) == []
    assert sweep.eligible(values) == 4


def test_relative_sweep_is_one_pass_on_many_values() -> None:
    import time

    values = [f"Valeur{i:04d} Nom{i:04d}" for i in range(2000)]
    texts = [f"paragraphe {i} sans rien" for i in range(5000)] + ["ici Valeur1999 Nom1999 reste"]
    t0 = time.perf_counter()
    assert sweep.relative(values, "rien", texts) == [1999]
    assert time.perf_counter() - t0 < 5.0


def test_sweeps_read_odf_and_ooxml_encoded_names() -> None:
    """Revue (leak-sheets, critique) : ODF encode les noms de styles (« _20_ » pour une espace, « _5f_ » pour « _ ») ;
    la page de style « PageStyle_5f_Laurent_20_Exemple » d'une feuille masquée échappait au balayage. Défense en
    profondeur : chaque texte est aussi lu décodé. ODF-encoded style names escaped the sweep; every text is also read
    decoded."""
    reference = "## Feuille : [PERSONNE_1]\n\n| Nom | Ville |"
    assert sweep.decode_names("PageStyle_5f_Laurent_20_Exemple") == "PageStyle_Laurent Exemple"
    assert sweep.decode_names("Camille_x0020_Fictive") == "Camille Fictive"
    assert sweep.decode_names("H_e9_l_e8_ne") == "Hélène"
    assert sweep.decode_names("sans_encodage_ici") == "sans_encodage_ici"
    assert sweep.decode_names("a_0a_b") == "a_0a_b"  # caractère de contrôle laissé / control character left
    assert sweep.relative(["Laurent Exemple"], reference, ["PageStyle_5f_Laurent_20_Exemple"]) == [0]
    assert sweep.relative(["Camille Fictive"], reference, ["Camille_20_Fictive", "ta1"]) == [0]
    assert sweep.relative(["Laurent Exemple"], reference, ["PageStyle_5f_Autre_20_Nom"]) == []
    assert sweep.strict(["Laurent Exemple"], reference, ["Laurent_20_Exemple"]) == [0]
    assert sweep.strict(["Laurent Exemple"], reference, ["Autre_20_Nom"]) == []


def test_relative_sweep_short_text_prefilter_gives_the_same_answer() -> None:
    """Un texte court (titre) est cherché d'abord : une valeur ASCII sans marque dont un mot manque est écartée sans
    être repliée. Mêmes réponses que la recherche complète / a short text is searched first; same answers."""
    reference = "Rien ici. " * 50
    values = ["Hélène Garnier", "dupont", "Jean*Dupont", "O'Brien", "06 98 76 54 32", "Lu"]
    cases = {"Dossier HELENE garnier": [0], "Dossier JeanDupont": [2], "o'brien": [3], "Tel 06.98.76.54.32": [4],
             "Dupontel": [], "Lu": []}
    for sample, expected in cases.items():
        assert sweep.relative(values, reference, [sample]) == expected, sample
        assert sweep.relative(values, reference, [sample, "y" * 1000]) == expected, sample  # complète / full


def test_strict_sweep_uses_excerpt_rules() -> None:
    final = "Mme [PERSONNE_1] a un [SANTE_1]. Le diabète des autres."
    assert sweep.strict(["diabète", "cancer du sein"], final, ["Elle a un cancer du sein."]) == [1]
    assert sweep.strict(["diabète"], final, ["un diabète"]) == []  # final_md le montre / final_md shows it
    assert sweep.strict(["**cancer** du sein"], "rien", ["cancer du\nsein"]) == [0]
    assert sweep.strict(["x"], "rien", ["x"]) == []  # trop court / too short


# --- worker, avec une famille factice / with a fake family --------------------------------------------------------

def _fake_module(behaviour: dict) -> pytypes.ModuleType:
    """Famille factice : le « fichier » est un JSON {units: [[part, key, text]], free: [...]} / fake family."""
    mod = pytypes.ModuleType("gardien_fake_family")

    def protect(data: bytes | None, job: T.ProtectJob) -> T.Written:
        if behaviour.get("raise"):
            raise behaviour["raise"]
        units, rows = [], []
        pos = 0
        for i, para in enumerate(job.protected_md.split("\n\n")):
            start = job.protected_md.index(para, pos)
            pos = start + len(para)
            shown = behaviour.get("rewrite", {}).get(i, para.replace("**", ""))
            units.append(T.Unit("doc.xml", f"p{i}", ((start, start + len(para)),)))
            rows.append(["doc.xml", f"p{i}", shown])
        free = behaviour.get("free", [])
        blob = json.dumps({"units": rows, "free": free, "ok": not behaviour.get("broken")}).encode()
        if behaviour.get("drop_unit"):
            units = units[:-1]
        return T.Written(blob, units, {"images": 2, "unread_text": 0}, {"n": len(units)})

    def read_units(data: bytes, target: T.Target, meta: dict) -> list[tuple[str, str, str]]:
        return [tuple(r) for r in json.loads(data)["units"] if r[2].strip()]

    def render_unit(text_: str, unit: T.Unit) -> str:
        return text_

    def rewrite(data: bytes, target: T.Target, meta: dict, edits: dict[str, T.Edit]) -> bytes:
        doc = json.loads(data)
        if not behaviour.get("ignore_edits"):
            for row in doc["units"]:
                edit = edits.get(T.unit_id(row[0], row[1]))
                if edit is not None:
                    assert edit.base == row[2]
                    row[2] = edit.apply()
        if behaviour.get("extra_tag"):
            doc["units"].append(["doc.xml", "zz", "[INVENTE_9]"])
        return json.dumps(doc).encode()

    def free_texts(data: bytes, target: T.Target) -> list[str]:
        return list(json.loads(data)["free"])

    def check_structure(data: bytes, target: T.Target) -> None:
        if not json.loads(data)["ok"]:
            raise SamefmtError("file_structure")

    for fn in (protect, read_units, render_unit, rewrite, free_texts, check_structure):
        setattr(mod, fn.__name__, fn)
    return mod


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> dict:
    behaviour: dict = {}
    monkeypatch.setitem(sys.modules, "gardien_fake_family", _fake_module(behaviour))
    monkeypatch.setitem(worker._MODULES, "word", "gardien_fake_family")
    return behaviour


PROTECTED = "# Lettre\n\nMme **[PERSONNE_1]** a un diabète.\n\nRue [ADRESSE_1]."
JOB = T.ProtectJob(T.Target("word", "docx", True), ".docx", "fr", "source", PROTECTED, [],
                   ["Jeanne Martin", "Lu"], None)


def _protect(job: T.ProtectJob = JOB) -> dict:
    body = worker.protect(b"PK", T.dump_protect_job(job))
    return {"meta": body.meta, "data": base64.b64decode(body.text) if body.text else b""}


def test_worker_protect_returns_units_counts_and_the_file(fake: dict) -> None:
    out = _protect()
    meta = out["meta"]
    assert meta["ok"] is True and meta["removed"] == {"images": 2} and meta["meta"] == {"n": 3}
    assert [T.unit_from_json(u).key for u in meta["units"]] == ["p0", "p1", "p2"]
    assert meta["checks"] == {"units": 3, "ambiguous": 0, "unread": 0, "swept": 1}
    assert json.loads(out["data"])["units"][1][2] == "Mme [PERSONNE_1] a un diabète."


@pytest.mark.parametrize(("behaviour", "code"), [
    ({"free": ["Auteur : Jeanne Martin"]}, "file_residual"),
    ({"rewrite": {1: "Mme Jeanne Martin a un diabète."}}, "file_unchecked_text"),
    ({"drop_unit": True}, "file_unchecked_text"),
    ({"broken": True}, "file_structure"),
    ({"raise": SamefmtError("file_kind_mismatch")}, "file_kind_mismatch"),
    ({"raise": KeyError("secret text")}, "file_internal"),
])
def test_worker_protect_fails_closed_with_a_code(fake: dict, behaviour: dict, code: str) -> None:
    fake.update(behaviour)
    meta = _protect()["meta"]
    assert meta["ok"] is False and meta["code"] == code
    assert "secret" not in json.dumps(meta) and "Jeanne" not in json.dumps(meta)
    if code == "file_internal":
        assert meta["error"] == "KeyError"


def test_worker_unknown_or_missing_family_is_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(worker._MODULES, "word", "gardien.samefmt.not_there_yet")
    assert _protect()["meta"]["code"] == "file_disabled"
    monkeypatch.setattr(worker, "ENABLED_FAMILIES", frozenset({"slides"}))
    assert _protect()["meta"]["code"] == "file_disabled"


def _final_job(fake_out: bytes, ops: list, excerpts: list[str], final_md: str) -> T.FinalJob:
    units = [T.unit_from_json(u) for u in fake_out["meta"]["units"]]
    return T.FinalJob(JOB.target, units, {"n": 3}, PROTECTED, final_md, ops, excerpts)


def test_worker_finalize_applies_the_plan_and_checks_tags(fake: dict) -> None:
    out = _protect()
    sections = [{"id": "s1", "start": 0, "end": len(PROTECTED),
                 "findings": [{"category": "SANTE", "level": "eleve", "excerpt": "diabète", "verified": True}]}]
    fp = masking.final_plan(PROTECTED, sections, {"s1": {"decision": "mask_excerpts"}})
    ops = [(o.start, o.end, o.tag, o.kind) for o in fp.ops]
    job = _final_job(out, ops, ["diabète"], fp.text)
    body = worker.finalize(out["data"], T.dump_final_job(job))
    assert body.meta["ok"] is True and body.meta["edited"] == 1
    rows = json.loads(base64.b64decode(body.text))["units"]
    assert rows[1][2] == "Mme [PERSONNE_1] a un [SANTE_1]."
    fake["ignore_edits"] = True
    assert worker.finalize(out["data"], T.dump_final_job(job)).meta["code"] == "file_residual"
    fake["ignore_edits"] = False
    fake["extra_tag"] = True
    assert worker.finalize(out["data"], T.dump_final_job(job)).meta["code"] == "file_residual"


def test_worker_finalize_refuses_a_drifted_map(fake: dict) -> None:
    out = _protect()
    job = _final_job(out, [], [], PROTECTED)
    job.units[1] = T.Unit("doc.xml", "p1", ((0, 5),))
    assert worker.finalize(out["data"], T.dump_final_job(job)).meta["code"] == "file_unchecked_text"
    job.units[1] = T.Unit("doc.xml", "p1", ((0, len(PROTECTED) + 9),))
    assert worker.finalize(out["data"], T.dump_final_job(job)).meta["code"] == "file_unchecked_text"


def test_parent_protect_never_raises_and_maps_codes(monkeypatch: pytest.MonkeyPatch) -> None:
    from gardien import samefmt
    from gardien.engine import Anonymized, Converted

    conv = Converted("# t\n\nJean", "txt", None)
    anon = Anonymized("# t\n\n[PERSONNE_1]", {}, [{"start": 6, "end": 10, "label": "PERSONNE", "tag": None}])
    out = samefmt.protect(b"x", ".txt", converted=conv, anonymized=anon, protected_md=anon.text, lang="fr")
    assert out.state == "none" and out.file is None and out.code is None
    out = samefmt.protect(b"x", ".docx", converted=conv, anonymized=anon, protected_md=anon.text, lang="fr")
    assert out.state == "unavailable" and out.code == "file_positions"

    def boom(*_a: object, **_k: object) -> None:
        raise RuntimeError("Jean")

    monkeypatch.setattr(samefmt, "_text_job", boom)
    out = samefmt.protect(b"x", ".docx", converted=conv, anonymized=anon, protected_md=anon.text, lang="fr")
    assert out.state == "unavailable" and out.code == "file_internal"
    monkeypatch.setattr(samefmt, "engine_supported", lambda: False)
    out = samefmt.protect(b"x", ".docx", converted=conv, anonymized=anon, protected_md=anon.text, lang="fr")
    assert out.code == "file_engine_version"


def test_engine_is_pinned() -> None:
    import gdprguardian

    from gardien import samefmt

    assert gdprguardian.__version__ == T.PINNED_ENGINE
    assert samefmt.engine_supported() is True


def test_finalize_refuses_a_map_for_another_text() -> None:
    from gardien import samefmt

    raw = T.map_to_json(T.Target("word", "docx", True), [T.Unit("a", "p0", ((0, 2),))], {}, 10)
    with pytest.raises(SamefmtError) as err:
        samefmt.finalize(b"PK", raw, protected_md="abc", final_md="abc", ops=[], excerpts=[])
    assert err.value.code == "file_unchecked_text"
    with pytest.raises(SamefmtError) as err:
        samefmt.finalize(b"PK", {"v": 1}, protected_md="abc", final_md="abc", ops=[], excerpts=[])
    assert err.value.code == "file_unchecked_text"
