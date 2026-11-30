// Règles d'affichage de l'analyse du sens (contrat C1-C3) / display rules of the meaning analysis (contract C1-C3).
// Exemples fictifs uniquement / fictitious examples only.

import { test } from "node:test";
import assert from "node:assert/strict";
import type { DocumentDetail, Finding, Section } from "../src/api/types.ts";
import {
  activeView,
  analysisGaps,
  analysisNotice,
  analysisOutcome,
  applyState,
  displayLevel,
  excerptNotes,
  libraryMatches,
  needsShareConfirm,
  originalPaneState,
  shareWarning,
  summaryAnalysisState,
  textViews,
  trustState,
} from "../src/lib/analysis.ts";
import { warningText } from "../src/lib/format.ts";

const cue = (category: string): Finding => ({ category, level: "faible", excerpt: "mot", verified: true, reason: "", source: "indice" });
const model = (category: string, level: Finding["level"]): Finding => ({
  category,
  level,
  excerpt: "extrait",
  verified: true,
  reason: "raison",
  source: "modele",
});

function sec(i: number, over: Partial<Section> = {}): Section {
  return {
    id: `s${i}`,
    index: i,
    start: 0,
    end: 0,
    text: "texte",
    heading: null,
    page: null,
    level: "aucun",
    analyzed: true,
    ok: true,
    findings: [],
    decision: null,
    recommended: null,
    note: null,
    ...over,
  };
}

type Doc = Pick<DocumentDetail, "status" | "analysis" | "sections" | "risk" | "pending_decisions">;

function doc(over: Partial<Doc> & { state?: DocumentDetail["analysis"]["state"] } = {}): Doc {
  const { state = "done", ...rest } = over;
  return {
    status: "analyzed",
    risk: null,
    pending_decisions: 0,
    sections: [sec(0)],
    analysis: {
      state,
      done: 1,
      total: 1,
      started_at: null,
      finished_at: null,
      duration_ms: null,
      model: null,
      prompt_version: null,
      failed: 0,
      missing: 0,
      cancelled: false,
    },
    ...rest,
  };
}

/* Passage signalé par un simple indice lexical, pas encore analysé : « faible », recommandation « garder ».
   Passage flagged by a lexical cue only, not analysed yet: "low", recommended "keep". */
const cueOnly = (i: number) => sec(i, { analyzed: false, level: "faible", findings: [cue("SANTE")], recommended: "keep" });

test("UX-1 / C3 : « Appliquer » indisponible avant et pendant l'analyse, même si un indice attend une décision", () => {
  for (const [status, state] of [
    ["ready", "none"],
    ["ready", "unavailable"],
    ["queued", "queued"],
    ["analyzing", "running"],
  ] as const) {
    const a = applyState(doc({ status, state, sections: [cueOnly(0)], pending_decisions: 1 }));
    assert.equal(a.show, true, `${status}: une décision attend, le bouton se montre`);
    assert.equal(a.enabled, false, `${status}: jamais actif avant la fin de l'analyse`);
    assert.equal(a.applicable, 0);
    assert.equal(a.block, status === "queued" || status === "analyzing" ? "running" : "not_analysed");
  }
  // Le statut prime : un état « done » resté d'une analyse précédente ne déverrouille pas pendant une nouvelle.
  // The status wins: a stale "done" from a previous run does not unlock during a new one.
  const stale = applyState(doc({ status: "analyzing", state: "done", sections: [sec(0, { level: "eleve", recommended: "mask_excerpts" })] }));
  assert.equal(stale.enabled, false);
  assert.equal(stale.block, "running");
});

test("C3 : après l'analyse, seulement les passages qui ont un résultat valable de l'IA", () => {
  const sections = [
    sec(0, { level: "eleve", findings: [model("SANTE", "eleve")], recommended: "mask_excerpts" }),
    cueOnly(1),
    sec(2, { analyzed: false, ok: false, level: "faible", findings: [cue("SYNDICAT")], recommended: "keep" }),
  ];
  const a = applyState(doc({ state: "partial", sections, pending_decisions: 3 }));
  assert.equal(a.enabled, true);
  assert.equal(a.applicable, 1);
  assert.equal(a.pending, 3);
  // Restent seulement des passages sans résultat de l'IA : désactivé, avec sa raison / only cue-only left: disabled.
  const left = applyState(doc({ state: "partial", sections: [{ ...sections[0], decision: "mask_excerpts" }, cueOnly(1)] }));
  assert.equal(left.enabled, false);
  assert.equal(left.block, "cue_only");
  // Une analyse en échec n'a rien à appliquer / a failed analysis has nothing to apply.
  assert.equal(applyState(doc({ status: "ready", state: "error", sections: [cueOnly(0)] })).block, "failed");
});

