/* État de l'application : un petit magasin externe + crochets React, routage par l'adresse (#/…), actions.
   Application state: a small external store + React hooks, hash routing, actions. No router, no state library. */

import { useSyncExternalStore } from "react";
import { ApiError, EventStream, api, native, saveBlob, type StreamState } from "../api/client";
import type {
  Bilingual,
  ClaudeStatus,
  DocumentSummary,
  ExportFormat,
  ImportResult,
  ServerEvent,
  Settings,
  Status,
  Taxonomy,
  ToastLevel,
} from "../api/types";
import type { Lang } from "../lib/format";
import { runExport, type ExportOutcome, type ExportTexts } from "../lib/exportRun";
import { baseName, importRefusalSummary, toastLifetime, wholeImportRefusal, type RefusalTexts } from "../lib/notify";
import { withModelVerified } from "../lib/status";
import { href, isRouteHash, parseHash, type Route, type RouteName } from "./route";

/* --- Routage / routing ------------------------------------------------------------------------------------ */

export { href, parseHash };
export type { Route, RouteName };

export function navigate(to: string): void {
  const target = href(to);
  if (window.location.hash === target) return;
  window.location.hash = target;
}

/** Change la requête de l'adresse sans nouvelle entrée d'historique / updates the query without a history entry. */
export function setQuery(patch: Record<string, string | null>): void {
  const h = window.location.hash.replace(/^#/, "") || "/";
  const [path, qs] = h.split("?");
  const q = new URLSearchParams(qs ?? "");
  for (const [k, v] of Object.entries(patch)) {
    if (v === null || v === "") q.delete(k);
    else q.set(k, v);
  }
  const s = q.toString();
  const next = `#${path}${s ? `?${s}` : ""}`;
  window.history.replaceState(null, "", `${window.location.pathname}${window.location.search}${next}`);
  setState({ route: parseHash(next) });
}

/* --- Magasin / store ------------------------------------------------------------------------------------------ */

export interface Toast {
  id: number;
  level: ToastLevel;
  text: string;
  action?: { label: string; run: () => void };
  /** Travail en cours (« Création du fichier… ») : roue qui tourne, reste jusqu'à ce que le travail le retire.
   *  Work under way: a spinner; stays until the work removes it. */
  busy?: boolean;
}

export interface AppState {
  lang: Lang;
  boot: "loading" | "ready" | "error";
  bootError: ApiError | null;
  status: Status | null;
  settings: Settings | null;
  taxonomy: Taxonomy | null;
  docs: DocumentSummary[];
  docsLoaded: boolean;
  route: Route;
  toasts: Toast[];
  stream: { state: StreamState; retryIn: number | null };
  /** État de la connexion de Claude Desktop (null : inconnu) / Claude Desktop connection state (null: unknown). */
  claude: ClaudeStatus | null;
  /** Documents dont un export tourne : leur Exporter est grisé jusqu'à la fin (lib/exportRun.ts).
   *  Documents with an export running: their Export menu is greyed out until it ends. */
  exporting: string[];
}

let state: AppState = {
  lang: document.documentElement.lang === "en" ? "en" : "fr",
  boot: "loading",
  bootError: null,
  status: null,
  settings: null,
  taxonomy: null,
  docs: [],
  docsLoaded: false,
  route: parseHash(window.location.hash),
  toasts: [],
  stream: { state: "connecting", retryIn: null },
  claude: null,
  exporting: [],
};

const listeners = new Set<() => void>();

export function getState(): AppState {
  return state;
}

export function setState(patch: Partial<AppState> | ((s: AppState) => Partial<AppState>)): void {
  const p = typeof patch === "function" ? patch(state) : patch;
  state = { ...state, ...p };
  for (const l of listeners) l();
}

function subscribe(l: () => void): () => void {
  listeners.add(l);
  return () => listeners.delete(l);
}

/** Sélection d'une partie de l'état (doit rendre une valeur stable) / selects a stable slice of the state. */
export function useApp<T>(selector: (s: AppState) => T): T {
  return useSyncExternalStore(subscribe, () => selector(state));
}

/* --- Événements du serveur / server events -------------------------------------------------------------------- */

const eventListeners = new Set<(e: ServerEvent) => void>();

export function onServerEvent(fn: (e: ServerEvent) => void): () => void {
  eventListeners.add(fn);
  return () => eventListeners.delete(fn);
}

function sortDocs(docs: DocumentSummary[]): DocumentSummary[] {
  return [...docs].sort((a, b) => (a.created_at < b.created_at ? 1 : a.created_at > b.created_at ? -1 : 0));
}

export function upsertDoc(doc: DocumentSummary): void {
  setState((s) => {
    const i = s.docs.findIndex((d) => d.id === doc.id);
    const docs = i < 0 ? [doc, ...s.docs] : s.docs.map((d) => (d.id === doc.id ? { ...d, ...doc } : d));
    return { docs: sortDocs(docs) };
  });
}

function handleEvent(e: ServerEvent): void {
  switch (e.type) {
    case "document.created":
    case "document.updated":
      upsertDoc(e.document);
      break;
    case "document.deleted":
      setState((s) => ({ docs: s.docs.filter((d) => d.id !== e.id) }));
      break;
    case "analysis.progress":
      setState((s) => ({
        docs: s.docs.map((d) => (d.id === e.document_id ? { ...d, progress: { done: e.done, total: e.total } } : d)),
      }));
      break;
    case "llm.status":
      setState((s) => (s.status ? { status: { ...s.status, llm: e.status } } : {}));
      break;
    case "download.progress":
      setState((s) =>
        s.status ? { status: { ...s.status, models: { ...s.status.models, download: e.download } } } : {},
      );
      if (e.download.state === "done") void refreshStatus();
      break;
    case "network.status":
      setState((s) => (s.status ? { status: { ...s.status, network: e.network } } : {}));
      break;
    case "models.verified":
      // Contrat C7 : fin de la vérification de l'empreinte ; l'état complet est relu / fingerprint check ended.
      setState((s) => (s.status ? { status: withModelVerified(s.status, e.key, e.verified) } : {}));
      void refreshStatus();
      break;
    case "toast":
      toast(e.level, pick(e, state.lang));
      break;
  }
  for (const l of eventListeners) l(e);
}

let stream: EventStream | null = null;

/* --- Affichage / display --------------------------------------------------------------------------------------- */

const DISPLAY_KEY = "gardien.display";

interface Display {
  theme: Settings["theme"];
  text_size: Settings["text_size"];
  language: Settings["language"];
}

/** Réglages d'affichage forcés par l'adresse, en développement seulement (captures d'écran) / dev-only overrides. */
function devOverrides(): Partial<Display> {
  if (!import.meta.env.DEV) return {};
  const q = new URLSearchParams(window.location.search);
  const out: Partial<Display> = {};
  const theme = q.get("theme");
  if (theme === "light" || theme === "dark" || theme === "system") out.theme = theme;
  const size = q.get("size");
  if (size === "normal" || size === "large" || size === "xlarge") out.text_size = size;
  const lang = q.get("lang");
  if (lang === "fr" || lang === "en") out.language = lang;
  return out;
}

export function applyDisplay(d: Partial<Display>): void {
  const merged = { ...d, ...devOverrides() };
  const root = document.documentElement;
  if (merged.theme) {
    if (merged.theme === "system") delete root.dataset.theme;
    else root.dataset.theme = merged.theme;
  }
  if (merged.text_size) {
    if (merged.text_size === "normal") delete root.dataset.size;
    else root.dataset.size = merged.text_size;
  }
  if (merged.language) {
    root.lang = merged.language;
    if (state.lang !== merged.language) setState({ lang: merged.language });
  }
}

/** Applique l'affichage mémorisé avant le premier rendu / applies the remembered display before first paint. */
export function applyRememberedDisplay(): void {
  let remembered: Partial<Display> = {};
  try {
    const raw = window.localStorage.getItem(DISPLAY_KEY);
    if (raw) remembered = JSON.parse(raw) as Partial<Display>;
  } catch {
    /* stockage indisponible : affichage par défaut / storage unavailable */
  }
  applyDisplay(remembered);
}

function rememberDisplay(s: Settings): void {
  try {
    window.localStorage.setItem(
      DISPLAY_KEY,
      JSON.stringify({ theme: s.theme, text_size: s.text_size, language: s.language } satisfies Display),
    );
  } catch {
    /* sans effet / no effect */
  }
}

/* --- Messages / toasts ---------------------------------------------------------------------------------------- */

let toastSeq = 1;

export function pick(b: Bilingual, lang: Lang): string {
  return (lang === "en" ? b.en : b.fr) || b.fr || b.en;
}

/* Minuteries des messages : suspendues tant que la souris ou le focus est sur les messages (WCAG 2.2.1).
   Toast timers: paused while the pointer or the focus is on the toasts (WCAG 2.2.1). */
interface ToastTimer {
  handle: number | null;
  remaining: number;
  started: number;
}
const toastTimers = new Map<number, ToastTimer>();
let toastsPaused = false;

function armToast(id: number, timer: ToastTimer): void {
  timer.started = Date.now();
  timer.handle = window.setTimeout(() => dismissToast(id), timer.remaining);
}

/** Suspend la disparition des messages / pauses toast expiry. */
export function pauseToasts(): void {
  if (toastsPaused) return;
  toastsPaused = true;
  for (const timer of toastTimers.values()) {
    if (timer.handle === null) continue;
    window.clearTimeout(timer.handle);
    timer.handle = null;
    timer.remaining = Math.max(1500, timer.remaining - (Date.now() - timer.started));
  }
}

/** Reprend la disparition des messages / resumes toast expiry. */
export function resumeToasts(): void {
  if (!toastsPaused) return;
  toastsPaused = false;
  for (const [id, timer] of toastTimers) if (timer.handle === null) armToast(id, timer);
}

/** Montre un message et rend son numéro (pour le retirer : dismissToast). `busy` : travail en cours, roue qui tourne,
 *  le message reste jusqu'à ce que le travail le retire. / Shows a toast and returns its id; `busy`: work under way,
 *  a spinner, the toast stays until the work removes it. */
export function toast(level: ToastLevel, text: string, action?: Toast["action"], opts: { busy?: boolean } = {}): number {
  const id = toastSeq++;
  // Un même message n'est montré qu'une fois ; trois au plus à l'écran / same message shown once; at most three.
  setState((s) => {
    const kept = s.toasts.filter((x) => x.text !== text).slice(-2);
    for (const old of s.toasts) if (!kept.includes(old)) forgetToast(old.id);
    return { toasts: [...kept, { id, level, text, action, busy: opts.busy || undefined }] };
  });
  const ms = opts.busy ? null : toastLifetime(level, Boolean(action));
  if (ms === null) return id; // reste jusqu'à sa fermeture / stays until closed
  const timer: ToastTimer = { handle: null, remaining: ms, started: Date.now() };
  toastTimers.set(id, timer);
  if (!toastsPaused) armToast(id, timer);
  return id;
}

function forgetToast(id: number): void {
  const timer = toastTimers.get(id);
  if (timer?.handle != null) window.clearTimeout(timer.handle);
  toastTimers.delete(id);
}

export function dismissToast(id: number): void {
  forgetToast(id);
  setState((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) }));
  // Plus aucun message : rien ne doit rester suspendu / no toast left: nothing may stay paused.
  if (state.toasts.length === 0) resumeToasts();
}

