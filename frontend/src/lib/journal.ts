/* Registre : intitulé de chaque action et détails traduits, sans clé ni valeur interne (pur, testé).
   Log: label of each action and translated details, no internal key or value shown (pure, tested).
   Un registre de responsabilité (RGPD art. 5.2) doit dire ce qui s'est passé : une analyse en échec, arrêtée,
   interrompue ou dont la nouvelle lecture n'a rien donné n'est jamais présentée comme « terminée ».
   An accountability log must say what happened: a failed, stopped or interrupted analysis, or a re-analysis that
   produced nothing, is never shown as "finished".
   Formes écrites par le serveur (src/gardien : pipeline.py, mcp_server.py, server/app.py), vérifiées par
   tests/ui-rules.test.ts. / Shapes written by the backend, checked by the tests. */

import type { JournalEntry } from "../api/types";
import type { Dict } from "../i18n/fr";

/** Mises en forme fournies par l'écran (le module reste sans import, testé tel quel dans Node).
 *  Formatters given by the screen (the module has no runtime import, so Node tests load it as is). */
export interface Formatters {
  number: (n: number) => string;
  duration: (ms: number) => string;
  bytes: (n: number) => string;
  /** Type de document lisible (« docx » → « Word ») / readable document kind. */
  kind?: (k: string) => string;
}

type Details = Record<string, unknown>;

/** Nouvelle analyse dont chaque passage tenté a échoué, résultats précédents gardés (contrat C8).
 *  Re-analysis where every attempted passage failed, previous results kept (contract C8). */
function rerunFailed(d: Details): boolean {
  if (d.code === "rerun_failed") return true;
  return (
    d.state === "done" &&
    typeof d.failures === "number" &&
    typeof d.sections === "number" &&
    d.failures > 0 &&
    d.failures >= d.sections
  );
}

/** Raisons d'un analyze_done qui ont leur propre intitulé ; toute autre dit que la lecture elle-même a échoué.
 *  Reasons of an analyze_done that have their own label; any other one means the run itself failed. */
const OWN_LABEL_CODES = new Set(["interrupted", "rerun_failed"]);

/** Intitulé d'une lecture qui n'a pas eu lieu ou a échoué en entier (contrat C17 b : Pipeline._analysis_failed écrit
 *  {state, code, kept}, kept = passages du document dont un résultat valide est gardé). Une ligne plus ancienne, sans
 *  kept, se lit à son état : des résultats d'avant gardés (done, partial) ou rien (none, error). Jamais « terminée ».
 *  Label of a run that did not happen or failed whole (C17 b: {state, code, kept}, kept = the document's passages
 *  with a valid stored result). An older row without kept is read from its state. Never "finished". */
function failedRunKey(d: Details): string {
  if (typeof d.kept === "number") return d.kept > 0 ? "analyze_failed_kept" : "analyze_error";
  return d.state === "done" || d.state === "partial" ? "analyze_failed_kept" : "analyze_error";
}

/** Clé de l'intitulé d'une ligne, déduite de l'action et de ses détails / label key from the action and its details. */
export function journalActionKey(e: Pick<JournalEntry, "action" | "details">): string {
  const d: Details = e.details ?? {};
  if (e.action === "analyze_done") {
    // Arrêt demandé : l'intitulé le dit ; une raison (« nouvelle analyse sans résultat ») reste dans les détails.
    // Stop requested: the label says so; a reason ("new analysis without result") stays in the details.
    if (d.cancelled === true) return "analyze_cancel";
    // Application fermée (ou arrêtée net) pendant l'analyse (C17 c : {state, interrupted: true}).
    // Application closed during the analysis (C17 c).
    if (d.interrupted === true || d.code === "interrupted") return "analyze_interrupted";
    // C17 a : fin d'une nouvelle analyse dont chaque passage tenté a échoué (code « rerun_failed », quel que soit
    // l'état) ; une ligne plus ancienne, sans code, se reconnaît à ses nombres. / C17 a, or an older row by its counts.
    if (rerunFailed(d)) return "analyze_rerun_failed";
    if (typeof d.code === "string" && d.code !== "" && !OWN_LABEL_CODES.has(d.code)) return failedRunKey(d);
    if (d.state === "error") return "analyze_error";
    if (d.state === "partial") return "analyze_partial";
  }
  if (e.action === "analyze_cancel") {
    // remote : l'analyse tournait dans un autre processus de Gardien (serveur MCP lancé par Claude, ligne de
    // commande) ; l'arrêt lui est transmis par la base (pipeline.cancel_analysis).
    // remote: the analysis ran in another Gardien process (Claude's MCP server, command line); the stop request
    // is passed to it through the database.
    if (d.remote === true) return "analyze_cancel_remote";
    if (d.queued === true) return "analyze_cancel_queued";
  }
  if (e.action === "decision" && typeof d.mode === "string") {
    return d.mode === "recommendations" ? "apply_recommendations" : "decision_batch";
  }
  return e.action;
}

