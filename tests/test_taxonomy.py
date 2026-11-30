"""Taxonomie : libellés des niveaux, références, table publiée / taxonomy: level labels, references, published table."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from gardien import report, risk, taxonomy

ROOT = Path(__file__).resolve().parents[1]
NNBSP = chr(0x202F)  # espace fine insécable / narrow no-break space


def _fold_reference(text: str) -> str:
    """Le repli d'origine, caractère par caractère (référence) / the original per-character fold (reference)."""
    import unicodedata

    text = text.replace(chr(0x2019), "'").replace(chr(0x02BC), "'").casefold()
    return "".join(ch for ch in unicodedata.normalize("NFD", text) if unicodedata.category(ch) != "Mn")


def test_fold_of_a_long_text_is_the_same_and_linear(monkeypatch: pytest.MonkeyPatch) -> None:
    """Revue finale (pipeline.py:535) : `unicodedata.normalize` d'un seul tenant coûte bien plus que linéaire sur un
    long texte (≈ 3 s pour 6 millions de caractères, 49 s pour 26 millions) ; le repli normalise par morceaux coupés
    avant un caractère ASCII, même résultat, y compris pour une suite de diacritiques à cheval sur une coupure. One
    NFD call on a long text costs far more than linear; the fold normalises in pieces cut before an ASCII character,
    same result, also for a combining sequence across a cut."""
    import unicodedata

    acute, grave, below = chr(0x301), chr(0x300), chr(0x316)
    chunk = taxonomy._NFD_CHUNK
    tricky = "a" * (chunk - 1) + "e" + grave + below + acute + "É" * 3 + "ß" + chr(0xFB01) + chr(0xAC00) + "x"
    long_marks = "é" * (chunk + 5) + "e" + acute * 40 + " Zéphyrine"
    for text in (tricky, long_marks, "Mme Camille Vauquelinard, née à Évreux. " * 9000, "", "ABC", "à"):
        assert taxonomy.fold(text) == _fold_reference(text)
    every = "".join(chr(cp) for cp in range(0x110000) if not 0xD800 <= cp <= 0xDFFF)
    assert taxonomy.fold(every) == _fold_reference(every)
    big = "Mme Camille Vauquelinard, née le 03/03/1985 à Évreux ; « café » crème. " * 90000  # ≈ 6,4 M caractères

    # Structurel, pas chronométré : aucun appel à `unicodedata.normalize` ne reçoit plus d'un morceau (le coût
    # super-linéaire venait du seul appel d'un seul tenant). Un seuil en secondes échouait au hasard sur un portable qui
    # ralentit sous la charge, et une comparaison de durées laissait passer la régression. Structural, not timed: no
    # normalize call receives more than one piece (the super-linear cost came from the one whole-text call); a
    # threshold in seconds failed at random on a throttling laptop, and comparing durations let the regression pass.
    class Spy:
        def __init__(self) -> None:
            self.sizes: list[int] = []

        def normalize(self, form: str, text: str) -> str:
            self.sizes.append(len(text))
            return unicodedata.normalize(form, text)

        def __getattr__(self, name: str) -> object:
            return getattr(unicodedata, name)

    spy = Spy()
    monkeypatch.setattr(taxonomy, "unicodedata", spy)
    folded = taxonomy.fold(big)
    monkeypatch.undo()
    assert folded == taxonomy.fold(big)
    # Chaque morceau s'arrête au premier caractère ASCII après _NFD_CHUNK ; ici, il en vient un après quelques
    # caractères au plus. Each piece stops at the first ASCII character after _NFD_CHUNK, here a few at most.
    assert len(spy.sizes) >= len(big) // chunk and max(spy.sizes) <= chunk + 8 and sum(spy.sizes) == len(big)


def test_level_labels_match_the_interface() -> None:
    # UX-5 : le niveau « faible » s'appelle « Risque faible » / « Low risk » partout (interface, rapport, table).
    assert taxonomy.LEVEL_LABELS["faible"] == {"fr": "Risque faible", "en": "Low risk"}
    assert set(taxonomy.LEVEL_LABELS) == {"aucun", "faible", "moyen", "eleve"}
    assert all(set(v) == {"fr", "en"} and v["fr"] and v["en"] for v in taxonomy.LEVEL_LABELS.values())
    assert "À vérifier" not in str(taxonomy.LEVEL_LABELS) and "To check" not in str(taxonomy.LEVEL_LABELS)


