/* Règles d'affichage de l'analyse du sens, pures et testées (node --test) : état, niveau, recommandations, filtres.
   Display rules of the meaning analysis, pure and tested: state, level, recommendations, filters.
   Seuls des imports de types ici : le module se charge tel quel dans Node / type-only imports: loads as is in Node.
   Contrat C1-C3 (backend ↔ interface) : l'état « partial » dit qu'une analyse terminée a laissé des passages sans
   résultat valable de l'IA ; « Appliquer les recommandations » ne vaut que pour les passages analysés par l'IA. */

import type { AnalysisState, ApiErrorBody, Decision, DocStatus, DocumentSummary, NetworkStatus, Risk, Section } from "../api/types";

/* --- Niveaux / levels ------------------------------------------------------------------------------------------ */

const RISK_ORDER: Risk[] = ["aucun", "faible", "moyen", "eleve"];

export function riskRank(r: Risk | null | undefined): number {
  return r ? RISK_ORDER.indexOf(r) : -1;
}

export function maxRisk(levels: (Risk | null | undefined)[]): Risk | null {
  let best: Risk | null = null;
  for (const l of levels) if (l && riskRank(l) > riskRank(best)) best = l;
  return best;
}

type SectionLike = Pick<Section, "analyzed" | "ok" | "level" | "findings" | "decision" | "recommended">;

function levelOfSection(s: Pick<Section, "level" | "findings">): Risk | null {
  return s.level ?? maxRisk(s.findings.map((f) => f.level));
}

/* --- État de l'analyse / analysis state -------------------------------------------------------------------------- */

/** Le passage a un résultat valable de l'IA (C1 : un échec rend analyzed=false, ok=false).
 *  The passage has a valid model result (C1: a failure gives analyzed=false, ok=false). */
export function hasModelResult(s: Pick<Section, "analyzed" | "ok">): boolean {
  return s.analyzed && s.ok;
}

export interface AnalysisLike<S extends Pick<Section, "analyzed" | "ok"> = Pick<Section, "analyzed" | "ok">> {
  status: DocStatus;
  analysis: {
    state: AnalysisState;
    done: number;
    total: number;
    failed?: number;
    missing?: number;
    cancelled?: boolean;
  };
  sections: S[];
}

/** État affiché de l'analyse. Le statut du document prime (les événements le changent d'abord) ; un serveur antérieur au
 *  contrat C1 disait « done » ou « error » pour une analyse incomplète : on en déduit « partial ».
 *  Displayed analysis state. The document status wins (events change it first); a server older than contract C1 said
 *  "done" or "error" for an incomplete analysis: "partial" is derived then. */
export function analysisOutcome(d: AnalysisLike): AnalysisState {
  if (d.status === "queued") return "queued";
  if (d.status === "analyzing") return "running";
  const state = d.analysis.state;
  const valid = d.sections.filter(hasModelResult).length;
  if (state === "done" && valid < d.sections.length) return "partial";
  if (state === "error" && valid > 0) return "partial";
  return state;
}

/** Contrat C8 : erreur de la dernière analyse à montrer, quel que soit l'état. Exemple : « rerun_failed » (état
 *  « done ») — la nouvelle analyse n'a pas abouti, les résultats précédents sont gardés. Un message vide n'est rien.
 *  Contract C8: last analysis error to show, whatever the state (e.g. rerun_failed with state "done"). */
export function analysisNotice(d: { analysis: { error?: ApiErrorBody | null } }): ApiErrorBody | null {
  const e = d.analysis.error;
  if (!e || typeof e !== "object") return null;
  return (e.fr ?? "").trim() || (e.en ?? "").trim() ? e : null;
}

export interface AnalysisGaps {
  /** Passages dont l'analyse a échoué / passages whose analysis failed. */
  failed: number;
  /** Passages jamais analysés / passages never analysed. */
  missing: number;
}

/** Passages sans résultat valable : chiffres du serveur (C1), sinon déduits des passages / gaps, server figures first. */
export function analysisGaps(d: AnalysisLike): AnalysisGaps {
  let failed = 0;
  let missing = 0;
  for (const s of d.sections) {
    if (hasModelResult(s)) continue;
    if (s.ok) missing++;
    else failed++;
  }
  return {
    failed: typeof d.analysis.failed === "number" ? d.analysis.failed : failed,
    missing: typeof d.analysis.missing === "number" ? d.analysis.missing : missing,
  };
}

export interface LevelView {
  /** Niveau à montrer, ou null / level to show, or null. */
  level: Risk | null;
  /** Niveau partiel : l'analyse n'a pas lu tout le document / partial level: not every passage was read. */
  provisional: boolean;
}

