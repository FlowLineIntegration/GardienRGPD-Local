"""Titre du document vérifié à l'import contre le texte masqué (revue critique, fuite du titre) / document title
checked at import against the masked text (critic review, title leak).

Le titre vient du nom du fichier, masqué par un passage du moteur à part : un nom que le texte masque partout pouvait
y rester en clair, puis sortir dans le PDF en texte seul (corps et /Title), le Word, le rapport HTML/JSON, chaque nom
de fichier exporté et ce que le serveur MCP rend à Claude. The title comes from the file name, masked by a separate
engine run: a name the text masks everywhere could stay in clear in it and leave through every outbound surface.

Données fictives ; GARDIEN_HOME temporaire ; vrai moteur, vrai bac à sable, faux analyseur.
Fictitious data; temporary GARDIEN_HOME; real engine, real sandbox, fake analyser.
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path

import pytest

from _core_support import FakeAnalyzer, make_docx, make_pdf, make_xlsx, use_tmp_home
from gardien import mcp_server, taxonomy
from gardien.engine import ENGINE
from gardien.events import EventBus
from gardien.pipeline import Pipeline, protect_title
from gardien.settings import Settings
from gardien.store import Library

VAUQUELINARD = "M. Julien Vauquelinard a été entendu le 3 mars. M. Vauquelinard confirme sa déclaration."
CAMILLE = "Mme Camille Fictive est suivie depuis mars. Mme Fictive confirme le rendez-vous."


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    home = use_tmp_home(tmp_path, monkeypatch)
    library = Library(home / "lib")
    pipe = Pipeline(library, ENGINE, FakeAnalyzer(), EventBus(maxsize=100000), settings_loader=lambda: Settings(),
                    maintenance=False)
    try:
        yield pipe, mcp_server.Gardien(pipe)
    finally:
        pipe.shutdown()
        library.close()


def _zip_text(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return "\n".join(z.read(n).decode("utf-8", "replace") for n in z.namelist())


def _pdf_text(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data), strict=True)
    title = (reader.metadata or {}).get("/Title") or ""
    return str(title) + "\n" + "\n".join(page.extract_text() or "" for page in reader.pages)


def _outbound(pipe: Pipeline, gardien: mcp_server.Gardien, doc_id: str) -> str:
    """Tout ce qui sort de l'application pour ce document : noms et contenus des exports (le PDF relu, corps et
    /Title), titre proposé à l'export, titres publics, réponses MCP / everything leaving the application."""
    parts: list[str] = []
    detail = pipe.detail(doc_id)
    parts.append(detail["export_title"])
    for fmt in ("md", "txt", "html", "json", "docx", "pdf"):
        data, name, _mime = pipe.export(doc_id, fmt)
        parts.append(name)
        if fmt == "docx":
            parts.append(_zip_text(data))
        elif fmt == "pdf":
            parts.append(_pdf_text(data))
        else:
            parts.append(data.decode("utf-8"))
    if detail["file_export"]["state"] == "ready":
        data, name, _mime = pipe.export(doc_id, "file")
        parts += [name, _zip_text(data) if data[:2] == b"PK" else data.decode("utf-8", "replace")]
    parts += [pipe.public_title(doc_id, "fr"), pipe.public_title(doc_id, "en")]
    listing = gardien.list_documents(None, 100)
    parts.append(mcp_server._list_text(listing))
    page = gardien.get_anonymized(doc_id, 1)
    parts += [page.title, mcp_server._page_text(page)]
    assessment = gardien.assess_gdpr_risk(doc_id, 0)
    parts += [assessment.title, mcp_server._risk_text(assessment), json.dumps(assessment.model_dump())]
    return "\n".join(parts)


def _ready(pipe: Pipeline, data: bytes, name: str) -> str:
    doc_id = pipe.import_bytes(data, name)
    assert pipe.wait(doc_id, until="ready", timeout=180)["status"] in ("ready", "queued", "analyzing", "analyzed")
    pipe.wait(doc_id, until="analyzed", timeout=180)
    pipe.wait(doc_id, until="file", timeout=180)
    return doc_id


def _absent(word: str, text: str) -> bool:
    return taxonomy.fold(word) not in taxonomy.fold(text)


