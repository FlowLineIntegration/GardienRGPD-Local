/* Client de l'API locale : fetch, flux d'événements, pont natif / local API client: fetch, event stream, native bridge.
   Tout reste sur 127.0.0.1 : même origine, cookie de session HttpOnly envoyé par le navigateur, aucune autre adresse.
   Everything stays on 127.0.0.1: same origin, HttpOnly session cookie sent by the browser, no other address. */

import type {
  ApiErrorBodyWithFiles,
  ClaudeStatus,
  Decision,
  DocStatus,
  DocumentDetail,
  DocumentSummary,
  ExportFormat,
  FeedbackCheck,
  FeedbackTemplates,
  FeedbackUrl,
  ImportError,
  ImportResult,
  JournalEntry,
  LlmStatus,
  ModelsStatus,
  OriginalImpact,
  OriginalView,
  Risk,
  ServerEvent,
  Settings,
  Status,
  Taxonomy,
  TaxonomyCategory,
} from "./types";
import { SERVER_EVENT_TYPES } from "./types";
import { errorBody, genericError } from "./errors";

/** Erreur de l'API, toujours bilingue / API error, always bilingual. */
export class ApiError extends Error {
  readonly code: string;
  readonly fr: string;
  readonly en: string;
  readonly status: number;
  /** Ajout refusé en entier : raison de chaque fichier, si le serveur la donne / fully refused import: per-file reasons. */
  readonly files?: ImportError[];

  constructor(body: ApiErrorBodyWithFiles, status: number) {
    super(body.en || body.code);
    this.name = "ApiError";
    this.code = body.code;
    this.fr = body.fr;
    this.en = body.en;
    this.status = status;
    if (body.errors?.length) this.files = body.errors;
  }

  static network(): ApiError {
    return new ApiError(
      {
        code: "network",
        fr: "L’application ne répond pas. Vérifiez qu’elle est toujours ouverte, puis réessayez.",
        en: "The application is not responding. Check that it is still open, then try again.",
      },
      0,
    );
  }
}

/* Développement seulement : `?mock=<scénario>` choisit un jeu de données fictif (mock/). Supprimé à la construction.
   Dev only: `?mock=<scenario>` picks a fictitious data set. Removed from the production build. */
const MOCK_SCENARIO: string | null = import.meta.env.DEV
  ? new URLSearchParams(window.location.search).get("mock")
  : null;

export function apiUrl(path: string, params?: Record<string, string | number | boolean | null | undefined>): string {
  const q = new URLSearchParams();
  if (params) {
    for (const [k, v] of Object.entries(params)) {
      if (v !== undefined && v !== null && v !== "") q.set(k, String(v));
    }
  }
  if (MOCK_SCENARIO) q.set("__mock", MOCK_SCENARIO);
  const qs = q.toString();
  return `/api${path}${qs ? `?${qs}` : ""}`;
}

type Body = FormData | Record<string, unknown> | unknown[] | undefined;

async function raw(method: string, path: string, body?: Body, params?: Record<string, string | number | boolean | null | undefined>): Promise<Response> {
  const init: RequestInit = { method, credentials: "same-origin", headers: { Accept: "application/json" } };
  if (body instanceof FormData) {
    init.body = body;
  } else if (body !== undefined) {
    init.body = JSON.stringify(body);
    (init.headers as Record<string, string>)["Content-Type"] = "application/json";
  }
  let res: Response;
  try {
    res = await fetch(apiUrl(path, params), init);
  } catch {
    throw ApiError.network();
  }
  if (!res.ok) {
    // Toute erreur (403 peer_refused, 400 network_path…) garde le message fr/en du serveur (api/errors.ts).
    // Every error (403 peer_refused, 400 network_path…) keeps the server's fr/en message.
    let err = genericError(res.status);
    try {
      err = errorBody(res.status, await res.json());
    } catch {
      /* corps non JSON : message générique / non-JSON body: generic message */
    }
    throw new ApiError(err, res.status);
  }
  return res;
}

async function json<T>(method: string, path: string, body?: Body, params?: Record<string, string | number | boolean | null | undefined>): Promise<T> {
  const res = await raw(method, path, body, params);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

/** Nom de fichier d'un en-tête Content-Disposition / file name from a Content-Disposition header. */
function dispositionName(header: string | null, fallback: string): string {
  if (!header) return fallback;
  const star = /filename\*=UTF-8''([^;]+)/i.exec(header);
  if (star) {
    try {
      return decodeURIComponent(star[1].trim());
    } catch {
      /* ignoré / ignored */
    }
  }
  const plain = /filename="?([^";]+)"?/i.exec(header);
  return plain ? plain[1].trim() : fallback;
}

