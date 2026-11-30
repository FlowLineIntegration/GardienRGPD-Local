"""Exports et rapport imprimable / exports and printable report."""

from __future__ import annotations

import html
import json
import re

import pytest

from gardien import report
from gardien.engine import TABULAR_WARNING

NNBSP = chr(0x202F)  # espace fine insécable / narrow no-break space
XSS = "<script>alert('x')</script>"


def _pdf_fonts() -> bool:
    """Une police Windows est-elle là pour le PDF ? / is a Windows font available for the PDF?"""
    from gardien import pdfexport

    try:
        pdfexport.choose_fonts()
    except pdfexport.PdfExportError:
        return False
    return True


def sample_doc(**over) -> dict:
    doc = {
        "id": "d_0123456789", "title": f"Bulletin_[PERSONNE_1] {XSS}.pdf", "kind": "pdf", "source": "app",
        "created_at": "2026-11-29T10:00:00.000Z", "updated_at": "2026-11-29T10:05:00.000Z", "size_bytes": 2048,
        "pages": 2, "chars": 1500, "status": "analyzed", "risk": "eleve", "identifiers_masked": 7,
        "sensitive_sections": 2, "pending_decisions": 1, "original_available": True, "original_expires_at": None,
        "error": None, "progress": None,
        "settings": {"mode": "fort", "countries": ["FR"]},
        "protection": {"mode": "fort", "countries": ["FR"], "disable": [], "always_mask_terms": 2,
                       "never_mask_terms": 0},
        "entities": [{"label": "PERSONNE", "count": 4, "fr": "Nom d'une personne", "en": "A person's name"},
                     {"label": "NIR", "count": 1, "fr": "Numéro de sécurité sociale", "en": "Social security number"}],
        "explain": [{"tag": "[PERSONNE_1]", "rule": "FR_NAMES", "reason": "name_lexicon", "count": 3},
                    {"left_in_clear": "codes", "rule": "ID_CODE", "reason": "mode_essentiel", "count": 1},
                    {"kept": "ORG", "rule": "ORGANIZATIONS", "reason": "company_policy", "count": 1}],
        "warnings": ["Texte de mauvaise qualité (OCR probable) : détection dégradée / Low-quality text (likely OCR)"],
        "dropped": {"metadata": 2},
        "protected_markdown": f"<!-- page 1 -->\n\n# Note\n\n[PERSONNE_1] souffre d'un diabète secret.\n\n"
                              f"<!-- page 2 -->\n\n## Titre {XSS}\n\nIl a des dettes de [PERSONNE_1] {XSS}.",
        "final_markdown": f"<!-- page 1 -->\n\n# Note\n\n**[PERSONNE_1]** souffre d'un [SANTE_1].\n\n"
                          f"<!-- page 2 -->\n\n## Titre {XSS}\n\nIl a des dettes de [PERSONNE_1] {XSS}.",
        "final_counts": {"SANTE": 1},
        "sections": [
            {"id": "s0001", "index": 0, "start": 0, "end": 10, "text": "x", "heading": "Note", "page": 1,
             "level": "eleve", "analyzed": True, "ok": True, "decision": "mask_excerpts",
             "recommended": "mask_excerpts", "note": None,
             "findings": [{"category": "SANTE", "level": "eleve", "excerpt": "diabète secret", "verified": True,
                           "reason": "Raison masquée confidentielle", "source": "modele"}]},
            {"id": "s0002", "index": 1, "start": 10, "end": 20, "text": "y", "heading": f"Titre {XSS}", "page": 2,
             "level": "moyen", "analyzed": True, "ok": False, "decision": "keep", "recommended": "mask_excerpts",
             "note": f"Je garde {XSS}",
             "findings": [{"category": "FINANCES", "level": "moyen", "excerpt": f"dettes de [PERSONNE_1] {XSS}",
                           "verified": True, "reason": f"Il parle de dettes {XSS}", "source": "modele"},
                          {"category": "SANTE", "level": "faible", "excerpt": "malade", "verified": False,
                           "reason": "Indice lexical", "source": "indice"}]},
            {"id": "s0003", "index": 2, "start": 20, "end": 30, "text": "z", "heading": None, "page": 2,
             "level": "aucun", "analyzed": True, "ok": True, "decision": None, "recommended": None, "note": None,
             "findings": []},
        ],
        "analysis": {"state": "done", "done": 3, "total": 3, "started_at": "2026-11-29T10:01:00.000Z",
                     "finished_at": "2026-11-29T10:02:00.000Z", "duration_ms": 61234, "model": "olala-mini-q5",
                     "prompt_version": "risque-1.0"},
        "versions": {"app": "1.0.0", "gdprguardian": "1.0.2", "native": True, "model_file": "Olala.gguf",
                     "model_sha256": "ab" * 32, "prompt_version": "risque-1.0", "taxonomy_version": "1.0",
                     "fork_commit": "55c22dca0c987f247c21b427c3b3a09e1a28187f"},
        "generated_at": "2026-11-29T11:00:00.000Z",
    }
    doc.update(over)
    return doc