test("UX-2 / C1 : une analyse arrêtée ou incomplète est « partial », jamais « done »", () => {
  const sections = [sec(0), cueOnly(1), sec(2, { analyzed: false, level: null })];
  assert.equal(analysisOutcome(doc({ state: "partial", sections })), "partial");
  // Serveur antérieur à C1 : « done » avec des passages non lus, ou « error » avec des résultats.
  // Server older than C1: "done" with unread passages, or "error" with results.
  assert.equal(analysisOutcome(doc({ state: "done", sections })), "partial");
  assert.equal(analysisOutcome(doc({ state: "error", sections })), "partial");
  assert.equal(analysisOutcome(doc({ state: "error", status: "ready", sections: [cueOnly(0)] })), "error");
  assert.equal(analysisOutcome(doc({ state: "done", sections: [sec(0), sec(1)] })), "done");
  assert.equal(analysisOutcome(doc({ status: "queued", state: "done" })), "queued");
  assert.equal(analysisOutcome(doc({ status: "analyzing", state: "partial" })), "running");
});

test("C1 : passages en échec et non lus, chiffres du serveur d'abord", () => {
  const sections = [sec(0), cueOnly(1), sec(2, { analyzed: false, ok: false, level: null })];
  // Serveur antérieur à C1 (pas de chiffres) : déduits des passages / older server (no figures): derived.
  const older = doc({ state: "partial", sections });
  const { failed: _f, missing: _m, ...rest } = older.analysis;
  assert.deepEqual(analysisGaps({ ...older, analysis: rest }), { failed: 1, missing: 1 });
  const fromServer = doc({ state: "partial", sections });
  fromServer.analysis = { ...fromServer.analysis, failed: 2, missing: 3 };
  assert.deepEqual(analysisGaps(fromServer), { failed: 2, missing: 3 });
});

test("UX-2 / UX-14 : niveau provisoire si incomplet, aucun niveau pendant l'analyse", () => {
  const unread = [sec(0, { level: "aucun" }), sec(1, { analyzed: false, level: null })];
  // Un seul passage lu, sans risque : on n'affirme pas « aucun risque » / one passage read, no risk: never claimed.
  assert.deepEqual(displayLevel(doc({ state: "partial", sections: unread, risk: "aucun" })), { level: null, provisional: true });
  const high = [sec(0, { level: "eleve", findings: [model("SANTE", "eleve")] }), sec(1, { analyzed: false, level: null })];
  assert.deepEqual(displayLevel(doc({ state: "partial", sections: high, risk: "eleve" })), { level: "eleve", provisional: true });
  assert.deepEqual(displayLevel(doc({ status: "analyzing", state: "running", sections: high, risk: null })), { level: null, provisional: false });
  assert.deepEqual(displayLevel(doc({ state: "done", sections: [sec(0)], risk: null })), { level: "aucun", provisional: false });
  assert.deepEqual(displayLevel(doc({ status: "ready", state: "none", sections: [cueOnly(0)], risk: null })), { level: null, provisional: false });
});

test("F12 / C8 : l'erreur de l'analyse est montrée quel que soit l'état, « rerun_failed » avec l'état « done »", () => {
  const rerun = {
    code: "rerun_failed",
    fr: "La nouvelle analyse n’a pas abouti ; les résultats précédents sont gardés.",
    en: "The new analysis did not succeed; the previous results are kept.",
  };
  const d = doc({ state: "done", sections: [sec(0), sec(1)] });
  d.analysis = { ...d.analysis, error: rerun };
  assert.equal(analysisOutcome(d), "done", "les résultats précédents restent : l'analyse reste « terminée »");
  assert.deepEqual(analysisNotice(d), rerun);
  const partial = doc({ state: "partial", sections: [sec(0), cueOnly(1)] });
  partial.analysis = { ...partial.analysis, error: { code: "sections_failed", fr: "x", en: "y" } };
  assert.equal(analysisNotice(partial)?.code, "sections_failed");
  assert.equal(analysisNotice(doc()), null);
  assert.equal(analysisNotice({ analysis: { error: null } }), null);
  assert.equal(analysisNotice({ analysis: { error: { code: "x", fr: " ", en: "" } } }), null, "un message vide n'est rien");
});

