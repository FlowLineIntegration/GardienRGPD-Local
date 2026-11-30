"""Intégration du second tour : décisions qui grandissent (C2b), nouvelle analyse en échec (C8), message d'IA absente.

Integration round: "mask_excerpts" decisions only grow (C2b), a failed re-analysis keeps older results and says so
(C8), the missing-AI message (UX-19). Vrai moteur et vraie politique (`risk.validate`), FAUX modèle ; données
fictives. Real engine and policy, FAKE model; fictitious data.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from _core_support import FakeAnalyzer, use_tmp_home
from gardien import masking, risk
from gardien.engine import ENGINE
from gardien.events import EventBus
from gardien.pipeline import Pipeline, PipelineError
from gardien.settings import Settings
from gardien.store import Library

NNBSP = chr(0x202F)  # espace fine insécable / narrow no-break space
UNION = "adhérente du syndicat de mon entreprise"
P7 = f"Je suis suivie pour un diabète. Je suis par ailleurs {UNION}."  # sonde du vérificateur / verifier's probe
REFUND = "mon traitement n'est pas remboursé"
P3 = f"Je suis suivie pour un diabète et {REFUND}."
TWO = f"# Santé\n\n{P7}\n\n# Fin\n\nRéunion de service lundi."
THERAPY = "# Suivi\n\nM. Paul Exemple suit une trithérapie et une psychothérapie.\n\n# Fin\n\nÀ bientôt."


@pytest.fixture(autouse=True)
def _home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    return use_tmp_home(tmp_path, monkeypatch)


class Model(FakeAnalyzer):
    """Réponses du modèle simulées (mot déclencheur → [(catégorie, extrait)]), politique réelle ; `gates` : passages
    retenus jusqu'à leur signal. Simulated model answers, real policy; `gates`: passages held until their signal."""

    def __init__(self, answers: dict[str, list[tuple[str, str]]], **kw: object) -> None:
        super().__init__(parallelism=1, **kw)  # type: ignore[arg-type]
        self.answers = answers
        self.gates: dict[str, threading.Event] = {}

    def analyze_section(self, section_id: str, text: str, *, cues: list) -> risk.SectionAnalysis:
        with self._lock:
            self.calls.append(section_id)
        self.started.set()
        gate = self.gates.get(section_id)
        if gate is not None:
            gate.wait(30)
        if self.fail_all:
            raise RuntimeError("panne simulée / simulated failure")
        items = [{"categorie": c, "extrait": e, "raison": "Raison fictive."}
                 for word, quoted in self.answers.items() if word in text for c, e in quoted]
        findings, stats = risk.validate({"signalements": items}, text, cues)
        return risk.SectionAnalysis(section_id, risk.section_level(findings), findings, True, None, 1, stats)


class Env:
    def __init__(self, root: Path, analyzer: object) -> None:
        self.library = Library(root / "lib")
        self.bus = EventBus(maxsize=100000)
        self.events = self.bus.subscribe()
        self.analyzer = analyzer
        self.pipe = Pipeline(self.library, ENGINE, analyzer, self.bus,  # type: ignore[arg-type]
                             settings_loader=lambda: Settings(auto_analyze=False), maintenance=False)

    def ready(self, text: str) -> str:
        doc = self.pipe.import_text(text)
        self.pipe.wait(doc, until="ready", timeout=60)
        return doc

    def analyze(self, doc: str, **kw: object) -> dict:
        self.pipe.analyze(doc, **kw)  # type: ignore[arg-type]
        self.pipe.wait(doc, until="analyzed", timeout=60)
        return self.pipe.detail(doc) or {}

    def record(self, doc: str, sid: str) -> dict:
        return self.pipe._decisions_blob(doc)["sections"][sid]

    def close(self) -> None:
        self.events.close()
        self.pipe.shutdown(timeout=2.0)
        self.library.close()


