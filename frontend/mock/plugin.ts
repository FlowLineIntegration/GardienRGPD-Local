/* API FICTIVE pour `npm run dev:mock` : sert /api/* depuis des données inventées, avec événements SSE en direct
   (analyse qui avance, téléchargement du modèle, compteurs réseau). Uniquement en développement (apply: "serve").
   FICTITIOUS API for `npm run dev:mock`: serves /api/* from invented data, with live SSE events. Dev only.
   Scénario : ?mock=<nom> dans l'adresse de la page (default · empty · first · nomodel · download · stale · mixed ·
   verifying · noacl).
   stale : l'entrée de Claude Desktop ne lance plus l'application ; mixed : une configuration de Claude Desktop
   connectée, une autre périmée ; verifying : empreinte du modèle en cours de vérification, finie au bout de 4 s
   (événement models.verified) ; noacl : mode portable sur un support exFAT, avertissement storage.warning (C11).
   GET /api/__mock/reset?__mock=<nom> remet un scénario à zéro (captures d'écran reproductibles). */

import type { Plugin } from "vite";
import type {
  ClaudeConfigState,
  Decision,
  DocumentDetail,
  DocumentSummary,
  DownloadStatus,
  FileExport,
  ImportError,
  JournalEntry,
  LlmStatus,
  ModelsStatus,
  Section,
  ServerEvent,
  Settings,
  Status,
} from "../src/api/types";
import {
  CATEGORIES,
  DEMO1,
  DEMO1_VALUES,
  DEMO10,
  DEMO10_TRUTH,
  DEMO2,
  DEMO3,
  DEMO4,
  DEMO6,
  DISABLEABLE,
  ENGINE_LABELS,
  EVALUATION,
  FEEDBACK,
  GITHUB_NOTICE,
  LEVELS,
  buildFinal,
  buildSections,
  cue,
  demoJournal,
  entitiesOf,
  f,
  gapsOf,
  levelOf,
  originalOf,
  pendingOf,
  recommendOf,
  type SecSpec,
} from "./data.ts";

/** Extensions acceptées par l'import fictif (comme engine.SUPPORTED_EXTENSIONS ; .doc, .ppt… lus par leur contenu,
 *  addendum A2) / accepted by the mock import (like the engine's; old Office files read by their content). */
const SUPPORTED = /\.(pdf|docx|docm|dotx|dotm|doc|dot|pptx|pptm|ppsx|potx|ppt|pps|pot|odt|ott|fodt|odp|otp|fodp|odg|otg|rtf|html?|xhtml|eml|mht|mhtml|msg|txt|text|md|markdown|xlsx|xlsm|xls|xlsb|ods|ots|csv|tsv)$/i;

/* Types minimaux de Node (sans @types/node) / minimal Node types (no @types/node dependency). */
interface Req {
  method?: string;
  url?: string;
  headers: Record<string, string | string[] | undefined>;
  on(event: "data", cb: (chunk: Uint8Array) => void): void;
  on(event: "end" | "close", cb: () => void): void;
}
interface Res {
  statusCode: number;
  setHeader(name: string, value: string): void;
  write(chunk: string): boolean;
  end(chunk?: string | Uint8Array): void;
  on(event: "close", cb: () => void): void;
  flushHeaders?: () => void;
}

const MODEL = {
  key: "olala-mini-q5",
  file: "Olala-v1.0-mini-7A1B-q5_k_m.gguf",
  quant: "Q5_K_M",
  size: 5_990_551_040,
  sha256: "ed353d2632c406be9ca2022b35e4c13049d6f8f7390b1c1bb61d6a7d6b971860",
};
const CATALOG = [
  { key: "olala-mini-q5", file: MODEL.file, size: 5_990_551_040, quant: "Q5_K_M", label_fr: "Olala mini, 5 bits (6,0 Go) — recommandé", label_en: "Olala mini, 5-bit (6.0 GB) — recommended" },
  { key: "olala-mini-q6", file: "Olala-v1.0-mini-7A1B-q6_k.gguf", size: 6_306_979_040, quant: "Q6_K", label_fr: "Olala mini, 6 bits (6,3 Go)", label_en: "Olala mini, 6-bit (6.3 GB)" },
  { key: "olala-mini-q8", file: "Olala-v1.0-mini-7A1B-q8_0-safe2.gguf", size: 6_876_038_592, quant: "Q8_0-safe2", label_fr: "Olala mini, 8 bits (6,9 Go) — qualité maximale", label_en: "Olala mini, 8-bit (6.9 GB) — best quality" },
];
const DATA_DIR = "C:\\Users\\exemple\\AppData\\Local\\GardienRGPD";
const PORTABLE_DATA_DIR = "E:\\GardienRGPD\\donnees";
/** Contrat C16 : dossier des modèles (models.dir) ; en mode portable (C12), « models » à côté de GardienRGPD.exe.
 *  Contract C16: models folder; in portable mode, "models" next to GardienRGPD.exe. */
const MODELS_DIR = `${DATA_DIR}\\models`;
const PORTABLE_MODELS_DIR = "E:\\GardienRGPD\\models";
const CLAUDE_EXE = "C:\\Program Files\\GardienRGPD\\GardienRGPD-mcp.exe";
const CLAUDE_CONFIG = "C:\\Users\\exemple\\AppData\\Local\\Claude-Data\\claude_pzs8sxrjxfjjc\\claude_desktop_config.json";
const CLAUDE_CONFIG_2 = "C:\\Users\\exemple\\AppData\\Roaming\\Claude\\claude_desktop_config.json";

/** Même texte que config.NO_ACL_WARNING (src/gardien/config.py), comparé caractère par caractère par
 *  tests/test_frontend_mock_sync.py / same text as the server's warning, compared character by character. */
const NO_ACL_WARNING = {
  code: "no_acl",
  fr:
    "Ce support (FAT ou exFAT) ne garde pas les droits d’accès de Windows\u202f: d’autres personnes peuvent ouvrir le dossier des données. " +
    "Le contenu et le titre des documents, ainsi que vos listes de mots toujours ou jamais masqués, y restent chiffrés pour votre session Windows, " +
    "mais pas les réglages ni le registre des actions (qui ne contient aucun texte des documents). " +
    "Pour mieux les protéger, utilisez un support formaté en NTFS.",
  en:
    "This drive (FAT or exFAT) does not keep Windows access rights: other people can open the data folder. " +
    "Document contents and titles, and your lists of words always or never masked, stay encrypted there for your Windows session, " +
    "but the settings and the action journal (which holds no document text) do not. " +
    "For better protection, use an NTFS-formatted drive.",
};

/** Espace fine insécable (U+202F), écrite par son code pour rester visible / narrow no-break space, by its code. */
const NNBSP = String.fromCodePoint(0x202f);

/** Contrat C15 : même texte que engine.TABULAR_WARNING (src/gardien/engine.py), joint aux remarques de lecture d'un
 *  tableur ; comparé par tests/test_frontend_mock_sync.py / same text as the server's spreadsheet warning. */
const TABULAR_WARNING =
  `Tableur${NNBSP}: identifiants masqués cellule par cellule${NNBSP}; la vue «${NNBSP}Original${NNBSP}» n’existe pas pour ce format / ` +
  `Spreadsheet: identifiers masked cell by cell; the "Original" view does not exist for this format`;

/** Même texte que samefmt.reason("older_document") (src/gardien/samefmt/errors.py), comparé caractère par caractère
 *  par tests/test_frontend_mock_sync.py / same text as the server's reason, compared character by character. */
const OLDER_DOCUMENT = {
  code: "older_document",
  fr: `Document ajouté avant cette version de Gardien${NNBSP}: ajoutez-le de nouveau pour obtenir le fichier avec sa mise en page.`,
  en: "Document added before this version of Gardien: add it again to get the file with its layout.",
};

/** Contrat « preparing » : mêmes textes que samefmt.reason("file_preparing") et samefmt.reason("file_interrupted")
 *  (src/gardien/samefmt/errors.py), comparés par tests/test_frontend_mock_sync.py dès que le serveur les porte.
 *  Same texts as the server's file_preparing and file_interrupted reasons, compared once the server has them. */
const FILE_PREPARING = {
  code: "file_preparing",
  fr: `Le fichier est encore en préparation${NNBSP}; réessayez dans un instant.`,
  en: "The file is still being prepared; try again in a moment.",
};
const FILE_INTERRUPTED = {
  code: "file_interrupted",
  fr: "La préparation du fichier a été interrompue (Gardien a été fermé). Ajoutez de nouveau le document pour obtenir le fichier.",
  en: "Preparing the file was interrupted (Gardien was closed). Add the document again to get the file.",
};
/** Erreur d'export file_final_failed (contrat partagé) : elle ne nomme que des exports que le menu montre. Texte du
 *  serveur pour la raison file_positions (pipeline._file_final_failed), comparé par tests/test_frontend_mock_sync.py.
 *  The file_final_failed export error (shared contract): it only names exports the menu shows. The server's text for
 *  the file_positions reason, compared by the mock sync test. */