def test_pdf_named_after_a_person_the_title_run_misses(env) -> None:
    """« Signalement Vauquelinard.pdf » : le passage du titre laisse le nom, le texte le masque partout. Le PDF en
    texte seul est l'export principal d'une source PDF / the title run leaves the name, the text masks it everywhere."""
    pipe, gardien = env
    assert "Vauquelinard" in ENGINE.anonymize_title("Signalement Vauquelinard.pdf", Settings())  # le trou / the gap
    doc_id = _ready(pipe, make_pdf([["Rapport d'audition", VAUQUELINARD]]), "Signalement Vauquelinard.pdf")
    detail = pipe.detail(doc_id)
    assert "Vauquelinard" not in detail["protected_markdown"]
    assert detail["title"] == "Signalement [PERSONNE_1].pdf"  # la balise du texte / the text's tag
    assert pipe.library.get_internal(doc_id)["title_state"] == "masked"
    out = _outbound(pipe, gardien, doc_id)
    assert _absent("Vauquelinard", out)
    assert "Signalement [PERSONNE_1] - version protégée.pdf" in out
    assert _absent("Vauquelinard", json.dumps(pipe.library.journal_list(), ensure_ascii=False))


def test_odt_named_after_a_person_keeps_no_surname(env) -> None:
    """« Dossier Camille Fictive.odt » : le passage du titre ne masquait que le prénom ; « Fictive », masqué partout
    dans le texte, restait dans le titre, donc dans le PDF, le Word, le rapport et les noms de fichiers / the title
    run masked the first name only; the surname stayed in the title."""
    from samefmt_odf_docs import simple_odt

    pipe, gardien = env
    assert "Fictive" in ENGINE.anonymize_title("Dossier Camille Fictive.odt", Settings())
    doc_id = _ready(pipe, simple_odt(f"<text:p>{CAMILLE}</text:p>"), "Dossier Camille Fictive.odt")
    detail = pipe.detail(doc_id)
    assert "Fictive" not in detail["protected_markdown"] and detail["file_export"]["state"] == "ready"
    # Une seule personne, une seule balise : celle du texte (plus deux numérotations mêlées) / one person, one tag:
    # the text's (no longer two numberings mixed).
    assert detail["title"] == "Dossier [PERSONNE_1].odt", detail["title"]
    out = _outbound(pipe, gardien, doc_id)
    assert _absent("Fictive", out) and _absent("Camille", out)


# Le texte ne nomme la personne qu'une fois, en entier : le nom du fichier n'en garde qu'une partie (revue de la
# vérification du titre). The text names the person only once, in full; the file name holds only part of it.
ONCE = "M. Julien Vauquelinard a été entendu le 3 mars. Il est suivi pour un diabète depuis 2019."


def test_surname_alone_in_the_file_name_is_masked(env) -> None:
    """Nom de famille seul, initiale, ordre inverse, capitales, soulignés : le titre ne garde aucun mot d'un nom que
    le texte masque (le texte ne dit jamais « M. Vauquelinard » seul) / surname alone, initial, reversed order,
    capitals, underscores: the title keeps no word of a name the text masks."""
    pipe, gardien = env
    expected = {"Entretien Vauquelinard.docx": "Entretien [PERSONNE_1].docx",
                "VAUQUELINARD Julien - bilan.docx": "[PERSONNE_1] - bilan.docx",
                "CR_Vauquelinard_Julien.docx": "CR_[PERSONNE_1].docx",
                "J. Vauquelinard.docx": "[PERSONNE_1].docx"}  # zone du passage du titre jointe / title span joined
    for name, title in expected.items():
        doc_id = _ready(pipe, make_docx("Compte rendu", [ONCE]), name)
        detail = pipe.detail(doc_id)
        assert "Vauquelinard" not in detail["protected_markdown"]
        assert (detail["title"], pipe.library.get_internal(doc_id)["title_state"]) == (title, "masked"), name
        assert _absent("Vauquelinard", _outbound(pipe, gardien, doc_id)), name
    doc_id = _ready(pipe, make_pdf([["Audition", ONCE]]), "Entretien Vauquelinard.pdf")
    assert pipe.detail(doc_id)["title"] == "Entretien [PERSONNE_1].pdf"
    pdf_title = _pdf_text(pipe.export(doc_id, "pdf")[0])
    assert _absent("Vauquelinard", pdf_title) and "Entretien [PERSONNE_1]" in pdf_title
    pasted = pipe.import_text(ONCE, title="Note Vauquelinard")
    pipe.wait(pasted, until="ready", timeout=60)
    assert pipe.detail(pasted)["title"] == "Note [PERSONNE_1]"


