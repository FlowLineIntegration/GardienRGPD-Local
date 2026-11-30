"""Masquage du second niveau (pur, déterministe) / second-level masking (pure, deterministic)."""

from __future__ import annotations

import itertools
import random

import pytest

from gardien.masking import (
    TextIndex,
    appears_in,
    build_final,
    contains_value,
    fold_with_map,
    section_excerpts,
    section_label,
    snapshot_excerpts,
    value_key,
)
from gardien.sections import split_sections


def F(category: str, excerpt: str | None, *, verified: bool = True, level: str = "eleve",
      source: str = "modele") -> dict:
    return {"category": category, "level": level, "excerpt": excerpt, "verified": verified, "reason": "r",
            "source": source}


def sections_of(md: str, findings: dict[int, list[dict]]) -> list[dict]:
    out = []
    for s in split_sections(md):
        d = s.to_dict()
        d["findings"] = findings.get(s.index, [])
        out.append(d)
    return out


DOC = ("# Note\n\n"
       "Mme [PERSONNE_1] souffre d'un diabète depuis 2019.\n\n"
       "## Suite\n\n"
       "Le DIABETE de [PERSONNE_1] est suivi par le Dr [PERSONNE_2]. Les diabètes de type 2 sont fréquents.\n\n"
       "## Travail\n\n"
       "Elle est adhérente du syndicat ; [SANTE_2] déjà masqué.\n")


def test_mask_excerpts_everywhere_case_accent_insensitive_and_whole_words() -> None:
    secs = sections_of(DOC, {0: [F("SANTE", "diabète")]})
    final, counts = build_final(DOC, secs, {"s0001": {"decision": "mask_excerpts", "note": None}})
    # [SANTE_2] existe déjà : la numérotation reprend après / numbering resumes after the existing max.
    assert "souffre d'un [SANTE_3] depuis" in final
    assert "Le [SANTE_3] de [PERSONNE_1]" in final  # même valeur repliée → même numéro / same folded value
    assert "Les diabètes de type 2" in final  # mot entier seulement / whole words only
    assert "[SANTE_2] déjà masqué" in final
    assert counts == {"SANTE": 2}


def test_numbering_by_first_appearance_and_distinct_values() -> None:
    md = "B syndicat. A dettes. B syndicat encore. A dettes encore. Autre dette."
    secs = [{"id": "s0001", "start": 0, "end": len(md), "findings": [F("FINANCES", "dettes", level="moyen"),
                                                                       F("SYNDICAT", "syndicat")]}]
    final, counts = build_final(md, secs, {"s0001": {"decision": "mask_excerpts"}})
    assert final == "B [SYNDICAT_1]. A [FINANCES_1]. B [SYNDICAT_1] encore. A [FINANCES_1] encore. Autre dette."
    assert counts == {"FINANCES": 2, "SYNDICAT": 2}


def test_mask_section_uses_highest_category_and_keeps_page_markers() -> None:
    md = "Intro.\n\n<!-- page 1 -->\n\nIl a des dettes et un cancer.\n\n<!-- page 2 -->\n\nSuite du passage.\n\nFin."
    sec = {"id": "s0002", "start": md.index("Il a"), "end": md.index("Suite du passage.") + len("Suite du passage."),
           "findings": [F("FINANCES", "dettes", level="moyen"), F("SANTE", "cancer", verified=False, level="faible"),
                        F("RECOUPEMENT", None, level="moyen")]}
    final, counts = build_final(md, [sec], {"s0002": {"decision": "mask_section"}})
    # FINANCES (moyen, vérifié) l'emporte sur SANTE plafonné à « faible » ; à niveau égal, la politique départage.
    # FINANCES (medium, verified) beats SANTE capped to "low"; on a tie, the policy level decides.
    assert final == "Intro.\n\n<!-- page 1 -->\n\n[FINANCES_1]\n\n<!-- page 2 -->\n\nFin."
    assert counts == {"FINANCES": 1}
    assert section_label([F("FINANCES", "x", level="moyen"), F("SANTE", "y", level="moyen")]) == "SANTE"
    assert section_label([]) == "PASSAGE"