def test_html_is_escaped_self_contained_and_printable() -> None:
    data, name, mime = report.export(sample_doc(), "html")
    page = data.decode("utf-8")
    assert mime.startswith("text/html") and name.endswith(" - rapport RGPD.html")
    assert "<script" not in page.lower() and "&lt;script&gt;" in page
    assert not re.search(r"""(?:src|href)\s*=\s*["']?(?:https?:)?//""", page, re.I)
    assert "http://" not in page and "https://" not in page and "<link" not in page.lower()
    assert "@page" in page and "size:A4" in page and "#c23c00" in page
    assert "Rapport RGPD" in page and "Première barrière, pas une certification" in page
    assert '<span class="tag">[PERSONNE_1]</span>' in page
    for word in ("conforme RGPD", "garanti", "certifié", "zéro fuite"):
        assert word not in page
    assert "Je garde &lt;script&gt;" in page  # note de l'utilisateur échappée / user note escaped


def test_html_withholds_what_the_final_version_masks() -> None:
    page = report.render_html(sample_doc())
    assert "diabète secret" not in page and "Raison masquée confidentielle" not in page
    assert "Retiré du rapport" in page
    assert "dettes de" in page  # passage gardé : l'extrait reste / kept passage: excerpt stays
    assert "Extrait non retrouvé" in page and "Analyse impossible pour ce passage" in page
    assert "Passage 3" not in page  # passage sans signalement absent / passage without findings left out


def test_french_typography() -> None:
    nnbsp = chr(0x202F)
    assert report.french_typography("Note : « oui » ; vraiment ? Non !") == \
        f"Note{nnbsp}: «{nnbsp}oui{nnbsp}»{nnbsp}; vraiment{nnbsp}? Non{nnbsp}!"
    assert report.french_typography("10:30 http://x") == "10:30 http://x"
    page = report.render_html(sample_doc())
    assert f"vérifiables{nnbsp};" in page and f"Décision</b>{nnbsp}: " in page
    assert "’" in page and "d'abord" not in page  # apostrophe typographique / typographic apostrophe


def test_html_embeds_fonts_when_available() -> None:
    page = report.render_html(sample_doc())
    if report._font_css():
        assert "data:font/woff2;base64," in page and "GR Sans" in page


def test_html_english() -> None:
    page = report.render_html(sample_doc(), "en")
    assert '<html lang="en">' in page and "GDPR report" in page and "A first barrier, not a certification" in page
    assert "Low-quality text (likely OCR)" in page
    assert "CNIL: highly personal data" in page and "GDPR Art. 9" in page and "RGPD art. 9" not in page
    assert 'content:"GDPR Guardian Local · GDPR report"' in page