def test_legal_references_use_french_typography_and_have_an_english_form() -> None:
    cnil = [c for c in taxonomy.CATEGORIES if c.legal.startswith("CNIL")]
    assert len(cnil) == 4
    for c in taxonomy.CATEGORIES:
        assert " :" not in c.legal and " ;" not in c.legal, c.code
        if c.legal.startswith("CNIL"):
            assert c.legal.startswith("CNIL" + NNBSP + ": "), c.code
        english = report._category(c.code, "en")[1]
        assert NNBSP not in english and english.startswith(("GDPR ", "CNIL: ")), (c.code, english)


def test_user_visible_french_uses_the_typographic_apostrophe_c22() -> None:
    # C22 : le libellé et la définition que l'utilisateur voit (interface, rapport) prennent ’ ; `hint_fr`, lu par le
    # modèle (invite mesurée), et les indices lexicaux gardent l'apostrophe droite.
    # C22: the label and definition the user sees take ’; `hint_fr` (measured prompt) and the cues keep "'".
    for c in taxonomy.CATEGORIES:
        assert "'" not in c.label_fr, c.code
        assert c.description_fr == c.hint_fr.replace("'", "’") and "'" not in c.description_fr, c.code
    assert taxonomy.BY_CODE["MINEUR"].label_fr == "Données d’un enfant"
    assert "salaire d’une personne" in taxonomy.BY_CODE["FINANCES"].description_fr
    assert "hébergement d’urgence" in taxonomy.BY_CODE["SOCIAL"].description_fr
    assert "salaire d'une personne" in taxonomy.BY_CODE["FINANCES"].hint_fr  # invite inchangée / prompt unchanged
    assert "hébergement d'urgence" in taxonomy.BY_CODE["SOCIAL"].hint_fr
    assert f"- argent et dettes : {taxonomy.BY_CODE['FINANCES'].hint_fr}" in risk.DEVELOPER
    assert "hebergement d'urgence" in taxonomy.BY_CODE["SOCIAL"].cues  # filet lexical inchangé / cues unchanged
    assert [c.code for c in taxonomy.find_cues("Une place en hébergement d’urgence.")] == ["SOCIAL"]
    fr = {c["code"]: c for c in taxonomy.as_public_dict("fr")}
    en = {c["code"]: c for c in taxonomy.as_public_dict("en")}
    for c in taxonomy.CATEGORIES:
        assert fr[c.code]["label"] == c.label_fr and fr[c.code]["hint"] == c.description_fr, c.code
        assert en[c.code]["label"] == c.label_en and en[c.code]["hint"] == c.hint_en, c.code
        assert "'" not in fr[c.code]["label"] + fr[c.code]["hint"] + fr[c.code]["label_fr"], c.code
    assert report._category("MINEUR", "fr") == ("Données d’un enfant", "RGPD considérant 38")
    assert report._category("MINEUR", "en") == ("Data about a child", "GDPR Recital 38")


def test_published_taxonomy_table_is_up_to_date() -> None:
    # La table de docs/GOUVERNANCE.md est générée depuis le code / the docs table is generated from the code.
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        spec = importlib.util.spec_from_file_location("gen_taxonomy_table", ROOT / "tools" / "gen_taxonomy_table.py")
        assert spec is not None and spec.loader is not None
        gen = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gen)
        table = gen.render()
        assert "Risque faible / Low risk" in table and "À vérifier" not in table
        assert f"CNIL{NNBSP}: vie privée" in table
        assert "| Données d’un enfant |" in table and "Données d'un enfant" not in table  # C22
        assert "salaire d'une personne" in table  # colonne « donnée au modèle » : hint_fr tel quel / as given
        assert gen.main(["--check"]) == 0, "lancer / run: python tools/gen_taxonomy_table.py --write"
    finally:
        sys.path.remove(str(ROOT / "tools"))
