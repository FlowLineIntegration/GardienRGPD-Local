"""Chaîne complète avec le vrai moteur et un FAUX analyseur / full pipeline, real engine, FAKE analyser."""

from __future__ import annotations

import json
import re
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from _core_support import (
    ANALYSIS_KEYS,
    DETAIL_KEYS,
    ENTITY_KEYS,
    FINDING_KEYS,
    LETTER,
    SECRET_WORDS,
    SECTION_KEYS,
    SUMMARY_KEYS,
    FakeAnalyzer,
    make_docx,
    make_pdf,
    make_xlsx,
    use_tmp_home,
)
from gardien.engine import ENGINE, TABULAR_WARNING, plain_note
from gardien.events import EventBus
from gardien.pipeline import Pipeline, PipelineError, recommend
from gardien.settings import Settings
from gardien.store import Library


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    return use_tmp_home(tmp_path, monkeypatch)


class Env:
    def __init__(self, root: Path, analyzer: FakeAnalyzer, settings: Settings) -> None:
        self.settings = settings
        self.library = Library(root / "lib")
        self.bus = EventBus(maxsize=100000)
        self.sub = self.bus.subscribe()
        self.analyzer = analyzer
        self.pipe = Pipeline(self.library, ENGINE, analyzer, self.bus, settings_loader=lambda: self.settings,
                             maintenance=False)

    def events(self) -> list[dict]:
        return self.sub.drain()

    def close(self) -> None:
        self.pipe.shutdown()
        self.library.close()


@pytest.fixture
def env(home: Path, tmp_path: Path):
    e = Env(tmp_path, FakeAnalyzer(), Settings())
    yield e
    e.close()


def make_env(tmp_path: Path, name: str, analyzer: FakeAnalyzer | None = None, **settings) -> Env:
    return Env(tmp_path / name, analyzer or FakeAnalyzer(), Settings(**settings))


def journal_dump(lib: Library) -> str:
    return json.dumps(lib.journal_list(), ensure_ascii=False) + lib.journal_csv()


def test_text_import_full_flow(env: Env) -> None:
    doc_id = env.pipe.import_text(LETTER, title="Courrier_Camille_Dubreuil-Martin")
    first = env.library.get(doc_id)
    assert set(first) == SUMMARY_KEYS and first["source"] == "app"
    summary = env.pipe.wait(doc_id, until="analyzed", timeout=60)
    assert summary["status"] == "analyzed" and summary["risk"] == "eleve"
    detail = env.pipe.detail(doc_id)
    assert set(detail) == DETAIL_KEYS
    assert detail["tabular"] is False  # C20 : un texte n'est pas un tableur / a text is no spreadsheet
    assert "Dubreuil" not in detail["title"] and "[PERSONNE_1]" in detail["title"]
    assert detail["settings"] == {"mode": "fort", "countries": ["FR"]}
    assert set(detail["analysis"]) == ANALYSIS_KEYS and detail["analysis"]["state"] == "done"
    assert detail["analysis"]["failed"] == 0 and detail["analysis"]["missing"] == 0
    assert detail["analysis"]["cancelled"] is False and detail["analysis_state"] == "done"
    assert env.library.get(doc_id)["analysis_state"] == "done"
    assert detail["analysis"]["model"] == "olala-mini-q5" and detail["analysis"]["prompt_version"] == "risque-1.0"
    for word in SECRET_WORDS:
        assert word not in detail["protected_markdown"]
    assert detail["identifiers_masked"] >= 6 and detail["chars"] == len(detail["protected_markdown"])
    assert all(set(e) == ENTITY_KEYS for e in detail["entities"])
    assert {"PERSONNE", "NIR", "IBAN"} <= {e["label"] for e in detail["entities"]}
    sections = detail["sections"]
    assert sections and all(set(s) == SECTION_KEYS for s in sections)
    assert all(set(f) == FINDING_KEYS for s in sections for f in s["findings"])
    health = next(s for s in sections if any(f["category"] == "SANTE" for f in s["findings"]))
    assert health["analyzed"] and health["level"] == "eleve" and health["recommended"] == "mask_excerpts"
    assert health["decision"] is None and detail["final_markdown"] is None and detail["final_counts"] == {}
    # Santé et syndicat tiennent dans un même passage (< 900 caractères) / health and union share one passage.
    assert detail["pending_decisions"] == 1 and detail["sensitive_sections"] == 1

    applied = env.pipe.apply_recommendations(doc_id)
    final = applied["final_markdown"]
    assert final and "diabète" not in final and "[SANTE_1]" in final and "[SYNDICAT_1]" in final
    assert applied["final_counts"]["SANTE"] == 2  # deux occurrences / two occurrences
    assert applied["pending_decisions"] == 0

    types = {e["type"] for e in env.events()}
    assert {"document.created", "document.updated", "section.analyzed", "analysis.progress"} <= types
    actions = [j["action"] for j in env.library.journal_list()]
    for action in ("import", "anonymize", "analyze_start", "analyze_done", "decision"):
        assert action in actions
    dump = journal_dump(env.library)
    for forbidden in (*SECRET_WORDS, "diabète", "syndicat", detail["title"], "PERSONNE_1"):
        assert forbidden not in dump