/** Message d'une erreur dans la langue courante / an error's message in the current language. */
export function errorText(err: unknown, fallback?: string): string {
  if (err instanceof ApiError) return pick(err, state.lang);
  return fallback ?? (state.lang === "en" ? "Something went wrong." : "Une erreur est survenue.");
}

/** Affiche une erreur d'API dans la langue courante / shows an API error in the current language. */
export function toastError(err: unknown, fallback?: string): void {
  toast("error", errorText(err, fallback));
}

/* --- Chargement / loading ------------------------------------------------------------------------------------- */

export async function refreshStatus(): Promise<void> {
  try {
    setState({ status: await api.status() });
  } catch {
    /* l'indicateur de connexion le montre déjà / the connection indicator shows it */
  }
}

export async function refreshDocs(): Promise<void> {
  try {
    const res = await api.documents({ limit: 200 });
    setState({ docs: sortDocs(res.items), docsLoaded: true });
  } catch (err) {
    setState({ docsLoaded: true });
    toastError(err);
  }
}

/** Connexion de Claude Desktop, pour le dire dans la carte réseau / Claude Desktop connection, shown in the network card. */
export async function refreshClaude(): Promise<void> {
  try {
    setState({ claude: await api.claude() });
  } catch {
    /* inconnu : rien n'est affiché / unknown: nothing shown */
  }
}

