"""Nom de famille dans sa propre mise en forme Word (revue, engine.py:823) / surname in its own Word formatting.

Convention française courante : « Mme Camille **PETIT** », nom de famille en gras (ou en italique) dans sa propre
« run » Word. Le Markdown du convertisseur garde ces marques ; les règles de noms du moteur les prenaient pour une
coupure : seul le prénom était masqué, le nom de famille restait en clair dans la version protégée et chaque export,
sans avertissement. A common French convention puts the surname in bold in its own Word run; the engine's name rules
took the marks as a break: only the given name was masked.

Données fictives ; vrai moteur, vrai bac à sable, faux analyseur / fictitious data; real engine and sandbox.
"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest

from _core_support import FakeAnalyzer, use_tmp_home
from gardien.engine import ENGINE, TAG_RE, _unemphasized
from gardien.events import EventBus
from gardien.pipeline import Pipeline
from gardien.settings import Settings
from gardien.store import Library

SURNAMES = ("PETIT", "VAUQUELINARD", "Ballandier", "FONTAINE")


@pytest.mark.parametrize("form", [
    "Dossier suivi par Mme Camille **{s}** depuis mars.",
    "Dossier suivi par Camille **{s}** depuis mars.",
    "Dossier suivi par Mme **Camille** *{s}* depuis mars.",
    "| Nom | **{s}** Camille |",
    "Signé : Camille **{s}**",
    "Monsieur Julien _{s}_ est adhérent.",
])
def test_a_surname_in_bold_or_italics_is_masked_with_the_given_name(form: str) -> None:
    for surname in SURNAMES:
        text = form.format(s=surname)
        res = ENGINE.anonymize(text, Settings())
        assert surname.lower() not in res.text.lower(), (text, res.text)
        assert "[PERSONNE_1]" in res.text
        # Les positions indexent le texte d'origine et couvrent le nom / spans index the original and cover the name.
        assert any(surname in text[s["start"]:s["end"]] for s in res.spans), (text, res.spans)
        # Emphase gardée : aucune marque ajoutée ; seules partent, par paires, une marque qui fermait dans le nom et
        # celle qui rouvrait / emphasis kept: no mark added; only a closing mark inside the name and the one reopening
        # go, in pairs.
        bare = TAG_RE.sub("", res.text)
        for mark in "*_":
            lost = text.count(mark) - bare.count(mark)
            assert lost >= 0 and lost % 2 == 0, (text, res.text)
        assert "****" not in res.text, (text, res.text)


def test_emphasis_is_kept_around_the_tag() -> None:
    res = ENGINE.anonymize("Dossier de Mme Camille **PETIT** reçu.", Settings())
    assert res.text == "Dossier de Mme **[PERSONNE_1]** reçu."
    res = ENGINE.anonymize("**Mme Camille Fictive** a été reçue.", Settings())
    assert res.text == "**Mme [PERSONNE_1]** a été reçue."


def test_marks_closing_and_reopening_inside_a_name_cancel_out() -> None:
    """Revue finale (engine.py:820) : un prénom et un nom en gras chacun (l'espace entre eux non gras, courant dans
    Word) donnaient « Mme ****[PERSONNE_1]**** », que les versions texte seul Word et PDF imprimaient tels quels.
    Given name and surname each in bold gave four stars on each side, printed as is by the text-only Word and PDF."""
    cases = {
        "Mme **Camille** **Vauquelinard** est suivie.": "Mme **[PERSONNE_1]** est suivie.",
        "Entretien avec *Laurent* ***Ballandier***, agent.": "Entretien avec ***[PERSONNE_1]***, agent.",
        "Mme **Camille** *Vauquelinard* est suivie.": "Mme **[PERSONNE_1]** est suivie.",
        "M. **Hugo DURANDEAU** (DSI) confirme.": "M. **[PERSONNE_1]** (DSI) confirme.",
    }
    for text, expected in cases.items():
        res = ENGINE.anonymize(text, Settings())
        assert res.text == expected, (text, res.text)
        assert "Vauquelinard" not in res.text and "Ballandier" not in res.text


def test_underscores_inside_words_and_tags_are_never_emphasis() -> None:
    for text in ("camille_fictive@exemple.fr", "[PERSONNE_1]", "fichier_2026_v3", "a*b"):
        assert _unemphasized(text) == (text, None), text
    plain, origin = _unemphasized("Mme Camille **PETIT**, _note_")
    assert plain == "Mme Camille PETIT, note" and origin is not None
    assert [origin(i) for i in range(len(plain))][12:17] == [14, 15, 16, 17, 18]
    res = ENGINE.anonymize("Écrire à camille_fictive@exemple.fr ou __init__.", Settings())
    assert res.text == "Écrire à [EMAIL_1] ou __init__."


def test_a_rebuilt_text_that_differs_from_the_engine_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    """Au moindre écart avec la sortie du moteur, la détection sur le texte tel quel (jamais un texte deviné) / on any
    gap with the engine's output, detection on the text as is."""
    from gardien import engine

    monkeypatch.setattr(engine, "_with_emphasis", lambda *a, **k: None)
    res = ENGINE.anonymize("Dossier de Mme Camille **PETIT** reçu.", Settings())
    assert res.text == ENGINE._detect(ENGINE.anonymizer(Settings()), "Dossier de Mme Camille **PETIT** reçu.")[0].text


def _letter() -> bytes:
    import docx

    d = docx.Document()
    d.add_heading("Compte rendu d'entretien", level=1)
    for civ, given, sur, rest in (("Mme ", "Camille ", "PETIT", " a été reçue le 3 mars au sujet de son diabète."),
                                  ("Monsieur ", "Julien ", "VAUQUELINARD", " est adhérent du syndicat Solidaires."),
                                  ("Mme ", "Zéphyrine ", "Ballandier", " a confirmé le rendez-vous.")):
        p = d.add_paragraph()
        p.add_run(civ + given)
        run = p.add_run(sur)
        run.bold = True
        p.add_run(rest)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


@pytest.fixture
def pipe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    home = use_tmp_home(tmp_path, monkeypatch)
    library = Library(home / "lib")
    p = Pipeline(library, ENGINE, FakeAnalyzer(), EventBus(maxsize=100000), settings_loader=lambda: Settings(),
                 maintenance=False)
    try:
        yield p
    finally:
        p.shutdown()
        library.close()


def _text(data: bytes) -> str:
    if data[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            return "\n".join(z.read(n).decode("utf-8", "replace") for n in z.namelist())
    if data[:5] == b"%PDF-":
        from pypdf import PdfReader

        return "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages)
    return data.decode("utf-8", "replace")


def test_bold_surname_run_reaches_no_export(pipe: Pipeline) -> None:
    doc_id = pipe.import_bytes(_letter(), "entretien.docx")
    pipe.wait(doc_id, until="analyzed", timeout=180)
    pipe.wait(doc_id, until="file", timeout=180)
    detail = pipe.detail(doc_id)
    for surname in ("PETIT", "VAUQUELINARD", "Ballandier"):
        assert surname not in detail["protected_markdown"], detail["protected_markdown"]
    assert detail["file_export"]["state"] == "ready", detail["file_export"]
    for fmt in ("md", "txt", "docx", "pdf", "file"):
        out = _text(pipe.export(doc_id, fmt)[0])
        for surname in ("PETIT", "VAUQUELINARD", "Ballandier"):
            assert surname not in out, (fmt, surname)
    original = pipe.original(doc_id)
    assert original is not None
    for span in original["spans"]:
        assert original["markdown"][span["start"]:span["end"]].strip(), span