def test_original_view_links_spans_to_tags(env: Env) -> None:
    doc_id = env.pipe.import_text(LETTER)
    env.pipe.wait(doc_id, until="ready", timeout=60)
    view = env.pipe.original(doc_id)
    assert view["markdown"] == LETTER
    assert view["spans"] and all(set(s) == {"start", "end", "tag", "label"} for s in view["spans"])
    protected = env.pipe.detail(doc_id)["protected_markdown"]
    for span in view["spans"]:
        assert span["tag"] in protected
    names = [LETTER[s["start"]:s["end"]] for s in view["spans"] if s["label"] == "PERSONNE"]
    assert any("Dubreuil" in n for n in names)
    summary = env.library.get(doc_id)
    assert summary["original_available"] and summary["original_expires_at"]


def test_decisions_notes_and_errors(env: Env) -> None:
    doc_id = env.pipe.import_text(LETTER)
    env.pipe.wait(doc_id, until="analyzed", timeout=60)
    detail = env.pipe.detail(doc_id)
    union = next(s for s in detail["sections"] if any(f["category"] == "SYNDICAT" for f in s["findings"]))
    out = env.pipe.decide(doc_id, union["id"], "keep", note="  Information déjà publique, je garde.  ")
    kept = next(s for s in out["sections"] if s["id"] == union["id"])
    assert kept["decision"] == "keep" and kept["note"] == "Information déjà publique, je garde."
    assert out["final_markdown"] == out["protected_markdown"]  # garder ne change rien / keep changes nothing
    out = env.pipe.decide(doc_id, union["id"], "mask_section")
    # SANTE et SYNDICAT sont tous deux « élevés » : l'ordre de la taxonomie départage / taxonomy order breaks ties.
    assert "syndicat" not in out["final_markdown"] and out["final_counts"] == {"SANTE": 1}
    out = env.pipe.decide(doc_id, union["id"], "pending")
    assert out["final_markdown"] is None
    with pytest.raises(PipelineError) as info:
        env.pipe.decide(doc_id, union["id"], "explode")
    assert info.value.code == "invalid_decision" and info.value.http_status == 400
    with pytest.raises(PipelineError) as info:
        env.pipe.decide(doc_id, "s9999", "keep")
    assert info.value.code == "section_not_found"
    plain = next(s for s in detail["sections"] if not s["findings"])
    with pytest.raises(PipelineError) as info:
        env.pipe.decide(doc_id, plain["id"], "mask_excerpts")
    assert info.value.code == "no_verified_excerpt"
    with pytest.raises(PipelineError):
        env.pipe.decide("d_ffffffffff", "s0001", "keep")
    assert "Information déjà publique" not in journal_dump(env.library)


