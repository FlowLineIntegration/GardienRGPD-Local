"""Mesure du second niveau : avertissement, latence hors cache, mesure publiée / second-level evaluation.

Faux analyseur (aucun modèle) ; la politique réelle (`risk.validate`) s'applique. Fake analyser, real policy.
"""

from __future__ import annotations

import json
import zlib
from pathlib import Path

import pytest

from gardien import evaluate, risk, taxonomy

NNBSP = chr(0x202F)  # espace fine insécable / narrow no-break space
C4_KEYS ={"date", "prompt_version", "corpus_passages", "passage", "category", "negatives_mask_recommended_rate"}


@pytest.fixture(autouse=True)
def _home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GARDIEN_HOME", str(tmp_path / "home"))


class CueModel:
    """« Modèle » qui reprend les indices lexicaux comme signalements / "model" echoing the lexical cues."""

    parallelism = 2

    def __init__(self) -> None:
        self.calls = 0

    def info(self) -> dict:
        return {"model": "fake.gguf", "model_sha256": "f" * 64, "prompt_version": risk.PROMPT_VERSION}

    def analyze_section(self, section_id: str, text: str, *, cues: list[taxonomy.Cue]) -> risk.SectionAnalysis:
        self.calls += 1
        items = [{"categorie": c.code, "extrait": c.text, "raison": "Indice repris."} for c in cues[:4]]
        findings, stats = risk.validate({"signalements": items}, text, cues)
        stats.update({"attempts": 1, "prompt_n": 100, "prompt_ms": 50.0, "predicted_n": 20, "predicted_ms": 40.0})
        return risk.SectionAnalysis(section_id, risk.section_level(findings), findings, True, None, 7, stats)


def _corpus(tmp_path: Path, n: int = 6) -> Path:
    rows = [{"id": f"p{i}", "text": "Il est en arrêt maladie." if i % 2 else "Réunion de service lundi.",
             "labels": ["SANTE"] if i % 2 else [], "excerpts": {}} for i in range(n)]
    path = tmp_path / "corpus.jsonl"
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
    return path


def test_notice_names_the_single_ai_annotator() -> None:
    # HON-9 : l'annotateur unique est l'assistant d'IA Claude, pas « une seule personne ».
    assert "l’assistant d’IA Claude" in evaluate.NOTICE["fr"] and "sans second annotateur" in evaluate.NOTICE["fr"]
    assert "the Claude AI assistant" in evaluate.NOTICE["en"] and "no second annotator" in evaluate.NOTICE["en"]
    assert "une seule personne" not in evaluate.NOTICE["fr"] + (evaluate.__doc__ or "")


def test_latency_counts_only_passages_read_during_the_run(tmp_path: Path) -> None:
    # CORE-14 : une réponse reprise du cache a été mesurée ailleurs ; elle ne compte pas dans la latence.
    corpus = _corpus(tmp_path)
    first = evaluate.run(corpus, out=tmp_path / "out1", date="2026-11-29", analyzer=CueModel())  # type: ignore
    assert first["notice"] == evaluate.NOTICE and first["run"]["from_cache"] == 0
    assert first["latency_ms"]["n"] == 6 and first["latency_ms"]["from_cache_excluded"] == 0
    second = evaluate.run(corpus, out=tmp_path / "out2", date="2026-11-29", analyzer=CueModel())  # type: ignore
    assert second["run"]["from_cache"] == 6
    assert second["latency_ms"]["n"] == 0 and second["latency_ms"]["mean"] is None
    assert second["latency_ms"]["from_cache_excluded"] == 6
    assert second["overall"]["modele"]["passage"] == first["overall"]["modele"]["passage"]  # mêmes chiffres
    md = Path(second["paths"]["md"]).read_text(encoding="utf-8")
    assert "6 réponses reprises du cache, non comptées" in md and "l’assistant d’IA Claude" in md
    assert "evaluation" not in second["paths"]  # pas le corpus par défaut / not the default corpus


