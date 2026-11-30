/* Champs de saisie : intitulé au-dessus, aide en dessous, bordure contrastée (4,5:1) / form fields. */

import { forwardRef, useId, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";

interface Common {
  label: ReactNode;
  hint?: ReactNode;
  error?: ReactNode;
  optionalText?: string;
  requiredText?: string;
}

function Label({ id, label, optionalText, requiredText }: { id: string } & Pick<Common, "label" | "optionalText" | "requiredText">) {
  return (
    <label htmlFor={id} className="field-label">
      {label}
      {requiredText ? <span className="field-flag">{requiredText}</span> : null}
      {optionalText ? <span className="field-flag field-flag-muted">{optionalText}</span> : null}
    </label>
  );
}

export const TextField = forwardRef<HTMLInputElement, Common & InputHTMLAttributes<HTMLInputElement>>(function TextField(
  { label, hint, error, optionalText, requiredText, className, id, ...rest },
  ref,
) {
  const auto = useId();
  const fid = id ?? auto;
  return (
    <div className={`field${className ? ` ${className}` : ""}`}>
      <Label id={fid} label={label} optionalText={optionalText} requiredText={requiredText} />
      {hint ? (
        <p id={`${fid}-hint`} className="hint">
          {hint}
        </p>
      ) : null}
      <input
        ref={ref}
        id={fid}
        className="input"
        aria-describedby={hint ? `${fid}-hint` : undefined}
        aria-invalid={error ? true : undefined}
        {...rest}
      />
      {error ? <p className="field-error">{error}</p> : null}
    </div>
  );
});

export const TextArea = forwardRef<HTMLTextAreaElement, Common & TextareaHTMLAttributes<HTMLTextAreaElement>>(function TextArea(
  { label, hint, error, optionalText, requiredText, className, id, ...rest },
  ref,
) {
  const auto = useId();
  const fid = id ?? auto;
  return (
    <div className={`field${className ? ` ${className}` : ""}`}>
      <Label id={fid} label={label} optionalText={optionalText} requiredText={requiredText} />
      {hint ? (
        <p id={`${fid}-hint`} className="hint">
          {hint}
        </p>
      ) : null}
      <textarea
        ref={ref}
        id={fid}
        className="input textarea"
        aria-describedby={hint ? `${fid}-hint` : undefined}
        aria-invalid={error ? true : undefined}
        {...rest}
      />
      {error ? <p className="field-error">{error}</p> : null}
    </div>
  );
});

export function Select({ label, hint, className, id, children, ...rest }: Common & SelectHTMLAttributes<HTMLSelectElement>) {
  const auto = useId();
  const fid = id ?? auto;
  return (
    <div className={`field${className ? ` ${className}` : ""}`}>
      <Label id={fid} label={label} />
      {hint ? <p className="hint">{hint}</p> : null}
      <select id={fid} className="input select" {...rest}>
        {children}
      </select>
    </div>
  );
}

export function Checkbox({
  checked,
  onChange,
  label,
  hint,
  disabled,
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  label: ReactNode;
  hint?: ReactNode;
  disabled?: boolean;
}) {
  const id = useId();
  return (
    <div className={`check-row${disabled ? " is-disabled" : ""}`}>
      <input id={id} type="checkbox" className="checkbox" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
      <div>
        <label htmlFor={id} className="check-label">
          {label}
        </label>
        {hint ? <p className="hint">{hint}</p> : null}
      </div>
    </div>
  );
}

/** Rangée de squelette pendant un chargement (calme, sans scintillement) / skeleton placeholder while loading. */
export function Skeleton({ lines = 3, className }: { lines?: number; className?: string }) {
  return (
    <div className={`skeleton${className ? ` ${className}` : ""}`} aria-hidden="true">
      {Array.from({ length: lines }, (_, i) => (
        <span key={i} className="skeleton-line" style={{ width: `${[92, 78, 85, 64, 88][i % 5]}%` }} />
      ))}
    </div>
  );
}
