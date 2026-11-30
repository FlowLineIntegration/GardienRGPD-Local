// Registre (UX-12, F2) : chaque ligne qu'écrit le serveur se lit sans clé ni valeur interne, dans les deux langues.
// Log: every row the backend writes reads without an internal key or value, in both languages.
// Les formes viennent des appels journal(...) de src/gardien (pipeline.py, mcp_server.py, server/app.py), relus ici
// pour que l'interface suive le serveur. / Shapes come from the backend's journal(...) calls, re-read here.

import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { fr } from "../src/i18n/fr.ts";
import { en } from "../src/i18n/en.ts";
import { journalActionKey, journalDetails, type Formatters } from "../src/lib/journal.ts";

const here = dirname(fileURLToPath(import.meta.url));
const backend = join(here, "..", "..", "src", "gardien");
const fmt: Formatters = { number: (n) => String(n), duration: (ms) => `${ms} ms`, bytes: (n) => `${n} o`, kind: (k) => `<${k}>` };
const MODEL = "Olala-v1.0-mini-7A1B-q5_k_m.gguf";
/** Espace insécable entre un niveau et son nombre (journal.ts, counts) / no-break space between a level and its count. */
const NBSP = String.fromCodePoint(0xa0);

/** Intitulés attendus / expected labels. */
const LABEL = {
  error: { key: "analyze_error", fr: "Analyse en échec", en: "Analysis failed" },
  failedKept: {
    key: "analyze_failed_kept",
    fr: "Analyse en échec (résultats déjà obtenus gardés)",
    en: "Analysis failed (results already obtained kept)",
  },
  rerunFailed: {
    key: "analyze_rerun_failed",
    fr: "Nouvelle analyse sans résultat (résultats précédents gardés)",
    en: "New analysis without result (previous results kept)",
  },
};
const UNAVAILABLE = { fr: ["raison", "IA locale indisponible"], en: ["reason", "local AI unavailable"] };
const IMPOSSIBLE = { fr: ["raison", "analyse impossible"], en: ["reason", "analysis failed"] };
const kept = (n: number) => ({ fr: ["résultats gardés", String(n)], en: ["results kept", String(n)] });

/** Lectures qui n'ont pas eu lieu ou ont échoué en entier. Contrat C17 b : Pipeline._analysis_failed journalise
 *  {state, code, kept}, kept = passages du document dont un résultat valide est gardé ; kept > 0 → « en échec (résultats
 *  déjà obtenus gardés) », kept 0 → « en échec ». Une ligne plus ancienne, sans kept, se lit à son état : done ou
 *  partial (anciens résultats gardés) → « en échec (résultats déjà obtenus gardés) », none ou error → « en échec ».
 *  Jamais « Analyse terminée » ; « résultats gardés : 0 » n'est pas dit, la clé kept jamais brute.
 *  Runs that did not happen or failed whole (C17 b {state, code, kept}; older rows without kept read from the state).
 *  Never "Analysis finished"; "results kept: 0" is not told, the kept key never raw. */
const FAILED_RUNS: {
  details: Record<string, unknown>;
  label: { key: string; fr: string; en: string };
  shown: { fr: string[][]; en: string[][] };
}[] = [
  // C17 b : formes d'aujourd'hui / today's shapes.
  { details: { state: "none", code: "analyzer_unavailable", kept: 0 }, label: LABEL.error, shown: { fr: [UNAVAILABLE.fr], en: [UNAVAILABLE.en] } },
  { details: { state: "done", code: "analyzer_unavailable", kept: 4 }, label: LABEL.failedKept, shown: { fr: [UNAVAILABLE.fr, kept(4).fr], en: [UNAVAILABLE.en, kept(4).en] } },
  { details: { state: "partial", code: "analyzer_unavailable", kept: 2 }, label: LABEL.failedKept, shown: { fr: [UNAVAILABLE.fr, kept(2).fr], en: [UNAVAILABLE.en, kept(2).en] } },
  { details: { state: "error", code: "analysis_failed", kept: 0 }, label: LABEL.error, shown: { fr: [IMPOSSIBLE.fr], en: [IMPOSSIBLE.en] } },
  { details: { state: "done", code: "analysis_failed", kept: 3 }, label: LABEL.failedKept, shown: { fr: [IMPOSSIBLE.fr, kept(3).fr], en: [IMPOSSIBLE.en, kept(3).en] } },
  { details: { state: "partial", code: "analysis_failed", kept: 1 }, label: LABEL.failedKept, shown: { fr: [IMPOSSIBLE.fr, kept(1).fr], en: [IMPOSSIBLE.en, kept(1).en] } },
  // kept décide, pas l'état / kept decides, not the state.
  { details: { state: "done", code: "analyzer_unavailable", kept: 0 }, label: LABEL.error, shown: { fr: [UNAVAILABLE.fr], en: [UNAVAILABLE.en] } },
  { details: { state: "error", code: "analysis_failed", kept: 2 }, label: LABEL.failedKept, shown: { fr: [IMPOSSIBLE.fr, kept(2).fr], en: [IMPOSSIBLE.en, kept(2).en] } },
  // Lignes plus anciennes, sans kept (sonde probe_unavailable.py) / older rows without kept.
  { details: { state: "none", code: "analyzer_unavailable" }, label: LABEL.error, shown: { fr: [UNAVAILABLE.fr], en: [UNAVAILABLE.en] } },
  { details: { state: "done", code: "analyzer_unavailable" }, label: LABEL.failedKept, shown: { fr: [UNAVAILABLE.fr], en: [UNAVAILABLE.en] } },
  { details: { state: "partial", code: "analyzer_unavailable" }, label: LABEL.failedKept, shown: { fr: [UNAVAILABLE.fr], en: [UNAVAILABLE.en] } },
  { details: { state: "error", code: "analyzer_unavailable" }, label: LABEL.error, shown: { fr: [UNAVAILABLE.fr], en: [UNAVAILABLE.en] } },
  { details: { state: "error", code: "analysis_failed" }, label: LABEL.error, shown: { fr: [IMPOSSIBLE.fr], en: [IMPOSSIBLE.en] } },
  { details: { state: "done", code: "analysis_failed" }, label: LABEL.failedKept, shown: { fr: [IMPOSSIBLE.fr], en: [IMPOSSIBLE.en] } },
  { details: { state: "partial", code: "analysis_failed" }, label: LABEL.failedKept, shown: { fr: [IMPOSSIBLE.fr], en: [IMPOSSIBLE.en] } },
];