def until(predicate: Callable[[], object], timeout: float = 30.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return bool(predicate())


def journal(lib: Library, action: str) -> list[dict]:
    return [j["details"] for j in lib.journal_list() if j["action"] == action]


def snapshot_texts(record: dict) -> list[str]:
    return [e["text"] for e in record.get("excerpts") or []]


# --- C2b : une décision « mask_excerpts » ne fait que grandir / a "mask_excerpts" decision only grows ------------

def test_cue_decision_taken_during_the_analysis_grows_with_the_model_finding(tmp_path: Path) -> None:
    # Sonde P7 du vérificateur : « diabète » masqué sur l'indice pendant l'analyse, puis le modèle signale
    # l'appartenance syndicale. Verifier's probe P7: the cue is masked during the analysis, then the model flags
    # union membership.
    model = Model({"syndicat": [("SYNDICAT", UNION)]})
    model.gates["s0001"] = threading.Event()
    e = Env(tmp_path, model)
    try:
        doc = e.ready(P7)
        e.pipe.analyze(doc)
        assert until(lambda: model.calls)
        cue = e.pipe.detail(doc)["sections"][0]
        assert not cue["analyzed"] and [f["excerpt"] for f in cue["findings"]] == ["diabète"]
        assert not e.pipe.decide(doc, cue["id"], "mask_excerpts")["sections"][0]["decision_extended"]
        model.gates["s0001"].set()
        e.pipe.wait(doc, until="analyzed", timeout=60)
        detail = e.pipe.detail(doc)
        sec = detail["sections"][0]
        assert sec["analyzed"] and sec["level"] == "eleve"
        assert sec["decision"] == "mask_excerpts" and sec["decision_extended"] is True  # jamais « pending »
        assert detail["pending_decisions"] == 0
        final = detail["final_markdown"]
        assert final == "Je suis suivie pour un [SANTE_1]. Je suis par ailleurs [SYNDICAT_1]."
        assert detail["final_counts"] == {"SANTE": 1, "SYNDICAT": 1}
        for fmt in ("md", "txt"):
            body = e.pipe.export(doc, fmt)[0].decode("utf-8")
            assert UNION not in body and "diabète" not in body
        record = e.record(doc, cue["id"])
        assert snapshot_texts(record) == ["diabète", UNION] and record["extended"] is True
        assert record["level"] == "faible"  # niveau au moment du choix de l'utilisateur / level when the user chose
        assert all(isinstance(x["start"], int) and isinstance(x["end"], int) for x in record["excerpts"])
        assert journal(e.library, "decision_extended") == [
            {"section": cue["id"], "level_before": "faible", "level": "eleve", "added": 1}]
        assert journal(e.library, "decision_reopened") == []
        # Le rapport ne dit « masqué » que ce qui l'est vraiment / the report calls masked only what really is.
        payload = json.loads(e.pipe.export(doc, "json")[0])
        found = payload["passages"][0]["findings"]
        assert {f["category"]: f["excerpt_withheld_why"] for f in found} == {"SANTE": "masked", "SYNDICAT": "masked"}
        assert UNION not in json.dumps(payload, ensure_ascii=False)
    finally:
        model.gates["s0001"].set()
        e.close()


def test_cue_decision_grows_with_a_model_excerpt_of_the_same_category(tmp_path: Path) -> None:
    # Sonde P3 : même catégorie ; l'indice disparaît de la vue du modèle mais reste masqué (rien n'est retiré).
    # Probe P3: same category; the cue leaves the model's view but stays masked (nothing is removed).
    model = Model({"remboursé": [("SANTE", REFUND)]})
    model.gates["s0001"] = threading.Event()
    e = Env(tmp_path, model)
    try:
        doc = e.ready(P3)
        e.pipe.analyze(doc)
        assert until(lambda: model.calls)
        sid = e.pipe.detail(doc)["sections"][0]["id"]
        e.pipe.decide(doc, sid, "mask_excerpts")
        model.gates["s0001"].set()
        e.pipe.wait(doc, until="analyzed", timeout=60)
        detail = e.pipe.detail(doc)
        sec = detail["sections"][0]
        assert [f["excerpt"] for f in sec["findings"]] == [REFUND]  # « diabète » n'est plus signalé / not flagged
        assert sec["decision"] == "mask_excerpts" and sec["decision_extended"]
        assert detail["final_markdown"] == "Je suis suivie pour un [SANTE_1] et [SANTE_2]."
        assert snapshot_texts(e.record(doc, sid)) == ["diabète", REFUND]
        assert journal(e.library, "decision_extended")[0]["added"] == 1
    finally:
        model.gates["s0001"].set()
        e.close()


def test_the_final_version_grows_as_soon_as_the_passage_result_arrives(tmp_path: Path) -> None:
    # Pas d'attente de la fin de l'analyse : l'export pendant la lecture du passage suivant masque déjà l'extrait.
    # No waiting for the end: an export while the next passage is being read already masks the excerpt.
    model = Model({"syndicat": [("SYNDICAT", UNION)]})
    model.gates["s0001"] = threading.Event()
    model.gates["s0002"] = threading.Event()
    e = Env(tmp_path, model)
    try:
        doc = e.ready(TWO)
        sections = e.pipe.detail(doc)["sections"]
        assert [s["id"] for s in sections] == ["s0001", "s0002"]
        e.pipe.analyze(doc)
        assert until(lambda: "s0001" in model.calls)
        e.pipe.decide(doc, "s0001", "mask_excerpts")
        assert UNION in e.pipe.detail(doc)["final_markdown"]  # pas encore lu / not read yet
        model.gates["s0001"].set()
        assert until(lambda: "s0002" in model.calls)
        assert until(lambda: UNION not in (e.library.get_text(doc, "final_md") or UNION))
        assert e.library.get(doc)["status"] == "analyzing"  # le second passage est encore en lecture / still reading
        assert UNION.encode() not in e.pipe.export(doc, "md")[0]
        assert len(journal(e.library, "decision_extended")) == 1
        events = [ev for ev in e.events.drain() if ev["type"] == "section.analyzed"]
        assert events and events[0]["section"]["decision_extended"] is True
        model.gates["s0002"].set()
        e.pipe.wait(doc, until="analyzed", timeout=60)
        assert UNION not in e.pipe.detail(doc)["final_markdown"]
        assert len(journal(e.library, "decision_extended")) == 1  # la fin n'ajoute rien / the end adds nothing
    finally:
        for gate in model.gates.values():
            gate.set()
        e.close()


def test_a_decision_from_the_other_process_grows_without_waiting_for_the_next_result(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # K1 (fenêtre résiduelle de C2b, sonde E2 du vérificateur) : l'autre processus (MCP) décide « mask_excerpts » sur
    # s0001 alors que son résultat n'est qu'en mémoire ici (rien d'enregistré) : instantané d'indices seulement. Le
    # passage s0002 est encore en lecture ; l'extension n'attend ni son résultat ni la fin de l'analyse.
    # K1 (C2b residual window, verifier probe E2): the other process decides on s0001 while its result is only in
    # memory here: cue-only snapshot. s0002 is still being read; the extension waits neither for it nor for the end.
    from gardien import pipeline as pipeline_mod

    monkeypatch.setattr(pipeline_mod, "PERSIST_INTERVAL_S", 3600.0)  # jamais enregistré en cours / never persisted
    model = Model({"syndicat": [("SYNDICAT", UNION)]})
    model.gates["s0002"] = threading.Event()
    e = Env(tmp_path, model)
    # K12 : l'extension attend que l'essai ait lu l'instantané d'indices (sinon, sous charge, la veille de 0,5 s
    # pourrait passer avant) ; elle ne touche pas à ce qu'elle fait. The extension waits until the test has read the
    # cue-only snapshot (under load the 0.5 s watch could otherwise run first); what it does is unchanged.
    snapshot_read = threading.Event()
    extend_running = e.pipe._extend_running

    def extend_after_the_snapshot_is_read(*args: object, **kw: object) -> object:
        snapshot_read.wait(30)
        return extend_running(*args, **kw)  # type: ignore[arg-type]

    monkeypatch.setattr(e.pipe, "_extend_running", extend_after_the_snapshot_is_read)
    other_lib = Library(e.library.root)
    other_lib._pid = 999_999  # « l'autre processus » / "the other process"
    other = Pipeline(other_lib, ENGINE, FakeAnalyzer(), EventBus(maxsize=100000),
                     settings_loader=lambda: Settings(auto_analyze=False), maintenance=False)
    expected_journal = [("app", {"section": "s0001", "level_before": "faible", "level": "eleve", "added": 1})]

    def extended_journal() -> list[tuple[str, dict]]:
        return [(j["source"], j["details"]) for j in e.library.journal_list() if j["action"] == "decision_extended"]

    def grown() -> bool:
        # K12 : _rebuild_final écrit final_md, puis les décisions ; le registre vient après le verrou. Les trois sont
        # attendus ensemble. final_md is written before the decisions, the journal row after the lock: all three.
        record = e.record(doc, "s0001")
        return (UNION not in (e.library.get_text(doc, "final_md") or UNION)
                and snapshot_texts(record) == ["diabète", UNION] and record.get("extended") is True
                and bool(extended_journal()))

    try:
        doc = e.ready(TWO)
        e.pipe.analyze(doc)
        assert until(lambda: "s0002" in model.calls)
        seen = other.detail(doc)["sections"][0]
        assert not seen["analyzed"] and [f["excerpt"] for f in seen["findings"]] == ["diabète"]  # indice seul / cue
        other.decide(doc, "s0001", "mask_excerpts", source="claude")
        record = e.record(doc, "s0001")
        assert snapshot_texts(record) == ["diabète"] and not record.get("extended")
        assert UNION in (e.library.get_text(doc, "final_md") or "")  # pas encore étendue / not extended yet
        snapshot_read.set()
        assert until(grown, timeout=10)
        assert e.library.get(doc)["status"] == "analyzing" and not model.gates["s0002"].is_set()  # encore en lecture
        record = e.record(doc, "s0001")
        assert snapshot_texts(record) == ["diabète", UNION] and record["extended"] is True
        assert extended_journal() == expected_journal
        model.gates["s0002"].set()
        e.pipe.wait(doc, until="analyzed", timeout=60)
        detail = e.pipe.detail(doc)
        assert UNION not in detail["final_markdown"] and "diabète" not in detail["final_markdown"]
        assert detail["sections"][0]["decision"] == "mask_excerpts" and detail["sections"][0]["decision_extended"]
        assert len(journal(e.library, "decision_extended")) == 1  # la fin n'ajoute rien / the end adds nothing
    finally:
        snapshot_read.set()
        for gate in model.gates.values():
            gate.set()
        other.shutdown(timeout=2.0)
        other_lib.close()
        e.close()


def test_a_failed_mid_run_extension_is_done_at_the_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    model = Model({"syndicat": [("SYNDICAT", UNION)]})
    model.gates["s0001"] = threading.Event()
    e = Env(tmp_path, model)

    def busy(*_a: object, **_k: object) -> None:
        raise RuntimeError("verrou occupé / lock busy")

    try:
        doc = e.ready(P7)
        e.pipe.analyze(doc)
        assert until(lambda: model.calls)
        e.pipe.decide(doc, "s0001", "mask_excerpts")
        monkeypatch.setattr(e.pipe, "_extend_running", busy)
        model.gates["s0001"].set()
        e.pipe.wait(doc, until="analyzed", timeout=60)
        detail = e.pipe.detail(doc)
        assert detail["analysis"]["state"] == "done" and UNION not in detail["final_markdown"]
        assert detail["sections"][0]["decision_extended"] and len(journal(e.library, "decision_extended")) == 1
    finally:
        model.gates["s0001"].set()
        e.close()


def test_full_reanalysis_adds_new_excerpts_and_never_unmasks(tmp_path: Path) -> None:
    model = Model({"trithérapie": [("SANTE", "trithérapie")]})
    e = Env(tmp_path, model)
    try:
        doc = e.ready(THERAPY)
        detail = e.analyze(doc)
        sid = next(s["id"] for s in detail["sections"] if s["findings"])
        e.pipe.decide(doc, sid, "mask_excerpts")
        before = e.pipe.detail(doc)["final_markdown"]
        assert "trithérapie" not in before and "psychothérapie" in before
        # Nouvelle lecture complète : le modèle signale un autre extrait et plus le premier.
        # Full re-read: the model flags another excerpt and no longer the first one.
        model.answers = {"trithérapie": [("SANTE", "psychothérapie")]}
        detail = e.analyze(doc, all_sections=True)
        sec = next(s for s in detail["sections"] if s["id"] == sid)
        assert sec["decision"] == "mask_excerpts" and sec["decision_extended"]
        assert snapshot_texts(e.record(doc, sid)) == ["trithérapie", "psychothérapie"]
        final = detail["final_markdown"]
        assert "trithérapie" not in final and "psychothérapie" not in final  # rien ne réapparaît / nothing reappears
        assert journal(e.library, "decision_extended") == [
            {"section": sid, "level_before": "eleve", "level": "eleve", "added": 1}]
        # Une seconde lecture identique n'ajoute rien et n'inscrit rien / an identical second reading adds nothing.
        detail = e.analyze(doc, all_sections=True)
        assert detail["final_markdown"] == final
        assert snapshot_texts(e.record(doc, sid)) == ["trithérapie", "psychothérapie"]
        assert len(journal(e.library, "decision_extended")) == 1
        # Une lecture qui ne signale plus rien ne démasque rien / a reading flagging nothing unmasks nothing.
        model.answers = {}
        detail = e.analyze(doc, all_sections=True)
        assert detail["final_markdown"] == final and len(journal(e.library, "decision_extended")) == 1
        sec = next(s for s in detail["sections"] if s["id"] == sid)
        assert sec["decision"] == "mask_excerpts" and sec["level"] == "aucun"
    finally:
        e.close()


def test_a_new_user_decision_clears_extended_and_keeps_every_mask(tmp_path: Path) -> None:
    model = Model({"trithérapie": [("SANTE", "trithérapie")]})
    e = Env(tmp_path, model)
    try:
        doc = e.ready(THERAPY)
        sid = next(s["id"] for s in e.analyze(doc)["sections"] if s["findings"])
        e.pipe.decide(doc, sid, "mask_excerpts")
        model.answers = {"trithérapie": [("SANTE", "psychothérapie")]}
        e.analyze(doc, all_sections=True)
        assert e.record(doc, sid)["extended"]
        out = e.pipe.decide(doc, sid, "mask_excerpts", note="vu")  # l'utilisateur confirme / the user confirms
        sec = next(s for s in out["sections"] if s["id"] == sid)
        assert sec["decision_extended"] is False and "extended" not in e.record(doc, sid)
        assert snapshot_texts(e.record(doc, sid)) == ["trithérapie", "psychothérapie"]
        assert "trithérapie" not in out["final_markdown"] and "psychothérapie" not in out["final_markdown"]
        # Une autre décision repart de zéro / another decision starts afresh.
        e.pipe.decide(doc, sid, "pending")
        out = e.pipe.decide(doc, sid, "mask_excerpts")
        assert snapshot_texts(e.record(doc, sid)) == ["psychothérapie"] and "trithérapie" in out["final_markdown"]
    finally:
        e.close()


def test_keep_and_mask_section_are_not_extended(tmp_path: Path) -> None:
    model = Model({"trithérapie": [("SANTE", "trithérapie")]})
    e = Env(tmp_path, model)
    try:
        doc = e.ready(THERAPY + "\n\n# Autre\n\nIl suit aussi une trithérapie.")
        flagged = [s["id"] for s in e.analyze(doc)["sections"] if s["findings"]]
        assert len(flagged) == 2
        first, other = flagged
        e.pipe.decide(doc, first, "mask_section")
        e.pipe.decide(doc, other, "keep")
        model.answers = {"trithérapie": [("SANTE", "psychothérapie")]}  # nouvel extrait / new excerpt
        detail = e.analyze(doc, all_sections=True)
        chosen = {s["id"]: s for s in detail["sections"]}
        assert chosen[first]["decision"] == "mask_section" and not chosen[first]["decision_extended"]
        assert chosen[other]["decision"] == "keep" and not chosen[other]["decision_extended"]
        for sid in (first, other):
            assert "excerpts" not in e.record(doc, sid) and "extended" not in e.record(doc, sid)
        assert journal(e.library, "decision_extended") == []
    finally:
        e.close()


def test_extend_snapshot_only_adds_and_folds_lazily() -> None:
    text = "Intro.\n\nIl suit une trithérapie et une psychothérapie. La trithérapie dure."
    section = {"id": "s0002", "start": 8, "end": len(text)}

    def f(excerpt: str, verified: bool = True) -> dict:
        return {"category": "SANTE", "level": "eleve", "excerpt": excerpt, "verified": verified, "reason": "r",
                "source": "modele"}

    snapshot = [{"category": "SANTE", "text": "Trithérapie", "start": 20, "end": 31}]
    calls: list[int] = []

    def index() -> masking.TextIndex:
        calls.append(1)
        return masking.TextIndex(text)

    # Même valeur (casse, accents) : rien à ajouter, texte jamais replié / same value: nothing to add, never folded.
    assert masking.extend_snapshot(index, section, snapshot, [f("trithérapie"), f("tritherapie")]) == []
    assert calls == []
    added = masking.extend_snapshot(index, section, snapshot,
                                    [f("psychothérapie"), f("psychothérapie"), f("non retrouvé", verified=False)])
    assert added == [{"category": "SANTE", "text": "psychothérapie", "start": text.index("psychothérapie"),
                      "end": text.index("psychothérapie") + len("psychothérapie")}]
    assert calls == [1] and snapshot == [{"category": "SANTE", "text": "Trithérapie", "start": 20, "end": 31}]


# --- C10 : titres publics / public titles ----------------------------------------------------------------------

def test_public_title_applies_the_decision_snapshots(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # « diabète » n'est masqué que par l'instantané d'une décision prise sur l'indice : la vue du modèle ne le signale
    # plus, le détail seul ne le sait pas ; le nom de fichier le répète. "diabète" is masked only by the snapshot of a
    # decision taken on the cue: the model's view no longer flags it, the detail alone does not know; the file name
    # repeats it.
    from gardien import report

    model = Model({"remboursé": [("SANTE", REFUND)]})
    model.gates["s0001"] = threading.Event()
    e = Env(tmp_path, model)
    try:
        doc = e.pipe.import_bytes(P3.encode("utf-8"), "Suivi diabète.txt")
        plain = e.pipe.import_bytes(P3.encode("utf-8"), "Compte rendu.txt")
        for d in (doc, plain):
            e.pipe.wait(d, until="ready", timeout=60)
        assert e.library.get(doc)["title"] == "Suivi diabète.txt"  # aucun identifiant direct / no direct identifier
        assert e.pipe.public_titles([doc, plain]) == {doc: "Suivi diabète.txt", plain: "Compte rendu.txt"}
        e.pipe.analyze(doc)
        assert until(lambda: model.calls)
        e.pipe.decide(doc, "s0001", "mask_excerpts")  # sur l'indice « diabète » / on the cue
        model.gates["s0001"].set()
        e.pipe.wait(doc, until="analyzed", timeout=60)
        e.pipe.analyze(plain)
        e.pipe.wait(plain, until="analyzed", timeout=60)
        e.pipe.decide(plain, "s0001", "mask_excerpts")  # l'extrait du modèle, rien du titre / nothing of the title
        detail = e.pipe.detail(doc)
        assert [f["excerpt"] for f in detail["sections"][0]["findings"]] == [REFUND]  # plus « diabète » / gone
        assert "diabète" not in detail["final_markdown"] and snapshot_texts(e.record(doc, "s0001"))[0] == "diabète"
        assert report.Disclosure(detail).title(detail["title"], "en") == "Suivi diabète.txt"  # le détail seul / alone
        for lang in ("fr", "en"):
            assert e.pipe.public_title(doc, lang) == "document"
            assert e.pipe.public_title(plain, lang) == "Compte rendu.txt"
            assert e.pipe.public_titles([doc, plain, doc, "d_0000000000", 42], lang) == {  # type: ignore[list-item]
                doc: "document", plain: "Compte rendu.txt"}
        # Même titre que le rapport exporté / same title as the exported report.
        payload = json.loads(e.pipe.export(doc, "json")[0])
        assert payload["document"]["title"] == "document" and e.pipe.export(doc, "md")[1].startswith("document - ")
        assert json.loads(e.pipe.export(plain, "json")[0])["document"]["title"] == "Compte rendu.txt"
        with pytest.raises(PipelineError) as info:
            e.pipe.public_title("d_0000000000")
        assert info.value.code == "not_found" and info.value.http_status == 404
        # Contenu illisible (chiffré pour un autre compte) : jamais un texte peut-être masqué / unreadable content:
        # never a possibly masked text.
        from gardien.store import StoreError

        def unreadable(*_a: object, **_k: object) -> None:
            raise StoreError("blob_unreadable", "Contenu illisible", "Unreadable content")

        monkeypatch.setattr(e.library, "get_json", unreadable)
        assert e.pipe.public_titles([plain, doc]) == {plain: "document", doc: "document"}
    finally:
        model.gates["s0001"].set()
        e.close()


def test_public_title_follows_headings_and_quoted_excerpts_like_the_report(tmp_path: Path) -> None:
    # Les deux autres sources de la règle du rapport : un titre de passage masqué avec son passage, un extrait vérifié
    # absent en clair de la version finale ; un extrait vérifié encore en clair ne rend pas le titre neutre.
    # The report rule's other sources: a heading masked with its passage, a verified excerpt no longer in clear; a
    # verified excerpt still in clear keeps the title.
    model = Model({"trithérapie": [("SANTE", "trithérapie")]})
    e = Env(tmp_path, model)
    try:
        text = "# Suivi\n\nM. Paul Exemple suit une trithérapie.\n\n# Fin\n\nÀ bientôt."
        heading = e.pipe.import_bytes(text.encode("utf-8"), "Suivi.txt")
        quoted = e.pipe.import_bytes(text.encode("utf-8"), "Note trithérapie.txt")
        kept = e.pipe.import_bytes(text.encode("utf-8"), "Note trithérapie bis.txt")
        for d in (heading, quoted, kept):
            e.pipe.wait(d, until="ready", timeout=60)
            e.pipe.analyze(d)
            e.pipe.wait(d, until="analyzed", timeout=60)
        e.pipe.decide(heading, "s0001", "mask_section")
        e.pipe.decide(quoted, "s0001", "mask_section")
        e.pipe.decide(kept, "s0002", "keep")  # une décision, rien de masqué / a decision, nothing masked
        assert e.pipe.public_titles([heading, quoted, kept], "fr") == {
            heading: "document", quoted: "document", kept: "Note trithérapie bis.txt"}
        for d in (heading, quoted, kept):
            payload = json.loads(e.pipe.export(d, "json")[0])
            assert payload["document"]["title"] == e.pipe.public_title(d, "en"), d
    finally:
        e.close()


def test_title_for_claude_without_a_running_pipeline_is_neutral_c19(tmp_path: Path) -> None:
    # C19 : le nom de fichier répète « diabète », masqué seulement par l'instantané d'une décision prise sur l'indice.
    # Sans chaîne en service pour le document, le détail seul ne porte pas cet instantané : une version finale
    # présente donne « document ». C19: the file name repeats a word masked only through a decision snapshot; with no
    # running pipeline for the document, a final version gives "document".
    from gardien import mcp_server, report
    from gardien import pipeline as pipeline_mod

    refund = "mon traitement n'est pas remboursé"
    analyzer = FakeAnalyzer(parallelism=1, rules=(("remboursé", "SANTE", refund),))
    analyzer.gate.clear()  # l'analyse attend : la décision est prise sur l'indice / decision taken on the cue
    e = Env(tmp_path, analyzer)
    try:
        doc = e.pipe.import_bytes(f"Je suis suivie pour un diabète et {refund}.".encode(), "Suivi diabète.txt")
        e.pipe.wait(doc, until="ready", timeout=60)
        e.pipe.analyze(doc)
        assert analyzer.started.wait(30)
        cue = e.pipe.detail(doc)["sections"][0]
        e.pipe.decide(doc, cue["id"], "mask_excerpts")
        analyzer.gate.set()
        e.pipe.wait(doc, until="analyzed", timeout=60)
        detail = e.pipe.detail(doc)
        assert "diabète" not in detail["final_markdown"] and detail["title"] == "Suivi diabète.txt"
        assert mcp_server._disclosed_title(detail) == "document"  # chaîne en service / running pipeline
        e.pipe.shutdown(timeout=2.0)
        assert pipeline_mod.pipeline_for(doc) is None
        # L'ancien repli (le détail seul) laissait passer le mot / the old fallback (the detail alone) let it through.
        assert report.Disclosure(detail).title(detail["title"], "en") == "Suivi diabète.txt"
        assert mcp_server._disclosed_title(detail) == "document"
        assert mcp_server._disclosed_title(detail, "autre.txt") == "document"
        # Sans version finale, rien n'est masqué : le titre reste / without a final version the title stays.
        assert mcp_server._disclosed_title({**detail, "final_markdown": None}) == "Suivi diabète.txt"
        # Détail construit à la main, aucune chaîne ne connaît ce document / hand-built detail, no pipeline has it.
        assert mcp_server._disclosed_title({"id": "d_0000000000", "title": "Note.txt", "final_markdown": "x"}) == \
            "document"
    finally:
        analyzer.gate.set()
        e.close()


# --- C8 : nouvelle analyse en échec, anciens résultats gardés / failed re-analysis, older results kept -----------

def test_rerun_failed_is_told_while_the_previous_results_are_kept(tmp_path: Path) -> None:
    model = Model({"trithérapie": [("SANTE", "trithérapie")]})
    e = Env(tmp_path, model)
    try:
        doc = e.ready(THERAPY)
        detail = e.analyze(doc)
        assert detail["analysis"]["error"] is None and detail["analysis"]["state"] == "done"
        e.events.drain()
        model.fail_all = True
        detail = e.analyze(doc, all_sections=True)
        analysis = detail["analysis"]
        assert analysis["state"] == "done" and analysis["failed"] == 0  # anciens résultats gardés / kept
        assert analysis["error"] == {
            "code": "rerun_failed",
            "fr": f"La nouvelle analyse n’a pas abouti{NNBSP}; les résultats précédents sont gardés.",
            "en": "The new analysis did not succeed; the previous results are kept."}
        assert detail["risk"] == "eleve" and e.library.get(doc)["analysis_state"] == "done"
        toasts = [ev for ev in e.events.drain() if ev["type"] == "toast"]
        assert [(t["level"], t["fr"]) for t in toasts] == [("warning", analysis["error"]["fr"])]
        assert journal(e.library, "analyze_done")[0]["failures"] == 2
        # Une nouvelle analyse réussie efface l'avis / a successful re-analysis clears the notice.
        model.fail_all = False
        assert e.analyze(doc, all_sections=True)["analysis"]["error"] is None
    finally:
        e.close()


class PartlyFailing(Model):
    """Les passages de `fail_ids` échouent / passages in `fail_ids` fail."""

    def analyze_section(self, section_id: str, text: str, *, cues: list) -> risk.SectionAnalysis:
        if section_id in self.fail_ids:
            with self._lock:
                self.calls.append(section_id)
            raise RuntimeError("panne simulée / simulated failure")
        return super().analyze_section(section_id, text, cues=cues)


def test_a_partly_failed_or_first_analysis_has_no_rerun_notice(tmp_path: Path) -> None:
    model = PartlyFailing({"trithérapie": [("SANTE", "trithérapie")]})
    e = Env(tmp_path, model)
    try:
        doc = e.ready(THERAPY)
        e.analyze(doc)
        model.fail_ids = {"s0001"}  # un passage sur deux échoue : l'autre est relu / one of two fails
        analysis = e.analyze(doc, all_sections=True)["analysis"]
        assert analysis["state"] == "done" and analysis["error"] is None
        # Première analyse entièrement en échec : état « error », pas l'avis C8 / first analysis all failed: no C8.
        model.fail_ids = {"s0001", "s0002"}
        other = e.ready(THERAPY)
        analysis = e.analyze(other)["analysis"]
        assert analysis["state"] == "error" and analysis["failed"] == 2 and analysis["error"] is None
    finally:
        e.close()


# --- C17 : formes du registre analyze_done / analyze_done journal shapes -------------------------------------------

def last_done(e: Env, doc: str) -> dict:
    """Dernière ligne analyze_done du document / the document's last analyze_done row."""
    return next(j["details"] for j in e.library.journal_list() if j["action"] == "analyze_done" and j["doc_id"] == doc)


def done_rows(e: Env, doc: str) -> list[dict]:
    return [j["details"] for j in e.library.journal_list() if j["action"] == "analyze_done" and j["doc_id"] == doc]


def test_end_of_run_entry_has_code_rerun_failed_only_for_a_c8_rerun(tmp_path: Path) -> None:
    # C17 a : code « rerun_failed » exactement quand chaque passage tenté a échoué en gardant un résultat valide plus
    # ancien, quel que soit l'état final ; sinon aucun code. C17 a: code exactly for a C8 rerun, whatever the state.
    model = Model({"trithérapie": [("SANTE", "trithérapie")]})
    e = Env(tmp_path, model)
    try:
        doc = e.ready(THERAPY)
        e.analyze(doc)
        first = last_done(e, doc)
        assert first["state"] == "done" and first["failures"] == 0 and "code" not in first  # lecture normale / normal
        model.fail_all = True
        assert e.analyze(doc, all_sections=True)["analysis"]["state"] == "done"
        rerun = last_done(e, doc)
        assert rerun == {"state": "done", "sections": 2, "total": 2, "failures": 2, "levels": {"eleve": 1, "aucun": 1},
                         "cancelled": False, "interrupted": False, "duration_ms": rerun["duration_ms"],
                         "code": "rerun_failed"}
        # Une nouvelle lecture réussie : plus de code / a successful re-read: no code again.
        model.fail_all = False
        e.analyze(doc, all_sections=True)
        assert "code" not in last_done(e, doc) and len(done_rows(e, doc)) == 3
    finally:
        e.close()


def test_rerun_failed_ending_partial_has_the_code_too(tmp_path: Path) -> None:
    # L'autre passage n'a jamais été lu : l'analyse finit « partial », c'est quand même une nouvelle lecture C8.
    # The other passage was never read: the run ends "partial", it is still a C8 rerun.
    model = Model({"trithérapie": [("SANTE", "trithérapie")]})
    e = Env(tmp_path, model)
    try:
        doc = e.ready(THERAPY)
        assert e.analyze(doc, section_ids=["s0001"])["analysis"]["state"] == "partial"
        assert "code" not in last_done(e, doc)  # première lecture, incomplète / first read, incomplete
        model.fail_all = True
        detail = e.analyze(doc, section_ids=["s0001"])
        assert detail["analysis"]["state"] == "partial" and detail["analysis"]["missing"] == 1
        assert detail["analysis"]["error"]["code"] == "rerun_failed"  # C8 dans le détail aussi / in the detail too
        rerun = last_done(e, doc)
        assert (rerun["state"], rerun["sections"], rerun["failures"], rerun["code"]) == ("partial", 1, 1,
                                                                                         "rerun_failed")
    finally:
        e.close()


def test_rerun_failed_code_ignores_older_failures_of_other_passages(tmp_path: Path) -> None:
    # « Chaque passage tenté dans cette analyse » : un autre passage en échec d'une lecture plus ancienne ne change
    # rien. Only this run's attempted passages count: another passage that failed in an older run changes nothing.
    model = PartlyFailing({"trithérapie": [("SANTE", "trithérapie")]})
    e = Env(tmp_path, model)
    try:
        doc = e.ready(THERAPY)
        model.fail_ids = {"s0002"}
        e.analyze(doc)
        partly = last_done(e, doc)
        assert (partly["state"], partly["failures"]) == ("partial", 1) and "code" not in partly  # pas C8 / not C8
        model.fail_ids = {"s0001", "s0002"}
        e.analyze(doc, section_ids=["s0001"])
        rerun = last_done(e, doc)
        assert (rerun["state"], rerun["sections"], rerun["failures"], rerun["code"]) == ("partial", 1, 1,
                                                                                         "rerun_failed")
    finally:
        e.close()


def test_failed_runs_without_kept_results_have_no_rerun_code(tmp_path: Path) -> None:
    # Première lecture entièrement en échec (rien de gardé) et lecture en partie en échec : aucun code.
    # First read all failed (nothing kept) and a partly failed read: no code.
    model = PartlyFailing({"trithérapie": [("SANTE", "trithérapie")]})
    e = Env(tmp_path, model)
    try:
        doc = e.ready(THERAPY)
        model.fail_ids = {"s0001", "s0002"}
        e.pipe.analyze(doc)
        assert until(lambda: len(done_rows(e, doc)) == 1)
        first = last_done(e, doc)
        assert (first["state"], first["failures"]) == ("error", 2) and "code" not in first
        model.fail_ids = {"s0001"}
        e.analyze(doc, all_sections=True)
        partly = last_done(e, doc)
        assert (partly["state"], partly["failures"]) == ("partial", 1) and "code" not in partly
    finally:
        e.close()


def _queue_behind_a_held_document(e: Env, model: Model, doc: str, **kw: object) -> None:
    """La chaîne lit un autre document, retenu ; `doc` attend son tour, puis l'IA locale disparaît.
    The pipeline reads another, held document; `doc` waits its turn, then the local AI goes away."""
    held = e.ready("# Autre\n\nRéunion de service lundi.")
    model.gates["s0001"] = threading.Event()
    try:
        e.pipe.analyze(held)
        assert until(lambda: e.library.get(held)["status"] == "analyzing")
        e.pipe.analyze(doc, **kw)  # type: ignore[arg-type]
        assert e.library.get(doc)["status"] == "queued"
        model._available = False
        e.pipe._available_cache = None
    finally:
        model.gates.pop("s0001").set()


def test_analyzer_gone_before_any_read_journals_kept_zero(tmp_path: Path) -> None:
    # C17 b : {state, code, kept}, rien d'obtenu avant / nothing obtained before.
    model = Model({"trithérapie": [("SANTE", "trithérapie")]})
    e = Env(tmp_path, model)
    try:
        doc = e.ready(THERAPY)
        _queue_behind_a_held_document(e, model, doc)
        assert until(lambda: bool(done_rows(e, doc)))
        assert done_rows(e, doc) == [{"state": "none", "code": "analyzer_unavailable", "kept": 0}]
        assert e.library.get(doc)["status"] == "ready"
    finally:
        e.close()


def test_analyzer_gone_after_a_full_read_journals_every_passage_kept(tmp_path: Path) -> None:
    model = Model({"trithérapie": [("SANTE", "trithérapie")]})
    e = Env(tmp_path, model)
    try:
        doc = e.ready(THERAPY)
        e.analyze(doc)
        _queue_behind_a_held_document(e, model, doc, all_sections=True)
        assert until(lambda: len(done_rows(e, doc)) == 2)
        assert last_done(e, doc) == {"state": "done", "code": "analyzer_unavailable", "kept": 2}
        assert e.library.get(doc)["status"] == "analyzed" and e.pipe.detail(doc)["risk"] == "eleve"
    finally:
        e.close()


def test_analysis_failed_after_a_full_read_journals_every_passage_kept(tmp_path: Path,
                                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    # La lecture va au bout, puis l'enregistrement de son issue échoue une fois : _analysis_failed « analysis_failed »,
    # les résultats obtenus sont gardés. The read completes, then storing its outcome fails once.
    model = Model({"trithérapie": [("SANTE", "trithérapie")]})
    e = Env(tmp_path, model)
    try:
        doc = e.ready(THERAPY)
        settle = e.pipe._settle
        calls: list[int] = []

        def settle_once_failing(*args: object, **kwargs: object):
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("panne simulée / simulated failure")
            return settle(*args, **kwargs)  # type: ignore[arg-type]

        monkeypatch.setattr(e.pipe, "_settle", settle_once_failing)
        e.pipe.analyze(doc)
        assert until(lambda: bool(done_rows(e, doc)))
        assert done_rows(e, doc) == [{"state": "done", "code": "analysis_failed", "kept": 2}]
        assert len(model.calls) == 2 and e.pipe.detail(doc)["analysis"]["state"] == "done"
    finally:
        e.close()


# --- UX-19 : IA absente / missing AI ------------------------------------------------------------------------------

def test_missing_ai_message_says_where_to_install_it(tmp_path: Path) -> None:
    e = Env(tmp_path, FakeAnalyzer(available=False))
    try:
        doc = e.ready(THERAPY)
        with pytest.raises(PipelineError) as info:
            e.pipe.analyze(doc)
        assert info.value.code == "analyzer_unavailable" and info.value.http_status == 409
        assert info.value.fr == f"IA locale non installée{NNBSP}: installez l’IA locale (Réglages › IA locale)"
        assert info.value.en == "Local AI not installed: install the local AI (Settings › Local AI)"
    finally:
        e.close()
