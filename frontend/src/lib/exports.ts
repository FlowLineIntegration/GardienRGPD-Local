/* Menu « Exporter » de l'écran Document : ses éléments dans l'ordre, les notes de son en-tête et le nom de fichier
   proposé (pur, testé tel quel dans Node : aucun import à l'exécution). SPEC §11 ; contrat « même format » §4 et
   addendum A1. Ordre : le fichier dans le format du document (s'il est prêt ; grisé, « Préparation du fichier… »,
   tant qu'il se prépare), le PDF en texte seul, le Word en texte seul (quand la mise en page ne peut pas être
   reprise), puis les exports en texte, toujours offerts.
   The Document screen's Export menu: its items in order, its header notes and the proposed file name (pure, tested
   as is in Node). Order: the same-format file (when ready; greyed out, "Preparing the file…", while it is being
   prepared), the text-only PDF, the text-only Word file (when the layout cannot be kept), then the text exports,
   always offered. */

import type { ApiErrorBody, DocumentDetail, ExportFormat, FileExport, FileExportExt } from "../api/types";
import type { Dict } from "../i18n/fr";
import type { Lang } from "./format";

/** Un élément du menu : `format` va à l'API, `ext` est l'extension du fichier enregistré.
 *  One menu item: `format` goes to the API, `ext` is the saved file's extension. */
export interface ExportChoice {
  key: string;
  format: ExportFormat;
  ext: string;
  label: string;
  hint: string;
  /** Vrai : montré grisé, avec une roue qui tourne, sans action (fichier en préparation).
   *  True: shown greyed out, with a spinner, and does nothing (file being prepared). */
  preparing?: boolean;
}

/** Relecture du détail d'un document ouvert dont le fichier se prépare, en millisecondes (contrat « preparing »).
 *  How often an open document whose file is being prepared is read again, in milliseconds. */
export const PREPARING_POLL_MS = 2000;

/** Exports en texte, toujours offerts, dans cet ordre / text exports, always offered, in this order. */
export const TEXT_EXPORTS = ["md", "txt", "html", "json"] as const;

/** Genres retirés, dans l'ordre de la note (types.REMOVED_KINDS sans « properties », toujours dit en dernier).
 *  Removed kinds, in the note's order (types.REMOVED_KINDS without "properties", always told last). */
export const REMOVED_ORDER = [
  "images",
  "charts",
  "objects",
  "comments",
  "revisions",
  "hidden",
  "links",
  "fields",
  "macros",
  "formulas",
  "rules",
  "pivots",
  "formatting",
  "unread_text",
] as const;

/** Entrées nommées au plus, puis « … » / at most this many named entries, then "…". */
export const REMOVED_SHOWN = 4;

/** Extensions du fichier dans le format du document (types.MIME) / extensions of the same-format file. */
export const FILE_EXTS: readonly FileExportExt[] = ["docx", "pptx", "xlsx", "odt", "odp", "ods", "csv", "tsv"];

type DetailLike = Pick<DocumentDetail, "status"> &
  Partial<Pick<DocumentDetail, "file_export" | "export_title" | "final_markdown">>;

const STATES = new Set(["ready", "unavailable", "none", "preparing"]);
/** Le document n'est pas encore lisible, ou ne le sera pas : aucun fichier n'est offert ni annoncé.
 *  The document is not readable yet, or never will be: no file is offered nor announced. */
const NOT_READY = new Set(["converting", "anonymizing", "error"]);

/** `file_export` lu prudemment : null s'il manque (serveur plus ancien), s'il est mal formé, ou tant que le document
 *  n'est pas prêt. Un « ready » sans extension connue n'est pas offert ; `layout` absent se lit « valeurs seulement »
 *  (la promesse la plus modeste). / `file_export` read defensively: null when missing (older server), malformed, or
 *  while the document is not ready. A "ready" without a known extension is not offered; a missing `layout` reads as
 *  "values only" (the most modest promise). */