def test_default_corpus_run_writes_the_published_measurement(tmp_path: Path) -> None:
    target = tmp_path / "evaluation.json"
    analyzer = CueModel()
    full = evaluate.run(evaluate.default_corpus(), out=tmp_path / "out", date="2026-11-29", analyzer=analyzer,  # type: ignore
                        use_cache=False, publish_to=target)
    assert full["paths"]["evaluation"] == str(target)
    published = json.loads(target.read_text(encoding="utf-8"))
    assert set(published) == C4_KEYS
    assert set(published["passage"]) == {"precision", "recall", "f1", "fp_rate_negatives"}
    assert set(published["category"]) == {"micro_f1", "macro_f1"}
    model = full["overall"]["modele"]
    assert published["passage"] == {k: model["passage"][k] for k in published["passage"]}  # modèle seul
    assert published["category"] == {"micro_f1": model["micro"]["f1"], "macro_f1": model["macro_f1"]}
    assert published["date"] == "2026-11-29" and published["prompt_version"] == risk.PROMPT_VERSION
    assert published["corpus_passages"] == full["corpus"]["passages"] == analyzer.calls
    negatives = full["recommended"]["negatifs"]
    masked = negatives.get("mask_excerpts", 0) + negatives.get("mask_section", 0)
    assert published["negatives_mask_recommended_rate"] == round(masked / sum(negatives.values()), 4)
    values = [*published["passage"].values(), *published["category"].values(),
              published["negatives_mask_recommended_rate"]]
    assert all(v is not None and 0 <= v <= 1 for v in values)  # jamais None : l'application le refuserait
    # Une mesure partielle (--limit) ne remplace jamais la mesure publiée / a partial run never replaces it.
    target.unlink()
    part = evaluate.run(evaluate.default_corpus(), limit=5, out=tmp_path / "out3", date="2026-11-29",
                        analyzer=CueModel(), use_cache=False, publish_to=target)  # type: ignore[arg-type]
    assert "evaluation" not in part["paths"] and not target.exists()
    with pytest.raises(ValueError):
        evaluate.write_published(part, target)
    with pytest.raises(ValueError):
        evaluate.write_published({**full, "corpus_sha256": "0" * 64}, target)


class FlakyModel(CueModel):
    """Environ un passage sur `every` échoue, toujours les mêmes (modèle en panne pendant la mesure) / about one
    passage in `every` fails, always the same ones (model broken during the run)."""

    def __init__(self, every: int) -> None:
        super().__init__()
        self.every = every

    def analyze_section(self, section_id: str, text: str, *, cues: list[taxonomy.Cue]) -> risk.SectionAnalysis:
        if zlib.crc32(section_id.encode("utf-8")) % self.every == 0:
            return risk.SectionAnalysis(section_id, "aucun", [], False, "timeout", 7, {"attempts": 1})
        return super().analyze_section(section_id, text, cues=cues)


def test_publication_refuses_failures_another_prompt_and_missing_values(tmp_path: Path) -> None:
    # K8 : write_published applique les mêmes refus que run() et ceux du lecteur de l'application.
    # K8: write_published applies run()'s refusals and those of the app's reader.
    from gardien.server import parse_evaluation

    full = evaluate.run(evaluate.default_corpus(), out=tmp_path / "full", date="2026-11-29", analyzer=CueModel(),  # type: ignore[arg-type]
                        use_cache=False, publish_to=tmp_path / "first.json")
    target = tmp_path / "evaluation.json"
    assert evaluate.write_published(full, target) == target  # une mesure valide est acceptée / a valid run is accepted
    parse_evaluation(json.loads(target.read_text(encoding="utf-8")))  # et l'application la lit / and the app reads it
    target.unlink()
    passages = full["run"]["passages"]
    model = full["overall"]["modele"]
    limit = int(evaluate.MAX_PUBLISHED_FAILURE_RATE * passages)
    refused = {
        "too_many_failures": {**full, "failures": {"timeout": limit + 1}},
        "other_prompt": {**full, "prompt_fingerprint": "0" * 16},
        "missing_values": {**full, "overall": {**full["overall"], "modele": {**model, "macro_f1": None}}},
        "out_of_range": {**full, "overall": {**full["overall"], "modele": {
            **model, "passage": {**model["passage"], "precision": 1.5}}}},
        "partial_run": {**full, "run": {**full["run"], "limit": 5}},
    }
    for code, report in refused.items():
        with pytest.raises(evaluate.NotPublishable) as info:
            evaluate.write_published(report, target)
        assert info.value.code == code and isinstance(info.value, ValueError) and " / " in str(info.value)
        assert not target.exists()  # rien d'écrit / nothing written
    with pytest.raises(evaluate.NotPublishable) as info:
        evaluate.write_published({**full, "prompt_version": "risque-1.0"}, target)
    assert info.value.code == "other_prompt" and risk.PROMPT_VERSION in str(info.value)
    evaluate.write_published({**full, "failures": {"timeout": limit}}, target)  # 5 % tout juste / exactly 5 %
    assert target.exists()


def test_a_run_with_too_many_failures_is_not_published(tmp_path: Path) -> None:
    target = tmp_path / "evaluation.json"
    report = evaluate.run(evaluate.default_corpus(), out=tmp_path / "out", date="2026-11-29",
                          analyzer=FlakyModel(every=5), use_cache=False, publish_to=target)  # type: ignore[arg-type]
    assert sum(report["failures"].values()) > evaluate.MAX_PUBLISHED_FAILURE_RATE * report["run"]["passages"]
    assert report["paths"]["evaluation_skipped"] == "too_many_failures" and not target.exists()
    assert Path(report["paths"]["json"]).is_file()  # le rapport reste écrit / the report is still written


