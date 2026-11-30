/* Étapes numérotées : terminé, en cours, à venir (mot + forme) / numbered steps: done, current, upcoming. */

import type { ReactNode } from "react";
import { Check } from "lucide-react";

export type StepState = "done" | "current" | "waiting" | "error";

export interface StepItem {
  label: ReactNode;
  state: StepState;
  detail?: ReactNode;
}

export function Stepper({ steps, label, stateWords }: { steps: StepItem[]; label: string; stateWords: Record<StepState, string> }) {
  return (
    <ol className="stepper" aria-label={label}>
      {steps.map((s, i) => (
        <li key={i} className={`step step-${s.state}`} aria-current={s.state === "current" ? "step" : undefined}>
          <span className="step-num" aria-hidden="true">
            {s.state === "done" ? <Check strokeWidth={3} /> : i + 1}
          </span>
          <span className="step-text">
            <span className="step-label">{s.label}</span>
            <span className="vh">, {stateWords[s.state]}</span>
            {s.detail ? <span className="step-detail">{s.detail}</span> : null}
          </span>
        </li>
      ))}
    </ol>
  );
}

/** Points d'étape (premier lancement) / step dots (first launch). */
export function StepDots({ total, current, label }: { total: number; current: number; label: string }) {
  return (
    <div className="step-dots" aria-label={label}>
      {Array.from({ length: total }, (_, i) => (
        <span key={i} className={i === current ? "dot is-on" : i < current ? "dot is-done" : "dot"} />
      ))}
    </div>
  );
}
