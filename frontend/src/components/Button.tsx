/* Boutons : un verbe de 1 à 3 mots, 48 px de haut / buttons: a 1-3 word verb, 48 px high. */

import { forwardRef, type ButtonHTMLAttributes, type ReactNode } from "react";
import { LoaderCircle } from "lucide-react";

export type ButtonVariant = "primary" | "secondary" | "ghost" | "danger" | "danger-solid" | "link";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  icon?: ReactNode;
  iconEnd?: ReactNode;
  busy?: boolean;
  small?: boolean;
  wide?: boolean;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = "secondary", icon, iconEnd, busy, small, wide, className, children, disabled, type = "button", ...rest },
  ref,
) {
  const cls = ["btn", `btn-${variant}`, small && "btn-sm", wide && "btn-wide", busy && "is-busy", className]
    .filter(Boolean)
    .join(" ");
  return (
    <button ref={ref} type={type} className={cls} disabled={disabled || busy} aria-busy={busy || undefined} {...rest}>
      {busy ? <LoaderCircle className="btn-icon spin" aria-hidden="true" /> : icon ? <span className="btn-icon">{icon}</span> : null}
      {children !== undefined && children !== null ? <span className="btn-label">{children}</span> : null}
      {iconEnd ? <span className="btn-icon">{iconEnd}</span> : null}
    </button>
  );
});

export interface IconButtonProps extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, "children"> {
  label: string;
  icon: ReactNode;
  variant?: "ghost" | "secondary" | "danger";
}

/** Bouton icône : son nom est toujours dit (aria-label + bulle) / icon button: always named (aria-label + tooltip). */
export const IconButton = forwardRef<HTMLButtonElement, IconButtonProps>(function IconButton(
  { label, icon, variant = "ghost", className, type = "button", ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      className={["icon-btn", `icon-btn-${variant}`, className].filter(Boolean).join(" ")}
      aria-label={label}
      title={label}
      {...rest}
    >
      {icon}
    </button>
  );
});