async function loadTaxonomy(lang: Lang): Promise<void> {
  try {
    setState({ taxonomy: await api.taxonomy(lang) });
  } catch {
    /* les catégories s'affichent alors par leur code / categories then show their code */
  }
}

export async function boot(): Promise<void> {
  setState({ boot: "loading", bootError: null });
  try {
    const [status, settings] = await Promise.all([api.status(), api.settings()]);
    applyDisplay(settings);
    rememberDisplay(settings);
    setState({ status, settings, boot: "ready" });
    void loadTaxonomy(state.lang);
    void refreshDocs();
    void refreshClaude();
    if (!stream) {
      stream = new EventStream(handleEvent, (st, retryIn, reconnected) => {
        setState({ stream: { state: st, retryIn } });
        if (reconnected) {
          // Des événements ont pu être manqués : on relit l'état / events may have been missed: reload.
          void refreshStatus();
          void refreshDocs();
          toast("success", state.lang === "en" ? "Connection restored." : "Connexion rétablie.");
        }
      });
      // Captures d'écran (développement) : un flux ouvert empêche le temps virtuel d'Edge d'avancer ; on le diffère.
      // Screenshots (dev only): an open stream stalls headless virtual time, so it is deferred.
      const deferMs = import.meta.env.DEV && new URLSearchParams(window.location.search).has("shot") ? 600_000 : 0;
      const s = stream;
      if (deferMs) window.setTimeout(() => s.start(), deferMs);
      else s.start();
    }
    if (!settings.onboarding_done && state.route.name !== "onboarding") navigate("/onboarding");
  } catch (err) {
    setState({ boot: "error", bootError: err instanceof ApiError ? err : ApiError.network() });
  }
}