export interface Download {
  blob: Blob;
  filename: string;
}

/** Normalise GET /api/taxonomy (liste seule ou objet) / normalise the taxonomy payload (bare list or object). */
function normalizeTaxonomy(data: unknown): Taxonomy {
  const fallbackLevels: Taxonomy["levels"] = {
    aucun: { fr: "Aucun risque repéré", en: "No risk found" },
    faible: { fr: "Risque faible", en: "Low risk" },
    moyen: { fr: "Risque moyen", en: "Medium risk" },
    eleve: { fr: "Risque élevé", en: "High risk" },
  };
  if (Array.isArray(data)) return { categories: data as TaxonomyCategory[], levels: fallbackLevels };
  const obj = (data ?? {}) as Record<string, unknown>;
  const categories = (obj.categories ?? obj.taxonomy ?? []) as TaxonomyCategory[];
  const levels = (obj.levels ?? obj.level_labels ?? obj.LEVEL_LABELS ?? fallbackLevels) as Taxonomy["levels"];
  return {
    categories,
    levels,
    version: typeof obj.version === "string" ? obj.version : undefined,
    engine_labels: Array.isArray(obj.engine_labels) ? (obj.engine_labels as Taxonomy["engine_labels"]) : undefined,
    disableable: Array.isArray(obj.disableable) ? (obj.disableable as Taxonomy["disableable"]) : undefined,
  };
}

export interface DocumentQuery {
  q?: string;
  status?: DocStatus;
  risk?: Risk;
  limit?: number;
  offset?: number;
}

