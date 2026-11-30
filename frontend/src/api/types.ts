/* Types de l'API HTTP locale que l'interface lit, aux noms de SPEC §6 et §7 (pas un miroir complet : SPEC §6 dit ce
   qui n'y est pas) / types of the local HTTP API the UI reads, named as in SPEC §6-7 (not a full mirror: SPEC §6
   says what is left out).
   Un champ que la SPEC décrit hors du bloc de types du §6 (§5 : LlamaRuntime.status, ModelManager.status,
   RiskAnalyzer.info ; §6 : tableau des routes) nomme cet endroit ; ce qui dépasserait la spécification serait marqué
   « au-delà de SPEC » et resterait facultatif (aucun champ aujourd'hui). Les champs facultatifs (?) manquent à un
   serveur plus ancien : l'interface fonctionne sans.
   A field the SPEC describes outside §6's type block names that place; anything beyond the spec would be marked
   "beyond SPEC" and optional (no field today). Optional fields (?) are missing from an older server. */

export type Risk = "aucun" | "faible" | "moyen" | "eleve";
export type DocStatus = "converting" | "anonymizing" | "ready" | "queued" | "analyzing" | "analyzed" | "error";
export type Decision = "pending" | "mask_excerpts" | "mask_section" | "keep";
export type DocSource = "app" | "claude" | "paste";

/** Message bilingue sûr / safe bilingual message. */
export interface Bilingual {
  fr: string;
  en: string;
}

/** Toute erreur de l'API, y compris 403 peer_refused (connexion hors de la session Windows de l'utilisateur) et
 *  400 network_path (fichier sur un lecteur réseau, contrat C9) : le message fr/en du serveur est montré tel quel.
 *  Every API error, peer_refused and network_path included: the server's fr/en message is shown as is. */
export interface ApiErrorBody extends Bilingual {
  code: string;
}

/** État de l'analyse du sens (contrat C1) / meaning-analysis state (contract C1).
 *  « partial » : l'analyse s'est terminée (arrêtée, application fermée, passages en échec) alors qu'au moins un passage
 *  n'a pas de résultat valable de l'IA / the analysis ended while at least one passage has no valid model result. */
export type AnalysisState = "none" | "queued" | "running" | "done" | "partial" | "error" | "unavailable";

export interface DocumentSummary {
  id: string;
  title: string;
  kind: string;
  source: DocSource;
  created_at: string;
  updated_at: string;
  size_bytes: number;
  pages: number | null;
  chars: number;
  status: DocStatus;
  risk: Risk | null;
  identifiers_masked: number;
  sensitive_sections: number;
  pending_decisions: number;
  original_available: boolean;
  original_expires_at: string | null;
  error: ApiErrorBody | null;
  progress: { done: number; total: number } | null;
  /** Contrat C1 : distingue dans la liste les documents analysés par l'IA / tells AI-analysed documents apart. */
  analysis_state: AnalysisState;
}

export interface Finding {
  category: string;
  level: Risk;
  excerpt: string | null;
  verified: boolean;
  reason: string;
  source: "modele" | "indice";
}

export interface Section {
  id: string;
  index: number;
  start: number;
  end: number;
  text: string;
  heading: string | null;
  page: number | null;
  level: Risk | null;
  analyzed: boolean;
  ok: boolean;
  findings: Finding[];
  decision: Decision | null;
  recommended: Decision | null;
  note: string | null;
  /** Contrat C2b : une analyse a trouvé d'autres extraits sensibles après la décision « masquer l'extrait », et les a
   *  masqués aussi (le masquage ne fait que grandir). Remis à faux quand l'utilisateur décide de nouveau.
   *  Contract C2b: an analysis found more sensitive excerpts after a "mask the excerpt" decision and masked them too. */
  decision_extended?: boolean;
}

/** fr/en = descriptions en langage courant / plain-language descriptions. */
export interface EntityCount {
  label: string;
  count: number;
  fr: string;
  en: string;
}