const FILE_FINAL_FAILED = {
  code: "file_final_failed",
  fr:
    `La version finale n’a pas pu être recréée dans ce format${NNBSP}: Les identifiants masqués n’ont pas pu être ` +
    "replacés dans le fichier. Exportez plutôt la version texte seul (Word ou PDF).",
  en:
    "The final version could not be rebuilt in this format: The masked identifiers could not be put back into the " +
    "file. Export the text-only version instead (Word or PDF).",
};

/** Fichier dans le format du document, par extension source (samefmt.types.FAMILY) : extension produite, et faux
 *  pour un classeur ancien rendu en valeurs seulement. / Same-format output by source extension (the server's
 *  FAMILY table): the output extension, and false for an old workbook written as values only. */
const SAME_FORMAT: Record<string, [string, boolean]> = {
  docx: ["docx", true], docm: ["docx", true], dotx: ["docx", true], dotm: ["docx", true],
  pptx: ["pptx", true], pptm: ["pptx", true], ppsx: ["pptx", true], potx: ["pptx", true],
  odt: ["odt", true], ott: ["odt", true], odp: ["odp", true], otp: ["odp", true],
  xlsx: ["xlsx", true], xlsm: ["xlsx", true], ods: ["ods", true], ots: ["ods", true],
  csv: ["csv", true], tsv: ["tsv", true], xls: ["xlsx", false], xlsb: ["xlsx", false],
};
/** Texte, Markdown et texte collé : les exports .md et .txt sont déjà leur format (aucun Word en texte seul).
 *  Text, Markdown and pasted text: the .md and .txt exports already are their format (no text-only Word). */
const PLAIN_KINDS = /^(txt|text|md|markdown|paste)$/i;

/** file_export d'un document prêt, comme Pipeline.detail() / file_export of a ready document, like the server. */
function fileExportFor(kind: string, md: string, removed: Record<string, number> = { properties: 1 }): FileExport {
  const text_pdf = md.trim() !== "";
  const same = SAME_FORMAT[kind.toLowerCase()];
  if (same) return { state: "ready", ext: same[0] as FileExport["ext"], layout: same[1], removed, reason: null, text_docx: false, text_pdf };
  return { state: "none", ext: null, layout: false, removed: {}, reason: null, text_docx: !PLAIN_KINDS.test(kind), text_pdf };
}

/** Rien tant que le document n'est pas prêt / nothing while the document is not ready. */
const NO_FILE: FileExport = { state: "none", ext: null, layout: false, removed: {}, reason: null, text_docx: false, text_pdf: false };

/** Contrat « preparing » : le fichier se construit après « ready », par un travailleur de fond ; seul le format visé
 *  est dit. Null si le format n'a pas de fichier dans son format. / The file is built after "ready" by a background
 *  worker; only the target format is told. Null when the format has no same-format file. */
function preparingFor(kind: string, md: string): FileExport | null {
  const same = SAME_FORMAT[kind.toLowerCase()];
  if (!same) return null;
  return { state: "preparing", ext: same[0] as FileExport["ext"], layout: same[1], removed: {}, reason: null, text_docx: false, text_pdf: md.trim() !== "" };
}

/** Durée de préparation du fichier d'un document ajouté dans la maquette (un grand classeur prend 10 s et plus).
 *  How long an imported document's file takes to prepare in the mock (a large workbook takes 10 s or more). */
const PREPARE_MS = 6000;

/** Types MIME des exports (samefmt.MIME, report.py) / MIME types of the exports. */
const EXPORT_MIME: Record<string, string> = {
  md: "text/markdown; charset=utf-8",
  txt: "text/plain; charset=utf-8",
  html: "text/html; charset=utf-8",
  json: "application/json",
  docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  pptx: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
  xlsx: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  odt: "application/vnd.oasis.opendocument.text",
  odp: "application/vnd.oasis.opendocument.presentation",
  ods: "application/vnd.oasis.opendocument.spreadsheet",
  csv: "text/csv",
  tsv: "text/tab-separated-values",
  pdf: "application/pdf",
};
/** report.EXPORT_FORMATS. */
const EXPORT_FORMATS = ["md", "txt", "html", "json", "file", "docx", "pdf"];

const iso =(msAgo: number) => new Date(Date.now() - msAgo).toISOString();
const H = 3600_000;

/** Contrat C1 : le résumé porte l'état de l'analyse / the summary carries the analysis state. */
function sync(d: DocumentDetail): DocumentDetail {
  const gaps = gapsOf(d.sections);
  d.analysis.failed = gaps.failed;
  d.analysis.missing = gaps.missing;
  d.analysis_state = d.status === "queued" ? "queued" : d.status === "analyzing" ? "running" : d.analysis.state;
  return d;
}

function summary(d: DocumentDetail): DocumentSummary {
  const { settings: _s, entities: _e, explain: _x, warnings: _w, dropped: _d, tabular: _t, protected_markdown: _p, final_markdown: _f, final_counts: _c, sections: _sec, analysis: _a, file_export: _fe, export_title: _et, ...rest } = sync(d);
  return rest;
}

/** Résultat fictif d'un passage : la vérité du document si elle existe, sinon quelques règles.
 *  Fictitious result for one passage: the document's truth when known, else a few rules. */
function ruleResult(s: Section): SecSpec {
  if (s.text.includes("diabète")) return { text: s.text, findings: [f("SANTE", "Mon diabète est suivi", "Maladie chronique d’une personne.")] };
  const injury = "un arrêt de travail de trois semaines après une chute";
  if (s.text.includes(injury)) return { text: s.text, findings: [f("SANTE", injury, "Arrêt de travail lié à une blessure.")] };
  if (s.text.includes("arrêt de travail")) return { text: s.text, findings: [f("SANTE", "arrêt de travail", "Arrêt de travail d’une personne.")] };
  return { text: s.text };
}

/** Passage remis « à analyser » : seuls ses indices lexicaux restent / passage reset for analysis: cues only. */
function resetSection(s: Section): Section {
  const cues = s.findings.filter((x) => x.source === "indice");
  return { ...s, analyzed: false, ok: true, findings: cues, level: cues.length ? "faible" : null, recommended: cues.length ? "keep" : null };
}

interface DocInit {
  id: string;
  title: string;
  kind: string;
  source?: "app" | "claude" | "paste";
  hoursAgo: number;
  size: number;
  pages?: number | null;
  specs: SecSpec[];
  status: DocumentDetail["status"];
  original?: boolean;
  /** Contrat C20 : tableur (pas de vue « Original ») / spreadsheet (no "Original" view). */
  tabular?: boolean;
  values?: Record<string, string>;
  durationMs?: number;
  /** Fichier dans le format du document (sinon déduit de `kind`) / same-format file (else derived from `kind`). */
  fileExport?: FileExport;
  /** Titre public des exports (C10 ; sinon le titre) / public title of the exports (else the title). */
  exportTitle?: string;
}

/** Extensions lues comme un tableur (engine.SPREADSHEET_EXTENSIONS ; .ots, modèle OpenDocument, lu comme .ods,
 *  addendum A2) / spreadsheet extensions (.ots, an OpenDocument template, read as .ods). */
const SPREADSHEET = /^(xlsx|xlsm|xls|xlsb|ods|ots|csv|tsv)$/i;

class World {
  readonly name: string;
  settings: Settings;
  docs = new Map<string, DocumentDetail>();
  originals = new Map<string, ReturnType<typeof originalOf>>();
  journal: JournalEntry[] = [];
  llm: LlmStatus;
  models: ModelsStatus;
  network = { guard: true, blocked: 3, outbound: 0, allowed_sessions: 0 };
  clients = new Set<Res>();
  timers: ReturnType<typeof setInterval>[] = [];
  /** Passages (rangs) à analyser, révélés peu à peu / passage indices to analyse, revealed step by step. */
  queues = new Map<string, number[]>();
  /** Résultats complets connus d'un document / full known results of a document. */
  truth = new Map<string, SecSpec[]>();
  /** Statut d'avant l'analyse, rendu en cas d'arrêt sans résultat / status before the analysis. */
  before = new Map<string, DocumentDetail["status"]>();
  /** Documents dont la version finale ne peut pas être recréée dans leur format (409 file_final_failed).
   *  Documents whose final version cannot be rebuilt in their format. */
  finalFails = new Set<string>();
  seq = 1;
  claude: {
    desktop: { found: boolean; configs: { path: string; connected: boolean; state: ClaudeConfigState }[] };
    code: { command: string };
    mcp_exe: string;
  };

