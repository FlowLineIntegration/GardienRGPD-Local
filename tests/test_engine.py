"""Enveloppe du moteur GDPRGuardian (moteur réel, données fictives) / engine wrapper (real engine, fictitious data)."""

from __future__ import annotations

import random
import re
from pathlib import Path

import pytest

from _core_support import LETTER, SECRET_WORDS, make_docx, make_pdf, make_xlsx
from gardien import taxonomy
from gardien.engine import (
    ENGINE,
    TABULAR_WARNING,
    TAG_DESCRIPTIONS,
    TAG_RE,
    Engine,
    EngineError,
    describe_tag,
    map_spans_to_tags,
    plain_note,
)
from gardien.settings import MaskRule, Settings


def test_anonymizer_cache_by_configuration() -> None:
    s = Settings()
    a1 = ENGINE.anonymizer(s)
    assert ENGINE.anonymizer(Settings()) is a1
    a2 = ENGINE.anonymizer(Settings(always_mask=[MaskRule(label="PROJET", terms=["Héron"])]))
    assert a2 is not a1
    assert ENGINE.anonymizer(s, extra_deny={"PROJET": ["Héron"]}) is a2  # même clé / same key
    assert ENGINE.anonymizer(Settings(mode="essentiel")) is not a1
    # disable ignoré hors mode personnalisé / disable ignored outside custom mode
    assert ENGINE.anonymizer(Settings(mode="fort", disable=["codes"])) is a1


def test_anonymize_spans_map_to_tags_and_input_offsets() -> None:
    res = ENGINE.anonymize(LETTER, Settings())
    for word in SECRET_WORDS:
        assert word not in res.text
    assert res.report["total_replaced"] >= 6 and res.report["entities"]["PERSONNE"] >= 2
    assert res.spans and all(s["tag"] for s in res.spans)
    tags_in_output = [m.group(0) for m in TAG_RE.finditer(res.text)]
    assert [s["tag"] for s in res.spans] == tags_in_output
    for span in res.spans:
        assert set(span) == {"start", "end", "label", "tag", "reason"}
        assert TAG_RE.fullmatch(span["tag"]).group(1) == span["label"]
        assert 0 <= span["start"] < span["end"] <= len(LETTER)
    labels = {s["label"] for s in res.spans}
    assert {"PERSONNE", "NIR", "TEL", "EMAIL", "IBAN"} <= labels
    person = next(s for s in res.spans if s["label"] == "PERSONNE")
    assert "Dubreuil" in LETTER[person["start"]:person["end"]]
    assert person["reason"]  # vient de explain / comes from explain


def test_walk_handles_existing_tags_and_sanitized_characters() -> None:
    text = "Déjà masqué : [PERSONNE_4]. Invisible\u200bici. Écrire à camille.fictive@exemple.fr ou Mme Camille Fictive."
    res = ENGINE.anonymize(text, Settings())
    assert "\u200b" not in res.text and "[PERSONNE_4]" in res.text
    assert res.spans and all(s["tag"] for s in res.spans)
    email = next(s for s in res.spans if s["label"] == "EMAIL")
    assert text[email["start"]:email["end"]] == "camille.fictive@exemple.fr"


def test_map_spans_fallbacks() -> None:
    assert map_spans_to_tags("a X b Y", "a [PA_1] b [PA_2]", [(2, 3), (6, 7)]) == ["[PA_1]", "[PA_2]"]
    # Marche impossible, entrée sans balise, nombres égaux → k-ième / walk fails, counts match → k-th.
    assert map_spans_to_tags("a X b Y", "A [PA_1] B [PA_2]", [(2, 3), (6, 7)]) == ["[PA_1]", "[PA_2]"]
    # Nombres différents → None, jamais deviné / counts differ → None, never guessed.
    assert map_spans_to_tags("a X b Y", "A [PA_1] B", [(2, 3), (6, 7)]) == [None, None]
    assert map_spans_to_tags("[QB_1] X", "[QB_1] [PA_1]!", [(7, 8)]) == ["[PA_1]"]
    assert map_spans_to_tags("[QB_1] X", "[QB_1]! [PA_1]", [(7, 8)]) == [None]
    assert map_spans_to_tags("abc", "abc", []) == []


def test_deny_and_allow_lists_from_settings() -> None:
    s = Settings(always_mask=[MaskRule(label="PROJET", terms=["Opération Héron"])], never_mask=["Rennes"])
    res = ENGINE.anonymize("Le projet OPÉRATION HÉRON démarre à Rennes 35000 avec Mme Camille Fictive.", s)
    assert "[PROJET_1]" in res.text and "Héron" not in res.text.replace("HÉRON", "")
    assert any(sp["label"] == "PROJET" for sp in res.spans)


@pytest.mark.parametrize(("filename", "expected"), [
    ("Bulletin_Jean_Dupont.pdf", "Bulletin_[PERSONNE_1].pdf"),
    ("C:\\Users\\x\\CV-Camille-Dubreuil-Martin.DOCX", "CV-[PERSONNE_1].DOCX"),
    ("/tmp/rapport annuel.txt", "rapport annuel.txt"),
    ("note sans extension", "note sans extension"),
    (".pdf", ".pdf"),
])
def test_anonymize_title(filename: str, expected: str) -> None:
    assert ENGINE.anonymize_title(filename, Settings()) == expected


def test_anonymize_title_never_keeps_the_name_on_failure() -> None:
    class Broken(Engine):
        def anonymize(self, text: str, settings: Settings):  # type: ignore[override]
            raise EngineError("boom", "x", "y")

    assert Broken().anonymize_title("Bulletin_Jean_Dupont.pdf", Settings()) == "document.pdf"