export interface AnalysisInfo {
  state: AnalysisState;
  done: number;
  total: number;
  started_at: string | null;
  finished_at: string | null;
  duration_ms: number | null;
  model: string | null;
  prompt_version: string | null;
  /** Contrat C1 : passages dont l'analyse par l'IA a échoué / passages whose model analysis failed. */
  failed: number;
  /** Contrat C1 : passages jamais analysés / passages never analysed. */
  missing: number;
  /** Contrat C1 : analyse arrêtée par l'utilisateur / analysis cancelled by the user. */
  cancelled: boolean;
  /** Contrat C8 : erreur de la dernière analyse, montrée telle quelle, quel que soit l'état ; par exemple
   *  « rerun_failed » : la nouvelle analyse n'a pas abouti, les résultats précédents sont gardés (état « done »).
   *  Contract C8: last analysis error, shown as is whatever the state (e.g. rerun_failed with state "done"). */
  error?: ApiErrorBody | null;
}

export interface DocumentDetail extends DocumentSummary {
  settings: { mode: string; countries: string[] };
  entities: EntityCount[];
  explain: object[];
  /** Remarques de lecture, souvent « fr / en » : montrées dans la langue de l'interface (C20, warningText).
   *  Reading notes, often "fr / en": shown in the UI language. */
  warnings: string[];
  dropped: Record<string, number>;
  /** Contrat C20 : tableur, masqué cellule par cellule, sans vue « Original » (faux quand le rapport l'ignore).
   *  Contract C20: a spreadsheet, masked cell by cell, with no "Original" view (false when the report lacks it). */
  tabular: boolean;
  protected_markdown: string;
  final_markdown: string | null;
  final_counts: Record<string, number>;
  sections: Section[];
  analysis: AnalysisInfo;
  /** Export dans le format du document (SPEC §6, FileExport), calculé sans déchiffrer le fichier ; absent d'un
   *  serveur plus ancien. / Export in the document's own format, computed without decrypting the file. */
  file_export: FileExport;
  /** Titre public des noms de fichiers exportés (contrat C10, `Pipeline._public_title`) : jamais un texte masqué.
   *  Public title of exported file names (C10): never a masked text. */
  export_title: string;
}

/** Extension du fichier dans le format du document / extension of the same-format file. */
export type FileExportExt = "docx" | "pptx" | "xlsx" | "odt" | "odp" | "ods" | "csv" | "tsv";

/** SPEC §6 (FileExport) : le fichier protégé dans son format, construit juste après « ready » par un travailleur de
 *  fond (un à la fois) et gardé chiffré. « preparing » : en construction (`ext` dit le format visé ; l'export « file »
 *  est refusé en 409 file_preparing) ; « ready » : prêt ; « unavailable » : refusé (raison bilingue, file_interrupted
 *  quand Gardien a été fermé pendant la préparation), les exports en texte restent ; « none » : sans objet (texte,
 *  Markdown, texte collé, ou un format sans mise en page reprise).
 *  The protected file in its own format, built right after "ready" by one background worker and kept encrypted.
 *  "preparing": being built (`ext` is the target format; a "file" export gets 409 file_preparing). */
export interface FileExport {
  state: "ready" | "unavailable" | "none" | "preparing";
  /** Prêt, ou format visé pendant la préparation / ready, or the target format while preparing. */
  ext: FileExportExt | null;
  /** Faux : valeurs des cellules seulement (.xls, .xlsb, ou repli) / false: cell values only. */
  layout: boolean;
  /** Ce que le fichier ne reprend pas, par genre (types.REMOVED_KINDS) ; « properties » vaut 1 quand il est prêt.
   *  What the file leaves out, by kind; "properties" is 1 when ready. */
  removed: Record<string, number>;
  /** Indisponible seulement / unavailable only. */
  reason: ApiErrorBody | null;
  /** Offrir « Word (.docx) » en texte seul (le serveur l'accepte de toute façon pour un document qui a du texte).
   *  Offer the text-only Word file (the server accepts it anyway for any document with text). */
  text_docx: boolean;
  /** Offrir « PDF (.pdf) » en texte seul, dès que la version protégée a du texte (addendum A1).
   *  Offer the text-only PDF, whenever the protected version has text. */
  text_pdf: boolean;
}

export interface OriginalSpan {
  start: number;
  end: number;
  tag: string | null;
  label: string;
}

export interface OriginalView {
  markdown: string;
  spans: OriginalSpan[];
}

/* --- État de l'application / application status ------------------------------------------------------------ */

export type LlmState = "missing_binary" | "missing_model" | "stopped" | "starting" | "ready" | "error";

export interface ModelRef {
  key: string;
  file: string;
  quant: string;
  size: number;
  sha256: string;
}