  constructor(name: string) {
    this.name = name;
    const empty = name === "empty" || name === "first";
    const noModel = empty || name === "nomodel" || name === "download";
    this.settings = {
      mode: "fort",
      disable: [],
      countries: ["FR"],
      always_mask: [{ label: "ORGANISATION", terms: ["Projet Hirondelle"] }],
      never_mask: ["Saint-Malo"],
      model_key: MODEL.key,
      low_memory: "auto",
      auto_analyze: true,
      keep_original: true,
      retention_days: 30,
      theme: "system",
      text_size: "normal",
      language: "fr",
      onboarding_done: name !== "first",
    };
    this.llm = {
      state: noModel ? "missing_model" : "ready",
      model: noModel ? null : MODEL,
      low_memory: false,
      threads: 8,
      parallel: 2,
      ctx: 16384,
      pid: noModel ? null : 4242,
      port: noModel ? null : 51123,
      error: null,
      rss_mb: noModel ? null : 6150,
    };
    const verifying = name === "verifying";
    const modelsDir = name === "noacl" ? PORTABLE_MODELS_DIR : MODELS_DIR;
    this.models = {
      installed: noModel
        ? []
        : [{ key: MODEL.key, file: MODEL.file, path: `${modelsDir}\\${MODEL.file}`, size: MODEL.size, verified: verifying ? null : true }],
      selected: MODEL.key,
      dir: modelsDir,
      download:
        name === "download"
          ? { state: "running", received: Math.round(MODEL.size * 0.37), total: MODEL.size, speed_bps: 21_400_000, eta_s: 176, error: null, key: MODEL.key, kind: "download" }
          : { state: "idle", received: 0, total: 0, speed_bps: 0, eta_s: null, error: null },
      catalog: CATALOG,
    };
    // « stale » : l'entrée est la nôtre mais ne lance plus l'application (déplacée) / our entry no longer starts the app.
    // « mixed » : une configuration connectée, une autre périmée / one config connected, another one stale.
    const claudeState: ClaudeConfigState = name === "stale" ? "stale" : name === "mixed" ? "connected" : "disconnected";
    const configs: { path: string; connected: boolean; state: ClaudeConfigState }[] = empty
      ? []
      : [{ path: CLAUDE_CONFIG, connected: claudeState === "connected", state: claudeState }];
    if (name === "mixed") configs.push({ path: CLAUDE_CONFIG_2, connected: false, state: "stale" });
    this.claude = {
      desktop: {
        found: !empty,
        configs,
      },
      code: { command: `claude mcp add --transport stdio --scope user gardien-rgpd -- "${CLAUDE_EXE}"` },
      mcp_exe: CLAUDE_EXE,
    };
    if (!empty) this.seed(noModel);
    if (name === "download") this.runDownload();
    if (verifying) {
      // Contrat C7 : fin de la vérification SHA-256 en arrière-plan / end of the background SHA-256 check.
      const timer = setTimeout(() => {
        this.models.installed = this.models.installed.map((m) => ({ ...m, verified: true }));
        this.emit({ type: "models.verified", key: MODEL.key, verified: true });
      }, 4000);
      this.timers.push(timer as unknown as ReturnType<typeof setInterval>);
    }
    // Compteurs réseau toutes les 5 s / network counters every 5 s
    this.timers.push(setInterval(() => this.emit({ type: "network.status", network: { ...this.network } }), 5000));
    this.timers.push(setInterval(() => this.clients.forEach((c) => c.write(": ping\n\n")), 15000));
  }

  dispose() {
    this.timers.forEach((t) => {
      clearInterval(t);
      clearTimeout(t);
    });
    this.clients.forEach((c) => c.end());
  }

  emit(e: ServerEvent) {
    const line = `data: ${JSON.stringify(e)}\n\n`;
    this.clients.forEach((c) => c.write(line));
  }

  add(init: DocInit): DocumentDetail {
    const { md, sections } = buildSections(init.specs);
    const final = buildFinal(sections);
    const analyzed = init.status === "analyzed";
    const gaps = gapsOf(sections);
    const flagged = sections.filter((s) => s.findings.length || (s.level && s.level !== "aucun"));
    const created = iso(init.hoursAgo * H);
    const state = analyzed ? (gaps.failed + gaps.missing ? "partial" : "done") : "none";
    const d: DocumentDetail = {
      id: init.id,
      title: init.title,
      kind: init.kind,
      source: init.source ?? "app",
      created_at: created,
      updated_at: iso(init.hoursAgo * H * 0.9),
      size_bytes: init.size,
      pages: init.pages ?? null,
      chars: md.length,
      status: init.status,
      risk: analyzed ? levelOf(sections.flatMap((s) => s.findings)) : null,
      identifiers_masked: entitiesOf(md).reduce((a, e) => a + e.count, 0),
      sensitive_sections: flagged.length,
      pending_decisions: analyzed ? pendingOf(sections) : 0,
      original_available: init.original ?? true,
      original_expires_at: init.original === false ? null : new Date(Date.parse(created) + 30 * 24 * H).toISOString(),
      error: null,
      progress: null,
      analysis_state: state,
      settings: { mode: "fort", countries: ["FR"] },
      entities: entitiesOf(md),
      explain: [],
      warnings: [],
      dropped: {},
      tabular: init.tabular ?? false,
      protected_markdown: md,
      final_markdown: final.md,
      final_counts: final.counts,
      sections,
      // Construit juste après « ready » (contrat « preparing ») : rien tant que le document se lit (comme le serveur).
      // Built right after "ready": nothing while the document is being read (like the server).
      file_export:
        init.fileExport ??
        (init.status === "converting" || init.status === "anonymizing" || init.status === "error" ? { ...NO_FILE } : fileExportFor(init.kind, md)),
      export_title: init.exportTitle ?? init.title,
      analysis: {
        state,
        done: analyzed ? sections.length - gaps.failed - gaps.missing : 0,
        total: sections.length,
        started_at: analyzed ? iso(init.hoursAgo * H) : null,
        finished_at: analyzed ? iso(init.hoursAgo * H * 0.95) : null,
        duration_ms: analyzed ? init.durationMs ?? 30_000 : null,
        model: analyzed ? MODEL.file : null,
        prompt_version: analyzed ? "risque-1.1" : null,
        failed: gaps.failed,
        missing: gaps.missing,
        cancelled: false,
      },
    };
    this.docs.set(d.id, d);
    if (d.original_available) this.originals.set(d.id, originalOf(md, init.values ?? {}));
    return d;
  }