def test_cues_shown_before_analysis_and_unavailable_analyzer(home: Path, tmp_path: Path) -> None:
    e = make_env(tmp_path, "u", FakeAnalyzer(available=False))
    try:
        doc_id = e.pipe.import_text("Mme Camille Fictive est en arrêt maladie depuis lundi.\n\nRien d'autre.")
        summary = e.pipe.wait(doc_id, until="analyzed", timeout=60)
        assert summary["status"] == "ready" and summary["risk"] is None
        detail = e.pipe.detail(doc_id)
        assert detail["analysis"]["state"] == "unavailable"
        cue = detail["sections"][0]
        assert not cue["analyzed"] and cue["level"] == "faible" and cue["recommended"] == "keep"
        finding = cue["findings"][0]
        assert finding["source"] == "indice" and finding["category"] == "SANTE" and finding["verified"]
        assert finding["excerpt"] == "arrêt maladie" and "Indice lexical" in finding["reason"]
        assert detail["sensitive_sections"] == 1 and detail["pending_decisions"] == 1
        with pytest.raises(PipelineError) as info:
            e.pipe.analyze(doc_id)
        assert info.value.code == "analyzer_unavailable"
        out = e.pipe.decide(doc_id, cue["id"], "mask_excerpts")  # possible sans IA / works without AI
        assert "arrêt maladie" not in out["final_markdown"] and "[SANTE_1]" in out["final_markdown"]
    finally:
        e.close()


def test_auto_analyze_off_then_partial_reanalysis(home: Path, tmp_path: Path) -> None:
    e = make_env(tmp_path, "m", auto_analyze=False)
    try:
        doc_id = e.pipe.import_text(LETTER)
        assert e.pipe.wait(doc_id, until="analyzed", timeout=60)["status"] == "ready"
        assert e.analyzer.calls == []
        sections = e.pipe.detail(doc_id)["sections"]
        e.pipe.analyze(doc_id, [sections[1]["id"]])
        assert e.pipe.wait(doc_id, until="analyzed", timeout=30)["status"] == "analyzed"
        assert e.analyzer.calls == [sections[1]["id"]]
        detail = e.pipe.detail(doc_id)
        assert [s["analyzed"] for s in detail["sections"]].count(True) == 1
        assert detail["analysis"]["done"] == 1 and detail["analysis"]["total"] == 1
        e.pipe.analyze(doc_id)
        e.pipe.wait(doc_id, until="analyzed", timeout=30)
        assert all(s["analyzed"] for s in e.pipe.detail(doc_id)["sections"])
        with pytest.raises(PipelineError):
            e.pipe.analyze(doc_id, ["s9999"])
    finally:
        e.close()


def test_queue_fifo_and_cancel(home: Path, tmp_path: Path) -> None:
    analyzer = FakeAnalyzer(parallelism=1)
    analyzer.gate.clear()  # l'analyse bloque / analysis blocks
    e = make_env(tmp_path, "c", analyzer)
    try:
        docs = [e.pipe.import_text(LETTER), e.pipe.import_text(LETTER)]
        deadline = time.monotonic() + 30
        states: dict[str, str] = {}
        while time.monotonic() < deadline:
            states = {d: e.library.get(d)["status"] for d in docs}
            if sorted(states.values()) == ["analyzing", "queued"]:
                break
            time.sleep(0.05)
        assert sorted(states.values()) == ["analyzing", "queued"]  # un seul à la fois / one at a time
        first = next(d for d in docs if states[d] == "analyzing")
        second = next(d for d in docs if states[d] == "queued")
        assert e.pipe.detail(second)["analysis"]["state"] == "queued"
        assert e.pipe.detail(first)["analysis"]["state"] == "running"
        e.pipe.cancel_analysis(second)
        assert e.library.get(second)["status"] == "ready"
        e.pipe.cancel_analysis(first)
        analyzer.gate.set()
        summary = e.pipe.wait(first, until="analyzed", timeout=30)
        assert summary["status"] in ("analyzed", "ready")
        detail = e.pipe.detail(first)
        assert detail["analysis"]["done"] < detail["analysis"]["total"]  # arrêt en cours de route / stopped midway
        time.sleep(0.3)
        assert e.library.get(second)["status"] == "ready"  # jamais relancé / never restarted
        assert "analyze_cancel" in [j["action"] for j in e.library.journal_list()]
    finally:
        analyzer.gate.set()
        e.close()