/** Fins d'analyse (Pipeline._run_analysis). C17 a : code « rerun_failed » exactement pour une nouvelle analyse dont
 *  chaque passage tenté a échoué, résultats valides plus anciens gardés, quel que soit l'état ; sinon pas de code.
 *  C17 c : reprise au lancement {state, interrupted: true}. / End-of-run rows (C17 a, C17 c). */
/** Ligne de fin d'analyse, clés dans l'ordre de pipeline.py (code en dernier, **outcome) / end-of-run row, backend order. */
function endRun(
  state: string,
  o: { failures: number; total?: number; levels?: Record<string, number>; cancelled?: boolean; interrupted?: boolean; code?: string },
): Record<string, unknown> {
  const row: Record<string, unknown> = {
    state,
    sections: 3,
    total: o.total ?? 3,
    failures: o.failures,
    levels: o.levels ?? {},
    cancelled: o.cancelled ?? false,
    interrupted: o.interrupted ?? false,
    duration_ms: 900,
  };
  if (o.code) row.code = o.code;
  return row;
}
const END_RUNS: { details: Record<string, unknown>; key: string; shown: { fr: string[][]; en: string[][] } }[] = [
  {
    details: endRun("done", { failures: 3, code: "rerun_failed" }),
    key: "analyze_rerun_failed",
    shown: {
      fr: [["passages", "3"], ["sur", "3"], ["en échec", "3"], ["durée", "900 ms"]],
      en: [["passages", "3"], ["out of", "3"], ["failed", "3"], ["duration", "900 ms"]],
    },
  },
  // Quel que soit l'état final (d'autres passages, non tentés, sans résultat) / whatever the final state.
  {
    details: endRun("partial", { total: 5, failures: 3, code: "rerun_failed" }),
    key: "analyze_rerun_failed",
    shown: {
      fr: [["passages", "3"], ["sur", "5"], ["en échec", "3"], ["durée", "900 ms"]],
      en: [["passages", "3"], ["out of", "5"], ["failed", "3"], ["duration", "900 ms"]],
    },
  },
  // Ligne plus ancienne, sans code : reconnue à ses nombres / older row without code: told by its counts.
  {
    details: endRun("done", { failures: 3 }),
    key: "analyze_rerun_failed",
    shown: {
      fr: [["passages", "3"], ["sur", "3"], ["en échec", "3"], ["durée", "900 ms"]],
      en: [["passages", "3"], ["out of", "3"], ["failed", "3"], ["duration", "900 ms"]],
    },
  },
  // Sans code : terminée, incomplète ou en échec, comme avant / no code: as before.
  { details: endRun("done", { failures: 1, levels: { aucun: 2 } }), key: "analyze_done", shown: { fr: [["passages", "3"], ["sur", "3"], ["en échec", "1"], ["niveaux", `Aucun risque repéré${NBSP}2`], ["durée", "900 ms"]], en: [["passages", "3"], ["out of", "3"], ["failed", "1"], ["levels", `No risk found${NBSP}2`], ["duration", "900 ms"]] } },
  { details: endRun("partial", { failures: 2, levels: { faible: 1 } }), key: "analyze_partial", shown: { fr: [["passages", "3"], ["sur", "3"], ["en échec", "2"], ["niveaux", `Risque faible${NBSP}1`], ["durée", "900 ms"]], en: [["passages", "3"], ["out of", "3"], ["failed", "2"], ["levels", `Low risk${NBSP}1`], ["duration", "900 ms"]] } },
  { details: endRun("error", { failures: 3 }), key: "analyze_error", shown: { fr: [["passages", "3"], ["sur", "3"], ["en échec", "3"], ["durée", "900 ms"]], en: [["passages", "3"], ["out of", "3"], ["failed", "3"], ["duration", "900 ms"]] } },
  // Arrêtée ou interrompue : l'intitulé le dit, la raison « nouvelle analyse sans résultat » reste dite.
  // Stopped or interrupted: the label says so, the "new analysis without result" reason is still told.
  {
    details: endRun("done", { total: 5, failures: 3, cancelled: true, code: "rerun_failed" }),
    key: "analyze_cancel",
    shown: {
      fr: [["passages", "3"], ["sur", "5"], ["en échec", "3"], ["durée", "900 ms"], ["raison", "nouvelle analyse sans résultat"]],
      en: [["passages", "3"], ["out of", "5"], ["failed", "3"], ["duration", "900 ms"], ["reason", "new analysis without result"]],
    },
  },
  {
    details: endRun("done", { total: 5, failures: 3, interrupted: true, code: "rerun_failed" }),
    key: "analyze_interrupted",
    shown: {
      fr: [["passages", "3"], ["sur", "5"], ["en échec", "3"], ["durée", "900 ms"], ["raison", "nouvelle analyse sans résultat"]],
      en: [["passages", "3"], ["out of", "5"], ["failed", "3"], ["duration", "900 ms"], ["reason", "new analysis without result"]],
    },
  },
  // C17 c : reprise au lancement suivant / recovery at the next start.
  { details: { state: "partial", interrupted: true }, key: "analyze_interrupted", shown: { fr: [], en: [] } },
  { details: { state: "none", interrupted: true }, key: "analyze_interrupted", shown: { fr: [], en: [] } },
];