export function startRouting(): void {
  window.addEventListener("hashchange", () => {
    // Un fragment ordinaire (« #main ») n'est pas un écran : on reste où l'on est / a plain fragment is not a screen.
    if (!isRouteHash(window.location.hash)) return;
    setState({ route: parseHash(window.location.hash) });
  });
}

/* --- Actions -------------------------------------------------------------------------------------------------- */

export async function saveSettings(patch: Partial<Settings>, opts: { quiet?: boolean } = {}): Promise<Settings | null> {
  const prev = state.settings;
  if (prev) setState({ settings: { ...prev, ...patch } }); // optimiste / optimistic
  if (patch.theme || patch.text_size || patch.language) applyDisplay({ ...prev, ...patch } as Display);
  try {
    const next = await api.saveSettings(patch);
    setState({ settings: next });
    rememberDisplay(next);
    if (patch.language && patch.language !== prev?.language) void loadTaxonomy(next.language);
    if (!opts.quiet) toast("success", state.lang === "en" ? "Setting saved." : "Réglage enregistré.");
    return next;
  } catch (err) {
    if (prev) {
      setState({ settings: prev });
      applyDisplay(prev);
    }
    toastError(err);
    return null;
  }
}

/** Textes d'un ajout : lancé, et fichiers refusés / import texts: started, and refused files. */
export interface ImportTexts extends RefusalTexts {
  started: (n: number) => string;
}

/** Ajoute les documents reçus ; un seul message liste tous les fichiers refusés (le serveur ajoute les autres), pour
 *  que ni « Document ajouté » ni aucun refus ne se perde (trois messages au plus à l'écran, UX-8).
 *  Adds the received documents; one message lists every refused file, so neither the success message nor any refusal
 *  is lost (at most three toasts on screen). */
function afterImport(res: ImportResult, names: (string | null)[], texts: ImportTexts): void {
  const items = res.items ?? [];
  for (const d of items) upsertDoc(d);
  if (items.length) toast("info", texts.started(items.length));
  const refused = importRefusalSummary(res.errors, names, state.lang, texts);
  if (refused) toast("warning", refused);
  if (items.length === 1) navigate(`/document/${items[0].id}`);
  else if (items.length > 1) navigate("/library");
}

/** Aucun fichier n'est passé : le refus nomme les fichiers quand l'erreur vient d'eux / nothing accepted: name them. */
function importFailed(err: unknown, names: (string | null)[], texts: ImportTexts): void {
  const line = err instanceof ApiError ? wholeImportRefusal(err, names, state.lang, texts) : null;
  if (line) toast("error", line);
  else toastError(err);
}

