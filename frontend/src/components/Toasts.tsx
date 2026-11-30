/* Messages passagers (role=status, annoncés poliment) / transient messages (role=status, polite).
   Survol ou focus : les messages ne disparaissent plus jusqu'à ce qu'on les quitte ; un message qui porte une action
   reste jusqu'à sa fermeture (WCAG 2.2.1). / Hover or focus pauses expiry; a toast with an action stays until closed. */

import type { FocusEvent } from "react";
import { CircleCheck, Info, LoaderCircle, OctagonExclamationPoint, TriangleExclamationPoint, X } from "lucide-react";
import { useT } from "../i18n";
import { dismissToast, pauseToasts, resumeToasts, useApp } from "../state/store";

const ICONS = {
  info: Info,
  success: CircleCheck,
  warning: TriangleExclamationPoint,
  error: OctagonExclamationPoint,
};

export function Toasts() {
  const t = useT();
  const toasts = useApp((s) => s.toasts);
  const onBlur = (e: FocusEvent<HTMLDivElement>) => {
    if (!e.currentTarget.contains(e.relatedTarget as Node | null)) resumeToasts();
  };
  return (
    <div
      className="toasts"
      role="status"
      aria-live="polite"
      aria-relevant="additions"
      onMouseEnter={pauseToasts}
      onMouseLeave={(e) => {
        if (!e.currentTarget.contains(document.activeElement)) resumeToasts();
      }}
      onFocus={pauseToasts}
      onBlur={onBlur}
    >
      {toasts.map((m) => {
        // Travail en cours (« Création du fichier… ») : une roue qui tourne / work under way: a spinner.
        const Icon = m.busy ? LoaderCircle : ICONS[m.level];
        return (
          <div key={m.id} className={`toast toast-${m.level}`}>
            <Icon className={m.busy ? "toast-icon spin" : "toast-icon"} aria-hidden="true" />
            <p className="toast-text">{m.text}</p>
            {m.action ? (
              <button
                type="button"
                className="toast-action"
                onClick={() => {
                  m.action?.run();
                  dismissToast(m.id);
                }}
              >
                {m.action.label}
              </button>
            ) : null}
            <button type="button" className="toast-close" onClick={() => dismissToast(m.id)} aria-label={t.common.close} title={t.common.close}>
              <X aria-hidden="true" />
            </button>
          </div>
        );
      })}
    </div>
  );
}