  seed(noModel: boolean) {
    const d1 = this.add({
      id: "d_demo1",
      title: "Compte-rendu_entretien_annuel_[PERSONNE_1]_2026.docx",
      kind: "docx",
      hoursAgo: 27,
      size: 86_402,
      specs: DEMO1,
      status: "analyzed",
      values: DEMO1_VALUES,
      durationMs: 48_200,
      // Même format : le Word protégé est prêt ; il ne reprend ni les images, ni le commentaire, ni les propriétés.
      // Same format: the protected Word file is ready, without the images, the comment and the file properties.
      fileExport: { state: "ready", ext: "docx", layout: true, removed: { images: 2, comments: 1, properties: 1 }, reason: null, text_docx: false, text_pdf: true },
    });
    d1.warnings = [];

    // En cours d'analyse : la moitié des passages lus, la suite arrive par événements / analysis in progress.
    const half = DEMO2.map((s, i) => (i < 3 ? s : { ...s, analyzed: false, findings: [], level: null, recommended: null }));
    const d2 = this.add({
      id: "d_demo2",
      title: "Relance_loyers_[PERSONNE_1]_octobre.pdf",
      kind: "pdf",
      hoursAgo: 0.43,
      size: 48_213,
      pages: 2,
      specs: half,
      status: noModel ? "ready" : "analyzing",
      values: { PERSONNE_1: "Sophie Durand", PERSONNE_2: "Paul Girard", ADRESSE_1: "8 allée des Tilleuls, 44000 Nantes", ADRESSE_2: "Rezé", ADRESSE_3: "3 quai de la Fosse, 44000 Nantes", IDENTIFIANT_1: "BAIL-2021-0457", TEL_1: "02 40 00 00 00", ORGANISATION_1: "Habitat Exemple" },
    });
    this.truth.set("d_demo2", DEMO2);
    if (noModel) {
      d2.sections = d2.sections.map((s) => ({ ...s, analyzed: false, findings: [], level: null, recommended: null }));
      d2.sections[1] = { ...d2.sections[1], findings: [cue("FINANCES", "impayés")], level: "faible", recommended: "keep" };
      d2.analysis = { ...d2.analysis, state: "unavailable" };
    } else {
      d2.analysis = { ...d2.analysis, state: "running", done: 3, total: DEMO2.length, started_at: iso(60_000) };
      d2.progress = { done: 3, total: DEMO2.length };
      this.before.set("d_demo2", "ready");
      this.queues.set("d_demo2", [3, 4, 5]);
      this.runAnalysis("d_demo2", 5000);
    }

    // Analyse arrêtée après deux passages, un en échec : état « partial » (contrat C1).
    // Analysis stopped after two passages, one failed: "partial" state (contract C1).
    const d10 = this.add({
      id: "d_demo10",
      title: "Signalement_RH_[PERSONNE_1].docx",
      kind: "docx",
      hoursAgo: 0.2,
      size: 24_610,
      specs: DEMO10,
      status: "analyzed",
      values: { PERSONNE_1: "Bruno Garnier", PERSONNE_2: "Lucie Perrin", ADRESSE_1: "Villeurbanne", DATE_1: "9 décembre 2026" },
      durationMs: 14_200,
      // Ajouté avant cette version : pas de fichier avec sa mise en page, le Word et le PDF en texte seul restent.
      // Added before this version: no file with its layout; the text-only Word and PDF files remain.
      fileExport: { state: "unavailable", ext: null, layout: false, removed: {}, reason: { ...OLDER_DOCUMENT }, text_docx: true, text_pdf: true },
    });
    d10.analysis.cancelled = true;
    d10.analysis.done = 2;
    d10.risk = "eleve";
    d10.pending_decisions = pendingOf(d10.sections);
    this.truth.set("d_demo10", DEMO10_TRUTH);

    this.add({
      id: "d_demo3",
      title: "Courrier pour la mutuelle",
      kind: "paste",
      source: "paste",
      hoursAgo: 0.75,
      size: 412,
      specs: DEMO3,
      status: "ready",
      values: { PERSONNE_1: "Jeanne Roux", PERSONNE_2: "Henri Blanc", TEL_1: "06 00 00 00 00", EMAIL_1: "jeanne.roux@exemple.fr", IDENTIFIANT_1: "ADH-778812" },
    }).analysis.state = noModel ? "unavailable" : "none";

    this.add({
      id: "d_demo4",
      title: "Liste_adhérents_club_2026.xlsx",
      kind: "xlsx",
      hoursAgo: 2.4,
      size: 18_770,
      specs: DEMO4,
      status: "analyzed",
      // Contrat C20 : tableur, sans vue « Original » ; sa remarque C15 est montrée dans la langue de l'interface.
      // Contract C20: a spreadsheet, no "Original" view; its C15 note is shown in the UI language.
      original: false,
      tabular: true,
      durationMs: 9_400,
      fileExport: { state: "ready", ext: "xlsx", layout: true, removed: { formulas: 4, rules: 2, properties: 1 }, reason: null, text_docx: false, text_pdf: true },
    }).warnings = [TABULAR_WARNING];

    // Ancien classeur .xls : un .xlsx de valeurs seulement, sans la mise en page (contrat, famille « values »).
    // Old .xls workbook: a values-only .xlsx, without the layout ("values" family).
    this.add({
      id: "d_demo11",
      title: "Cotisations_adhérents_2025.xls",
      kind: "xls",
      hoursAgo: 3.1,
      size: 41_984,
      specs: [
        {
          text: "## Feuille 1\n\n| Nom | Adresse | Cotisation |\n| --- | --- | --- |\n| [PERSONNE_1] | [ADRESSE_1] | 45 € |\n| [PERSONNE_2] | [ADRESSE_2] | 45 € |",
        },
      ],
      status: "analyzed",
      original: false,
      tabular: true,
      durationMs: 4_800,
      fileExport: { state: "ready", ext: "xlsx", layout: false, removed: { formulas: 1, formatting: 1, properties: 1 }, reason: null, text_docx: false, text_pdf: true },
    }).warnings = [TABULAR_WARNING];

    const d5 = this.add({ id: "d_demo5", title: "Contrat_bail_scanné.pdf", kind: "pdf", hoursAgo: 30, size: 1_906_880, specs: [], status: "error", original: false });
    d5.error = {
      code: "encrypted_document",
      fr: "Ce PDF est protégé par un mot de passe. Ouvrez-le, enregistrez une copie sans mot de passe, puis recommencez.",
      en: "This PDF is password-protected. Open it, save a copy without a password, then try again.",
    };

    const d6 = this.add({
      id: "d_demo6",
      title: "Notes_réunion_comité_[DATE_1].md",
      kind: "md",
      source: "claude",
      hoursAgo: 5.3,
      size: 1_204,
      specs: DEMO6,
      status: "analyzed",
      values: { PERSONNE_1: "Luc Moreau", PERSONNE_2: "Inès Faure", PERSONNE_3: "Hugo Petit", PERSONNE_4: "Karim Benali", PERSONNE_5: "Nathalie Simon", DATE_1: "3 décembre 2026" },
      durationMs: 21_300,
    });
    // Contrat C8 : la nouvelle analyse demandée a échoué partout ; l'état reste « done », l'erreur est montrée.
    // Contract C8: the requested re-analysis failed everywhere; the state stays "done", the error is shown.
    d6.analysis.error = World.RERUN_FAILED;

    const d7 = this.add({
      id: "d_demo7",
      title: "Présentation du projet de réorganisation des équipes de maintenance et de la logistique — version de travail pour le comité de direction du [DATE_1].pptx",
      kind: "pptx",
      hoursAgo: 0.9,
      size: 2_418_330,
      specs: [],
      status: "converting",
      original: false,
    });
    d7.protected_markdown = "";

    this.add({
      id: "d_demo8",
      title: "Lettre_banque_[PERSONNE_1].odt",
      kind: "odt",
      hoursAgo: 52,
      size: 22_908,
      specs: [
        { text: "Madame, Monsieur,\n\nSuite à notre rendez-vous du [DATE_1], je vous confirme ma demande de report de l’échéance de décembre.", findings: [f("FINANCES", "ma demande de report de l’échéance de décembre", "Difficulté de paiement d’une personne.")], recommended: "mask_excerpts", decision: "mask_excerpts" },
        { text: "Je reste joignable au [TEL_1].\n\n[PERSONNE_1]" },
      ],
      status: "analyzed",
      values: { PERSONNE_1: "Alain Mercier", DATE_1: "2 octobre 2026", TEL_1: "05 56 00 00 00" },
      fileExport: { state: "ready", ext: "odt", layout: true, removed: { fields: 2, properties: 1 }, reason: null, text_docx: false, text_pdf: true },
    });
    // Sa version finale ne peut pas être recréée en .odt : l'erreur offre le Word en texte seul, d'un clic.
    // Its final version cannot be rebuilt as .odt: the error offers the text-only Word file in one click.
    this.finalFails.add("d_demo8");

    // Grand classeur ajouté à l'instant : son fichier se prépare encore (contrat « preparing ») ; prêt une minute
    // après le démarrage de la maquette. / Large workbook just added: its file is still being prepared; ready a
    // minute after the mock starts.
    const d12 = this.add({
      id: "d_demo12",
      title: "Inventaire_prêts_matériel_2026.xlsx",
      kind: "xlsx",
      hoursAgo: 0.01,
      size: 4_812_330,
      specs: [
        {
          text: "## Feuille : Prêts\n\n| Emprunteur | Matériel | Date de retour |\n| --- | --- | --- |\n| [PERSONNE_1] | Ordinateur portable 14 | [DATE_1] |\n| [PERSONNE_2] | Vidéoprojecteur | [DATE_2] |",
        },
      ],
      status: "ready",
      original: false,
      tabular: true,
      values: { PERSONNE_1: "Camille Fictive", PERSONNE_2: "Laurent Exemple", DATE_1: "12 janvier 2027", DATE_2: "3 février 2027" },
      fileExport: { state: "preparing", ext: "xlsx", layout: true, removed: {}, reason: null, text_docx: false, text_pdf: true },
    });
    d12.warnings = [TABULAR_WARNING];
    const prepared = setTimeout(() => {
      d12.file_export = fileExportFor("xlsx", d12.protected_markdown, { formulas: 12, properties: 1 });
    }, 60_000);
    this.timers.push(prepared as unknown as ReturnType<typeof setInterval>);

    // Gardien fermé pendant la préparation : indisponible, avec sa raison ; le Word et le PDF en texte seul restent.
    // Gardien closed while preparing: unavailable, with its reason; the text-only Word and PDF files remain.
    this.add({
      id: "d_demo13",
      title: "Planning_astreintes_équipe_technique.pptx",
      kind: "pptx",
      hoursAgo: 6.2,
      size: 1_204_771,
      specs: [{ text: "# Astreintes de janvier\n\nSemaine 1 : [PERSONNE_1] (joignable au [TEL_1]).\n\nSemaine 2 : [PERSONNE_2]." }],
      status: "analyzed",
      values: { PERSONNE_1: "Camille Fictive", PERSONNE_2: "Laurent Exemple", TEL_1: "06 98 76 54 32" },
      durationMs: 3_900,
      fileExport: { state: "unavailable", ext: null, layout: false, removed: {}, reason: { ...FILE_INTERRUPTED }, text_docx: true, text_pdf: true },
    });

    this.add({
      id: "d_demo9",
      title: "Procès-verbal_assemblée_générale_copropriété.pdf",
      kind: "pdf",
      hoursAgo: 120,
      size: 312_554,
      pages: 6,
      specs: [
        { text: "# Assemblée générale du syndicat des copropriétaires\n\nLa séance est ouverte à 18 h 30 sous la présidence de [PERSONNE_1].", page: 1 },
        { text: "Le budget prévisionnel est adopté à l’unanimité. La santé financière de la copropriété est jugée bonne.", page: 2 },
      ],
      status: "analyzed",
      values: { PERSONNE_1: "Marie Lambert" },
    });

    const titles: Record<string, string> = {};
    this.docs.forEach((d) => (titles[d.id] = d.title));
    titles.d_gone1 = "Note_interne_[PERSONNE_1].docx";
    titles.d_gone2 = "Rapport_annuel_2019.doc";
    this.journal = demoJournal(Date.now(), titles);
  }

