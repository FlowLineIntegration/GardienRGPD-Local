"""PDF en texte seul depuis le Markdown de Gardien (addendum A1) / text-only PDF from Gardien's Markdown.

Toutes les données sont fictives. Les polices viennent de Windows (Segoe UI, sinon Arial) : sans elles, ces essais
sont sautés. All data is fictitious. Fonts come from Windows; without them, these tests are skipped.
"""

from __future__ import annotations

import inspect
import io
import logging
import os
import re
import struct
import time
import warnings
from collections import Counter
from pathlib import Path

import pytest

from _core_support import SECRET_WORDS
from gardien import __version__, pdfexport
from gardien.pdfexport import PdfExportError, TrueTypeFont

pypdf = pytest.importorskip("pypdf")

NNBSP, NBSP, NBH = chr(0x202F), chr(0xA0), chr(0x2011)
TAG_RE = re.compile(r"\[[A-Z][A-Z0-9_]*[A-Z0-9]_[1-9][0-9]{0,6}\]")
try:
    FAMILY: str | None = pdfexport.choose_fonts()[0]
except PdfExportError:
    FAMILY = None
pytestmark = pytest.mark.skipif(FAMILY is None, reason="aucune police Windows / no Windows font")

DECISION = ("La présente décision peut faire l’objet d’un recours gracieux auprès de l’autorité qui l’a prise, ou "
            "d’un recours contentieux devant le tribunal administratif compétent dans un délai de deux mois. ")
ROWS = "\n".join(f"| [PERSONNE_{k}] | Agent n° {k} | [EMAIL_{k}] | Dossier suivi{NNBSP}; relance le {k} décembre |"
                 for k in range(3, 40))
MD = (
    "<!-- page 1 -->\n\n"
    "# Courrier à [PERSONNE_1]\n\n"
    f"Objet{NNBSP}: demande de logement n° [IDENTIFIANT_1] — dossier «{NNBSP}prioritaire{NNBSP}».\n\n"
    f"Madame, Monsieur, [PERSONNE_1] ([EMAIL_1], [TELEPHONE_1]) a déposé sa demande le 3{NBSP}novembre{NNBSP}; "
    f"le montant s’élève à 1{NNBSP}250,00{NBSP}€. Œuvre, cœur, naïve, Noël, L’HAŸ-LES-ROSES. {DECISION * 4}\n\n"
    "## Pièces justificatives\n\n"
    "- Justificatif de domicile de [PERSONNE_2]\n"
    "- Avis d’imposition **2025** (revenus 2024)\n"
    "  - page 1 seulement\n"
    "1. Première relance\n"
    "2. Seconde relance\n\n"
    "## Tableau récapitulatif\n\n"
    "| Nom | Rôle | Courriel | Observations |\n"
    "| --- | :---: | --- | ---: |\n"
    f"| [PERSONNE_1] | Demandeur | [EMAIL_1] | Dossier complet{NNBSP}; pièces reçues. |\n"
    f"{ROWS}\n\n"
    "<!-- page 2 -->\n\n"
    "> Citation de [PERSONNE_3], *en italique*.\n\n"
    "---\n\n"
    f"Hors Windows-1252{NNBSP}: Ștefan, Łukasz, Nguyễn{NNBSP}; Jean{NBH}Pierre. "
    "Identifiant_sans_espace_" + "x" * 300 + ".\n"
)


def nows(text: str) -> str:
    return re.sub(r"\s+", "", text)