/** Lignes exactes qu'écrit le serveur aujourd'hui (contrats C1, C2, C2b, C8 compris) / exact rows the backend writes. */
const ROWS: { action: string; details: Record<string, unknown> }[] = [
  { action: "import", details: { kind: "docx", size_bytes: 86_402 } },
  { action: "anonymize", details: { kind: "pdf", identifiers: 9, entities: { PERSONNE: 3 }, sections: 6, mode: "essentiel", tabular: false, original_kept: false, duration_ms: 812 } },
  { action: "import_error", details: { code: "unsupported_format" } },
  { action: "import_error", details: { code: "encrypted_document" } },
  { action: "analyze_start", details: { sections: 5, model: MODEL, prompt_version: "risque-1.1" } },
  { action: "analyze_done", details: { state: "done", sections: 5, total: 5, failures: 0, levels: { eleve: 1, aucun: 4 }, cancelled: false, interrupted: false, duration_ms: 1000 } },
  { action: "analyze_done", details: { state: "partial", sections: 2, total: 5, failures: 1, levels: { faible: 1 }, cancelled: true, interrupted: false, duration_ms: 500 } },
  { action: "analyze_done", details: { state: "partial", interrupted: true } },
  // Forme réelle (sonde probe_unavailable.py) : IA locale retirée pendant que le document attendait son tour.
  // Real shape (probe): local AI removed while the document waited in the queue. Other failed runs at the end.
  { action: "analyze_done", details: FAILED_RUNS[0].details },
  { action: "analyze_done", details: { state: "error", code: "analysis_failed", kept: 0 } },
  { action: "analyze_done", details: { state: "done", sections: 3, total: 3, failures: 3, levels: {}, cancelled: false, interrupted: false, duration_ms: 900 } },
  { action: "analyze_done", details: { state: "done", code: "rerun_failed" } },
  { action: "analyze_cancel", details: { remote: true } },
  { action: "analyze_cancel", details: { queued: true } },
  { action: "decision", details: { section: "s0004", decision: "keep", has_note: true } },
  { action: "decision", details: { mode: "recommendations", applied: { mask_excerpts: 2 } } },
  { action: "decision", details: { mode: "high_only", applied: { mask_section: 2 } } },
  { action: "decision_reopened", details: { section: "s0004", decision: "keep", level_before: "faible", level: "eleve" } },
  { action: "decision_extended", details: { section: "s0002", level_before: "moyen", level: "eleve", added: 2 } },
  { action: "export", details: { format: "html", final: true } },
  { action: "export", details: { format: "json", final: false } },
  { action: "delete", details: {} },
  { action: "purge_all", details: { count: 3 } },
  { action: "retention_purge", details: { count: 2 } },
  { action: "settings", details: { keys: ["keep_original", "retention_days"] } },
  { action: "original_view", details: {} },
  { action: "model_download", details: { key: "olala-mini-q5", state: "started" } },
  { action: "model_import", details: { key: "olala-mini-q8" } },
  { action: "claude_connect", details: { configs: 1 } },
  { action: "claude_disconnect", details: {} },
  { action: "mcp_anonymize_file", details: { ok: false, code: "unsupported_format" } },
  { action: "mcp_anonymize_file", details: { ok: true, status: "ready" } },
  { action: "mcp_get_anonymized", details: { page: 1, version: "auto", ok: false } },
  { action: "mcp_get_anonymized", details: { page: 2, version: "final" } },
  { action: "mcp_anonymize_text", details: { ok: true, identifiers: 4, chars: 120 } },
  { action: "mcp_assess_gdpr_risk", details: { state: "partial", level: "moyen", flagged: 2, started: false } },
  { action: "mcp_mask_sensitive", details: { policy: "high_only", applied: { mask_excerpts: 1 } } },
  { action: "mcp_list_documents", details: { count: 4 } },
  { action: "mcp_guardian_status", details: {} },
  // Issue de la construction différée du fichier dans son format (pipeline._journal_file) / deferred build outcome.
  { action: "file_build", details: { family: "word", ext: "docx", file: "ready", duration_ms: 1530 } },
  { action: "file_build", details: { family: "sheet", ext: "xlsx", file: "unavailable", file_code: "file_residual", duration_ms: 6729 } },
  { action: "file_build", details: { family: "delimited", ext: "csv", file: "unavailable", file_code: "file_interrupted" } },
  ...FAILED_RUNS.slice(1).map((r) => ({ action: "analyze_done", details: r.details })),
  ...END_RUNS.map((r) => ({ action: "analyze_done", details: r.details })),
];