def test_mask_section_on_table_rows_keeps_a_table_row() -> None:
    md = "| Nom | Note |\n| --- | --- |\n| [PERSONNE_1] | malade |\n| [PERSONNE_2] | ok |"
    start = md.index("| [PERSONNE_1]")
    end = md.index("malade |") + len("malade |")
    final, _ = build_final(md, [{"id": "s0002", "start": start, "end": end, "findings": [F("SANTE", "malade")]}],
                           {"s0002": {"decision": "mask_section"}})
    assert final == "| Nom | Note |\n| --- | --- |\n| [SANTE_1] |\n| [PERSONNE_2] | ok |"


def test_overlapping_excerpts_are_merged_longest_category_wins() -> None:
    md = "Il souffre d'un diabète de type 1 traité par insuline chaque jour."
    secs = [{"id": "s0001", "start": 0, "end": len(md),
             "findings": [F("SANTE", "diabète de type 1"), F("FINANCES", "type 1 traité par insuline", level="moyen"),
                          F("SANTE", "insuline")]}]
    final, counts = build_final(md, secs, {"s0001": {"decision": "mask_excerpts"}})
    assert final == "Il souffre d'un [FINANCES_1] chaque jour."  # union, catégorie de l'extrait le plus long
    assert counts == {"FINANCES": 1}
    assert "insuline" not in final and "diabète" not in final


def test_excerpt_containing_a_tag_and_partial_tag_snapping() -> None:
    md = "Elle est suivie par [PERSONNE_2] pour une dépression. [PERSONNE_2] va mieux."
    secs = [{"id": "s0001", "start": 0, "end": len(md), "findings": [F("SANTE", "suivie par [PERSONNE_2")]}]
    final, _ = build_final(md, secs, {"s0001": {"decision": "mask_excerpts"}})
    assert final == "Elle est [SANTE_1] pour une dépression. [PERSONNE_2] va mieux."  # balise jamais coupée


def test_unverified_tag_only_and_tiny_excerpts_are_ignored() -> None:
    md = "Texte avec [PERSONNE_1] et un mot x et cancer.\n\nAutre passage."
    findings = [F("SANTE", "cancer", verified=False), F("SANTE", "[PERSONNE_1]"), F("SANTE", "x"),
                F("SANTE", None), F("INCONNU!", "cancer")]
    assert section_excerpts(findings) == []
    end = md.index("\n\n")
    secs = [{"id": "s0001", "start": 0, "end": end, "findings": findings}]
    # Aucun extrait utilisable : rien n'est masqué comme extrait, et le passage l'est en entier (jamais en clair).
    # No usable excerpt: nothing is masked as an excerpt, and the passage is masked whole (never left in clear).
    final, counts = build_final(md, secs, {"s0001": {"decision": "mask_excerpts"}})
    assert final == "[SANTE_1]\n\nAutre passage." and counts == {"SANTE": 1}


def test_keep_pending_and_unknown_decisions_change_nothing() -> None:
    secs = sections_of(DOC, {0: [F("SANTE", "diabète")]})
    for decision in ("keep", "pending", "bogus"):
        assert build_final(DOC, secs, {"s0001": {"decision": decision}}) == (DOC, {})
    assert build_final(DOC, secs, {}) == (DOC, {})


def test_excerpt_found_across_line_breaks_and_apostrophes() -> None:
    md = "Il est en arrêt\nmaladie depuis lundi. L’arrêt   maladie continue."
    secs = [{"id": "s0001", "start": 0, "end": len(md), "findings": [F("SANTE", "arrêt maladie")]}]
    final, counts = build_final(md, secs, {"s0001": {"decision": "mask_excerpts"}})
    assert final == "Il est en [SANTE_1] depuis lundi. L’[SANTE_1] continue."
    assert counts == {"SANTE": 2}