/** Niveau du document à montrer. Pendant l'analyse : aucun (seulement l'avancement). Analyse incomplète : le niveau
 *  trouvé est un minimum, montré comme provisoire ; « aucun risque » n'est jamais affirmé alors.
 *  Document level to show. While running: none (progress only). Partial: the level found is a lower bound, shown as
 *  provisional; "no risk" is never claimed then. */
export function displayLevel(d: AnalysisLike<SectionLike> & { risk: Risk | null }): LevelView {
  const outcome = analysisOutcome(d);
  const found = d.risk ?? maxRisk(d.sections.map(levelOfSection));
  if (outcome === "done") return { level: found ?? "aucun", provisional: false };
  if (outcome === "partial") return { level: found && found !== "aucun" ? found : null, provisional: true };
  return { level: null, provisional: false };
}

/* --- Décisions / decisions ------------------------------------------------------------------------------------- */

function undecided(dec: Decision | null): boolean {
  return dec === null || dec === "pending";
}

/** Passages qui attendent une décision (indices lexicaux compris) / passages waiting for a decision (cues included). */
export function pendingSections(sections: SectionLike[]): number {
  return sections.filter((s) => s.recommended && s.recommended !== "pending" && undecided(s.decision)).length;
}

/** Raison pour laquelle « Appliquer les recommandations » est indisponible / why "apply" is unavailable. */
export type ApplyBlock = "running" | "not_analysed" | "failed" | "cue_only" | null;

export interface ApplyState {
  /** Le bouton est montré (au moins une décision attend) / the button is shown (some decision is waiting). */
  show: boolean;
  enabled: boolean;
  /** Passages auxquels la recommandation s'appliquera (résultat valable de l'IA) / passages it will apply to. */
  applicable: number;
  /** Décisions en attente, tous passages confondus / pending decisions, all passages. */
  pending: number;
  block: ApplyBlock;
}

/** Contrat C3 : les recommandations ne s'appliquent qu'une fois l'analyse terminée (ou incomplète), et seulement aux
 *  passages qui ont un résultat valable de l'IA ; jamais à un passage signalé par un simple indice lexical.
 *  Contract C3: recommendations only apply once the analysis is done (or partial), and only to passages with a valid
 *  model result; never to a passage flagged by a lexical cue alone. */
export function applyState(d: AnalysisLike<SectionLike> & { pending_decisions?: number }): ApplyState {
  const pending = Math.max(d.pending_decisions ?? 0, pendingSections(d.sections));
  const applicable = d.sections.filter(
    (s) => hasModelResult(s) && s.recommended && s.recommended !== "pending" && undecided(s.decision),
  ).length;
  const outcome = analysisOutcome(d);
  let block: ApplyBlock = null;
  if (outcome === "queued" || outcome === "running") block = "running";
  else if (outcome === "none" || outcome === "unavailable") block = "not_analysed";
  else if (outcome === "error") block = "failed";
  else if (applicable === 0) block = "cue_only";
  return { show: pending > 0, enabled: block === null && applicable > 0, applicable, pending, block };
}

export interface ShareWarning {
  /** Passages sans décision, copiés ou exportés tels quels / undecided passages, copied or exported as is. */
  pending: number;
  /** L'analyse du sens n'a pas tout lu : des passages sensibles peuvent ne pas être signalés.
   *  The meaning analysis did not read everything: sensitive passages may not be flagged. */
  incomplete: boolean;
}

/** Ce qu'il faut dire avant de copier ou d'exporter / what to say before copying or exporting. */
export function shareWarning(d: AnalysisLike<SectionLike> & { pending_decisions?: number }): ShareWarning {
  const outcome = analysisOutcome(d);
  return {
    pending: Math.max(d.pending_decisions ?? 0, pendingSections(d.sections)),
    incomplete: outcome === "queued" || outcome === "running" || outcome === "partial" || outcome === "error",
  };
}

/** Faut-il confirmer avant de copier ? / must copying be confirmed? */
export function needsShareConfirm(w: ShareWarning): boolean {
  return w.pending > 0 || w.incomplete;
}

/* --- Fiche d'un passage / passage card ---------------------------------------------------------------------------- */

export interface ExcerptNotes {
  /** Un extrait vérifié existe : « Masquer l'extrait » est possible / a verified excerpt exists. */
  canExcerpt: boolean;
  /** Aucun extrait citable : seul le masquage du passage entier est possible / only whole-passage masking. */
  wholeOnly: boolean;
  /** Pour chaque constat : son extrait n'a pas pu être cité alors que d'autres l'ont été / per finding: unquoted. */
  unquoted: boolean[];
}

/** Ce que la fiche dit des extraits (UX-15) : jamais « seul le passage entier » à côté d'un « Masquer l'extrait »
 *  possible ; un extrait non cité le dit lui-même. / What the card says about excerpts: never "whole passage only"
 *  next to a possible "Mask the excerpt"; an unquoted excerpt says so itself. */