def test_convert_refuses_paths_unknown_formats_and_big_files(tmp_path: Path) -> None:
    with pytest.raises(TypeError):
        ENGINE.convert(Path("x.pdf"), "x.pdf")  # type: ignore[arg-type]
    with pytest.raises(EngineError) as info:
        ENGINE.convert(b"PK\x03\x04", "archive.zip")
    assert info.value.code == "unsupported_format" and info.value.fr and info.value.en
    with pytest.raises(EngineError) as info:
        ENGINE.convert(bytes(50 * 1024 * 1024 + 1), "gros.txt")
    assert info.value.code == "document_too_large"


def test_convert_text_markdown_and_broken_pdf() -> None:
    conv = ENGINE.convert(b"Bonjour\r\n\r\nLigne", "a.txt")
    assert conv.kind == "txt" and conv.markdown == "Bonjour\n\nLigne" and not conv.tabular and conv.report is None
    conv = ENGINE.convert(b"# Titre\n\nTexte", "b.md")
    assert conv.kind == "md" and conv.markdown.startswith("# Titre")
    with pytest.raises(EngineError) as info:
        ENGINE.convert(b"%PDF-1.4\n garbage without objects", "c.pdf")
    err = info.value
    assert err.code in ("document_error", "unsupported_format", "malicious_document")
    assert "garbage" not in err.fr + err.en  # message sûr / safe message


def test_convert_docx_and_pdf_in_sandbox() -> None:
    docx_bytes = make_docx("Compte rendu", ["Réunion avec Mme Camille Fictive.", "Arrêt maladie depuis mars."],
                           rows=[("Nom", "Téléphone"), ("Laurent Exemple", "06 98 76 54 32")])
    conv = ENGINE.convert(docx_bytes, "CR_Camille_Fictive.docx")
    assert conv.kind == "docx" and conv.markdown.startswith("# Compte rendu")
    assert "| Nom | Téléphone |" in conv.markdown and conv.dropped.get("metadata", 0) >= 1
    pdf = make_pdf([["Compte rendu", "Mme Camille Fictive est suivie pour un diabete."], ["Page deux", "Suite."]])
    conv = ENGINE.convert(pdf, "cr.pdf")
    assert conv.kind == "pdf" and conv.pages == 2
    assert "<!-- page 1 -->" in conv.markdown and "<!-- page 2 -->" in conv.markdown
    from gdprguardian.server.quality import LOW_QUALITY_WARNING

    assert LOW_QUALITY_WARNING not in conv.warnings


def test_low_quality_pdf_gets_the_warning() -> None:
    rng = random.Random(7)
    garbled = []
    for _ in range(12):
        words = ["".join(rng.choice("bcdfghjklmnpqrstvwxz") for _ in range(rng.randint(5, 9))) for _ in range(8)]
        garbled.append("le " + " de ".join(words) + " la")
    pdf = make_pdf([garbled])
    conv = ENGINE.convert(pdf, "scan.pdf")
    from gdprguardian.server.quality import LOW_QUALITY_WARNING

    assert LOW_QUALITY_WARNING in conv.warnings


def test_spreadsheet_is_anonymised_by_the_engine() -> None:
    xlsx = make_xlsx([["Nom", "Prénom", "Email", "Commentaire"],
                      ["Fictive", "Camille", "camille.fictive@exemple.fr", "RAS"],
                      ["Exemple", "Laurent", "l.exemple@exemple.fr", "Suivi"]])
    conv = ENGINE.convert(xlsx, "liste.xlsx", settings=Settings())
    assert conv.tabular and conv.report and conv.report["total_replaced"] >= 2
    assert "camille.fictive@exemple.fr" not in conv.markdown and "[EMAIL_1]" in conv.markdown
    assert TABULAR_WARNING in conv.warnings
    csv_conv = ENGINE.convert(b"nom;email\nFictive;camille.fictive@exemple.fr\n", "l.csv")
    assert csv_conv.tabular and "camille.fictive@exemple.fr" not in csv_conv.markdown


# Notes du moteur GDPRGuardian 1.0.2, recopiées de ses sources, avec un morceau fixe de chaque texte (needle) qui doit
# y figurer encore : une note renommée en amont fait échouer ce test au lieu de repasser en jargon sans bruit.
# GDPRGuardian 1.0.2 notes copied from its sources, with a fixed piece of each that must still be there.
ENGINE_NOTES = [
    ("tabular/_pipeline.py", "feuille(s) masquée(s) exclue(s) ; include_hidden=True",
     "1 feuille(s) masquée(s) exclue(s) ; include_hidden=True pour les inclure / hidden sheet(s) excluded; set "
     "include_hidden=True to include them"),
    ("tabular/_pipeline.py", "Feuilles masquées incluses et anonymisées",
     "Feuilles masquées incluses et anonymisées / hidden sheets included and anonymised"),
    ("tabular/_pipeline.py", "Feuille(s) trop étendue(s) ignorée(s)",
     "Feuille(s) trop étendue(s) ignorée(s) / oversized sheet(s) skipped"),
    ("tabular/_pipeline.py", "Feuille(s) illisible(s) ignorée(s)",
     "Feuille(s) illisible(s) ignorée(s) / unreadable sheet(s) skipped"),
    ("tabular/_pipeline.py", "Ligne(s) de plus de 16 384 champs coupée(s)",
     "Ligne(s) de plus de 16 384 champs coupée(s) / row(s) wider than 16,384 fields cut"),
    ("tabular/_pipeline.py", "Limite de cellules atteinte : contenu tronqué",
     "Limite de cellules atteinte : contenu tronqué / cell limit reached: content truncated"),
    ("tabular/_pipeline.py", "tronquée : {view.shown_rows} lignes sur {view.total_rows}",
     "Feuille n°2 tronquée : 500 lignes sur 9000 / sheet #2 truncated: 500 of 9000 rows"),
    ("tabular/_pipeline.py", "numéro(s) de carte tronqué(s) par Excel (15 chiffres)",
     "3 numéro(s) de carte tronqué(s) par Excel (15 chiffres), masqué(s) d'après l'en-tête / card number(s) "
     "truncated by Excel, masked from the header"),
    ("tabular/_pipeline.py", "Formules non évaluées : valeurs en cache seulement",
     "Formules non évaluées : valeurs en cache seulement / formulas not evaluated: cached values only"),
    ("tabular/_package.py", "Auteur présent dans les propriétés du document, non émis",
     "Auteur présent dans les propriétés du document, non émis / document author present in properties, not emitted"),
    ("tabular/_package.py", "Système de dates 1904 détecté",
     "Système de dates 1904 détecté / 1904 date system detected"),
    ("convert/_dispatch.py", "Aucun texte extrait / no text extracted", "Aucun texte extrait / no text extracted"),
    ("convert/_dispatch.py", "Extension trompeuse : le contenu est au format {name} / misleading extension: ",
     "Extension trompeuse : le contenu est au format Word / misleading extension: content is Word"),
    ("convert/_mail.py", "Courriel tronqué : trop de parties",
     "Courriel tronqué : trop de parties / e-mail truncated: too many parts"),
    ("convert/_pdf.py", "Page PDF illisible ignorée",
     "Page PDF illisible ignorée / unreadable PDF page skipped"),
    ("convert/_pdf.py", "page(s) numérisée(s) sans couche texte : contenu non extrait",
     "2 page(s) numérisée(s) sans couche texte : contenu non extrait / 2 scanned page(s) without a text layer: "
     "content not extracted"),
    ("convert/_pdf.py", "Formulaire XFA : valeurs dynamiques non extraites",
     "Formulaire XFA : valeurs dynamiques non extraites / XFA form: dynamic values not extracted"),
    ("convert/_pdf.py", "Champs de formulaire illisibles",
     "Champs de formulaire illisibles / unreadable form fields"),
    ("convert/_pptx.py", "Tableau tronqué à {_MAX_ROWS} lignes",
     "Tableau tronqué à 200 lignes / table truncated to 200 rows"),
]
JARGON = ("include_hidden", "cache", "OCR", "XFA", "émis", "emitted", "pipeline", "couche texte", "n°", "ignoré")