/** Valeurs internes qui ne doivent jamais s'afficher telles quelles / internal values never shown raw.
 *  Le français partage « faible », « moyen », « aucun »… : seuls les codes sans homonyme y sont cherchés. */
const RAW = {
  fr: /\b(done|partial|error|running|queued|none|started|keep|mask_excerpts|mask_section|eleve|auto|final|protected|recommended|recommendations|high_only|unsupported_format|encrypted_document|analyzer_unavailable|analysis_failed|rerun_failed|interrupted|true|false|ready|essentiel|level_before|keep_original|retention_days)\b/,
  en: /\b(eleve|moyen|faible|aucun|mask_excerpts|mask_section|keep_original|retention_days|unsupported_format|encrypted_document|analyzer_unavailable|analysis_failed|rerun_failed|high_only|level_before|true|false|auto)\b/,
};

test("F2 : chaque ligne du serveur a un intitulé, et des détails sans clé ni valeur interne", () => {
  for (const t of [fr, en]) {
    const labels = new Set(Object.values(t.journal.details));
    for (const row of ROWS) {
      const key = journalActionKey(row);
      assert.ok(t.journal.actions[key], `${t.lang}: pas d'intitulé pour ${row.action} → ${key}`);
      for (const d of journalDetails(row, t, fmt)) {
        assert.ok(labels.has(d.label), `${t.lang}: ${row.action}: intitulé brut « ${d.label} »`);
        assert.ok(!RAW[t.lang as "fr" | "en"].test(d.value), `${t.lang}: ${row.action}: valeur brute « ${d.value} » (${d.key})`);
      }
    }
  }
});

test("F2 : une analyse ordinaire ne dit pas « interrompue : non » ; une analyse interrompue le dit dans l'intitulé", () => {
  const ok = journalDetails(ROWS[5], fr, fmt);
  assert.ok(!ok.some((d) => d.key === "interrupted" || d.key === "cancelled" || d.key === "state"), JSON.stringify(ok));
  assert.equal(journalActionKey(ROWS[7]), "analyze_interrupted");
  assert.equal(fr.journal.actions.analyze_interrupted, "Analyse interrompue (application fermée)");
  assert.deepEqual(journalDetails(ROWS[7], fr, fmt), []);
});

test("F2 / C8 : une nouvelle analyse sans résultat n'est jamais « terminée »", () => {
  assert.equal(journalActionKey(ROWS[10]), "analyze_rerun_failed");
  assert.equal(journalActionKey(ROWS[11]), "analyze_rerun_failed");
  assert.ok(!journalDetails(ROWS[11], fr, fmt).some((d) => d.key === "code"), "l'intitulé le dit déjà");
  // Quelques passages en échec seulement : terminée, avec le nombre d'échecs / only some failed: done, with the count.
  assert.equal(journalActionKey({ action: "analyze_done", details: { state: "done", sections: 3, total: 3, failures: 1 } }), "analyze_done");
  assert.equal(journalActionKey(ROWS[5]), "analyze_done");
});

/** Intitulé et détails montrés [intitulé, valeur] d'une ligne, en fr puis en en / label and shown details of a row. */
function shownRow(details: Record<string, unknown>) {
  const row = { action: "analyze_done", details };
  const key = journalActionKey(row);
  return {
    key,
    fr: { label: fr.journal.actions[key], details: journalDetails(row, fr, fmt).map((d) => [d.label, d.value]) },
    en: { label: en.journal.actions[key], details: journalDetails(row, en, fmt).map((d) => [d.label, d.value]) },
  };
}

