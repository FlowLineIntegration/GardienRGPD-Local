/* Marque « [▬] » : deux crochets autour d'un passage masqué / bracket mark: two brackets around a masked span. */

export function LogoMark({ size = 28, title }: { size?: number; title?: string }) {
  return (
    <svg
      className="logo-mark"
      viewBox="0 0 24 24"
      width={size}
      height={size}
      role={title ? "img" : undefined}
      aria-hidden={title ? undefined : true}
      aria-label={title}
    >
      <path d="M7 4H4v16h3M17 4h3v16h-3" fill="none" stroke="currentColor" strokeWidth="2.2" />
      <rect x="7.5" y="10" width="9" height="4" fill="var(--sig)" />
    </svg>
  );
}

export function Logo({ brand, local }: { brand: string; local: string }) {
  return (
    <span className="logo">
      <LogoMark size={30} />
      <span className="logo-words">
        <span className="logo-brand">{brand}</span>
        <span className="logo-local">{local}</span>
      </span>
    </span>
  );
}