@pytest.mark.parametrize(("source", "needle", "note"), ENGINE_NOTES, ids=[n[1][:24] for n in ENGINE_NOTES])
def test_engine_notes_are_rewritten_in_plain_words(source: str, needle: str, note: str) -> None:
    import gdprguardian

    upstream = (Path(gdprguardian.__file__).parent / source).read_text(encoding="utf-8")
    assert needle in upstream, f"note du moteur changée en amont / engine note changed upstream: {needle}"
    plain = plain_note(note)
    assert plain != note
    fr, sep, en = plain.partition(" / ")
    assert sep and fr and en and " / " not in en
    assert plain_note(plain) == plain  # idempotent : la table ne se relit jamais elle-même / never re-matched
    for word in JARGON:
        assert word not in plain, (word, plain)
    assert not any(w in plain.lower() for w in ("anonym", "sûr", "safe"))  # W2
    assert re.search(r" [:;!?»]", fr) is None and "'" not in fr  # typographie française / French typography
    grouped = (fr.replace(chr(0x202F), ""), en.replace(",", ""))  # 9 000 / 9,000
    for number in re.findall(r"\d+", note.partition(" / ")[0]):
        if number not in ("15", "16", "384", "1904"):
            assert number in grouped[0] and number in grouped[1], (number, plain)  # les comptes restent / counts kept


def test_mode_warnings_keep_their_list_in_one_language_each() -> None:
    """Mode essentiel ou personnalisé : la note du moteur (plusieurs « / ») devient une phrase par langue, avec les
    libellés clairs des catégories ; noms de personnes laissés visibles : avertissement net, sans « anonymisé ».
    The engine's mode note becomes one sentence per language, with plain category labels."""
    from gdprguardian.categories import mode_warning

    from gardien import report
    from gardien.settings import DISABLE_LABELS, DISABLEABLE

    cases = [("essentiel", [])] + [("personnalise", [c]) for c in DISABLEABLE] + [
        ("personnalise", ["personnes", "emails"])]
    for mode, disabled in cases:
        note = mode_warning(mode, disabled)
        assert note is not None
        plain = plain_note(note)
        assert plain.count(" / ") == 1 and plain_note(plain) == plain, plain
        fr, en = report.warning_text(plain, "fr"), report.warning_text(plain, "en")
        assert "anonym" not in plain.lower() and "/" not in fr and "/" not in en
        for name in disabled:
            label = DISABLE_LABELS[name]
            assert label["fr"][1:] in fr and label["en"][1:] in en, (name, plain)
            assert name not in en or name in label["en"].lower(), en  # jamais l'identifiant brut / never the raw id
        assert ("noms de personnes ne sont pas masqués" in fr) is ("personnes" in disabled), fr
        assert ("people's names are not masked" in en) is ("personnes" in disabled), en
    assert set(DISABLE_LABELS) == set(DISABLEABLE)


@pytest.mark.parametrize("name", ["PDF", "DOCX", "PPTX", "ODT", "ODP", "ODG", "RTF", "HTML", "EML", "MSG", "texte",
                                  "Markdown", "ZIP", "OLE"])
def test_misleading_extension_note_reads_well_in_english(name: str) -> None:
    from gdprguardian.convert._base import FORMAT_NAMES

    assert name in FORMAT_NAMES.values()
    plain = plain_note(f"Extension trompeuse : le contenu est au format {name} / misleading extension: content is "
                       f"{name}")
    en = plain.partition(" / ")[2]
    assert "texte" not in en and " a " not in en and name.replace("texte", "plain-text") in en, en


