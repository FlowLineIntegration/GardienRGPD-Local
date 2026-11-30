"""Revue avant publication : issue des analyses, décisions stables, deux processus, conservation des originaux.

Pre-release review regressions: analysis outcome (C1), stable decisions (C2), batch decisions (C3), two processes
sharing the library (CORE-8 to CORE-11), retention (CORE-12), reports (CORE-7). Vrai moteur, FAUX analyseur (sans
modèle) ; données fictives. Real engine, FAKE analyser (no model); fictitious data.
"""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from _core_support import ANALYSIS_STATES, LETTER, FakeAnalyzer, make_pdf, use_tmp_home
from gardien import masking, risk
from gardien import pipeline as pipeline_mod
from gardien.engine import ENGINE
from gardien.events import EventBus
from gardien.pipeline import Pipeline, PipelineError
from gardien.settings import Settings
from gardien.store import Library

OTHER_PID = 999_999  # jamais un pid Windows (multiples de 4) : « l'autre processus » / never a Windows pid
THREE = ("# Réunion\n\nRéunion de service lundi.\n\n# Suivi\n\nM. Paul Exemple suit une trithérapie.\n\n"
         "# Fin\n\nÀ bientôt.")


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    return use_tmp_home(tmp_path, monkeypatch)


class Env:
    """Une bibliothèque et sa chaîne ; `pid` simule un autre processus / a library and its pipeline."""

    def __init__(self, root: Path, analyzer: object | None = None, *, pid: int | None = None,
                 maintenance: bool = False, **settings: object) -> None:
        self.settings = Settings(**settings)
        self.library = Library(root / "lib")
        if pid is not None:
            self.library._pid = pid
        self.bus = EventBus(maxsize=100000)
        self.analyzer = analyzer if analyzer is not None else FakeAnalyzer()
        self.pipe = Pipeline(self.library, ENGINE, self.analyzer, self.bus, settings_loader=lambda: self.settings,
                             maintenance=maintenance)

    def close(self) -> None:
        self.pipe.shutdown(timeout=2.0)
        self.library.close()