  log(action: string, doc_id: string | null, details: Record<string, unknown> = {}) {
    const d = doc_id ? this.docs.get(doc_id) : undefined;
    this.journal.unshift({ id: 2000 + this.seq++, at: new Date().toISOString(), action, doc_id, doc_title: d?.title ?? null, source: "app", details });
  }

  refresh(d: DocumentDetail) {
    const final = buildFinal(d.sections);
    d.final_markdown = final.md;
    d.final_counts = final.counts;
    d.pending_decisions = d.status === "analyzed" ? pendingOf(d.sections) : 0;
    d.sensitive_sections = d.sections.filter((s) => s.findings.length).length;
    d.updated_at = new Date().toISOString();
    sync(d);
  }

  /** Résultat fictif du passage `idx` / fictitious result of passage `idx`. */
  resultFor(id: string, idx: number, s: Section): SecSpec {
    return this.truth.get(id)?.[idx] ?? ruleResult(s);
  }

  /** Fin d'analyse (terminée, ou arrêtée) : « partial » s'il manque un résultat valable (C1).
   *  End of an analysis (finished or stopped): "partial" when a valid result is missing (C1). */
  finish(d: DocumentDetail, cancelled: boolean) {
    this.queues.delete(d.id);
    const valid = d.sections.filter((s) => s.analyzed && s.ok).length;
    const gaps = gapsOf(d.sections);
    d.progress = null;
    d.analysis.cancelled = cancelled;
    if (!valid) {
      d.status = this.before.get(d.id) ?? "ready";
      d.analysis.state = cancelled ? "none" : "error";
      d.risk = null;
    } else {
      d.status = "analyzed";
      d.analysis.state = gaps.failed + gaps.missing ? "partial" : "done";
      d.analysis.finished_at = new Date().toISOString();
      d.analysis.duration_ms = 31_000;
      d.analysis.model = MODEL.file;
      d.analysis.prompt_version = "risque-1.1";
      d.risk = levelOf(d.sections.flatMap((s) => s.findings));
    }
    this.refresh(d);
    const levels: Record<string, number> = {};
    for (const s of d.sections) if (s.analyzed && s.ok && s.level) levels[s.level] = (levels[s.level] ?? 0) + 1;
    this.log("analyze_done", d.id, {
      state: d.analysis.state,
      sections: d.analysis.done,
      total: d.analysis.total,
      failures: gaps.failed,
      levels,
      cancelled,
      interrupted: false,
      duration_ms: 31_000,
    });
    this.emit({ type: "document.updated", document: summary(d) });
    if (cancelled) return;
    if (d.analysis.state === "done") this.emit({ type: "toast", level: "success", ...World.DONE_TOAST });
    else
      this.emit({ type: "toast", level: "warning", fr: "Analyse incomplète : certains passages n’ont pas été analysés.", en: "Incomplete analysis: some passages were not analysed." });
  }

  /** Révèle un passage analysé toutes les `ms` millisecondes / reveals one analysed passage every `ms` ms. */
  runAnalysis(id: string, ms: number) {
    const timer = setInterval(() => {
      const d = this.docs.get(id);
      const queue = this.queues.get(id);
      if (!d || !queue) {
        clearInterval(timer);
        return;
      }
      if (d.status === "queued") {
        d.status = "analyzing";
        d.analysis.state = "running";
        d.analysis.started_at = new Date().toISOString();
        this.emit({ type: "document.updated", document: summary(d) });
        return;
      }
      const idx = queue.shift();
      if (idx !== undefined && d.sections[idx]) {
        const spec = this.resultFor(id, idx, d.sections[idx]);
        const ok = spec.ok ?? true;
        // C1 : un échec garde seulement les indices lexicaux, jamais « aucun » / a failure keeps the cues only.
        const findings = ok ? spec.findings ?? [] : d.sections[idx].findings.filter((x) => x.source === "indice");
        const level = ok ? levelOf(findings) : findings.length ? "faible" : null;
        const sec: Section = { ...d.sections[idx], analyzed: ok, ok, findings, level, recommended: spec.recommended ?? recommendOf(findings) };
        d.sections[idx] = sec;
        d.analysis.done += 1;
        d.progress = { done: d.analysis.done, total: d.analysis.total };
        this.emit({ type: "section.analyzed", document_id: id, section: sec });
        this.emit({ type: "analysis.progress", document_id: id, done: d.analysis.done, total: d.analysis.total });
      }
      if (!queue.length) {
        clearInterval(timer);
        this.finish(d, false);
      } else {
        this.emit({ type: "document.updated", document: summary(d) });
      }
    }, ms);
    this.timers.push(timer);
  }

  /** Message de fin d'une analyse complète / end-of-analysis message. */
  static readonly DONE_TOAST = { fr: "Analyse terminée\u202F: le bilan est prêt.", en: "Analysis finished: the summary is ready." };

  /** Contrat C8, texte exact du serveur / contract C8, exact server text. */
  static readonly RERUN_FAILED = {
    code: "rerun_failed",
    fr: "La nouvelle analyse n’a pas abouti ; les résultats précédents sont gardés.",
    en: "The new analysis did not succeed; the previous results are kept.",
  };

  /** Contrat C6 : originaux gardés, et combien ces réglages effaceraient tout de suite (comme Library.original_impact).
   *  Contract C6: originals kept, and how many these settings would erase at once. */
  impact(keep: boolean, days: number, now = Date.now()): { kept: number; erased_now: number } {
    let kept = 0;
    let erased = 0;
    for (const d of this.docs.values()) {
      if (!d.original_available) continue;
      kept++;
      const cap = Date.parse(d.created_at) + days * 24 * H;
      const expires = d.original_expires_at ? Date.parse(d.original_expires_at) : Infinity;
      if (!keep || days <= 0 || cap <= now || expires <= now) erased++;
    }
    return { kept, erased_now: erased };
  }

  /** Contrat C6 : réglages appliqués aux originaux déjà gardés, dès l'enregistrement (pipeline.apply_retention).
   *  Contract C6: settings applied to originals already kept, as soon as they are saved. */
  applyRetention(now = Date.now()) {
    const keep = this.settings.keep_original && this.settings.retention_days > 0;
    let purged = 0;
    for (const d of this.docs.values()) {
      if (!d.original_available) continue;
      const cap = Date.parse(d.created_at) + this.settings.retention_days * 24 * H;
      const expires = d.original_expires_at ? Date.parse(d.original_expires_at) : Infinity;
      if (!keep || cap <= now || expires <= now) {
        d.original_available = false;
        d.original_expires_at = null;
        this.originals.delete(d.id);
        purged++;
      } else if (expires > cap) {
        d.original_expires_at = new Date(cap).toISOString();
      } else continue;
      this.emit({ type: "document.updated", document: summary(d) });
    }
    if (purged) this.log("retention_purge", null, { count: purged });
  }

  runDownload() {
    const dl = this.models.download;
    // Le téléchargement ouvre 4 connexions, comptées par la garde (autorisées par l'utilisateur).
    // The download opens 4 connections, counted by the guard (allowed by the user).
    this.network.outbound = 4;
    if (!this.network.allowed_sessions) this.network.allowed_sessions = 1;
    const timer = setInterval(() => {
      if (dl.state !== "running" && dl.state !== "verifying") {
        this.network.outbound = 0;
        clearInterval(timer);
        return;
      }
      if (dl.state === "verifying") {
        dl.state = "done";
        this.network.outbound = 0;
        this.models.installed = [{ key: MODEL.key, file: MODEL.file, path: `${this.models.dir ?? MODELS_DIR}\\${MODEL.file}`, size: MODEL.size, verified: true }];
        this.llm = { ...this.llm, state: "stopped", model: MODEL };
        this.log("model_download", null, { key: MODEL.key, state: "done" });
        this.emit({ type: "download.progress", download: { ...dl } });
        this.emit({ type: "llm.status", status: { ...this.llm } });
        this.emit({ type: "toast", level: "success", fr: "IA locale installée et vérifiée.", en: "Local AI installed and verified." });
        clearInterval(timer);
        return;
      }
      dl.received = Math.min(dl.total, dl.received + Math.round(dl.total * 0.012));
      dl.eta_s = Math.max(0, Math.round((dl.total - dl.received) / dl.speed_bps));
      if (dl.received >= dl.total) dl.state = "verifying";
      this.emit({ type: "download.progress", download: { ...dl } });
    }, 1000);
    this.timers.push(timer);
  }

