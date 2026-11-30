/* Barre de progression : valeur connue ou indéterminée (calme, sans clignotement).
   Progress bar: known value or indeterminate (calm, no blinking). */

export interface ProgressBarProps {
  value?: number | null;
  max?: number;
  label: string;
  valueText?: string;
  size?: "normal" | "thin";
}

export function ProgressBar({ value, max = 1, label, valueText, size = "normal" }: ProgressBarProps) {
  const known = value !== undefined && value !== null && Number.isFinite(value) && max > 0;
  const pct = known ? Math.max(0, Math.min(100, (value! / max) * 100)) : 0;
  return (
    <div
      className={`progress progress-${size}${known ? "" : " is-indeterminate"}`}
      role="progressbar"
      aria-label={label}
      aria-valuemin={known ? 0 : undefined}
      aria-valuemax={known ? max : undefined}
      aria-valuenow={known ? value! : undefined}
      aria-valuetext={valueText}
    >
      <span className="progress-fill" style={known ? { width: `${pct}%` } : undefined} />
    </div>
  );
}