def test_title_half_masked_by_the_title_run_is_rebuilt_from_the_file_name(env) -> None:
    """« Planning Hugo Martin-Leclerc.xlsx » : le passage du titre ne masquait que « Hugo Martin », la cellule est
    masquée en entier ; « -Leclerc » restait dans chaque nom d'export, le /Title du PDF et les rapports. Le titre est
    désormais recomposé depuis le nom du fichier. The title run masked only "Hugo Martin", the cell is masked whole;
    the title is now rebuilt from the file name."""
    pipe, gardien = env
    assert "Leclerc" in ENGINE.anonymize_title("Planning Hugo Martin-Leclerc.xlsx", Settings())  # le trou / the gap
    rows = [["Nom", "Service"], ["Hugo Martin-Leclerc", "DSI"], ["Zéphyrine Ballandier", "RH"]]
    doc_id = _ready(pipe, make_xlsx(rows), "Planning Hugo Martin-Leclerc.xlsx")
    detail = pipe.detail(doc_id)
    assert "Leclerc" not in detail["protected_markdown"] and detail["file_export"]["state"] == "ready"
    assert detail["title"] == "Planning [PERSONNE_1].xlsx", detail["title"]
    assert _absent("Leclerc", _outbound(pipe, gardien, doc_id))
    csv = "Nom;Service\r\nHugo Martin-Leclerc;DSI\r\nZéphyrine Ballandier;RH\r\n".encode()
    for name in ("Planning Hugo Martin-Leclerc.csv", "Liste Ballandier.csv"):
        doc_id = _ready(pipe, csv, name)
        detail = pipe.detail(doc_id)
        assert re.fullmatch(r"(Planning|Liste) \[PERSONNE_\d\]\.csv", detail["title"]), detail["title"]
        assert _absent("Leclerc", _outbound(pipe, gardien, doc_id)) and _absent("Ballandier", detail["title"])


def test_a_name_found_only_in_the_file_name_never_takes_a_body_tag(env) -> None:
    """« Bilan Camille.docx » dont le texte ne parle que de M. Vauquelinard ([PERSONNE_1]) : le prénom du titre
    prend le numéro suivant, jamais [PERSONNE_1], qui désignerait à tort la personne du texte / a name found only in
    the file name takes the next number, never the tag of the text's person."""
    pipe, gardien = env
    doc_id = _ready(pipe, make_docx("Compte rendu", [ONCE]), "Bilan Camille.docx")
    detail = pipe.detail(doc_id)
    assert "[PERSONNE_1]" in detail["protected_markdown"] and "[PERSONNE_2]" not in detail["protected_markdown"]
    assert detail["title"] == "Bilan [PERSONNE_2].docx"
    assert _absent("Camille", _outbound(pipe, gardien, doc_id))
    # Plus de deux numérotations dans un même titre / never two numberings in one title.
    doc_id = _ready(pipe, make_docx("Compte rendu", [CAMILLE]), "Dossier Camille Fictive.docx")
    assert pipe.detail(doc_id)["title"] == "Dossier [PERSONNE_1].docx"


