"""Export dans le format du document, chaîne complète / same-format export through the pipeline (contract §5 G4).

Vrai moteur, vrai bac à sable, faux analyseur (mots connus). Un .docx ressort en .docx (protégé, puis final après les
décisions), un tableur en .xlsx ; le détail dit l'état sans déchiffrer le fichier ; un échec du fichier ne fait jamais
échouer l'import ; effacements et conservation ; Word et PDF en texte seul ; aiguillage des imports d'après le contenu.
Real engine, real sandbox, fake analyser. A .docx comes out as a .docx (protected, then final after decisions), a
spreadsheet as an .xlsx; the detail tells the state without decrypting; a file failure never fails the import.
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from _core_support import DETAIL_KEYS, FILE_EXPORT_KEYS, FakeAnalyzer, make_docx, make_pdf, make_xlsx, use_tmp_home
from gardien import masking, samefmt
from gardien.engine import ENGINE
from gardien.events import EventBus
from gardien.pipeline import Pipeline, PipelineError
from gardien.settings import Settings
from gardien.store import Library

NNBSP = chr(0x202F)
SECRETS = ("Camille", "Fictive", "Laurent", "Exemple", "06 98 76 54 32", "Auteur Fictif")


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    return use_tmp_home(tmp_path, monkeypatch)


class Env:
    def __init__(self, root: Path, settings: Settings) -> None:
        self.settings = settings
        self.library = Library(root / "lib")
        self.bus = EventBus(maxsize=100000)
        self.pipe = Pipeline(self.library, ENGINE, FakeAnalyzer(), self.bus, settings_loader=lambda: self.settings,
                             maintenance=False)

    def close(self) -> None:
        self.pipe.shutdown()
        self.library.close()


@pytest.fixture
def env(home: Path, tmp_path: Path):
    e = Env(tmp_path, Settings())
    yield e
    e.close()


def docx_letter() -> bytes:
    return make_docx("Compte rendu", ["Réunion avec Mme Camille Fictive et M. Laurent Exemple.",
                                      "Mme Fictive est suivie pour un diabète depuis 2019.",
                                      "Elle reste adhérente du syndicat."],
                     rows=[("Nom", "Téléphone"), ("Laurent Exemple", "06 98 76 54 32")])


def docx_text(data: bytes) -> str:
    """Texte de toutes les parties XML du .docx / text of every XML part."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        parts = [z.read(n).decode("utf-8", "replace") for n in z.namelist() if n.endswith((".xml", ".rels"))]
    return "\n".join(re.sub(r"<[^>]+>", " ", p) for p in parts)


def journal(env: Env, action: str) -> list[dict]:
    return [j["details"] for j in reversed(env.library.journal_list()) if j["action"] == action]


def ready(env: Env, data: bytes, name: str, until: str = "ready") -> str:
    """Document prêt ET son fichier dans son format construit (après « ready », contrat partagé) / document ready AND
    its same-format file built (after "ready", shared contract)."""
    doc_id = env.pipe.import_bytes(data, name)
    summary = env.pipe.wait(doc_id, until=until, timeout=180)  # type: ignore[arg-type]
    assert summary["status"] in ("ready", "queued", "analyzing", "analyzed"), summary
    env.pipe.wait(doc_id, until="file", timeout=180)
    return doc_id