export function excerptNotes(findings: Pick<Section["findings"][number], "source" | "verified" | "excerpt">[]): ExcerptNotes {
  const canExcerpt = findings.some((f) => f.verified && !!f.excerpt);
  const model = findings.filter((f) => f.source === "modele");
  return {
    canExcerpt,
    wholeOnly: !canExcerpt && model.some((f) => !f.verified),
    unquoted: findings.map((f) => canExcerpt && f.source === "modele" && !f.verified),
  };
}

/* --- Bibliothèque / library -------------------------------------------------------------------------------------- */

export type LibraryFilter = "all" | "review" | "todo" | "done" | "errors";

const PROCESSING: DocStatus[] = ["converting", "anonymizing", "queued", "analyzing"];

/** État de l'analyse d'un document de la liste (serveur antérieur à C1 : déduit du statut).
 *  Analysis state of a list item (server older than C1: derived from the status). */
export function summaryAnalysisState(d: Pick<DocumentSummary, "status"> & { analysis_state?: AnalysisState | null }): AnalysisState {
  if (d.status === "queued") return "queued";
  if (d.status === "analyzing") return "running";
  if (d.analysis_state) return d.analysis_state;
  return d.status === "analyzed" ? "done" : "none";
}

/** Filtres de « Mes documents ». « Terminés » : analysés en entier par l'IA et sans décision en attente ; « À analyser » :
 *  jamais analysés, analyse incomplète ou en échec. / "Done": fully AI-analysed, nothing pending; "To analyse": the rest. */
export function libraryMatches(
  d: Pick<DocumentSummary, "status" | "pending_decisions"> & { analysis_state?: AnalysisState | null },
  f: LibraryFilter,
): boolean {
  const state = summaryAnalysisState(d);
  switch (f) {
    case "all":
      return true;
    case "review":
      return d.pending_decisions > 0;
    case "todo":
      return (
        d.status !== "error" &&
        !PROCESSING.includes(d.status) &&
        (state === "none" || state === "unavailable" || state === "partial" || state === "error")
      );
    case "done":
      return d.status === "analyzed" && state === "done" && d.pending_decisions === 0;
    case "errors":
      return d.status === "error";
  }
}

/* --- Vues du texte / text views (contrat C20) -------------------------------------------------------------------- */

export type TextView = "protected" | "original" | "final";

const ALL_VIEWS: TextView[] = ["protected", "original", "final"];
const SHEET_VIEWS: TextView[] = ["protected", "final"];

/** Vues offertes : un tableur (C20, `tabular` : identifiants masqués cellule par cellule) n'a pas de vue « Original » ;
 *  tant que le détail n'est pas lu, les trois. / Views offered: a spreadsheet has no "Original" view. */
export function textViews(d: { tabular?: boolean } | null | undefined): TextView[] {
  return d?.tabular ? SHEET_VIEWS : ALL_VIEWS;
}

/** Vue montrée : celle de l'adresse si elle est offerte, sinon la version protégée (« ?tab=original » d'un tableur
 *  mène à la version protégée). / The address's view when offered, else the protected version. */
export function activeView(requested: string | null | undefined, views: TextView[]): TextView {
  return views.includes(requested as TextView) ? (requested as TextView) : "protected";
}

export type OriginalPaneState = "processing" | "tabular" | "missing" | "failed" | "loading" | "ready";

/** Pendant la lecture, l'original n'est pas encore rangé : on attend, sans dire qu'il n'est pas gardé. Un tableur
 *  (C20) n'a pas de vue « Original » : on le dit, jamais « l'original n'est pas conservé », qui accuse un réglage.
 *  While reading, the original is not stored yet: wait, without saying it is not kept. A spreadsheet has no
 *  "Original" view: say so, never "the original is not kept", which blames a setting. */
export function originalPaneState(
  d: { status: DocStatus; original_available: boolean; tabular?: boolean },
  view: { notKept: boolean; failed: boolean; loaded: boolean },
): OriginalPaneState {
  if (d.status === "converting" || d.status === "anonymizing") return "processing";
  if (d.tabular) return "tabular";
  if (!d.original_available || view.notKept) return "missing";
  if (view.failed) return "failed";
  return view.loaded ? "ready" : "loading";
}

/* --- Garde réseau / network guard ------------------------------------------------------------------------------- */

export type TrustState = "loading" | "guard_off" | "download" | "outbound" | "quiet";

/** Titre de la carte réseau : jamais « rien ne sort » au-dessus d'un compteur non nul ou d'une garde inactive.
 *  Network card headline: never "nothing leaves" above a non-zero counter or an inactive guard. */
export function trustState(net: NetworkStatus | null | undefined, downloading: boolean): TrustState {
  if (!net) return "loading";
  if (!net.guard) return "guard_off";
  if (downloading) return "download";
  if (net.outbound > 0) return "outbound";
  return "quiet";
}