test("C17 b : lecture en échec, {state, code, kept} et lignes plus anciennes sans kept, en fr et en en", () => {
  for (const run of FAILED_RUNS) {
    const shape = JSON.stringify(run.details);
    const got = shownRow(run.details);
    assert.equal(got.key, run.label.key, shape);
    assert.equal(got.fr.label, run.label.fr, `fr: ${shape}`);
    assert.equal(got.en.label, run.label.en, `en: ${shape}`);
    assert.notEqual(got.fr.label, fr.journal.actions.analyze_done, `fr: ${shape}`);
    assert.notEqual(got.en.label, en.journal.actions.analyze_done, `en: ${shape}`);
    // La raison reste dite (l'intitulé ne la donne pas) ; l'état ne s'affiche jamais brut ; kept par son intitulé.
    // The reason is still told; the state never shows raw; kept by its plain label.
    assert.deepEqual(got.fr.details, run.shown.fr, `fr: ${shape}`);
    assert.deepEqual(got.en.details, run.shown.en, `en: ${shape}`);
  }
  assert.equal(fr.journal.actions.analyze_failed_kept, "Analyse en échec (résultats déjà obtenus gardés)");
  assert.equal(en.journal.actions.analyze_failed_kept, "Analysis failed (results already obtained kept)");
  // Toute autre raison dit aussi l'échec ; « interrupted » et « rerun_failed » gardent leur intitulé propre.
  // Any other reason also means failure; "interrupted" and "rerun_failed" keep their own label.
  assert.equal(journalActionKey({ action: "analyze_done", details: { state: "none", code: "busy" } }), "analyze_error");
  assert.equal(journalActionKey({ action: "analyze_done", details: { state: "done", code: "busy" } }), "analyze_failed_kept");
  assert.equal(journalActionKey({ action: "analyze_done", details: { state: "none", code: "busy", kept: 5 } }), "analyze_failed_kept");
  assert.equal(journalActionKey({ action: "analyze_done", details: { state: "partial", code: "interrupted" } }), "analyze_interrupted");
  assert.equal(journalActionKey({ action: "analyze_done", details: { state: "done", code: "rerun_failed" } }), "analyze_rerun_failed");
  assert.ok(!journalDetails({ action: "analyze_done", details: { state: "done", code: "rerun_failed" } }, fr, fmt).length, "l'intitulé le dit déjà");
  // Une analyse menée jusqu'au bout, sans code, reste « terminée » / a run carried through, with no code, stays "finished".
  assert.equal(journalActionKey(ROWS[5]), "analyze_done");
});

test("C17 a / c : fins d'analyse, code « rerun_failed » quel que soit l'état, reprise au lancement, en fr et en en", () => {
  for (const run of END_RUNS) {
    const shape = JSON.stringify(run.details);
    const got = shownRow(run.details);
    assert.equal(got.key, run.key, shape);
    assert.ok(got.fr.label && got.en.label, shape);
    assert.deepEqual(got.fr.details, run.shown.fr, `fr: ${shape}`);
    assert.deepEqual(got.en.details, run.shown.en, `en: ${shape}`);
  }
  // Une nouvelle analyse sans résultat n'est jamais « terminée », dans aucun état / never "finished", in any state.
  for (const state of ["done", "partial", "error", "none"]) {
    const got = shownRow(endRun(state, { failures: 3, code: "rerun_failed" }));
    assert.equal(got.key, "analyze_rerun_failed", state);
    assert.equal(got.fr.label, LABEL.rerunFailed.fr, state);
    assert.equal(got.en.label, LABEL.rerunFailed.en, state);
  }
});

test("C17 : la clé kept ne s'affiche jamais brute, et « résultats gardés : 0 » n'est pas dit", () => {
  for (const t of [fr, en]) {
    for (const n of [0, 1, 7]) {
      for (const state of ["none", "done", "partial", "error"]) {
        const details = journalDetails({ action: "analyze_done", details: { state, code: "analyzer_unavailable", kept: n } }, t, fmt);
        const shown = details.filter((d) => d.key === "kept");
        if (n === 0) assert.deepEqual(shown, [], `${t.lang}: ${state}/${n}`);
        else assert.deepEqual(shown, [{ key: "kept", label: t.journal.details.kept, value: String(n) }], `${t.lang}: ${state}/${n}`);
        assert.ok(!details.some((d) => d.label === "kept"), `${t.lang}: intitulé brut « kept »`);
      }
    }
  }
  assert.equal(fr.journal.details.kept, "résultats gardés");
  assert.equal(en.journal.details.kept, "results kept");
});

