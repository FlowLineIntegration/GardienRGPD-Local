/* Puces : balises orange dans le texte (impair plein, pair cerné) et catégories de sens.
   Chips: orange placeholders in the text (odd filled, even outlined) and meaning categories.
   Les balises et les risques n'ont jamais la même forme / placeholders and risks never share a shape. */

import type { ReactNode } from "react";
import type { TaxonomyCategory } from "../api/types";
import { legalShort, type Lang } from "../lib/format";
import { CategoryIcon } from "./icons";

export interface PlaceholderProps {
  tag: string;
  n: number;
  title?: string;
}

/** [PERSONNE_1] : survol = toutes ses mentions s'allument (voir DocumentText) / hover lights all its mentions. */
export function Placeholder({ tag, n, title }: PlaceholderProps) {
  return (
    <span className={`ph ${n % 2 === 1 ? "ph-odd" : "ph-even"}`} data-tag={tag} title={title}>
      [{tag}]
    </span>
  );
}

export function Chip({ children, icon, className }: { children: ReactNode; icon?: ReactNode; className?: string }) {
  return (
    <span className={`chip${className ? ` ${className}` : ""}`}>
      {icon}
      <span>{children}</span>
    </span>
  );
}

/** Catégorie de sens : icône + nom + fondement juridique / meaning category: icon + label + legal basis. */
export function CategoryChip({ code, cat, lang }: { code: string; cat?: TaxonomyCategory; lang: Lang }) {
  const label = cat ? (lang === "fr" ? cat.label_fr : cat.label_en) : code;
  return (
    <span className="chip chip-cat" title={cat ? cat.hint : undefined}>
      <CategoryIcon name={cat?.icon} />
      <span className="chip-cat-label">{label}</span>
      {cat ? <span className="chip-cat-legal">{legalShort(cat.legal, lang)}</span> : null}
    </span>
  );
}