def test_excerpts_inside_a_masked_section_are_absorbed() -> None:
    md = "Premier : diabète.\n\nSecond passage avec diabète et dettes.\n\nTroisième : diabète."
    s1 = {"id": "s0001", "start": 0, "end": 18, "findings": [F("SANTE", "diabète")]}
    s2_start = md.index("Second")
    s2 = {"id": "s0002", "start": s2_start, "end": md.index("dettes.") + 7,
          "findings": [F("FINANCES", "dettes", level="moyen")]}
    final, counts = build_final(md, [s1, s2], {"s0001": {"decision": "mask_excerpts"},
                                               "s0002": {"decision": "mask_section"}})
    assert final == "Premier : [SANTE_1].\n\n[FINANCES_1]\n\nTroisième : [SANTE_1]."
    assert counts == {"FINANCES": 1, "SANTE": 2}


def test_deterministic_whatever_the_order() -> None:
    # La version finale se calcule toujours depuis le texte protégé (jamais depuis une version finale) : même entrée,
    # même sortie, quel que soit l'ordre des passages. The final version is always computed from the protected text.
    secs = sections_of(DOC, {0: [F("SANTE", "diabète")], 2: [F("SYNDICAT", "adhérente du syndicat")]})
    decisions = {"s0001": {"decision": "mask_excerpts"}, "s0003": {"decision": "mask_excerpts"}}
    final, counts = build_final(DOC, secs, decisions)
    assert "d'un diabète" not in final and "du syndicat" not in final and counts == {"SANTE": 2, "SYNDICAT": 1}
    shuffled = list(secs)
    random.Random(4).shuffle(shuffled)
    assert build_final(DOC, shuffled, decisions) == (final, counts)
    assert build_final(DOC, secs, decisions) == (final, counts)


# --- Revue avant publication : passages à cheval sur deux pages, décisions figées, repli prudent ----------------
# Pre-release review: passages across a page break, frozen decisions, fail-closed fallback.

PAGED = ("# Courrier\n\nMme [PERSONNE_1] dit souffrir d'une\n\n<!-- page 2 -->\n\nsclérodermie systémique depuis "
         "2019.\n\nLa sclérodermie la fatigue.")


def test_excerpt_across_a_page_break_is_masked_and_the_marker_kept() -> None:
    # CORE-1 : le texte du passage n'a plus le marqueur (sections.py), le document l'a encore.
    # CORE-1: the passage text has lost the marker (sections.py), the document still has it.
    secs = [s.to_dict() for s in split_sections(PAGED)]
    body = next(s for s in secs if "souffrir" in s["text"])
    assert "<!-- page" not in body["text"] and "une\n\n\nsclérodermie" in body["text"]
    excerpt = body["text"][body["text"].index("une"):body["text"].index("systémique") - 1]
    body["findings"] = [F("SANTE", excerpt)]
    final, counts = build_final(PAGED, secs, {body["id"]: {"decision": "mask_excerpts"}})
    assert "sclérodermie systémique" not in final and "d'une" not in final
    assert "<!-- page 2 -->" in final  # la page reste repérable / the page stays marked
    assert "d'[SANTE_1]\n\n<!-- page 2 -->\n\nsystémique depuis 2019." in final
    assert counts == {"SANTE": 1}
    assert appears_in(PAGED, excerpt) and not appears_in(final, excerpt)


def test_a_snapshot_decides_what_is_masked_not_the_current_findings() -> None:
    # C2 / CORE-3 : la décision fige ses extraits ; des signalements changés ensuite n'y changent rien.
    # C2 / CORE-3: the decision freezes its excerpts; findings changed later change nothing.
    md = "Il a un diabète. Son traitement n'est pas remboursé.\n\nFin."
    sec = {"id": "s0001", "start": 0, "end": md.index("\n\n"), "findings": [F("SANTE", "diabète", source="indice",
                                                                                 level="faible")]}
    index = TextIndex(md)
    snap = snapshot_excerpts(index, sec, sec["findings"])
    assert snap == [{"category": "SANTE", "text": "diabète", "start": md.index("diabète"),
                     "end": md.index("diabète") + len("diabète")}]
    decision = {"s0001": {"decision": "mask_excerpts", "excerpts": snap}}
    later = {**sec, "findings": [F("SANTE", "Son traitement n'est pas remboursé")]}  # l'indice a disparu / cue gone
    final, counts = build_final(md, [later], decision)
    assert "diabète" not in final and "Son traitement n'est pas remboursé" in final and counts == {"SANTE": 1}
    empty = {**sec, "findings": []}  # analyse ratée ensuite : aucun signalement / later failed analysis: nothing
    assert build_final(md, [empty], decision)[0] == final