def test_protect_title_rebuilds_from_the_name_and_the_title_run() -> None:
    """Règles de la recomposition, sans moteur : mots d'une personne, zones du passage du titre, numéros / rules of
    the rebuild, without the engine: person words, title-run spans, numbers."""
    ref = "Mme [PERSONNE_1] a été reçue. M. [PERSONNE_2] confirme. Tél. [TEL_1]. Rue des Lilas."
    values = ["Camille Fictive", "Julien Vauquelinard", "06 98 76 54 32", "Lilas"]
    tags = {"Camille Fictive": "[PERSONNE_1]", "Julien Vauquelinard": "[PERSONNE_2]",
            "06 98 76 54 32": "[TEL_1]", "Lilas": "[ADRESSE_1]"}

    def run(stem: str, *found: tuple[str, str]) -> list[dict]:
        out = []
        for text, tag in found:
            start = stem.index(text)
            out.append({"start": start, "end": start + len(text), "tag": tag, "label": tag[1:].rsplit("_", 1)[0]})
        return out

    # Le passage du titre n'a masqué que le prénom / the title run masked the given name only.
    stem = "Suivi Camille Fictive"
    assert protect_title(stem + ".xlsx", values, tags, ref, run(stem, ("Camille", "[PERSONNE_1]"))) == (
        "Suivi [PERSONNE_1].xlsx", "masked")
    # Mots d'une personne, dans tous les ordres / person words, in any order.
    for name, out in (("Dossier Fictive.docx", "Dossier [PERSONNE_1].docx"),
                      ("FICTIVE-camille.docx", "[PERSONNE_1].docx"),
                      ("Courrier Mme Fictive.docx", "Courrier Mme [PERSONNE_1].docx"),
                      ("Vauquelinard_Camille.docx", "[PERSONNE_2]_[PERSONNE_1].docx")):
        assert protect_title(name, values, tags, ref, []) == (out, "masked"), name
    # Un mot que le texte montre en clair n'est pas cherché / a word the text shows in clear is not sought.
    assert protect_title("Lilas.docx", values, tags, ref, []) == ("Lilas.docx", "clear")
    # Zone propre au titre : numéro après ceux du texte, le même pour la même valeur / title-only span: the number
    # after the text's, the same for the same value.
    stem = "Bilan Zoé et Zoé"
    spans = [{"start": 6, "end": 9, "tag": "[PERSONNE_1]", "label": "PERSONNE"},
             {"start": 13, "end": 16, "tag": "[PERSONNE_2]", "label": "PERSONNE"}]
    assert protect_title(stem + ".docx", values, tags, ref, spans) == ("Bilan [PERSONNE_3] et [PERSONNE_3].docx",
                                                                       "clear")
    # Zone du titre pour une valeur du texte : la balise du texte / title span on a text value: the text's tag.
    stem = "Appel 06 98 76 54 32"
    assert protect_title(stem + ".docx", values, tags, ref, run(stem, ("06 98 76 54 32", "[TEL_1]"))) == (
        "Appel [TEL_1].docx", "masked")
    # Mot partagé par deux personnes, seul dans le titre : titre neutre / a word two persons share, alone: neutral.
    shared = ["Camille Fictive", "Laurent Fictive"]
    shared_tags = {"Camille Fictive": "[PERSONNE_1]", "Laurent Fictive": "[PERSONNE_2]"}
    assert protect_title("Famille Fictive.docx", shared, shared_tags, ref, []) == ("document.docx", "neutral")
    assert protect_title("Laurent Fictive.docx", shared, shared_tags, ref, []) == ("[PERSONNE_2].docx", "masked")
    # Zone du passage du titre hors du nom, ou sans libellé lisible : titre neutre / span off the name, or without
    # a readable label: neutral title.
    assert protect_title("Note.docx", values, tags, ref, [{"start": 2, "end": 40, "tag": None, "label": "X"}]) == (
        "document.docx", "neutral")
    assert protect_title("Note Zoé.docx", values, tags, ref, [{"start": 5, "end": 8, "tag": None, "label": "?"}]) \
        == ("document.docx", "neutral")


def test_spreadsheet_named_after_a_masked_cell(env) -> None:
    pipe, gardien = env
    doc_id = _ready(pipe, make_xlsx([["Nom", "Prénom"], ["Vauquelinard", "Julien"]]), "Liste Vauquelinard.xlsx")
    detail = pipe.detail(doc_id)
    assert "Vauquelinard" not in detail["protected_markdown"]
    assert re.fullmatch(r"Liste \[PERSONNE_\d\]\.xlsx", detail["title"]), detail["title"]
    assert _absent("Vauquelinard", _outbound(pipe, gardien, doc_id))


def test_a_name_shown_in_clear_by_the_text_stays_in_the_title(env) -> None:
    """Rien de plus que le texte : un mot que la version protégée montre en clair reste dans le titre / nothing more
    than the text: a word the protected version shows in clear stays in the title."""
    pipe, _gardien = env
    doc_id = _ready(pipe, make_docx("Compte rendu", ["Réunion du service le 3 mars."]), "Compte rendu.docx")
    assert pipe.detail(doc_id)["title"] == "Compte rendu.docx"
    assert pipe.library.get_internal(doc_id)["title_state"] == "clear"
    assert pipe.detail(doc_id)["export_title"] == "Compte rendu.docx"


def test_pasted_text_title_is_checked_too(env) -> None:
    pipe, _gardien = env
    titled = pipe.import_text(VAUQUELINARD, title="Note Vauquelinard")
    plain = pipe.import_text(VAUQUELINARD)
    for doc_id in (titled, plain):
        pipe.wait(doc_id, until="ready", timeout=60)
    assert pipe.detail(titled)["title"] == "Note [PERSONNE_1]"
    states = {d: pipe.library.get_internal(d)["title_state"] for d in (titled, plain)}
    assert states == {titled: "masked", plain: "clear"}
    assert pipe.detail(plain)["export_title"].startswith(("Texte collé du ", "Pasted text "))


def test_unknown_masked_values_give_the_neutral_title(env, monkeypatch: pytest.MonkeyPatch) -> None:
    """Tableur dont la capture a échoué : valeurs masquées inconnues, donc titre neutre (au moindre doute) /
    spreadsheet whose capture failed: unknown masked values, so the neutral title (when in doubt)."""
    from gardien.samefmt.sheets import capture

    pipe, _gardien = env
    monkeypatch.setattr(capture, "engine_ok", lambda: False)
    doc_id = _ready(pipe, make_xlsx([["Nom"], ["Durandeau"]]), "Compte rendu.xlsx")
    assert pipe.detail(doc_id)["title"] == "document.xlsx"
    assert pipe.library.get_internal(doc_id)["title_state"] == "neutral"


