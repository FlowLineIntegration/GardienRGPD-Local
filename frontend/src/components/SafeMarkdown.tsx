/* Rendu Markdown sûr en éléments React / safe Markdown rendering to React elements.
   Aucun HTML n'est interprété : tout texte devient un nœud texte React (échappé). Les balises [XXX_n] deviennent des
   puces ; les décorations (extraits, identifiants de l'original) deviennent des <mark> placés au caractère près.
   No HTML is ever interpreted: all text becomes escaped React text nodes. Placeholders become chips; decorations
   (excerpts, original identifiers) become <mark> elements placed to the exact character. */

import { memo, useMemo, type ReactNode } from "react";
import { parseInline, parseMarkdown, parseSnippet, type Block, type Inline, type Src } from "../lib/markdown";
import { Placeholder } from "./Chip";

/** Décoration en positions absolues de la source / decoration in absolute source offsets. */
export interface Deco {
  s: number;
  e: number;
  cls: string;
  title?: string;
  /** Attribut data-deco, pour retrouver la marque (défilement) / data attribute to find the mark. */
  id?: string;
}

export interface RenderOptions {
  decos?: Deco[];
  tagTitle?: (tag: string) => string | undefined;
  /** Les titres du document commencent à ce niveau HTML / document headings start at this HTML level. */
  headingBase?: number;
  pageLabel?: (n: number) => string;
}

function decoAt(decos: Deco[], pos: number): Deco | undefined {
  for (const d of decos) if (pos >= d.s && pos < d.e) return d;
  return undefined;
}

function markOf(d: Deco, key: string, children: ReactNode): ReactNode {
  return (
    <mark key={key} className={d.cls} title={d.title} data-deco={d.id}>
      {children}
    </mark>
  );
}

/** Texte d'une plage locale, découpé selon les décorations / text of a local range, split by decorations. */
function textRange(src: Src, s: number, e: number, decos: Deco[], key: string): ReactNode {
  if (e <= s) return null;
  const text = src.text.slice(s, e);
  if (!decos.length) return text;
  const a = src.map[s];
  const b = src.map[e - 1] + 1;
  const relevant = decos.filter((d) => d.s < b && d.e > a);
  if (!relevant.length) return text;
  const out: ReactNode[] = [];
  let runStart = s;
  let cur = decoAt(relevant, src.map[s]);
  for (let i = s + 1; i <= e; i++) {
    const next = i < e ? decoAt(relevant, src.map[i]) : undefined;
    if (i === e || next !== cur) {
      const piece = src.text.slice(runStart, i);
      out.push(cur ? markOf(cur, `${key}-${runStart}`, piece) : piece);
      runStart = i;
      cur = next;
    }
  }
  return out;
}

function renderInlines(nodes: Inline[], src: Src, o: RenderOptions, key: string): ReactNode[] {
  const decos = o.decos ?? [];
  return nodes.map((n, idx) => {
    const k = `${key}.${idx}`;
    switch (n.t) {
      case "text":
        return <span key={k}>{textRange(src, n.s, n.e, decos, k)}</span>;
      case "tag": {
        const tag = `${n.label}_${n.n}`;
        const chip = <Placeholder key={k} tag={tag} n={n.n} title={o.tagTitle?.(n.label)} />;
        const d = decos.length ? decoAt(decos, src.map[n.s]) : undefined;
        return d ? markOf(d, k, chip) : chip;
      }
      case "strong":
        return <strong key={k}>{renderInlines(n.c, src, o, k)}</strong>;
      case "em":
        return <em key={k}>{renderInlines(n.c, src, o, k)}</em>;
      case "code":
        return (
          <code key={k} className="md-code">
            {textRange(src, n.s, n.e, decos, k)}
          </code>
        );
      case "link":
        // Lien montré en texte, jamais cliquable / link shown as text, never clickable.
        return (
          <span key={k} className="md-link">
            {renderInlines(n.c, src, o, k)}
            {n.url ? <span className="md-url"> ({n.url})</span> : null}
          </span>
        );
      case "image":
        return (
          <span key={k} className="md-img">
            [{renderInlines(n.c, src, o, k)}]
          </span>
        );
      case "br":
        return <br key={k} />;
    }
  });
}

function isTight(blocks: Block[]): boolean {
  return blocks.length === 1 && blocks[0].t === "para";
}