test("UX-13 : copier demande confirmation si des décisions attendent ou si l'analyse n'a pas tout lu", () => {
  const pending = sec(0, { level: "eleve", findings: [model("SANTE", "eleve")], recommended: "mask_excerpts" });
  assert.equal(needsShareConfirm(shareWarning(doc({ sections: [pending] }))), true);
  assert.equal(needsShareConfirm(shareWarning(doc({ status: "analyzing", state: "running", sections: [sec(0)] }))), true);
  assert.equal(needsShareConfirm(shareWarning(doc({ state: "partial", sections: [sec(0), cueOnly(1)] }))), true);
  assert.equal(needsShareConfirm(shareWarning(doc({ sections: [{ ...pending, decision: "mask_excerpts" }] }))), false);
  assert.equal(needsShareConfirm(shareWarning(doc({ sections: [sec(0)] }))), false);
});

test("UX-4 : « Terminés » ne compte que les documents analysés en entier par l'IA", () => {
  const ready = { status: "ready" as const, pending_decisions: 0, analysis_state: "none" as const };
  const unavailable = { ...ready, analysis_state: "unavailable" as const };
  const partial = { status: "analyzed" as const, pending_decisions: 0, analysis_state: "partial" as const };
  const done = { status: "analyzed" as const, pending_decisions: 0, analysis_state: "done" as const };
  const pending = { ...done, pending_decisions: 2 };
  assert.equal(libraryMatches(ready, "done"), false);
  assert.equal(libraryMatches(unavailable, "done"), false);
  assert.equal(libraryMatches(partial, "done"), false);
  assert.equal(libraryMatches(done, "done"), true);
  assert.equal(libraryMatches(pending, "done"), false);
  for (const d of [ready, unavailable, partial]) assert.equal(libraryMatches(d, "todo"), true);
  assert.equal(libraryMatches(done, "todo"), false);
  assert.equal(libraryMatches({ status: "analyzing", pending_decisions: 0, analysis_state: "running" }, "todo"), false);
  assert.equal(libraryMatches(pending, "review"), true);
  // Serveur antérieur à C1 (sans analysis_state) / server older than C1.
  assert.equal(summaryAnalysisState({ status: "analyzed" }), "done");
  assert.equal(summaryAnalysisState({ status: "ready" }), "none");
});

test("UX-10 : l'onglet Original attend pendant la lecture, puis suit le drapeau du serveur", () => {
  const fresh = { notKept: false, failed: false, loaded: false };
  assert.equal(originalPaneState({ status: "converting", original_available: false }, fresh), "processing");
  assert.equal(originalPaneState({ status: "anonymizing", original_available: false }, fresh), "processing");
  assert.equal(originalPaneState({ status: "ready", original_available: true }, fresh), "loading");
  assert.equal(originalPaneState({ status: "ready", original_available: true }, { ...fresh, loaded: true }), "ready");
  assert.equal(originalPaneState({ status: "ready", original_available: false }, fresh), "missing");
  assert.equal(originalPaneState({ status: "ready", original_available: true }, { ...fresh, notKept: true }), "missing");
  assert.equal(originalPaneState({ status: "analyzed", original_available: true }, { ...fresh, failed: true }), "failed");
});

test("C20 : un tableur n'offre pas la vue « Original » ; s'il y arrive, l'état vide dit le format, pas un réglage", () => {
  assert.deepEqual(textViews({ tabular: true }), ["protected", "final"]);
  assert.deepEqual(textViews({ tabular: false }), ["protected", "original", "final"]);
  // Détail pas encore lu, ou serveur sans le champ : les trois vues / detail not read yet, or no field: three views.
  assert.deepEqual(textViews(null), ["protected", "original", "final"]);
  assert.deepEqual(textViews({}), ["protected", "original", "final"]);
  // « ?tab=original » d'un tableur mène à la version protégée ; une vue offerte est gardée.
  assert.equal(activeView("original", textViews({ tabular: true })), "protected");
  assert.equal(activeView("original", textViews({ tabular: false })), "original");
  assert.equal(activeView("final", textViews({ tabular: true })), "final");
  assert.equal(activeView(undefined, textViews({ tabular: true })), "protected");
  assert.equal(activeView("nimporte", textViews(null)), "protected");
  const fresh = { notKept: false, failed: false, loaded: false };
  // Un tableur ne garde jamais d'original : « tabular », jamais « missing » (le texte qui accuse un réglage).
  assert.equal(originalPaneState({ status: "analyzed", original_available: false, tabular: true }, fresh), "tabular");
  assert.equal(originalPaneState({ status: "ready", original_available: false, tabular: true }, { ...fresh, notKept: true }), "tabular");
  // Pendant la lecture, le serveur ne sait pas encore (rapport pas rangé) : on attend / while reading: wait.
  assert.equal(originalPaneState({ status: "converting", original_available: false, tabular: false }, fresh), "processing");
  assert.equal(originalPaneState({ status: "ready", original_available: false, tabular: false }, fresh), "missing");
});