def test_analyzer_failure_falls_back_to_cues(home: Path, tmp_path: Path) -> None:
    e = make_env(tmp_path, "f", FakeAnalyzer(fail_on="arrêt maladie"))
    try:
        doc_id = e.pipe.import_text("Il est en arrêt maladie.\n\n# Autre\n\nUn diabète.")
        e.pipe.wait(doc_id, until="analyzed", timeout=60)
        detail = e.pipe.detail(doc_id)
        broken = detail["sections"][0]
        # C1 : un passage en échec n'est pas « analysé » ; il ne garde que ses indices lexicaux (« à vérifier »).
        # C1: a failed passage is not "analysed"; it keeps its lexical cues only ("to check").
        assert not broken["analyzed"] and not broken["ok"] and broken["level"] == "faible"
        assert [f["source"] for f in broken["findings"]] == ["indice"]
        assert detail["analysis"]["state"] == "partial" and detail["analysis"]["failed"] == 1
        assert detail["analysis"]["missing"] == 0 and detail["risk"] == "eleve"
        assert e.library.get(doc_id)["analysis_state"] == "partial"
    finally:
        e.close()


def test_real_docx_and_pdf_conversion(env: Env) -> None:
    docx_bytes = make_docx("Compte rendu", ["Réunion avec Mme Camille Fictive et M. Laurent Exemple.",
                                            "Mme Fictive est suivie pour un diabète."],
                           rows=[("Nom", "Téléphone"), ("Laurent Exemple", "06 98 76 54 32")])
    d1 = env.pipe.import_bytes(docx_bytes, "CR_Camille_Dubreuil.docx")
    pdf = make_pdf([["Compte rendu", "Mme Camille Fictive est suivie pour un diabete."],
                    ["Page deux", "Elle doit des dettes a son voisin."]])
    d2 = env.pipe.import_bytes(pdf, "Dossier_Laurent_Moreau.pdf")
    s1 = env.pipe.wait(d1, until="analyzed", timeout=120)
    s2 = env.pipe.wait(d2, until="analyzed", timeout=120)
    # « Camille Dubreuil » du titre n'est pas « Camille Fictive » du texte (même prénom) : un nouveau numéro, jamais
    # [PERSONNE_1] (revue finale, pipeline.py:493) / the title's Camille Dubreuil is not the text's Camille Fictive.
    assert s1["status"] == "analyzed" and s1["kind"] == "docx"
    assert re.fullmatch(r"(CR_)?\[PERSONNE_([2-9])\]\.docx", s1["title"]), s1["title"]
    # Laurent Moreau n'est que dans le titre : le numéro suivant ceux du texte, jamais [PERSONNE_1], qui y désigne
    # Mme Fictive / a name found only in the title takes the next number, never the body's [PERSONNE_1].
    assert s2["title"] == "Dossier_[PERSONNE_2].pdf"
    assert s2["status"] == "analyzed" and s2["kind"] == "pdf" and s2["pages"] == 2
    detail = env.pipe.detail(d1)
    assert "06 98 76 54 32" not in detail["protected_markdown"] and detail["dropped"].get("metadata", 0) >= 1
    pdf_detail = env.pipe.detail(d2)
    assert {s["page"] for s in pdf_detail["sections"]} >= {1}
    assert all(s["page"] in (1, 2) for s in pdf_detail["sections"])
    assert any(f["category"] == "FINANCES" for s in pdf_detail["sections"] for f in s["findings"])


def test_spreadsheet_has_no_original(env: Env) -> None:
    xlsx = make_xlsx([["Nom", "Prénom", "Email"], ["Fictive", "Camille", "camille.fictive@exemple.fr"]])
    doc_id = env.pipe.import_bytes(xlsx, "liste.xlsx")
    summary = env.pipe.wait(doc_id, until="ready", timeout=120)
    assert summary["status"] in ("ready", "queued", "analyzing", "analyzed")
    assert not summary["original_available"] and env.pipe.original(doc_id) is None
    detail = env.pipe.detail(doc_id)
    assert TABULAR_WARNING in detail["warnings"] and "camille.fictive@exemple.fr" not in detail["protected_markdown"]
    assert detail["tabular"] is True  # C20 : pas de vue « Original » pour un tableur / no "Original" view


