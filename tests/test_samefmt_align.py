"""Report des masques du moteur sur le texte d'un fichier (samefmt.align) / transfer of the engine's masks (align).

Données fictives. Fictitious data.
"""

from __future__ import annotations

import time

import pytest

from gardien import taxonomy
from gardien.samefmt import align
from gardien.samefmt.errors import SamefmtError
from gardien.samefmt.text import anchor_key, same_text

NBSP = chr(0xA0)
SHY = chr(0xAD)


class Slot:
    """Morceau de texte minimal (comme un w:t) / minimal text slot."""

    def __init__(self, text: str, *, accepts_tag: bool = True, locked: bool = False) -> None:
        self.text = text
        self.accepts_tag = accepts_tag
        self.locked = locked


def piece(*parts: str | None) -> align.Piece:
    """Morceaux : une chaîne = un Slot, None = une tabulation virtuelle / str = a slot, None = a virtual tab."""
    return [(None, " ") if p is None else (Slot(p), p) for p in parts]


def texts(p: align.Piece) -> list[str]:
    return [ch if slot is None else slot.text for slot, ch in p]


@pytest.mark.parametrize("s", [
    "**M. Lu***cien Marchetti*, né le 12/03/1981.",
    "| Nom | Lucien |\n| --- | --- |",
    "# Titre\n\n> citation",
    "Fait à Lyon &lt;ok.",
    f"Du{SHY}pont{NBSP}et Cie",
    "**M. [PERSONNE_1]***cien [PERSONNE_2]*, né le [DATE_1].",
    "xx[PERSONNE_1]yy et [ORG_2]",
    "",
])
def test_key_map_is_the_anchor_key_with_origins(s: str) -> None:
    key, origin = align.key_map(s)
    assert key == anchor_key(s)
    assert len(origin) == len(key)
    assert origin == sorted(origin)
    for ch, pos in zip(key, origin, strict=True):
        assert 0 <= pos < len(s)
        if ch.isalnum():
            assert ch in taxonomy.fold(s[pos]) or s[pos] == "&"


def test_find_in_document_order_on_word_boundaries() -> None:
    md = "Nom : Martin.\n\nSaint-Martinez habite ici.\n\n| Martin | 12 |\n\nMartin revient."
    a = align.Aligner(md)
    first = a.find("Martin")
    assert [md[s:e] for s, e in first] == ["Martin"] * 3
    assert first[0][0] == md.index("Martin")  # le premier après le curseur / the first after the cursor
    second = a.find("Martin")
    assert second[0][0] == md.index("| Martin") + 2  # le curseur a avancé / the cursor moved on
    assert all(md[s - 1:s] != "-" or md[s:e] == "Martin" for s, e in second)
    assert not any("Martinez" in md[s:e + 2] for s, e in first)  # jamais dans un mot / never inside a word
    assert a.find("Dupont") == []
    assert a.find("   ") == []


def test_find_ignores_markdown_marks_escapes_and_folds() -> None:
    md = "Entre **M. Lu***cien Marchetti*, ÉLÈVE \\| test."
    hits = align.Aligner(md).find("entre M. Lucien marchetti, élève | test.")
    assert len(hits) == 1
    s, e = hits[0]
    assert same_text("Entre M. Lucien Marchetti, ÉLÈVE | test.", md[s:e])


def test_find_end_covers_the_neutralised_lt() -> None:
    md = "Bonjour a &lt;b"
    (s, e), = align.Aligner(md).find("Bonjour a <b")
    assert md[s:e] == "Bonjour a &lt;b"


def test_near_orders_by_distance_and_keeps_the_cursor() -> None:
    md = " | ".join(["[PERSONNE_2]"] * 40)
    a = align.Aligner(md, max_hits=5)
    target = md.index("[PERSONNE_2]", 200)
    hits = a.near("[PERSONNE_2]", target)
    assert len(hits) == 5
    assert hits[0][0] == target
    dist = [abs(s - target) for s, _e in hits]
    assert dist == sorted(dist)
    assert a.cursor == 0


def test_masks_for_extends_to_words_and_unites_every_hit() -> None:
    md = "**M. Lu***cien Marchetti*, né le 12/03/1981."
    lu = md.index("Lu")
    mar = md.index("Marchetti")
    spans = [(lu, lu + 2, "[PERSONNE_1]"), (mar, mar + 9, "[PERSONNE_2]")]
    text = "M. Lucien Marchetti, né le 12/03/1981."
    hits = align.Aligner(md).find(text)
    repl = align.masks_for(text, hits, md, spans)
    assert repl == [(3, 9, "[PERSONNE_1]"), (10, 19, "[PERSONNE_2]")]  # « cien » ne reste pas / "cien" not left
    md2 = "| Martin |\n\nM. Martin est venu.\n\nSaint-Martin"
    m1, m2 = md2.index("Martin"), md2.index("Martin", 12)
    spans2 = [(m1, m1 + 6, "[PERSONNE_1]"), (m2, m2 + 6, "[PERSONNE_3]")]
    hits2 = align.Aligner(md2, max_hits=64).find("Martin")
    assert len(hits2) == 3
    assert align.masks_for("Martin", hits2, md2, spans2) == [(0, 6, "[PERSONNE_1]")]
    assert align.masks_for("Martin", [hits2[2]], md2, spans2) == []