function renderBlocks(blocks: Block[], o: RenderOptions, key: string): ReactNode[] {
  return blocks.map((b, idx) => {
    const k = `${key}/${idx}`;
    switch (b.t) {
      case "heading": {
        const level = Math.min(6, (o.headingBase ?? 2) + b.level - 1);
        const H = `h${level}` as "h2";
        return (
          <H key={k} className={`md-h md-h${b.level}`}>
            {renderInlines(b.inl, b.src, o, k)}
          </H>
        );
      }
      case "para":
        return (
          <p key={k} className="md-p">
            {renderInlines(b.inl, b.src, o, k)}
          </p>
        );
      case "list": {
        const items = b.items.map((it, j) => (
          <li key={`${k}-${j}`}>
            {isTight(it) && it[0].t === "para"
              ? renderInlines(it[0].inl, it[0].src, o, `${k}-${j}`)
              : renderBlocks(it, o, `${k}-${j}`)}
          </li>
        ));
        return b.ordered ? (
          <ol key={k} className="md-list" start={b.start !== 1 ? b.start : undefined}>
            {items}
          </ol>
        ) : (
          <ul key={k} className="md-list">
            {items}
          </ul>
        );
      }
      case "table":
        return (
          <div key={k} className="md-table-wrap" tabIndex={0} role="region" aria-label="Tableau">
            <table className="md-table">
              <thead>
                <tr>
                  {b.header.map((c, j) => (
                    <th key={j} style={b.align[j] ? { textAlign: b.align[j]! } : undefined}>
                      {renderInlines(c.inl, c.src, o, `${k}-h${j}`)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {b.rows.map((row, r) => (
                  <tr key={r}>
                    {row.map((c, j) => (
                      <td key={j} style={b.align[j] ? { textAlign: b.align[j]! } : undefined}>
                        {renderInlines(c.inl, c.src, o, `${k}-${r}-${j}`)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        );
      case "quote":
        return (
          <blockquote key={k} className="md-quote">
            {renderBlocks(b.blocks, o, k)}
          </blockquote>
        );
      case "code":
        return (
          <pre key={k} className="md-pre">
            <code>{renderInlines(b.inl, b.src, o, k)}</code>
          </pre>
        );
      case "hr":
        return <hr key={k} className="md-hr" />;
      case "page":
        return (
          <div key={k} className="md-page" role="separator" aria-label={o.pageLabel?.(b.n) ?? `Page ${b.n}`}>
            <span>{o.pageLabel?.(b.n) ?? `Page ${b.n}`}</span>
          </div>
        );
    }
  });
}

export interface SafeMarkdownProps extends RenderOptions {
  text: string;
  /** Position de `text` dans la source complète / offset of `text` in the full source. */
  base?: number;
  className?: string;
}

/** Document Markdown complet / full Markdown document. */
export const SafeMarkdown = memo(function SafeMarkdown({ text, base = 0, className, ...o }: SafeMarkdownProps) {
  const blocks = useMemo(() => parseMarkdown(text, base), [text, base]);
  return <div className={`md${className ? ` ${className}` : ""}`}>{renderBlocks(blocks, o, "b")}</div>;
});

export interface SafeInlineProps extends RenderOptions {
  text: string;
  base?: number;
  className?: string;
}

/** Court extrait en ligne (puces de balises, décorations) / short inline snippet (chips, decorations). */
export function SafeInline({ text, base = 0, className, ...o }: SafeInlineProps) {
  const { src, inl } = useMemo(() => parseSnippet(text, base), [text, base]);
  return <span className={className}>{renderInlines(inl, src, o, "i")}</span>;
}

/** Texte brut (titre, nom de fichier) : seules les balises deviennent des puces, rien d'autre n'est interprété.
 *  Plain text (title, file name): only placeholders become chips, nothing else is interpreted. */
export function TagText({ text, className, tagTitle }: { text: string; className?: string; tagTitle?: RenderOptions["tagTitle"] }) {
  const nodes = useMemo(() => parseInline(text, { tagsOnly: true }), [text]);
  return (
    <span className={className}>
      {nodes.map((n, i) => {
        if (n.t === "tag") return <Placeholder key={i} tag={`${n.label}_${n.n}`} n={n.n} title={tagTitle?.(n.label)} />;
        if (n.t !== "text") return null;
        // Coupures possibles après _ - . / dans les noms de fichiers / break opportunities in file names.
        const pieces = text.slice(n.s, n.e).split(/(?<=[_\-./])/);
        return (
          <span key={i}>
            {pieces.map((p, j) => (
              <span key={j}>
                {p}
                {j < pieces.length - 1 ? <wbr /> : null}
              </span>
            ))}
          </span>
        );
      })}
    </span>
  );
}