def test_warnings_are_in_the_report_language_only_c20() -> None:
    # C20 : un avertissement « fr / en » (coupé au premier « / ») n'est montré que dans la langue du rapport ; un
    # avertissement sans « / » est gardé entier. "fr / en" warnings in the report's language only; others whole.
    whole = "Remarque interne sans traduction"
    doc = sample_doc(warnings=[TABULAR_WARNING, whole])
    fr_half, en_half = TABULAR_WARNING.split(" / ", 1)
    assert fr_half.startswith(f"Tableur{NNBSP}: ") and en_half.startswith("Spreadsheet: ")
    for lang, shown, hidden in (("fr", fr_half, en_half), ("en", en_half, fr_half)):
        page = report.export(doc, "html", lang=lang)[0].decode("utf-8")
        assert f"<li>{html.escape(shown)}</li>" in page and f"<li>{whole}</li>" in page, lang
        assert html.escape(hidden) not in page and html.escape(TABULAR_WARNING) not in page, lang
        payload = json.loads(report.export(doc, "json", lang=lang)[0])
        assert payload["language"] == lang and payload["warnings"] == [shown, whole], lang
        for fmt in ("md", "txt"):  # le texte du document seul, sans avertissement / the document text only
            body = report.export(doc, fmt, lang=lang)[0].decode("utf-8")
            assert hidden not in body and TABULAR_WARNING not in body, (lang, fmt)
    # Le côté français prend la typographie française, l'anglais reste tel quel / French side gets French spacing.
    assert report.warning_text("Texte illisible : relisez / Unreadable text: check it", "fr") == \
        f"Texte illisible{NNBSP}: relisez"
    assert report.warning_text("Texte illisible : relisez / Unreadable text: check it", "en") == \
        "Unreadable text: check it"
    assert report.warning_text("Seul / ", "en") == "Seul /" and report.warning_text(" / only", "fr") == "/ only"
    assert report.warning_text("a / b / c", "en") == "b / c"  # premier « / » seulement / first " / " only


def test_html_without_analysis_or_decisions() -> None:
    doc = sample_doc(final_markdown=None, final_counts={}, sections=[], risk=None,
                     analysis={"state": "unavailable", "done": 0, "total": 0, "started_at": None,
                               "finished_at": None, "duration_ms": None, "model": None, "prompt_version": None})
    page = report.render_html(doc)
    assert "Analyse du sens non réalisée" in page and "Non évalué" in page
    assert "Aucune décision prise" in page


def test_json_is_machine_readable_and_never_the_original() -> None:
    data, name, mime = report.export(sample_doc(), "json")
    payload = json.loads(data)
    assert mime.startswith("application/json") and name.endswith(".json")
    assert payload["format"] == "gardien-rgpd-report" and payload["document"]["risk"] == "eleve"
    assert payload["identifiers"][0]["label"] == "PERSONNE"
    assert payload["left_in_clear_by_mode"] == {"codes": 1} and payload["kept_by_policy"] == {"ORG": 1}
    assert [p["section_id"] for p in payload["passages"]] == ["s0001", "s0002"]
    masked = payload["passages"][0]
    assert masked["findings"][0]["excerpt"] is None and masked["findings"][0]["excerpt_withheld"]
    assert masked["heading"] is None
    assert "protected_markdown" not in json.dumps(payload) and "souffre" not in json.dumps(payload)
    assert payload["versions"]["model_sha256"] == "ab" * 32


def test_text_exports_prefer_the_final_version() -> None:
    data, name, mime = report.export(sample_doc(), "md")
    assert data.decode() == sample_doc()["final_markdown"] and name.endswith(" - version finale.md")
    assert mime.startswith("text/markdown")
    data, name, _ = report.export(sample_doc(final_markdown=None), "txt")
    text = data.decode()
    assert "--- page 1 ---" in text and "# Note" not in text and "Note" in text and "\r\n" in text
    assert name.endswith(" - version protégée.txt")
    data, _, _ = report.export(sample_doc(), "txt")
    assert "**" not in data.decode()


def test_filenames_are_windows_safe() -> None:
    for title in ('a<b>c:"d"/e\\f|g?h*.pdf', "   .pdf", "Bulletin_[PERSONNE_1].pdf", ""):
        name = report.safe_filename(title, " - rapport RGPD.html")
        assert not re.search(r'[<>:"/\\|?*]', name) and name.endswith(".html") and not name.startswith(" ")
    assert report.safe_filename("Bulletin_[PERSONNE_1].pdf", ".md") == "Bulletin_[PERSONNE_1].md"