def test_older_document_without_a_checked_title_is_neutral_outside(env) -> None:
    """Document d'avant cette version (ou import en cours) : titre jamais vérifié. L'application le montre encore,
    mais hors de l'application (exports, noms de fichiers, rapport, PDF, Claude) seul le titre neutre sort.
    Document from before this version: title never checked. The app still shows it, but only the neutral title
    leaves the application."""
    pipe, gardien = env
    doc_id = _ready(pipe, make_docx("Audition", [VAUQUELINARD]), "audition.docx")
    pipe.library.update(doc_id, title="Signalement Vauquelinard.docx", title_state=None)
    detail = pipe.detail(doc_id)
    assert detail["title"] == "Signalement Vauquelinard.docx"  # vue locale / local view
    assert detail["export_title"] == "document"
    out = _outbound(pipe, gardien, doc_id)
    assert _absent("Vauquelinard", out)
    for fmt, suffix in (("md", "version protégée.md"), ("pdf", "version protégée.pdf"),
                        ("json", "rapport RGPD.json"), ("file", "version protégée.docx")):
        assert pipe.export(doc_id, fmt)[1] == f"document - {suffix}"
    assert json.loads(pipe.export(doc_id, "json")[0])["document"]["title"] == "document"
    assert {d.document_id: d.title for d in gardien.list_documents(None, 10).documents}[doc_id] == "document"
    assert gardien.list_documents("Vauquelinard", 10).documents == []  # la recherche ne révèle rien / reveals nothing


def test_mcp_page_while_converting_shows_the_public_title(env) -> None:
    """Pendant la lecture, le titre n'est pas encore vérifié : Claude reçoit le titre neutre / while reading, the
    title is not checked yet: Claude gets the neutral title."""
    pipe, gardien = env
    doc_id = _ready(pipe, make_docx("Audition", [VAUQUELINARD]), "audition.docx")
    pipe.library.update(doc_id, status="converting", title="Signalement Vauquelinard.docx", title_state=None)
    page = gardien.page(doc_id, 1)
    assert page.status == "converting" and page.title == "document"
    assert _absent("Vauquelinard", mcp_server._page_text(page))
    pipe.library.update(doc_id, status="ready")


def test_sheet_tags_cover_pieces_of_a_cell() -> None:
    """Morceau de cellule masqué : sa balise est connue (le titre n'est plus neutre pour autant), rien au moindre
    doute / a masked piece of a cell gets its tag; nothing when in doubt."""
    from gardien.pipeline import _tagged_parts

    assert _tagged_parts("Contact : Hugo Martin-Leclerc, DSI", "Contact : [PERSONNE_1], DSI") == [
        ("Hugo Martin-Leclerc", "[PERSONNE_1]")]
    assert _tagged_parts("Camille Fictive 06 98 76 54 32", "[PERSONNE_1] [TEL_1]") == []  # littéral sans lettre
    assert _tagged_parts("Appel de Camille Fictive", "Appel de [PERSONNE_1]") == [("Camille Fictive", "[PERSONNE_1]")]
    assert _tagged_parts("Autre texte", "Appel de [PERSONNE_1]") == []
    assert _tagged_parts("Né en 1980", "Né en [ANNEE]") == []  # balise sans numéro / tag without a number


def test_cells_holding_several_people_mask_each_surname_in_the_title(env) -> None:
    """Revue finale (pipeline.py:563) : une cellule qui nomme plusieurs personnes, ou un nom et son téléphone, séparés
    par une ponctuation seule (« A, B », « A / B », « A (06…) ») : aucun morceau n'avait de balise, le nom de famille
    seul restait en clair dans le titre (/Title du PDF, chaque nom d'export, le fichier dans son format, MCP). Cells
    naming several people split by punctuation only: no piece had a tag, the surname alone stayed in the title."""
    pipe, gardien = env
    rows = [["Date", "Participants", "Sujet"],
            ["03/03/2026", "Julien Vauquelinard, Zéphyrine Ballandier", "Budget"],
            ["10/03/2026", "Julien Vauquelinard, Hugo Durandeau", "Planning"],
            ["17/03/2026", "Zéphyrine Ballandier / Hugo Durandeau", "Bilan"]]
    csv = ("Date;Participants;Sujet\r\n" + "\r\n".join(";".join(r) for r in rows[1:]) + "\r\n").encode()
    phones = make_xlsx([["Contact", "Service"], ["Julien Vauquelinard (06 12 34 56 78)", "DSI"],
                        ["Zéphyrine Ballandier (06 98 76 54 32)", "RH"]])
    for data, name, surname in ((make_xlsx(rows), "Réunions Vauquelinard.xlsx", "Vauquelinard"),
                                (make_xlsx(rows), "Suivi Ballandier.xlsx", "Ballandier"),
                                (csv, "Réunions Vauquelinard.csv", "Vauquelinard"),
                                (phones, "Annuaire Vauquelinard.xlsx", "Vauquelinard")):
        doc_id = _ready(pipe, data, name)
        detail = pipe.detail(doc_id)
        assert surname not in detail["protected_markdown"], name
        assert re.fullmatch(r"\w+ \[PERSONNE_\d\]\.(xlsx|csv)", detail["title"]), (name, detail["title"])
        assert pipe.library.get_internal(doc_id)["title_state"] == "masked", name
        assert _absent(surname, _outbound(pipe, gardien, doc_id)), name


