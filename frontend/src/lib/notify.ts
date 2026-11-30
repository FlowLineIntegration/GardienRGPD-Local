/* Règles des messages passagers et des ajouts refusés (pures, testées) / toast and refused-import rules (pure, tested). */

import type { ImportError, ToastLevel } from "../api/types";

/** Durée d'un message, ou null s'il reste jusqu'à sa fermeture. Un message qui porte une action (« Afficher »,
 *  « Voir la version finale ») ne disparaît pas tout seul : au clavier ou à la loupe, on doit avoir le temps de
 *  l'atteindre (WCAG 2.2.1). / Lifetime of a toast, or null when it stays until closed: a toast with an action never
 *  disappears on its own, so keyboard and magnifier users can reach it (WCAG 2.2.1). */
export function toastLifetime(level: ToastLevel, hasAction: boolean): number | null {
  if (hasAction) return null;
  return level === "error" ? 12_000 : 5_500;
}

/** Fichiers refusés pour une même raison / files refused for the same reason. */
export interface RefusalGroup {
  /** Nom de chaque fichier, null s'il n'est pas connu / each file's name, null when unknown. */
  names: (string | null)[];
  /** Raison du serveur dans la langue de l'interface, déjà mise en forme (quotedReason), peut être vide.
   *  Server reason in the UI language, already formatted (quotedReason), may be empty. */
  reason: string;
}

/** Textes d'un ajout refusé (dictionnaire « importing ») ; chaque raison arrive déjà mise en forme (quotedReason).
 *  Texts of a refused import; each reason arrives already formatted. */
export interface RefusalTexts {
  /** Un seul fichier refusé / one refused file. */
  refused: (name: string | null, reason: string) => string;
  /** Plusieurs fichiers refusés, regroupés par raison / several refused files, grouped by reason. */
  refusedMany: (count: number, groups: RefusalGroup[]) => string;
  /** Aucun fichier ajouté, une seule raison connue (celle du premier refus) / none added, only the first reason known. */
  noneAdded: (names: (string | null)[], reason: string) => string;
}

type Lang = "fr" | "en";

/** Noms propres qu'un message du serveur peut porter en tête / proper nouns a server message may start with. */
const PROPER = /^(Claude|Gardien|GDPR|GDPRGuardian|Windows|GitHub|Olala|OVHcloud|Anthropic|Microsoft|Hugging|Excel|Word|PowerPoint)\b/;

/** Raison citée après « : » ou entre parenthèses : minuscule initiale (« Format… » → « format… »), sauf sigle
 *  (« PDF illisible ») ou nom propre (« Claude… ») ; point final retiré (F5).
 *  Reason quoted after a colon or in brackets: lowercase first letter, except acronyms and proper nouns; no final stop. */
export function quotedReason(reason: string): string {
  const s = reason.trim().replace(/[.\s]+$/, "");
  if (PROPER.test(s)) return s;
  return /^\p{Lu}\p{Ll}/u.test(s) ? s.charAt(0).toLowerCase() + s.slice(1) : s;
}

function reasonOf(e: { fr?: string; en?: string }, lang: Lang): string {
  return quotedReason((lang === "en" ? e.en : e.fr) || e.fr || e.en || "");
}

/** Un seul message pour tous les fichiers refusés d'un ajout (UX-8) : chaque nom y figure, avec la raison du serveur.
 *  Ainsi ni « Document ajouté » ni aucun refus ne se perd dans la limite de trois messages à l'écran.
 *  One message for every refused file of an import: each name is in it, with the server reason, so neither the
 *  success toast nor any refusal is lost to the three-toast limit. */
export function importRefusalSummary(
  errors: ImportError[] | undefined,
  names: (string | null | undefined)[],
  lang: Lang,
  texts: RefusalTexts,
): string | null {
  const list = errors ?? [];
  if (!list.length) return null;
  const groups: RefusalGroup[] = [];
  for (const e of list) {
    const reason = reasonOf(e, lang);
    const name = typeof e.index === "number" && e.index >= 0 ? names[e.index] ?? null : null;
    const group = groups.find((g) => g.reason === reason);
    if (group) group.names.push(name);
    else groups.push({ names: [name], reason });
  }
  if (list.length === 1) return texts.refused(groups[0].names[0], groups[0].reason);
  return texts.refusedMany(list.length, groups);
}

/** Erreurs qui ne visent pas un fichier en particulier / errors not about one file in particular. */
const NOT_ABOUT_FILES = new Set(["too_many_files", "request_too_large", "network", "unauthorized", "peer_refused", "bad_origin"]);

/** Ajout refusé en entier (aucun fichier n'est passé) : message qui nomme les fichiers, ou null si l'erreur ne vient
 *  pas d'eux (session, connexion, trop de fichiers…), auquel cas le message du serveur suffit.
 *  Whole import refused (no file accepted): a message naming the files, or null when the error is not about them. */
export function wholeImportRefusal(
  err: { status: number; code: string; fr: string; en: string; files?: ImportError[] },
  names: (string | null | undefined)[],
  lang: Lang,
  texts: RefusalTexts,
): string | null {
  if (err.files?.length) return importRefusalSummary(err.files, names, lang, texts);
  if (err.status < 400 || err.status >= 500 || NOT_ABOUT_FILES.has(err.code) || !names.length) return null;
  const reason = reasonOf(err, lang);
  // Le serveur s'arrête au premier refus : sa raison ne vaut sûrement que pour ce fichier-là.
  // The server stops at the first refusal: its reason surely only applies to that file.
  if (names.length === 1) return texts.refused(names[0] ?? null, reason);
  return texts.noneAdded(names.map((n) => n ?? null), reason);
}

/** Nom affichable d'un chemin Windows ou POSIX / displayable name of a path. */
export function baseName(path: string): string {
  const parts = path.split(/[\\/]/);
  return parts[parts.length - 1] || path;
}