  status(): Status {
    let bytes = 0;
    this.docs.forEach((d) => (bytes += d.size_bytes));
    return {
      app: { name: "Gardien RGPD Local", version: "1.0.0" },
      engine: { gdprguardian: "1.0.2", native: true },
      llm: { ...this.llm },
      models: { ...this.models, download: { ...this.models.download } },
      network: { ...this.network },
      library: { documents: this.docs.size, bytes },
      // « noacl » : mode portable sur une clé USB en exFAT, avertissement du serveur (contrat C11).
      // "noacl": portable mode on an exFAT USB key, with the server's warning (contract C11).
      data_dir: this.name === "noacl" ? PORTABLE_DATA_DIR : DATA_DIR,
      portable: this.name === "noacl",
      storage: this.name === "noacl" ? { acl: false, filesystem: "exFAT", warning: { ...NO_ACL_WARNING } } : { acl: true, filesystem: "NTFS", warning: null },
      analyzer: {
        model: this.llm.model ? MODEL.file : null,
        model_sha256: this.llm.model ? MODEL.sha256 : null,
        prompt_version: "risque-1.1",
        taxonomy_version: "1.0",
        fork_commit: "55c22dca0c987f247c21b427c3b3a09e1a28187f",
      },
      // Contrat C4 : mesure publiée ; absente du scénario « empty » pour voir l'autre cas / C4; null in "empty".
      evaluation: this.name === "empty" ? null : EVALUATION,
    };
  }

  /** Import fictif : lecture, masquage, puis analyse simulés / fictitious import: simulated pipeline. */
  importDoc(title: string, kind: string, source: "app" | "paste", text?: string): DocumentSummary {
    const id = `d_${Math.random().toString(36).slice(2, 12)}`;
    const anonTitle = title.replace(/\b([A-ZÉ][a-zéèêëïîôü]+)[ _]([A-ZÉ][a-zéèêëïîôü]+|[A-Z]{2,})\b/g, "[PERSONNE_1]");
    const specs: SecSpec[] = text
      ? text
          .split(/\n{2,}/)
          .filter((p) => p.trim())
          .map((p) => ({
            text: p.replace(/[\w.+-]+@[\w-]+\.[\w.]+/g, "[EMAIL_1]").replace(/\b0\d(?:[ .]?\d\d){4}\b/g, "[TEL_1]").replace(/\b([A-ZÉ][a-zéèêëïîôü]+) ([A-ZÉ][A-Za-zéèêëïîôü]+)\b/g, "[PERSONNE_1]"),
            analyzed: false,
            level: null,
          }))
      : [
          { text: "# Document importé (exemple fictif)\n\nCe document de démonstration a été créé par l’API fictive. [PERSONNE_1] y écrit à [PERSONNE_2] ([EMAIL_1]).", analyzed: false, level: null },
          { text: "Il signale un arrêt de travail de trois semaines après une chute dans l’escalier.", analyzed: false, level: null, findings: [cue("SANTE", "arrêt de travail")] },
          { text: "Rendez-vous est pris le [DATE_1] à [ADRESSE_1].", analyzed: false, level: null },
        ];
    // Un tableur ne garde pas d'original (C20) ; « tabular » et sa remarque n'arrivent qu'une fois le document prêt,
    // comme sur le serveur (rapport rangé à la fin du masquage). / A spreadsheet keeps no original; "tabular" and its
    // note only come once the document is ready, as on the server.
    const sheet = SPREADSHEET.test(kind);
    const d = this.add({ id, title: anonTitle, kind, source, hoursAgo: 0, size: text ? text.length : 52_000, specs, status: "converting", original: !sheet });
    const sections = d.sections;
    const md = d.protected_markdown;
    d.sections = [];
    d.protected_markdown = "";
    this.log("import", id, { kind, size_bytes: d.size_bytes });
    setTimeout(() => {
      d.status = "anonymizing";
      this.emit({ type: "document.updated", document: summary(d) });
    }, 1400);
    setTimeout(() => {
      d.status = "ready";
      d.sections = sections;
      d.protected_markdown = md;
      if (sheet) {
        d.tabular = true;
        d.warnings = [TABULAR_WARNING];
      }
      // Le fichier dans son format se prépare après « ready », par un travailleur de fond (contrat « preparing ») :
      // l'écran Document relit le détail toutes les 2 s, sans événement. / The same-format file is prepared after
      // "ready" by a background worker: the Document screen reads the detail again every 2 s, with no event.
      const preparing = preparingFor(kind, md);
      d.file_export = preparing ?? fileExportFor(kind, md);
      if (preparing) {
        const built = setTimeout(() => {
          d.file_export = fileExportFor(kind, md);
        }, PREPARE_MS);
        this.timers.push(built as unknown as ReturnType<typeof setInterval>);
      }
      this.log("anonymize", id, { identifiers: d.identifiers_masked, duration_ms: 640, file: d.file_export.state, file_code: null });
      const auto = this.settings.auto_analyze && this.llm.state === "ready";
      if (auto) {
        d.status = "queued";
        d.analysis = { ...d.analysis, state: "queued", done: 0, total: sections.length };
        this.before.set(id, "ready");
        this.queues.set(
          id,
          sections.map((_, i) => i),
        );
        this.runAnalysis(id, 1500);
      } else {
        d.analysis.state = this.llm.state === "missing_model" ? "unavailable" : "none";
      }
      this.emit({ type: "document.updated", document: summary(d) });
    }, 2800);
    this.emit({ type: "document.created", document: summary(d) });
    return summary(d);
  }
}

/* --- Routes ------------------------------------------------------------------------------------------------- */

function send(res: Res, status: number, body: unknown) {
  res.statusCode = status;
  res.setHeader("Content-Type", "application/json; charset=utf-8");
  res.setHeader("Cache-Control", "no-store");
  res.end(JSON.stringify(body));
}

function fail(res: Res, status: number, code: string, fr: string, en: string) {
  send(res, status, { error: { code, fr, en } });
}

function readBody(req: Req): Promise<Uint8Array> {
  return new Promise((resolve) => {
    const chunks: Uint8Array[] = [];
    req.on("data", (c) => chunks.push(c));
    req.on("end", () => {
      const total = chunks.reduce((a, c) => a + c.length, 0);
      const out = new Uint8Array(total);
      let o = 0;
      for (const c of chunks) {
        out.set(c, o);
        o += c.length;
      }
      resolve(out);
    });
  });
}

function fakeCheck(fields: Record<string, string>) {
  const findings: { field: string; count: number; labels: string[] }[] = [];
  const cleaned: Record<string, string> = {};
  for (const [k, v] of Object.entries(fields)) {
    if (typeof v !== "string") continue;
    const labels = new Set<string>();
    let count = 0;
    const n: Record<string, number> = {};
    const tag = (label: string) => {
      labels.add(label);
      count++;
      n[label] = (n[label] ?? 0) + 1;
      return `[${label}_${n[label]}]`;
    };
    const out = v
      .replace(/[\w.+-]+@[\w-]+\.[\w.]+/g, () => tag("EMAIL"))
      .replace(/\bFR\d{2}(?: ?\d{4}){5}(?: ?\d{3})?\b/g, () => tag("IBAN"))
      .replace(/\b0\d(?:[ .]?\d\d){4}\b/g, () => tag("TEL"))
      .replace(/\b([A-ZÉ][a-zéèêëïîôü]+) ([A-ZÉ][A-Za-zéèêëïîôü]+)\b/g, (m, first: string) =>
        /^(Le|La|Les|Un|Une|Sur|Dans|Je|Il|Elle|Gardien|Claude|Windows)$/.test(first) ? m : tag("PERSONNE"),
      );
    if (count) findings.push({ field: k, count, labels: [...labels] });
    cleaned[k] = out;
  }
  return { findings, cleaned };
}