def test_sheet_tags_cut_at_punctuation_when_no_piece_holds_it() -> None:
    from gardien.pipeline import _tagged_parts

    assert _tagged_parts("Julien Vauquelinard, Zéphyrine Ballandier", "[PERSONNE_1], [PERSONNE_2]") == [
        ("Julien Vauquelinard", "[PERSONNE_1]"), ("Zéphyrine Ballandier", "[PERSONNE_2]")]
    assert _tagged_parts("Zéphyrine Ballandier / Hugo Durandeau", "[PERSONNE_2] / [PERSONNE_3]") == [
        ("Zéphyrine Ballandier", "[PERSONNE_2]"), ("Hugo Durandeau", "[PERSONNE_3]")]
    assert _tagged_parts("Julien Vauquelinard (06 12 34 56 78)", "[PERSONNE_1] ([TEL_1])") == [
        ("Julien Vauquelinard", "[PERSONNE_1]"), ("06 12 34 56 78", "[TEL_1]")]
    # La virgule qui coupe est aussi dans un morceau : coupe douteuse, rien / the cutting comma is in a piece too.
    assert _tagged_parts("Vauquelinard, Julien, Ballandier", "[PERSONNE_1], [PERSONNE_2]") == []
    assert _tagged_parts("Julien Vauquelinard Zéphyrine Ballandier", "[PERSONNE_1] [PERSONNE_2]") == []


def test_values_without_a_tag_give_the_neutral_title() -> None:
    """Revue finale (pipeline.py:458) : quand les balises du moteur ne se relient pas à ses zones (SPANS_WARNING,
    toutes les balises inconnues), aucun mot de la personne n'était cherché ; le nom de famille seul restait en clair.
    Une valeur à balise inconnue est désormais cherchée mot par mot, et un mot trouvé donne le titre neutre. When the
    engine's tags cannot be linked to its spans, no word of the person was sought; a value with an unknown tag is now
    sought word by word, and a word found gives the neutral title."""
    ref = "# Suivi\n\nM. [PERSONNE_1] a été reçu le 3 mars. Il est suivi pour un diabète.\n\nFin de la note."
    values = ["Julien Vauquelinard", "Julien Vauquelinard"]
    for name in ("Note Vauquelinard.md", "VAUQUELINARD julien.txt", "Note_Julien.md"):
        assert protect_title(name, values, {}, ref, []) == ("document" + Path(name).suffix, "neutral"), name
    assert protect_title("Note de suivi.md", values, {}, ref, []) == ("Note de suivi.md", "clear")
    # Un morceau de cellule sans balise, à côté d'une personne connue : neutre aussi / an untagged cell piece too.
    assert protect_title("Suivi Ballandier.xlsx", ["Julien Vauquelinard", "Zéphyrine Ballandier"],
                         {"Julien Vauquelinard": "[PERSONNE_1]"}, "| [PERSONNE_1], [PERSONNE_2] |", []) == (
        "document.xlsx", "neutral")


def test_markdown_note_whose_comment_names_the_person(env) -> None:
    """Le déclencheur de SPANS_WARNING trouvé par la revue : un commentaire HTML qui nomme la personne, que le
    nettoyage de sortie du moteur retire / the SPANS_WARNING trigger found by the review: an HTML comment naming the
    person, removed by the engine's output sanitiser."""
    pipe, gardien = env
    body = ("# Suivi\n\nM. Julien Vauquelinard a été reçu le 3 mars. Il est suivi pour un diabète.\n\n"
            "<!-- rappeler Julien Vauquelinard avant vendredi -->\n\nFin de la note.\n")
    for name in ("Note Vauquelinard.md", "Note Vauquelinard.txt"):
        doc_id = _ready(pipe, body.encode(), name)
        detail = pipe.detail(doc_id)
        assert "Vauquelinard" not in detail["protected_markdown"]
        assert pipe.library.get_internal(doc_id)["title_state"] in ("masked", "neutral"), name
        assert _absent("Vauquelinard", _outbound(pipe, gardien, doc_id)), name