def test_unknown_format() -> None:
    for fmt in ("exe", "file", "", "DOCX"):  # « file » : construit par Pipeline.export / built by Pipeline.export
        with pytest.raises(ValueError):
            report.export(sample_doc(), fmt)  # type: ignore[arg-type]
    assert report.export(sample_doc(), "docx")[2] == report.MIME["docx"]


def test_export_formats_is_the_single_list() -> None:
    assert report.EXPORT_FORMATS == ("md", "txt", "html", "json", "file", "docx", "pdf")
    assert report.MIME["docx"] == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    assert report.MIME["pdf"] == "application/pdf"
    assert set(report.MIME) == set(report.EXPORT_FORMATS) - {"file"}  # « file » : le type de son format / its type


def test_file_name_says_which_version_in_the_settings_language() -> None:
    doc = sample_doc(title="Note de [PERSONNE_1].pdf")
    assert report.file_name(doc, "docx") == "Note de [PERSONNE_1] - version finale.docx"
    assert report.file_name(doc, "xlsx", "en") == "Note de [PERSONNE_1] - final version.xlsx"
    assert report.file_name(doc, ".PPTX", "fr", final=False) == "Note de [PERSONNE_1] - version protégée.pptx"
    protected = sample_doc(title="Note de [PERSONNE_1].pdf", final_markdown=None)
    assert report.file_name(protected, "odt") == "Note de [PERSONNE_1] - version protégée.odt"
    assert report.file_name(protected, "ods", "en") == "Note de [PERSONNE_1] - protected version.ods"
    # C10 : un titre qui répète un texte masqué devient « document » / a title repeating a masked text is withheld.
    masked = sample_doc(title="diabète secret de [PERSONNE_1].docx")
    assert report.file_name(masked, "docx") == "document - version finale.docx"
    assert report.file_name(sample_doc(title='a<b>:c"d.docx'), "csv") == "a_b_c_d - version finale.csv"
    for bad in ("", "../x", "doc x", "toolongext"):
        with pytest.raises(ValueError):
            report.file_name(doc, bad)


def test_word_and_pdf_exports_carry_the_final_version() -> None:
    import io
    import zipfile

    import docx
    import pypdf

    from gardien import pdfexport

    data, name, mime = report.export(sample_doc(), "docx")
    assert name.endswith(" - version finale.docx") and mime == report.MIME["docx"]
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert not any(n.startswith(("docProps/", "customXml/")) for n in z.namelist())
    text = "\n".join(p.text for p in docx.Document(io.BytesIO(data)).paragraphs)
    assert "[SANTE_1]" in text and "[PERSONNE_1]" in text and "diabète secret" not in text
    assert XSS in text  # du texte, jamais du code / text, never code
    data, name, _ = report.export(sample_doc(final_markdown=None), "docx", lang="en")
    text = "\n".join(p.text for p in docx.Document(io.BytesIO(data)).paragraphs)
    assert name.endswith(" - protected version.docx") and "diabète secret" in text and "[SANTE_1]" not in text
    try:
        pdfexport.choose_fonts()
    except pdfexport.PdfExportError:
        return  # aucune police Windows : le PDF est vérifié par test_pdfexport / no Windows font
    data, name, mime = report.export(sample_doc(), "pdf")
    assert name.endswith(" - version finale.pdf") and mime == "application/pdf" and data.startswith(b"%PDF-1.7")
    reader = pypdf.PdfReader(io.BytesIO(data), strict=True)
    pdf_text = "".join(page.extract_text() for page in reader.pages)
    assert "[SANTE_1]" in pdf_text and "diabète" not in pdf_text
    assert pdfexport.NOTES[("fr", True)] in pdf_text  # version finale annoncée / final version stated
    assert reader.metadata["/Title"] == f"Bulletin_[PERSONNE_1] {XSS}"  # titre public C10 / C10 public title


ENGINE_SUMMARY = ("## Résumé\n\n- Classeur xlsx : 1 feuille(s) émise(s)\n- Anonymisation irréversible des identifiants "
                  "détectés : aucune table de correspondance n'est conservée. Des éléments de contexte non détectés "
                  "peuvent subsister.\n\n## Feuille : Liste\n\n| # | Nom |\n|---:|---|\n| 2 | [PERSONNE_1] |\n")