export const api = {
  status: () => json<Status>("GET", "/status"),
  taxonomy: async (lang: string) => normalizeTaxonomy(await json<unknown>("GET", "/taxonomy", undefined, { lang })),
  settings: () => json<Settings>("GET", "/settings"),
  saveSettings: (patch: Partial<Settings>) => json<Settings>("PUT", "/settings", patch as Record<string, unknown>),
  /** Contrat C6 : combien d'originaux ces réglages effaceraient tout de suite (rien n'est enregistré).
   *  Contract C6: how many originals these settings would erase at once (nothing is saved). */
  originalsImpact: (keepOriginal: boolean, retentionDays: number) =>
    json<OriginalImpact>("GET", "/originals/impact", undefined, { keep_original: keepOriginal, retention_days: retentionDays }),

  documents: (query: DocumentQuery = {}) =>
    json<{ items: DocumentSummary[]; total: number }>("GET", "/documents", undefined, { ...query }),
  importFiles: (files: File[]) => {
    const form = new FormData();
    for (const f of files) form.append("files[]", f, f.name);
    return json<ImportResult>("POST", "/documents/import", form);
  },
  importPaths: (paths: string[]) => json<ImportResult>("POST", "/documents/import", { paths }),
  importText: (text: string, title?: string) =>
    json<ImportResult>("POST", "/documents/import", title ? { text, title } : { text }),
  document: (id: string) => json<DocumentDetail>("GET", `/documents/${encodeURIComponent(id)}`),
  original: (id: string) => json<OriginalView>("GET", `/documents/${encodeURIComponent(id)}/original`),
  /** Contrat C1 : corps vide = reprendre (seulement les passages sans résultat valable) ; {all: true} = tout réanalyser.
   *  Contract C1: empty body = resume (only passages without a valid result); {all: true} = re-analyse everything. */
  analyze: (id: string, opts: { all?: boolean } = {}) =>
    json<DocumentSummary>("POST", `/documents/${encodeURIComponent(id)}/analyze`, opts.all ? { all: true } : {}),
  cancel: (id: string) => json<DocumentSummary>("POST", `/documents/${encodeURIComponent(id)}/cancel`, {}),
  decide: (id: string, sectionId: string, decision: Decision, note?: string | null) =>
    json<DocumentDetail>("POST", `/documents/${encodeURIComponent(id)}/decisions`, {
      section_id: sectionId,
      decision,
      ...(note !== undefined ? { note } : {}),
    }),
  applyRecommendations: (id: string) =>
    json<DocumentDetail>("POST", `/documents/${encodeURIComponent(id)}/apply-recommendations`, {}),
  /** Le serveur ajoute l'extension de son propre nom de fichier si le chemin ne l'a pas (« file » : .docx, .xlsx…).
   *  The server appends the extension of its own file name when the path lacks it. */
  exportTo: (id: string, format: ExportFormat, path: string) =>
    json<{ path: string }>("POST", `/documents/${encodeURIComponent(id)}/export`, { format, path }),
  /** `ext` : extension du fichier rendu (« file » : celle du format du document), pour le nom de secours.
   *  `ext`: extension of the returned file ("file": the document format's), for the fallback name. */
  exportDownload: async (id: string, format: ExportFormat, ext: string = format): Promise<Download> => {
    const res = await raw("POST", `/documents/${encodeURIComponent(id)}/export`, { format });
    return { blob: await res.blob(), filename: dispositionName(res.headers.get("Content-Disposition"), `document.${ext}`) };
  },
  deleteDocument: (id: string) => json<void>("DELETE", `/documents/${encodeURIComponent(id)}`),
  deleteAll: () => json<{ deleted: number }>("DELETE", "/documents", undefined, { confirm: "TOUT-EFFACER" }),

  journal: (limit = 200, offset = 0) => json<{ items: JournalEntry[] }>("GET", "/journal", undefined, { limit, offset }),
  journalCsv: async (): Promise<Download> => {
    const res = await raw("GET", "/journal.csv");
    return { blob: await res.blob(), filename: dispositionName(res.headers.get("Content-Disposition"), "registre-gardien-rgpd.csv") };
  },

  llm: () => json<LlmStatus>("GET", "/llm"),
  llmStart: () => json<LlmStatus>("POST", "/llm/start", {}),
  llmStop: () => json<LlmStatus>("POST", "/llm/stop", {}),
  models: () => json<ModelsStatus>("GET", "/models"),
  downloadModel: (key: string) => json<ModelsStatus>("POST", "/models/download", { key }),
  cancelDownload: () => json<ModelsStatus>("POST", "/models/cancel", {}),
  importModel: (path: string) => json<ModelsStatus>("POST", "/models/import", { path }),

  feedbackTemplates: (lang: string) => json<FeedbackTemplates>("GET", "/feedback/templates", undefined, { lang }),
  feedbackCheck: (template: string, fields: Record<string, string>) =>
    json<FeedbackCheck>("POST", "/feedback/check", { template, fields }),
  feedbackUrl: (template: string, fields: Record<string, string>) =>
    json<FeedbackUrl>("POST", "/feedback/url", { template, fields }),

  claude: () => json<ClaudeStatus>("GET", "/claude"),
  claudeConnect: () => json<ClaudeStatus>("POST", "/claude/connect", {}),
  claudeDisconnect: () => json<ClaudeStatus>("POST", "/claude/disconnect", {}),
};

/** Enregistre un fichier par le navigateur (hors fenêtre native) / save a file through the browser. */
export function saveBlob({ blob, filename }: Download): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.rel = "noopener";
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 30_000);
}

/* --- Flux d'événements avec reconnexion / event stream with reconnection ------------------------------------- */

export type StreamState = "connecting" | "open" | "lost";

/** SSE /api/events : reconnexion avec attente croissante (1 s → 30 s) / SSE with exponential backoff (1 s → 30 s). */
export class EventStream {
  private es: EventSource | null = null;
  private attempt = 0;
  private timer: number | null = null;
  private stopped = false;
  private everOpened = false;
  private readonly onEvent: (event: ServerEvent) => void;
  private readonly onState: (state: StreamState, retryInMs: number | null, reconnected: boolean) => void;

  constructor(
    onEvent: (event: ServerEvent) => void,
    onState: (state: StreamState, retryInMs: number | null, reconnected: boolean) => void,
  ) {
    this.onEvent = onEvent;
    this.onState = onState;
  }

  start(): void {
    this.stopped = false;
    this.connect();
  }

  stop(): void {
    this.stopped = true;
    if (this.timer !== null) window.clearTimeout(this.timer);
    this.timer = null;
    this.es?.close();
    this.es = null;
  }