def test_detail_says_whether_the_document_is_a_spreadsheet_c20(env: Env) -> None:
    # C20 : « tabular » vient du rapport enregistré ; un document enregistré avant ce champ (rapport sans
    # « tabular ») est lu comme un document ordinaire. From the stored report; a document stored before the field
    # (report without "tabular") reads as an ordinary document.
    text_id = env.pipe.import_text("Réunion de service lundi.", title="note")
    env.pipe.wait(text_id, until="ready", timeout=60)
    assert env.pipe.detail(text_id)["tabular"] is False
    assert env.library.get_json(text_id, "report", None)["tabular"] is False
    csv_id = env.pipe.import_bytes(b"Nom;Email\nFictive;camille.fictive@exemple.fr\n", "liste.csv")
    # Jusqu'au fichier : sinon le travail d'après « ready » réécrit le rapport pendant que le test le modifie.
    # Until the file: otherwise the after-"ready" job rewrites the report while the test edits it.
    env.pipe.wait(csv_id, until="file", timeout=120)
    stored = env.library.get_json(csv_id, "report", None)
    assert stored["tabular"] is True and env.pipe.detail(csv_id)["tabular"] is True
    del stored["tabular"]  # rapport d'avant le champ / report from before the field
    env.library.put_json(csv_id, "report", stored)
    old = env.pipe.detail(csv_id)
    assert old["tabular"] is False and TABULAR_WARNING in old["warnings"]
    env.library.put_json(csv_id, "report", {})  # rapport vide / empty report
    assert env.pipe.detail(csv_id)["tabular"] is False
    # Une note brute du moteur enregistrée avant la table des notes est montrée en clair, une seule fois.
    # A raw engine note stored before the notes table is shown in plain words, once.
    raw = "Formules non évaluées : valeurs en cache seulement / formulas not evaluated: cached values only"
    env.library.put_json(csv_id, "report", {"warnings": [raw, raw, TABULAR_WARNING]})
    assert env.pipe.detail(csv_id)["warnings"] == [plain_note(raw), TABULAR_WARNING]
    assert "cache" not in plain_note(raw)


def test_import_errors(env: Env, tmp_path: Path) -> None:
    with pytest.raises(PipelineError) as info:
        env.pipe.import_bytes(b"PK\x03\x04", "archive.zip")
    assert info.value.code == "unsupported_format" and info.value.http_status == 415
    with pytest.raises(PipelineError) as info:
        env.pipe.import_path(tmp_path / "absent.pdf")
    assert info.value.code == "file_not_found"
    with pytest.raises(PipelineError):
        env.pipe.import_text("   ")
    doc_id = env.pipe.import_bytes(b"%PDF-1.4 broken", "Courrier_Camille_Dubreuil.pdf")
    summary = env.pipe.wait(doc_id, until="ready", timeout=60)
    assert summary["status"] == "error" and summary["error"]["code"] and summary["error"]["fr"]
    assert "Dubreuil" not in summary["title"] and summary["title"].endswith("[PERSONNE_1].pdf")
    assert any(e["type"] == "toast" and e["level"] == "error" for e in env.events())
    with pytest.raises(PipelineError):
        env.pipe.analyze(doc_id)
    with pytest.raises(PipelineError):
        env.pipe.export(doc_id, "md")


def test_import_path_reads_file(env: Env, tmp_path: Path) -> None:
    path = tmp_path / "Notes_Jean_Dupont.md"
    path.write_text("# Notes\n\nAppeler M. Jean Dupont au 06 12 34 56 78.\n", encoding="utf-8")
    doc_id = env.pipe.import_path(path)
    summary = env.pipe.wait(doc_id, until="ready", timeout=60)
    assert summary["kind"] == "md" and summary["title"] == "Notes_[PERSONNE_1].md"
    assert "06 12 34 56 78" not in env.pipe.detail(doc_id)["protected_markdown"]