class _Records(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.items: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.items.append(record.getMessage())


def read(data: bytes) -> tuple[list[str], list[str], dict]:
    """Pages lues par pypdf en mode strict, avertissements et métadonnées / pages read strictly, warnings, metadata."""
    handler = _Records()
    logger = logging.getLogger("pypdf")
    logger.addHandler(handler)
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            reader = pypdf.PdfReader(io.BytesIO(data), strict=True)
            texts = [page.extract_text() for page in reader.pages]
            meta = dict(reader.metadata or {})
    finally:
        logger.removeHandler(handler)
    return texts, [str(w.message) for w in caught] + handler.items, meta


def md_tokens(md: str) -> list[str]:
    """Mots du Markdown, sans ses marques (titres, listes, tableaux, gras, page) / Markdown words, marks removed."""
    out = []
    for line in md.split("\n"):
        s = line.strip()
        if re.fullmatch(r"<!--\s*page\s+\d+\s*-->|[-|: ]*-{3,}[-|: ]*", s):
            continue
        s = re.sub(r"^(#{1,6}|[-*+>])\s+", "", s).replace("**", "").replace("|", " ")
        s = re.sub(r"(?<!\w)\*(\S[^*]*\S)\*(?!\w)", r"\1", s)
        out += s.split()
    return out


def test_signature_is_the_one_pipeline_export_calls() -> None:
    params = inspect.signature(pdfexport.build).parameters
    assert list(params) == ["markdown", "title", "lang", "final"]
    assert params["markdown"].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
    assert all(params[k].kind is inspect.Parameter.KEYWORD_ONLY for k in ("title", "lang", "final"))
    assert pdfexport.MIME == "application/pdf" and "build(markdown: str, *, title: str" in pdfexport.__doc__


def test_opens_strictly_and_extracted_text_equals_the_drawn_text() -> None:
    started = time.perf_counter()
    rendered = pdfexport.render(MD, title="Courrier fictif.docx", lang="fr")
    assert time.perf_counter() - started < 5
    texts, notes, _meta = read(rendered.pdf)
    assert notes == []  # ouvert par pypdf en mode strict, sans avertissement / strict open, no warning
    assert len(texts) == len(rendered.pages) >= 2
    for k, (extracted, drawn) in enumerate(zip(texts, rendered.pages, strict=True)):
        assert nows(extracted) == nows(drawn), k
    joined = nows("".join(texts))
    assert Counter(TAG_RE.findall(joined)) == Counter(TAG_RE.findall(MD))  # chaque balise, intacte / every tag
    missing = [t for t in md_tokens(MD) if nows(t) not in joined]
    assert missing == []  # tout le texte relu est là / all reviewed text is there
    for word in SECRET_WORDS:
        assert word not in joined and nows(word) not in joined
    assert pdfexport.build(MD, title="Courrier fictif.docx") == rendered.pdf  # mêmes octets / same bytes


def test_french_characters_survive_extraction() -> None:
    texts, _notes, _meta = read(pdfexport.build(MD, title="x", lang="fr"))
    joined = "".join(texts)
    for ch in (NNBSP, NBSP, "’", "«", "»", "œ", "Œ", "€", "Ÿ", NBH, "Ș", "Ł", "ễ", "—"):
        assert joined.count(ch) >= MD.count(ch) > 0, f"U+{ord(ch):04X}"


def test_metadata_holds_the_title_and_producer_only() -> None:
    data = pdfexport.build(MD, title="Courrier_[PERSONNE_1].docx", lang="fr")
    _texts, _notes, meta = read(data)
    assert meta == {"/Title": "Courrier_[PERSONNE_1]", "/Producer": f"Gardien RGPD Local {__version__}"}
    for key in (b"/Author", b"/Creator", b"/CreationDate", b"/ModDate", b"/Subject", b"/Keywords", b"/Metadata"):
        assert key not in data
    for name in (os.environ.get("USERNAME"), os.environ.get("COMPUTERNAME"), os.environ.get("USERDOMAIN")):
        if name and len(name) >= 3:
            assert name.encode() not in data and name not in str(meta)
    assert b"/Lang (fr-FR)" in data and b"/Lang (en-GB)" in pdfexport.build("x", title="t", lang="en")
    assert b"PDF/A" not in data and b"pdfaid" not in data  # jamais présenté comme PDF/A / never claimed as PDF/A


def test_header_note_title_and_page_numbers() -> None:
    for lang in ("fr", "en"):
        for final in (False, True):
            rendered = pdfexport.render(MD, title="Rapport [PERSONNE_9].pdf", lang=lang, final=final)
            note = pdfexport.NOTES[(lang, final)]
            total = len(rendered.pages)
            for k, page in enumerate(rendered.pages, 1):
                lines = page.split("\n")
                assert lines[0] == note and lines[-1] == f"Page {k} / {total}"
            assert "Rapport [PERSONNE_9]" in rendered.pages[0].split("\n")[1]
            assert all("Rapport [PERSONNE_9]" not in p for p in rendered.pages[1:])
    assert pdfexport.NOTES[("fr", False)] == "Version protégée par Gardien RGPD — mise en page d’origine non reprise"
    assert pdfexport.NOTES[("en", False)] == "Protected by Gardien RGPD — original layout not kept"
    assert pdfexport.display_title("") == "document" and pdfexport.display_title("Note v1.2") == "Note v1.2"


def test_page_markers_start_new_pages_without_blank_ones() -> None:
    md = ("<!-- page 1 -->\n\nUn [PERSONNE_1].\n\n<!-- page 2 -->\n\nDeux.\n\n<!-- page 3 -->\n\n<!-- page 4 -->\n\n"
          "Trois.\n\n<!-- page 5 -->\n")
    rendered = pdfexport.render(md, title="Pages", lang="fr")
    assert len(rendered.pages) == 3
    assert ["Un [PERSONNE_1]." in rendered.pages[0], "Deux." in rendered.pages[1], "Trois." in rendered.pages[2]] == [
        True, True, True]
    texts, notes, _meta = read(rendered.pdf)
    assert notes == [] and [nows(t) for t in texts] == [nows(p) for p in rendered.pages]


def test_fifty_pages_in_under_five_seconds_and_twenty_under_a_megabyte() -> None:
    section = (f"## Section\n\n{DECISION * 6}\n\n| Nom | Courriel |\n| --- | --- |\n"
               + "\n".join(f"| [PERSONNE_{k}] | [EMAIL_{k}] |" for k in range(1, 12)) + "\n\n")
    long_md = section * 90
    started = time.perf_counter()
    rendered = pdfexport.render(long_md, title="Long", lang="fr")
    assert time.perf_counter() - started < 5 and len(rendered.pages) >= 50
    twenty = pdfexport.render(section * 31, title="Vingt", lang="fr")
    assert 18 <= len(twenty.pages) <= 24 and len(twenty.pdf) < 1_000_000
    texts, notes, _meta = read(twenty.pdf)
    assert notes == [] and Counter(TAG_RE.findall(nows("".join(texts)))) == Counter(TAG_RE.findall(section * 31))


def _with_fs_type(data: bytes, value: int) -> bytes:
    """Copie d'une police avec un autre champ OS/2 fsType / copy of a font with another OS/2 fsType."""
    count = struct.unpack(">H", data[4:6])[0]
    for i in range(count):
        tag, _chk, off, _length = struct.unpack(">4sIII", data[12 + 16 * i:28 + 16 * i])
        if tag == b"OS/2":
            return data[:off + 8] + struct.pack(">H", value) + data[off + 10:]
    raise AssertionError("OS/2")


def _system_font(name: str) -> bytes:
    path = pdfexport.font_dir() / name
    if not path.is_file():
        pytest.skip(f"{name} absente / missing")
    return path.read_bytes()


def test_font_licence_forbids_restricted_and_bitmap_only_embedding() -> None:
    data = _system_font("arial.ttf")
    for allowed in (0x0000, 0x0004, 0x0008, 0x0100):
        TrueTypeFont(_with_fs_type(data, allowed))
    for refused in (0x0002, 0x0200, 0x0208):
        with pytest.raises(ValueError):
            TrueTypeFont(_with_fs_type(data, refused))
    with pytest.raises(ValueError):
        TrueTypeFont(b"wOF2" + data[4:])  # ni WOFF2 ni police inconnue / neither WOFF2 nor unknown fonts


def test_falls_back_to_arial_then_fails_clearly(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    segoe = tmp_path / "restreinte"
    segoe.mkdir()
    (segoe / "segoeui.ttf").write_bytes(_with_fs_type(_system_font("segoeui.ttf"), 0x0002))
    (segoe / "arial.ttf").write_bytes(_system_font("arial.ttf"))
    (segoe / "arialbd.ttf").write_bytes(_system_font("arialbd.ttf"))
    monkeypatch.setattr(pdfexport, "font_dir", lambda: segoe)
    rendered = pdfexport.render(MD, title="Repli", lang="fr")
    assert rendered.family == "Arial" and b"Arial" in rendered.pdf and b"SegoeUI" not in rendered.pdf
    texts, notes, _meta = read(rendered.pdf)
    assert notes == [] and Counter(TAG_RE.findall(nows("".join(texts)))) == Counter(TAG_RE.findall(MD))
    assert NBH in "".join(texts)  # glyphe absent d'Arial : le caractère reste dans le texte / char kept in the text
    empty = tmp_path / "vide"
    empty.mkdir()
    monkeypatch.setattr(pdfexport, "font_dir", lambda: empty)
    with pytest.raises(PdfExportError) as caught:
        pdfexport.build(MD, title="x", lang="fr")
    err = caught.value
    assert (err.code, err.http_status, err.fr, err.en) == ("pdf_export_failed", 409, pdfexport.NO_FONT_FR,
                                                          pdfexport.NO_FONT_EN)
    assert f"créé{NNBSP}:" in err.fr and "Segoe UI" in err.en and "[PERSONNE" not in str(err)


def test_unexpected_failures_and_limits_give_a_bilingual_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(_text: str) -> list:
        raise RuntimeError("Camille Dubreuil")

    monkeypatch.setattr(pdfexport, "parse", broken)
    with pytest.raises(PdfExportError) as caught:
        pdfexport.build(MD, title="x")
    assert caught.value.fr == pdfexport.FAILED_FR and "Camille" not in str(caught.value)
    assert caught.value.__cause__ is None
    monkeypatch.undo()
    monkeypatch.setattr(pdfexport, "MAX_PAGES", 1)
    with pytest.raises(PdfExportError) as too_long:
        pdfexport.build(MD, title="x")
    assert too_long.value.fr == pdfexport.TOO_LONG_FR and f"au plus){NNBSP}:" in too_long.value.fr
    for text in (pdfexport.FAILED_FR, pdfexport.NO_FONT_FR, pdfexport.TOO_LONG_FR, *pdfexport.NOTES.values()):
        assert "'" not in text and " :" not in text
    # Revue (final-ux-docs) : seuls les exports que le menu montre toujours, jamais le Word absent du menu d'un
    # tableur ou d'un texte collé / only exports the menu always shows, never the Word item a spreadsheet lacks.
    for text in (pdfexport.FAILED_FR, pdfexport.FAILED_EN, pdfexport.NO_FONT_FR, pdfexport.NO_FONT_EN):
        assert "Word" not in text and "(.md" in text


def test_hostile_markdown_renders_and_stays_consistent() -> None:
    wide = ("| " + " | ".join(f"Colonne {k}" for k in range(25)) + " |\n|" + " --- |" * 25 + "\n| "
            + " | ".join(f"[PERSONNE_{k + 1}]" for k in range(25)) + " |\n")
    huge_header = "| " + "en-tête " * 400 + "| b |\n| --- | --- |\n| [EMAIL_1] | 2 |\n"
    cases = (wide, huge_header, ">" * 400 + " profond", "x" * 20_000, "\n".join(f"{'  ' * k}- niveau {k}"
                                                                              for k in range(60)),
             "a\x00b\x0bc [PERSONNE_1]", "```\n" + "ligne\n" * 300 + "```", "")
    for md in cases:
        rendered = pdfexport.render(md, title="Essai", lang="en")
        texts, notes, _meta = read(rendered.pdf)
        assert notes == [] and [nows(t) for t in texts] == [nows(p) for p in rendered.pages]
        assert Counter(TAG_RE.findall(nows("".join(texts)))) == Counter(TAG_RE.findall(md))
