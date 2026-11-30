/* Carte : surface blanche, filet fin, coins presque carrés / card: white surface, hairline, near-square corners. */

import type { HTMLAttributes, ReactNode } from "react";

export interface CardProps extends Omit<HTMLAttributes<HTMLElement>, "title"> {
  as?: "section" | "div" | "article" | "aside";
  title?: ReactNode;
  titleId?: string;
  actions?: ReactNode;
  tone?: "plain" | "well" | "sig" | "danger";
  pad?: "normal" | "large" | "none";
}

export function Card({ as = "section", title, titleId, actions, tone = "plain", pad = "normal", className, children, ...rest }: CardProps) {
  const Tag = as;
  return (
    <Tag
      className={["card", `card-${tone}`, `card-pad-${pad}`, className].filter(Boolean).join(" ")}
      aria-labelledby={title && titleId ? titleId : undefined}
      {...rest}
    >
      {title || actions ? (
        <header className="card-head">
          {title ? (
            <h2 className="card-title" id={titleId}>
              {title}
            </h2>
          ) : null}
          {actions ? <div className="card-actions">{actions}</div> : null}
        </header>
      ) : null}
      {children}
    </Tag>
  );
}

/** Rangée « intitulé : valeur » d'une liste de détails / a "label: value" row of a details list. */
export function DetailRow({ label, children }: { label: ReactNode; children: ReactNode }) {
  return (
    <div className="detail-row">
      <dt>{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}