def test_original_not_kept_when_disabled(home: Path, tmp_path: Path) -> None:
    for kw in ({"keep_original": False}, {"retention_days": 0}):
        e = make_env(tmp_path, "k" + str(len(kw)) + next(iter(kw)), **kw)
        try:
            doc_id = e.pipe.import_text(LETTER)
            summary = e.pipe.wait(doc_id, until="ready", timeout=60)
            assert not summary["original_available"] and summary["original_expires_at"] is None
            assert e.pipe.original(doc_id) is None
            assert e.library.get_blob(doc_id, "original_md") is None
        finally:
            e.close()


def test_exports(env: Env) -> None:
    doc_id = env.pipe.import_text(LETTER, title="Lettre_Camille_Dubreuil-Martin.txt")
    env.pipe.wait(doc_id, until="analyzed", timeout=60)
    data, name, _ = env.pipe.export(doc_id, "md")
    assert name.endswith("version protégée.md") and b"Dubreuil" not in data
    env.pipe.apply_recommendations(doc_id)
    data, name, _ = env.pipe.export(doc_id, "md")
    assert name.endswith("version finale.md") and "diabète".encode() not in data
    html, name, mime = env.pipe.export(doc_id, "html")
    page = html.decode()
    assert mime.startswith("text/html") and "Dubreuil" not in page and "<script" not in page
    assert "risque-1.0" in page and "ed353d2632c406be9ca2022b35e4c13049d6f8f7390b1c1bb61d6a7d6b971860" in page
    data, _, _ = env.pipe.export(doc_id, "json")
    payload = json.loads(data)
    assert payload["versions"]["gdprguardian"] == "1.0.2" and payload["protection"]["mode"] == "fort"
    with pytest.raises(PipelineError):
        env.pipe.export(doc_id, "exe")
    assert [j["details"].get("format") for j in env.library.journal_list() if j["action"] == "export"] == \
        ["json", "html", "md", "md"]


def test_delete_and_delete_all(env: Env) -> None:
    doc_id = env.pipe.import_text(LETTER)
    env.pipe.wait(doc_id, until="analyzed", timeout=60)
    env.events()
    env.pipe.delete(doc_id)
    assert env.pipe.detail(doc_id) is None and not (env.library.vault / doc_id).exists()
    assert {"type": "document.deleted", "id": doc_id} in env.events()
    with pytest.raises(PipelineError):
        env.pipe.delete(doc_id)
    others = [env.pipe.import_text(LETTER) for _ in range(2)]
    for d in others:
        env.pipe.wait(d, until="analyzed", timeout=60)
    assert env.pipe.delete_all() == 2 and env.library.list() == []
    actions = [j["action"] for j in env.library.journal_list()]
    assert "delete" in actions and "purge_all" in actions