def test_other_engine_notes_and_unknown_notes() -> None:
    from gdprguardian.engine import NAMES_FRENCH_ONLY
    from gdprguardian.server.quality import LOW_QUALITY_WARNING

    for note in (LOW_QUALITY_WARNING, NAMES_FRENCH_ONLY):
        plain = plain_note(note)
        assert plain != note and " / " in plain and plain_note(plain) == plain and "OCR" not in plain
    assert "Réglages" in plain_note(NAMES_FRENCH_ONLY) and "Settings" in plain_note(NAMES_FRENCH_ONLY)
    # Une note inconnue passe telle quelle, nos propres notes aussi / an unknown note, and our own, pass unchanged.
    for note in ("Note inconnue / unknown note", TABULAR_WARNING, "  espaces  "):
        assert plain_note(note) == note.strip()


def test_tag_descriptions_cover_every_engine_label() -> None:
    from gdprguardian import Anonymizer
    from gdprguardian.labels import LABELS

    Anonymizer(countries="all")  # charge tous les paquets pays / loads every country pack
    missing = []
    for key in list(LABELS._labels):
        for lang in ("fr", "en"):
            shown = LABELS.display(key, lang, False)
            if shown not in TAG_DESCRIPTIONS:
                missing.append(shown)
    assert not missing, sorted(set(missing))
    for code in taxonomy.CODES:
        assert code in TAG_DESCRIPTIONS
    for value in TAG_DESCRIPTIONS.values():
        assert value["fr"] and value["en"] and value["fr"] != value["en"]
    assert describe_tag("NIR") == {"fr": "Numéro de sécurité sociale", "en": "Social security number"}
    assert describe_tag("MOT_PERSO")["fr"].startswith("Élément masqué")


def test_invalid_settings_become_engine_error() -> None:
    bad = Settings.model_construct(mode="fort", disable=[], countries=["XX"], always_mask=[], never_mask=[])
    with pytest.raises(EngineError) as info:
        ENGINE.anonymizer(bad)
    assert info.value.code == "invalid_settings"


def test_versions() -> None:
    v = ENGINE.versions()
    assert v["gdprguardian"] == "1.0.2" and isinstance(v["native"], bool) and v["python"]


# --- Capture tableur et aiguillage d'après le contenu (same-format, addendum A2) / capture and content routing ----

SHEET_ROWS = [["Nom", "Prénom", "Email", "Commentaire"],
              ["Fictive", "Camille", "camille.fictive@exemple.fr", "RAS"],
              ["Exemple", "Laurent", "l.exemple@exemple.fr", "Suivi"]]


def test_convert_capture_gives_the_same_markdown() -> None:
    xlsx = make_xlsx(SHEET_ROWS)
    plain = ENGINE.convert(xlsx, "liste.xlsx", settings=Settings())
    kept = ENGINE.convert(xlsx, "liste.xlsx", settings=Settings(), capture=True)
    assert kept.markdown == plain.markdown and kept.warnings == plain.warnings
    timeless = [{k: v for k, v in c.report.items() if k != "timings_ms"} for c in (plain, kept)]
    assert timeless[0] == timeless[1]
    assert plain.capture is None and plain.capture_code is None and plain.route_ext == ".xlsx"
    assert kept.capture is not None and kept.capture_code is None
    assert "camille" not in repr(kept).lower()  # la capture n'apparaît jamais dans un repr / never in a repr
    text = ENGINE.convert(b"Bonjour", "a.txt", capture=True)
    assert text.capture is None and text.capture_code is None and text.route_ext == ".txt"


def test_capture_problems_never_fail_the_reading(monkeypatch: pytest.MonkeyPatch) -> None:
    from gardien.samefmt.sheets import capture as sheet_capture

    xlsx = make_xlsx(SHEET_ROWS)
    reference = ENGINE.convert(xlsx, "liste.xlsx", settings=Settings()).markdown
    monkeypatch.setattr(sheet_capture, "engine_ok", lambda: False)  # version du moteur différente / other version
    conv = ENGINE.convert(xlsx, "liste.xlsx", settings=Settings(), capture=True)
    assert conv.markdown == reference and conv.capture is None and conv.capture_code == "file_engine_version"

    def broken(*_a: object, **_k: object) -> None:
        raise RuntimeError("Camille Fictive")

    monkeypatch.setattr(sheet_capture, "run", broken)
    conv = ENGINE.convert(xlsx, "liste.xlsx", settings=Settings(), capture=True)
    assert conv.markdown == reference and conv.capture is None and conv.capture_code == "file_internal"


HTML_XLS = (b"\xef\xbb\xbf  <html xmlns:x=\"urn:schemas-microsoft-com:office:excel\"><head><meta charset=\"utf-8\">"
            b"<title>Export</title><script>window.alert('Camille Dubreuil');</script><style>td{color:red}</style>"
            b"</head><body><table><tr><td>Nom</td><td>Email</td></tr>"
            b"<tr><td>Dubreuil</td><td>camille.dubreuil@exemple.fr</td></tr></table></body></html>")
XML_XLS = ("<?xml version=\"1.0\"?>\n<?mso-application progid=\"Excel.Sheet\"?>\n"
           "<Workbook xmlns=\"urn:schemas-microsoft-com:office:spreadsheet\" "
           "xmlns:ss=\"urn:schemas-microsoft-com:office:spreadsheet\">"
           "<DocumentProperties xmlns=\"urn:schemas-microsoft-com:office:office\"><Author>Lucien Ferrandou</Author>"
           "<Company>Société Fictive</Company></DocumentProperties><Worksheet ss:Name=\"Feuil1\"><Table><Row>"
           "<Cell><Data ss:Type=\"String\">Camille Dubreuil</Data></Cell></Row></Table></Worksheet></Workbook>")
FLAT_ODS = ("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<office:document "
            "xmlns:office=\"urn:oasis:names:tc:opendocument:xmlns:office:1.0\" "
            "xmlns:meta=\"urn:oasis:names:tc:opendocument:xmlns:meta:1.0\" "
            "office:mimetype=\"application/vnd.oasis.opendocument.spreadsheet\"><office:meta>"
            "<meta:initial-creator>Lucien Ferrandou</meta:initial-creator></office:meta><office:body/>"
            "</office:document>")