def until(predicate: Callable[[], bool], timeout: float = 30.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return bool(predicate())


def journal(lib: Library, action: str) -> list[dict]:
    return [j for j in lib.journal_list() if j["action"] == action]


class PolicyAnalyzer(FakeAnalyzer):
    """Réponses du modèle simulées, politique réelle (`risk.validate`) / simulated model answers, real policy."""

    def __init__(self, answers: dict[str, list[tuple[str, str]]], **kw: object) -> None:
        super().__init__(**kw)  # type: ignore[arg-type]
        self.answers = answers  # mot déclencheur → [(catégorie, extrait cité)] / trigger → [(category, excerpt)]

    def analyze_section(self, section_id: str, text: str, *, cues: list) -> risk.SectionAnalysis:
        with self._lock:
            self.calls.append(section_id)
        self.started.set()
        self.gate.wait(10)
        items = [{"categorie": c, "extrait": e, "raison": "Raison fictive."}
                 for word, quoted in self.answers.items() if word in text for c, e in quoted]
        findings, stats = risk.validate({"signalements": items}, text, cues)
        return risk.SectionAnalysis(section_id, risk.section_level(findings), findings, True, None, 1, stats)


def cue_section(detail: dict, word: str) -> dict:
    return next(s for s in detail["sections"] if any(word in (f["excerpt"] or "") for f in s["findings"]))


# --- CORE-1, CORE-2 : ce qui est recommandé est vraiment masqué / what is recommended is really masked ------------

def test_excerpt_across_a_pdf_page_break_is_masked(home: Path, tmp_path: Path) -> None:
    analyzer = PolicyAnalyzer({"sclerodermie": [("SANTE", "d'une sclerodermie")]})
    e = Env(tmp_path / "pdf", analyzer)
    try:
        pdf = make_pdf([["Compte rendu", "Mme Camille Fictive dit souffrir d'une"],
                        ["sclerodermie systemique depuis 2019.", "Elle reprendra lundi."]])
        doc = e.pipe.import_bytes(pdf, "cr.pdf")
        e.pipe.wait(doc, until="analyzed", timeout=120)
        detail = e.pipe.detail(doc)
        assert "d'une\n\n<!-- page 2 -->\n\nsclerodermie" in detail["protected_markdown"]
        sec = next(s for s in detail["sections"] if s["findings"])
        assert sec["findings"][0]["verified"] and sec["recommended"] == "mask_excerpts"
        out = e.pipe.apply_recommendations(doc)
        assert "sclerodermie" not in out["final_markdown"] and "<!-- page 2 -->" in out["final_markdown"]
        # Seul l'extrait est masqué (pas tout le passage par repli) / only the excerpt (not the whole passage).
        assert "souffrir [SANTE_1]\n\n<!-- page 2 -->\n\nsystemique depuis 2019." in out["final_markdown"]
        assert out["final_counts"] == {"SANTE": 1}
        for fmt in ("md", "txt"):
            assert b"sclerodermie" not in e.pipe.export(doc, fmt)[0]
    finally:
        e.close()


def test_paraphrase_then_exact_words_masks_the_exact_words(home: Path, tmp_path: Path) -> None:
    analyzer = PolicyAnalyzer({"sclérodermie": [("SANTE", "il souffre d'une sclérodermie grave"),
                                                ("SANTE", "sclérodermie")]})
    e = Env(tmp_path / "merge", analyzer)
    try:
        doc = e.pipe.import_text("Bonjour, Mme Camille Fictive a une sclérodermie systémique et reprendra lundi.")
        e.pipe.wait(doc, until="analyzed", timeout=60)
        sec = e.pipe.detail(doc)["sections"][0]
        assert [(f["excerpt"], f["verified"]) for f in sec["findings"]] == [("sclérodermie", True)]
        out = e.pipe.apply_recommendations(doc)
        assert "sclérodermie" not in out["final_markdown"] and out["final_counts"] == {"SANTE": 1}
    finally:
        e.close()


# --- CORE-3 / C2 : une décision ne change plus / a decision no longer changes ------------------------------------

def test_excerpt_masked_during_the_analysis_stays_masked(home: Path, tmp_path: Path) -> None:
    analyzer = FakeAnalyzer(rules=(("diabète", "SANTE", "mon traitement n'est pas remboursé"),))
    analyzer.gate.clear()
    e = Env(tmp_path / "during", analyzer)
    try:
        doc = e.pipe.import_text(LETTER)
        assert analyzer.started.wait(30) and e.library.get(doc)["status"] == "analyzing"
        health = cue_section(e.pipe.detail(doc), "diabète")
        assert not health["analyzed"] and health["level"] == "faible"
        out = e.pipe.decide(doc, health["id"], "mask_excerpts")  # possible pendant l'analyse / allowed meanwhile
        assert "diabète" not in out["final_markdown"]
        analyzer.gate.set()
        e.pipe.wait(doc, until="analyzed", timeout=60)
        detail = e.pipe.detail(doc)
        after = next(s for s in detail["sections"] if s["id"] == health["id"])
        assert after["analyzed"] and after["level"] == "eleve" and after["decision"] == "mask_excerpts"
        assert all(f["excerpt"] != "diabète" for f in after["findings"])  # l'indice a disparu / the cue is gone
        assert "diabète" not in detail["final_markdown"]
        assert "diabète".encode() not in e.pipe.export(doc, "md")[0]
        # C2b : l'extrait du modèle s'ajoute à la décision / the model's excerpt is added to the decision.
        assert after["decision_extended"] and "mon traitement n'est pas remboursé" not in detail["final_markdown"]
        assert [j["details"]["added"] for j in journal(e.library, "decision_extended")] == [1]
    finally:
        analyzer.gate.set()
        e.close()


def test_failed_reanalysis_never_replaces_a_valid_result(home: Path, tmp_path: Path) -> None:
    analyzer = FakeAnalyzer(rules=(("trithérapie", "SANTE", None),))
    e = Env(tmp_path / "again", analyzer)
    try:
        doc = e.pipe.import_text(THREE)
        e.pipe.wait(doc, until="analyzed", timeout=60)
        sec = next(s for s in e.pipe.detail(doc)["sections"] if s["findings"])
        e.pipe.decide(doc, sec["id"], "mask_excerpts")
        analyzer.fail_all = True
        e.pipe.analyze(doc, all_sections=True)
        e.pipe.wait(doc, until="analyzed", timeout=60)
        detail = e.pipe.detail(doc)
        kept = next(s for s in detail["sections"] if s["id"] == sec["id"])
        assert kept["analyzed"] and kept["level"] == "eleve" and kept["findings"]
        assert "trithérapie" not in detail["final_markdown"] and detail["risk"] == "eleve"
        assert detail["analysis"]["state"] == "done" and detail["analysis"]["failed"] == 0
        assert journal(e.library, "analyze_done")[0]["details"]["failures"] == 3
        calls = len(analyzer.calls)
        e.pipe.analyze(doc)  # reprise : tout est déjà lu, aucun travail / resume: all read, no job
        assert e.library.get(doc)["status"] == "analyzed" and len(analyzer.calls) == calls
    finally:
        e.close()


def test_keep_taken_on_a_lower_level_is_reopened(home: Path, tmp_path: Path) -> None:
    analyzer = FakeAnalyzer()
    analyzer.gate.clear()
    e = Env(tmp_path / "reopen", analyzer)
    try:
        doc = e.pipe.import_text(LETTER)
        assert analyzer.started.wait(30)
        health = cue_section(e.pipe.detail(doc), "diabète")
        e.pipe.decide(doc, health["id"], "keep", note="Je garde.")  # sur l'indice « à vérifier » / on the cue
        analyzer.gate.set()
        e.pipe.wait(doc, until="analyzed", timeout=60)
        detail = e.pipe.detail(doc)
        sec = next(s for s in detail["sections"] if s["id"] == health["id"])
        assert sec["level"] == "eleve" and sec["decision"] == "pending" and sec["note"] == "Je garde."
        assert detail["pending_decisions"] >= 1
        assert e.pipe._decisions_blob(doc)["sections"][health["id"]]["decision"] == "pending"
        reopened = journal(e.library, "decision_reopened")
        assert len(reopened) == 1 and reopened[0]["details"]["section"] == health["id"]
        assert reopened[0]["details"]["level_before"] == "faible" and reopened[0]["details"]["level"] == "eleve"
        e.pipe.decide(doc, health["id"], "keep")  # pris au niveau analysé : stable / at the analysed level: stable
        e.pipe.analyze(doc, all_sections=True)
        e.pipe.wait(doc, until="analyzed", timeout=60)
        assert next(s for s in e.pipe.detail(doc)["sections"] if s["id"] == health["id"])["decision"] == "keep"
        assert len(journal(e.library, "decision_reopened")) == 1
    finally:
        analyzer.gate.set()
        e.close()


# --- CORE-4 / C3 : recommandations groupées / batch recommendations ------------------------------------------------

def test_apply_recommendations_waits_for_the_analysis(home: Path, tmp_path: Path) -> None:
    analyzer = FakeAnalyzer(parallelism=1)
    analyzer.gate.clear()
    e = Env(tmp_path / "apply", analyzer)
    try:
        doc = e.pipe.import_text(LETTER)
        assert analyzer.started.wait(30) and e.library.get(doc)["pending_decisions"] >= 1
        for call in (lambda: e.pipe.apply_recommendations(doc), lambda: e.pipe.decide_many(doc, lambda v: "keep")):
            with pytest.raises(PipelineError) as info:
                call()
            assert info.value.code == "analysis_running" and info.value.http_status == 409
        assert e.pipe._decisions_blob(doc)["sections"] == {}
        analyzer.gate.set()
        e.pipe.wait(doc, until="analyzed", timeout=60)
        out = e.pipe.apply_recommendations(doc)
        health = next(s for s in out["sections"] if any(f["category"] == "SANTE" for f in s["findings"]))
        assert health["decision"] == "mask_excerpts" and "diabète" not in out["final_markdown"]
        assert out["pending_decisions"] == 0
    finally:
        analyzer.gate.set()
        e.close()


def test_apply_recommendations_never_decides_a_cue_only_passage(home: Path, tmp_path: Path) -> None:
    e = Env(tmp_path / "cues", FakeAnalyzer(fail_on="arrêt maladie"))
    try:
        doc = e.pipe.import_text("Il est en arrêt maladie.\n\n# Autre\n\nUn diabète.")
        e.pipe.wait(doc, until="analyzed", timeout=60)
        out = e.pipe.apply_recommendations(doc)
        failed, other = out["sections"]
        assert not failed["analyzed"] and failed["recommended"] == "keep" and failed["decision"] is None
        assert other["analyzed"] and other["decision"] == "mask_excerpts"
        assert out["pending_decisions"] == 1  # le passage en échec attend un humain / waits for a human
    finally:
        e.close()


# --- CORE-5, CORE-6 / C1 : issue honnête de l'analyse / honest analysis outcome ------------------------------------

def test_a_fully_failed_analysis_is_never_no_risk(home: Path, tmp_path: Path) -> None:
    analyzer = FakeAnalyzer()
    analyzer.fail_all = True
    e = Env(tmp_path / "fail", analyzer)
    try:
        doc = e.pipe.import_text(THREE)
        e.pipe.wait(doc, until="analyzed", timeout=60)
        summary = e.library.get(doc)
        assert summary["status"] == "ready" and summary["risk"] is None and summary["analysis_state"] == "error"
        detail = e.pipe.detail(doc)
        assert detail["analysis"]["state"] == "error" and detail["analysis"]["failed"] == 3
        assert all(not s["analyzed"] and not s["ok"] and s["level"] is None for s in detail["sections"])
        assert e.library.list(risk="aucun") == []
        assert "Aucun risque repéré" not in e.pipe.export(doc, "html")[0].decode()
        analyzer.fail_all = False  # la panne est réparée : on reprend / fault fixed: resume
        e.pipe.analyze(doc)
        e.pipe.wait(doc, until="analyzed", timeout=60)
        summary = e.library.get(doc)
        assert summary["analysis_state"] == "done" and summary["status"] == "analyzed" and summary["risk"] == "aucun"
    finally:
        e.close()


def test_real_analyzer_failure_is_not_scored_no_risk(home: Path, tmp_path: Path) -> None:
    class Runtime:
        parallelism = 1

        def status(self) -> dict:
            return {"state": "ready"}

    class BrokenClient:  # llama-server tombé : chaque requête expire / every request times out
        def complete_json(self, *args: object, **kwargs: object) -> tuple[None, dict]:
            return None, {"error": "timeout", "attempts": 2}

    analyzer = risk.RiskAnalyzer(runtime=Runtime(), client=BrokenClient())  # type: ignore[arg-type]
    e = Env(tmp_path / "real", analyzer)
    try:
        doc = e.pipe.import_text("Réunion de service lundi. M. Paul Exemple suit une trithérapie.")
        e.pipe.wait(doc, until="analyzed", timeout=60)
        sec = e.pipe.detail(doc)["sections"][0]
        assert not sec["analyzed"] and not sec["ok"] and sec["level"] is None and sec["findings"] == []
        assert e.library.get(doc)["risk"] is None and e.library.get(doc)["analysis_state"] == "error"
    finally:
        e.close()


def test_cancelled_analysis_is_partial_and_resumes_only_the_missing_passages(home: Path, tmp_path: Path) -> None:
    analyzer = FakeAnalyzer(parallelism=1, rules=(("trithérapie", "SANTE", None),))
    analyzer.gate.clear()
    e = Env(tmp_path / "cancel", analyzer)
    try:
        doc = e.pipe.import_text(THREE)
        assert analyzer.started.wait(30)
        e.pipe.cancel_analysis(doc)
        analyzer.gate.set()
        e.pipe.wait(doc, until="analyzed", timeout=30)
        detail = e.pipe.detail(doc)
        a = detail["analysis"]
        assert a["state"] == "partial" and a["cancelled"] and a["missing"] == 2 and a["done"] == 1
        # Le passage lu est « aucun », les autres ne sont pas lus : jamais « aucun risque ».
        # The read passage is "aucun", the others are unread: never "no risk".
        assert detail["risk"] is None and e.library.get(doc)["analysis_state"] == "partial"
        assert "Analyse du sens partielle" in e.pipe.export(doc, "html")[0].decode()
        first = list(analyzer.calls)
        e.pipe.analyze(doc)  # reprise / resume
        e.pipe.wait(doc, until="analyzed", timeout=30)
        assert sorted(analyzer.calls[len(first):]) == ["s0002", "s0003"]
        detail = e.pipe.detail(doc)
        assert detail["analysis"]["state"] == "done" and not detail["analysis"]["cancelled"]
        assert detail["risk"] == "eleve"
    finally:
        analyzer.gate.set()
        e.close()


def test_closing_the_app_mid_analysis_leaves_a_resumable_partial_analysis(home: Path, tmp_path: Path) -> None:
    analyzer = FakeAnalyzer(parallelism=1, rules=(("trithérapie", "SANTE", None),))
    analyzer.gate.clear()
    e = Env(tmp_path / "close", analyzer)
    try:
        doc = e.pipe.import_text(THREE)
        assert analyzer.started.wait(30)
        e.pipe.shutdown(timeout=0.2)  # la fenêtre se ferme / the window closes
        analyzer.gate.set()  # le passage en cours finit pendant l'arrêt / the passage in flight finishes
        e.pipe._worker.join(10)
        summary = e.library.get(doc)
        assert summary["analysis_state"] == "partial" and summary["risk"] is None
        blob = e.library.get_json(doc, "analysis")
        assert blob["interrupted"] and not blob["cancelled"] and blob["error"]["code"] == "interrupted"
        again = Pipeline(e.library, ENGINE, analyzer, EventBus(), settings_loader=lambda: e.settings,
                         maintenance=False)
        try:
            analysis = again.detail(doc)["analysis"]
            assert analysis["state"] == "partial" and not analysis["cancelled"] and analysis["missing"] == 2
            again.analyze(doc)
            again.wait(doc, until="analyzed", timeout=30)
            assert again.detail(doc)["analysis"]["state"] == "done" and e.library.get(doc)["risk"] == "eleve"
        finally:
            again.shutdown(timeout=2.0)
    finally:
        analyzer.gate.set()
        e.close()


def test_summaries_carry_the_analysis_state(home: Path, tmp_path: Path) -> None:
    e = Env(tmp_path / "states", FakeAnalyzer(available=False))
    try:
        doc = e.pipe.import_text(LETTER)
        e.pipe.wait(doc, until="ready", timeout=60)
        assert e.library.get(doc)["analysis_state"] == "none"
        assert e.pipe.detail(doc)["analysis"]["state"] == "unavailable"  # le détail sait que l'IA manque
        assert all(s["analysis_state"] in ANALYSIS_STATES for s in e.library.list())
        out = e.pipe.apply_recommendations(doc)  # sans IA : rien de décidé / without AI: nothing decided
        assert all(s["decision"] is None for s in out["sections"]) and out["final_markdown"] is None
    finally:
        e.close()


# --- CORE-8 à CORE-11 : deux processus / two processes -----------------------------------------------------------

def test_concurrent_decisions_from_two_processes_are_both_kept(home: Path, tmp_path: Path,
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    gui = Env(tmp_path / "race")
    mcp_lib = Library(gui.library.root)
    mcp_lib._pid = OTHER_PID
    mcp = Pipeline(mcp_lib, ENGINE, FakeAnalyzer(), EventBus(), settings_loader=Settings, maintenance=False)
    try:
        doc = gui.pipe.import_text(LETTER)
        gui.pipe.wait(doc, until="analyzed", timeout=60)
        first, second = (s["id"] for s in gui.pipe.detail(doc)["sections"][:2])
        entered, release = threading.Event(), threading.Event()
        real = masking.build_final

        def slow(*args: object, **kwargs: object) -> tuple[str, dict]:
            if threading.current_thread().name == "mcp-batch":  # Claude décide : build_final ralenti
                entered.set()
                release.wait(10)
            return real(*args, **kwargs)  # type: ignore[arg-type]

        monkeypatch.setattr(masking, "build_final", slow)
        batch = threading.Thread(target=lambda: mcp.decide_many(
            doc, lambda v: "mask_section" if v["id"] == first else None, source="claude"), name="mcp-batch")
        batch.start()
        assert entered.wait(10)
        user = threading.Thread(target=lambda: gui.pipe.decide(doc, second, "mask_section"))
        user.start()
        time.sleep(0.4)
        assert user.is_alive()  # attend le verrou du document / waits for the document lock
        release.set()
        batch.join(10)
        user.join(10)
        chosen = {s["id"]: s["decision"] for s in gui.pipe.detail(doc)["sections"]}
        assert chosen[first] == "mask_section" and chosen[second] == "mask_section"
    finally:
        mcp.shutdown(timeout=2.0)
        mcp_lib.close()
        gui.close()


def test_a_new_process_leaves_the_other_live_process_queue_alone(home: Path, tmp_path: Path) -> None:
    analyzer = FakeAnalyzer(parallelism=1)
    analyzer.gate.clear()
    gui = Env(tmp_path / "queue", analyzer)
    mcp_lib: Library | None = None
    mcp: Pipeline | None = None
    try:
        docs = [gui.pipe.import_text(LETTER), gui.pipe.import_text(LETTER)]
        assert until(lambda: sorted(gui.library.get(d)["status"] for d in docs) == ["analyzing", "queued"])
        running = next(d for d in docs if gui.library.get(d)["status"] == "analyzing")
        queued = next(d for d in docs if d != running)
        mcp_lib = Library(gui.library.root)
        mcp_lib._pid = OTHER_PID
        mcp_analyzer = FakeAnalyzer()
        mcp = Pipeline(mcp_lib, ENGINE, mcp_analyzer, EventBus(), settings_loader=Settings, maintenance=False)
        assert gui.library.get(queued)["status"] == "queued"  # CORE-9 : pas remis à « prêt » / not reset
        assert mcp.detail(queued)["analysis"]["state"] == "queued"
        with pytest.raises(PipelineError) as info:
            mcp.analyze(queued)  # pas de double analyse / no duplicate analysis
        assert info.value.code == "analysis_running"
        mcp.cancel_analysis(queued, source="claude")  # « Arrêter » transmis par la base / cancel through the DB
        assert gui.library.get_internal(queued)["cancel_requested"]
        gui.pipe._poll_remote_cancels()
        assert gui.library.get(queued)["status"] == "ready"
        mcp.cancel_analysis(running, source="claude")
        analyzer.gate.set()
        gui.pipe.wait(running, until="analyzed", timeout=30)
        analysis = gui.pipe.detail(running)["analysis"]
        assert analysis["cancelled"] and analysis["state"] == "partial"
        assert mcp_analyzer.calls == [] and len(journal(gui.library, "analyze_start")) == 1
    finally:
        analyzer.gate.set()
        if mcp is not None:
            mcp.shutdown(timeout=2.0)
        if mcp_lib is not None:
            mcp_lib.close()
        gui.close()


def test_deleting_a_document_the_other_process_analyses_leaves_nothing(home: Path, tmp_path: Path,
                                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pipeline_mod, "PERSIST_INTERVAL_S", 0.0)  # l'autre écrit après chaque passage
    analyzer = FakeAnalyzer(parallelism=1)
    analyzer.gate.clear()
    mcp = Env(tmp_path / "del", analyzer)
    gui_lib = Library(mcp.library.root)
    gui_lib._pid = OTHER_PID
    gui = Pipeline(gui_lib, ENGINE, FakeAnalyzer(), EventBus(), settings_loader=Settings, maintenance=False)
    try:
        doc = mcp.pipe.import_text(LETTER)
        assert analyzer.started.wait(30)
        gui.delete(doc)
        analyzer.gate.set()
        assert until(lambda: doc not in mcp.pipe._running and doc not in mcp.pipe._queued)
        assert not (mcp.library.vault / doc).exists() and mcp.library.get(doc) is None
        assert len(analyzer.calls) == 1  # l'analyse s'arrête : le document n'existe plus / it stops
    finally:
        analyzer.gate.set()
        gui.shutdown(timeout=2.0)
        gui_lib.close()
        mcp.close()


def test_orphan_vault_folders_are_erased_at_start(home: Path, tmp_path: Path) -> None:
    lib = Library(tmp_path / "orphan" / "lib")
    orphan = lib.vault / "d_cccccccccc"
    orphan.mkdir()
    (orphan / "original_md.bin").write_bytes(b"reste")
    lib.close()
    e = Env(tmp_path / "orphan")
    try:
        assert not orphan.exists()
    finally:
        e.close()


def test_work_left_by_a_dead_process_is_taken_over_while_running(home: Path, tmp_path: Path,
                                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pipeline_mod, "RECOVER_INTERVAL_S", 0.1)
    monkeypatch.setattr(pipeline_mod, "WATCH_INTERVAL_S", 0.05)
    e = Env(tmp_path / "dead", maintenance=True)
    try:
        lib = e.library
        recycled = lib.create(title="a.txt", kind="txt", source="claude", size_bytes=1, settings={})
        lib.update(recycled, owner_pid=os.getpid(), owner_started=1.0)  # pid recyclé / recycled pid
        dead = subprocess.run([sys.executable, "-c", "import os; print(os.getpid())"], capture_output=True,
                              text=True, check=True)
        stuck = lib.create(title="b.txt", kind="txt", source="claude", size_bytes=1, settings={})
        lib.put_json(stuck, "sections", [{"id": f"s000{i}", "index": i - 1, "start": 0, "end": 1, "text": "x",
                                          "heading": None, "page": None, "cues": []} for i in (1, 2)])
        lib.put_json(stuck, "analysis", {"state": "running", "results": {
            "s0001": {"level": "aucun", "findings": [], "ok": True}}})
        lib.update(stuck, status="analyzing", owner_pid=int(dead.stdout), owner_started=None)
        assert until(lambda: lib.get(recycled)["status"] == "error" and lib.get(stuck)["status"] == "analyzed",
                     timeout=15)
        assert lib.get(recycled)["error"]["code"] == "interrupted"
        assert lib.get(stuck)["analysis_state"] == "partial" and lib.get(stuck)["risk"] is None
        e.pipe.export(stuck, "json")  # plus bloqué / no longer stuck
    finally:
        e.close()


def test_recovery_journals_the_outcome_it_stores(home: Path, tmp_path: Path) -> None:
    """K4 : l'analyse d'un processus mort est inscrite avec l'issue enregistrée pour le document (done, partial,
    error) et `interrupted`, jamais un « partial » fixe / a dead process's analysis is journalled with the outcome
    stored for the document, never a fixed "partial"."""
    lib = Library(tmp_path / "rec" / "lib")
    dead = subprocess.run([sys.executable, "-c", "import os; print(os.getpid())"], capture_output=True, text=True,
                          check=True)
    sections = [{"id": f"s000{i}", "index": i - 1, "start": 0, "end": 1, "text": "x", "heading": None, "page": None,
                 "cues": []} for i in (1, 2)]
    ok = {"level": "aucun", "findings": [], "ok": True}
    bad = {"level": None, "findings": [], "ok": False, "error": "timeout"}
    cases = {"done": {"s0001": ok, "s0002": ok}, "partial": {"s0001": ok}, "error": {"s0001": bad, "s0002": bad}}
    ids: dict[str, str] = {}
    for expected, results in cases.items():
        doc = lib.create(title=f"{expected}.txt", kind="txt", source="claude", size_bytes=1, settings={})
        lib.put_json(doc, "sections", sections)
        lib.put_json(doc, "analysis", {"state": "running", "results": results})
        lib.update(doc, status="analyzing", owner_pid=int(dead.stdout), owner_started=None)
        ids[expected] = doc
    lib.close()
    e = Env(tmp_path / "rec")  # reprise au démarrage / recovery at start-up
    try:
        assert {k: e.library.get(d)["analysis_state"] for k, d in ids.items()} == {k: k for k in ids}
        assert {j["doc_id"]: j["details"] for j in journal(e.library, "analyze_done")} == {
            d: {"state": k, "interrupted": True} for k, d in ids.items()}
        assert all(e.pipe.detail(d)["analysis"]["state"] == k for k, d in ids.items())
    finally:
        e.close()


# --- CORE-12 / HON-4 : conservation des originaux / retention of originals ---------------------------------------

def test_retention_settings_apply_to_originals_already_stored(home: Path, tmp_path: Path,
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pipeline_mod, "WATCH_INTERVAL_S", 0.05)
    e = Env(tmp_path / "keep", FakeAnalyzer(available=False), maintenance=True)
    try:
        doc = e.pipe.import_text(LETTER)
        e.pipe.wait(doc, until="ready", timeout=60)
        before = e.library.get(doc)["original_expires_at"]
        e.settings = Settings(retention_days=1)
        assert e.pipe.apply_retention() == 0
        assert e.library.get(doc)["original_expires_at"] < before and e.pipe.original(doc) is not None
        e.settings = Settings(keep_original=False)  # la maintenance le voit et efface aussitôt / erased at once
        assert until(lambda: not e.library.get(doc)["original_available"], timeout=10)
        assert e.library.get_blob(doc, "original_md") is None and e.pipe.original(doc) is None
        assert journal(e.library, "retention_purge")
    finally:
        e.close()


# --- CORE-7 : le rapport n'en dit pas plus que la version finale / the report says no more than the final ------------

def test_report_never_repeats_an_excerpt_masked_in_another_passage(home: Path, tmp_path: Path) -> None:
    e = Env(tmp_path / "report")
    try:
        doc = e.pipe.import_text("# Arrêt\n\nMme Camille Fictive a un diabète.\n\n# Suite\n\nLe diabète reste "
                                 "stable selon le médecin.", title="Diabète_Camille_Fictive.txt")
        e.pipe.wait(doc, until="analyzed", timeout=60)
        first, second = e.pipe.detail(doc)["sections"][:2]
        assert first["findings"] and second["findings"] and "Diabète" in e.library.get(doc)["title"]
        e.pipe.decide(doc, first["id"], "mask_excerpts")  # masque « diabète » partout / masks it everywhere
        for fmt in ("html", "json", "md"):
            data, name, _ = e.pipe.export(doc, fmt)
            assert "diabète" not in data.decode().lower() and name.startswith("document - ")
        passages = e.pipe.public_passages(doc)  # même règle pour l'évaluation rendue à Claude / same rule for MCP
        assert "diabète" not in repr(passages).lower()
        assert [f["excerpt_withheld"] for p in passages for f in p["findings"]] == [True, True]
    finally:
        e.close()


# --- Mise à niveau d'une bibliothèque d'avant la revue / upgrade of a pre-review library --------------------------

def test_a_library_from_before_the_review_is_upgraded(home: Path, tmp_path: Path) -> None:
    analyzer = FakeAnalyzer(rules=(("trithérapie", "SANTE", None),))
    e = Env(tmp_path / "old", analyzer)
    again: Pipeline | None = None
    try:
        doc = e.pipe.import_text(THREE)
        e.pipe.wait(doc, until="analyzed", timeout=60)
        sid = next(s["id"] for s in e.pipe.detail(doc)["sections"] if s["findings"])
        e.pipe.decide(doc, sid, "mask_excerpts")
        e.pipe.shutdown(timeout=2.0)
        # Ancien format : décision sans instantané, issue d'analyse inconnue, niveau faux.
        # Old format: decision without snapshot, unknown outcome, wrong level.
        e.library.put_json(doc, "decisions", {"sections": {sid: {"decision": "mask_excerpts", "note": None,
                                                                 "at": "2026-11-01T00:00:00.000Z"}},
                                              "final_counts": {}})
        db = sqlite3.connect(e.library.db_path)
        db.execute("UPDATE documents SET analysis_state = NULL, risk = 'aucun'")
        db.commit()
        db.close()
        again = Pipeline(e.library, ENGINE, analyzer, EventBus(), settings_loader=lambda: e.settings,
                         maintenance=False)
        summary = e.library.get(doc)
        assert summary["analysis_state"] == "done" and summary["risk"] == "eleve"
        record = again._decisions_blob(doc)["sections"][sid]
        assert [x["text"] for x in record["excerpts"]] == ["trithérapie"]  # figée / frozen
        analyzer.rules = ()  # une nouvelle lecture ne signale plus rien / a new reading flags nothing
        again.analyze(doc, all_sections=True)
        again.wait(doc, until="analyzed", timeout=60)
        final = again.detail(doc)["final_markdown"]
        assert "trithérapie" not in final and "suit une [SANTE_1]" in final
    finally:
        if again is not None:
            again.shutdown(timeout=2.0)
        e.close()
