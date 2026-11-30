/* Menu déroulant (bouton + liste d'actions, flèches, Échap) / dropdown menu (button + actions, arrows, Esc).
   Un élément grisé (aria-disabled) reste lu et atteint au clavier, mais ne fait rien ; un menu occupé (un export
   tourne) garde le focus sur son bouton, grisé, avec une roue qui tourne. / A greyed-out item (aria-disabled) is still
   read and reached by keyboard but does nothing; a busy menu keeps the focus on its greyed-out button, with a spinner. */

import { useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { ChevronDown, LoaderCircle } from "lucide-react";

export interface MenuItem {
  key: string;
  label: ReactNode;
  hint?: ReactNode;
  icon?: ReactNode;
  /** Grisé, sans action (ex. fichier en préparation) / greyed out, no action (e.g. file being prepared). */
  disabled?: boolean;
  /** Une roue qui tourne à la place de l'icône / a spinner instead of the icon. */
  busy?: boolean;
  onSelect: () => void;
}

export interface MenuProps {
  label: ReactNode;
  icon?: ReactNode;
  items: MenuItem[];
  header?: ReactNode;
  variant?: "secondary" | "primary";
  align?: "start" | "end";
  /** Travail en cours (un export) : le bouton est grisé et ne s'ouvre pas, le focus y reste.
   *  Work under way (an export): the button is greyed out and does not open; the focus stays on it. */
  busy?: boolean;
}

export function Menu({ label, icon, items, header, variant = "secondary", align = "end", busy = false }: MenuProps) {
  const [open, setOpen] = useState(false);
  const btn = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const id = useId();
  const btnId = `${id}-btn`;
  const headerId = `${id}-head`;

  // Occupé : le menu se ferme / busy: the menu closes.
  useEffect(() => {
    if (busy) setOpen(false);
  }, [busy]);

  useEffect(() => {
    if (!open) return;
    const first = list.current?.querySelector<HTMLElement>('[role="menuitem"]');
    first?.focus();
    const onDoc = (e: MouseEvent) => {
      if (!list.current?.contains(e.target as Node) && !btn.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onDoc);
    return () => document.removeEventListener("mousedown", onDoc);
  }, [open]);

  const close = (refocus = true) => {
    setOpen(false);
    if (refocus) btn.current?.focus();
  };

  const onKey = (e: KeyboardEvent) => {
    const els = Array.from(list.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') ?? []);
    const i = els.indexOf(document.activeElement as HTMLElement);
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      close();
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      els[(i + 1) % els.length]?.focus();
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      els[(i - 1 + els.length) % els.length]?.focus();
    } else if (e.key === "Home") {
      e.preventDefault();
      els[0]?.focus();
    } else if (e.key === "End") {
      e.preventDefault();
      els[els.length - 1]?.focus();
    } else if (e.key === "Tab") {
      close(false);
    }
  };

  return (
    <div className="menu">
      <button
        ref={btn}
        id={btnId}
        type="button"
        className={`btn btn-${variant}${busy ? " is-busy" : ""}`}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        // aria-disabled plutôt que disabled : le focus ne se perd pas quand l'export démarre.
        // aria-disabled rather than disabled: the focus is not lost when the export starts.
        aria-disabled={busy || undefined}
        aria-busy={busy || undefined}
        onClick={() => {
          if (!busy) setOpen((o) => !o);
        }}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") {
            e.preventDefault();
            if (!busy) setOpen(true);
          }
        }}
      >
        {busy ? (
          <LoaderCircle className="btn-icon spin" aria-hidden="true" />
        ) : icon ? (
          <span className="btn-icon">{icon}</span>
        ) : null}
        <span className="btn-label">{label}</span>
        <ChevronDown className="btn-icon menu-caret" aria-hidden="true" />
      </button>
      {open ? (
        // L'en-tête (avertissements) est lu avec le menu et avec le premier élément, qui reçoit le focus (UX-16).
        // The header (warnings) is read with the menu and with the first item, which gets focus.
        <div
          ref={list}
          id={id}
          className={`menu-pop menu-${align}`}
          role="menu"
          aria-labelledby={btnId}
          aria-describedby={header ? headerId : undefined}
          onKeyDown={onKey}
        >
          {header ? (
            <div id={headerId} className="menu-header">
              {header}
            </div>
          ) : null}
          {items.map((it, i) => (
            <button
              key={it.key}
              type="button"
              role="menuitem"
              tabIndex={-1}
              aria-describedby={header && i === 0 ? headerId : undefined}
              aria-disabled={it.disabled || undefined}
              className="menu-item"
              onClick={() => {
                if (it.disabled) return;
                close();
                it.onSelect();
              }}
            >
              {it.busy ? (
                <span className="menu-item-icon">
                  <LoaderCircle className="spin" aria-hidden="true" />
                </span>
              ) : it.icon ? (
                <span className="menu-item-icon">{it.icon}</span>
              ) : null}
              <span className="menu-item-text">
                <span className="menu-item-label">{it.label}</span>
                {it.hint ? <span className="menu-item-hint">{it.hint}</span> : null}
              </span>
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