def test_word_and_pdf_never_call_the_output_anonymous() -> None:
    """Revue (final-ux-docs, report.py:928) : le résumé d'un tableur, écrit par le moteur, dit « Anonymisation
    irréversible » ; le Word et le PDF en texte seul, présentés pour être partagés, le disent autrement. Le texte (.md)
    reste la sortie exacte du moteur. The engine's spreadsheet summary says "irreversible anonymisation"; the text-only
    Word and PDF reword it; the .md text stays the engine's exact output."""
    import io

    import docx

    from gardien import pdfexport

    shared = report.shareable_text(ENGINE_SUMMARY)
    assert "Anonymisation" not in shared and "anonym" not in shared.lower()
    assert f"Les identifiants détectés sont remplacés{NNBSP}; aucune table de correspondance n’est gardée." in shared
    assert report.shareable_text(shared) == shared and report.shareable_text("") == ""
    doc = sample_doc(protected_markdown=ENGINE_SUMMARY, final_markdown=None, kind="xlsx")
    data, _name, _mime = report.export(doc, "docx")
    text = "\n".join(p.text for p in docx.Document(io.BytesIO(data)).paragraphs)
    assert "anonym" not in text.lower() and "Les identifiants détectés sont remplacés" in text
    assert report.export(doc, "md")[0].decode("utf-8") == ENGINE_SUMMARY  # sortie exacte / exact output
    try:
        pdfexport.choose_fonts()
    except pdfexport.PdfExportError:
        return
    import pypdf

    reader = pypdf.PdfReader(io.BytesIO(report.export(doc, "pdf")[0]), strict=True)
    pdf_text = " ".join(page.extract_text() for page in reader.pages)
    assert "anonym" not in pdf_text.lower() and "aucune table de correspondance" in pdf_text


# --- Revue avant publication / pre-release review ---------------------------------------------------------------

def _section(sid: str, index: int, decision: str | None, findings: list[dict], heading: str | None = None,
             level: str = "eleve") -> dict:
    return {"id": sid, "index": index, "start": 0, "end": 1, "text": "t", "heading": heading, "page": 1,
            "level": level, "analyzed": True, "ok": True, "decision": decision, "recommended": "mask_excerpts",
            "note": None, "findings": findings}


def _finding(code: str, excerpt: str, reason: str = "r", verified: bool = True) -> dict:
    return {"category": code, "level": "eleve", "excerpt": excerpt, "verified": verified, "reason": reason,
            "source": "modele"}


def test_report_never_repeats_what_another_passage_masked() -> None:
    # CORE-7 : « séropositif » masqué partout par la décision de s0001 ; s0003 (en attente) le cite aussi.
    # CORE-7: "séropositif" masked everywhere by s0001's decision; s0003 (pending) quotes it too.
    protected = ("## Séropositivité de l'agent\n\n[PERSONNE_1] est séropositif.\n\nIl travaille au service "
                 "courrier.\n\n## Suite\n\nLe médecin confirme : séropositif depuis 2020.")
    final = "[SANTE_1]\n\nIl travaille au service courrier.\n\n## Suite\n\nLe médecin confirme : [SANTE_2] depuis 2020."
    doc = sample_doc(
        title="Séropositivité de l'agent [PERSONNE_1].docx", protected_markdown=protected, final_markdown=final,
        masked_values=["séropositif"],
        sections=[_section("s0001", 0, "mask_section", [_finding("SANTE", "séropositif")],
                           heading="Séropositivité de l'agent"),
                  _section("s0002", 1, None, [_finding("SOCIAL", "service courrier",
                                                       reason="Lié à la séropositivité de l'agent")],
                           heading="Séropositivité de l'agent", level="moyen"),
                  _section("s0003", 2, "keep", [_finding("SANTE", "séropositif depuis 2020",
                                                         reason="L'agent est séropositif.")], heading="Suite")])
    page = report.render_html(doc)
    payload = json.loads(report.export(doc, "json")[0])
    for text in (page, json.dumps(payload, ensure_ascii=False)):
        assert "séropositif" not in text.lower() and "Séropositivité" not in text
    passages = {p["section_id"]: p for p in payload["passages"]}
    assert passages["s0003"]["findings"][0]["excerpt"] is None and passages["s0003"]["findings"][0]["excerpt_withheld"]
    assert passages["s0003"]["findings"][0]["reason"] is None and passages["s0003"]["heading"] == "Suite"
    assert passages["s0002"]["heading"] is None  # titre hérité d'un passage masqué / heading of a masked passage
    assert passages["s0002"]["findings"][0]["excerpt"] == "service courrier"  # encore en clair / still in clear
    assert passages["s0002"]["findings"][0]["reason"] is None and passages["s0002"]["findings"][0]["reason_withheld"]
    assert "masked_values" not in payload
    # Le titre et les noms de fichier ne répètent pas le texte masqué / title and file names never repeat it.
    assert payload["document"]["title"] == "document"
    for fmt in ("md", "txt", "html", "json", "docx", "pdf"):
        if fmt == "pdf" and not _pdf_fonts():
            continue
        assert report.export(doc, fmt)[1].startswith("document - ")
    assert report.file_name(doc, "xlsx").startswith("document - ")