def test_a_frozen_section_label_is_kept() -> None:
    md = "Un passage. Fin."
    sec = {"id": "s0001", "start": 0, "end": len(md), "findings": [F("FINANCES", "passage", level="moyen")]}
    final, _ = build_final(md, [sec], {"s0001": {"decision": "mask_section", "label": "SANTE"}})
    assert final == "[SANTE_1]"


def test_an_excerpt_found_nowhere_masks_the_whole_passage() -> None:
    # Repli prudent / fail closed : extrait figé introuvable et positions périmées → tout le passage.
    md = "Premier passage avec un secret médical.\n\nSecond passage."
    end = md.index("\n\n")
    sec = {"id": "s0001", "start": 0, "end": end, "findings": []}
    decision = {"s0001": {"decision": "mask_excerpts",
                          "excerpts": [{"category": "SANTE", "text": "mot absent", "start": 3, "end": 9}]}}
    final, counts = build_final(md, [sec], decision)
    assert final == "[SANTE_1]\n\nSecond passage." and counts == {"SANTE": 1}
    # Positions figées encore justes : seul l'extrait est masqué / frozen offsets still right: only the excerpt.
    start = md.index("secret médical")
    ok = {"s0001": {"decision": "mask_excerpts",
                    "excerpts": [{"category": "SANTE", "text": "secret médical", "start": start,
                                  "end": start + len("secret médical")}]}}
    assert build_final(md, [sec], ok)[0] == "Premier passage avec un [SANTE_1].\n\nSecond passage."


def test_snapshot_prefers_the_occurrence_inside_the_passage() -> None:
    md = "Intro : diabète.\n\nIci le diabète encore."
    sec = {"id": "s0002", "start": md.index("Ici"), "end": len(md), "findings": [F("SANTE", "diabète")]}
    snap = snapshot_excerpts(TextIndex(md), sec, sec["findings"])
    assert snap[0]["start"] == md.index("diabète", md.index("Ici"))
    missing = {**sec, "findings": [F("SANTE", "absent du texte")]}
    assert snapshot_excerpts(TextIndex(md), missing, missing["findings"])[0]["start"] is None


def test_contains_value_on_free_texts() -> None:
    assert contains_value("Arrêt_maladie_[PERSONNE_1].pdf", "arrêt maladie")
    assert contains_value("Il parle du DIABÈTE de X.", "diabète")
    assert not contains_value("Les diabètes de type 2", "diabète")  # mots entiers / whole words
    assert not contains_value(None, "diabète") and not contains_value("x", "y")


def test_fold_map_and_value_key() -> None:
    folded, origin = fold_with_map("ÉtÉ Œuvre ﬁn")
    assert folded == "ete œuvre fin"
    assert len(origin) == len(folded) + 1 and origin[-1] == len("ÉtÉ Œuvre ﬁn")
    assert value_key("  Arrêt\n MALADIE ") == "arret maladie"


def test_decomposed_accents_in_document() -> None:
    md = "Il a un diabète. Fin."  # « è » décomposé / decomposed
    secs = [{"id": "s0001", "start": 0, "end": len(md), "findings": [F("SANTE", "diabète")]}]
    final, _ = build_final(md, secs, {"s0001": {"decision": "mask_excerpts"}})
    assert final == "Il a un [SANTE_1]. Fin."


