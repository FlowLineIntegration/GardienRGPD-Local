/* Langue de l'interface / UI language: French by default, English as the second language. */

import { useApp } from "../state/store";
import type { Lang } from "../lib/format";
import { en } from "./en";
import { fr, type Dict } from "./fr";

export type { Dict, Lang };

export function dictFor(lang: Lang): Dict {
  return lang === "en" ? en : fr;
}

/** Textes de la langue courante / strings of the current language. */
export function useT(): Dict {
  return dictFor(useApp((s) => s.lang));
}

export function useLang(): Lang {
  return useApp((s) => s.lang);
}
