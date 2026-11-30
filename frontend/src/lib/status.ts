/* Mises à jour de l'état de l'application par les événements du serveur (pures, testées).
   Application status updates from server events (pure, tested). */

import type { Status } from "../api/types";
import type { Dict } from "../i18n/fr";

/** Contrat C16 : consigne de « J'ai déjà le fichier… » dans un navigateur (pas de sélecteur de fichier natif). Elle
 *  nomme le dossier où le serveur range les modèles (models.dir : « models » à côté de GardienRGPD.exe en mode
 *  portable) ; un serveur plus ancien ne le dit pas : l'ancienne phrase, faite du dossier des données, reste.
 *  Contract C16: the browser hint of "I already have the file…" names the folder the server puts models in; an older
 *  server does not tell it, so the old sentence built from the data folder stays. */
export function haveFileHint(
  status: { models?: { dir?: unknown } | null; data_dir: string },
  a: Pick<Dict["settings"]["ai"], "haveFileBrowser" | "haveFileBrowserModels">,
): string {
  const dir = status.models?.dir;
  return typeof dir === "string" && dir.trim() !== "" ? a.haveFileBrowserModels(dir) : a.haveFileBrowser(status.data_dir);
}

/** Contrat C11 : avertissement du serveur sur le support du dossier des données (FAT, exFAT : les droits d'accès de
 *  Windows n'y sont pas gardés), dans la langue de l'interface ; null quand il n'y en a pas (ou serveur plus ancien).
 *  Contract C11: the server's warning about the data folder's drive, in the UI language; null when there is none. */
export function storageWarning(status: Pick<Status, "storage"> | null | undefined, lang: "fr" | "en"): string | null {
  const w = status?.storage?.warning;
  if (!w || typeof w !== "object") return null;
  const text = (lang === "en" ? w.en : w.fr) || w.fr || w.en;
  return typeof text === "string" && text.trim() !== "" ? text : null;
}

/** Contrat C7 : la vérification SHA-256 d'un modèle installé est finie. Le modèle prend tout de suite son verdict
 *  (« Vérification de l'empreinte en cours… » disparaît), puis l'état complet est relu.
 *  Contract C7: the SHA-256 check of an installed model ended. The model gets its verdict at once (the "checking"
 *  line goes away), then the full status is reloaded. */
export function withModelVerified(status: Status, key: string, verified: boolean): Status {
  let changed = false;
  const installed = status.models.installed.map((m) => {
    if (m.key !== key || m.verified === verified) return m;
    changed = true;
    return { ...m, verified };
  });
  return changed ? { ...status, models: { ...status.models, installed } } : status;
}
