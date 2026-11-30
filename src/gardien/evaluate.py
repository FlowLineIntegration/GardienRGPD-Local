"""Mesure du second niveau sur le corpus fictif / measuring the second level on the fictitious corpus.

Chaque passage de `eval/corpus_risque.jsonl` passe par `RiskAnalyzer.analyze_section` (indices lexicaux calculés),
puis on compte, par catégorie et au total : précision, rappel, F1 (catégorie présente ou absente par passage),
détection au niveau du passage (au moins un signalement ou aucun), faux positifs sur les négatifs, taux d'extraits
vérifiés, latence (moyenne, médiane, p95). Trois systèmes sont comparés pour que l'apport de chacun soit visible :
le modèle seul, le filet lexical seul, et les deux combinés (ce que l'application montre).
Résultats : `benchmarks/risk-<date>.json` et `.md`. Les réponses sont mises en cache par passage (JSONL) : une
mesure interrompue reprend où elle s'était arrêtée ; la latence ne compte que les passages lus pendant l'exécution
(une réponse reprise du cache a été mesurée ailleurs, peut-être avec d'autres réglages). Sur le corpus par défaut, en
entier et avec le modèle, la mesure publiée par l'application (`src/gardien/evaluation.json`, lue par
GET /api/status) est réécrite : modèle seul, au niveau du passage et des catégories.

Every passage of the corpus goes through `RiskAnalyzer.analyze_section` (lexical cues computed), then per category
and overall: precision, recall, F1 (category present/absent per passage), passage-level detection, false positives
on negatives, verified excerpt rate, latency (mean, median, p95). Three systems are compared: model alone, lexical
net alone, both combined (what the app shows). Outputs JSON + Markdown; answers are cached per passage (JSONL), so an
interrupted run resumes; latency counts only passages read during this run. On the whole default corpus with the
model, the measurement shipped with the app (`src/gardien/evaluation.json`, served by GET /api/status) is rewritten.

Le corpus est fictif, écrit et annoté par un seul annotateur, l'assistant d'IA Claude, sans second annotateur : ces
chiffres sont indicatifs et ne prédisent pas la performance sur de vrais documents. The corpus is fictitious, written
and labelled by a single annotator, the Claude AI assistant, with no second annotator: figures are indicative only.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import contextlib
import datetime as _dt
import hashlib
import json
import math
import multiprocessing
import os
import statistics
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from gardien import __version__, config, taxonomy
from gardien.risk import DEVELOPER, EXAMPLE_TURNS, PROMPT_VERSION, SCHEMA, RiskAnalyzer, SectionAnalysis

SYSTEMS = ("modele", "filet", "combine")
SYSTEM_LABELS = {"modele": "Modèle seul / model only", "filet": "Filet lexical seul / lexical net only",
                 "combine": "Modèle + filet / combined"}
NNBSP = chr(0x202F)  # espace fine insécable / narrow no-break space
NOTICE = {"fr": "Évaluation indicative par un modèle local, sur un corpus fictif de passages courts écrits et annotés "
                f"par un seul annotateur, l’assistant d’IA Claude, sans second annotateur{NNBSP}: ces chiffres ne "
                "prédisent pas la performance sur de vrais documents. Première barrière, pas une "
                f"certification{NNBSP}; vous restez responsable.",
          "en": "Indicative evaluation of a local model on a fictitious corpus of short passages written and labelled "
                "by a single annotator, the Claude AI assistant, with no second annotator: these figures do not "
                "predict performance on real documents. A first barrier, not a certification; you remain "
                "responsible."}
MASKING_DECISIONS = ("mask_excerpts", "mask_section")
MAX_PUBLISHED_FAILURE_RATE = 0.05  # au-delà, la mesure n'est pas publiée / beyond, the measurement is not shipped


def default_corpus() -> Path:
    return config.bundle_dir() / "eval" / "corpus_risque.jsonl"


def published_path() -> Path:
    """Mesure livrée avec l'application (tout fichier non .py de `src/gardien` est empaqueté) / measurement shipped
    with the app (every non-.py file under `src/gardien` is bundled)."""
    return Path(__file__).resolve().parent / "evaluation.json"


def default_out_dir() -> Path:
    return (config.data_dir() if config.is_frozen() else config.bundle_dir()) / "benchmarks"


def load_corpus(path: Path) -> list[dict]:
    items: list[dict] = []
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        item = json.loads(line)
        if not isinstance(item.get("id"), str) or not isinstance(item.get("text"), str):
            raise ValueError(f"ligne {n} invalide / invalid line {n}")
        item.setdefault("labels", [])
        item.setdefault("excerpts", {})
        items.append(item)
    return items


# --- Cache par passage / per-passage cache --------------------------------------------------------------------
def _prompt_fingerprint() -> str:
    h = hashlib.sha256()
    h.update(DEVELOPER.encode("utf-8"))
    h.update(json.dumps(EXAMPLE_TURNS, ensure_ascii=False).encode("utf-8"))
    h.update(json.dumps(SCHEMA, sort_keys=True).encode("utf-8"))
    return h.hexdigest()[:16]


class _Cache:
    """Réponses déjà obtenues (seulement celles réussies) / answers already obtained (successful ones only)."""

    def __init__(self, path: Path | None, model_sha: str | None) -> None:
        self.path = path
        self.model_sha = model_sha or "none"
        self.lock = threading.Lock()
        self.entries: dict[str, dict] = {}
        if path is not None and path.is_file():
            for line in path.read_text(encoding="utf-8").splitlines():
                try:
                    row = json.loads(line)
                    self.entries[row["key"]] = row["analysis"]
                except (ValueError, KeyError, TypeError):
                    continue

    def key(self, item: dict) -> str:
        text_sha = hashlib.sha256(item["text"].encode("utf-8")).hexdigest()[:16]
        return "|".join((item["id"], text_sha, PROMPT_VERSION, _prompt_fingerprint(), taxonomy.TAXONOMY_VERSION,
                         self.model_sha))

    def get(self, item: dict) -> SectionAnalysis | None:
        row = self.entries.get(self.key(item))
        return SectionAnalysis.from_dict(row) if row else None

    def put(self, item: dict, analysis: SectionAnalysis) -> None:
        if self.path is None or not analysis.ok:
            return
        row = {"key": self.key(item), "analysis": analysis.to_dict()}
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            self.entries[row["key"]] = row["analysis"]


# --- Métriques / metrics ------------------------------------------------------------------------------------------
def _ratio(a: int, b: int) -> float | None:
    return round(a / b, 4) if b else None


def _prf(tp: int, fp: int, fn: int) -> dict:
    p, r = _ratio(tp, tp + fp), _ratio(tp, tp + fn)
    f1 = round(2 * p * r / (p + r), 4) if p is not None and r is not None and (p + r) > 0 else (
        0.0 if p is not None and r is not None else None)
    return {"tp": tp, "fp": fp, "fn": fn, "precision": p, "recall": r, "f1": f1}


def _percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    k = max(0, min(len(s) - 1, math.ceil(q * len(s)) - 1))
    return s[k]


def _gold_spans(item: dict, code: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    for ex in item["excerpts"].get(code, []):
        start = item["text"].find(ex)
        while start >= 0:
            spans.append((start, start + len(ex)))
            start = item["text"].find(ex, start + 1)
    return spans


def _predictions(item: dict, analysis: SectionAnalysis | None) -> dict[str, set[str]]:
    net = {c.code for c in taxonomy.find_cues(item["text"])}
    model = {f.category for f in analysis.findings if f.source == "modele"} if analysis else set()
    return {"modele": model, "filet": net, "combine": model | net}


def compute_metrics(items: list[dict], analyses: dict[str, SectionAnalysis | None], *,
                    fresh: set[str] | None = None) -> dict:
    """Toutes les métriques à partir des analyses / all metrics from the analyses (pure function).

    `fresh` : passages lus pendant cette exécution (défaut : tous) ; seuls eux comptent pour la latence et le débit.
    `fresh`: passages read during this run (default: all); only they count for latency and throughput.
    """
    with_model = any(a is not None for a in analyses.values())
    systems = SYSTEMS if with_model else ("filet",)
    counts = {s: {c: [0, 0, 0] for c in taxonomy.CODES} for s in systems}
    passage = {s: {"tp": 0, "fp": 0, "fn": 0, "tn": 0, "exact_set": 0} for s in systems}
    by_difficulty: dict[str, dict[str, list[int]]] = {}
    support = dict.fromkeys(taxonomy.CODES, 0)
    for item in items:
        gold = set(item["labels"])
        for c in gold:
            support[c] = support.get(c, 0) + 1
        preds = _predictions(item, analyses.get(item["id"]))
        diff = by_difficulty.setdefault(str(item.get("difficulty", "?")), {s: [0, 0] for s in systems})
        for s in systems:
            pred = preds[s]
            for c in taxonomy.CODES:
                if c in pred and c in gold:
                    counts[s][c][0] += 1
                elif c in pred:
                    counts[s][c][1] += 1
                elif c in gold:
                    counts[s][c][2] += 1
            flagged, positive = bool(pred), bool(gold)
            key = ("tp" if flagged else "fn") if positive else ("fp" if flagged else "tn")
            passage[s][key] += 1
            passage[s]["exact_set"] += int(pred == gold)
            if positive:
                diff[s][0] += int(bool(pred & gold))
                diff[s][1] += 1

    per_category: dict[str, dict] = {}
    for c in taxonomy.CODES:
        per_category[c] = {"support": support[c], "level": taxonomy.BY_CODE[c].level.code}
        for s in systems:
            per_category[c][s] = _prf(*counts[s][c])
    overall: dict[str, dict] = {}
    for s in systems:
        tp = sum(v[0] for v in counts[s].values())
        fp = sum(v[1] for v in counts[s].values())
        fn = sum(v[2] for v in counts[s].values())
        micro = _prf(tp, fp, fn)
        f1s = [per_category[c][s]["f1"] for c in taxonomy.CODES if support[c] and per_category[c][s]["f1"] is not None]
        pa = passage[s]
        negatives = pa["fp"] + pa["tn"]
        overall[s] = {"micro": micro, "macro_f1": round(sum(f1s) / len(f1s), 4) if f1s else None,
                      "passage": _prf(pa["tp"], pa["fp"], pa["fn"]) | {
                          "tn": pa["tn"], "accuracy": _ratio(pa["tp"] + pa["tn"], len(items)),
                          "fp_rate_negatives": _ratio(pa["fp"], negatives),
                          "exact_category_set": _ratio(pa["exact_set"], len(items))},
                      "recall_by_difficulty": {d: _ratio(v[s][0], v[s][1]) for d, v in sorted(by_difficulty.items())}}

    out: dict[str, Any] = {"per_category": per_category, "overall": overall,
                           "corpus": {"passages": len(items), "positives": sum(1 for i in items if i["labels"]),
                                      "negatives": sum(1 for i in items if not i["labels"])}}
    if not with_model:
        return out

    findings = [(i, f) for i in items if (a := analyses.get(i["id"])) for f in a.findings if f.source == "modele"]
    verified = [(i, f) for i, f in findings if f.verified]
    methods: dict[str, int] = {}
    for i in items:
        a = analyses.get(i["id"])
        for m, n in ((a.stats.get("methods") or {}) if a else {}).items():
            methods[m] = methods.get(m, 0) + int(n)
    agree = [(i, f) for i, f in verified if f.category in i["labels"]]
    overlap = sum(1 for i, f in agree if any(f.start is not None and f.end is not None and f.start < e and s < f.end
                                             for s, e in _gold_spans(i, f.category)))
    out["excerpts"] = {"model_findings": len(findings), "verified": len(verified),
                       "verification_rate": _ratio(len(verified), len(findings)), "methods": methods,
                       "true_category_with_verified_excerpt": len(agree),
                       "overlap_with_gold_rate": _ratio(overlap, len(agree)),
                       "dropped_tag_only": sum(int(a.stats.get("dropped_tag") or 0) for a in analyses.values() if a)}

    # Latence : réponses obtenues pendant cette exécution seulement (le cache garde la durée d'une autre exécution).
    # Latency: answers obtained during this run only (the cache keeps another run's duration).
    called = [a for sid, a in analyses.items() if a is not None and a.stats.get("attempts")
              and (fresh is None or sid in fresh)]
    lat = [float(a.duration_ms) for a in called]
    prompt_rates = [a.stats["prompt_n"] / (a.stats["prompt_ms"] / 1000) for a in called
                    if a.stats.get("prompt_n") and a.stats.get("prompt_ms")]
    gen_rates = [a.stats["predicted_n"] / (a.stats["predicted_ms"] / 1000) for a in called
                 if a.stats.get("predicted_n") and a.stats.get("predicted_ms")]
    cache = [a.stats["cache_n"] / max(1, a.stats["cache_n"] + (a.stats.get("prompt_n") or 0)) for a in called
             if isinstance(a.stats.get("cache_n"), int)]
    out["latency_ms"] = {"n": len(lat),
                         "from_cache_excluded": sum(1 for sid, a in analyses.items() if a is not None
                                                    and fresh is not None and sid not in fresh),
                         "mean": round(statistics.fmean(lat)) if lat else None,
                         "median": round(statistics.median(lat)) if lat else None,
                         "p95": _percentile(lat, 0.95), "max": max(lat) if lat else None,
                         "prompt_tokens_per_s": round(statistics.median(prompt_rates), 1) if prompt_rates else None,
                         "generated_tokens_per_s": round(statistics.median(gen_rates), 1) if gen_rates else None,
                         "prompt_cache_share": round(statistics.median(cache), 3) if cache else None}
    failures: dict[str, int] = {}
    for a in analyses.values():
        if a is not None and not a.ok:
            failures[a.error or "?"] = failures.get(a.error or "?", 0) + 1
    levels: dict[str, dict[str, int]] = {"positifs": {}, "negatifs": {}}
    recommended: dict[str, dict[str, int]] = {"positifs": {}, "negatifs": {}}
    for i in items:
        a = analyses.get(i["id"])
        if a is None:
            continue
        group = "positifs" if i["labels"] else "negatifs"
        levels[group][a.level] = levels[group].get(a.level, 0) + 1
        rec = a.recommended or "aucune"
        recommended[group][rec] = recommended[group].get(rec, 0) + 1
    out["failures"] = failures
    out["levels"] = levels
    out["recommended"] = recommended
    return out


def publishable(report: dict) -> dict:
    """Mesure publiée par l'application (GET /api/status, `Status.evaluation`) : modèle seul, au niveau du passage et
    des catégories, et part des négatifs dont la décision conseillée masque quelque chose ; fractions de 0 à 1.
    Measurement shown by the app: model only, passage and category level, and the share of negatives whose
    recommended decision masks something; fractions 0..1."""
    model = (report.get("overall") or {}).get("modele")
    if not model:
        raise ValueError("rapport sans modèle (filet seul ?) / report without the model (net only?)")
    passage = model.get("passage") or {}
    negatives = (report.get("recommended") or {}).get("negatifs") or {}
    total = sum(int(v) for v in negatives.values())
    masked = sum(int(negatives.get(k) or 0) for k in MASKING_DECISIONS)
    return {
        "date": report.get("date"),
        "prompt_version": report.get("prompt_version"),
        "corpus_passages": int((report.get("corpus") or {}).get("passages") or 0),
        "passage": {k: passage.get(k) for k in ("precision", "recall", "f1", "fp_rate_negatives")},
        "category": {"micro_f1": (model.get("micro") or {}).get("f1"), "macro_f1": model.get("macro_f1")},
        "negatives_mask_recommended_rate": _ratio(masked, total),
    }


def _is_default_corpus(corpus: Path) -> bool:
    try:
        return Path(corpus).resolve() == default_corpus().resolve()
    except OSError:
        return False


class NotPublishable(ValueError):
    """Mesure refusée pour la publication, avec un code et un message bilingue / measurement refused for publication,
    with a code and a bilingual message."""

    def __init__(self, code: str, fr: str, en: str) -> None:
        super().__init__(f"{fr} / {en}")
        self.code = code


def _fraction_ok(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value) and 0 <= value <= 1


def check_publishable(report: dict) -> dict:
    """Mesure à publier, après toutes les vérifications ; lève `NotPublishable` sinon / the measurement to publish,
    after every check; raises `NotPublishable` otherwise.

    Refusés : mesure partielle (`--limit`) ou sans modèle ; autre corpus que le corpus par défaut ; plus de 5 % de
    passages en échec (la limite de `run`) ; invite autre que l'invite actuelle (version et empreinte : un rapport
    d'une ancienne invite reste un historique) ; valeur manquante (None) ou hors de 0..1, que l'application
    refuserait. Refused: a partial or model-less run; another corpus; more than 5 % failed passages (run's limit);
    another prompt than the current one (version and fingerprint); a missing (None) or out-of-range value."""
    run_info = report.get("run") or {}
    if run_info.get("limit") is not None or report.get("kind") != "modele":
        raise NotPublishable("partial_run", "mesure partielle ou sans modèle", "partial or model-less measurement")
    corpus = default_corpus()
    if report.get("corpus_file") != corpus.name or (
            corpus.is_file() and report.get("corpus_sha256") != hashlib.sha256(corpus.read_bytes()).hexdigest()):
        raise NotPublishable("other_corpus", "autre corpus que le corpus par défaut", "not the default corpus")
    passages = int(run_info.get("passages") or (report.get("corpus") or {}).get("passages") or 0)
    failed = sum(int(v) for v in (report.get("failures") or {}).values())
    if passages <= 0 or failed > MAX_PUBLISHED_FAILURE_RATE * passages:
        raise NotPublishable(
            "too_many_failures",
            f"trop de passages en échec{NNBSP}: {failed} sur {passages} (limite 5{NNBSP}%)",
            f"too many failed passages: {failed} of {passages} (limit 5%)")
    if report.get("prompt_version") != PROMPT_VERSION or report.get("prompt_fingerprint") != _prompt_fingerprint():
        raise NotPublishable(
            "other_prompt",
            f"mesure faite avec une autre invite que l’invite actuelle {PROMPT_VERSION} (empreinte "
            f"{_prompt_fingerprint()})",
            f"measured with another prompt than the current {PROMPT_VERSION} (fingerprint {_prompt_fingerprint()})")
    summary = publishable(report)
    values = {**{f"passage.{k}": v for k, v in summary["passage"].items()},
              **{f"category.{k}": v for k, v in summary["category"].items()},
              "negatives_mask_recommended_rate": summary["negatives_mask_recommended_rate"]}
    missing = sorted(k for k, v in values.items() if v is None)
    if missing or not isinstance(summary.get("date"), str) or not summary["date"]:
        raise NotPublishable("missing_values", f"valeurs manquantes{NNBSP}: {', '.join(missing) or 'date'}",
                             f"missing values: {', '.join(missing) or 'date'}")
    wrong = sorted(k for k, v in values.items() if not _fraction_ok(v))
    if wrong or summary["corpus_passages"] <= 0:
        raise NotPublishable("out_of_range", f"valeurs hors de 0..1{NNBSP}: {', '.join(wrong) or 'corpus_passages'}",
                             f"values outside 0..1: {', '.join(wrong) or 'corpus_passages'}")
    return summary


def write_published(report: dict, path: Path | None = None) -> Path:
    """Écrit la mesure publiée (atomique) après `check_publishable` ; rien n'est écrit si elle est refusée / writes
    the shipped measurement (atomically) after `check_publishable`; nothing is written when it is refused."""
    summary = check_publishable(report)
    target = Path(path) if path is not None else published_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, target)
    return target


# --- Exécution / run ------------------------------------------------------------------------------------------------
def _cache_path(model_sha: str | None) -> Path:
    return config.data_dir() / "eval-cache" / f"risk-{(model_sha or 'none')[:12]}.jsonl"


def run(corpus: Path, *, limit: int | None = None, out: Path | None = None, date: str | None = None,
        analyzer: RiskAnalyzer | None = None, use_cache: bool = True, net_only: bool = False,
        progress: Callable[[int, int], None] | None = None, publish_to: Path | None = None) -> dict:
    """Évalue le second niveau et écrit `risk-<date>.json` + `.md` / evaluate and write the reports.

    `out` : dossier de sortie (défaut `benchmarks/`) ou chemin d'un `.json`. `net_only` : filet lexical seul, sans
    modèle (fichiers `risk-<date>-filet.*`). Sur le corpus par défaut, sans `limit` et avec le modèle, la mesure
    publiée est réécrite (`publish_to`, défaut `src/gardien/evaluation.json` ; jamais depuis l'application
    empaquetée). Returns the report dict (with `paths`). On the default corpus, without `limit` and with the model,
    the shipped measurement is rewritten (`publish_to`, default `src/gardien/evaluation.json`; never from the frozen
    app).
    """
    items = load_corpus(corpus)
    if limit is not None:
        items = items[: max(0, limit)]
    date = date or _dt.date.today().isoformat()
    analyzer = analyzer or (None if net_only else _default_analyzer())
    info = analyzer.info() if analyzer else {}
    runtime_status: dict = {}
    analyses: dict[str, SectionAnalysis | None] = {i["id"]: None for i in items}
    fresh: set[str] = set()
    cached = 0
    t0 = time.perf_counter()
    if analyzer is not None:
        cache = _Cache(_cache_path(info.get("model_sha256")) if use_cache else None, info.get("model_sha256"))
        todo = []
        for item in items:
            hit = cache.get(item)
            if hit is not None:
                analyses[item["id"]] = hit
                cached += 1
            else:
                todo.append(item)
        if todo:
            with contextlib.suppress(Exception):  # l'échec se lira passage par passage / failures show per passage
                analyzer.runtime().ensure_started()  # un seul démarrage avant la charge / start once first
        done = [len(items) - len(todo)]
        lock = threading.Lock()

        def work(item: dict) -> None:
            a = analyzer.analyze_section(item["id"], item["text"], cues=taxonomy.find_cues(item["text"]))
            analyses[item["id"]] = a
            cache.put(item, a)
            with lock:
                fresh.add(item["id"])
                done[0] += 1
                if progress:
                    progress(done[0], len(items))

        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, analyzer.parallelism)) as pool:
            list(pool.map(work, todo))
        with contextlib.suppress(Exception):
            runtime_status = analyzer.runtime().status()
    wall = time.perf_counter() - t0

    report: dict[str, Any] = {
        "date": date, "app_version": __version__, "kind": "filet" if analyzer is None else "modele",
        "prompt_version": PROMPT_VERSION, "prompt_fingerprint": _prompt_fingerprint(),
        "taxonomy_version": taxonomy.TAXONOMY_VERSION, "analyzer": info,
        "runtime": {k: runtime_status.get(k) for k in ("threads", "parallel", "ctx", "low_memory", "self_test")},
        "machine": _machine(),
        "corpus_file": Path(corpus).name,
        "corpus_sha256": hashlib.sha256(Path(corpus).read_bytes()).hexdigest(),
        "run": {"passages": len(items), "from_cache": cached, "wall_s": round(wall, 1), "limit": limit},
        "notice": dict(NOTICE),
        **compute_metrics(items, analyses, fresh=fresh),
    }
    json_path, md_path = _out_paths(out, date, report["kind"])
    _write_reports(report, json_path, md_path)
    report["paths"] = {"json": str(json_path), "md": str(md_path)}
    if (report["kind"] == "modele" and limit is None and _is_default_corpus(corpus)
            and (publish_to is not None or not config.is_frozen())):
        try:
            report["paths"]["evaluation"] = str(write_published(report, publish_to))
        except NotPublishable as exc:  # p. ex. modèle en panne pendant la mesure / e.g. model broken during the run
            report["paths"]["evaluation_skipped"] = exc.code
    return report


def _write_reports(report: dict, json_path: Path, md_path: Path) -> None:
    json_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = json_path.with_name(json_path.name + ".tmp")
    tmp.write_text(json.dumps({k: v for k, v in report.items() if k != "paths"}, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    os.replace(tmp, json_path)
    tmp = md_path.with_name(md_path.name + ".tmp")
    tmp.write_text(to_markdown(report), encoding="utf-8")
    os.replace(tmp, md_path)


def _default_analyzer() -> RiskAnalyzer:
    from gardien import risk

    return risk.ANALYZER


def _machine() -> dict:
    try:
        from gardien.llm.runtime import hardware

        hw = hardware()
    except Exception:  # informations de machine facultatives / optional machine info
        hw = {}
    return {"os": sys.platform, "python": sys.version.split()[0], **hw}


def _out_paths(out: Path | None, date: str, kind: str) -> tuple[Path, Path]:
    suffix = "" if kind == "modele" else "-filet"
    if out is not None and Path(out).suffix.lower() == ".json":
        j = Path(out)
        return j, j.with_suffix(".md")
    d = Path(out) if out is not None else default_out_dir()
    return d / f"risk-{date}{suffix}.json", d / f"risk-{date}{suffix}.md"


# --- Rapport Markdown / Markdown report ---------------------------------------------------------------------------
def _pct(v: float | None) -> str:
    return "—" if v is None else f"{v * 100:.0f} %"


_SUBTITLE = "*Meaning-based second level — evaluation.*"
_NOTICE_START = "> Évaluation indicative"  # début de l'avertissement, toutes versions / notice start, every version


def preface_from_markdown(md: str) -> str | None:
    """Notes écrites à la main dans un rapport publié, entre le sous-titre et l'avertissement (méthode, brouillon…),
    pour qu'un nouveau rendu (`--render`) les garde / hand-written notes of a published report, between the subtitle
    and the notice, so that a re-render keeps them."""
    lines = md.splitlines()
    try:
        start = lines.index(_SUBTITLE) + 1
        end = next(i for i in range(start, len(lines)) if lines[i].startswith("## "))
    except (ValueError, StopIteration):
        return None
    blocks: list[list[str]] = [[]]
    for line in lines[start:end]:
        if line.strip():
            blocks[-1].append(line)
        elif blocks[-1]:
            blocks.append([])
    kept = ["\n".join(b) for b in blocks if b and not b[0].startswith(_NOTICE_START)]
    return "\n\n".join(kept) or None


def to_markdown(r: dict) -> str:
    systems = [s for s in SYSTEMS if s in r["overall"]]
    a = r.get("analyzer") or {}
    preface = r.get("preface")
    lines = [f"# Évaluation du second niveau — {r['date']}", "", _SUBTITLE, "",
             *([str(preface), ""] if isinstance(preface, str) and preface.strip() else []),
             f"> {r['notice']['fr']}", ">", f"> {r['notice']['en']}", "",
             "## Contexte / Setup", "",
             f"- Corpus{NNBSP}: `{r['corpus_file']}` ({r['corpus']['passages']} passages, {r['corpus']['positives']} "
             f"positifs, {r['corpus']['negatives']} négatifs), sha256 `{r['corpus_sha256'][:16]}…`",
             f"- Modèle / model{NNBSP}: {a.get('model') or 'aucun (filet lexical seul) / none (lexical net only)'}"
             + (f" (sha256 `{(a.get('model_sha256') or '')[:16]}…`)" if a.get("model_sha256") else ""),
             f"- Invite / prompt{NNBSP}: `{r['prompt_version']}` (empreinte `{r['prompt_fingerprint']}`), taxonomie "
             f"`{r['taxonomy_version']}`, moteur `{(a.get('fork_commit') or '')[:10]}`",
             f"- Application{NNBSP}: {r['app_version']}{NNBSP}; machine{NNBSP}: {r['machine'].get('physical_cores')} "
             f"cœurs physiques, {r['machine'].get('ram_total_mb')} Mo{NNBSP}; serveur{NNBSP}: "
             f"{r['runtime'].get('threads')} fils, {r['runtime'].get('parallel')} slots, contexte "
             f"{r['runtime'].get('ctx')}",
             f"- Exécution / run{NNBSP}: {r['run']['passages']} passages, {r['run']['from_cache']} repris du cache, "
             f"{r['run']['wall_s']} s", "",
             "## Détection par passage / passage-level detection", "",
             "| Système / system | Précision | Rappel / recall | F1 | Faux positifs sur négatifs | Ensemble exact |",
             "|---|---|---|---|---|---|"]
    for s in systems:
        p = r["overall"][s]["passage"]
        lines.append(f"| {SYSTEM_LABELS[s]} | {_pct(p['precision'])} | {_pct(p['recall'])} | {_pct(p['f1'])} | "
                     f"{_pct(p['fp_rate_negatives'])} | {_pct(p['exact_category_set'])} |")
    lines += ["", "## Par catégorie / per category", "",
              f"Précision / rappel / F1{NNBSP}; «{NNBSP}—{NNBSP}»{NNBSP}: non défini (aucune prédiction ou aucun "
              "positif).",
              "",
              "| Catégorie | Niveau | Positifs | " + " | ".join(SYSTEM_LABELS[s] for s in systems) + " |",
              "|---|---|---|" + "---|" * len(systems)]
    for code, c in r["per_category"].items():
        cells = [f"{_pct(c[s]['precision'])} / {_pct(c[s]['recall'])} / {_pct(c[s]['f1'])}" for s in systems]
        lines.append(f"| {code} | {c['level']} | {c['support']} | " + " | ".join(cells) + " |")
    lines += ["", "| Total | | | " + " | ".join(
        f"micro F1 {_pct(r['overall'][s]['micro']['f1'])}, macro F1 {_pct(r['overall'][s]['macro_f1'])}"
        for s in systems) + " |", ""]
    rec = {s: r["overall"][s]["recall_by_difficulty"] for s in systems}
    lines += ["## Rappel par difficulté / recall by difficulty", "",
              "| Difficulté | " + " | ".join(SYSTEM_LABELS[s] for s in systems) + " |", "|---|" + "---|" * len(systems)]
    for d in rec[systems[0]]:
        lines.append(f"| {d} | " + " | ".join(_pct(rec[s].get(d)) for s in systems) + " |")
    if "excerpts" in r:
        e, lat = r["excerpts"], r["latency_ms"]
        lines += ["", "## Extraits / excerpts", "",
                  f"- Signalements du modèle{NNBSP}: {e['model_findings']}{NNBSP}; extraits retrouvés dans le "
                  f"passage{NNBSP}: {e['verified']} ({_pct(e['verification_rate'])}) — méthodes {e['methods'] or {}}",
                  f"- Extraits vérifiés d’une catégorie juste qui chevauchent l’extrait de référence{NNBSP}: "
                  f"{_pct(e['overlap_with_gold_rate'])} (sur {e['true_category_with_verified_excerpt']})",
                  f"- Extraits réduits à une balise, écartés{NNBSP}: {e['dropped_tag_only']}",
                  "", "## Latence par passage / latency per passage", "",
                  f"- {lat['n']} appels au modèle pendant cette exécution"
                  + (f" ({lat['from_cache_excluded']} réponses reprises du cache, non comptées)"
                     if lat.get("from_cache_excluded") else "")
                  + f"{NNBSP}: moyenne {lat['mean']} ms, médiane {lat['median']} ms, p95 {lat['p95']} ms, "
                  f"max {lat['max']} ms",
                  f"- Débit médian{NNBSP}: lecture {lat['prompt_tokens_per_s']} jetons/s, écriture "
                  f"{lat['generated_tokens_per_s']} jetons/s{NNBSP}; part de l’invite reprise du cache{NNBSP}: "
                  f"{_pct(lat['prompt_cache_share'])}",
                  "", "## Échecs et niveaux / failures and levels", "",
                  f"- Analyses impossibles{NNBSP}: {r['failures'] or 'aucune / none'}",
                  f"- Niveaux{NNBSP}: positifs {r['levels']['positifs']}, négatifs {r['levels']['negatifs']}",
                  f"- Décisions recommandées{NNBSP}: positifs {r['recommended']['positifs']}, négatifs "
                  f"{r['recommended']['negatifs']}"]
    lines += ["", f"Le niveau est fixé par le code (taxonomie publique), jamais par le modèle{NNBSP}; un indice "
              f"lexical seul classe un passage en «{NNBSP}risque faible{NNBSP}», à vérifier, sans rien masquer. Le "
              "corpus sert à mesurer, pas à régler l’invite (voir `eval/README.md`).",
              "*The level is set by code (public taxonomy), never by the model; a lexical cue alone only marks a "
              "passage \"low risk\", to check, without masking anything. The corpus is for measuring, not for tuning "
              "the prompt.*", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    from gardien import netguard

    netguard.install()
    from gardien import console

    console.safe_streams()  # console non UTF-8 : jamais d'exception, espaces lisibles (C21) / never crash (C21)
    ap = argparse.ArgumentParser(prog="gardien eval", description="Évaluation du second niveau / second-level eval")
    ap.add_argument("--corpus", type=Path, default=default_corpus())
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--date", default=None, help=f"AAAA-MM-JJ (défaut{NNBSP}: aujourd’hui / default: today)")
    ap.add_argument("--no-cache", action="store_true")
    ap.add_argument("--net-only", action="store_true", help="filet lexical seul, sans modèle / lexical net only")
    ap.add_argument("--render", type=Path, default=None,
                    help="réécrit le .md d’un rapport .json existant, avec l’avertissement actuel (sans toucher aux "
                         f"chiffres{NNBSP}; les notes écrites à la main avant l’avertissement sont gardées) / "
                         "re-render the .md of an existing .json report with the current notice (figures unchanged; "
                         "hand-written notes before the notice are kept)")
    ap.add_argument("--publish", type=Path, default=None,
                    help="écrit src/gardien/evaluation.json depuis un rapport .json complet du corpus par défaut / "
                         "write src/gardien/evaluation.json from a complete default-corpus .json report")
    args = ap.parse_args(argv)
    if args.render is not None:
        report = json.loads(args.render.read_text(encoding="utf-8"))
        md_path = args.render.with_suffix(".md")
        if "preface" not in report and md_path.is_file():  # notes écrites à la main gardées / hand-written notes kept
            preface = preface_from_markdown(md_path.read_text(encoding="utf-8"))
            if preface:
                report["preface"] = preface
        report["notice"] = dict(NOTICE)  # correction de l'avertissement seulement / notice correction only
        _write_reports(report, args.render, md_path)
        print(md_path)
        return 0
    if args.publish is not None:
        try:
            print(write_published(json.loads(args.publish.read_text(encoding="utf-8"))))
        except (OSError, ValueError) as exc:
            print(f"Mesure non publiée / not published: {exc}", file=sys.stderr)
            return 2
        return 0
    if not args.net_only:
        from gardien import risk

        if not risk.ANALYZER.available():
            print(f"Modèle ou moteur local absent{NNBSP}: relancez avec --net-only pour le filet lexical seul. / "
                  "Model or local engine missing: rerun with --net-only for the lexical net alone.", file=sys.stderr)
            return 2

    def show(done: int, total: int) -> None:
        if done == total or done % 10 == 0:
            print(f"{done}/{total}", file=sys.stderr, flush=True)

    report = run(args.corpus, limit=args.limit, out=args.out, date=args.date, use_cache=not args.no_cache,
                 net_only=args.net_only, progress=show)
    for s, o in report["overall"].items():
        p = o["passage"]
        print(f"{s:8s} passage P={_pct(p['precision'])} R={_pct(p['recall'])} F1={_pct(p['f1'])} "
              f"FP neg={_pct(p['fp_rate_negatives'])} | micro F1={_pct(o['micro']['f1'])} "
              f"macro F1={_pct(o['macro_f1'])}")
    if "latency_ms" in report:
        lat = report["latency_ms"]
        print(f"latence / latency: mean {lat['mean']} ms, median {lat['median']} ms, p95 {lat['p95']} ms; "
              f"excerpts verified {_pct(report['excerpts']['verification_rate'])}; failures {report['failures']}")
    print(report["paths"]["md"])
    return 0


if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
