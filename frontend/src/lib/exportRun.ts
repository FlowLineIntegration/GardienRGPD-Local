/* Déroulé d'un export (pur, testé tel quel dans Node : ses dépendances sont passées en paramètre).
   Un seul export à la fois par document : tant qu'il tourne, l'Exporter de ce document est grisé et un second clic ne
   relance rien. Un export qui dure (grand classeur : 10 à 30 s) montre « Création du fichier… » jusqu'à sa fin. Si le
   fichier dans son format ne peut pas être recréé (file_final_failed), le message d'erreur offre d'un clic le Word en
   texte seul, que le serveur accepte pour tout document qui a du texte.
   How one export runs (pure, tested as is in Node: its dependencies are passed in). One export at a time per document:
   while it runs, that document's Export menu is greyed out and a second click starts nothing. A long export shows
   "Creating the file…" until it ends. When the same-format file cannot be rebuilt (file_final_failed), the error toast
   offers the text-only Word file in one click, which the server accepts for any document with text. */

import type { ExportFormat, ToastLevel } from "../api/types";

/** Textes d'un export, dans la langue de l'interface / texts of an export, in the UI language. */
export interface ExportTexts {
  exported: (path: string) => string;
  downloaded: (name: string) => string;
  reveal: string;
  /** « Création du fichier… » / "Creating the file…". */
  exporting: string;
  /** « Word (.docx), texte seul » / "Word (.docx), text only". */
  textDocx: string;
}

export interface ExportRequest {
  docId: string;
  /** Va à l'API / goes to the API. */
  format: ExportFormat;
  /** Extension du fichier enregistré / extension of the saved file. */
  ext: string;
  /** Nom proposé par « Enregistrer sous » / name offered by Save as. */
  defaultName: string;
  /** Nom proposé pour le Word en texte seul offert sur file_final_failed (sinon, pas d'action).
   *  Name offered for the text-only Word file offered on file_final_failed (none: no action). */
  docxName?: string;
}

export interface ToastAction {
  label: string;
  run: () => void;
}

/** Ce dont l'export a besoin (store.ts branche les vraies fonctions) / what an export needs (store.ts wires them). */
export interface ExportDeps {
  whenReady: () => Promise<unknown>;
  /** Chemin choisi ; null : annulé ; undefined : pas de fenêtre native (téléchargement du navigateur).
   *  Chosen path; null: cancelled; undefined: no native window (browser download). */
  saveFile: (defaultName: string, ext: string) => Promise<string | null | undefined>;
  exportTo: (docId: string, format: ExportFormat, path: string) => Promise<{ path: string }>;
  exportDownload: (docId: string, format: ExportFormat, ext: string) => Promise<{ blob: Blob; filename: string }>;
  saveBlob: (download: { blob: Blob; filename: string }) => void;
  reveal: (path: string) => void;
  /** Montre un message et rend son numéro ; `busy` : roue qui tourne, reste jusqu'à dismissToast.
   *  Shows a toast and returns its id; `busy`: spinner, stays until dismissToast. */
  toast: (level: ToastLevel, text: string, action?: ToastAction, opts?: { busy?: boolean }) => number;
  dismissToast: (id: number) => void;
  /** Message d'une erreur dans la langue de l'interface / an error's message in the UI language. */
  errorText: (err: unknown) => string;
  /** Code d'une erreur de l'API, sinon null / an API error's code, else null. */
  errorCode: (err: unknown) => string | null;
  isBusy: (docId: string) => boolean;
  setBusy: (docId: string, busy: boolean) => void;
  later: (fn: () => void, ms: number) => unknown;
  cancel: (handle: unknown) => void;
}

/** Délai avant « Création du fichier… » : un export en texte, presque instantané, ne le montre pas.
 *  Delay before "Creating the file…": a near-instant text export does not show it. */
export const PROGRESS_DELAY_MS = 400;

export type ExportOutcome = "done" | "cancelled" | "busy" | "error";

export async function runExport(req: ExportRequest, texts: ExportTexts, deps: ExportDeps): Promise<ExportOutcome> {
  // Jamais deux exports du même document en même temps (chaque « file » lance un processus isolé de 2 Go au plus).
  // Never two exports of one document at once (each "file" export starts an isolated process of up to 2 GB).
  if (deps.isBusy(req.docId)) return "busy";
  deps.setBusy(req.docId, true);
  let timer: unknown = null;
  let progress: number | null = null;
  const stopProgress = () => {
    if (timer !== null) deps.cancel(timer);
    timer = null;
    if (progress !== null) deps.dismissToast(progress);
    progress = null;
  };
  try {
    await deps.whenReady();
    const path = await deps.saveFile(req.defaultName, req.ext);
    if (path === null) return "cancelled"; // annulé / cancelled
    timer = deps.later(() => {
      timer = null;
      progress = deps.toast("info", texts.exporting, undefined, { busy: true });
    }, PROGRESS_DELAY_MS);
    if (path !== undefined) {
      const res = await deps.exportTo(req.docId, req.format, path);
      stopProgress();
      deps.toast("success", texts.exported(res.path), { label: texts.reveal, run: () => deps.reveal(res.path) });
      return "done";
    }
    const dl = await deps.exportDownload(req.docId, req.format, req.ext);
    stopProgress();
    deps.saveBlob(dl);
    deps.toast("success", texts.downloaded(dl.filename));
    return "done";
  } catch (err) {
    stopProgress();
    // Fichier impossible à recréer : le Word en texte seul, d'un clic / file not rebuilt: the text-only Word, in one click.
    const docxName = req.docxName;
    const fallback: ToastAction | undefined =
      deps.errorCode(err) === "file_final_failed" && req.format === "file" && docxName
        ? {
            label: texts.textDocx,
            run: () => void runExport({ docId: req.docId, format: "docx", ext: "docx", defaultName: docxName }, texts, deps),
          }
        : undefined;
    deps.toast("error", deps.errorText(err), fallback);
    return "error";
  } finally {
    stopProgress();
    deps.setBusy(req.docId, false);
  }
}