export function fileExportOf(detail: DetailLike | null | undefined): FileExport | null {
  if (!detail || NOT_READY.has(detail.status)) return null;
  const raw = detail.file_export as unknown;
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const o = raw as Record<string, unknown>;
  if (typeof o.state !== "string" || !STATES.has(o.state)) return null;
  // « xlsx » ou « .xlsx » (le contrat « preparing » cite l'extension avec son point) / with or without its dot.
  const bare = typeof o.ext === "string" ? o.ext.replace(/^\./, "") : "";
  const ext = (FILE_EXTS as readonly string[]).includes(bare) ? (bare as FileExportExt) : null;
  const removed: Record<string, number> = {};
  if (o.removed && typeof o.removed === "object" && !Array.isArray(o.removed)) {
    for (const [k, v] of Object.entries(o.removed as Record<string, unknown>)) {
      if (typeof v === "number" && Number.isFinite(v) && v >= 1) removed[k] = Math.floor(v);
    }
  }
  const r = o.reason;
  let reason: ApiErrorBody | null = null;
  if (r && typeof r === "object" && typeof (r as Record<string, unknown>).code === "string") {
    const b = r as Record<string, unknown>;
    reason = { code: String(b.code), fr: typeof b.fr === "string" ? b.fr : "", en: typeof b.en === "string" ? b.en : "" };
  }
  // Prêt ou en préparation sans extension connue : rien n'est offert ni annoncé / no known extension: nothing offered.
  const state = (o.state === "ready" || o.state === "preparing") && !ext ? "none" : (o.state as FileExport["state"]);
  return {
    state,
    ext: state === "ready" || state === "preparing" ? ext : null,
    layout: o.layout === true,
    removed: state === "ready" ? removed : {},
    reason: state === "unavailable" ? reason : null,
    text_docx: o.text_docx === true,
    text_pdf: o.text_pdf === true,
  };
}

/** Le fichier dans son format se prépare : l'écran relit le détail toutes les PREPARING_POLL_MS jusqu'au changement.
 *  The same-format file is being prepared: the screen reads the detail again every PREPARING_POLL_MS until it changes. */
export function isPreparing(detail: DetailLike | null | undefined): boolean {
  return fileExportOf(detail)?.state === "preparing";
}

/** Éléments du menu Exporter, dans leur ordre / the Export menu's items, in order. */
export function exportChoices(detail: DetailLike | null | undefined, t: Dict): ExportChoice[] {
  const m = t.doc.exportMenu;
  const fe = fileExportOf(detail);
  const out: ExportChoice[] = [];
  if (fe?.state === "ready" && fe.ext) {
    const delimited = fe.ext === "csv" || fe.ext === "tsv";
    const hint = delimited ? m.fileHintDelimited : fe.layout ? m.fileHint : m.fileHintValues;
    out.push({ key: "file", format: "file", ext: fe.ext, label: m.file[fe.ext] ?? `.${fe.ext}`, hint });
  } else if (fe?.state === "preparing" && fe.ext) {
    // Grisé tant qu'il se prépare : le serveur refuserait l'export (409 file_preparing).
    // Greyed out while being prepared: the server would refuse the export (409 file_preparing).
    out.push({ key: "file", format: "file", ext: fe.ext, label: m.file[fe.ext] ?? `.${fe.ext}`, hint: m.filePreparing, preparing: true });
  }
  if (fe?.text_pdf) out.push({ key: "pdf", format: "pdf", ext: "pdf", label: m.pdf, hint: m.pdfHint });
  // Jamais deux « Word (.docx) » : le fichier dans son format passe avant le Word en texte seul.
  // Never two "Word (.docx)": the same-format file wins over the text-only Word file.
  const sameDocx = (fe?.state === "ready" || fe?.state === "preparing") && fe.ext === "docx";
  if (fe?.text_docx && !sameDocx) out.push({ key: "docx", format: "docx", ext: "docx", label: m.docx, hint: m.docxHint });
  for (const f of TEXT_EXPORTS) out.push({ key: f, format: f, ext: f, label: m[f], hint: m[`${f}Hint` as "mdHint"] });
  return out;
}