def test_a_surname_glued_to_another_word_is_masked() -> None:
    """Revue finale (pipeline.py:371) : un nom collé à un autre mot (« JulienVauquelinard », « CR-VauquelinardJ »,
    « Vauquelinard2026 ») n'était jamais cherché. Les jointures collées sont ouvertes (minuscule puis majuscule,
    lettre et chiffre) ; un mot d'une personne d'au moins 4 lettres encore collé donne le titre neutre, sauf si le
    texte montre le mot plus long en clair. A name glued to another word was never sought; glued joints are opened,
    and a person word still glued gives the neutral title unless the text shows the longer word in clear."""
    ref = "M. [PERSONNE_1] a été entendu le 3 mars. Il est suivi pour un diabète depuis 2019. Le marché est clos."
    values = ["Julien Vauquelinard", "Marc Durandeau"]
    tags = {"Julien Vauquelinard": "[PERSONNE_1]", "Marc Durandeau": "[PERSONNE_2]"}
    expected = {"JulienVauquelinard.docx": ("[PERSONNE_1].docx", "masked"),
                "CR-VauquelinardJ.docx": ("CR-[PERSONNE_1]J.docx", "masked"),
                "Bilan Vauquelinard2026.docx": ("Bilan [PERSONNE_1]2026.docx", "masked"),
                "CRVauquelinard.docx": ("CR[PERSONNE_1].docx", "masked"),
                "crvauquelinardj.docx": ("document.docx", "neutral"),
                "dossiervauquelinard.pdf": ("document.pdf", "neutral"),
                # « marc » dans « Marché », que le texte montre en clair : rien à masquer / shown in clear.
                "Marché public 2026.docx": ("Marché public 2026.docx", "clear"),
                "McDonald.docx": ("McDonald.docx", "clear")}
    for name, result in expected.items():
        assert protect_title(name, values, tags, ref, []) == result, name


def test_a_title_span_longer_than_a_word_of_the_text_is_another_person() -> None:
    """Revue finale (pipeline.py:493) : « Dossier Léa Vauquelinard.docx » dont le texte ne nomme que le père
    (« M. Julien Vauquelinard », [PERSONNE_1]) devenait « Dossier [PERSONNE_1].docx » : la fille prenait la balise du
    père. Une zone du passage du titre plus longue qu'un mot du texte prend un nouveau numéro ; une initiale de la même
    personne (« J. Vauquelinard ») garde sa balise. A title span longer than a word of the text gets a new number; an
    initial of the same person keeps its tag."""
    ref = "M. [PERSONNE_1] a été reçu le 3 mars au sujet de la scolarité de sa fille."
    values, tags = ["Julien Vauquelinard"], {"Julien Vauquelinard": "[PERSONNE_1]"}

    def span(stem: str, text: str) -> list[dict]:
        start = stem.index(text)
        return [{"start": start, "end": start + len(text), "tag": "[PERSONNE_1]", "label": "PERSONNE"}]

    for stem, found, out in (("Dossier Léa Vauquelinard", "Léa Vauquelinard", "Dossier [PERSONNE_2]"),
                             ("Dossier Camille Vauquelinard", "Camille Vauquelinard", "Dossier [PERSONNE_2]"),
                             ("Dossier J. Vauquelinard", "J. Vauquelinard", "Dossier [PERSONNE_1]"),
                             ("Dossier M. Vauquelinard", "M. Vauquelinard", "Dossier [PERSONNE_1]"),
                             ("Dossier Julien Vauquelinard", "Julien Vauquelinard", "Dossier [PERSONNE_1]")):
        assert protect_title(stem + ".docx", values, tags, ref, span(stem, found)) == (out + ".docx", "masked"), stem
    # Une valeur entière du texte garde sa balise quand le passage du titre déborde sur un mot voisin / a whole value
    # of the text keeps its tag when the title run spills over a neighbouring word.
    stem = "Courrier_Camille_Dubreuil-Martin"
    assert protect_title(stem + ".txt", ["Camille Dubreuil-Martin"], {"Camille Dubreuil-Martin": "[PERSONNE_1]"},
                         "Je soussignée Mme [PERSONNE_1].", span(stem, stem)) == ("[PERSONNE_1].txt", "masked")
    # Deux mots du nom retrouvés : la même personne, même si le passage du titre déborde / two words of the name
    # found: the same person, even when the title run spills over.
    stem = "Courrier_Camille_Dubreuil"
    assert protect_title(stem + ".txt", ["Camille Dubreuil-Martin"], {"Camille Dubreuil-Martin": "[PERSONNE_1]"},
                         "Je soussignée Mme [PERSONNE_1].", span(stem, stem)) == ("[PERSONNE_1].txt", "masked")
    # Un seul mot commun (le prénom) et un autre nom : une autre personne / one shared word and another name.
    stem = "CR_Camille_Dubreuil"
    assert protect_title(stem + ".docx", ["Camille Fictive"], {"Camille Fictive": "[PERSONNE_1]"},
                         "Réunion avec Mme [PERSONNE_1].", span(stem, "Camille_Dubreuil")) == (
        "CR_[PERSONNE_2].docx", "masked")