def test_the_existing_risque_1_0_benchmarks_cannot_be_published() -> None:
    # Le rapport « brouillon » (invite d'essai, rappel 0,15) ne peut plus être publié ; les rapports risque-1.0 sont
    # un historique. The draft report can no longer be shipped; risque-1.0 reports are history.
    root = Path(evaluate.__file__).resolve().parents[2] / "benchmarks"
    found = False
    for name in ("risk-2026-11-29.json", "risk-2026-11-29-brouillon-exemples-dans-le-bloc.json"):
        bench = root / name
        if not bench.is_file():
            continue
        report = json.loads(bench.read_text(encoding="utf-8"))
        if report.get("prompt_fingerprint") == evaluate._prompt_fingerprint():
            continue  # remplacé par une mesure de l'invite actuelle / replaced by a current-prompt run
        found = True
        with pytest.raises(evaluate.NotPublishable) as info:
            evaluate.check_publishable(report)
        assert info.value.code in ("other_prompt", "other_corpus")
    if not found:
        pytest.skip("aucun rapport risque-1.0 publié / no risque-1.0 report shipped")


@pytest.mark.parametrize("name", ["risk-2026-11-29", "risk-2026-11-29-brouillon-exemples-dans-le-bloc"])
def test_published_benchmarks_carry_the_current_notice(name: str) -> None:
    # HON-9 : `gardien eval --render` a réécrit l'avertissement des rapports publiés / notice re-rendered.
    bench = Path(evaluate.__file__).resolve().parents[2] / "benchmarks" / f"{name}.json"
    if not bench.is_file():
        pytest.skip("rapport publié absent / published report missing")
    report = json.loads(bench.read_text(encoding="utf-8"))
    assert report["notice"] == evaluate.NOTICE
    md = bench.with_suffix(".md").read_text(encoding="utf-8")
    assert evaluate.NOTICE["fr"] in md and evaluate.NOTICE["en"] in md and "une seule personne" not in md


def test_render_keeps_hand_written_notes(tmp_path: Path) -> None:
    # `--render` corrige l'avertissement sans perdre les notes écrites à la main (méthode, brouillon) des rapports
    # publiés. --render fixes the notice without losing the hand-written notes of published reports.
    report = evaluate.run(_corpus(tmp_path), out=tmp_path / "out", date="2026-11-29", analyzer=CueModel())  # type: ignore[arg-type]
    md = Path(report["paths"]["md"]).read_text(encoding="utf-8")
    assert evaluate.preface_from_markdown(md) is None  # rapport généré : aucune note / generated: no note
    note = "> **Méthode / method.** Note écrite à la main,\n> sur deux lignes."
    edited = md.replace(evaluate._SUBTITLE + "\n\n", evaluate._SUBTITLE + "\n\n" + note + "\n\n", 1)
    old = edited.replace(evaluate.NOTICE["fr"], "Évaluation indicative, ancien avertissement : une seule personne.")
    assert evaluate.preface_from_markdown(old) == note
    rendered = evaluate.to_markdown({**report, "preface": note})
    assert rendered.index(note) < rendered.index(evaluate.NOTICE["fr"]) and rendered.count(note) == 1
    assert evaluate.preface_from_markdown(rendered) == note  # un second rendu la garde / a second render keeps it


def test_markdown_report_uses_french_typography(tmp_path: Path) -> None:
    report = evaluate.run(_corpus(tmp_path), out=tmp_path / "out", date="2026-11-29", analyzer=CueModel())  # type: ignore[arg-type]
    md = Path(report["paths"]["md"]).read_text(encoding="utf-8")
    french = [line for line in md.splitlines() if not line.startswith(("*", "|"))]
    assert not any(" :" in line or " ;" in line for line in french)
    assert f"«{NNBSP}risque faible{NNBSP}»" in md and "Low risk" not in md and "\"low risk\"" in md


def test_published_measurement_from_the_existing_benchmark(tmp_path: Path) -> None:
    bench = Path(evaluate.__file__).resolve().parents[2] / "benchmarks" / "risk-2026-11-29.json"
    if not bench.is_file():
        pytest.skip("rapport publié absent / published report missing")
    report = json.loads(bench.read_text(encoding="utf-8"))
    summary = evaluate.publishable(report)
    assert set(summary) == C4_KEYS and summary["corpus_passages"] == report["corpus"]["passages"]
    assert summary["passage"]["precision"] == report["overall"]["modele"]["passage"]["precision"]
    with pytest.raises(ValueError):
        evaluate.publishable({"overall": {"filet": {}}})  # filet seul : rien à publier / net only