/** Ce que le fichier prêt ne reprend pas : au plus REMOVED_SHOWN genres nommés, « … » s'il y en a d'autres, puis
 *  toujours l'auteur et les autres propriétés du fichier. / What the ready file leaves out: at most REMOVED_SHOWN
 *  named kinds, "…" when there are others, then always the author and the other file properties. */
export function removedItems(removed: Record<string, number>, t: Dict): string[] {
  const m = t.doc.exportMenu;
  const named: string[] = [];
  let others = false;
  for (const [k, n] of Object.entries(removed)) {
    if (!(typeof n === "number" && n >= 1) || k === "properties") continue;
    if (!(REMOVED_ORDER as readonly string[]).includes(k) || !m.removed[k]) others = true;
  }
  for (const k of REMOVED_ORDER) {
    const n = removed[k];
    if (typeof n === "number" && n >= 1 && m.removed[k]) named.push(m.removed[k](n));
  }
  const shown = named.slice(0, REMOVED_SHOWN);
  if (named.length > REMOVED_SHOWN || others) shown.push(m.removedMore);
  shown.push(m.removedProperties);
  return shown;
}

/** Notes de l'en-tête du menu sur le fichier dans son format : ce qu'il ne reprend pas, ou pourquoi il manque (raison
 *  du serveur, dans la langue de l'interface). Les notes des décisions en attente et de l'analyse inachevée restent
 *  avant elles (Document.tsx). / Header notes about the same-format file: what it leaves out, or why it is missing
 *  (the server's reason, in the UI language). The pending-decision and unfinished-analysis notes stay before them. */
export function fileNotes(detail: DetailLike | null | undefined, t: Dict, lang: Lang): string[] {
  const m = t.doc.exportMenu;
  const fe = fileExportOf(detail);
  if (!fe) return [];
  if (fe.state === "ready") return [m.removedNote(removedItems(fe.removed, t))];
  if (fe.state === "unavailable") {
    const r = fe.reason;
    const reason = r ? ((lang === "en" ? r.en : r.fr) || r.fr || r.en).trim() : "";
    return [m.unavailable(reason)];
  }
  return [];
}

/** Partie du nom tirée du titre public, comme report.safe_filename : extension finale ôtée, signes interdits par
 *  Windows remplacés, 120 signes au plus ; « document » s'il ne reste rien. Jamais `detail.title`, qui peut répéter un
 *  texte masqué dans la version finale (C10). / Stem from the public title, like report.safe_filename; never
 *  `detail.title`, which may repeat a text masked in the final version. */
export function fileStem(title: unknown): string {
  let stem = typeof title === "string" && title.trim() ? title : "document";
  const dot = stem.lastIndexOf(".");
  if (dot > 0 && /^[A-Za-z0-9]{1,10}$/.test(stem.slice(dot + 1))) stem = stem.slice(0, dot);
  const bad = '<>:"/\\|?*';
  let clean = "";
  let inBad = false;
  for (const c of stem) {
    const isBad = c.charCodeAt(0) < 32 || bad.includes(c);
    if (isBad && !inBad) clean += "_";
    else if (!isBad) clean += c;
    inBad = isBad;
  }
  clean = clean.replace(/^[ ._]+|[ ._]+$/g, "");
  return (clean || "document").slice(0, 120);
}

/** Nom proposé par « Enregistrer sous », le même que celui du serveur : « <titre> - version protégée.docx »,
 *  « - version finale » dès qu'une décision existe, « - rapport RGPD » pour le rapport et les données.
 *  Name offered by Save as, the server's own: "<title> - protected version.docx", "- final version" once a decision
 *  exists, "- GDPR report" for the report and the data. */
export function exportFileName(detail: DetailLike, choice: Pick<ExportChoice, "format" | "ext">, t: Dict): string {
  const m = t.doc.exportMenu;
  const which =
    choice.format === "html" || choice.format === "json"
      ? m.nameReport
      : detail.final_markdown !== null && detail.final_markdown !== undefined
        ? m.nameFinal
        : m.nameProtected;
  return `${fileStem(detail.export_title)} - ${which}.${choice.ext}`;
}
