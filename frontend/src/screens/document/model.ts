/* Calculs d'affichage d'un document (purs) / display computations for a document (pure functions). */

import type { Decision, DocumentDetail, Finding, Risk, Section, TaxonomyCategory } from "../../api/types";
import type { Dict } from "../../i18n";
import { legalPlain, type Lang } from "../../lib/format";
import { findExcerpt } from "../../lib/markdown";
import { hasModelResult, maxRisk, pendingSections, riskRank } from "../../lib/analysis";
import type { Deco } from "../../components/SafeMarkdown";

export const PROCESSING_STATUSES = new Set(["converting", "anonymizing", "queued", "analyzing"]);

/** Un passage est signalé s'il porte un constat (IA ou indice) / a passage is flagged if it has any finding. */
export function isFlagged(s: Section): boolean {
  return s.findings.length > 0 || (s.level !== null && s.level !== "aucun");
}

export function sectionLevel(s: Section): Risk | null {
  return s.level ?? maxRisk(s.findings.map((f) => f.level));
}

/** Titre court d'un passage pour le plan : son titre, sinon ses premiers mots / short title for the outline. */
export function sectionTitle(s: Section, max = 72): string {
  if (s.heading && s.heading.trim()) return s.heading.trim();
  const plain = s.text
    .replace(/<!--[\s\S]*?-->/g, " ")
    .replace(/^\s{0,3}#{1,6}\s+/gm, "")
    .replace(/^\s*[-*+]\s+/gm, "")
    .replace(/^\s*\|?\s*:?-{2,}.*$/gm, "")
    .replace(/[|*`>]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
  if (plain.length <= max) return plain;
  const cut = plain.slice(0, max);
  const sp = cut.lastIndexOf(" ");
  return `${(sp > max * 0.6 ? cut.slice(0, sp) : cut).trimEnd()}…`;
}

export function modelFindings(s: Section): Finding[] {
  return s.findings.filter((f) => f.source === "modele");
}

export function cueFindings(s: Section): Finding[] {
  return s.findings.filter((f) => f.source === "indice");
}

export function categoriesOf(s: Section): string[] {
  const seen: string[] = [];
  const ordered = [...s.findings].sort((a, b) => riskRank(b.level) - riskRank(a.level) || (a.source === "modele" ? -1 : 1));
  for (const f of ordered) if (!seen.includes(f.category)) seen.push(f.category);
  return seen;
}

export function hasVerifiedModelExcerpt(s: Section): boolean {
  return s.findings.some((f) => f.source === "modele" && f.verified && !!f.excerpt);
}

/** Surlignage des extraits cités dans le texte du passage / highlights of cited excerpts in the passage text. */
export function excerptDecos(s: Section, catLabel: (code: string) => string): Deco[] {
  const out: Deco[] = [];
  s.findings.forEach((f, i) => {
    if (!f.excerpt || !f.verified) return;
    const pos = findExcerpt(s.text, f.excerpt);
    if (!pos) return;
    if (out.some((d) => d.s < pos[1] && d.e > pos[0])) return;
    out.push({ s: pos[0], e: pos[1], cls: `ex risk-${f.level}`, title: catLabel(f.category), id: `${s.id}-${i}` });
  });
  return out.sort((a, b) => a.s - b.s);
}

/** Extrait avec un peu de contexte, pour la fiche / excerpt with some context, for the card. */
export function excerptContext(text: string, excerpt: string, pad = 70): { text: string; s: number; e: number } | null {
  const pos = findExcerpt(text, excerpt);
  if (!pos) return null;
  // Le contexte reste dans la ligne de l'extrait : pas de titre ni de marque de bloc autour.
  // Context stays within the excerpt's line: no heading or block marker around it.
  const lineStart = text.lastIndexOf("\n", pos[0] - 1) + 1;
  const nl = text.indexOf("\n", pos[1]);
  const lineEnd = nl < 0 ? text.length : nl;
  let a = Math.max(lineStart, pos[0] - pad);
  let b = Math.min(lineEnd, pos[1] + pad);
  if (a > lineStart) {
    const sp = text.indexOf(" ", a);
    if (sp >= 0 && sp < pos[0]) a = sp + 1;
  } else {
    const marker = /^(?:#{1,6}\s+|[-*+]\s+|\d{1,3}[.)]\s+|>\s?|\|\s*)/.exec(text.slice(a, pos[0]));
    if (marker) a += marker[0].length;
  }
  if (b < lineEnd) {
    const sp = text.lastIndexOf(" ", b);
    if (sp > pos[1]) b = sp;
  }
  const raw = text.slice(a, b).replace(/\n+/g, " ");
  const pre = a > lineStart ? "… " : "";
  const post = b < lineEnd ? " …" : "";
  return { text: `${pre}${raw}${post}`, s: pre.length + (pos[0] - a), e: pre.length + (pos[1] - a) };
}

/** Phrase simple qui explique le passage / plain sentence that explains the passage. */
export function plainSentence(s: Section, t: Dict, lang: Lang, cats: Map<string, TaxonomyCategory>): string {
  const model = modelFindings(s);
  if (model.length) {
    const codes: string[] = [];
    for (const f of model) if (!codes.includes(f.category)) codes.push(f.category);
    const parts = codes.map((c) => {
      const about = t.cat.about[c] ?? t.cat.aboutFallback;
      const cat = cats.get(c);
      return cat ? `${about} (${legalPlain(cat.legal, lang)})` : about;
    });
    return t.card.sentence(parts);
  }
  const cue = cueFindings(s)[0];
  if (cue) {
    const cat = cats.get(cue.category);
    const label = cat ? (lang === "fr" ? cat.label_fr : cat.label_en) : cue.category;
    return t.card.cueSentence(cue.excerpt ?? "", label);
  }
  return "";
}

export interface LevelCounts {
  eleve: number;
  moyen: number;
  faible: number;
  aucun: number;
  /** Pas encore lus par l'IA / not read by the AI yet. */
  waiting: number;
  /** Analyse en échec (indices lexicaux seulement) / analysis failed (lexical cues only). */
  failed: number;
}

/** Passages par niveau, d'après l'IA seulement : un passage sans résultat valable est « pas encore lu » ou « en échec »,
 *  même s'il porte un indice lexical. / Passages by level, from the AI only: without a valid result a passage is
 *  "not read yet" or "failed", even when it carries a lexical cue. */
export function levelCounts(sections: Section[]): LevelCounts {
  const c: LevelCounts = { eleve: 0, moyen: 0, faible: 0, aucun: 0, waiting: 0, failed: 0 };
  for (const s of sections) {
    if (!hasModelResult(s)) {
      if (s.ok) c.waiting++;
      else c.failed++;
      continue;
    }
    const lvl = sectionLevel(s);
    if (lvl && lvl !== "aucun") c[lvl]++;
    else c.aucun++;
  }
  return c;
}

export function pendingCount(d: DocumentDetail): number {
  return Math.max(d.pending_decisions ?? 0, pendingSections(d.sections));
}

export function isDecided(dec: Decision | null): boolean {
  return dec !== null && dec !== "pending";
}
