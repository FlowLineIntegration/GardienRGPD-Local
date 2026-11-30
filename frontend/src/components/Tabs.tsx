/* Onglets (motif ARIA « tabs », flèches gauche/droite, Début/Fin) / tabs (ARIA pattern, arrow keys, Home/End). */

import { useRef, type ReactNode } from "react";

export interface TabItem<K extends string> {
  key: K;
  label: ReactNode;
  disabled?: boolean;
  badge?: ReactNode;
}

export interface TabsProps<K extends string> {
  items: TabItem<K>[];
  value: K;
  onChange: (key: K) => void;
  label: string;
  idBase: string;
}

export function Tabs<K extends string>({ items, value, onChange, label, idBase }: TabsProps<K>) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const enabled = items.filter((i) => !i.disabled);
  const move = (dir: number | "first" | "last") => {
    const cur = enabled.findIndex((i) => i.key === value);
    let next: number;
    if (dir === "first") next = 0;
    else if (dir === "last") next = enabled.length - 1;
    else next = (cur + dir + enabled.length) % enabled.length;
    const key = enabled[next].key;
    onChange(key);
    refs.current[items.findIndex((i) => i.key === key)]?.focus();
  };
  return (
    <div className="tabs" role="tablist" aria-label={label}>
      {items.map((it, idx) => {
        const selected = it.key === value;
        return (
          <button
            key={it.key}
            ref={(el) => {
              refs.current[idx] = el;
            }}
            type="button"
            role="tab"
            id={`${idBase}-tab-${it.key}`}
            aria-selected={selected}
            aria-controls={`${idBase}-panel`}
            tabIndex={selected ? 0 : -1}
            disabled={it.disabled}
            className={selected ? "tab is-selected" : "tab"}
            onClick={() => onChange(it.key)}
            onKeyDown={(e) => {
              if (e.key === "ArrowRight") {
                e.preventDefault();
                move(1);
              } else if (e.key === "ArrowLeft") {
                e.preventDefault();
                move(-1);
              } else if (e.key === "Home") {
                e.preventDefault();
                move("first");
              } else if (e.key === "End") {
                e.preventDefault();
                move("last");
              }
            }}
          >
            <span>{it.label}</span>
            {it.badge ? <span className="tab-badge">{it.badge}</span> : null}
          </button>
        );
      })}
    </div>
  );
}
