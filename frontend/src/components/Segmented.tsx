/* Choix segmenté (groupe radio, flèches) / segmented choice (radio group, arrow keys). */

import { useRef, type ReactNode } from "react";

export interface SegmentedOption<V extends string> {
  value: V;
  label: ReactNode;
  icon?: ReactNode;
  count?: number;
}

export interface SegmentedProps<V extends string> {
  options: SegmentedOption<V>[];
  value: V;
  onChange: (v: V) => void;
  label: string;
  labelledBy?: string;
  wrap?: boolean;
}

export function Segmented<V extends string>({ options, value, onChange, label, labelledBy, wrap }: SegmentedProps<V>) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const move = (dir: number) => {
    const cur = options.findIndex((o) => o.value === value);
    const next = (cur + dir + options.length) % options.length;
    onChange(options[next].value);
    refs.current[next]?.focus();
  };
  return (
    <div
      className={`segmented${wrap ? " segmented-wrap" : ""}`}
      role="radiogroup"
      aria-label={labelledBy ? undefined : label}
      aria-labelledby={labelledBy}
    >
      {options.map((o, i) => {
        const on = o.value === value;
        return (
          <button
            key={o.value}
            ref={(el) => {
              refs.current[i] = el;
            }}
            type="button"
            role="radio"
            aria-checked={on}
            tabIndex={on ? 0 : -1}
            className={on ? "seg is-on" : "seg"}
            onClick={() => onChange(o.value)}
            onKeyDown={(e) => {
              if (e.key === "ArrowRight" || e.key === "ArrowDown") {
                e.preventDefault();
                move(1);
              } else if (e.key === "ArrowLeft" || e.key === "ArrowUp") {
                e.preventDefault();
                move(-1);
              }
            }}
          >
            {o.icon ? <span className="seg-icon">{o.icon}</span> : null}
            <span>{o.label}</span>
            {o.count !== undefined ? <span className="seg-count">{o.count}</span> : null}
          </button>
        );
      })}
    </div>
  );
}