def test_html_saved_as_xls_is_read_as_a_web_page_without_markup() -> None:
    """Fuite reproduite (addendum A2) : la page passait par le tableur comme du CSV / leak reproduced."""
    conv = ENGINE.convert(HTML_XLS, "export.xls", settings=Settings(), capture=True)
    assert conv.kind == "html" and conv.route_ext == ".html" and not conv.tabular and conv.capture is None
    protected = ENGINE.anonymize(conv.markdown, Settings()).text
    for leak in ("<script", "alert", "<td", "<table", "color:red", "camille.dubreuil@exemple.fr", "xmlns"):
        assert leak not in protected
    assert "Dubreuil" in conv.markdown  # le texte de la page est lu / the page text is read
    notes = [plain_note(w) for w in conv.warnings]
    assert any(n.startswith("Le nom du fichier ne correspond pas à son contenu") and "HTML" in n for n in notes)
    for name in ("liste.csv", "liste.tsv", "classeur.xlsx", "classeur.ods"):
        assert ENGINE.convert(HTML_XLS, name, settings=Settings()).kind == "html"


@pytest.mark.parametrize("name", ["export.xls", "export.csv", "export.tsv", "export.xlsx", "export.ods"])
@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16"])
def test_xml_workbooks_are_refused_with_what_to_do(name: str, encoding: str) -> None:
    """Fuite reproduite (addendum A2) : auteur et société du classeur XML / leak reproduced: author and company."""
    for body in (XML_XLS, FLAT_ODS):
        with pytest.raises(EngineError) as info:
            ENGINE.convert(body.encode(encoding), name, settings=Settings())
        err = info.value
        assert err.code == "xml_spreadsheet" and "Ferrandou" not in err.fr + err.en
        nnbsp = chr(0x202F)
        assert f"{nnbsp}:" in err.fr and "« plat" not in err.fr and f"{nnbsp}plat{nnbsp}" in err.fr
    with pytest.raises(EngineError) as info:
        ENGINE.convert(FLAT_ODS.encode(), "classeur.fods")
    assert info.value.code == "xml_spreadsheet"


def test_plain_text_in_an_xls_keeps_the_spreadsheet_route() -> None:
    conv = ENGINE.convert(b"nom\temail\nFictive\tcamille.fictive@exemple.fr\n", "export.xls", settings=Settings())
    assert conv.tabular and conv.route_ext == ".xls" and "camille.fictive@exemple.fr" not in conv.markdown


def test_legacy_office_names_are_read_by_content() -> None:
    from gardien.engine import route_extension

    rtf = b"{\\rtf1\\ansi{\\fonttbl\\f0\\fswiss Helvetica;}\\f0\\pard Rapport de Mme Camille Fictive.\\par}"
    conv = ENGINE.convert(rtf, "rapport.doc")
    assert conv.kind == "rtf" and conv.route_ext == ".rtf" and "Camille Fictive" in conv.markdown
    conv = ENGINE.convert(b"<!DOCTYPE html><html><body><p>Note de Mme Fictive</p></body></html>", "note.doc")
    assert conv.kind == "html" and "Note de Mme Fictive" in conv.markdown
    ole = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(504)
    for name, word in (("ancien.doc", "Word"), ("modele.dot", "Word"), ("diapo.ppt", "PowerPoint"),
                       ("diapo.pps", "PowerPoint"), ("modele.pot", "PowerPoint")):
        with pytest.raises(EngineError) as info:
            ENGINE.convert(ole, name)
        err = info.value
        assert err.code == "legacy_office" and f"Ancien format {word} 97-2003" in err.fr and word in err.en
        assert chr(0x202F) + ":" in err.fr
    with pytest.raises(EngineError) as info:
        ENGINE.convert(b"texte sans format", "brut.doc")
    assert info.value.code == "legacy_office"
    assert route_extension(b"PK\x03\x04", ".doc") == ".docx" and route_extension(b"PK\x03\x04", ".ppt") == ".pptx"
    assert route_extension(b"PK\x03\x04", ".ots") == ".ods" and route_extension(b"PK\x03\x04", ".otg") == ".odg"
    assert route_extension(b"PK\x03\x04", ".xlsx") == ".xlsx"
    assert route_extension(ole, ".xls") == ".xls" and route_extension(ole, ".xlsx") == ".xlsx"


def test_ods_template_is_read_as_ods() -> None:
    from samefmt_sheet_docs import build_ods

    conv = ENGINE.convert(build_ods(template=True), "modele.ots", settings=Settings(), capture=True)
    assert conv.tabular and conv.route_ext == ".ods" and conv.kind in ("ods", "ots")


def test_slideshow_and_template_decks_are_read_like_a_presentation() -> None:
    """Un vrai .ppsx ou .potx (type principal diaporama ou modèle) : python-pptx le refusait (« PPTX illisible ») ;
    le paquet est remis au type présentation dans le processus isolé, même texte qu'en .pptx. A real .ppsx or .potx
    was refused by python-pptx; the package gets the presentation type in the sandbox, same text as a .pptx."""
    from samefmt_ooxml_docs import as_variant, deck_pptx

    deck = deck_pptx()
    reference = ENGINE.convert(deck, "deck.pptx").markdown
    for ext in (".ppsx", ".potx"):
        conv = ENGINE.convert(as_variant(deck, ext), "deck" + ext)
        assert conv.kind == "pptx" and conv.markdown == reference
    with pytest.raises(EngineError) as info:
        ENGINE.convert(b"PK\x03\x04 pas un zip", "abime.ppsx")
    assert info.value.code == "document_error"