def test_report_without_final_version_shows_the_protected_excerpts() -> None:
    doc = sample_doc(final_markdown=None, final_counts={})
    data = report.report_data(doc)
    assert data["passages"][1]["findings"][0]["excerpt"].startswith("dettes de")
    assert data["document"]["title"] == doc["title"]


def test_partial_analysis_is_said_and_the_level_is_a_floor() -> None:
    doc = sample_doc(analysis={**sample_doc()["analysis"], "state": "partial", "failed": 1, "missing": 2})
    page = report.render_html(doc)
    assert "Analyse du sens partielle" in page and "1 passage(s) en échec et 2 non lu(s)" in page
    assert "au moins ce niveau" in page and "partielle" in page
    assert "Partial meaning analysis" in report.render_html(doc, "en")


def test_withheld_labels_are_true_and_an_excerpt_still_in_clear_is_never_called_masked() -> None:
    # K2 : « masqué dans la version finale » seulement pour ce qui n'y figure plus en clair.
    # K2: "masked in the final version" only for what is no longer in clear there.
    from gardien import masking

    final = ("[FINANCES_1]\n\nIl est suivi pour un [SANTE_1].\n\nAutre passage : ses dettes énormes, encore.\n\n"
             "Note de service.")
    doc = sample_doc(
        final_markdown=final, masked_values=["diabète"],
        sections=[
            _section("s0001", 0, "mask_section", [_finding("FINANCES", "dettes énormes", reason="Dettes."),
                                                  _finding("SANTE", "il serait malade", verified=False)]),
            _section("s0002", 1, "mask_excerpts", [_finding("SANTE", "diabète", reason="Maladie.")]),
            {**_section("s0003", 2, None, [_finding("FINANCES", "ses dettes énormes")], level="moyen"),
             "note": "Je pense au diabète."},
        ])
    payload = json.loads(report.export(doc, "json")[0])
    p1, p2, p3 = payload["passages"]
    in_clear, unverified = p1["findings"]
    assert in_clear["excerpt"] == "dettes énormes" and not in_clear["excerpt_withheld"]
    assert in_clear["excerpt_in_clear"] and in_clear["excerpt_withheld_why"] is None
    assert in_clear["reason"] is None and in_clear["reason_withheld_why"] == "decided"
    assert unverified["excerpt"] is None and unverified["excerpt_withheld_why"] == "decided"
    assert p2["findings"][0]["excerpt_withheld_why"] == "masked" and not p2["findings"][0]["excerpt_in_clear"]
    assert p3["note"] is None and p3["note_withheld_why"] == "repeats_masked"
    # Cohérence avec la version finale / consistent with the final version.
    originals = {(s["id"], i): f for s in doc["sections"] for i, f in enumerate(s["findings"])}
    for p in payload["passages"]:
        for i, f in enumerate(p["findings"]):
            excerpt = originals[(p["section_id"], i)]["excerpt"]
            if f["excerpt_withheld_why"] == "masked":
                assert not masking.appears_in(final, excerpt)
            if f["excerpt_in_clear"]:
                assert masking.appears_in(final, excerpt)
    page = report.render_html(doc)
    masked_label = report._t("withheld", "fr")
    assert page.count(masked_label) == 1  # le seul extrait vraiment masqué / the only truly masked excerpt
    assert "Encore en clair dans la version finale, malgré la décision de masquage." in page
    assert report._t("withheld_decided", "fr") in page and report._t("withheld_repeats", "fr") in page
    en = report.render_html(doc, "en")
    assert en.count("Withheld from the report: masked in the final version.") == 1
    assert "Still in clear in the final version, despite the masking decision." in en