/** Drapeaux qui ne disent rien quand ils sont faux / flags that say nothing when false. */
const QUIET_WHEN_FALSE = new Set(["has_note", "tabular", "queued", "cancelled", "interrupted", "remote", "started"]);

/** Intitulé qui dit déjà la raison d'une analyse / labels that already tell the reason of an analysis. */
const LABEL_TELLS_CODE: Record<string, string> = { analyze_rerun_failed: "rerun_failed", analyze_interrupted: "interrupted" };

/** Détails déjà dits par l'intitulé, ou sans intérêt / details already told by the label, or of no interest.
 *  `label` : clé de l'intitulé de la ligne (journalActionKey) / the row's label key. */
function hidden(action: string, key: string, value: unknown, label: string): boolean {
  if (value === null || value === undefined || value === "") return true;
  if (action === "analyze_done" && (key === "state" || key === "cancelled" || key === "interrupted")) return true;
  // « rerun_failed » et « interrupted » sont tus quand l'intitulé les dit déjà ; une autre raison (IA locale
  // indisponible…), ou une analyse arrêtée sans résultat, reste dite. / Hidden when the label already tells it.
  if (action === "analyze_done" && key === "code" && LABEL_TELLS_CODE[label] === String(value)) return true;
  // C17 b : « résultats gardés : 0 » ne dit rien de plus que « Analyse en échec » / says nothing more than the label.
  if (action === "analyze_done" && key === "kept" && value === 0) return true;
  if (action === "analyze_cancel" && (key === "remote" || key === "queued")) return true;
  if (action === "decision" && key === "mode" && value === "recommendations") return true;
  if (QUIET_WHEN_FALSE.has(key) && value === false) return true;
  // « réussi : oui » est le cas ordinaire ; seul l'échec se dit / success is the ordinary case; only failure is told.
  if (key === "ok" && value === true) return true;
  if (typeof value === "object" && !Array.isArray(value) && Object.keys(value as object).length === 0) return true;
  if (Array.isArray(value) && value.length === 0) return true;
  return false;
}

function pick(map: Record<string, string> | undefined, v: string): string {
  return map?.[v] ?? v;
}

function counts(value: Record<string, unknown>, name: (k: string) => string, fmt: Formatters): string {
  // Espace insécable entre l'intitulé et son nombre / no-break space between the label and its number.
  return Object.entries(value)
    .map(([k, v]) => `${name(k)} ${typeof v === "number" ? fmt.number(v) : String(v)}`)
    .join(", ");
}

const RISK_KEYS = new Set(["level", "level_before", "previous_level", "new_level"]);
/** Formats d'export dits par leur élément du menu ; « file », « docx » et « pdf » ont leur propre intitulé
 *  (t.journal.values.format). / Export formats told by their menu item; file, docx and pdf have their own label. */
const MENU_FORMATS = new Set(["md", "txt", "html", "json"]);