/** SPEC §5 LlamaRuntime.status(). */
export interface LlmStatus {
  state: LlmState;
  model: ModelRef | null;
  low_memory: boolean;
  threads: number;
  parallel: number;
  ctx: number;
  pid: number | null;
  port: number | null;
  error: string | null;
  /** SPEC §5 (LlamaRuntime.status, « error_message ») : message lisible du code `error`.
   *  SPEC §5: readable message for `error`. */
  error_message?: { fr: string; en: string } | null;
  rss_mb: number | null;
}

export interface InstalledModel {
  key: string;
  file: string;
  path: string;
  size: number;
  /** null : vérification de l'empreinte encore en cours / null: fingerprint check still running. */
  verified: boolean | null;
}

export type DownloadState = "idle" | "running" | "verifying" | "done" | "error" | "cancelled";

export interface DownloadStatus {
  state: DownloadState;
  received: number;
  total: number;
  speed_bps: number;
  eta_s: number | null;
  /** Le serveur renvoie {code, fr, en} / the server sends {code, fr, en}. */
  error: { code: string; fr: string; en: string } | string | null;
  /** SPEC §5 (ModelManager.status, download.key) : modèle en cours de téléchargement / model being downloaded. */
  key?: string | null;
  /** SPEC §5 (ModelManager.status, download.kind) : téléchargement, ou import d'un fichier déjà présent.
   *  SPEC §5: download, or import of a local file. */
  kind?: "download" | "import" | null;
}

/** SPEC §5 (ModelManager.status, « catalogue », que /api/status recopie en `catalog`) : catalogue (config.MODELS)
 *  pour choisir la précision ; `sha256` n'est pas déclaré (SPEC §6). / SPEC §5: the catalogue, to pick a quant. */
export interface CatalogModel {
  key: string;
  file: string;
  size: number;
  quant: string;
  label_fr: string;
  label_en: string;
}

/** SPEC §5 ModelManager.status(). */
export interface ModelsStatus {
  installed: InstalledModel[];
  selected: string;
  download: DownloadStatus;
  catalog?: CatalogModel[];
  /** Contrat C16 : dossier où va un téléchargement ou un import (« models » à côté de GardienRGPD.exe en mode
   *  portable), absent d'un serveur plus ancien. / Contract C16: folder a download or an import goes to (next to the
   *  exe in portable mode), absent from an older server. */
  dir?: string;
}

export interface NetworkStatus {
  guard: boolean;
  blocked: number;
  outbound: number;
  allowed_sessions: number;
}

/** SPEC §5 (RiskAnalyzer.info(), servi en Status.analyzer, SPEC §6) : les champs que l'interface lit ; les autres ne
 *  sont pas déclarés (SPEC §6). / SPEC §5: the fields the UI reads; the others are not declared. */
export interface AnalyzerInfo {
  model: string | null;
  model_sha256: string | null;
  prompt_version: string | null;
  taxonomy_version: string | null;
  fork_commit: string | null;
}

/** Contrat C4 : dernière mesure publiée de evaluate.run() (src/gardien/evaluation.json), fractions 0..1.
 *  Contract C4: last published evaluate.run() measurement, fractions 0..1.
 *  passage : un passage compte comme trouvé s'il porte au moins un signalement, même de mauvaise catégorie.
 *  category : la bonne catégorie RGPD (F1 micro et macro). / passage = at least one flag; category = the right one. */
export interface EvaluationSummary {
  date: string;
  prompt_version: string;
  corpus_passages: number;
  passage: { precision: number; recall: number; f1: number; fp_rate_negatives: number };
  category: { micro_f1: number; macro_f1: number };
  negatives_mask_recommended_rate: number;
}

/** Contrat C11 : avertissement bilingue du serveur (config.NO_ACL_WARNING), montré tel quel.
 *  Contract C11: the server's bilingual warning, shown as is. */
export interface StorageWarning extends Bilingual {
  /** « no_acl » : le support (FAT, exFAT) ne garde pas les droits d'accès de Windows / the drive keeps no access rights. */
  code: string;
}

/** Contrat C11 : support du dossier des données (config.storage_status()) / the data folder's drive.
 *  acl : true si le support garde les droits d'accès de Windows (NTFS), false sinon (FAT, exFAT : clés USB), null si
 *  inconnu ; warning : présent seulement quand acl est false. / acl: the drive keeps Windows access rights (true), does
 *  not (false: FAT, exFAT), or unknown (null); warning only when acl is false. */