MHTML_XLS = """MIME-Version: 1.0
X-Document-Type: Workbook
Content-Type: multipart/related; boundary="----=_NextPart_01DB0000"

------=_NextPart_01DB0000
Content-Location: file:///C:/export.htm
Content-Transfer-Encoding: quoted-printable
Content-Type: text/html; charset="utf-8"

<html xmlns:o=3D"urn:schemas-microsoft-com:office:office"><head>
<meta name=3D"author" content=3D"Zkmetaauteur"><title>Zktitre</title>
<!--[if gte mso 9]><xml><o:DocumentProperties><o:Author>Lucien Ferrandou</o:Author>
<o:Company>Zksociete</o:Company></o:DocumentProperties></xml><![endif]-->
<script>var zk =3D "Zkscript";</script></head><body><table><tr><td>Nom</td><td>Email</td></tr>
<tr><td>Camille Dubreuil</td><td>camille.dubreuil@exemple.fr</td></tr></table></body></html>

------=_NextPart_01DB0000--
""".replace("\n", "\r\n")
MARKUP_LEAKS = ("MIME-Version", "quoted-printable", "Content-Type", "<html", "&lt;html", "<script", "Zkscript",
                "Zkmetaauteur", "Ferrandou", "Zksociete", "=3D", "<td", "camille.dubreuil@exemple.fr")


@pytest.mark.parametrize("name", ["export web.xls", "export web.csv", "rapport.doc"])
def test_mhtml_web_archive_saved_under_another_name_is_read_as_a_web_archive(name: str) -> None:
    """Revue (leak-sheets, engine.py:331) : une « page web à fichier unique » (MHTML) enregistrée en .xls passait par
    le tableur comme du CSV : en-têtes MIME, balisage, <script>, auteur et société dans la version protégée.
    An MHTML web archive saved as .xls went through the spreadsheet route: MIME headers, markup, author."""
    from gardien.engine import route_extension

    data = MHTML_XLS.encode("utf-8")
    assert route_extension(data, Path(name).suffix) == ".mht"
    conv = ENGINE.convert(data, name, settings=Settings())
    assert conv.route_ext == ".mht" and not conv.tabular
    protected = ENGINE.anonymize(conv.markdown, Settings()).text
    for leak in MARKUP_LEAKS:
        assert leak not in protected, leak
    assert "Nom" in conv.markdown
    notes = [plain_note(w) for w in conv.warnings]
    assert any("MHTML" in n and n.startswith("Le nom du fichier ne correspond pas") for n in notes), notes


HTML_PAGE = ("<html><head><meta name=\"author\" content=\"Zkmetaauteur\"><script>var zk = \"Zkscript\";</script>"
             "</head><body><table><tr><td>Nom</td><td>Email</td></tr><tr><td>Camille Dubreuil</td>"
             "<td>camille.dubreuil@exemple.fr</td></tr></table></body></html>")


@pytest.mark.parametrize("encoding", ["utf-32", "utf-32-be", "utf-16-le", "utf-16-be"])
def test_html_in_utf32_or_bomless_utf16_saved_as_xls_is_read_as_a_page(encoding: str) -> None:
    """Revue (engine.py:292) : le BOM UTF-32 LE commence comme celui de l'UTF-16 ; l'UTF-32 BE et l'UTF-16 sans BOM
    n'étaient pas reconnus. La page est recopiée en UTF-8 pour le convertisseur, qui lisait l'UTF-32 comme du texte
    (balises comprises). UTF-32 BOMs and BOM-less UTF-16 are recognised; the page is copied to UTF-8 for the
    converter, which read UTF-32 as plain text, markup included."""
    from gardien.engine import _head_text, route_extension

    data = HTML_PAGE.encode(encoding)
    if encoding == "utf-32-be":
        data = b"\x00\x00\xfe\xff" + data
    assert _head_text(data).startswith("<html>")
    assert route_extension(data, ".xls") == ".html"
    conv = ENGINE.convert(data, "export.xls", settings=Settings())
    assert conv.kind == "html" and conv.route_ext == ".html" and not conv.tabular
    protected = ENGINE.anonymize(conv.markdown, Settings()).text
    for leak in ("<html", "&lt;html", "<script", "Zkscript", "Zkmetaauteur", "<td", "camille.dubreuil@exemple.fr"):
        assert leak not in protected, (encoding, leak)
    assert "Nom" in conv.markdown
    # Le même texte en .html : même lecture / the same page as .html: same reading.
    assert ENGINE.convert(data, "page.html", settings=Settings()).markdown == conv.markdown


@pytest.mark.parametrize("head", ["<style>td{mso-number-format:\\@}</style>", "<tr><td>Nom</td></tr>",
                                  "<div class=\"export\">", "<!-- export --><p>Liste</p>"])
def test_business_exports_starting_with_a_style_or_a_row_are_web_pages(head: str) -> None:
    """Revue (engine.py:263) : l'export « vers Excel » d'un logiciel métier commence souvent par un bloc <style> ou
    une ligne de tableau ; il était refusé comme classeur XML. A business export starting with <style> or a bare row
    was refused as an XML workbook."""
    from gardien.engine import route_extension

    data = (head + "<table><tr><td>Camille Dubreuil</td></tr></table>").encode("utf-8")
    assert route_extension(data, ".xls") == ".html"
    conv = ENGINE.convert(data, "export.xls", settings=Settings())
    assert conv.kind == "html" and "<td" not in conv.markdown and "mso-number-format" not in conv.markdown
    # Le XML générique reste refusé / generic XML stays refused.
    with pytest.raises(EngineError) as info:
        ENGINE.convert(b"<?xml version=\"1.0\"?><racine><table>x</table></racine>", "export.xls")
    assert info.value.code == "xml_spreadsheet"


PAGE_LEAKS = ("<html", "&lt;html", "<meta", "<script", "Zkscript", "Zkmetaauteur", "<td", "camille.dubreuil@exemple.fr")


BOM = chr(0xFEFF)  # BOM (un second, après celui de l'encodage) / a second BOM, after the encoding's
ZWSP = chr(0x200B)  # espace sans chasse / zero width space