export async function importFiles(files: File[], texts: ImportTexts): Promise<void> {
  if (!files.length) return;
  const names = files.map((f) => f.name);
  try {
    afterImport(await api.importFiles(files), names, texts);
  } catch (err) {
    importFailed(err, names, texts);
  }
}

/** Choix natif (fenêtre de bureau) ; rend false s'il faut le champ de fichier du navigateur.
 *  Native picker (desktop window); returns false when the browser file input must be used. */
export async function pickAndImport(texts: ImportTexts): Promise<boolean> {
  await native.whenReady(300);
  if (!native.available()) return false;
  let names: string[] = [];
  try {
    const paths = await native.pickFiles("documents");
    names = (paths ?? []).map(baseName);
    if (paths && paths.length) afterImport(await api.importPaths(paths), names, texts);
  } catch (err) {
    importFailed(err, names, texts);
  }
  return true;
}

export async function importText(text: string, title: string | undefined, texts: ImportTexts): Promise<boolean> {
  try {
    afterImport(await api.importText(text, title), [title ?? null], texts);
    return true;
  } catch (err) {
    toastError(err);
    return false;
  }
}

export async function deleteDocument(id: string, doneText: string): Promise<boolean> {
  try {
    await api.deleteDocument(id);
    setState((s) => ({ docs: s.docs.filter((d) => d.id !== id) }));
    toast("success", doneText);
    void refreshStatus();
    return true;
  } catch (err) {
    toastError(err);
    return false;
  }
}

export async function deleteAll(doneText: (n: number) => string): Promise<boolean> {
  try {
    const res = await api.deleteAll();
    setState({ docs: [] });
    toast("success", doneText(res?.deleted ?? 0));
    void refreshStatus();
    return true;
  } catch (err) {
    toastError(err);
    return false;
  }
}

/** Copie dans le presse-papiers, avec repli / copies to the clipboard, with a fallback. */
export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    try {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      const ok = document.execCommand("copy");
      ta.remove();
      return ok;
    } catch {
      return false;
    }
  }
}

/** Un export de ce document tourne-t-il ? / is an export of this document running? */
export function isExporting(s: AppState, docId: string): boolean {
  return s.exporting.includes(docId);
}

function setExporting(docId: string, busy: boolean): void {
  setState((s) => {
    const others = s.exporting.filter((x) => x !== docId);
    return { exporting: busy ? [...others, docId] : others };
  });
}

/** Enregistre un export : boîte native si possible, sinon téléchargement / saves an export (native dialog or download).
 *  `format` va à l'API (md, txt, html, json, file, docx, pdf) ; `ext` est l'extension du fichier, que la boîte
 *  « Enregistrer sous » propose (« file » : docx, xlsx, odt…). Un seul export à la fois par document, « Création du
 *  fichier… » s'il dure ; une erreur 409 (fichier indisponible, version finale mise à jour…) s'affiche avec le message
 *  bilingue du serveur, et file_final_failed offre d'un clic le Word en texte seul (`docxName`). Déroulé :
 *  lib/exportRun.ts. / `format` goes to the API; `ext` is the file extension the Save as dialog offers. One export at
 *  a time per document, "Creating the file…" while it lasts; a 409 error shows the server's bilingual message, and
 *  file_final_failed offers the text-only Word file in one click. */
export function saveExport(
  docId: string,
  format: ExportFormat,
  ext: string,
  defaultName: string,
  texts: ExportTexts,
  docxName?: string,
): Promise<ExportOutcome> {
  return runExport({ docId, format, ext, defaultName, docxName }, texts, {
    whenReady: () => native.whenReady(300),
    saveFile: (name, fileExt) => native.saveFile(name, fileExt),
    exportTo: (id, fmt, path) => api.exportTo(id, fmt, path),
    exportDownload: (id, fmt, fileExt) => api.exportDownload(id, fmt, fileExt),
    saveBlob,
    reveal: (path) => void native.revealInExplorer(path),
    toast,
    dismissToast,
    errorText: (err) => errorText(err),
    errorCode: (err) => (err instanceof ApiError ? err.code : null),
    isBusy: (id) => isExporting(state, id),
    setBusy: setExporting,
    later: (fn, ms) => window.setTimeout(fn, ms),
    cancel: (handle) => window.clearTimeout(handle as number),
  });
}
