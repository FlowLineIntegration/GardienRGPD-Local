/* Fenêtre de dialogue modale : focus piégé, Échap ferme, focus rendu à l'ouvreur.
   Modal dialog: trapped focus, Esc closes, focus returned to the opener. */

import { useEffect, useId, useRef, useState, type ReactNode, type RefObject } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import { useT } from "../i18n";
import { Button } from "./Button";

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

export interface DialogProps {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  children?: ReactNode;
  footer?: ReactNode;
  /** Élément à focaliser à l'ouverture (sinon le premier champ, sinon le bouton le moins risqué).
   *  Element to focus on open (else the first field, else the safest button). */
  initialFocus?: RefObject<HTMLElement | null>;
  tone?: "plain" | "danger";
  wide?: boolean;
}

export function Dialog({ open, onClose, title, children, footer, initialFocus, tone = "plain", wide }: DialogProps) {
  const t = useT();
  const panel = useRef<HTMLDivElement>(null);
  const opener = useRef<Element | null>(null);
  const titleId = useId();
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    if (!open) return;
    opener.current = document.activeElement;
    const root = panel.current;
    const focusFirst = () => {
      const target =
        initialFocus?.current ??
        root?.querySelector<HTMLElement>("input, textarea, select") ??
        root?.querySelector<HTMLElement>("[data-autofocus]") ??
        root?.querySelector<HTMLElement>(FOCUSABLE);
      target?.focus();
    };
    const raf = requestAnimationFrame(focusFirst);
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        onCloseRef.current();
        return;
      }
      if (e.key !== "Tab" || !root) return;
      const items = Array.from(root.querySelectorAll<HTMLElement>(FOCUSABLE)).filter((el) => el.offsetParent !== null);
      if (!items.length) return;
      const first = items[0];
      const last = items[items.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKey, true);
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      cancelAnimationFrame(raf);
      document.removeEventListener("keydown", onKey, true);
      document.body.style.overflow = prevOverflow;
      const back = opener.current as HTMLElement | null;
      if (back && typeof back.focus === "function" && document.contains(back)) back.focus();
    };
  }, [open, initialFocus]);

  if (!open) return null;
  return createPortal(
    <div className="dialog-layer">
      <div className="dialog-scrim" onClick={onClose} aria-hidden="true" />
      <div
        ref={panel}
        className={`dialog dialog-${tone}${wide ? " dialog-wide" : ""}`}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
      >
        <header className="dialog-head">
          <h2 id={titleId} className="dialog-title">
            {title}
          </h2>
          <button type="button" className="icon-btn icon-btn-ghost" onClick={onClose} aria-label={t.common.close} title={t.common.close}>
            <X aria-hidden="true" />
          </button>
        </header>
        <div className="dialog-body">{children}</div>
        {footer ? <footer className="dialog-foot">{footer}</footer> : null}
      </div>
    </div>,
    document.body,
  );
}

export interface ConfirmDialogProps {
  open: boolean;
  title: ReactNode;
  body: ReactNode;
  confirmLabel: string;
  onConfirm: () => Promise<unknown> | void;
  onClose: () => void;
  danger?: boolean;
  /** Mot à taper pour confirmer / word to type to confirm. */
  typeWord?: string;
  typeLabel?: string;
}

/** Confirmation : le bouton sûr (Annuler) a le focus d'abord / the safe button (Cancel) gets focus first. */
export function ConfirmDialog({ open, title, body, confirmLabel, onConfirm, onClose, danger, typeWord, typeLabel }: ConfirmDialogProps) {
  const t = useT();
  const cancel = useRef<HTMLButtonElement>(null);
  const typed = useRef<HTMLInputElement>(null);
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const inputId = useId();

  useEffect(() => {
    if (open) {
      setValue("");
      setBusy(false);
    }
  }, [open]);

  const ok = !typeWord || value.trim().toUpperCase() === typeWord.toUpperCase();
  const confirm = async () => {
    if (!ok) return;
    setBusy(true);
    try {
      await onConfirm();
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={title}
      tone={danger ? "danger" : "plain"}
      initialFocus={typeWord ? typed : cancel}
      footer={
        <>
          <Button ref={cancel} variant="secondary" onClick={onClose}>
            {t.common.cancel}
          </Button>
          <Button variant={danger ? "danger-solid" : "primary"} onClick={confirm} disabled={!ok} busy={busy}>
            {confirmLabel}
          </Button>
        </>
      }
    >
      <div className="dialog-text">{body}</div>
      {typeWord ? (
        <div className="field">
          <label htmlFor={inputId} className="field-label">
            {typeLabel}
          </label>
          <input
            ref={typed}
            id={inputId}
            className="input input-mono"
            value={value}
            onChange={(e) => setValue(e.target.value)}
            autoComplete="off"
            spellCheck={false}
            onKeyDown={(e) => {
              if (e.key === "Enter") void confirm();
            }}
          />
        </div>
      ) : null}
    </Dialog>
  );
}