test("F1 / C17 : chaque raison passée à _analysis_failed (pipeline.py) se lit en échec, quel que soit l'état", () => {
  const src = readFileSync(join(backend, "pipeline.py"), "utf8");
  const codes = [...src.matchAll(/_analysis_failed\(\s*job,\s*\{\s*"code":\s*"([a-z_]+)"/g)].map((m) => m[1]);
  assert.ok(codes.includes("analyzer_unavailable") && codes.includes("analysis_failed"), codes.join(", "));
  // La ligne du registre porte l'état, la raison et kept (C17 b) / the row carries the state, the reason and kept.
  const failed = src.slice(src.indexOf("def _analysis_failed("), src.indexOf("def _analyze_one("));
  assert.ok(/journal\("analyze_done",[^)]*state=state,\s*code=[\s\S]*?,\s*kept=\w+\)/.test(failed), "forme {state, code, kept} relue dans _analysis_failed");
  // La fin d'analyse porte code « rerun_failed » seulement pour C8 (C17 a) / the end-of-run code only for C8.
  const run = src.slice(src.indexOf("def _run_analysis("));
  assert.ok(/\{"code": "rerun_failed"\} if rerun_failed else \{\}/.test(run), "code « rerun_failed » relu dans _run_analysis");
  for (const code of codes) {
    for (const state of ["none", "done", "partial", "error"]) {
      for (const details of [{ state, code }, { state, code, kept: 0 }, { state, code, kept: 3 }]) {
        const key = journalActionKey({ action: "analyze_done", details });
        assert.ok(key === "analyze_error" || key === "analyze_failed_kept", `${JSON.stringify(details)} → ${key}`);
      }
    }
  }
});

test("F2 : codes d'erreur traduits ; « remote » dit que l'analyse tournait ailleurs", () => {
  assert.deepEqual(journalDetails(ROWS[2], fr, fmt), [{ key: "code", label: "raison", value: "format de fichier non pris en charge" }]);
  assert.deepEqual(journalDetails(ROWS[8], en, fmt), [{ key: "code", label: "reason", value: "local AI unavailable" }]);
  assert.equal(journalActionKey(ROWS[12]), "analyze_cancel_remote");
  assert.ok(/Claude ou en ligne de commande/.test(fr.journal.actions.analyze_cancel_remote));
  assert.deepEqual(journalDetails(ROWS[12], fr, fmt), []);
  assert.equal(journalActionKey(ROWS[13]), "analyze_cancel_queued");
});

test("F2 / C2 / C2b : décision rouverte et masquage étendu, niveaux par leurs intitulés", () => {
  const reopened = journalDetails(ROWS[17], fr, fmt);
  assert.deepEqual(
    reopened.map((d) => [d.label, d.value]),
    [
      ["passage", "4"],
      ["décision d’avant", "Gardé tel quel"],
      ["niveau avant", "Risque faible"],
      ["niveau après", "Risque élevé"],
    ],
  );
  assert.equal(fr.journal.actions.decision_extended, "Masquage étendu par l’IA locale");
  assert.deepEqual(
    journalDetails(ROWS[18], en, fmt).map((d) => [d.label, d.value]),
    [
      ["passage", "2"],
      ["level before", "Medium risk"],
      ["level after", "High risk"],
      ["excerpts added", "2"],
    ],
  );
});

test("F2 : Claude, versions et formats lisibles ; « réussi : oui » n'est pas répété", () => {
  assert.deepEqual(
    journalDetails(ROWS[32], fr, fmt).map((d) => [d.label, d.value]),
    [
      ["page", "1"],
      ["version", "par défaut"],
      ["réussi", "non"],
    ],
  );
  assert.ok(!journalDetails(ROWS[34], fr, fmt).some((d) => d.key === "ok"));
  assert.equal(journalDetails(ROWS[19], fr, fmt).find((d) => d.key === "format")?.value, "Rapport RGPD (.html)");
  assert.equal(journalDetails(ROWS[0], fr, fmt).find((d) => d.key === "kind")?.value, "<docx>");
  assert.ok(!journalDetails(ROWS[35], fr, fmt).some((d) => d.key === "started"), "« analyse lancée : non » n'est pas dit");
});

/* --- Relecture des sources du serveur / reading the backend sources ------------------------------------------ */

function pyFiles(dir: string, out: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) {
      if (name !== "__pycache__" && name !== "web") pyFiles(p, out);
    } else if (name.endsWith(".py")) out.push(p);
  }
  return out;
}

/** Texte des arguments d'un appel, parenthèses équilibrées, chaînes sautées / call arguments, balanced parentheses. */
function callArgs(src: string, open: number): string {
  let depth = 0;
  let quote: string | null = null;
  for (let i = open; i < src.length; i++) {
    const c = src[i];
    if (quote) {
      if (c === "\\") i++;
      else if (c === quote) quote = null;
      continue;
    }
    if (c === '"' || c === "'") quote = c;
    else if (c === "(") depth++;
    else if (c === ")" && --depth === 0) return src.slice(open + 1, i);
  }
  return src.slice(open + 1);
}

interface Call {
  file: string;
  action: string;
  keys: string[];
}