def test_docx_import_builds_the_protected_file_and_exports_it(env: Env) -> None:
    doc_id = ready(env, docx_letter(), "CR_Camille_Fictive.docx", until="analyzed")
    rep = env.library.get_json(doc_id, "report", None)
    info = rep["file"]
    assert info["state"] == "ready", info
    assert info["ext"] == "docx" and info["layout"] is True and info["size"] > 0 and info["text_docx"] is False
    assert env.library.has_blob(doc_id, "protected_file") and env.library.has_blob(doc_id, "protected_file_map")
    fmap = env.library.get_json(doc_id, "protected_file_map", None)
    dumped = json.dumps(fmap, ensure_ascii=False)
    assert fmap["v"] == info["v"] == samefmt.types.FORMAT_VERSION and fmap["family"] == "word"
    assert fmap["md_len"] == len(env.library.get_text(doc_id, "protected_md"))
    for secret in (*SECRETS, "diabète", "Réunion", "syndicat"):  # positions seulement / offsets only
        assert secret not in dumped
    # Le registre dit l'état à « ready » : le fichier se construit ensuite / the journal tells the state at "ready".
    assert journal(env, "anonymize")[-1]["file"] == "preparing" and journal(env, "anonymize")[-1]["file_code"] is None
    detail = env.pipe.detail(doc_id)
    assert set(detail) == DETAIL_KEYS and set(detail["file_export"]) == FILE_EXPORT_KEYS
    fe = detail["file_export"]
    assert fe["state"] == "ready" and fe["ext"] == "docx" and fe["layout"] is True and fe["reason"] is None
    assert fe["removed"].get("properties") == 1 and fe["text_docx"] is False and fe["text_pdf"] is True
    assert detail["export_title"] == detail["title"] and "[PERSONNE_1]" in detail["title"]
    # Avant toute décision : le fichier protégé tel quel / before any decision: the stored file as is.
    data, name, mime = env.pipe.export(doc_id, "file")
    assert data == env.library.get_blob(doc_id, "protected_file")
    assert name.endswith("version protégée.docx") and mime == samefmt.MIME["docx"]
    text = docx_text(data)
    for secret in SECRETS:
        assert secret not in text
    assert "[PERSONNE_" in text and "diabète" in text
    assert journal(env, "export")[-1] == {"format": "file", "ext": "docx", "final": False}
    # Après les décisions : la version finale, mêmes balises que final_md / after decisions: the final version.
    env.pipe.apply_recommendations(doc_id)
    final_md = env.library.get_text(doc_id, "final_md")
    assert final_md and "diabète" not in final_md
    data, name, _ = env.pipe.export(doc_id, "file")
    assert name.endswith("version finale.docx")
    text = docx_text(data)
    assert "diabète" not in text and "[SANTE_1]" in text
    tags = set(masking.TAG_RE.findall(text))
    assert {f"[{a}_{b}]" for a, b in tags} <= set(re.findall(r"\[[A-Z_]+_\d+\]", final_md))
    assert journal(env, "export")[-1] == {"format": "file", "ext": "docx", "final": True}