def test_dataclass_like_findings_are_accepted() -> None:
    class Obj:
        def __init__(self) -> None:
            self.category, self.level, self.excerpt, self.verified = "SANTE", "eleve", "cancer", True

    md = "Un cancer."
    final, _ = build_final(md, [{"id": "s1", "start": 0, "end": len(md), "findings": [Obj()]}],
                           {"s1": {"decision": "mask_excerpts"}})
    assert final == "Un [SANTE_1]."


# --- final_plan : build_final inchangé à l'octet près / build_final unchanged byte for byte ----------------------

def _legacy_build_final(protected_md: str, sections: list[dict], decisions: dict[str, dict]) -> tuple[str, dict]:
    """Copie figée de build_final AVANT la séparation en final_plan (référence) / frozen copy of build_final BEFORE
    the final_plan split (reference)."""
    from typing import Any

    from gardien import masking as M

    text = protected_md or ""
    ordered = sorted(sections, key=lambda s: (int(M._get(s, "start", 0)), int(M._get(s, "end", 0)),
                                              str(M._get(s, "id"))))
    ops: list[list[Any]] = []
    whole: set[str] = set()

    def mask_whole(s: Any, label: str) -> None:
        sid = str(M._get(s, "id"))
        start, end = max(0, int(M._get(s, "start", 0))), min(len(text), int(M._get(s, "end", 0)))
        if sid not in whole and end > start:
            whole.add(sid)
            ops.append([start, end, label, "section", (3, 0, 0)])

    for s in ordered:
        sid = str(M._get(s, "id"))
        if M._decision(decisions, sid) != "mask_section":
            continue
        record = decisions.get(sid)
        frozen = record.get("label") if isinstance(record, dict) else None
        label = frozen if isinstance(frozen, str) and M._LABEL_RE.match(frozen) else \
            M.section_label(M._get(s, "findings", None) or [])
        mask_whole(s, label)
    wanted: dict[str, dict] = {}
    for s in ordered:
        sid = str(M._get(s, "id"))
        if M._decision(decisions, sid) != "mask_excerpts":
            continue
        excerpts = M._decision_excerpts(decisions.get(sid), s)
        if not excerpts:
            mask_whole(s, M.section_label(M._get(s, "findings", None) or []))
            continue
        for code, excerpt, start, end in excerpts:
            key = M.excerpt_key(excerpt)
            entry = wanted.setdefault(key, {"code": code, "rx": M._excerpt_regex(excerpt), "requests": []})
            entry["requests"].append((s, excerpt, start, end))
    if wanted:
        index = M.TextIndex(text)
        for order, (_key, entry) in enumerate(sorted(wanted.items(), key=lambda kv: (-len(kv[0]), kv[0]))):
            code = entry["code"]
            hits = index.spans_of(entry["rx"]) if entry["rx"] is not None else []
            for start, end in hits:
                ops.append([start, end, code, "excerpt", (0, end - start, -order)])
            if hits:
                continue
            for s, excerpt, start, end in entry["requests"]:
                if M._offsets_ok(text, start, end, excerpt):
                    ops.append([start, end, code, "excerpt", (0, end - start, -order)])
                else:
                    mask_whole(s, code)
    if not ops:
        return text, {}
    existing = [(m.start(), m.end()) for m in M.TAG_RE.finditer(text)]
    for op in ops:
        for ts, te in existing:
            if ts < op[0] < te:
                op[0] = ts
            if ts < op[1] < te:
                op[1] = te
    ops.sort(key=lambda op: (op[0], -op[1]))
    merged: list[list[Any]] = []
    for op in ops:
        if merged and op[0] < merged[-1][1]:
            last = merged[-1]
            last[1] = max(last[1], op[1])
            if (op[3] == "section") > (last[3] == "section") or (op[3] == last[3] and op[4] > last[4]):
                last[2], last[3], last[4] = op[2], op[3], op[4]
            continue
        merged.append(list(op))
    next_n: dict[str, int] = {}
    for m in M.TAG_RE.finditer(text):
        next_n[m.group(1)] = max(next_n.get(m.group(1), 0), int(m.group(2)))
    assigned: dict[tuple[str, str], int] = {}
    counts: dict[str, int] = {}
    out: list[str] = []
    pos = 0
    after_marker = False
    for start, end, label, kind, _rank in merged:
        segment = text[start:end]
        key = (label, M.value_key(M._PAGE_RE.sub(" ", segment)))
        n = assigned.get(key)
        if n is None:
            n = next_n.get(label, 0) + 1
            next_n[label] = n
            assigned[key] = n
        tag = f"[{label}_{n}]"
        between = text[pos:start]
        out.append(between.lstrip(" \t") if after_marker else between)
        if kind == "section":
            out.append(M._section_replacement(segment, tag))
            after_marker = False
        else:
            markers = M._PAGE_RE.findall(segment)
            out.append(tag + "".join(f"\n\n{m}\n\n" for m in markers))
            after_marker = bool(markers)
        counts[label] = counts.get(label, 0) + 1
        pos = end
    rest = text[pos:]
    out.append(rest.lstrip(" \t") if after_marker else rest)
    return "".join(out), dict(sorted(counts.items()))


