// Règles de l'interface hors analyse : messages, ajouts refusés, retours, mesure, registre, routage, textes.
// UI rules besides the analysis: toasts, refused imports, feedback, measurement, log, routing, wording.
// Exemples fictifs uniquement / fictitious examples only.

import { test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, readdirSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { fr } from "../src/i18n/fr.ts";
import { en } from "../src/i18n/en.ts";
import { baseName, importRefusalSummary, quotedReason, toastLifetime, wholeImportRefusal } from "../src/lib/notify.ts";
import { cachedFor, feedbackPayload, payloadKey } from "../src/lib/feedback.ts";
import { normalizeEvaluation } from "../src/lib/evaluation.ts";
import { journalActionKey, journalDetails, type Formatters } from "../src/lib/journal.ts";
import { focusKey, isRouteHash, parseHash } from "../src/state/route.ts";
import { mibToBytes } from "../src/lib/format.ts";
import { impactQuery, mayErase, needsEraseConfirm } from "../src/lib/retention.ts";
import { claudeActions, claudeSummary, configState } from "../src/lib/claude.ts";
import { dropPolicy, isTextField } from "../src/lib/drop.ts";
import { haveFileHint, storageWarning, withModelVerified } from "../src/lib/status.ts";
import { errorBody, genericError } from "../src/api/errors.ts";
import { SERVER_EVENT_TYPES, type Status } from "../src/api/types.ts";

const src = join(dirname(fileURLToPath(import.meta.url)), "..", "src");
const read = (p: string) => readFileSync(join(src, p), "utf8");
const fmt: Formatters = { number: (n) => String(n), duration: (ms) => `${ms} ms`, bytes: (n) => `${n} o` };

test("UX-23 : un message qui porte une action reste jusqu'à sa fermeture", () => {
  assert.equal(toastLifetime("success", true), null);
  assert.equal(toastLifetime("error", true), null);
  assert.equal(toastLifetime("info", false), 5_500);
  assert.equal(toastLifetime("error", false), 12_000);
  assert.ok(!/action \? 9_000/.test(read("state/store.ts")));
});

const N = "\u202f";
const unsupported = { code: "unsupported_format", fr: "Format de fichier non pris en charge", en: "Unsupported file format" };
const tooLarge = { code: "document_too_large", fr: "Fichier trop volumineux (50 Mo au plus)", en: "File too large (50 MB at most)" };

test("UX-8 / F5 : un fichier refusé est nommé, avec la raison du serveur en minuscule après « : »", () => {
  const names = ["scan.jpg", "lettre.pdf"];
  const frLine = importRefusalSummary([{ index: 0, ...unsupported }], names, "fr", fr.importing);
  assert.equal(frLine, `«${N}scan.jpg${N}» n’a pas été ajouté${N}: format de fichier non pris en charge.`);
  const enLine = importRefusalSummary([{ index: 0, ...unsupported }], names, "en", en.importing);
  assert.equal(enLine, "“scan.jpg” was not added: unsupported file format.");
  assert.equal(importRefusalSummary(undefined, names, "fr", fr.importing), null);
  // Rang inconnu : le message reste, sans nom / unknown index: message kept, without a name.
  assert.ok(importRefusalSummary([{ ...unsupported, index: 7 }], names, "fr", fr.importing)!.startsWith("Un fichier"));
  // Sigle et nom propre gardent leur majuscule ; le point final n'est pas doublé / acronyms and proper nouns kept.
  assert.equal(quotedReason("PDF illisible."), "PDF illisible");
  assert.equal(quotedReason("Claude n’a pas répondu"), "Claude n’a pas répondu");
  assert.equal(quotedReason("Ce fichier est sur un lecteur réseau. Copiez-le d’abord."), "ce fichier est sur un lecteur réseau. Copiez-le d’abord");
  assert.equal(baseName("C:\\Users\\exemple\\Documents\\scan.jpg"), "scan.jpg");
  assert.equal(baseName("/tmp/lettre.pdf"), "lettre.pdf");
});

test("UX-8 / F4 : un seul message liste tous les fichiers refusés, regroupés par raison", () => {
  const names = ["lettre.pdf", "scan.jpg", "photo.png", "archive.pdf"];
  const errors = [
    { index: 1, ...unsupported },
    { index: 2, ...unsupported },
    { index: 3, ...tooLarge },
  ];
  const frLine = importRefusalSummary(errors, names, "fr", fr.importing)!;
  assert.equal(
    frLine,
    `3 fichiers n’ont pas été ajoutés${N}: «${N}scan.jpg${N}» et «${N}photo.png${N}» (format de fichier non pris en charge)${N}; «${N}archive.pdf${N}» (fichier trop volumineux (50 Mo au plus)).`,
  );
  const enLine = importRefusalSummary(errors, names, "en", en.importing)!;
  assert.equal(enLine, "3 files were not added: “scan.jpg” and “photo.png” (unsupported file format); “archive.pdf” (file too large (50 MB at most)).");
  // Le magasin n'envoie qu'un message pour les refus, à côté de « Document ajouté » (3 messages au plus à l'écran).
  // The store sends one message for the refusals, next to "Document added" (at most 3 toasts on screen).
  const store = read("state/store.ts");
  const after = store.slice(store.indexOf("function afterImport"), store.indexOf("function importFailed"));
  assert.equal((after.match(/toast\("warning"/g) ?? []).length, 1);
  assert.ok(!/for \(const line of/.test(after), "plus une ligne par fichier");
});

test("UX-8 / F4 : ajout refusé en entier, les fichiers sont nommés ; une erreur de session ne l'est pas", () => {
  const one = wholeImportRefusal({ status: 415, ...unsupported }, ["scan.jpg"], "fr", fr.importing);
  assert.equal(one, `«${N}scan.jpg${N}» n’a pas été ajouté${N}: format de fichier non pris en charge.`);
  // Serveur actuel : seule la raison du premier refus est connue, et dite comme telle / only the first reason known.
  const many = wholeImportRefusal({ status: 415, ...unsupported }, ["a.jpg", "b.png"], "fr", fr.importing)!;
  assert.equal(many, `Aucun des 2 fichiers n’a été ajouté («${N}a.jpg${N}», «${N}b.png${N}»). Raison du premier refus${N}: format de fichier non pris en charge.`);
  assert.ok(wholeImportRefusal({ status: 415, ...unsupported }, ["a.jpg", "b.png"], "en", en.importing)!.startsWith("None of the 2 files was added"));
  // Liste par fichier jointe à l'erreur (demandée au serveur) : chaque raison / per-file list attached to the error.
  const files = [{ index: 0, ...unsupported }, { index: 1, ...tooLarge }];
  assert.ok(wholeImportRefusal({ status: 415, ...unsupported, files }, ["a.jpg", "b.pdf"], "fr", fr.importing)!.includes("(fichier trop volumineux"));
  // Network path (C9) : le message du serveur, nommé / network path: the server's message, named.
  const network = {
    status: 400,
    code: "network_path",
    fr: "Ce fichier est sur un lecteur réseau. Copiez-le d’abord sur cet ordinateur, ou glissez-le dans la fenêtre.",
    en: "This file is on a network drive. Copy it to this computer first, or drag it into the window.",
  };
  assert.equal(
    wholeImportRefusal(network, ["rapport.pdf"], "fr", fr.importing),
    `«${N}rapport.pdf${N}» n’a pas été ajouté${N}: ce fichier est sur un lecteur réseau. Copiez-le d’abord sur cet ordinateur, ou glissez-le dans la fenêtre.`,
  );
  for (const err of [
    { status: 0, code: "network", fr: "x", en: "x" },
    { status: 401, code: "unauthorized", fr: "x", en: "x" },
    { status: 403, code: "peer_refused", fr: "x", en: "x" },
    { status: 413, code: "too_many_files", fr: "x", en: "x" },
    { status: 503, code: "shutting_down", fr: "x", en: "x" },
  ])
    assert.equal(wholeImportRefusal(err, ["a.pdf"], "fr", fr.importing), null, err.code);
});

test("UX-3 : après « Remplacer par des balises », l'adresse GitHub n'est jamais reprise avec les anciennes valeurs", () => {
  const fields = [
    { id: "what", type: "textarea" as const },
    { id: "where", type: "dropdown" as const },
    { id: "consent", type: "checkboxes" as const },
    { id: "intro", type: "markdown" as const },
  ];
  const before = feedbackPayload(fields, { what: "Jean Dupont, jean.dupont@exemple.fr", where: "Autre", consent: "x" });
  assert.deepEqual(before, { what: "Jean Dupont, jean.dupont@exemple.fr", where: "Autre" });
  const cache = { key: payloadKey(before), value: { url: "https://github.com/x?what=Jean+Dupont", truncated: false, body_text: "Jean Dupont" } };
  assert.equal(cachedFor(cache, payloadKey(before)), cache.value);
  const after = feedbackPayload(fields, { what: "[PERSONNE_1], [EMAIL_1]", where: "Autre" });
  assert.equal(cachedFor(cache, payloadKey(after)), null);
  assert.equal(cachedFor(null, payloadKey(after)), null);
});

test("HON-8 / C4 : repérage des passages et bonne catégorie, nommés à part ; rien d'inventé sinon", () => {
  const ev = normalizeEvaluation({
    date: "2026-11-29",
    prompt_version: "risque-1.0",
    corpus_passages: 160,
    passage: { precision: 0.8268, recall: 0.9545, f1: 0.8861, fp_rate_negatives: 0.44 },
    category: { micro_f1: 0.6297, macro_f1: 0.6382 },
    negatives_mask_recommended_rate: 0.06,
  });
  assert.ok(ev);
  assert.equal(ev.passage.recall, 0.9545);
  assert.deepEqual(ev.category, { microF1: 0.6297, macroF1: 0.6382 });
  assert.equal(ev.negativesMaskRate, 0.06);
  assert.equal(ev.passages, 160);
  // Ancien format (passage seul) : pas de catégorie inventée / older format: no invented category.
  const old = normalizeEvaluation({ date: "2026-11-29", passages: 160, precision: 0.8, recall: 0.9, f1: 0.85, false_positive_rate: 0.4 });
  assert.ok(old);
  assert.equal(old.category, null);
  assert.equal(old.passage.fpRate, 0.4);
  assert.equal(normalizeEvaluation(null), null);
  assert.equal(normalizeEvaluation({ date: "2026-11-29", passage: { precision: 1.4, recall: 0.9 } }), null);
  // Les deux mesures sont nommées dans les deux langues / both measurements are named in both languages.
  for (const t of [fr, en]) {
    assert.ok(t.settings.ai.passageHint.length > 20 && t.settings.ai.categoryTitle.length > 5);
    assert.ok(t.settings.ai.measureNone.length > 20);
  }
});

test("UX-12 : le registre dit « en échec », « arrêtée », « incomplète », jamais « terminée » à tort", () => {
  assert.equal(journalActionKey({ action: "analyze_done", details: { state: "error", code: "analysis_failed" } }), "analyze_error");
  assert.equal(journalActionKey({ action: "analyze_done", details: { state: "done", cancelled: true } }), "analyze_cancel");
  assert.equal(journalActionKey({ action: "analyze_done", details: { state: "partial", cancelled: false } }), "analyze_partial");
  assert.equal(journalActionKey({ action: "analyze_done", details: { state: "done", cancelled: false } }), "analyze_done");
  assert.equal(journalActionKey({ action: "decision", details: { mode: "recommendations", applied: { keep: 1 } } }), "apply_recommendations");
  assert.equal(journalActionKey({ action: "decision", details: { mode: "high_only" } }), "decision_batch");
  for (const t of [fr, en]) {
    for (const k of ["analyze_error", "analyze_cancel", "analyze_partial", "apply_recommendations", "decision_batch", "decision_reopened"])
      assert.ok(t.journal.actions[k], `${t.lang}: ${k}`);
  }
});

test("UX-12 : détails du registre traduits, sans clé ni valeur interne", () => {
  const rows = [
    { action: "analyze_done", details: { state: "partial", sections: 2, total: 5, failures: 1, levels: { eleve: 2 }, cancelled: true, duration_ms: 100 } },
    { action: "decision", details: { mode: "recommendations", applied: { mask_excerpts: 1 } } },
    { action: "settings", details: { keys: ["onboarding_done", "retention_days"] } },
    { action: "analyze_start", details: { sections: 5, model: "Olala.gguf", prompt_version: "risque-1.0" } },
    { action: "anonymize", details: { mode: "fort", tabular: false, original_kept: true, entities: { PERSONNE: 3 } } },
    { action: "model_download", details: { key: "olala-mini-q5", state: "started" } },
    { action: "mcp_get_anonymized", details: { page: 1, version: "protected" } },
    { action: "export", details: { format: "md", final: false } },
  ];
  // Valeurs internes (codes anglais) : aucune ne doit rester telle quelle en français ; en anglais, les codes
  // techniques (soulignés, niveaux, décisions) ne doivent pas apparaître. / Internal codes must never show raw.
  const raw = {
    fr: /\b(done|partial|error|recommendations|onboarding_done|retention_days|eleve|mask_excerpts|protected|started)\b/,
    en: /\b(partial|onboarding_done|retention_days|eleve|mask_excerpts)\b/,
  };
  for (const t of [fr, en]) {
    for (const row of rows) {
      for (const d of journalDetails(row, t, fmt)) {
        assert.ok(!/_/.test(d.label), `${t.lang}: clé brute ${d.label}`);
        assert.ok(!raw[t.lang as "fr" | "en"].test(d.value), `${t.lang}: valeur brute ${d.value}`);
      }
    }
  }
  const frDone = journalDetails(rows[0], fr, fmt);
  assert.ok(!frDone.some((d) => d.key === "state" || d.key === "cancelled"), "l'intitulé dit déjà l'état");
  assert.equal(frDone.find((d) => d.key === "levels")?.value, "Risque élevé\u00A02");
  assert.equal(journalDetails(rows[2], fr, fmt)[0].value, "premier lancement terminé, durée de conservation");
  assert.equal(journalDetails(rows[4], fr, fmt).find((d) => d.key === "mode")?.value, "Fort");
  assert.equal(journalDetails({ action: "decision", details: { section: "s0003", decision: "keep" } }, fr, fmt)[0].value, "3");
  assert.ok(!journalDetails(rows[4], fr, fmt).some((d) => d.key === "tabular"), "un drapeau faux ne s'affiche pas");
});

test("UX-9 : « #main » n'est pas un écran ; le lien d'évitement ne change pas l'adresse", () => {
  assert.equal(isRouteHash("#main"), false);
  assert.equal(isRouteHash("#/document/d1"), true);
  assert.equal(isRouteHash(""), true);
  assert.equal(parseHash("#/document/d1?tab=final").id, "d1");
  const app = read("App.tsx");
  const skip = app.slice(app.indexOf('className="skip"'), app.indexOf("{t.app.skip}"));
  assert.ok(/preventDefault\(\)/.test(skip) && /getElementById\("main"\)/.test(skip), "le lien d'évitement déplace le focus");
  assert.ok(/isRouteHash\(window\.location\.hash\)/.test(read("state/store.ts")), "le routage ignore les fragments ordinaires");
});

test("UX-18 : changer d'étape du premier lancement déplace le focus", () => {
  const step = (n: string | undefined) => focusKey({ name: "onboarding", query: n ? { step: n } : {} });
  assert.notEqual(step(undefined), step("2"));
  assert.notEqual(step("2"), step("3"));
  assert.equal(focusKey({ name: "library", query: { filter: "done" } }), focusKey({ name: "library", query: {} }));
});

test("UX-7 / C6 : la confidentialité vaut aussi pour les originaux déjà gardés, et l'interface le dit", () => {
  // Inverse de la première version : le serveur applique ces réglages aux originaux déjà gardés (apply_retention).
  // The reverse of the first version: the server applies these settings to originals already kept.
  const p = fr.settings.privacy;
  assert.ok(p.appliesKept.includes("valent aussi pour les originaux déjà gardés"), p.appliesKept);
  assert.ok(en.settings.privacy.appliesKept.includes("also apply to originals already kept"));
  for (const t of [fr, en]) {
    assert.ok(!/prochains documents|next documents/.test(t.settings.privacy.appliesKept), `${t.lang}: plus « prochains documents »`);
    const erase = t.help.faq[4];
    assert.ok(erase.a.some((x) => /déjà gardés|already kept/.test(x)), `${t.lang}: la FAQ dit l'effet sur les originaux gardés`);
    assert.ok(!erase.a.some((x) => /ne vaut que pour les prochains|only applies to the next/.test(x)), `${t.lang}: FAQ`);
  }
  assert.equal(p.erasedNow(3), "3 originaux déjà gardés seront effacés maintenant.");
  assert.equal(p.erasedNow(1), "1 original déjà gardé sera effacé maintenant.");
  assert.equal(en.settings.privacy.erasedNow(3), "3 originals already kept will be erased now.");
  assert.equal(p.confirmTitle, `Effacer des originaux maintenant${N}?`);
  const settings = read("screens/Settings.tsx");
  assert.ok(settings.includes("p.appliesKept") && !settings.includes("appliesNext"));
  // Le nombre d'originaux gardés vient du serveur, plus de la liste chargée (plafonnée à 200).
  // The number of kept originals comes from the server, no longer from the loaded (capped) list.
  assert.ok(settings.includes("p.existing(impact.kept)") && !/p\.existing\(kept\)/.test(settings));
  assert.ok(settings.includes("api.originalsImpact(") && settings.includes("confirmLabel={p.confirmErase}"));
  assert.ok(/originalsImpact: \(keepOriginal: boolean, retentionDays: number\) =>\s+json<OriginalImpact>\("GET", "\/originals\/impact"/.test(read("api/client.ts")));
});

test("C6 : confirmer avant de désactiver l'original ou de raccourcir le délai ; rien sans accord", () => {
  const cur = { keep_original: true, retention_days: 30 };
  assert.equal(mayErase(cur, { keep_original: false }), true);
  assert.equal(mayErase(cur, { retention_days: 7 }), true);
  assert.equal(mayErase(cur, { retention_days: 90 }), false, "un délai plus long n'efface rien");
  assert.equal(mayErase(cur, { keep_original: true }), false);
  assert.equal(mayErase({ keep_original: false, retention_days: 30 }, { keep_original: true }), false);
  assert.deepEqual(impactQuery(cur, { retention_days: 1 }), { keep_original: true, retention_days: 1 });
  assert.deepEqual(impactQuery(cur, { keep_original: false }), { keep_original: false, retention_days: 30 });
  assert.equal(needsEraseConfirm({ kept: 5, erased_now: 3 }), true);
  assert.equal(needsEraseConfirm({ kept: 5, erased_now: 0 }), false, "rien à effacer : enregistré sans question");
  assert.equal(needsEraseConfirm(null), true, "mesure indisponible : on demande quand même");
  // Annuler n'enregistre rien : seul « Effacer maintenant » appelle save / Cancel saves nothing.
  const settings = read("screens/Settings.tsx");
  const dialog = settings.slice(settings.indexOf("open={pendingErase !== null}"), settings.indexOf("confirmLabel={p.confirmErase}") + 200);
  assert.ok(dialog.includes("onClose={() => setPendingErase(null)}") && dialog.includes("await save(pendingErase.patch)"));
});

test("F3 : « 1 passage n'a pas pu être analysé », le nom reste", () => {
  assert.ok(fr.analyze.partialBody(0, 1).startsWith("1 passage n’a pas pu être analysé par l’IA locale."), fr.analyze.partialBody(0, 1));
  assert.ok(fr.analyze.partialBody(0, 3).startsWith("3 passages n’ont pas pu être analysés par l’IA locale."));
  assert.ok(fr.analyze.partialBody(2, 1).startsWith("2 passages n’ont pas été lus et 1 passage n’a pas pu être analysé par l’IA locale."));
  assert.ok(en.analyze.partialBody(0, 1).startsWith("1 passage could not be analysed by the local AI."), en.analyze.partialBody(0, 1));
  assert.ok(en.analyze.partialBody(0, 2).startsWith("2 passages could not be analysed by the local AI."));
});

test("F6 : tout glisser est bloqué hors des champs ; seuls les fichiers sont ajoutés", () => {
  assert.deepEqual(dropPolicy(["Files"], false), { files: true, prevent: true });
  assert.deepEqual(dropPolicy(["Files"], true), { files: true, prevent: true });
  // Lien ou texte lâché sur la fenêtre : jamais de navigation, rien d'ajouté / link or text: no navigation.
  assert.deepEqual(dropPolicy(["text/uri-list", "text/plain"], false), { files: false, prevent: true });
  assert.deepEqual(dropPolicy(["text/html"], false), { files: false, prevent: true });
  assert.deepEqual(dropPolicy([], false), { files: false, prevent: true });
  assert.deepEqual(dropPolicy(undefined, false), { files: false, prevent: true });
  // Au-dessus d'un champ de saisie, un texte lâché y est inséré / over a text field, dropped text goes in.
  assert.deepEqual(dropPolicy(["text/plain"], true), { files: false, prevent: false });
  const app = read("App.tsx");
  const drop = app.slice(app.indexOf("function GlobalDrop"), app.indexOf("function Screen"));
  assert.ok(drop.includes("dropPolicy(") && drop.includes('window.addEventListener("dragover", overFn)'));
  assert.ok(!drop.includes("if (hasFiles(e)) e.preventDefault()"), "plus seulement pour les fichiers");
  assert.ok(app.includes("<GlobalDrop accept={false} />"), "premier lancement : tout est bloqué aussi");
});

test("F2 (tour 3) : seuls les champs de texte reçoivent un texte lâché ; case à cocher, radio et liste n'en sont pas", () => {
  const input = (type?: string, extra: object = {}) => ({ tagName: "INPUT", type, ...extra });
  for (const type of ["text", "search", "email", "url", "tel", "password", "number", "TEXT", ""])
    assert.equal(isTextField(input(type)), true, `input type=${type}`);
  assert.equal(isTextField(input(undefined)), true, "input sans type");
  assert.equal(isTextField({ tagName: "TEXTAREA" }), true);
  assert.equal(isTextField({ tagName: "DIV", isContentEditable: true }), true, "contenu modifiable");
  for (const type of ["checkbox", "radio", "file", "range", "color", "button", "submit", "date", "hidden"])
    assert.equal(isTextField(input(type)), false, `input type=${type}`);
  assert.equal(isTextField({ tagName: "SELECT", type: "select-one" }), false, "liste");
  assert.equal(isTextField({ tagName: "BUTTON", type: "submit" }), false);
  assert.equal(isTextField({ tagName: "LABEL" }), false);
  assert.equal(isTextField({ tagName: "DIV", isContentEditable: false }), false);
  assert.equal(isTextField(input("text", { readOnly: true })), false, "lecture seule");
  assert.equal(isTextField({ tagName: "TEXTAREA", disabled: true }), false, "désactivé");
  assert.equal(isTextField(null), false);
  // Au-dessus d'une case à cocher, un lien lâché est bloqué : la fenêtre ne navigue pas / blocked over a checkbox.
  assert.deepEqual(dropPolicy(["text/uri-list"], isTextField(input("checkbox"))), { files: false, prevent: true });
  assert.deepEqual(dropPolicy(["text/plain"], isTextField(input("search"))), { files: false, prevent: false });
  const app = read("App.tsx");
  const editable = app.slice(app.indexOf("function isEditable"), app.indexOf("function GlobalDrop"));
  assert.ok(editable.includes("isTextField(target)"), editable);
  assert.ok(!/closest\(\s*["']input, textarea, select["']\s*\)/.test(app), "plus de closest(input, textarea, select)");
});

test("F7 : une configuration de Claude périmée propose « Reconnecter »", () => {
  const cfg = (state?: "connected" | "stale" | "disconnected", connected = state === "connected") => ({ path: "c.json", connected, state });
  assert.deepEqual(claudeSummary({ desktop: { found: true, configs: [cfg("stale")] } }), { state: "stale", stale: 1 });
  assert.deepEqual(claudeSummary({ desktop: { found: true, configs: [cfg("stale"), cfg("connected")] } }), { state: "connected", stale: 1 });
  assert.deepEqual(claudeSummary({ desktop: { found: true, configs: [cfg("disconnected")] } }), { state: "disconnected", stale: 0 });
  assert.deepEqual(claudeSummary(null), { state: "disconnected", stale: 0 });
  // Serveur plus ancien, sans `state` / older server without `state`.
  assert.equal(configState({ path: "c.json", connected: true }), "connected");
  assert.equal(configState({ path: "c.json", connected: false }), "disconnected");
  assert.equal(fr.settings.claude.reconnect, "Reconnecter");
  assert.equal(en.settings.claude.reconnect, "Reconnect");
  assert.ok(/déplacée|dossier de données/.test(fr.settings.claude.staleBody) && /ne peut plus la lancer/.test(fr.settings.claude.staleBody));
  assert.ok(/moved|data folder/.test(en.settings.claude.staleBody) && /can no longer start it/.test(en.settings.claude.staleBody));
  const settings = read("screens/Settings.tsx");
  assert.ok(settings.includes("{c.reconnect}") && settings.includes('void act("connect")'));
});

test("F3 (tour 3) : une configuration connectée et une autre périmée proposent « Reconnecter » et « Déconnecter »", () => {
  const cfg = (state: "connected" | "stale" | "disconnected") => ({ path: `${state}.json`, connected: state === "connected", state });
  const actions = (...states: ("connected" | "stale" | "disconnected")[]) =>
    claudeActions(claudeSummary({ desktop: { found: true, configs: states.map(cfg) } }));
  // Le cas du constat : « Connecté » avec l'étiquette « à reconnecter », plus seulement « Déconnecter ».
  // The reported case: "Connected" with the "to reconnect" tag, no longer only "Disconnect".
  assert.deepEqual(claudeSummary({ desktop: { found: true, configs: [cfg("connected"), cfg("stale")] } }), { state: "connected", stale: 1 });
  assert.deepEqual(actions("connected", "stale"), ["reconnect", "disconnect"]);
  assert.deepEqual(actions("stale", "connected"), ["reconnect", "disconnect"]);
  assert.deepEqual(actions("stale"), ["reconnect", "disconnect"]);
  assert.deepEqual(actions("stale", "disconnected"), ["reconnect", "disconnect"]);
  assert.deepEqual(actions("connected"), ["disconnect"]);
  assert.deepEqual(actions("connected", "disconnected"), ["disconnect"]);
  assert.deepEqual(actions("disconnected"), ["connect"]);
  assert.deepEqual(actions(), ["connect"]);
  assert.deepEqual(claudeActions(claudeSummary(null)), ["connect"]);
  // Les boutons suivent claudeActions, plus l'état seul / the buttons follow claudeActions, not the state alone.
  const settings = read("screens/Settings.tsx");
  const card = settings.slice(settings.indexOf("function ClaudeSection"), settings.indexOf("function AboutSection"));
  assert.ok(card.includes("const actions = claudeActions(summary)"));
  assert.ok(card.includes('actions.includes("reconnect")') && card.includes('actions.includes("disconnect")') && card.includes('actions.includes("connect")'));
  assert.ok(!/\{connected \? \(\s*<Button/.test(card), "plus de bouton choisi par « connected » seul");
});

test("C11 : l'avertissement du support (FAT, exFAT) est montré en tête de Réglages › Confidentialité, dans la langue", () => {
  const warning = { code: "no_acl", fr: `Ce support (FAT ou exFAT) ne garde pas les droits d’accès de Windows${N}: …`, en: "This drive (FAT or exFAT) does not keep Windows access rights: …" };
  const status = (w: typeof warning | null) => ({ storage: { acl: w ? false : true, filesystem: w ? "exFAT" : "NTFS", warning: w } }) as unknown as Status;
  assert.equal(storageWarning(status(warning), "fr"), warning.fr);
  assert.equal(storageWarning(status(warning), "en"), warning.en);
  assert.equal(storageWarning(status(null), "fr"), null);
  assert.equal(storageWarning(null, "en"), null);
  assert.equal(storageWarning({} as unknown as Status, "fr"), null, "serveur plus ancien, sans storage");
  assert.equal(storageWarning(status({ ...warning, en: "" }), "en"), warning.fr, "une langue manque : l'autre texte du serveur");
  assert.equal(storageWarning(status({ ...warning, fr: " ", en: "" }), "fr"), null, "texte vide : rien");
  // Type de Status (contrat C11) / Status type.
  const types = read("api/types.ts");
  assert.ok(/storage: StorageStatus;/.test(types) && /acl: boolean \| null;/.test(types) && /filesystem: string \| null;/.test(types));
  assert.ok(/warning: StorageWarning \| null;/.test(types));
  // En tête de la section, avant le premier réglage, annoncé (role="status") / on top, before any setting, announced.
  const settings = read("screens/Settings.tsx");
  const privacy = settings.slice(settings.indexOf("function PrivacySection"), settings.indexOf("function DisplaySection"));
  assert.ok(privacy.includes("storageWarning(status, lang)"));
  const head = privacy.indexOf("<SectionHead title={t.settings.sections.privacy}");
  const notice = privacy.indexOf('<div className="callout callout-warn storage-warning" role="status">');
  assert.ok(head > 0 && notice > head && notice < privacy.indexOf("{p.appliesKept}") && notice < privacy.indexOf("<Switch"), "en tête");
  assert.ok(privacy.slice(notice, notice + 200).includes("{noAcl}"));
});

test("F8 / HON-15 : l'avertissement GitHub est montré avant « Ouvrir sur GitHub » ; plus de « rien n'est envoyé »", () => {
  const fb = read("screens/Feedback.tsx");
  assert.ok(fb.includes("r.github_notice") && fb.includes("urlInfo?.notice"), "avertissement du serveur (modèles et adresse)");
  assert.ok(fb.indexOf("{githubNotice}") < fb.indexOf("{t.feedback.open}"), "avant le bouton");
  assert.ok(fb.includes("aria-describedby={noticeId}"));
  for (const t of [fr, en]) {
    const all = `${t.help.writeLead} ${t.feedback.opened}`;
    assert.ok(!/Rien n’est envoyé sans vous|il vous reste à relire|Nothing is sent without you|you just need to review/.test(all), `${t.lang}: ${all}`);
    assert.ok(/github\.com/.test(t.help.writeLead) && /github\.com/.test(t.feedback.opened), `${t.lang}: le texte part chez github.com`);
    assert.ok(/github\.com/.test(t.feedback.githubNotice));
  }
});

test("F9 : 403 peer_refused et 400 network_path montrent le message du serveur", () => {
  const peer = { error: { code: "peer_refused", fr: `Connexion refusée${N}: elle ne vient pas de votre session Windows`, en: "Connection refused: it does not come from your Windows session" } };
  assert.deepEqual(errorBody(403, peer), { code: "peer_refused", fr: peer.error.fr, en: peer.error.en });
  const net = {
    error: {
      code: "network_path",
      fr: "Ce fichier est sur un lecteur réseau. Copiez-le d’abord sur cet ordinateur, ou glissez-le dans la fenêtre.",
      en: "This file is on a network drive. Copy it to this computer first, or drag it into the window.",
    },
  };
  assert.deepEqual(errorBody(400, net), { code: "network_path", ...net.error });
  // Corps illisible ou incomplet : message générique, jamais une chaîne vide / unreadable or partial: generic message.
  assert.deepEqual(errorBody(502, "<html>"), genericError(502));
  assert.deepEqual(errorBody(500, { error: { fr: "x" } }), genericError(500));
  assert.equal(errorBody(400, { error: { code: "invalid_request", fr: "", en: "Invalid request" } }).fr, genericError(400).fr);
  // Liste par fichier d'un ajout refusé en entier / per-file list of a fully refused import.
  const files = errorBody(415, { error: { code: "unsupported_format", fr: "a", en: "b", errors: [{ index: 1, code: "document_too_large", fr: "c", en: "d" }, "x"] } });
  assert.deepEqual(files.errors, [{ index: 1, code: "document_too_large", fr: "c", en: "d" }]);
  assert.ok(read("api/client.ts").includes("err = errorBody(res.status, await res.json())"));
});

test("F10 / C2b : la fiche dit que l'IA locale a masqué d'autres extraits après la décision", () => {
  assert.ok(/l’IA locale a trouvé d’autres extraits sensibles/.test(fr.card.extended) && /masqués aussi/.test(fr.card.extended));
  assert.ok(/local AI found more sensitive excerpts/.test(en.card.extended) && /masked too/.test(en.card.extended));
  const side = read("screens/document/Side.tsx");
  const decide = side.slice(side.indexOf('className="pcard-decide"'), side.indexOf('s.decision === "keep" ?'));
  assert.ok(decide.includes("s.decision_extended") && decide.includes("{t.card.extended}"), "à côté de la décision");
});

test("F11 / C7 : « models.verified » met à jour l'empreinte puis relit l'état", () => {
  assert.ok(SERVER_EVENT_TYPES.includes("models.verified"));
  const model = { key: "olala-mini-q5", file: "m.gguf", path: "C:\\m.gguf", size: 1, verified: null };
  const status = { models: { installed: [model, { ...model, key: "autre" }], selected: "olala-mini-q5", download: {} } } as unknown as Status;
  const next = withModelVerified(status, "olala-mini-q5", true);
  assert.equal(next.models.installed[0].verified, true);
  assert.equal(next.models.installed[1].verified, null, "un autre modèle n'est pas touché");
  assert.equal(withModelVerified(next, "olala-mini-q5", true), next, "rien de neuf : même objet");
  assert.equal(withModelVerified(status, "olala-mini-q5", false).models.installed[0].verified, false);
  const store = read("state/store.ts");
  const handler = store.slice(store.indexOf('case "models.verified":'), store.indexOf('case "toast":'));
  assert.ok(handler.includes("withModelVerified(") && handler.includes("refreshStatus()"));
});

test("F13 : check:typo --backend ignore l'invite du modèle de risk.py, pas ses messages", () => {
  const dir = mkdtempSync(join(tmpdir(), "gardien-typo-risk-"));
  const risk = join(dir, "risk.py");
  writeFileSync(
    risk,
    [
      'PROMPT_VERSION = "risque-1.1"',
      'MODEL_LABELS = {"SANTE": "santé"}',
      'EXAMPLES = (("Réunion le [DATE_1] : point sur le planning.", "x"),)',
      "EXAMPLE_TURNS = ()",
      'ERRORS = {"x": {"fr": "Analyse impossible : réessayez", "en": "Analysis failed"}}',
      "def warm_up(self):",
      '    self.analyze_section("warm-up", "Réunion d\'équipe le [DATE_1] : point sur les livraisons.")',
      "",
    ].join("\n"),
  );
  const script = join(src, "..", "scripts", "check-typography.mjs");
  const run = spawnSync(process.execPath, [script, risk], { encoding: "utf8" });
  assert.equal(run.status, 1, run.stdout);
  assert.ok(run.stdout.includes("Analyse impossible : réessayez"), "les messages restent vérifiés");
  assert.ok(!run.stdout.includes("Réunion"), `l'invite est ignorée : ${run.stdout}`);
  assert.ok(run.stdout.includes("1 problème"), run.stdout);
});

test("F10 : check:typo --backend lit les messages avec \\n, le français sans accent, packaging/ et tools/", () => {
  const dir = mkdtempSync(join(tmpdir(), "gardien-typo-f10-"));
  const py = join(dir, "messages.py");
  const lines = [
    // Lus et signalés / read and reported.
    'A = "Fichier introuvable : demandez-le à son auteur.\\n"', // \n, sans accent / \n, no accent
    'B = {"fr": f"Analyse impossible : {detail}", "en": f"Analysis impossible: {detail}"}', // clé « fr » / "fr" key
    'C = "Dossier introuvable ; copiez le fichier / Folder not found; copy the file"', // bilingue / bilingual
    'publish(fr="Erreur interne : X", en="Internal error: X")', // argument fr= / keyword argument
    'D = f"Votre dossier\\tdes modèles : {path}"', // \t et accent / \t and accent
    // Corrects, ou pas du français : rien / correct, or not French: nothing.
    'E = f"Fichier introuvable{NNBSP}: demandez-le à son auteur.\\n"',
    'F = "Les Paul guitar : model"', // un seul mot français / a single French word
    'G = "See the logs ; then retry\\n"', // anglais / English
    'H = "Fichier introuvable / File not found: x"', // côté anglais à l'anglaise / English side, English use
    'I = r"\\s*(?:le|la|les)\\s*:\\s*"', // expression régulière / regular expression
    'J = f"«{nbsp}"', // espace insécable par son nom / no-break space by its name
    'K = {"en": "Analysis : x"}', // clé « en » / "en" key
    "",
  ];
  writeFileSync(py, lines.join("\n"));
  const script = join(src, "..", "scripts", "check-typography.mjs");
  const run = spawnSync(process.execPath, [script, py], { encoding: "utf8" });
  assert.equal(run.status, 1, run.stdout);
  const hits = run.stdout.split("\n").filter((l) => l.includes("messages.py:")).map((l) => Number(/messages\.py:(\d+):/.exec(l)?.[1]));
  assert.deepEqual(hits, [1, 2, 3, 4, 5], run.stdout);
  assert.ok(run.stdout.includes("5 problème"), run.stdout);
  // packaging/*.py et tools/*.py sont lus avec le paquet / packaging and tools are read with the package.
  const checker = readFileSync(script, "utf8");
  assert.ok(checker.includes('for (const dir of [join("src", "gardien"), "packaging", "tools"])'), "dossiers du backend");
  assert.ok(!checker.includes("/\\\\[strnwdbS]/.test(value)"), "plus de littéral sauté pour un \\n");
});

test("UX-11 : « J'ai déjà le fichier… » ouvre le filtre .gguf et n'annonce pas de réussite avant la vérification", () => {
  const settings = read("screens/Settings.tsx");
  assert.ok(settings.includes('native.pickFiles("model")'));
  assert.ok(!settings.includes("a.imported"), "plus de « Fichier vérifié et installé » immédiat");
  assert.ok(
    settings.includes('(await run("import", () => api.importModel(paths[0])))) toast("info", a.importStarted)'),
    "message seulement si l'appel a réussi",
  );
  assert.ok(/kind\?: PickKind/.test(read("api/client.ts")));
});

test("C16 : dans un navigateur, « J'ai déjà le fichier… » nomme le dossier des modèles du serveur (models.dir)", () => {
  const dataDir = "E:\\GardienRGPD\\donnees";
  const modelsDir = "E:\\GardienRGPD\\models";
  const status = (dir?: unknown) => ({ data_dir: dataDir, models: dir === undefined ? { installed: [] } : { installed: [], dir } });
  // Dossier dit par le serveur : plus de « dossier models de vos données » / folder from the server, no "your data".
  assert.equal(haveFileHint(status(modelsDir), fr.settings.ai), `Copiez le fichier .gguf dans le dossier des modèles (${modelsDir}), puis relancez l’application.`);
  assert.equal(haveFileHint(status(modelsDir), en.settings.ai), `Copy the .gguf file into the models folder (${modelsDir}), then restart the application.`);
  for (const t of [fr, en]) {
    const text = haveFileHint(status(modelsDir), t.settings.ai);
    assert.ok(!text.includes(dataDir) && !/de vos données|of your data/.test(text), `${t.lang}: ${text}`);
    // Serveur plus ancien (sans dir), ou dir vide : l'ancienne phrase, faite du dossier des données.
    // Older server (no dir), or an empty dir: the old sentence, built from the data folder.
    for (const old of [undefined, "", "  ", null, 3]) assert.equal(haveFileHint(status(old), t.settings.ai), t.settings.ai.haveFileBrowser(dataDir), `${t.lang}: ${String(old)}`);
  }
  assert.ok(fr.settings.ai.haveFileBrowser(dataDir).includes("de vos données"), "texte d'avant gardé pour un serveur plus ancien");
  // L'écran passe par haveFileHint, le type déclare dir, la maquette le sert / the screen uses it, the type and mock have it.
  const settings = read("screens/Settings.tsx");
  assert.ok(settings.includes("{haveFileHint(status, a)}") && !settings.includes("a.haveFileBrowser(status.data_dir)"));
  const types = read("api/types.ts");
  const modelsType = types.slice(types.indexOf("export interface ModelsStatus {"), types.indexOf("\n}", types.indexOf("export interface ModelsStatus {")));
  assert.ok(/\n {2}dir\?: string;/.test(modelsType), modelsType);
  const mock = readFileSync(join(src, "..", "mock", "plugin.ts"), "utf8");
  assert.ok(/this\.models = \{[\s\S]*?\n\s+dir: modelsDir,/.test(mock) && mock.includes('const PORTABLE_MODELS_DIR = "E:\\\\GardienRGPD\\\\models";'));
});

test("C20 : le Document ne propose pas « Original » pour un tableur et montre ses remarques dans la langue de l'interface", () => {
  assert.equal(fr.doc.text.originalTabular, `La vue «${N}Original${N}» n’existe pas pour un tableur${N}: les identifiants y sont masqués cellule par cellule.`);
  assert.equal(en.doc.text.originalTabular, "There is no “Original” view for a spreadsheet: identifiers are masked cell by cell.");
  const screen = read("screens/Document.tsx");
  // Vues offertes par textViews (sans « Original » pour un tableur), adresse ramenée à une vue offerte.
  assert.ok(screen.includes("const views = textViews(detail);") && screen.includes("activeView(query.tab, views)"), "vues");
  assert.ok(screen.includes("items={views.map((key) => ({ key, label: viewLabels[key] }))}"), "onglets");
  assert.ok(!screen.includes('{ key: "original", label: t.doc.tabs.original }'), "plus d'onglet « Original » fixe");
  // Remarques « fr / en » : la langue de l'interface seulement / UI language only.
  assert.ok(screen.includes("{warningText(w, lang)}") && !screen.includes("<li key={i}>{w}</li>"), "remarques");
  // Si la vue est atteinte quand même : l'état vide du format, avant celui qui accuse un réglage.
  const text = read("screens/document/DocumentText.tsx");
  const tabular = text.indexOf('if (pane === "tabular") return <EmptyState compact illustration="original" title={t.doc.text.originalTabular} />;');
  assert.ok(tabular > 0 && tabular < text.indexOf('if (pane === "missing")'), "état vide du tableur");
  assert.ok(text.includes("if (processing || detail.tabular || !detail.original_available) return;"), "aucune demande d'original");
  const types = read("api/types.ts");
  const detailType = types.slice(types.indexOf("export interface DocumentDetail"), types.indexOf("\n}", types.indexOf("export interface DocumentDetail")));
  assert.ok(/\n {2}tabular: boolean;/.test(detailType), detailType);
  // La liste (DocumentSummary) ne porte pas tabular / the list does not carry it.
  assert.ok(read("screens/document/useDocument.ts").includes("tabular: _t,"));
  // Le registre dit « tableur », le mot des remarques C15 et C20 (pas « tableau ») / the same word in the log.
  assert.equal(fr.journal.details.tabular, "tableur");
  assert.equal(en.journal.details.tabular, "spreadsheet");
});

test("UX-16 : l'en-tête du menu Exporter est relié au menu et au premier élément", () => {
  const menu = read("components/Menu.tsx");
  assert.ok(menu.includes("aria-describedby={header ? headerId : undefined}"));
  assert.ok(menu.includes("aria-describedby={header && i === 0 ? headerId : undefined}"));
  assert.ok(menu.includes('<div id={headerId} className="menu-header">'));
});

test("UX-23 : la bannière de reconnexion n'annonce pas son décompte", () => {
  const app = read("App.tsx");
  const banner = app.slice(app.indexOf("function ConnectionBanner"), app.indexOf("function GlobalDrop"));
  assert.ok(banner.includes('<span role="status">{t.conn.lost}</span>'));
  assert.ok(banner.includes('<span aria-hidden="true">{t.conn.retry(seconds ?? 0)}</span>'));
  assert.ok(!/className="conn-banner" role="status"/.test(banner));
  const toasts = read("components/Toasts.tsx");
  assert.ok(toasts.includes("onMouseEnter={pauseToasts}") && toasts.includes("onFocus={pauseToasts}"));
});

test("UX-22 : la mémoire du moteur est en Mio", () => {
  assert.equal(mibToBytes(1), 1_048_576);
  assert.ok(!/rss_mb \* 1e6/.test(read("screens/Settings.tsx")));
});

test("HON-1 / W1 : avec Claude, ce qui part chez Anthropic est dit, dans les deux langues", () => {
  assert.ok(fr.settings.claude.send.includes("partent chez Anthropic") && fr.settings.claude.send.includes("passages sensibles en clair"));
  assert.ok(en.settings.claude.send.includes("go to Anthropic") && en.settings.claude.send.includes("sensitive passages in clear"));
  assert.ok(!/c’est tout ce qu’il reçoit|jamais l’original/.test(JSON.stringify(fr)), "plus de promesse « ne reçoit que »");
  assert.ok(!/that is all it receives|never the original/.test(JSON.stringify(en)));
  assert.notEqual(fr.side.title, "Rien ne quitte cet ordinateur");
  assert.notEqual(en.side.title, "Nothing leaves this computer");
  assert.ok(fr.help.faq[0].a.some((p) => p.includes("Anthropic")));
  assert.ok(en.help.faq[0].a.some((p) => p.includes("Anthropic")));
});

/** Arguments d'exemple des entrées-fonctions des dictionnaires : nombres (0, 1, plusieurs), texte, null, liste de noms
 *  (importing.noneAdded, card.sentence) et groupes de refus (importing.refusedMany). Aucun ne contient de mot proscrit.
 *  Les durées de conservation des Réglages (7, 30, 90, 365 jours) passent par leurs propres branches (« 1 an »).
 *  Sample arguments for the dictionaries' function entries; none holds a banned word. The retention periods of the
 *  Settings (7, 30, 90, 365 days) reach their own branches ("1 year"). */
const SAMPLE_ARGS: unknown[] = [0, 1, 2, 7, 12, 30, 90, 365, "x", null, ["a.pdf", null], [{ names: ["a.pdf", null], reason: "Format non pris en charge." }]];

/** Textes qu'un dictionnaire peut afficher : ses valeurs (pas ses clés, codes internes jamais montrés, comme
 *  « anonymizing ») et le rendu de chaque entrée-fonction, appelée avec toutes les combinaisons de SAMPLE_ARGS jusqu'à
 *  trois arguments, pour passer par chaque branche (zéro, un, plusieurs, date absente…). JSON.stringify ne les voit
 *  pas. / Texts a dictionary can show: its values (not its keys, internal codes) and every function entry rendered
 *  with every combination of SAMPLE_ARGS up to three arguments; JSON.stringify drops them. */
function dictTexts(dict: object): { texts: string[]; functions: number; rendered: number } {
  const texts: string[] = [];
  let functions = 0;
  let rendered = 0;
  const combos = (k: number): unknown[][] => (k === 0 ? [[]] : combos(k - 1).flatMap((c) => SAMPLE_ARGS.map((a) => [...c, a])));
  const walk = (v: unknown, call: boolean) => {
    if (typeof v === "string") texts.push(v);
    else if (Array.isArray(v)) v.forEach((x) => walk(x, call));
    else if (typeof v === "function" && call) {
      functions++;
      let ok = false;
      for (const args of combos(Math.min(3, Math.max(1, v.length)))) {
        try {
          const out: unknown = v(...args);
          if (typeof out === "string" || (out && typeof out === "object")) {
            walk(out, false);
            ok = true;
          }
        } catch {
          // argument d'un autre genre (texte au lieu d'une liste…) / an argument of another kind
        }
      }
      if (ok) rendered++;
    } else if (v && typeof v === "object") Object.values(v).forEach((x) => walk(x, call));
  };
  walk(dict, true);
  return { texts, functions, rendered };
}

/** Tous les textes d'un dictionnaire, en un seul texte, sans les mentions permises de l'anonymisation (« … une
 *  pseudonymisation, pas une anonymisation ») / every text of a dictionary, the allowed mentions removed. */
function shownText(dict: object): string {
  return dictTexts(dict)
    .texts.join("\n")
    .replace(/pseudonymisation, pas une anonymisation|pseudonymisation, not anonymisation|Pseudonymisation, pas anonymisation|Pseudonymisation, not anonymisation/g, "");
}

test("C23 / W2 : les entrées-fonctions des dictionnaires sont toutes rendues et lues par les tests de mots", () => {
  for (const t of [fr, en]) {
    const { functions, rendered, texts } = dictTexts(t);
    assert.ok(functions >= 60, `${t.lang}: ${functions} fonctions`);
    assert.equal(rendered, functions, `${t.lang}: chaque fonction rend un texte`);
    // Le rendu ajoute des textes que JSON.stringify ne voit pas / rendering adds texts JSON.stringify does not see.
    const json = JSON.stringify(t);
    assert.ok(texts.some((x) => !json.includes(x)), t.lang);
  }
  assert.ok(shownText(fr).includes("2 passages n’ont pas encore de décision"), "branche « plusieurs » rendue");
  assert.ok(shownText(en).includes("Step 2 of 12"), "deux arguments rendus");
});

test("HON-2 / W2 : jamais « anonymisé » ni « version sûre » ; la pseudonymisation est dite", () => {
  // C23 : formes verbales et nominales, orthographe américaine comprises / verb and noun forms, US spellings included.
  for (const [t, banned] of [
    [fr, /anonymi[sz]|anonyme|anonymat|version sûre|sans retour possible|sans retour\b/i],
    [en, /anonymi[sz]|anonymous|anonymity|safe version|no way back|cannot be undone: the protected/i],
  ] as const) {
    const all = shownText(t);
    assert.ok(!banned.test(all), `${t.lang}: ${all.match(banned)?.[0]}`);
  }
  assert.ok(fr.settings.about.pseudo.includes("pseudonymisation") && en.settings.about.pseudo.includes("pseudonymisation"));
  assert.ok(fr.help.faq[1].a.some((p) => p.includes("pseudonymisation")));
});

test("C14 / W2 / HON-9 : « Exporter la version finale », corpus écrit et annoté par Claude seul, jamais « plus sûr » ni « tout local »", () => {
  assert.equal(fr.home.steps[2].title, "Exporter la version finale");
  assert.equal(en.home.steps[2].title, "Export the final version");
  assert.equal(
    fr.settings.ai.measureNote,
    `Évaluation indicative, sur un corpus fictif de passages courts écrits et annotés par un seul annotateur, l’assistant d’IA Claude, sans second annotateur${N}: ces chiffres ne prédisent pas la qualité sur vos documents. L’IA peut oublier un passage ou en signaler un à tort.`,
  );
  assert.equal(
    en.settings.ai.measureNote,
    "An indicative assessment, on a fictitious corpus of short passages written and labelled by a single annotator, the Claude AI assistant, with no second annotator: these figures do not predict the quality on your documents. The AI may miss a passage or flag one wrongly.",
  );
  assert.ok(fr.doc.text.originalMissing.endsWith("C’est ce qui garde le moins de données."), fr.doc.text.originalMissing);
  assert.ok(en.doc.text.originalMissing.endsWith("That keeps the least data."), en.doc.text.originalMissing);
  // Le résultat n'est jamais dit sûr, sécurisé ni anonyme ; l'application ne se dit pas « 100 % » ou « tout » locale.
  // « Sans Claude, rien ne quitte cet ordinateur » reste : c'est la phrase W1 des docs (tests/test_infra_docs.py).
  // The output is never called safe, secure or anonymous; the app never claims to be "100 %" or "totally" local.
  // "Without Claude, nothing leaves this computer" stays: it is the docs' W1 sentence.
  const banned = {
    fr: /(?<!\p{L})sûre?s?(?!\p{L})|sécuris|anonyme|100\s?%|tout se passe|totalement local|entièrement local/iu,
    en: /\bsafe(r|st|ly)?\b|\bsecure[ds]?\b|\banonymous\b|100\s?%|everything happens|fully local|totally local|entirely local/i,
  };
  for (const t of [fr, en]) {
    // Valeurs et entrées-fonctions rendues (dictTexts) / values and rendered function entries.
    const all = shownText(t);
    const re = banned[t.lang as "fr" | "en"];
    assert.ok(!re.test(all), `${t.lang}: ${all.match(re)?.[0]}`);
  }
  assert.ok(fr.home.lead.endsWith("Le masquage et l’analyse se font sur cet ordinateur, sans Internet."), fr.home.lead);
  assert.ok(en.home.lead.endsWith("Masking and analysis run on this computer, without the Internet."), en.home.lead);
  assert.ok(fr.settings.claude.send.endsWith("Sans Claude, rien ne quitte cet ordinateur."));
  assert.ok(en.settings.claude.send.endsWith("Without Claude, nothing leaves this computer."));
});

test("UX-5 : « À vérifier » n'a plus trois sens ; l'anglais ne dit plus « to check out of »", () => {
  assert.equal(fr.risk.faible, "Risque faible");
  assert.notEqual(fr.library.filters.review, fr.risk.faible);
  assert.ok(!fr.bilan.summary(3, 6).includes("vérifier"));
  assert.ok(!en.bilan.summary(3, 6).includes("check out"));
  assert.equal(en.bilan.summary(3, 6), "3 of 6 passages flagged.");
});

test("UX-19 / UX-20 / UX-21 : « Afficher moins », raisons de l'IA marquées en français, guillemets selon la langue", () => {
  const side = read("screens/document/Side.tsx");
  assert.ok(side.includes("t.common.less"), "la liste se replie par « Afficher moins »");
  assert.ok(side.includes('<span lang="fr">{f.reason}</span>'));
  assert.ok(!/`«/.test(side), "pas de guillemets français en dur");
  assert.equal(fr.card.quote("x"), "«\u202Fx\u202F»");
  assert.equal(en.card.quote("x"), "“x”");
  assert.ok(en.card.why.includes("French"));
});

test("UX-21 : check:typo lit aussi les chaînes et le texte JSX hors de fr.ts", () => {
  const dir = mkdtempSync(join(tmpdir(), "gardien-typo-"));
  const bad = join(dir, "Bad.tsx");
  const good = join(dir, "Good.tsx");
  const N = " ";
  // Guillemets avec espace ordinaire, deux-points sans espace fine, texte JSX ; une expression régulière à ignorer.
  // Guillemets with plain spaces, colon without thin space, JSX text; a regex to ignore.
  writeFileSync(bad, 'const q = (x: string) => `« ${x} »`;\nconst r = /[`"]/g;\nexport const B = () => <p>Mémoire insuffisante : réessayez</p>;\n');
  writeFileSync(good, `const q = (x: string) => \`«${N}\${x}${N}»\`;\nconst r = /[\`"]/g;\nexport const G = () => <p>Mémoire insuffisante${N}: réessayez</p>;\n`);
  const script = join(src, "..", "scripts", "check-typography.mjs");
  const runBad = spawnSync(process.execPath, [script, bad], { encoding: "utf8" });
  assert.equal(runBad.status, 1, runBad.stdout);
  assert.ok(runBad.stdout.includes("« sans U+202F") && runBad.stdout.includes("» sans U+202F"), runBad.stdout);
  assert.ok(runBad.stdout.includes("espace ordinaire avant un signe double"), runBad.stdout);
  const runGood = spawnSync(process.execPath, [script, good], { encoding: "utf8" });
  assert.equal(runGood.status, 0, runGood.stdout);
  const runAll = spawnSync(process.execPath, [script], { encoding: "utf8" });
  assert.equal(runAll.status, 0, runAll.stdout);
  assert.ok(/OK \((\d+) fichier/.test(runAll.stdout) && Number(/OK \((\d+)/.exec(runAll.stdout)![1]) > 20, "toutes les sources de src/ sont lues");
});

test("aucune chaîne d'interface ne contient « anonymisé » dans les écrans (hors commentaires)", () => {
  const files: string[] = [];
  const walk = (d: string) => {
    for (const f of readdirSync(d)) {
      const p = join(d, f);
      if (statSync(p).isDirectory()) walk(p);
      else if (/\.tsx$/.test(f)) files.push(p);
    }
  };
  walk(join(src, "screens"));
  for (const f of files) {
    const code = readFileSync(f, "utf8").replace(/\/\*[\s\S]*?\*\/|\/\/.*$/gm, "");
    assert.ok(!/anonymis[ée]/i.test(code), f);
  }
});