def test_title_check_folds_the_protected_text_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """Revue finale (pipeline.py:535) : le titre repliait deux fois tout le texte protégé, marques Markdown retirées
    (≈ 3 s pour 60 000 lignes). Il est replié une fois ; les marques ne sont retirées que des lignes qui contiennent
    un mot cherché. The title check folded the whole protected text twice; it is folded once, and marks are removed
    only from the lines holding a sought word."""
    from gardien.samefmt import text as sftext

    lines = [f"| {i} | [PERSONNE_{i % 500 + 1}] | Valbonne | {i % 7} |" for i in range(40000)]
    lines[123] = "| 123 | Julien Ballandier en clair | Valbonne | 1 |"
    ref = "\n".join(lines)
    values = ["Zéphyrine Vauquelinard", "Julien Ballandier"]
    tags = {"Zéphyrine Vauquelinard": "[PERSONNE_1]", "Julien Ballandier": "[PERSONNE_2]"}
    folds: list[int] = []
    strips: list[int] = []
    real_fold, real_strip = taxonomy.fold, sftext.strip_md
    monkeypatch.setattr(taxonomy, "fold", lambda t: (folds.append(len(t)), real_fold(t))[1])
    monkeypatch.setattr(sftext, "strip_md", lambda t: (strips.append(len(t or "")), real_strip(t))[1])
    assert protect_title("Liste Vauquelinard Ballandier.xlsx", values, tags, ref, []) == (
        "Liste [PERSONNE_1] Ballandier.xlsx", "masked")
    assert sum(1 for n in folds if n >= len(ref)) == 1
    assert max(strips) < 200  # jamais tout le texte, seulement la ligne qui montre le nom / one line only


def test_protect_title_rules() -> None:
    ref = "M. [PERSONNE_1] a été entendu. Réunion du service, rue des Lilas."
    values = ["Julien Vauquelinard", "Vauquelinard", "Hélène Garnier"]
    tags = {"Julien Vauquelinard": "[PERSONNE_1]", "Vauquelinard": "[PERSONNE_1]", "Hélène Garnier": "[PERSONNE_2]"}
    assert protect_title("Signalement Vauquelinard.pdf", values, tags, ref) == ("Signalement [PERSONNE_1].pdf",
                                                                                "masked")
    # Séparateurs et marques d'un nom de fichier : jamais deux mots collés / file-name separators and marks.
    assert protect_title("Rapport~Vauquelinard_2024.pdf", values, tags, ref) == (
        "Rapport~[PERSONNE_1]_2024.pdf", "masked")
    assert protect_title("dossier HELENE-garnier.docx", values, tags, ref) == ("dossier [PERSONNE_2].docx", "masked")
    # Un mot que le texte montre en clair reste / a word the text shows in clear stays.
    assert protect_title("Lilas Vauquelinard.pdf", ["Lilas"], {}, ref) == ("Lilas Vauquelinard.pdf", "clear")
    # Balise inconnue, ou balises illisibles : titre neutre / unknown tag, or unreadable tags: neutral title.
    assert protect_title("Signalement Vauquelinard.pdf", values, {}, ref) == ("document.pdf", "neutral")

    def broken() -> dict:
        raise RuntimeError("Vauquelinard")

    assert protect_title("Note Vauquelinard", values, broken, ref) == ("document", "neutral")
    assert protect_title("Vauquelinard.pdf", values, tags, ref) == ("[PERSONNE_1].pdf", "masked")
    assert protect_title("Sans rapport.pdf", values, tags, ref) == ("Sans rapport.pdf", "clear")
