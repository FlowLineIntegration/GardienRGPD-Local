/* Lecture du corps d'erreur de l'API (pure, testée) / reading the API error body (pure, tested).
   Le serveur répond toujours {"error": {code, fr, en}} : 401 unauthorized, 403 peer_refused (connexion hors de la
   session Windows de l'utilisateur), 400 network_path (fichier sur un lecteur réseau), 409 analysis_running… Le message
   du serveur est montré tel quel, dans la langue de l'interface ; sans corps lisible, un message générique.
   The server always answers {"error": {code, fr, en}}; its message is shown as is, else a generic one. */

import type { ApiErrorBodyWithFiles, ImportError } from "./types";

/** Message générique d'une réponse sans corps lisible / generic message for a response without a readable body. */
export function genericError(status: number): ApiErrorBodyWithFiles {
  return {
    code: `http_${status}`,
    fr: "L’opération n’a pas abouti. Réessayez dans un instant.",
    en: "The operation did not complete. Try again in a moment.",
  };
}

function importErrors(value: unknown): ImportError[] | undefined {
  if (!Array.isArray(value)) return undefined;
  const out: ImportError[] = [];
  for (const item of value) {
    if (!item || typeof item !== "object") continue;
    const e = item as Record<string, unknown>;
    if (typeof e.code !== "string") continue;
    out.push({
      index: typeof e.index === "number" ? e.index : -1,
      code: e.code,
      fr: typeof e.fr === "string" ? e.fr : "",
      en: typeof e.en === "string" ? e.en : "",
    });
  }
  return out.length ? out : undefined;
}

/** Corps d'erreur à montrer, d'après le JSON reçu (ou null s'il n'était pas lisible) / error body to show.
 *  Un champ fr ou en manquant reprend le message générique, jamais une chaîne vide ; `errors` (liste par fichier d'un
 *  ajout refusé en entier) est gardé s'il est présent. / A missing fr or en falls back to the generic message; the
 *  per-file `errors` list of a fully refused import is kept when present. */
export function errorBody(status: number, data: unknown): ApiErrorBodyWithFiles {
  const fallback = genericError(status);
  const error = data && typeof data === "object" ? (data as { error?: unknown }).error : undefined;
  if (!error || typeof error !== "object") return fallback;
  const e = error as Record<string, unknown>;
  if (typeof e.code !== "string" || !e.code) return fallback;
  const fr = typeof e.fr === "string" && e.fr.trim() ? e.fr : fallback.fr;
  const en = typeof e.en === "string" && e.en.trim() ? e.en : fallback.en;
  const files = importErrors(e.errors);
  return files ? { code: e.code, fr, en, errors: files } : { code: e.code, fr, en };
}
