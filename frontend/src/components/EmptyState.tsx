/* États vides avec illustrations calmes en SVG en ligne (traits encre, une touche orange).
   Empty states with calm inline SVG illustrations (ink strokes, one orange touch). */

import type { ReactNode } from "react";

export type IllustrationName = "documents" | "journal" | "search" | "nothing" | "final" | "offline" | "ai" | "welcome" | "error" | "original";

const S = { fill: "none", stroke: "currentColor", strokeWidth: 2, strokeLinecap: "round" as const, strokeLinejoin: "round" as const };
const L = { ...S, stroke: "var(--field)", strokeWidth: 2 };

function Page({ x = 52, y = 16, w = 56, h = 78 }: { x?: number; y?: number; w?: number; h?: number }) {
  return (
    <>
      <path {...S} d={`M${x} ${y}h${w - 14}l14 14v${h - 14}H${x}z`} fill="var(--pane)" />
      <path {...S} d={`M${x + w - 14} ${y}v14h14`} />
    </>
  );
}

function Lines({ x = 62, y = 40, w = 36, n = 4, gap = 9 }: { x?: number; y?: number; w?: number; n?: number; gap?: number }) {
  return (
    <>
      {Array.from({ length: n }, (_, i) => (
        <path key={i} {...L} d={`M${x} ${y + i * gap}h${i % 2 ? w - 8 : w}`} />
      ))}
    </>
  );
}

function Masked({ x, y, w = 22 }: { x: number; y: number; w?: number }) {
  return (
    <>
      <path {...S} strokeWidth={1.8} d={`M${x + 3} ${y - 4}h-3v12h3M${x + w - 3} ${y - 4}h3v12h-3`} />
      <rect x={x + 4} y={y - 0.5} width={w - 8} height={5} fill="var(--sig)" />
    </>
  );
}

export function Illustration({ name, size = 160 }: { name: IllustrationName; size?: number }) {
  const body = (() => {
    switch (name) {
      case "documents":
        return (
          <>
            <Page x={40} y={22} w={56} h={76} />
            <Page x={64} y={12} w={56} h={78} />
            <Lines x={74} y={36} w={34} n={2} />
            <Masked x={73} y={56} w={28} />
            <Lines x={74} y={72} w={34} n={2} />
          </>
        );
      case "journal":
        return (
          <>
            <rect {...S} x={38} y={20} width={84} height={76} fill="var(--pane)" />
            {[0, 1, 2, 3].map((i) => (
              <g key={i}>
                <rect x={48} y={33 + i * 15} width={6} height={6} fill={i === 0 ? "var(--sig)" : "var(--field)"} />
                <path {...L} d={`M62 ${36 + i * 15}h${i % 2 ? 36 : 48}`} />
              </g>
            ))}
          </>
        );
      case "search":
        return (
          <>
            <Page x={44} y={16} w={56} h={78} />
            <Lines x={54} y={40} w={34} n={4} />
            <circle {...S} cx={100} cy={72} r={14} fill="var(--pane)" />
            <path {...S} strokeWidth={3} d="M110 82l12 12" />
          </>
        );
      case "nothing":
        return (
          <>
            <Page x={46} y={14} w={60} h={80} />
            <Lines x={56} y={38} w={38} n={3} />
            <circle {...S} cx={104} cy={80} r={15} fill="var(--pane)" />
            <path {...S} strokeWidth={2.6} d="M97 80l5 5 9-10" />
          </>
        );
      case "final":
        return (
          <>
            <Page x={30} y={20} w={48} h={70} />
            <Lines x={38} y={42} w={28} n={3} />
            <path {...S} d="M86 56h14m-5-5 5 5-5 5" />
            <Page x={106} y={20} w={48} h={70} />
            <Masked x={112} y={44} w={28} />
            <Lines x={114} y={62} w={28} n={2} />
          </>
        );
      case "offline":
        return (
          <>
            <rect {...S} x={34} y={20} width={92} height={60} fill="var(--pane)" />
            <path {...S} d="M66 96h28M80 80v16" />
            <path {...S} strokeWidth={2.2} d="M62 38h-6v24h6M98 38h6v24h-6" />
            <rect x={63} y={47} width={34} height={6} fill="var(--sig)" />
          </>
        );
      case "ai":
        return (
          <>
            <rect {...S} x={50} y={30} width={60} height={60} fill="var(--pane)" />
            {[0, 1, 2].map((i) => (
              <g key={i}>
                <path {...L} d={`M${62 + i * 18} 30v-10M${62 + i * 18} 90v10M50 ${42 + i * 18}h-10M110 ${42 + i * 18}h10`} />
              </g>
            ))}
            <path {...S} d="M68 52h-4v16h4M92 52h4v16h-4" />
            <rect x={69} y={57.5} width={22} height={5} fill="var(--sig)" />
          </>
        );
      case "welcome":
        return (
          <>
            <Page x={50} y={12} w={60} h={84} />
            <Lines x={60} y={36} w={40} n={1} />
            <Masked x={59} y={50} w={30} />
            <path {...L} d="M92 52h8" />
            <Lines x={60} y={66} w={40} n={2} />
          </>
        );
      case "original":
        return (
          <>
            <Page x={50} y={14} w={60} h={80} />
            <path {...S} d="M64 44h32v26H64z" fill="var(--pane)" />
            <path {...S} d="M70 44v-6a10 10 0 0 1 20 0v6" />
            <rect x={77} y={54} width={6} height={7} fill="var(--sig)" />
          </>
        );
      case "error":
        return (
          <>
            <Page x={50} y={14} w={60} h={80} />
            <Lines x={60} y={38} w={40} n={2} />
            <path {...S} stroke="var(--err)" strokeWidth={2.6} d="M70 62l20 20M90 62L70 82" />
          </>
        );
    }
  })();
  return (
    <svg className="illustration" viewBox="0 0 160 112" width={size} height={(size * 112) / 160} aria-hidden="true">
      {body}
    </svg>
  );
}

export interface EmptyStateProps {
  illustration: IllustrationName;
  title: ReactNode;
  body?: ReactNode;
  action?: ReactNode;
  compact?: boolean;
}

export function EmptyState({ illustration, title, body, action, compact }: EmptyStateProps) {
  return (
    <div className={`empty${compact ? " empty-compact" : ""}`}>
      <Illustration name={illustration} size={compact ? 120 : 168} />
      <h2 className="empty-title">{title}</h2>
      {body ? <p className="empty-body">{body}</p> : null}
      {action ? <div className="empty-action">{action}</div> : null}
    </div>
  );
}
