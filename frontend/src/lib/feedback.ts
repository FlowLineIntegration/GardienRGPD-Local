/* Centre de retours : contenu envoyé et cache de l'adresse GitHub (pur, testé) / feedback payload and URL cache. */

import type { FeedbackField } from "../api/types";

/** Champs texte et listes envoyés à /api/feedback/check et /url / text and dropdown fields sent to the API. */
export function feedbackPayload(fields: Pick<FeedbackField, "id" | "type">[], values: Record<string, string>): Record<string, string> {
  const out: Record<string, string> = {};
  for (const f of fields) {
    if (f.type === "input" || f.type === "textarea" || f.type === "dropdown") {
      if (values[f.id]) out[f.id] = values[f.id];
    }
  }
  return out;
}

/** Empreinte du contenu, pour savoir si une vérification ou une adresse vaut encore / content fingerprint. */
export function payloadKey(payload: Record<string, string>): string {
  return JSON.stringify(payload);
}

export interface Cached<T> {
  key: string;
  value: T;
}

/** Valeur gardée seulement si elle a été calculée pour ce contenu exact : après « Remplacer par des balises », l'adresse
 *  et le texte à copier sont recalculés, jamais repris avec les données d'avant.
 *  Cached value only if computed for this exact content: after "Replace with placeholders" the URL and text to copy are
 *  rebuilt, never reused with the previous data. */
export function cachedFor<T>(entry: Cached<T> | null, key: string): T | null {
  return entry && entry.key === key ? entry.value : null;
}