def test_identifier_section_says_pseudonymisation_and_where_the_original_is() -> None:
    # K3 / W2 : pas d'« irréversible » ; pas de table de correspondance ; données personnelles ; l'original chiffré.
    kept = sample_doc(original_available=True, original_expires_at="2026-12-29T12:00:00.000Z")
    page = report.render_html(kept)
    assert "irréversible" not in page and "aucune table de correspondance" in page
    assert "pseudonymisation, pas une anonymisation" in page and "données personnelles" in page
    assert ("L’original reste chiffré sur cet ordinateur pendant la durée de conservation choisie (jusqu’au "
            "29/12/2026), puis il est effacé.") in page
    en = report.render_html(kept, "en")
    assert "irreversible" not in en and "no correspondence table" in en
    assert "pseudonymisation, not anonymisation" in en and "treat this text as personal data" in en
    assert "for the chosen retention period (until 2026-12-29)" in en
    gone = sample_doc(original_available=False, original_expires_at=None)
    assert "L’application ne garde pas l’original de ce document." in report.render_html(gone)
    assert "The application does not keep the original of this document." in report.render_html(gone, "en")
    assert "until" not in report._original_sentence(sample_doc(original_expires_at=None), "en")


def test_low_level_label_and_french_typography_of_every_report_string() -> None:
    # K4 / UX-5 : « Risque faible » comme l'interface ; espace fine U+202F dans chaque phrase française.
    nnbsp = chr(0x202F)
    no_break = chr(0xA0)  # espace insécable U+00A0, écrite en ASCII / no-break space, written in ASCII
    assert report._level_label("faible", "fr") == "Risque faible" and report._level_label("faible", "en") == "Low risk"
    assert "Risque faible" in report.render_html(sample_doc()) and "Low risk" in report.render_html(sample_doc(), "en")
    for key, entry in report.T.items():
        fr = entry["fr"]
        assert not re.search(f"[ {no_break}][:;!?]", fr), key  # espace ou espace insécable / space or no-break
        assert "«" not in fr or "«" + nnbsp in fr, key
        assert "»" not in fr or nnbsp + "»" in fr, key
        assert nnbsp not in entry["en"], key
    for french, english in report._LEGAL_EN.items():
        assert " :" not in french and nnbsp not in english


def test_failed_rerun_notice_is_in_the_report() -> None:
    # C8 : l'avis de la nouvelle analyse en échec figure dans le rapport, comme dans l'interface.
    error = {"code": "rerun_failed",
             "fr": f"La nouvelle analyse n’a pas abouti{NNBSP}; les résultats précédents sont gardés.",
             "en": "The new analysis did not succeed; the previous results are kept."}
    doc = sample_doc(analysis={**sample_doc()["analysis"], "error": error})
    assert error["fr"] in report.render_html(doc) and error["en"] in report.render_html(doc, "en")
    assert json.loads(report.export(doc, "json")[0])["analysis"]["error"] == error
    assert "La nouvelle analyse" not in report.render_html(sample_doc())


def test_legal_references_are_not_called_a_legal_basis() -> None:
    # HON-12 : un article, un considérant ou un critère de la CNIL n'est pas une base légale du traitement.
    assert report.T["legal"] == {"fr": "Référence", "en": "Reference"}
    page = report.render_html(sample_doc(), "en")
    assert "Legal basis" not in page and "Fondement" not in report.render_html(sample_doc())