test("C20 : une remarque « fr / en » du serveur est montrée dans la langue de l'interface seulement", () => {
  const N = String.fromCodePoint(0x202f);
  const tabular =`Tableur${N}: identifiants masqués cellule par cellule${N}; la vue «${N}Original${N}» n’existe pas pour ce format / Spreadsheet: identifiers masked cell by cell; the "Original" view does not exist for this format`;
  assert.equal(warningText(tabular, "fr"), `Tableur${N}: identifiants masqués cellule par cellule${N}; la vue «${N}Original${N}» n’existe pas pour ce format`);
  assert.equal(warningText(tabular, "en"), 'Spreadsheet: identifiers masked cell by cell; the "Original" view does not exist for this format');
  // Coupé au premier « / » seulement (convention de describe_error) / split at the first " / " only.
  assert.equal(warningText("Lecture / écriture impossible / Read / write failed", "en"), "écriture impossible / Read / write failed");
  assert.equal(warningText("Lecture / écriture impossible / Read / write failed", "fr"), "Lecture");
  // Sans « / », ou un côté vide : le texte entier, dans les deux langues / no " / ", or an empty side: whole text.
  for (const w of ["Page 3 illisible", "a/b sans espaces", " / en seulement", "fr seulement / ", "  Espaces autour  "]) {
    assert.equal(warningText(w, "fr"), w.trim(), w);
    assert.equal(warningText(w, "en"), w.trim(), w);
  }
  // Une note du moteur encore en espaces simples : en français, la typographie du rapport exporté
  // (report.french_typography) ; l'anglais est rendu tel quel. / Same French typography as the exported report.
  const raw = "Note inconnue : deux cas ; « vue » / Unknown note: two cases; \"view\"";
  assert.equal(warningText(raw, "fr"), `Note inconnue${N}: deux cas${N}; «${N}vue${N}»`);
  assert.equal(warningText(raw, "en"), 'Unknown note: two cases; "view"');
  assert.equal(warningText("Sans traduction : une seule langue", "fr"), `Sans traduction${N}: une seule langue`);
  assert.equal(warningText("Sans traduction : une seule langue", "en"), "Sans traduction : une seule langue");
});

test("UX-15 : « seul le passage entier » seulement quand aucun extrait n'est citable", () => {
  const verified = model("SANTE", "eleve");
  const unverified = { ...model("RELIGION", "faible"), verified: false };
  const mixed = excerptNotes([verified, unverified]);
  assert.equal(mixed.canExcerpt, true);
  assert.equal(mixed.wholeOnly, false, "pas d'avertissement global à côté de « Masquer l'extrait »");
  assert.deepEqual(mixed.unquoted, [false, true], "l'extrait non cité le dit lui-même");
  const only = excerptNotes([unverified]);
  assert.equal(only.canExcerpt, false);
  assert.equal(only.wholeOnly, true);
  assert.deepEqual(only.unquoted, [false]);
  // Un indice lexical vérifié suffit à masquer l'extrait / a verified lexical cue allows excerpt masking.
  assert.equal(excerptNotes([cue("SANTE"), unverified]).wholeOnly, false);
});

test("UX-6 : le titre de la garde réseau suit l'état réel", () => {
  const net = { guard: true, blocked: 0, outbound: 0, allowed_sessions: 0 };
  assert.equal(trustState(null, false), "loading");
  assert.equal(trustState(net, false), "quiet");
  assert.equal(trustState({ ...net, outbound: 4, allowed_sessions: 1 }, true), "download");
  assert.equal(trustState({ ...net, outbound: 2 }, false), "outbound");
  assert.equal(trustState({ ...net, guard: false }, true), "guard_off");
});
