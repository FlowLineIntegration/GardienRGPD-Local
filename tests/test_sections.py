"""Découpage en passages / splitting into passages (unit + property tests)."""

from __future__ import annotations

import random
import re

import pytest

from gardien.sections import HARD_MAX, PAGE_RE, SOFT_MAX, split_sections, strip_page_markers

TAG_RE = re.compile(r"\[[A-Z][A-Z0-9_]*[A-Z0-9]_[1-9][0-9]{0,6}\]")


def check_invariants(md: str) -> list:
    """Invariants du contrat (§4) / contract invariants."""
    sections = split_sections(md)
    prev_end = 0
    covered = bytearray(len(md))
    markers = [(m.start(), m.end(), int(m.group(1))) for m in PAGE_RE.finditer(md)]
    for i, s in enumerate(sections):
        assert s.index == i and s.id == f"s{i + 1:04d}"
        assert 0 <= s.start < s.end <= len(md)
        assert s.start >= prev_end, "chevauchement / overlap"
        prev_end = s.end
        assert len(s.text) <= HARD_MAX, (len(s.text), s.start, s.end)
        body = strip_page_markers(md[s.start:s.end])
        if s.text != body:  # morceau de tableau : en-tête répété / table chunk: repeated header
            assert s.text.endswith(body)
            header = s.text[:-len(body)]
            assert header.lstrip().startswith("|") and header.endswith("\n")
            assert md[s.start:s.end].lstrip().startswith("|")
        assert s.text.strip()
        assert not PAGE_RE.search(s.text)
        before = [n for (ms, _me, n) in markers if ms <= s.start]
        assert s.page == (before[-1] if before else None)
        for k in range(s.start, s.end):
            covered[k] = 1
    # Couverture : tout caractère visible hors marqueur est dans un passage / coverage of visible characters.
    in_marker = bytearray(len(md))
    for ms, me, _n in markers:
        for k in range(ms, me):
            in_marker[k] = 1
    for k, ch in enumerate(md):
        if not ch.isspace() and not in_marker[k]:
            assert covered[k], f"caractère non couvert / uncovered char at {k}: {md[max(0, k - 20):k + 20]!r}"
    # Jamais une balise coupée / never a split tag.
    for m in TAG_RE.finditer(md):
        inside = [s for s in sections if s.start < m.end() and m.start() < s.end]
        assert len(inside) <= 1 and all(s.start <= m.start() and m.end() <= s.end for s in inside)
    return sections


def test_empty_and_blank_documents() -> None:
    assert split_sections("") == []
    assert split_sections("  \n\n\t\n") == []
    assert split_sections("<!-- page 1 -->\n\n<!-- page 2 -->") == []


def test_headings_start_sections_and_heading_in_effect() -> None:
    md = "# Titre\n\nUn paragraphe.\n\n## Partie B\n\nAutre paragraphe.\n\nEncore.\n"
    secs = check_invariants(md)
    assert [s.heading for s in secs] == ["Titre", "Partie B"]
    assert secs[0].text == "# Titre\n\nUn paragraphe."
    assert secs[1].text == "## Partie B\n\nAutre paragraphe.\n\nEncore."
    assert md[secs[1].start:secs[1].end] == secs[1].text


def test_paragraphs_merge_up_to_soft_max() -> None:
    para = "Phrase de remplissage sans donnée personnelle. " * 4  # ≈ 190 caractères
    md = "\n\n".join(para.strip() for _ in range(12))
    secs = check_invariants(md)
    assert len(secs) > 1
    assert all(len(s.text) <= SOFT_MAX for s in secs)
    assert all(len(s.text) > SOFT_MAX / 2 for s in secs[:-1])  # bien remplis / well filled


def test_long_paragraph_is_cut_at_sentence_ends_never_in_a_tag() -> None:
    sentence = "Le dossier de [PERSONNE_1] a été transmis au service le mardi suivant pour étude. "
    md = (sentence * 60).strip()  # ≈ 5 000 caractères, un seul paragraphe / one paragraph
    secs = check_invariants(md)
    assert len(secs) >= 4
    for s in secs[:-1]:
        assert s.text.endswith("."), s.text[-30:]
        assert 200 <= len(s.text) <= HARD_MAX


def test_paragraph_without_any_space_is_hard_cut_outside_tags() -> None:
    md = ("x" * 1590) + "[PERSONNE_12]" + ("y" * 3000)
    secs = check_invariants(md)
    assert len(secs) >= 3
    assert any("[PERSONNE_12]" in s.text for s in secs)


def test_big_table_is_chunked_with_header_repeated() -> None:
    header = "| Nom | Commentaire |\n| --- | --- |"
    rows = [f"| [PERSONNE_{i}] | Ligne de commentaire numéro {i} sans donnée sensible particulière |"
            for i in range(1, 80)]
    md = "# Liste\n\n" + header + "\n" + "\n".join(rows) + "\n\nFin.\n"
    secs = check_invariants(md)
    chunks = [s for s in secs if "| Nom | Commentaire |" in s.text]
    assert len(chunks) >= 3
    for s in chunks:
        assert s.text.startswith("| Nom | Commentaire |\n| --- | --- |") or s.text.startswith("# Liste")
    repeated = [s for s in chunks if s.text != strip_page_markers(md[s.start:s.end])]
    assert repeated, "au moins un morceau répète l'en-tête / at least one chunk repeats the header"
    for s in repeated:
        assert md[s.start:s.end].startswith("| [PERSONNE_")  # positions sur ses lignes / own rows only
    assert secs[-1].text == "Fin."