def test_masks_for_leaves_only_a_removal_for_a_span_from_the_previous_unit() -> None:
    md = "Jean\n\nDupont est là."
    spans = [(0, 12, "[PERSONNE_1]")]  # plage à cheval sur deux paragraphes / span across two paragraphs
    hits = align.Aligner(md).find("Dupont est là.")
    assert align.masks_for("Dupont est là.", hits, md, spans) == [(0, 6, "")]
    assert align.masks_for("Jean", align.Aligner(md).find("Jean"), md, spans) == [(0, 4, "[PERSONNE_1]")]


def test_merge_repl_keeps_first_tag_and_prefers_a_tag_over_removal() -> None:
    assert align.merge_repl([(5, 9, "[B_1]"), (0, 6, "[A_1]"), (12, 14, "")]) == [(0, 9, "[A_1]"), (12, 14, "")]
    assert align.merge_repl([(0, 4, ""), (2, 6, "[A_1]")]) == [(0, 6, "[A_1]")]


def test_rewrite_piece_tag_in_first_slot_others_lose_chars() -> None:
    p = piece("M. Lu", "cien Marchetti", ", né.")
    align.rewrite_piece(p, [(3, 9, "[PERSONNE_1]"), (10, 19, "[PERSONNE_2]")])
    assert texts(p) == ["M. [PERSONNE_1]", " [PERSONNE_2]", ", né."]
    assert align.piece_text(p) == "M. [PERSONNE_1] [PERSONNE_2], né."


def test_rewrite_piece_keeps_virtual_chars_and_skips_tagless_slots() -> None:
    p = piece("Jean", None, "Dupont", " et")
    align.rewrite_piece(p, [(0, 11, "[PERSONNE_1]")])
    assert texts(p) == ["[PERSONNE_1]", " ", "", " et"]
    q: align.Piece = [(Slot("1", accepts_tag=False), "1"), (Slot("2 rue"), "2 rue")]
    align.rewrite_piece(q, [(0, 7, "[ADRESSE_1]")])
    assert texts(q) == ["", "[ADRESSE_1]"]
    lone: align.Piece = [(Slot("12", accepts_tag=False), "12")]
    with pytest.raises(SamefmtError) as err:
        align.rewrite_piece(lone, [(0, 2, "[NUM_1]")])
    assert err.value.code == "file_positions"


def test_rewrite_piece_sets_xml_space_on_word_text() -> None:
    from lxml import etree

    t = etree.Element(align.W_T)
    t.text = "Jean Dupont"
    p: align.Piece = [(t, t.text)]
    align.rewrite_piece(p, [(0, 4, "[PERSONNE_1]")])
    assert t.text == "[PERSONNE_1] Dupont"
    assert t.get(align.XML_SPACE) == "preserve"


def test_covers_locked() -> None:
    p: align.Piece = [(Slot("Page "), "Page "), (Slot("Dupont", accepts_tag=False, locked=True), "Dupont")]
    assert align.covers_locked(p, [(5, 11, "[PERSONNE_1]")])
    assert not align.covers_locked(p, [(0, 4, "[X_1]")])
    assert not align.covers_locked(piece("a", None, "b"), [(0, 3, "[X_1]")])


def test_span_index_overlap_and_projection() -> None:
    idx = align.SpanIndex([(10, 20, "[A_1]"), (0, 4, "[B_1]"), (30, 31, "[C_1]")])
    assert idx.overlapping(3, 12) == [(0, 4, "[B_1]"), (10, 20, "[A_1]")]
    assert idx.overlapping(20, 30) == []
    assert idx.project(5) == 5 + (5 - 4)
    assert idx.project(25) == 25 + 1 - 5


def test_hidden_values_masks_only_values_never_shown_in_clear() -> None:
    source = "Mme Rose Martin écrit. La société Martin Frères SA répond."
    protected = "Mme [PERSONNE_1] écrit. La société Martin Frères SA répond."
    spans = [(4, 15, "[PERSONNE_1]")]
    hv = align.HiddenValues(source, protected, spans)
    assert hv.masks("Signé : Rose Martin") == [(8, 19, "[PERSONNE_1]")]
    assert hv.masks("Martin Frères SA") == []  # protected_md le montre / protected_md shows it
    assert hv.masks("rose_martin@exemple.fr")[0][2] == "[PERSONNE_1]"


