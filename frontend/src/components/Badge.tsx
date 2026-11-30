/* Niveau de risque : jamais la couleur seule — un mot, une icône, une barre ou une jauge.
   Risk level: never colour alone — a word, an icon, a bar or a gauge. */

import type { ReactNode } from "react";
import { CircleCheck, CircleDashed, Info, OctagonExclamationPoint, TriangleExclamationPoint } from "lucide-react";
import type { DocStatus, Risk } from "../api/types";
import { useT } from "../i18n";
import { maxRisk, riskRank } from "../lib/analysis";

export { maxRisk, riskRank };

/** Icône du niveau : rond coché, « i », triangle, octogone / level icon: check, info, triangle, octagon. */
export function RiskIcon({ level, size = "1.15em" }: { level: Risk; size?: string | number }) {
  const props = { width: size, height: size, "aria-hidden": true as const, strokeWidth: 2.2, className: "risk-icon" };
  switch (level) {
    case "aucun":
      return <CircleCheck {...props} />;
    case "faible":
      return <Info {...props} />;
    case "moyen":
      return <TriangleExclamationPoint {...props} />;
    case "eleve":
      return <OctagonExclamationPoint {...props} />;
  }
}

export interface RiskBadgeProps {
  level: Risk | null;
  /** Mot court (listes) ou complet / short word (lists) or full label. */
  short?: boolean;
  /** Pas encore analysé : badge neutre / not analysed yet: neutral badge. */
  pendingLabel?: string;
  large?: boolean;
  /** Niveau provisoire (analyse incomplète) : dit en toutes lettres / provisional level, said in words. */
  provisional?: boolean;
}

export function RiskBadge({ level, short, pendingLabel, large, provisional }: RiskBadgeProps) {
  const t = useT();
  if (!level) {
    if (!pendingLabel) return null;
    return <span className={`risk-badge risk-none${large ? " risk-badge-lg" : ""}`}>{pendingLabel}</span>;
  }
  const word = short ? t.risk.short[level] : t.risk[level];
  return (
    <span className={`risk-badge risk-${level}${large ? " risk-badge-lg" : ""}${provisional ? " is-provisional" : ""}`}>
      <RiskIcon level={level} />
      <span>{word}</span>
      {provisional ? <span className="risk-prov">({t.risk.provisional})</span> : null}
    </span>
  );
}

/** Analyse incomplète : badge neutre, jamais « aucun risque » / incomplete analysis: neutral badge, never "no risk". */
export function IncompleteBadge({ short, large }: { short?: boolean; large?: boolean }) {
  const t = useT();
  return (
    <span className={`risk-badge risk-none is-incomplete${large ? " risk-badge-lg" : ""}`}>
      <CircleDashed className="risk-icon" width="1.15em" height="1.15em" strokeWidth={2.2} aria-hidden="true" />
      <span>{short ? t.risk.incompleteShort : t.risk.incomplete}</span>
    </span>
  );
}

/** Jauge en 3 segments (aucun = 0) / 3-segment gauge (none = 0). */
export function RiskGauge({ level, label }: { level: Risk | null; label: string }) {
  const filled = level ? riskRank(level) : 0;
  return (
    <div className={`gauge risk-${level ?? "none"}`} role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={3} aria-valuenow={filled}>
      {[1, 2, 3].map((i) => (
        <span key={i} className={i <= filled ? "gauge-seg is-on" : "gauge-seg"} />
      ))}
    </div>
  );
}

export type StatusKind = "wait" | "run" | "done" | "err";

export function statusKind(s: DocStatus): StatusKind {
  if (s === "error") return "err";
  if (s === "analyzed" || s === "ready") return "done";
  if (s === "queued") return "wait";
  return "run";
}

/** Carré d'état (vide, demi, plein, rouge), toujours suivi d'un mot / status square, always followed by a word. */
export function StatusMark({ status, label }: { status: DocStatus; label?: ReactNode }) {
  const t = useT();
  const kind = statusKind(status);
  return (
    <span className={`status status-${kind}`}>
      <span className="status-sq" aria-hidden="true" />
      <span>{label ?? t.status[status]}</span>
    </span>
  );
}

/** Petite étiquette neutre / small neutral tag. */
export function Tag({ children, tone = "neutral" }: { children: ReactNode; tone?: "neutral" | "ink" | "sig" }) {
  return <span className={`tag tag-${tone}`}>{children}</span>;
}
