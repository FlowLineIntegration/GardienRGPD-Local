/* Mesure de qualité du second niveau (contrat C4), lue avec prudence / second-level quality measurement (contract C4).
   Pur et testé : aucune valeur hors de 0..1 n'est affichée, et un ancien format ne montre que ce qu'il contient.
   Pure and tested: no value outside 0..1 is shown, and an older format only shows what it holds. */

import type { EvaluationSummary } from "../api/types";

export interface EvaluationView {
  date: string;
  promptVersion: string | null;
  passages: number | null;
  /** Détection : un passage compte comme trouvé s'il porte au moins un signalement / at least one flag per passage. */
  passage: { precision: number; recall: number; f1: number | null; fpRate: number | null };
  /** Bonne catégorie RGPD ; null si la mesure ne la donne pas / right GDPR category; null when not measured. */
  category: { microF1: number; macroF1: number } | null;
  /** Masquage conseillé à tort sur des passages sans donnée sensible / masking wrongly advised on passages with
   *  nothing sensitive. */
  negativesMaskRate: number | null;
}

function frac(v: unknown): number | null {
  return typeof v === "number" && Number.isFinite(v) && v >= 0 && v <= 1 ? v : null;
}

function count(v: unknown): number | null {
  return typeof v === "number" && Number.isInteger(v) && v > 0 ? v : null;
}

/** Status.evaluation → vue, ou null quand rien d'exploitable / view, or null when nothing usable. */
export function normalizeEvaluation(raw: EvaluationSummary | Record<string, unknown> | null | undefined): EvaluationView | null {
  if (!raw || typeof raw !== "object") return null;
  const r = raw as Record<string, unknown>;
  const date = typeof r.date === "string" && r.date ? r.date : null;
  if (!date) return null;
  const p = (r.passage && typeof r.passage === "object" ? r.passage : null) as Record<string, unknown> | null;
  // Format antérieur au contrat C4 (chiffres du passage à plat) / format older than C4 (flat passage figures).
  const precision = frac(p ? p.precision : r.precision);
  const recall = frac(p ? p.recall : r.recall);
  if (precision === null || recall === null) return null;
  const c = (r.category && typeof r.category === "object" ? r.category : null) as Record<string, unknown> | null;
  const microF1 = c ? frac(c.micro_f1) : null;
  const macroF1 = c ? frac(c.macro_f1) : null;
  return {
    date,
    promptVersion: typeof r.prompt_version === "string" && r.prompt_version ? r.prompt_version : null,
    passages: count(r.corpus_passages ?? r.passages),
    passage: {
      precision,
      recall,
      f1: frac(p ? p.f1 : r.f1),
      fpRate: frac(p ? p.fp_rate_negatives : r.false_positive_rate),
    },
    category: microF1 !== null && macroF1 !== null ? { microF1, macroF1 } : null,
    negativesMaskRate: frac(r.negatives_mask_recommended_rate),
  };
}