async function handle(w: World, req: Req, res: Res, url: URL): Promise<void> {
  const method = req.method ?? "GET";
  const path = url.pathname.replace(/^\/api/, "");
  const parts = path.split("/").filter(Boolean);
  const json = async () => {
    const raw = await readBody(req);
    try {
      return JSON.parse(new TextDecoder().decode(raw) || "{}") as Record<string, unknown>;
    } catch {
      return {};
    }
  };

  if (path === "/events") {
    res.statusCode = 200;
    res.setHeader("Content-Type", "text/event-stream; charset=utf-8");
    res.setHeader("Cache-Control", "no-store");
    res.setHeader("Connection", "keep-alive");
    res.flushHeaders?.();
    res.write(": ping\n\n");
    w.clients.add(res);
    res.write(`data: ${JSON.stringify({ type: "network.status", network: w.network })}\n\n`);
    req.on("close", () => w.clients.delete(res));
    return;
  }
  if (path === "/status") return send(res, 200, w.status());
  if (path === "/taxonomy") return send(res, 200, { categories: CATEGORIES, levels: LEVELS, version: "1.0", engine_labels: ENGINE_LABELS, disableable: DISABLEABLE });
  if (path === "/settings") {
    if (method === "PUT") {
      const patch = await json();
      w.settings = { ...w.settings, ...patch } as Settings;
      w.log("settings", null, { keys: Object.keys(patch).sort() });
      // Contrat C6 : appliqué aux originaux déjà gardés dès l'enregistrement / applied to kept originals at once.
      if ("keep_original" in patch || "retention_days" in patch) w.applyRetention();
    }
    return send(res, 200, w.settings);
  }
  if (path === "/originals/impact" && method === "GET") {
    // Validation comme les réglages (booléen, 0 à 365 jours) / validated like the settings.
    const keep = url.searchParams.get("keep_original");
    const days = Number(url.searchParams.get("retention_days"));
    if ((keep !== "true" && keep !== "false") || !Number.isInteger(days) || days < 0 || days > 365)
      return fail(res, 400, "invalid_settings", "Réglage invalide.", "Invalid setting.");
    return send(res, 200, w.impact(keep === "true", keep === "true" ? days : 0));
  }
  if (path === "/documents" && method === "GET") {
    const q = (url.searchParams.get("q") ?? "").toLowerCase();
    const items = [...w.docs.values()].filter((d) => !q || d.title.toLowerCase().includes(q)).map(summary);
    return send(res, 200, { items, total: items.length });
  }
  if (path === "/documents" && method === "DELETE") {
    if (url.searchParams.get("confirm") !== "TOUT-EFFACER") return fail(res, 400, "confirm_required", "Confirmation manquante.", "Missing confirmation.");
    const n = w.docs.size;
    w.docs.forEach((d) => w.emit({ type: "document.deleted", id: d.id }));
    w.docs.clear();
    w.log("purge_all", null, { deleted: n });
    return send(res, 200, { deleted: n });
  }
  if (path === "/documents/import" && method === "POST") {
    const type = String(req.headers["content-type"] ?? "");
    // Comme le serveur : les fichiers refusés sont listés dans `errors`, les autres ajoutés ; 415 si aucun ne passe.
    // Like the server: refused files are listed in `errors`, the others added; 415 when none is accepted.
    const importMany = (names: string[]) => {
      const items: DocumentSummary[] = [];
      const errors: ImportError[] = [];
      names.forEach((n, index) => {
        if (SUPPORTED.test(n)) items.push(w.importDoc(n, n.split(".").pop() ?? "txt", "app"));
        else
          errors.push({
            index,
            code: "unsupported_format",
            fr: "Format de fichier non pris en charge",
            en: "Unsupported file format",
          });
      });
      if (!items.length && errors.length) return fail(res, 415, errors[0].code, errors[0].fr, errors[0].en);
      return send(res, 200, errors.length ? { items, errors } : { items });
    };
    if (type.startsWith("multipart/form-data")) {
      const raw = new TextDecoder("utf-8").decode(await readBody(req));
      return importMany([...raw.matchAll(/filename="([^"]+)"/g)].map((m) => m[1]));
    }
    const body = await json();
    if (Array.isArray(body.paths)) {
      return importMany((body.paths as string[]).map((p) => p.split(/[\\/]/).pop() ?? p));
    }
    if (typeof body.text === "string") {
      const anonymised = body.text
        .replace(/[\w.+-]+@[\w-]+\.[\w.]+/g, "[EMAIL_1]")
        .replace(/\b([A-ZÉ][a-zéèêëïîôü]+) ([A-ZÉ][A-Za-zéèêëïîôü]+)\b/g, "[PERSONNE_1]");
      const title = typeof body.title === "string" && body.title ? body.title : anonymised.split(/\s+/).slice(0, 6).join(" ");
      return send(res, 200, { items: [w.importDoc(title, "paste", "paste", body.text)] });
    }
    return fail(res, 400, "bad_request", "Requête incomplète.", "Incomplete request.");
  }
  if (parts[0] === "documents" && parts[1]) {
    const d = w.docs.get(parts[1]);
    if (!d) return fail(res, 404, "not_found", "Ce document n’existe plus.", "This document no longer exists.");
    const sub = parts[2];
    if (!sub && method === "GET") return send(res, 200, sync(d));
    if (!sub && method === "DELETE") {
      w.docs.delete(d.id);
      w.log("delete", d.id);
      w.emit({ type: "document.deleted", id: d.id });
      res.statusCode = 204;
      return res.end();
    }
    if (sub === "original") {
      const o = w.originals.get(d.id);
      return o ? send(res, 200, o) : fail(res, 404, "original_not_kept", "L’original n’est pas conservé.", "The original is not kept.");
    }
    if (sub === "decisions" && method === "POST") {
      const body = await json();
      const s = d.sections.find((x) => x.id === body.section_id);
      if (!s) return fail(res, 404, "section_not_found", "Passage introuvable.", "Passage not found.");
      s.decision = body.decision as Decision;
      s.decision_extended = false; // contrat C2b : effacé quand l'utilisateur décide de nouveau / cleared on a new decision
      if (body.note !== undefined) s.note = (body.note as string | null) ?? null;
      w.refresh(d);
      w.log("decision", d.id, { section: s.id, decision: s.decision, has_note: Boolean(s.note) });
      return send(res, 200, d);
    }
    if (sub === "apply-recommendations" && method === "POST") {
      // Contrat C3 : refusé pendant l'analyse ; seulement les passages qui ont un résultat valable de l'IA.
      // Contract C3: refused while analysing; only passages with a valid model result.
      if (d.status === "queued" || d.status === "analyzing")
        return fail(res, 409, "analysis_running", "L’analyse est en cours : attendez sa fin.", "The analysis is running: wait for it to finish.");
      const applied: Record<string, number> = {};
      for (const s of d.sections) {
        if (!(s.analyzed && s.ok) || !s.recommended || (s.decision && s.decision !== "pending")) continue;
        let rec: Decision = s.recommended;
        if (rec === "mask_excerpts" && !s.findings.some((x) => x.verified && x.excerpt)) rec = "mask_section";
        s.decision = rec;
        applied[rec] = (applied[rec] ?? 0) + 1;
      }
      w.refresh(d);
      w.log("decision", d.id, { mode: "recommendations", applied });
      return send(res, 200, d);
    }
    if (sub === "analyze" && method === "POST") {
      if (w.llm.state !== "ready") return fail(res, 409, "llm_unavailable", "L’IA locale n’est pas installée.", "The local AI is not installed.");
      // Contrat C1 : corps vide = reprendre (passages sans résultat valable) ; {all: true} = tout réanalyser.
      // Contract C1: empty body = resume (passages without a valid result); {all: true} = everything.
      const body = await json();
      const all = body.all === true;
      const targets = d.sections.map((s, i) => (all || !(s.analyzed && s.ok) ? i : -1)).filter((i) => i >= 0);
      if (!targets.length) return send(res, 200, summary(d));
      for (const i of targets) d.sections[i] = resetSection(d.sections[i]);
      w.before.set(d.id, d.status === "analyzed" ? "ready" : d.status);
      d.status = "queued";
      d.analysis = { ...d.analysis, state: "queued", done: 0, total: targets.length, cancelled: false, error: null };
      w.queues.set(d.id, targets);
      w.runAnalysis(d.id, 1500);
      w.log("analyze_start", d.id, { sections: targets.length, model: MODEL.file, prompt_version: "risque-1.1" });
      w.emit({ type: "document.updated", document: summary(d) });
      return send(res, 200, summary(d));
    }
    if (sub === "cancel" && method === "POST") {
      // Arrêt : les passages déjà lus restent ; l'analyse devient « partial » (C1) / stop: read passages stay.
      if (w.queues.has(d.id)) w.finish(d, true);
      return send(res, 200, summary(d));
    }
    if (sub === "export" && method === "POST") {
      // Comme le serveur (SPEC §6) : format de report.EXPORT_FORMATS, sinon 400 ; « file » seulement quand le fichier
      // dans son format est prêt (sinon 409 file_unavailable) ; extension ajoutée au chemin d'après le nom du serveur.
      // Like the server: a format of EXPORT_FORMATS, else 400; "file" only when ready (else 409); the extension of
      // the server's file name is appended to the path.
      const body = await json();
      const fmt = String(body.format ?? "md");
      if (!EXPORT_FORMATS.includes(fmt)) return fail(res, 400, "invalid_format", "Format d’export inconnu", "Unknown export format");
      if (d.status === "converting" || d.status === "anonymizing" || d.status === "error")
        return fail(res, 409, "not_ready", "Le document n’est pas encore prêt.", "The document is not ready yet.");
      const fe = d.file_export;
      // Encore en préparation : 409 file_preparing (contrat « preparing ») / still being prepared.
      if (fmt === "file" && fe.state === "preparing") return fail(res, 409, FILE_PREPARING.code, FILE_PREPARING.fr, FILE_PREPARING.en);
      if (fmt === "file" && (fe.state !== "ready" || !fe.ext)) {
        const why = fe.reason ?? { fr: "Ce format n’a pas de fichier avec sa mise en page.", en: "This format has no file with its layout." };
        return fail(
          res,
          409,
          "file_unavailable",
          `Fichier avec sa mise en page indisponible${NNBSP}: ${why.fr} Les versions texte seul (Word ou PDF) et les exports en texte restent possibles.`,
          `File with its layout unavailable: ${why.en} The text-only Word or PDF and the text exports are still available.`,
        );
      }
      const ext = fmt === "file" ? (fe.ext as string) : fmt;
      const final = d.final_markdown !== null;
      // Un fichier dans son format prend du temps (grand classeur : 10 à 30 s) ; la maquette en prend un peu.
      // A same-format file takes time (large workbook: 10 to 30 s); the mock takes a little.
      if (fmt === "file") await new Promise((done) => setTimeout(done, 1500));
      if (fmt === "file" && final && w.finalFails.has(d.id))
        return fail(res, 409, FILE_FINAL_FAILED.code, FILE_FINAL_FAILED.fr, FILE_FINAL_FAILED.en);
      w.log("export", d.id, fmt === "file" ? { format: fmt, ext, final } : { format: fmt, final });
      const fr = w.settings.language !== "en";
      const which = fmt === "html" || fmt === "json" ? (fr ? "rapport RGPD" : "GDPR report") : final ? (fr ? "version finale" : "final version") : fr ? "version protégée" : "protected version";
      const stem = d.export_title.replace(/\.[a-z0-9]{1,10}$/i, "") || "document";
      const name = `${stem} - ${which}.${ext}`;
      if (typeof body.path === "string") {
        const path = body.path.toLowerCase().endsWith(`.${ext}`) ? body.path : `${body.path}.${ext}`;
        return send(res, 200, { path });
      }
      const text = d.final_markdown ?? d.protected_markdown;
      res.statusCode = 200;
      res.setHeader("Content-Type", EXPORT_MIME[ext] ?? "application/octet-stream");
      res.setHeader("Content-Disposition", `attachment; filename*=UTF-8''${encodeURIComponent(name)}`);
      if (fmt === "json") return res.end(JSON.stringify({ title: d.export_title, text }));
      // Maquette : octets fictifs pour les fichiers Word, PDF et dans leur format / mock: placeholder bytes.
      if (fmt === "file" || fmt === "docx" || fmt === "pdf") return res.end(`Fichier fictif de la maquette (${ext}) / mock placeholder file.\n\n${text}`);
      return res.end(text);
    }
  }
  if (path === "/journal") return send(res, 200, { items: w.journal.slice(Number(url.searchParams.get("offset") ?? 0), Number(url.searchParams.get("offset") ?? 0) + Number(url.searchParams.get("limit") ?? 200)) });
  if (path === "/journal.csv") {
    res.statusCode = 200;
    res.setHeader("Content-Type", "text/csv; charset=utf-8");
    res.setHeader("Content-Disposition", "attachment; filename=registre-gardien-rgpd.csv");
    return res.end(["date;action;document;source", ...w.journal.map((e) => `${e.at};${e.action};${e.doc_id ?? ""};${e.source}`)].join("\n"));
  }
  if (path === "/llm") return send(res, 200, w.llm);
  if (path === "/llm/start" && method === "POST") {
    if (!w.models.installed.length) return fail(res, 409, "missing_model", "L’IA locale n’est pas installée.", "The local AI is not installed.");
    w.llm = { ...w.llm, state: "ready", model: MODEL, pid: 4242, port: 51123, rss_mb: 6150 };
    w.emit({ type: "llm.status", status: w.llm });
    return send(res, 200, w.llm);
  }
  if (path === "/llm/stop" && method === "POST") {
    w.llm = { ...w.llm, state: "stopped", pid: null, port: null, rss_mb: null };
    w.emit({ type: "llm.status", status: w.llm });
    return send(res, 200, w.llm);
  }
  if (path === "/models") return send(res, 200, w.models);
  if (path === "/models/download" && method === "POST") {
    const dl: DownloadStatus = w.models.download;
    if (dl.state !== "running") {
      Object.assign(dl, { state: "running", received: dl.state === "cancelled" ? dl.received : 0, total: MODEL.size, speed_bps: 21_400_000, eta_s: 280, error: null, key: MODEL.key, kind: "download" });
      w.network.allowed_sessions += 1;
      w.log("model_download", null, { key: MODEL.key, state: "started" });
      w.runDownload();
    }
    return send(res, 200, w.models);
  }
  if (path === "/models/cancel" && method === "POST") {
    w.models.download.state = "cancelled";
    w.emit({ type: "download.progress", download: { ...w.models.download } });
    return send(res, 200, w.models);
  }
  if (path === "/models/import" && method === "POST") return send(res, 200, w.models);
  if (path === "/feedback/templates") {
    const lang = url.searchParams.get("lang") === "en" ? "en" : "fr";
    return send(res, 200, { ...FEEDBACK, max_url: 6000, github_notice: GITHUB_NOTICE[lang] });
  }
  if (path === "/feedback/check" && method === "POST") {
    const body = await json();
    return send(res, 200, fakeCheck((body.fields ?? {}) as Record<string, string>));
  }
  if (path === "/feedback/url" && method === "POST") {
    const body = await json();
    const fields = (body.fields ?? {}) as Record<string, string>;
    const tpl = FEEDBACK.templates.find((t) => t.id === body.template);
    const q = new URLSearchParams({ template: tpl?.file ?? "4-autre.yml", title: "[Gardien RGPD Local] ", ...fields });
    let url = `https://github.com/FlowLineIntegration/GDPRGuardian/issues/new?${q.toString()}`;
    const truncated = url.length > 6000;
    if (truncated) url = url.slice(0, 6000);
    const body_text = Object.entries(fields)
      .map(([k, v]) => `### ${k}\n\n${v}`)
      .join("\n\n");
    return send(res, 200, { url, truncated, body_text, notice: GITHUB_NOTICE.fr });
  }
  if (path === "/claude") {
    return send(res, 200, w.claude);
  }
  if (path === "/claude/connect" && method === "POST") {
    // Réécrit l'entrée, périmée comprise / rewrites the entry, a stale one included.
    w.claude.desktop.configs = w.claude.desktop.configs.map((c) => ({ ...c, connected: true, state: "connected" }));
    w.log("claude_connect", null, { configs: w.claude.desktop.configs.length });
    return send(res, 200, w.claude);
  }
  if (path === "/claude/disconnect" && method === "POST") {
    w.claude.desktop.configs = w.claude.desktop.configs.map((c) => ({ ...c, connected: false, state: "disconnected" }));
    w.log("claude_disconnect", null);
    return send(res, 200, w.claude);
  }
  return fail(res, 404, "not_found", "Adresse inconnue.", "Unknown address.");
}

export function mockApi(): Plugin {
  const worlds = new Map<string, World>();
  const get = (name: string) => {
    let w = worlds.get(name);
    if (!w) {
      w = new World(name);
      worlds.set(name, w);
    }
    return w;
  };
  return {
    name: "gardien-mock-api",
    apply: "serve",
    configureServer(server) {
      server.middlewares.use((rawReq, rawRes, next) => {
        const req = rawReq as unknown as Req;
        const res = rawRes as unknown as Res;
        if (!req.url || !req.url.startsWith("/api/")) return next();
        const url = new URL(req.url, "http://127.0.0.1");
        const name = url.searchParams.get("__mock") || "default";
        if (url.pathname === "/api/__mock/reset") {
          worlds.get(name)?.dispose();
          worlds.delete(name);
          get(name);
          return send(res, 200, { reset: name });
        }
        handle(get(name), req, res, url).catch((err: unknown) => {
          fail(res, 500, "mock_error", "Erreur de l’API fictive.", `Mock API error: ${String(err)}`);
        });
      });
      server.config.logger.info("  Gardien RGPD : API fictive active (données inventées) / mock API on (invented data)", { timestamp: true });
    },
  };
}