def _transfer(source: str, protected: str, spans: list) -> align.Transfer:
    return align.Transfer(source, protected, spans)


def test_transfer_masks_anchors_and_counts_unread() -> None:
    source = "Bonjour Jean Dupont.\n\n| Dupont | 06 12 34 56 78 |"
    protected = "Bonjour [PERSONNE_1].\n\n| [PERSONNE_2] | [TEL_1] |"
    j = source.index("Jean")
    d2 = source.index("Dupont", j + 10)
    t = source.index("06")
    spans = [(j, j + 11, "[PERSONNE_1]"), (d2, d2 + 6, "[PERSONNE_2]"), (t, t + 14, "[TEL_1]")]
    tr = _transfer(source, protected, spans)
    p1 = piece("Bonjour Jean ", "Dupont.")
    anchors = tr.place(p1)
    assert texts(p1) == ["Bonjour [PERSONNE_1]", "."]
    assert anchors is not None and same_text(align.piece_text(p1), protected[anchors[0][0]:anchors[0][1]])
    p2 = piece("Dupont")
    a2 = tr.place(p2)
    assert texts(p2) == ["[PERSONNE_2]"]
    assert a2 is not None and protected[a2[0][0]:a2[0][1]] == "[PERSONNE_2]"
    p3 = piece("Texte jamais lu par le convertisseur")
    assert tr.place(p3) is None
    assert texts(p3) == [""]
    assert tr.unread == 1
    assert tr.place(piece("   ")) is None


def test_transfer_ambiguous_unit_gets_hidden_values() -> None:
    source = "Paul Durand signe.\n\nNote : voir Paul Durand.\n\nNote : voir Paul Durand."
    protected = "[PERSONNE_1] signe.\n\nNote : voir [PERSONNE_1].\n\nNote : voir Paul Durand."
    spans = [(0, 11, "[PERSONNE_1]"), (source.index("Paul", 20), source.index("Paul", 20) + 11, "[PERSONNE_1]")]
    tr = _transfer(source, protected, spans)
    p = piece("Note : voir Paul Durand.")
    anchors = tr.place(p)
    assert align.piece_text(p) == "Note : voir [PERSONNE_1]."  # union des deux endroits / union of both places
    assert anchors is not None and tr.ambiguous == 1


def test_transfer_refuses_a_span_without_tag_or_a_locked_field() -> None:
    with pytest.raises(SamefmtError) as err:
        _transfer("Jean Dupont", "[PERSONNE_1]", [(0, 11, "")])
    assert err.value.code == "file_positions"
    with pytest.raises(SamefmtError) as err:
        _transfer("Jean", "[PERSONNE_1]", [(0, 40, "[PERSONNE_1]")])
    assert err.value.code == "file_positions"
    tr = _transfer("Page Dupont", "Page [PERSONNE_1]", [(5, 11, "[PERSONNE_1]")])
    locked: align.Piece = [(Slot("Page "), "Page "), (Slot("Dupont", accepts_tag=False, locked=True), "Dupont")]
    with pytest.raises(SamefmtError) as err:
        tr.place(locked)
    assert err.value.code == "file_positions"


def test_transfer_refuses_text_it_cannot_anchor() -> None:
    tr = _transfer("Jean et Marie\n\nJean et Marie", "[PERSONNE_1] et Marie\n\nJean et [PERSONNE_2]",
                   [(0, 4, "[PERSONNE_1]"), (23, 28, "[PERSONNE_2]")])
    with pytest.raises(SamefmtError) as err:
        tr.place(piece("Jean et Marie"))
    assert err.value.code == "file_unchecked_text"  # jamais une fuite : un refus / never a leak: a refusal


def test_placeholders_are_lower_case_and_never_tags() -> None:
    from gardien.masking import TAG_RE

    for lang in ("fr", "en"):
        for kind in ("image", "chart", "object", "math", "diagram"):
            text = align.placeholder_text(kind, lang)
            assert text.startswith("[") and text == text.lower() and not TAG_RE.search(text)
    assert align.placeholder_text("image", "fr") == "[image retirée]"
    assert align.placeholder_text("math", "en") == "[equation removed]"


def test_aligner_stays_linear_on_many_units() -> None:
    lines = [f"Paragraphe {i} : le comité a examiné la demande numéro {i * 7} et rendu un avis."
             for i in range(6000)]
    md = "\n\n".join(lines)
    a = align.Aligner(md)
    t0 = time.perf_counter()
    for line in lines:
        assert a.find(line)
    assert time.perf_counter() - t0 < 5.0