@pytest.mark.parametrize("name", ["export.xls", "export.csv", "export.tsv"])
@pytest.mark.parametrize("lead", ["Export du 03/03/2026\r\n", "Export du 03/03/2026\r\nService : RH\r\n\r\n",
                                  BOM, BOM + ZWSP + "\r\n", "  \r\n\t"])
def test_web_page_after_a_text_line_or_a_second_bom_is_read_as_a_page(name: str, lead: str) -> None:
    """Revue (leak-sheets, engine.py:407) : une page « exportée vers Excel » qui commence par une ligne de texte, ou
    par un second BOM, passait par le tableur comme du CSV : <meta>, <script> et polices dans la version protégée,
    et dans le CSV dans son format. A web page starting with a text line or a second BOM went through the spreadsheet
    route as CSV."""
    from gardien.engine import route_extension

    data = (lead + HTML_PAGE).encode("utf-8-sig")
    assert route_extension(data, Path(name).suffix) == ".html"
    conv = ENGINE.convert(data, name, settings=Settings())
    assert conv.route_ext == ".html" and not conv.tabular
    protected = ENGINE.anonymize(conv.markdown, Settings()).text
    for leak in PAGE_LEAKS:
        assert leak not in protected, (lead, leak)
    assert "Nom" in conv.markdown
    if "Export" in lead:  # le texte de tête est lu, pas perdu / the leading text is read, not lost
        assert conv.markdown.startswith("Export du 03/03/2026")
    # Même page en .html, et en UTF-16 / the same page as .html, and in UTF-16.
    for blob, page in ((data, "page.html"), ((lead + HTML_PAGE).encode("utf-16"), "export.xls")):
        protected = ENGINE.anonymize(ENGINE.convert(blob, page, settings=Settings()).markdown, Settings()).text
        assert not any(leak in protected for leak in PAGE_LEAKS), (lead, page)


@pytest.mark.parametrize("lead", ["Export du 03/03/2026\r\n", BOM, "Export\n" + BOM])
def test_xml_workbook_after_a_text_line_is_refused(lead: str) -> None:
    for body in (XML_XLS, FLAT_ODS):
        with pytest.raises(EngineError) as info:
            ENGINE.convert((lead + body).encode("utf-8"), "export.xls", settings=Settings())
        assert info.value.code == "xml_spreadsheet"


def test_markup_inside_a_quoted_csv_field_keeps_the_csv_route() -> None:
    """Un vrai CSV dont une cellule (entre guillemets, sur plusieurs lignes) contient une page HTML reste un CSV ; une
    cellule qui commence par « < » aussi / a real CSV whose quoted multi-line cell holds a web page stays a CSV."""
    from gardien.engine import route_extension

    data = (b'id;corps\r\n1;"<!DOCTYPE html>\r\n<html><body>Bonjour</body></html>"\r\n2;"<b>gras</b>"\r\n'
            b"3;<10\r\n")
    assert route_extension(data, ".csv") == ".csv"
    assert route_extension(b"nom;age\r\n<b>Martin</b>;12\r\n", ".csv") == ".csv"  # balise de cellule / cell tag


@pytest.mark.parametrize("name", ["export.csv", "export.xls", "export.tsv", "page.html"])
def test_a_stray_quote_in_the_leading_text_keeps_the_page_route(name: str) -> None:
    """Revue finale (engine.py:400) : la parité des guillemets avant la ligne décidait d'un champ entre guillemets ; un
    seul pouce (« écrans 24" ») dans la ligne de tête renvoyait la page vers le tableur (<meta>, <script> lus comme
    du texte). Les champs sont lus comme le lecteur délimité du moteur : un guillemet au milieu d'un champ est un
    simple caractère. A single inch mark in the leading line sent the page back to the spreadsheet route; fields are
    read like the engine's delimited reader reads them."""
    from gardien.engine import route_extension

    data = ('Export du 03/03/2026 - écrans 24"\r\n' + HTML_PAGE).encode("utf-8")
    if name != "page.html":
        assert route_extension(data, Path(name).suffix) == ".html"
    conv = ENGINE.convert(data, name, settings=Settings())
    assert conv.route_ext == ".html" and not conv.tabular
    protected = ENGINE.anonymize(conv.markdown, Settings()).text
    for leak in PAGE_LEAKS:
        assert leak not in protected, (name, leak)
    assert conv.markdown.startswith('Export du 03/03/2026 - écrans 24"') and "Nom" in conv.markdown


def test_a_delimited_file_whose_first_column_holds_a_document_stays_delimited() -> None:
    """Revue finale (engine.py:521) : un TSV dont la première colonne tient un corps de message HTML était lu comme une
    page (les lignes après le premier </html> perdues), une charge XML refusée comme classeur XML ; un CSV non conforme
    (pouce isolé, puis une cellule entre guillemets sur plusieurs lignes qui commence par <table>) aussi lu comme une
    page. Ils restent des tableaux, chaque ligne lue. A TSV whose first column holds an HTML body was read as a page
    (rows after the first </html> lost), an XML payload refused; a non-RFC CSV too. They stay tables, every row
    read."""
    from gardien.engine import route_extension

    html_tsv = ("corps\tid\n<html><body>Bonjour Julien Vauquelinard, votre rendez-vous est confirmé.</body></html>"
                "\t42\n<html><body>Relance pour Zéphyrine Ballandier.</body></html>\t43\n").encode()
    xml_tsv = ('payload\tdate\n<?xml version="1.0"?><commande client="Julien Vauquelinard" tel="06 12 34 56 78"/>'
               '\t2026-01-02\n<?xml version="1.0"?><commande client="Zéphyrine Ballandier"/>\t2026-01-03\n').encode()
    inch_csv = ('sku;nom;description\nA1;Écran 24" Dell;"Fiche :\n<table><tr><td>Taille</td></tr></table>\n'
                'Contact Julien Vauquelinard"\nA2;Clavier;RAS\n').encode()
    for data, name, kept in ((html_tsv, "modeles.tsv", ("43", "Relance pour")),
                             (xml_tsv, "appels.tsv", ("2026-01-03",)),
                             (inch_csv, "produits.csv", ("Clavier", "RAS"))):
        ext = Path(name).suffix
        assert route_extension(data, ext) == ext, name
        conv = ENGINE.convert(data, name, settings=Settings())
        assert conv.tabular and conv.route_ext == ext, name
        for word in kept:
            assert word in conv.markdown, (name, word)
        assert "Vauquelinard" not in conv.markdown, name
    # La même page HTML, ou un classeur XML, après une ligne de texte : toujours une page, toujours refusé / the same
    # page or an XML workbook after a text line: still a page, still refused.
    assert route_extension(("nom\tid\n" + HTML_PAGE).encode(), ".tsv") == ".html"
    with pytest.raises(EngineError) as info:
        route_extension(("nom;id\n" + XML_XLS).encode(), ".csv")
    assert info.value.code == "xml_spreadsheet"