def test_retention_purge(env: Env) -> None:
    doc_id = env.pipe.import_text(LETTER)
    env.pipe.wait(doc_id, until="ready", timeout=60)
    assert env.pipe.purge_expired() == 0
    past = (datetime.now(UTC) - timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    env.library.update(doc_id, original_expires_at=past)
    assert env.pipe.purge_expired() == 1
    assert env.pipe.original(doc_id) is None and not env.library.get(doc_id)["original_available"]
    assert env.library.get_blob(doc_id, "spans") is None
    assert "retention_purge" in [j["action"] for j in env.library.journal_list()]


def test_recovery_of_interrupted_work(home: Path, tmp_path: Path) -> None:
    root = tmp_path / "r"
    lib = Library(root / "lib")
    a = lib.create(title="a.txt", kind="txt", source="app", size_bytes=1, settings={})
    b = lib.create(title="b.txt", kind="txt", source="app", size_bytes=1, settings={})
    lib.update(b, status="analyzing", owner_pid=None)
    lib.put_json(b, "sections", [{"id": f"s000{i}", "index": i - 1, "start": 0, "end": 1, "text": "x",
                                  "heading": None, "page": None, "cues": []} for i in (1, 2)])
    lib.put_json(b, "analysis", {"state": "running", "results": {"s0001": {"level": "aucun", "findings": []}}})
    lib.update(a, owner_pid=None)
    lib.close()
    e = Env(root, FakeAnalyzer(), Settings())
    try:
        assert e.library.get(a)["status"] == "error" and e.library.get(a)["error"]["code"] == "interrupted"
        summary = e.library.get(b)
        # C1 / CORE-6 : interrompue après 1 passage sur 2 → « partielle », jamais « terminée » ; niveau inconnu
        # (le seul passage lu est « aucun »). Interrupted after 1 of 2 → "partial", never "done"; level unknown.
        assert summary["status"] == "analyzed" and summary["analysis_state"] == "partial" and summary["risk"] is None
        analysis = e.pipe.detail(b)["analysis"]
        assert analysis["state"] == "partial" and analysis["missing"] == 1 and analysis["cancelled"] is False
    finally:
        e.close()


def test_wait_times_out_with_current_summary(home: Path, tmp_path: Path) -> None:
    analyzer = FakeAnalyzer()
    analyzer.gate.clear()
    e = make_env(tmp_path, "w", analyzer)
    try:
        doc_id = e.pipe.import_text(LETTER)
        t0 = time.monotonic()
        summary = e.pipe.wait(doc_id, until="analyzed", timeout=1.0)
        assert 0.9 <= time.monotonic() - t0 < 5 and summary["status"] in ("queued", "analyzing", "ready")
        with pytest.raises(PipelineError):
            e.pipe.wait("d_ffffffffff", until="ready", timeout=0.1)
    finally:
        analyzer.gate.set()
        e.close()


def test_recommendation_table() -> None:
    model = {"source": "modele", "verified": True, "excerpt": "un cancer", "category": "SANTE", "level": "eleve"}
    unverified = {**model, "verified": False, "level": "faible"}
    cue = {**model, "source": "indice", "level": "faible"}
    assert recommend("eleve", [model]) == "mask_excerpts"
    assert recommend("moyen", [{**model, "category": "FINANCES", "level": "moyen"}]) == "mask_excerpts"
    assert recommend("eleve", [unverified]) == "mask_section"
    assert recommend("eleve", [{**model, "excerpt": "[PERSONNE_1]"}]) == "mask_section"  # extrait inutilisable
    assert recommend("moyen", [cue]) is None  # même règle que risk.recommended_decision / same rule as risk.py
    assert recommend("faible", [cue]) == "keep"
    assert recommend("aucun", []) is None and recommend(None, []) is None


def test_real_risk_dataclasses_are_accepted(home: Path, tmp_path: Path) -> None:
    risk = pytest.importorskip("gardien.risk")

    class RealShapes(FakeAnalyzer):
        def analyze_section(self, section_id: str, text: str, *, cues: list) -> object:
            pos = text.find("diabète")
            findings = []
            if pos >= 0:
                findings.append(risk.Finding("SANTE", "eleve", "diabète", True, "Santé d'une personne.", "modele",
                                             pos, pos + 7))
            level = "eleve" if findings else "aucun"
            sa = risk.SectionAnalysis(section_id, level, findings, True, None, 3, {"attempts": 1})
            assert sa.recommended == ("mask_excerpts" if findings else None)
            return sa

    e = make_env(tmp_path, "real", RealShapes())
    try:
        doc_id = e.pipe.import_text(LETTER)
        e.pipe.wait(doc_id, until="analyzed", timeout=60)
        detail = e.pipe.detail(doc_id)
        health = next(s for s in detail["sections"] if s["findings"])
        assert set(health["findings"][0]) == FINDING_KEYS and health["recommended"] == "mask_excerpts"
    finally:
        e.close()


def test_changes_from_another_process_are_published(env: Env, tmp_path: Path) -> None:
    other = Library(env.library.root)
    try:
        other._pid = -42  # simule l'autre processus / simulates the other process
        doc_id = other.create(title="mcp.txt", kind="txt", source="claude", size_bytes=1, settings={})
        other.update(doc_id, status="ready")
        env.events()
        env.pipe._watch_other_processes()
        updates = [e for e in env.events() if e["type"] == "document.updated"]
        assert updates and updates[-1]["document"]["id"] == doc_id
        env.pipe._watch_other_processes()
        assert not [e for e in env.events() if e["type"] == "document.updated"]
    finally:
        other.close()