  private connect(): void {
    if (this.stopped) return;
    this.onState("connecting", null, false);
    const es = new EventSource(apiUrl("/events"), { withCredentials: false });
    this.es = es;
    es.onopen = () => {
      const reconnected = this.everOpened;
      this.everOpened = true;
      this.attempt = 0;
      this.onState("open", null, reconnected);
    };
    const handle = (type: string | null) => (msg: MessageEvent<string>) => {
      try {
        const data = JSON.parse(msg.data) as Record<string, unknown>;
        if (type && !data.type) data.type = type;
        if (typeof data.type === "string") this.onEvent(data as unknown as ServerEvent);
      } catch {
        /* message illisible ignoré / unreadable message ignored */
      }
    };
    es.onmessage = handle(null);
    for (const t of SERVER_EVENT_TYPES) es.addEventListener(t, handle(t) as EventListener);
    es.onerror = () => {
      es.close();
      if (this.es === es) this.es = null;
      if (this.stopped) return;
      const delay = Math.min(30_000, 1000 * 2 ** this.attempt) + Math.floor(Math.random() * 400);
      this.attempt = Math.min(this.attempt + 1, 6);
      this.onState("lost", delay, false);
      this.timer = window.setTimeout(() => this.connect(), delay);
    };
  }
}

/* --- Pont natif pywebview / pywebview native bridge -------------------------------------------------------- */

/** Filtre de la boîte de choix : documents, ou modèle .gguf en premier / picker filter: documents, or the .gguf first. */
export type PickKind = "documents" | "model";

interface PywebviewApi {
  pickFiles?: (kind?: PickKind) => Promise<string[] | null>;
  saveFile?: (defaultName: string, format: string) => Promise<string | null>;
  openExternal?: (url: string) => Promise<boolean>;
  revealInExplorer?: (path: string) => Promise<boolean | void>;
}

declare global {
  interface Window {
    pywebview?: { api?: PywebviewApi };
  }
}

const EXTERNAL_ALLOWED = ["https://github.com/", "https://huggingface.co/OVHaiLLM/"];

function bridge(): PywebviewApi | null {
  return window.pywebview?.api ?? null;
}

let readyPromise: Promise<boolean> | null = null;

/** Fonctions de la fenêtre de bureau, avec repli navigateur / desktop window helpers, with browser fallbacks. */
export const native = {
  /** Vrai dans la fenêtre de l'application / true inside the desktop window. */
  available(): boolean {
    return bridge() !== null;
  },

  /** Attend le pont (événement pywebviewready), au plus `timeoutMs` / waits for the bridge. */
  whenReady(timeoutMs = 1200): Promise<boolean> {
    if (bridge()) return Promise.resolve(true);
    if (!readyPromise) {
      readyPromise = new Promise<boolean>((resolve) => {
        const done = () => resolve(bridge() !== null);
        window.addEventListener("pywebviewready", done, { once: true });
        window.setTimeout(done, timeoutMs);
      });
    }
    return readyPromise;
  },

  /** Chemins choisis, ou null hors fenêtre native (alors : <input type=file>) / chosen paths, or null in a browser. */
  async pickFiles(kind: PickKind = "documents"): Promise<string[] | null> {
    const b = bridge();
    if (!b?.pickFiles) return null;
    const paths = await b.pickFiles(kind);
    return Array.isArray(paths) ? paths : [];
  },

  /** Chemin d'enregistrement choisi ; undefined = pas de pont (téléchargement navigateur) / save path; undefined = no bridge. */
  async saveFile(defaultName: string, format: string): Promise<string | null | undefined> {
    const b = bridge();
    if (!b?.saveFile) return undefined;
    return (await b.saveFile(defaultName, format)) ?? null;
  },

  /** Ouvre une page GitHub ou Hugging Face autorisée dans le navigateur / opens an allowed page in the browser. */
  async openExternal(url: string): Promise<boolean> {
    if (!EXTERNAL_ALLOWED.some((p) => url.startsWith(p))) return false;
    const b = bridge();
    if (b?.openExternal) return Boolean(await b.openExternal(url));
    // Avec noopener, window.open rend toujours null : on ne peut pas savoir si l'onglet s'est ouvert.
    // With noopener window.open always returns null: whether the tab opened cannot be known.
    window.open(url, "_blank", "noopener,noreferrer");
    return true;
  },

  async revealInExplorer(path: string): Promise<boolean> {
    const b = bridge();
    if (!b?.revealInExplorer) return false;
    await b.revealInExplorer(path);
    return true;
  },
};