def _check_plan(md: str, sections: list[dict], decisions: dict) -> None:
    import copy

    from gardien import masking

    reference = _legacy_build_final(md, copy.deepcopy(sections), copy.deepcopy(decisions))
    plan = masking.final_plan(md, sections, decisions)
    assert (plan.text, plan.counts) == reference
    assert masking.build_final(md, sections, decisions) == reference
    prev = -1
    for op in plan.ops:  # réunies, disjointes, balise présente dans le texte final / merged, disjoint, tag present
        assert 0 <= op.start < op.end <= len(md) and op.start >= prev
        assert op.tag in plan.text and op.kind in ("excerpt", "section")
        prev = op.end
    assert sum(plan.counts.values()) == len(plan.ops)


_CASES = sorted(name for name, fn in list(globals().items())
                if name.startswith("test_") and callable(fn) and not fn.__code__.co_argcount)


@pytest.mark.parametrize("case", _CASES)
def test_final_plan_is_build_final_on_every_case(case: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Chaque appel de build_final des cas ci-dessus : final_plan rend le même texte et les mêmes comptes que la
    copie figée de l'ancien build_final / every build_final call of the cases above: same text and counts."""
    calls: list[tuple] = []
    real = build_final

    def spy(md: str, sections: list[dict], decisions: dict) -> tuple[str, dict]:
        import copy

        calls.append((md, copy.deepcopy(sections), copy.deepcopy(decisions)))
        return real(md, sections, decisions)

    monkeypatch.setitem(globals(), "build_final", spy)
    globals()[case]()
    for md, sections, decisions in calls:
        _check_plan(md, sections, decisions)


def test_final_plan_matches_on_random_documents() -> None:
    rng = random.Random(20261129)
    words = ["diabète", "Diabète", "[PERSONNE_1]", "syndicat", "cancer", "<!-- page 2 -->", "| a | b |", "\n\n",
             "type", "2", "suivi", "Mme", "[SANTE_3]", "dépression", "de"]
    excerpts = ["diabète", "cancer", "diabète de type 2", "syndicat", "dépression", "Mme [PERSONNE_1]"]
    for _ in range(120):
        md = " ".join(rng.choice(words) for _ in range(rng.randint(5, 60)))
        cut = sorted({0, len(md), *(rng.randrange(len(md) + 1) for _ in range(rng.randint(0, 3)))})
        sections, decisions = [], {}
        for k, (a, b) in enumerate(itertools.pairwise(cut)):
            if b <= a:
                continue
            sid = f"s{k:04d}"
            findings = [F(rng.choice(["SANTE", "SYNDICAT", "RELIGION"]), rng.choice(excerpts))
                        for _ in range(rng.randint(0, 3))]
            sections.append({"id": sid, "start": a, "end": b, "findings": findings})
            decisions[sid] = {"decision": rng.choice(["mask_excerpts", "mask_section", "keep", "pending"])}
        _check_plan(md, sections, decisions)
