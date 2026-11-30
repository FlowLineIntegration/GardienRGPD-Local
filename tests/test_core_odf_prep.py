"""Copie OpenDocument préparée pour le convertisseur (revue des fuites ODF) / OpenDocument copy for the converter.

LibreOffice Impress et Draw enregistrent les commentaires des diapositives en `officeooo:annotation` ; le convertisseur
du moteur ne connaît que `office:annotation` et lisait ces commentaires comme du texte de la diapositive (version
protégée, Markdown, Word et PDF en texte seul), alors que le fichier dans son format les retirait. Impress and Draw save
slide comments as `officeooo:annotation`; the converter read them as slide text.

Données fictives ; vrai moteur, vrai bac à sable / fictitious data; real engine, real sandbox.
"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest

from _core_support import FakeAnalyzer, use_tmp_home
from gardien import engine as engine_mod
from gardien import odfprep
from gardien.engine import ENGINE, EngineError
from gardien.events import EventBus
from gardien.pipeline import Pipeline
from gardien.settings import Settings
from gardien.store import Library
from samefmt_odf_docs import HDR, NS, ODP_MIME, ODT_MIME, content_xml, package

ODF_PREPARED = engine_mod._ODF_PREPARED  # = odfprep.ROUTES
MARK = "Zorglubcomment"
COMMENT = ('<officeooo:annotation svg:x="20cm" svg:y="1cm" svg:width="0.6cm" svg:height="0.6cm">'
           '<dc:creator>Relecteur</dc:creator><dc:date>2026-03-02T09:00:00.000000000</dc:date>'
           f'<text:p>Note interne {MARK} : ne pas diffuser, Mme Camille Fictive est enceinte.</text:p>'
           '</officeooo:annotation>')


def _frame(cls: str, text: str, y: str = "1cm") -> str:
    return (f'<draw:frame presentation:class="{cls}" draw:name="{cls}" svg:width="20cm" svg:height="3cm" svg:x="1cm" '
            f'svg:y="{y}"><draw:text-box><text:p>{text}</text:p></draw:text-box></draw:frame>')


def deck(comment: str = COMMENT, mime: str = ODP_MIME) -> bytes:
    pages = ('<draw:page draw:name="P1" draw:master-page-name="Default">'
             + _frame("title", "Suivi du dossier") + _frame("outline", "Entretien avec Mme Camille Fictive.", "5cm")
             + comment + '</draw:page>'
             '<draw:page draw:name="P2" draw:master-page-name="Default">'
             + _frame("title", "Décisions") + _frame("outline", "Rien de particulier.", "5cm") + '</draw:page>')
    return package(mime, content_xml(pages, kind="presentation"))


def flat_deck() -> bytes:
    pages = ('<draw:page draw:name="P1">' + _frame("title", "Suivi du dossier") + COMMENT + '</draw:page>')
    return (f'{HDR}<office:document {NS} office:mimetype="{ODP_MIME}"><office:body><office:presentation>{pages}'
            '</office:presentation></office:body></office:document>').encode()


def hidden_field_odt() -> bytes:
    body = ('<text:p>Visible <text:hidden-text text:condition="ooow:1" text:string-value="Zorglubhidden" '
            'text:is-hidden="true">Zorglubhidden</text:hidden-text> fin du paragraphe.</text:p>'
            '<text:p>Montré <text:hidden-text text:condition="ooow:0" text:string-value="Affiché" '
            'text:is-hidden="false">Affiché</text:hidden-text> ici.</text:p>')
    return package(ODT_MIME, content_xml(body))


def test_impress_comments_are_not_read_as_slide_text() -> None:
    for data, name in ((deck(), "deck.odp"), (deck(mime=ODP_MIME + "-template"), "deck.otp"),
                       (flat_deck(), "deck.fodp")):
        converted = ENGINE.convert(data, name, settings=Settings())
        assert MARK not in converted.markdown, name
        assert "Suivi du dossier" in converted.markdown, name
        assert converted.dropped.get("comments") == 1, (name, converted.dropped)


def test_hidden_field_content_is_not_read() -> None:
    converted = ENGINE.convert(hidden_field_odt(), "champ.odt", settings=Settings())
    assert "Zorglubhidden" not in converted.markdown
    assert "Visible" in converted.markdown and "fin du paragraphe." in converted.markdown
    assert "Affiché" in converted.markdown  # champ affiché : lu / shown field: read
    assert converted.dropped.get("hidden_text") == 1


def test_documents_without_extended_comments_are_converted_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    plain = deck(comment="")
    seen: list[bytes] = []
    import gdprguardian.convert as convert_pkg  # importé par convert() à chaque appel / imported on each call

    original = convert_pkg.to_markdown

    def spy(data: bytes, *args, **kwargs):
        seen.append(bytes(data))
        return original(data, *args, **kwargs)

    monkeypatch.setattr(convert_pkg, "to_markdown", spy)
    ENGINE.convert(plain, "deck.odp", settings=Settings())
    assert seen == [plain]  # mêmes octets : aucune copie / same bytes: no copy
    seen.clear()
    ENGINE.convert(deck(), "deck.odp", settings=Settings())
    assert seen and seen[0] != deck()
    with zipfile.ZipFile(io.BytesIO(seen[0])) as z:
        assert z.namelist()[0] == "mimetype" and z.getinfo("mimetype").compress_type == zipfile.ZIP_STORED
        assert b"officeooo:annotation" not in z.read("content.xml")


def test_a_copy_that_cannot_be_prepared_refuses_the_document(monkeypatch: pytest.MonkeyPatch) -> None:
    """Au moindre doute, refus : jamais le document converti sans cette étape / when in doubt, refusal: never
    converted without this step."""
    def refused(data: bytes, timeout_s: float):
        raise odfprep.PrepRefused

    def failed(data: bytes, timeout_s: float):
        raise odfprep.PrepFailed

    for fake in (refused, failed):
        monkeypatch.setattr(odfprep, "for_converter", fake)
        with pytest.raises(EngineError) as info:
            ENGINE.convert(deck(), "deck.odp", settings=Settings())
        assert info.value.code == "document_error"
    # Paquet que le convertisseur refuse aussi : son propre message / a package the converter refuses too.
    monkeypatch.setattr(odfprep, "for_converter", refused)
    with pytest.raises(EngineError) as info:
        ENGINE.convert(b"PK\x03\x04 pas un zip", "deck.odp", settings=Settings())
    assert info.value.code != "internal_error"


def test_prepared_routes_match() -> None:
    assert ODF_PREPARED == odfprep.ROUTES


def test_sandbox_target_refuses_an_unreadable_package() -> None:
    with pytest.raises(odfprep.PrepRefused):
        odfprep.for_converter(b"PK\x03\x04 pas un zip", 60.0)
    data, counts = odfprep.for_converter(deck(), 60.0)
    assert counts == {"comments": 1}
    assert data != deck()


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


def _texts(data: bytes) -> str:
    if data[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            return "\n".join(z.read(n).decode("utf-8", "replace") for n in z.namelist())
    if data[:5] == b"%PDF-":
        from pypdf import PdfReader

        return "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages)
    return data.decode("utf-8", "replace")


def test_impress_comment_reaches_no_export(pipe: Pipeline) -> None:
    doc_id = pipe.import_bytes(deck(), "Suivi.odp")
    pipe.wait(doc_id, until="analyzed", timeout=180)
    pipe.wait(doc_id, until="file", timeout=180)
    detail = pipe.detail(doc_id)
    assert detail["status"] in ("ready", "analyzed") and MARK not in detail["protected_markdown"]
    assert detail["dropped"].get("comments") == 1
    assert detail["file_export"]["state"] == "ready", detail["file_export"]
    for fmt in ("md", "txt", "html", "json", "docx", "pdf", "file"):
        data, _name, _mime = pipe.export(doc_id, fmt)
        assert MARK.lower() not in _texts(data).lower(), fmt