def test_detail_never_decrypts_the_file(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    doc_id = ready(env, docx_letter(), "lettre.docx")
    real = env.library.get_blob

    def guarded(doc: str, kind: str) -> bytes | None:
        if kind in ("protected_file", "protected_file_map"):
            raise AssertionError("detail() decrypted the file")
        return real(doc, kind)

    monkeypatch.setattr(env.library, "get_blob", guarded)
    assert env.pipe.detail(doc_id)["file_export"]["state"] == "ready"
    env.library.delete_blob(doc_id, "protected_file")  # « prêt » sans le fichier / "ready" without the blob
    fe = env.pipe.detail(doc_id)["file_export"]
    assert fe["state"] == "unavailable" and fe["reason"]["code"] == "file_internal" and fe["text_docx"] is True


def test_text_and_pdf_have_no_same_format_file(env: Env) -> None:
    text_id = env.pipe.import_text("Réunion de service lundi avec Mme Camille Fictive.", title="note")
    env.pipe.wait(text_id, until="ready", timeout=60)
    fe = env.pipe.detail(text_id)["file_export"]
    assert fe == {"state": "none", "ext": None, "layout": False, "removed": {}, "reason": None, "text_docx": False,
                  "text_pdf": True}
    txt_id = ready(env, b"Bonjour Mme Camille Fictive.", "note.txt")
    assert env.pipe.detail(txt_id)["file_export"]["text_docx"] is False
    pdf_id = ready(env, make_pdf([["Compte rendu", "Mme Camille Fictive est suivie."]]), "cr.pdf")
    fe = env.pipe.detail(pdf_id)["file_export"]
    assert fe["state"] == "none" and fe["text_docx"] is True and fe["text_pdf"] is True
    with pytest.raises(PipelineError) as info:
        env.pipe.export(pdf_id, "file")
    err = info.value
    assert err.code == "file_unavailable" and err.http_status == 409 and f"indisponible{NNBSP}:" in err.fr
    assert "texte seul (Word ou PDF) et les exports en texte" in err.fr and "text-only Word or PDF and the text " \
        "exports" in err.en
    assert journal(env, "anonymize")[-1]["file"] == "none"


def test_text_only_word_and_pdf_exports(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    pdf_id = ready(env, make_pdf([["Compte rendu", "Mme Camille Fictive est suivie pour un diabete."]]),
                   "Dossier_Camille_Fictive.pdf")
    data, name, mime = env.pipe.export(pdf_id, "docx")
    assert data.startswith(b"PK") and name.endswith("version protégée.docx") and mime == samefmt.MIME["docx"]
    assert "Camille" not in docx_text(data)
    data, name, mime = env.pipe.export(pdf_id, "pdf")
    assert data.startswith(b"%PDF") and name.endswith("version protégée.pdf") and mime == "application/pdf"
    assert [j["format"] for j in journal(env, "export")] == ["docx", "pdf"]
    from gardien import pdfexport, wordexport

    def boom(*_a: object, **_k: object) -> bytes:
        raise RuntimeError("Camille")

    monkeypatch.setattr(wordexport, "build", boom)
    monkeypatch.setattr(pdfexport, "build", boom)
    for fmt, code in (("docx", "docx_export_failed"), ("pdf", "pdf_export_failed")):
        with pytest.raises(PipelineError) as info:
            env.pipe.export(pdf_id, fmt)
        assert info.value.code == code and info.value.http_status == 409 and "Camille" not in str(info.value)
    with pytest.raises(PipelineError) as info:
        env.pipe.export(pdf_id, "exe")
    assert info.value.code == "invalid_format" and info.value.http_status == 400


def test_spreadsheet_gives_an_xlsx_and_capture_failures_a_code(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    rows = [["Nom", "Prénom", "Email"], ["Fictive", "Camille", "camille.fictive@exemple.fr"]]
    doc_id = ready(env, make_xlsx(rows), "liste.xlsx")
    fe = env.pipe.detail(doc_id)["file_export"]
    assert fe["state"] == "ready" and fe["ext"] == "xlsx" and fe["layout"] is True, fe
    data, name, mime = env.pipe.export(doc_id, "file")
    assert data.startswith(b"PK") and name.endswith(".xlsx") and mime == samefmt.MIME["xlsx"]
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        raw = b"".join(z.read(n) for n in z.namelist())
    assert b"camille.fictive@exemple.fr" not in raw
    from gardien.samefmt.sheets import capture

    monkeypatch.setattr(capture, "engine_ok", lambda: False)
    other = ready(env, make_xlsx(rows), "autre.xlsx")
    fe = env.pipe.detail(other)["file_export"]
    assert fe["state"] == "unavailable" and fe["reason"]["code"] == "file_engine_version" and fe["text_docx"]
    assert journal(env, "anonymize")[-1]["file"] == "unavailable"
    assert journal(env, "anonymize")[-1]["file_code"] == "file_engine_version"
    with pytest.raises(PipelineError) as info:
        env.pipe.export(other, "file")
    assert info.value.code == "file_unavailable"


def test_slideshow_and_template_decks_import_and_export_as_pptx(env: Env) -> None:
    """Un vrai .ppsx et un vrai .potx s'ajoutent (ils étaient refusés par le convertisseur) et ressortent en .pptx,
    sans les valeurs masquées / a real .ppsx and .potx import and come out as a .pptx without the masked values."""
    from samefmt_ooxml_docs import DECK_SECRETS, as_variant, deck_pptx

    for ext in (".ppsx", ".potx"):
        doc_id = ready(env, as_variant(deck_pptx(), ext), "conseil" + ext)
        detail = env.pipe.detail(doc_id)
        assert detail["status"] != "error" and detail["kind"] == "pptx", detail["error"]
        fe = detail["file_export"]
        assert fe["state"] == "ready" and fe["ext"] == "pptx" and fe["layout"] is True, fe
        data, name, mime = env.pipe.export(doc_id, "file")
        assert name.endswith("version protégée.pptx") and mime == samefmt.MIME["pptx"]
        text = docx_text(data)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            types = z.read("[Content_Types].xml").decode("utf-8")
        assert "presentationml.presentation.main+xml" in types and "slideshow" not in types and "template" not in types
        for secret in DECK_SECRETS:
            if secret not in detail["protected_markdown"]:
                assert secret not in text, secret


def test_genuine_xls_gives_a_values_workbook_and_its_final_version(env: Env) -> None:
    """Un vrai .xls (BIFF8) : classeur .xlsx de valeurs seulement, sans valeur masquée, puis sa version finale après
    une décision / a genuine BIFF8 .xls gives a values-only .xlsx, then its final version after a decision."""
    from samefmt_xls_docs import OLE_SIGNATURE, XLS_SECRETS, suivi_xls

    data = suivi_xls()
    assert data.startswith(OLE_SIGNATURE)
    doc_id = ready(env, data, "ancien suivi.xls", until="analyzed")
    detail = env.pipe.detail(doc_id)
    assert detail["kind"] == "xls" and detail["tabular"] is True
    fe = detail["file_export"]
    assert fe["state"] == "ready" and fe["ext"] == "xlsx" and fe["layout"] is False, fe
    out, name, mime = env.pipe.export(doc_id, "file")
    assert name.endswith("version protégée.xlsx") and mime == samefmt.MIME["xlsx"]
    with zipfile.ZipFile(io.BytesIO(out)) as z:
        raw = b"".join(z.read(n) for n in z.namelist()).decode("utf-8", "replace")
        assert not any(n.startswith("docProps/") for n in z.namelist())
    for secret in XLS_SECRETS:
        assert secret not in raw, secret
    assert "diabète" in raw and "[PERSONNE_" in raw
    assert ENGINE.convert(out, "relu.xlsx", settings=Settings()).tabular
    health = next(s for s in detail["sections"] if any(f["category"] == "SANTE" for f in s["findings"]))
    env.pipe.decide(doc_id, health["id"], "mask_excerpts")
    out, name, _ = env.pipe.export(doc_id, "file")
    with zipfile.ZipFile(io.BytesIO(out)) as z:
        raw = b"".join(z.read(n) for n in z.namelist()).decode("utf-8", "replace")
    assert name.endswith("version finale.xlsx") and "diabète" not in raw and "[SANTE_1]" in raw


def test_a_failure_inside_protect_never_fails_the_import(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    from gardien.samefmt import sandbox

    def boom(*_a: object, **_k: object) -> None:
        raise RuntimeError("Camille Fictive")

    monkeypatch.setattr(sandbox, "run_protect", boom)
    doc_id = ready(env, docx_letter(), "lettre.docx")
    assert env.library.get(doc_id)["status"] in ("ready", "queued", "analyzing", "analyzed")
    fe = env.pipe.detail(doc_id)["file_export"]
    assert fe["state"] == "unavailable" and fe["reason"]["code"] == "file_internal"
    assert not env.library.has_blob(doc_id, "protected_file")
    assert env.pipe.export(doc_id, "md")[0]  # les exports en texte restent / text exports stay
    monkeypatch.setattr(samefmt, "protect", boom)  # même si protect levait / even if protect raised
    other = ready(env, docx_letter(), "autre.docx")
    assert env.pipe.detail(other)["file_export"]["reason"]["code"] == "file_internal"


def test_older_document_without_report_file(env: Env) -> None:
    doc_id = ready(env, docx_letter(), "lettre.docx")
    rep = env.library.get_json(doc_id, "report", None)
    del rep["file"]
    env.library.put_json(doc_id, "report", rep)
    fe = env.pipe.detail(doc_id)["file_export"]
    assert fe["state"] == "unavailable" and fe["reason"]["code"] == "older_document" and fe["text_docx"] is True
    assert f"Gardien{NNBSP}:" in fe["reason"]["fr"]
    with pytest.raises(PipelineError) as info:
        env.pipe.export(doc_id, "file")
    assert info.value.code == "file_unavailable" and "ajoutez-le de nouveau" in info.value.fr


def test_final_changed_rebuilds_the_final_version(env: Env) -> None:
    doc_id = ready(env, docx_letter(), "lettre.docx", until="analyzed")
    env.pipe.apply_recommendations(doc_id)
    good = env.library.get_text(doc_id, "final_md")
    env.library.put_blob(doc_id, "final_md", (good + "\n\nAncienne version.").encode())  # ancienne version
    with pytest.raises(PipelineError) as info:
        env.pipe.export(doc_id, "file")
    assert info.value.code == "final_changed" and info.value.http_status == 409
    assert f"mise à jour{NNBSP}:" in info.value.fr
    assert env.library.get_text(doc_id, "final_md") == good  # refaite / rebuilt
    data, name, _ = env.pipe.export(doc_id, "file")
    assert name.endswith("version finale.docx") and "diabète" not in docx_text(data)


def test_final_failure_is_a_clear_409(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    doc_id = ready(env, docx_letter(), "lettre.docx", until="analyzed")
    env.pipe.apply_recommendations(doc_id)

    def refuse(*_a: object, **_k: object) -> bytes:
        raise samefmt.SamefmtError("file_residual")

    monkeypatch.setattr(samefmt, "finalize", refuse)
    with pytest.raises(PipelineError) as info:
        env.pipe.export(doc_id, "file")
    err = info.value
    assert err.code == "file_final_failed" and err.http_status == 409
    assert "Un texte masqué restait visible" in err.fr
    assert err.en.endswith("Export the text-only version instead (Word or PDF).")
    assert err.fr.endswith("Exportez plutôt la version texte seul (Word ou PDF).") and ".md" not in err.fr
    # Le message ne cite que des exports du menu, et le serveur les accepte / only menu exports, which are accepted.
    for fmt, magic in (("docx", b"PK"), ("pdf", b"%PDF")):
        assert env.pipe.export(doc_id, fmt)[0].startswith(magic)


def test_delete_purge_all_and_retention(env: Env) -> None:
    keep = ready(env, docx_letter(), "garde.docx")
    assert (env.library.vault / keep / "protected_file.bin").exists()
    past = (datetime.now(UTC) - timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    env.library.update(keep, original_expires_at=past)
    assert env.pipe.purge_expired() == 1
    assert env.library.has_blob(keep, "protected_file") and env.library.has_blob(keep, "protected_file_map")
    gone = ready(env, docx_letter(), "efface.docx")
    env.pipe.delete(gone)
    assert not (env.library.vault / gone).exists()
    ready(env, docx_letter(), "encore.docx")
    assert env.pipe.delete_all() == 2
    assert not list(env.library.vault.rglob("protected_file*.bin"))


def test_content_routing_at_import(env: Env) -> None:
    """Addendum A2 : la page web enregistrée en .xls est lue comme une page, le classeur XML refusé clairement."""
    html = (b"<html><head><script>alert('Camille Fictive')</script></head><body><table><tr><td>Nom</td></tr>"
            b"<tr><td>Camille Fictive</td></tr></table></body></html>")
    doc_id = ready(env, html, "export.xls")
    detail = env.pipe.detail(doc_id)
    assert detail["kind"] == "html" and detail["tabular"] is False
    assert "<script" not in detail["protected_markdown"] and "alert" not in detail["protected_markdown"]
    assert detail["file_export"]["state"] == "none" and detail["file_export"]["text_docx"] is True
    with pytest.raises(PipelineError) as info:
        env.pipe.import_bytes(b"<?xml version=\"1.0\"?><office:document/>", "classeur.fods")
    assert info.value.code == "xml_spreadsheet" and info.value.http_status == 415
    bad = env.pipe.import_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(504), "ancien.doc")
    summary = env.pipe.wait(bad, until="ready", timeout=60)
    assert summary["status"] == "error" and summary["error"]["code"] == "legacy_office"