export interface StorageStatus {
  acl: boolean | null;
  /** Système de fichiers du support (« NTFS », « exFAT »…) / the drive's file system. */
  filesystem: string | null;
  warning: StorageWarning | null;
}

export interface Status {
  app: { name: string; version: string };
  engine: { gdprguardian: string; native: boolean; [key: string]: unknown };
  llm: LlmStatus;
  models: ModelsStatus;
  network: NetworkStatus;
  library: { documents: number; bytes: number };
  data_dir: string;
  portable: boolean;
  /** Contrat C11 : affiché dans Réglages › Confidentialité quand `warning` n'est pas null / shown in Settings › Privacy. */
  storage: StorageStatus;
  analyzer?: AnalyzerInfo | null;
  evaluation?: EvaluationSummary | null;
}

/* --- Réglages / settings (SPEC §4) ------------------------------------------------------------------------ */

export type Mode = "fort" | "essentiel" | "personnalise";

export interface MaskRule {
  label: string;
  terms: string[];
}

export interface Settings {
  mode: Mode;
  disable: string[];
  countries: string[];
  always_mask: MaskRule[];
  never_mask: string[];
  model_key: string;
  low_memory: "auto" | "on" | "off";
  auto_analyze: boolean;
  keep_original: boolean;
  retention_days: number;
  theme: "system" | "light" | "dark";
  text_size: "normal" | "large" | "xlarge";
  language: "fr" | "en";
  onboarding_done: boolean;
}

/* --- Taxonomie / taxonomy (taxonomy.as_public_dict + LEVEL_LABELS) ----------------------------------------- */

export interface TaxonomyCategory {
  code: string;
  level: Risk;
  legal: string;
  label: string;
  hint: string;
  label_fr: string;
  label_en: string;
  icon: string;
}

/** Étiquette du moteur (engine.TAG_DESCRIPTIONS) / engine label. */
export interface EngineLabel {
  label: string;
  fr: string;
  en: string;
}

export interface Taxonomy {
  categories: TaxonomyCategory[];
  levels: Record<Risk, Bilingual>;
  version?: string;
  /** SPEC §6 (GET /api/taxonomy, engine_labels) : étiquettes du premier niveau, pour le mode personnalisé et
   *  « toujours masquer ». / SPEC §6: first-level labels, for the custom mode and "always mask". */
  engine_labels?: EngineLabel[];
  /** SPEC §6 (GET /api/taxonomy, disableable) : catégories que le mode personnalisé peut laisser visibles, valeurs
   *  de `disable`. / Categories the custom mode can leave visible, values of `disable`. */
  disableable?: DisableableCategory[];
}

export interface DisableableCategory {
  name: string;
  fr: string;
  en: string;
}

/* --- Registre / journal ----------------------------------------------------------------------------------- */

export interface JournalEntry {
  id: number | string;
  at: string;
  action: string;
  doc_id: string | null;
  /** SPEC §6 (GET /api/journal, « items (with doc_title) ») : titre protégé du document, s'il existe encore.
   *  SPEC §6: the document's protected title, if it still exists. */
  doc_title?: string | null;
  source: string;
  details: Record<string, unknown>;
}

/* --- Centre de retours / feedback centre (SPEC §9) -------------------------------------------------------- */

export type FeedbackFieldType = "markdown" | "textarea" | "input" | "dropdown" | "checkboxes";

export interface FeedbackOption {
  label: string;
  required?: boolean;
}

/** Un champ du modèle GitHub (.github/ISSUE_TEMPLATE/*.yml) / one field of the upstream issue form. */
export interface FeedbackField {
  id: string;
  type: FeedbackFieldType;
  label: string;
  description?: string | null;
  placeholder?: string | null;
  required?: boolean;
  options?: (string | FeedbackOption)[];
  render?: string | null;
  /** Texte d'un bloc « markdown » / body of a markdown block. */
  value?: string | null;
  /** Option à choisir sur GitHub (listes non préremplissables) / option to pick on GitHub. */
  pick?: string | null;
}

export interface FeedbackTemplate {
  /** Identifiant envoyé à /api/feedback/check et /url, ex. « evolution » / id sent back to the API. */
  id: string;
  file: string;
  name: string;
  description: string;
  labels?: string[];
  fields: FeedbackField[];
}