def test_small_table_merges_like_a_paragraph() -> None:
    md = "Avant.\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n\nAprès.\n"
    secs = check_invariants(md)
    assert len(secs) == 1 and "| 1 | 2 |" in secs[0].text


def test_page_markers_tracked_and_removed() -> None:
    md = ("<!-- page 1 -->\n\nCompte rendu\nPremière page.\n\n<!-- page 2 -->\n\n" + ("Texte de la page deux. " * 50)
          + "\n\n<!-- page 3 -->\n\nDernière page.")
    secs = check_invariants(md)
    assert secs[0].page == 1
    assert {s.page for s in secs} >= {1, 2}
    assert all("<!--" not in s.text for s in secs)
    assert secs[-1].page in (2, 3)


def test_page_marker_inline_and_pipes_without_separator() -> None:
    md = "Début <!-- page 4 --> suite.\n\n| pas | un tableau |\n| vraiment |\n"
    secs = check_invariants(md)
    assert secs[0].text.startswith("Début  suite.")


def test_fenced_code_is_not_parsed() -> None:
    md = "Texte.\n\n```\n# pas un titre\n\n| a | b |\n```\n\nSuite.\n"
    secs = check_invariants(md)
    assert all(s.heading is None for s in secs)
    assert "# pas un titre" in secs[0].text


def test_lists_and_crlf_from_converters() -> None:
    docx_like = ("# Compte rendu de réunion\r\n\r\nRéunion du comité, présents : Mme [PERSONNE_1] et M. [PERSONNE_2]."
                 "\r\n\r\n## Points abordés\r\n\r\n- Premier point sur le budget.\r\n- Second point : arrêt maladie de "
                 "Mme [PERSONNE_1] depuis mars.\r\n\r\n| Nom | Téléphone |\r\n| --- | --- |\r\n| [PERSONNE_2] | "
                 "[TEL_1] |\r\n")
    secs = check_invariants(docx_like)
    assert [s.heading for s in secs] == ["Compte rendu de réunion", "Points abordés"]
    assert "arrêt maladie" in secs[1].text and "| [PERSONNE_2] |" in secs[1].text


def test_eml_and_html_like_output() -> None:
    md = ("- De : [PERSONNE_1] <[EMAIL_1]>\n- À : [PERSONNE_2] <[EMAIL_2]>\n- Objet : Mon dossier\n\nBonjour,\n\n"
          "Voici mon dossier.")
    secs = check_invariants(md)
    assert len(secs) == 1 and secs[0].heading is None


# --- Propriétés sur des documents aléatoires / properties on random documents -------------------------------------

WORDS = ("le", "dossier", "de", "[PERSONNE_1]", "a", "été", "transmis", "au", "service", "[EMAIL_2]", "pour", "étude",
         "suivi", "mardi", "Lyon", "éléments", "[NIR_1]", "mais", "aussi", "œuvre", "ça")


def _sentence(rng: random.Random) -> str:
    words = [rng.choice(WORDS) for _ in range(rng.randint(3, 25))]
    return " ".join(words).capitalize() + rng.choice([".", ".", "!", "?", "…", ";", ""])


def _block(rng: random.Random) -> str:
    kind = rng.random()
    if kind < 0.12:
        return "#" * rng.randint(1, 6) + " " + _sentence(rng)
    if kind < 0.2:
        return f"<!-- page {rng.randint(1, 40)} -->"
    if kind < 0.3:
        cols = rng.randint(1, 4)
        head = "| " + " | ".join(f"C{i}" for i in range(cols)) + " |\n|" + " --- |" * cols
        rows = ["| " + " | ".join(_sentence(rng) for _ in range(cols)) + " |" for _ in range(rng.randint(0, 60))]
        return "\n".join([head, *rows])
    if kind < 0.36:
        return "\n".join("- " + _sentence(rng) for _ in range(rng.randint(1, 30)))
    if kind < 0.4:
        return "```\n" + "\n".join(_sentence(rng) for _ in range(rng.randint(1, 10))) + "\n```"
    if kind < 0.45:
        return "".join(rng.choice("abcdef[]_-") for _ in range(rng.randint(100, 4000)))
    if kind < 0.5:
        return " ".join(_sentence(rng) for _ in range(rng.randint(30, 200)))  # très long / very long
    return " ".join(_sentence(rng) for _ in range(rng.randint(1, 8)))


@pytest.mark.parametrize("seed", range(120))
def test_random_documents_respect_the_contract(seed: int) -> None:
    rng = random.Random(seed)
    seps = ["\n\n", "\n\n", "\n", "\n\n\n", "\r\n\r\n", " \n\n"]
    md = rng.choice(["", "\n", "  "]) + "".join(_block(rng) + rng.choice(seps) for _ in range(rng.randint(0, 25)))
    check_invariants(md)