def test_delimited_records_are_cut_like_the_engine_reader() -> None:
    """Les enregistrements sont coupés comme le lecteur `csv` du moteur (mode non strict) / records are cut like the
    engine's `csv` reader."""
    import csv
    import io

    from gardien.engine import _records

    for text in ('a;b 24" c;d\n<html>\n', 'a;"b\n<html>\nx;y', '"x""y";z\r\n\r\n;\rq', 'a;"b"c;"d""";e\n'):
        records, unclosed = _records(text, ";")
        expected = list(csv.reader(io.StringIO(text, newline=""), delimiter=";", strict=False))
        assert [len(f) for _s, f in records] == [len(r) for r in expected], text
        assert (unclosed is not None) == (text == 'a;"b\n<html>\nx;y'), text
    assert [s for s, _f in _records('a;b 24" c;d\n<html>\n', ";")[0]] == [0, 12]


def test_html_page_declaring_the_spreadsheet_namespace_is_a_page() -> None:
    """Revue (leak-sheets, engine.py:353) : une page HTML qui déclare xmlns:ss était refusée comme classeur XML ; le
    premier élément décide. A web page declaring xmlns:ss was refused as an XML workbook; the first element decides."""
    from gardien.engine import route_extension

    page = HTML_PAGE.replace("<html>", '<html xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet">')
    assert route_extension(page.encode(), ".xls") == ".html"
    conv = ENGINE.convert(page.encode(), "export.xls", settings=Settings())
    assert conv.kind == "html" and "Zkscript" not in conv.markdown
    for body in (XML_XLS, XML_XLS.replace("<Workbook ", "<ss:Workbook ").replace("</Workbook>", "</ss:Workbook>"),
                 '<?xml version="1.0"?><?mso-application progid="Excel.Sheet"?><html><table/></html>'):
        with pytest.raises(EngineError) as info:
            ENGINE.convert(body.encode(), "export.xls", settings=Settings())
        assert info.value.code == "xml_spreadsheet"


def test_text_encoding_sniffing() -> None:
    from gardien.engine import _text_encoding

    sample = "<html>Bonjour</html>"
    assert _text_encoding(sample.encode("utf-32")) == ("utf-32-le", 4)
    assert _text_encoding(b"\x00\x00\xfe\xff" + sample.encode("utf-32-be")) == ("utf-32-be", 4)
    assert _text_encoding(sample.encode("utf-16")) == ("utf-16-le", 2)
    assert _text_encoding(sample.encode("utf-8-sig")) == ("utf-8", 3)
    assert _text_encoding(sample.encode("utf-16-le")) == ("utf-16-le-nobom", 0)
    assert _text_encoding(sample.encode("utf-16-be")) == ("utf-16-be-nobom", 0)
    assert _text_encoding(sample.encode("utf-32-le")) == ("utf-32-le", 0)
    assert _text_encoding(b"nom\tville\n") == ("utf-8", 0)


def test_legacy_slideshow_and_template_names_holding_a_zip_package() -> None:
    """Revue critique (manqué) : un .pps ou .pot qui contient un paquet récent (.ppsx/.potx enregistré ou renommé)
    était lu comme un .pptx et refusé (« PPTX illisible ») ; il passe maintenant par la remise au type présentation,
    comme le même paquet nommé .ppsx/.potx. A .pps or .pot holding a modern package was refused as damaged; it now
    goes through the presentation type fix like the same bytes named .ppsx/.potx."""
    from gardien.engine import route_extension
    from samefmt_ooxml_docs import as_variant, deck_pptx

    deck = deck_pptx()
    reference = ENGINE.convert(deck, "deck.pptx").markdown
    assert route_extension(b"PK\x03\x04", ".pps") == ".ppsx" and route_extension(b"PK\x03\x04", ".pot") == ".potx"
    for data, name in ((as_variant(deck, ".ppsx"), "diapo.pps"), (as_variant(deck, ".potx"), "modele.pot"),
                       (deck, "ordinaire.pps"), (deck, "ordinaire.ppt")):
        conv = ENGINE.convert(data, name)
        assert conv.kind == "pptx" and conv.markdown == reference, name
    from gardien import samefmt

    assert samefmt.target_for(".ppsx").ext == "pptx" and samefmt.target_for(".potx").ext == "pptx"


def test_new_extensions_are_supported() -> None:
    from gardien.engine import SPREADSHEET_EXTENSIONS, SUPPORTED_EXTENSIONS

    assert {".doc", ".dot", ".ppt", ".pps", ".pot", ".ots", ".otg"} <= SUPPORTED_EXTENSIONS
    assert ".ots" in SPREADSHEET_EXTENSIONS and ".fods" not in SUPPORTED_EXTENSIONS