export interface FeedbackTemplates {
  templates: FeedbackTemplate[];
  security_url: string;
  /** Avertissement déjà traduit : le navigateur envoie le texte à github.com dès que la page s'ouvre (HON-15).
   *  Already localised notice: the browser sends the text to github.com as soon as the page opens. */
  github_notice?: string;
  max_url?: number;
}

export interface FeedbackFinding {
  field: string;
  count: number;
  labels: string[];
}

export interface FeedbackCheck {
  findings: FeedbackFinding[];
  cleaned: Record<string, string>;
}

export interface FeedbackUrl {
  url: string;
  truncated: boolean;
  body_text: string;
  /** Même avertissement que github_notice / same notice as github_notice. */
  notice?: string;
}

/* --- Confidentialité / privacy (contrat C6) ------------------------------------------------------------------ */

/** GET /api/originals/impact : originaux gardés, et combien ces réglages effaceraient tout de suite.
 *  Originals kept now, and how many these settings would erase at once. */
export interface OriginalImpact {
  kept: number;
  erased_now: number;
}

/* --- Claude (SPEC §10) ------------------------------------------------------------------------------------ */

/** « stale » : l'entrée est la nôtre mais ne lance plus ce serveur (application déplacée, dossier de données changé).
 *  "stale": our entry, but it no longer starts this server (application moved, data folder changed). */
export type ClaudeConfigState = "connected" | "stale" | "disconnected";

export interface ClaudeConfig {
  path: string;
  /** Vrai seulement si l'entrée lance ce serveur-ci / true only when the entry starts this very server. */
  connected: boolean;
  /** Absent d'un serveur plus ancien : déduit de `connected` / missing from an older server: derived. */
  state?: ClaudeConfigState;
}

export interface ClaudeStatus {
  desktop: { found: boolean; configs: ClaudeConfig[] };
  code: { command: string };
  mcp_exe: string;
}

/* --- Événements / events (SPEC §7) ------------------------------------------------------------------------ */

export type ToastLevel = "info" | "success" | "warning" | "error";

export type ServerEvent =
  | { type: "document.created"; document: DocumentSummary }
  | { type: "document.updated"; document: DocumentSummary }
  | { type: "document.deleted"; id: string }
  | { type: "analysis.progress"; document_id: string; done: number; total: number }
  | { type: "section.analyzed"; document_id: string; section: Section }
  | { type: "llm.status"; status: LlmStatus }
  | { type: "download.progress"; download: DownloadStatus }
  | { type: "network.status"; network: NetworkStatus }
  /** Contrat C7 : fin de la vérification SHA-256 d'un modèle installé / end of an installed model's SHA-256 check. */
  | { type: "models.verified"; key: string; verified: boolean }
  | ({ type: "toast"; level: ToastLevel } & Bilingual);

export type ServerEventType = ServerEvent["type"];

export const SERVER_EVENT_TYPES: ServerEventType[] = [
  "document.created",
  "document.updated",
  "document.deleted",
  "analysis.progress",
  "section.analyzed",
  "llm.status",
  "download.progress",
  "network.status",
  "models.verified",
  "toast",
];

/** report.EXPORT_FORMATS : « file » = le fichier dans le format du document, « docx » et « pdf » = Word et PDF en
 *  texte seul, faits de la version protégée ou finale. / "file" = the same-format file; "docx" and "pdf" = text-only
 *  Word and PDF built from the protected or final text. */
export type ExportFormat = "md" | "txt" | "html" | "json" | "file" | "docx" | "pdf";

/** Fichier refusé lors d'un ajout multiple (les autres sont ajoutés) / file refused in a multi-file import. */
export interface ImportError extends ApiErrorBody {
  /** Rang du fichier dans la demande / position of the file in the request. */
  index: number;
}

/** POST /api/documents/import : `errors` n'apparaît que si au moins un fichier a été refusé.
 *  `errors` only appears when at least one file was refused (the others were added). */
export interface ImportResult {
  items: DocumentSummary[];
  errors?: ImportError[];
}

/** Corps d'erreur d'un ajout où aucun fichier n'est passé : le serveur peut y joindre la liste par fichier.
 *  Error body of an import where no file was accepted: the server may attach the per-file list. */
export interface ApiErrorBodyWithFiles extends ApiErrorBody {
  errors?: ImportError[];
}