function journalCalls(): Call[] {
  const calls: Call[] = [];
  const re = /(?<!def )\b(self\.journal|(?:\w+\.)*library\.journal|journal)\(\s*"([a-z_]+)"/g;
  for (const file of pyFiles(backend)) {
    const src = readFileSync(file, "utf8");
    for (const m of src.matchAll(re)) {
      const mcpWrapper = file.endsWith("mcp_server.py") && m[1] === "self.journal";
      const args = callArgs(src, m.index! + m[0].indexOf("("));
      const keys = [...args.matchAll(/(?:^|[,(\s])([a-z_]+)=(?!=)/g)].map((k) => k[1]).filter((k) => k !== "doc_id" && k !== "source");
      calls.push({ file, action: mcpWrapper ? `mcp_${m[2]}` : m[2], keys });
    }
  }
  return calls;
}

test("F2 : toute action et toute clé que le serveur journalise ont leur intitulé (lu dans src/gardien)", () => {
  const calls = journalCalls();
  assert.ok(calls.length >= 25, `appels trouvés : ${calls.length}`);
  for (const must of ["analyze_done", "decision_reopened", "import_error", "mcp_get_anonymized", "settings"])
    assert.ok(calls.some((c) => c.action === must), `appel ${must} introuvable : l'analyse des sources est à revoir`);
  for (const t of [fr, en]) {
    for (const c of calls) {
      assert.ok(t.journal.actions[c.action], `${t.lang}: action sans intitulé ${c.action} (${c.file})`);
      for (const k of c.keys) assert.ok(t.journal.details[k], `${t.lang}: clé sans intitulé ${k} (${c.action}, ${c.file})`);
    }
  }
});

/** Refus du fichier dans son format (contrat §2.8) / same-format refusals. */
const SAMEFMT_CODES = [
  "file_not_supported",
  "file_disabled",
  "older_document",
  "file_engine_version",
  "file_unreadable",
  "file_kind_mismatch",
  "file_positions",
  "file_unchecked_text",
  "file_incomplete_read",
  "file_residual",
  "file_structure",
  "file_too_large",
  "file_timeout",
  "file_sandbox",
  "file_internal",
];
/** Erreurs d'un export (contrat §2.8 et §3, addendum A1) / export errors. */
const EXPORT_CODES = ["file_unavailable", "file_final_failed", "final_changed", "docx_export_failed", "pdf_export_failed", "export_write_failed"];

test("F2 : tout code d'erreur que le serveur peut journaliser est traduit", () => {
  const codes = new Set<string>([
    // Codes de gdprguardian.documents (DocumentError et ses sous-classes) / gdprguardian document error codes.
    "document_error",
    "unsupported_format",
    "document_too_large",
    "encrypted_document",
    "malicious_document",
    "conversion_timeout",
    // Contrat C8 / contract C8.
    "rerun_failed",
    "busy",
    // Export dans le format du document : refus (§2.8, samefmt/errors.py), erreurs d'export (pipeline.py), et ajout
    // lu par son contenu (addendum A2, engine.py) ; dits même si un groupe ne les a pas encore livrés.
    // Same-format export refusals, export errors and content-read import codes; required even before delivery.
    ...SAMEFMT_CODES,
    ...EXPORT_CODES,
    "xml_spreadsheet",
    "legacy_office",
    // Création différée après « ready » (contrat « preparing ») / build deferred after "ready".
    "file_preparing",
    "file_interrupted",
  ]);
  const patterns = [
    /EngineError\(\s*"([a-z_]+)"/g,
    /PipelineError\(\s*"([a-z_]+)"/g,
    /SamefmtError\(\s*"([a-z_]+)"/g,
    /\{\s*"code":\s*"([a-z_]+)"/g,
  ];
  const files = ["pipeline.py", "engine.py", join("samefmt", "errors.py")].filter((name) => existsSync(join(backend, name)));
  for (const name of files) {
    const src = readFileSync(join(backend, name), "utf8");
    for (const re of patterns) for (const m of src.matchAll(re)) codes.add(m[1]);
  }
  assert.ok(codes.has("analyzer_unavailable") && codes.has("sections_failed"), [...codes].join(", "));
  for (const t of [fr, en]) for (const code of codes) assert.ok(t.journal.codes[code], `${t.lang}: code sans traduction ${code}`);
});

test("même format : chaque refus du serveur (samefmt/errors.py) est un code traduit du registre", (t) => {
  const path = join(backend, "samefmt", "errors.py");
  if (!existsSync(path)) {
    t.skip("samefmt/errors.py absent / not delivered yet");
    return;
  }
  const served = [...readFileSync(path, "utf8").matchAll(/SamefmtError\(\s*"([a-z_]+)"/g)].map((m) => m[1]);
  // Les codes du contrat sont tous définis par le serveur, et aucun autre n'est inconnu de l'interface.
  // The contract's codes are all defined by the server, and no other one is unknown to the UI.
  for (const code of SAMEFMT_CODES) assert.ok(served.includes(code), `code du contrat absent du serveur : ${code}`);
  for (const lang of [fr, en]) for (const code of served) assert.ok(lang.journal.codes[code], `${lang.lang}: ${code}`);
});

test("même format : ajout {file, file_code} et export {format: file, ext} se lisent sans clé ni code bruts", () => {
  const ready = { action: "anonymize", details: { kind: "docx", identifiers: 4, file: "ready", file_code: null } };
  assert.deepEqual(
    journalDetails(ready, fr, fmt).filter((d) => d.key === "file" || d.key === "file_code").map((d) => [d.label, d.value]),
    [["fichier avec sa mise en page", "créé"]],
    "file_code null n'est pas dit",
  );
  const refused = { action: "anonymize", details: { kind: "xlsx", file: "unavailable", file_code: "file_incomplete_read" } };
  assert.deepEqual(
    journalDetails(refused, fr, fmt).filter((d) => d.key !== "kind").map((d) => [d.label, d.value]),
    [
      ["fichier avec sa mise en page", "indisponible"],
      ["raison", "tableur lu en partie seulement"],
    ],
  );
  assert.deepEqual(
    journalDetails(refused, en, fmt).filter((d) => d.key !== "kind").map((d) => [d.label, d.value]),
    [
      ["file with its layout", "unavailable"],
      ["reason", "spreadsheet only partly read"],
    ],
  );
  assert.equal(journalDetails({ action: "anonymize", details: { file: "none" } }, fr, fmt)[0].value, "sans objet");
  assert.equal(journalDetails({ action: "anonymize", details: { file: "none" } }, en, fmt)[0].value, "not applicable");
  // Exports : le fichier dans son format avec son extension, Word et PDF en texte seul.
  // Exports: the same-format file with its extension, text-only Word and PDF.
  const file = { action: "export", details: { format: "file", ext: "xlsx", final: true } };
  assert.deepEqual(
    journalDetails(file, fr, fmt).map((d) => [d.label, d.value]),
    [
      ["format", "Même format que le document"],
      ["extension", ".xlsx"],
      ["version", "finale"],
    ],
  );
  assert.deepEqual(
    journalDetails(file, en, fmt).map((d) => [d.label, d.value]),
    [
      ["format", "Same format as the document"],
      ["extension", ".xlsx"],
      ["version", "final"],
    ],
  );
  for (const [format, frLabel, enLabel] of [
    ["docx", "Word, texte seul (.docx)", "Word, text only (.docx)"],
    ["pdf", "PDF, texte seul (.pdf)", "PDF, text only (.pdf)"],
    ["md", "Texte (.md)", "Text (.md)"],
  ]) {
    const row = { action: "export", details: { format, final: false } };
    assert.equal(journalDetails(row, fr, fmt)[0].value, frLabel, format);
    assert.equal(journalDetails(row, en, fmt)[0].value, enLabel, format);
  }
  // Ajout refusé par son contenu (addendum A2) / import refused by its content.
  assert.equal(journalDetails({ action: "import_error", details: { code: "legacy_office" } }, fr, fmt)[0].value, "ancien format Office 97-2003");
  assert.equal(journalDetails({ action: "import_error", details: { code: "xml_spreadsheet" } }, en, fmt)[0].value, "workbook saved as XML");
  for (const t of [fr, en]) {
    assert.ok(t.journal.details.file && t.journal.details.file_code && t.journal.details.ext, t.lang);
  }
});

test("Registre : l'issue de la préparation du fichier dans son format se lit en clair (famille, extension, état, raison)", () => {
  const refused = { action: "file_build", details: { family: "sheet", ext: "xlsx", file: "unavailable", file_code: "file_residual", duration_ms: 6729 } };
  assert.equal(fr.journal.actions.file_build, "Préparation du fichier avec sa mise en page");
  assert.equal(en.journal.actions.file_build, "File with its layout prepared");
  assert.deepEqual(
    journalDetails(refused, fr, fmt).map((d) => [d.label, d.value]),
    [
      ["famille de format", "Classeur"],
      ["extension", ".xlsx"],
      ["fichier avec sa mise en page", "indisponible"],
      ["raison", "texte masqué encore visible dans le fichier"],
      ["durée", "6729 ms"],
    ],
  );
  const interrupted = { action: "file_build", details: { family: "odf_text", ext: "odt", file: "unavailable", file_code: "file_interrupted" } };
  assert.deepEqual(
    journalDetails(interrupted, en, fmt).map((d) => [d.label, d.value]),
    [
      ["format family", "OpenDocument text"],
      ["extension", ".odt"],
      ["file with its layout", "unavailable"],
      ["reason", "file preparation interrupted (Gardien closed)"],
    ],
  );
  // Chaque famille du serveur (samefmt) a son intitulé / every backend family has its label.
  const types = readFileSync(join(backend, "samefmt", "types.py"), "utf-8");
  const families = [...new Set([...types.matchAll(/Target\("([a-z_]+)"/g)].map((m) => m[1]))];
  assert.ok(families.length >= 6, families.join(","));
  for (const t of [fr, en]) {
    for (const family of families) {
      const value = journalDetails({ action: "file_build", details: { family } }, t, fmt)[0].value;
      assert.notEqual(value, family, `${t.lang}: famille brute ${family}`);
    }
  }
});