/** Valeur lisible d'un détail / readable value of one detail. */
export function journalValue(key: string, value: unknown, t: Dict, fmt: Formatters): string {
  const v = t.journal.values;
  const risk = (k: string) => (k in t.risk ? (t.risk as unknown as Record<string, string>)[k] : k);
  const decided = (k: string) => pick(t.card.decided as Record<string, string>, k);
  if (value === null || value === undefined) return "—";
  if (key === "duration_ms" && typeof value === "number") return fmt.duration(value);
  if (key === "size_bytes" && typeof value === "number") return fmt.bytes(value);
  if (typeof value === "boolean") {
    if (key === "final") return value ? v.version.final : v.version.protected;
    return value ? v.yes : v.no;
  }
  if (typeof value === "string") {
    if (RISK_KEYS.has(key)) return risk(value);
    switch (key) {
      case "decision":
        return decided(value);
      case "state":
        return pick(v.state, value);
      case "status":
        return pick(t.status as Record<string, string>, value);
      case "mode": {
        const modes = t.settings.protection.modes as Record<string, { title: string }>;
        return modes[value]?.title ?? pick(v.policy, value);
      }
      case "policy":
        return pick(v.policy, value);
      case "version":
        return pick(v.version as Record<string, string>, value);
      case "source":
        return pick(t.journal.sources, value);
      case "code":
      case "file_code":
        return pick(t.journal.codes, value);
      case "kind":
        return fmt.kind ? fmt.kind(value) : value;
      case "format":
        return MENU_FORMATS.has(value) ? t.doc.exportMenu[value as "md"] : pick(v.format, value);
      case "file":
        // anonymize {file} : le fichier dans le format du document créé, indisponible ou sans objet.
        // anonymize {file}: the same-format file created, unavailable or not applicable.
        return pick(v.file, value);
      case "ext":
        return /^[a-z0-9]{1,5}$/.test(value) ? `.${value}` : value;
      case "family":
        // file_build {family} : famille de formats du fichier dans son format / format family of the same-format file.
        return pick(v.family, value);
      case "section": {
        // Identifiant « s0003 » (sections.py : rang + 1) → numéro affiché sur la fiche « Passage 3 ».
        // Id "s0003" (sections.py: index + 1) → the number shown on the card, "Passage 3".
        const m = /^s0*(\d+)$/.exec(value);
        return m ? m[1] : value;
      }
      default:
        return value;
    }
  }
  if (typeof value === "number") return fmt.number(value);
  if (Array.isArray(value)) {
    if (key === "keys") return value.map((k) => pick(v.settingKeys, String(k))).join(", ");
    return value.map(String).join(", ");
  }
  if (typeof value === "object") {
    const obj = value as Record<string, unknown>;
    if (key === "applied") return counts(obj, decided, fmt);
    if (key === "levels") return counts(obj, risk, fmt);
    return counts(obj, (k) => k, fmt);
  }
  return String(value);
}

/** Intitulé d'un détail ; « niveau » se lit « niveau après » sur une décision rouverte ou étendue.
 *  Label of a detail; "level" reads "level after" on a reopened or extended decision. */
export function journalLabel(action: string, key: string, t: Dict): string {
  const labels = t.journal.details;
  if (action === "decision_reopened" || action === "decision_extended") {
    if (key === "level") return labels.level_after;
    if (key === "decision") return labels.decision_before;
  }
  return labels[key] ?? key.replace(/_/g, " ");
}

export interface JournalDetail {
  key: string;
  label: string;
  value: string;
}

/** Détails à montrer, chacun avec un intitulé traduit / details to show, each with a translated label. */
export function journalDetails(e: Pick<JournalEntry, "action" | "details">, t: Dict, fmt: Formatters): JournalDetail[] {
  const label = journalActionKey(e);
  return Object.entries(e.details ?? {})
    .filter(([k, val]) => !hidden(e.action, k, val, label))
    .map(([k, val]) => ({ key: k, label: journalLabel(e.action, k, t), value: journalValue(k, val, t, fmt) }));
}
