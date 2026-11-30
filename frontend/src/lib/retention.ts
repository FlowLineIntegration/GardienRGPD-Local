/* Confidentialité : quand faut-il confirmer avant d'enregistrer (pur, testé) / privacy: when to confirm first.
   Contrat C6 : « Garder l'original » et la durée de conservation valent aussi pour les originaux déjà gardés (le
   serveur les applique dès l'enregistrement : limitation de la conservation, RGPD art. 5.1.e). Désactiver l'un ou
   raccourcir l'autre peut donc effacer des originaux tout de suite : l'interface le mesure d'abord
   (GET /api/originals/impact) et demande confirmation ; rien n'est enregistré si l'utilisateur annule.
   Contract C6: both settings also apply to originals already kept (the server applies them on save). Turning one off
   or shortening the other can erase originals at once: the UI measures it first and asks for confirmation; nothing is
   saved on Cancel. */

import type { OriginalImpact, Settings } from "../api/types";

export type PrivacySettings = Pick<Settings, "keep_original" | "retention_days">;

/** Ce changement peut-il effacer des originaux déjà gardés ? Désactiver « Garder l'original », ou raccourcir le délai.
 *  Can this change erase originals already kept? Turning "keep the original" off, or shortening the period. */
export function mayErase(current: PrivacySettings, patch: Partial<PrivacySettings>): boolean {
  if (!current.keep_original) return false; // rien n'est gardé / nothing is kept
  const keep = patch.keep_original ?? current.keep_original;
  const days = patch.retention_days ?? current.retention_days;
  return !keep || days < current.retention_days;
}

/** Faut-il confirmer ? Mesure indisponible (null) : oui, jamais d'effacement sans accord ; sinon, si au moins un
 *  original serait effacé tout de suite. / Must the user confirm? Unknown impact: yes, never erase without consent;
 *  otherwise when at least one original would be erased at once. */
export function needsEraseConfirm(impact: OriginalImpact | null): boolean {
  return impact === null || impact.erased_now > 0;
}

/** Réglages à demander au serveur pour mesurer un changement / settings to send to measure a change. */
export function impactQuery(current: PrivacySettings, patch: Partial<PrivacySettings>): PrivacySettings {
  return {
    keep_original: patch.keep_original ?? current.keep_original,
    retention_days: patch.retention_days ?? current.retention_days,
  };
}
