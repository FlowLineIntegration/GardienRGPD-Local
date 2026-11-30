/* Lecteur Markdown sûr : produit des données, jamais du HTML / safe Markdown reader: produces data, never HTML.
   Couvre ce que rendent les convertisseurs de GDPRGuardian : titres, paragraphes, listes, tableaux « pipe »,
   citations, gras, italique, code ; liens montrés en texte ; HTML montré tel quel (en texte), sauf les marques de
   page `<!-- page N -->` et `<br>` dans les cellules. Chaque morceau de texte garde sa position dans la source, pour
   surligner un extrait ou un identifiant au caractère près.
   Covers what GDPRGuardian's converters output; links shown as text; HTML shown as text (except page markers and
   <br>). Every text piece keeps its source offsets, so excerpts and identifiers are highlighted exactly. */

/** Balise du moteur / engine placeholder, e.g. [PERSONNE_1] (SPEC §3). */
export const TAG_RE = /\[([A-Z][A-Z0-9_]*[A-Z0-9])_([1-9][0-9]{0,6})\]/g;
const TAG_STICKY = /\[([A-Z][A-Z0-9_]*[A-Z0-9])_([1-9][0-9]{0,6})\]/y;

/** Texte d'un bloc et position absolue de chacun de ses caractères / block text and absolute offset of each char. */
export interface Src {
  text: string;
  map: number[];
}

export type Inline =
  | { t: "text"; s: number; e: number }
  | { t: "tag"; s: number; e: number; label: string; n: number }
  | { t: "strong"; c: Inline[] }
  | { t: "em"; c: Inline[] }
  | { t: "code"; s: number; e: number }
  | { t: "link"; c: Inline[]; url: string }
  | { t: "image"; c: Inline[] }
  | { t: "br" };

export interface Cell {
  src: Src;
  inl: Inline[];
}

export type Align = "left" | "center" | "right" | null;

export type Block =
  | { t: "heading"; level: number; src: Src; inl: Inline[] }
  | { t: "para"; src: Src; inl: Inline[] }
  | { t: "list"; ordered: boolean; start: number; items: Block[][] }
  | { t: "table"; align: Align[]; header: Cell[]; rows: Cell[][] }
  | { t: "quote"; blocks: Block[] }
  | { t: "code"; src: Src; inl: Inline[] }
  | { t: "hr" }
  | { t: "page"; n: number };

interface Line {
  text: string;
  off: number;
}

const HEADING_RE = /^ {0,3}(#{1,6})(?:[ \t]+|$)/;
const HR_RE = /^ {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$/;
const FENCE_RE = /^ {0,3}(`{3,}|~{3,})/;
const QUOTE_RE = /^ {0,3}> ?/;
const LIST_RE = /^( *)([-*+]|\d{1,9}[.)])([ \t]+|$)/;
const PAGE_RE = /^\s*<!--\s*page\s+(\d+)\s*-->\s*$/i;
const TABLE_SEP_RE = /^\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$/;
const PUNCT_RE = /[!-/:-@[-`{-~]/;

const isBlank = (l: Line | undefined) => !l || l.text.trim() === "";

function splitLines(text: string, base: number): Line[] {
  const out: Line[] = [];
  let pos = 0;
  while (pos <= text.length) {
    let nl = text.indexOf("\n", pos);
    if (nl < 0) nl = text.length;
    let end = nl;
    if (end > pos && text[end - 1] === "\r") end--;
    out.push({ text: text.slice(pos, end), off: base + pos });
    pos = nl + 1;
  }
  return out;
}

/** Joint des lignes en un bloc, avec la carte des positions / joins lines into a block, with the offset map. */
function joinLines(lines: Line[]): Src {
  const map: number[] = [];
  let text = "";
  lines.forEach((l, i) => {
    if (i > 0) {
      const prev = lines[i - 1];
      text += "\n";
      map.push(prev.off + prev.text.length);
    }
    text += l.text;
    for (let k = 0; k < l.text.length; k++) map.push(l.off + k);
  });
  return { text, map };
}

function trimLine(l: Line): Line {
  const lead = l.text.length - l.text.trimStart().length;
  return { text: l.text.trim(), off: l.off + lead };
}

function isTableStart(lines: Line[], i: number): boolean {
  return (
    lines[i] !== undefined &&
    lines[i].text.includes("|") &&
    lines[i + 1] !== undefined &&
    lines[i + 1].text.includes("-") &&
    TABLE_SEP_RE.test(lines[i + 1].text)
  );
}

function startsBlock(lines: Line[], i: number): boolean {
  const t = lines[i].text;
  return (
    HEADING_RE.test(t) ||
    HR_RE.test(t) ||
    FENCE_RE.test(t) ||
    QUOTE_RE.test(t) ||
    PAGE_RE.test(t) ||
    /^ {0,3}([-*+]|1[.)])[ \t]+\S/.test(t) ||
    isTableStart(lines, i)
  );
}

/** Cellules d'une ligne de tableau (barres échappées respectées) / cells of a table row. */
function tableCells(line: Line): Line[] {
  const t = line.text;
  const cells: Line[] = [];
  let start = 0;
  let i = 0;
  const lead = t.length - t.trimStart().length;
  if (t[lead] === "|") {
    i = lead + 1;
    start = i;
  }
  for (; i <= t.length; i++) {
    if (i === t.length || (t[i] === "|" && t[i - 1] !== "\\")) {
      const raw = t.slice(start, i);
      if (!(i === t.length && raw.trim() === "" && cells.length > 0)) {
        cells.push(trimLine({ text: raw, off: line.off + start }));
      }
      start = i + 1;
    }
  }
  return cells;
}

function cellOf(l: Line): Cell {
  const src = joinLines([l]);
  return { src, inl: parseInline(src.text) };
}

function parseAlign(sep: string): Align[] {
  return tableCells({ text: sep, off: 0 }).map((c) => {
    const s = c.text;
    if (s.startsWith(":") && s.endsWith(":")) return "center";
    if (s.endsWith(":")) return "right";
    if (s.startsWith(":")) return "left";
    return null;
  });
}

function parseList(lines: Line[], start: number): [Block, number] {
  const first = LIST_RE.exec(lines[start].text)!;
  const indent = first[1].length;
  const ordered = /\d/.test(first[2]);
  const startNum = ordered ? parseInt(first[2], 10) : 1;
  const items: Line[][] = [];
  let cur: Line[] | null = null;
  let contentIndent = indent + first[2].length + 1;
  let i = start;
  while (i < lines.length) {
    const line = lines[i];
    if (isBlank(line)) {
      // Une ligne vide continue la liste si la suite est indentée ou un nouvel élément / blank lines inside a list.
      let j = i + 1;
      while (j < lines.length && isBlank(lines[j])) j++;
      const next = lines[j];
      if (!next) break;
      const nm = LIST_RE.exec(next.text);
      const nextIndent = next.text.length - next.text.trimStart().length;
      if ((nm && nm[1].length === indent && /\d/.test(nm[2]) === ordered) || nextIndent >= contentIndent) {
        if (cur) cur.push({ text: "", off: line.off });
        i++;
        continue;
      }
      break;
    }
    const m = LIST_RE.exec(line.text);
    const lineIndent = line.text.length - line.text.trimStart().length;
    if (m && m[1].length === indent) {
      if (/\d/.test(m[2]) !== ordered) break;
      contentIndent = indent + m[2].length + Math.max(1, m[3].length);
      cur = [{ text: line.text.slice(m[0].length), off: line.off + m[0].length }];
      items.push(cur);
    } else if (cur && lineIndent >= Math.min(contentIndent, indent + 2)) {
      const cut = Math.min(lineIndent, contentIndent);
      cur.push({ text: line.text.slice(cut), off: line.off + cut });
    } else if (cur && m === null && !startsBlock(lines, i)) {
      cur.push(trimLine(line)); // continuation paresseuse / lazy continuation
    } else {
      break;
    }
    i++;
  }
  return [{ t: "list", ordered, start: startNum, items: items.map((it) => parseLines(it)) }, i];
}

function parseLines(lines: Line[]): Block[] {
  const out: Block[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    const t = line.text;
    if (isBlank(line)) {
      i++;
      continue;
    }
    const page = PAGE_RE.exec(t);
    if (page) {
      out.push({ t: "page", n: parseInt(page[1], 10) });
      i++;
      continue;
    }
    const h = HEADING_RE.exec(t);
    if (h) {
      let content = t.slice(h[0].length);
      const closing = /[ \t]+#+[ \t]*$/.exec(content);
      if (closing) content = content.slice(0, closing.index);
      const src = joinLines([{ text: content.trimEnd(), off: line.off + h[0].length }]);
      out.push({ t: "heading", level: h[1].length, src, inl: parseInline(src.text) });
      i++;
      continue;
    }
    if (HR_RE.test(t)) {
      out.push({ t: "hr" });
      i++;
      continue;
    }
    const fence = FENCE_RE.exec(t);
    if (fence) {
      const body: Line[] = [];
      i++;
      while (i < lines.length && !lines[i].text.trimStart().startsWith(fence[1])) body.push(lines[i++]);
      i++;
      const src = joinLines(body);
      out.push({ t: "code", src, inl: parseInline(src.text, { tagsOnly: true }) });
      continue;
    }
    if (QUOTE_RE.test(t)) {
      const inner: Line[] = [];
      while (i < lines.length && !isBlank(lines[i])) {
        const m = QUOTE_RE.exec(lines[i].text);
        if (m) inner.push({ text: lines[i].text.slice(m[0].length), off: lines[i].off + m[0].length });
        else if (inner.length) inner.push(lines[i]);
        else break;
        i++;
      }
      out.push({ t: "quote", blocks: parseLines(inner) });
      continue;
    }
    if (isTableStart(lines, i)) {
      const header = tableCells(line).map(cellOf);
      const align = parseAlign(lines[i + 1].text);
      i += 2;
      const rows: Cell[][] = [];
      while (i < lines.length && !isBlank(lines[i]) && lines[i].text.includes("|")) {
        if (PAGE_RE.test(lines[i].text)) break;
        rows.push(tableCells(lines[i]).map(cellOf));
        i++;
      }
      out.push({ t: "table", align, header, rows });
      continue;
    }
    if (LIST_RE.test(t) && /\S/.test(t.replace(LIST_RE, ""))) {
      const [block, next] = parseList(lines, i);
      out.push(block);
      i = next;
      continue;
    }
    // Paragraphe / paragraph
    const para: Line[] = [trimLine(line)];
    i++;
    while (i < lines.length && !isBlank(lines[i]) && !startsBlock(lines, i)) {
      para.push(trimLine(lines[i]));
      i++;
    }
    const src = joinLines(para);
    out.push({ t: "para", src, inl: parseInline(src.text) });
  }
  return out;
}

/** Analyse un document Markdown ; `base` décale toutes les positions / parses Markdown; `base` shifts all offsets. */
export function parseMarkdown(text: string, base = 0): Block[] {
  return parseLines(splitLines(text, base));
}

/** Un extrait seul, sans blocs / inline-only parse of a snippet. */
export function parseSnippet(text: string, base = 0): { src: Src; inl: Inline[] } {
  const src = joinLines([{ text, off: base }]);
  return { src, inl: parseInline(src.text) };
}

const isWordChar = (c: string | undefined) => c !== undefined && /[\p{L}\p{N}]/u.test(c);
const isSpace = (c: string | undefined) => c === undefined || /\s/.test(c);

function findClosing(text: string, from: number, to: number, delim: string): number {
  const k = delim.length;
  const ch = delim[0];
  for (let j = from; j <= to - k; j++) {
    if (text[j] === "\\") {
      j++;
      continue;
    }
    if (text.startsWith(delim, j) && text[j + k] !== ch && text[j - 1] !== ch && !isSpace(text[j - 1])) {
      if (ch === "_" && isWordChar(text[j + k])) continue;
      return j;
    }
  }
  return -1;
}

/** Éléments en ligne d'un texte / inline elements of a text (offsets local to `text`). */
export function parseInline(text: string, opts: { tagsOnly?: boolean } = {}, from = 0, to = text.length): Inline[] {
  const out: Inline[] = [];
  let textStart = from;
  const flush = (upto: number) => {
    if (upto > textStart) out.push({ t: "text", s: textStart, e: upto });
  };
  let i = from;
  while (i < to) {
    const ch = text[i];
    if (ch === "[") {
      TAG_STICKY.lastIndex = i;
      const m = TAG_STICKY.exec(text);
      if (m && i + m[0].length <= to) {
        flush(i);
        out.push({ t: "tag", s: i, e: i + m[0].length, label: m[1], n: parseInt(m[2], 10) });
        i += m[0].length;
        textStart = i;
        continue;
      }
    }
    if (opts.tagsOnly) {
      i++;
      continue;
    }
    if (ch === "\\" && i + 1 < to && PUNCT_RE.test(text[i + 1])) {
      flush(i);
      out.push({ t: "text", s: i + 1, e: i + 2 });
      i += 2;
      textStart = i;
      continue;
    }
    if (ch === "\\" && text[i + 1] === "\n") {
      flush(i);
      out.push({ t: "br" });
      i += 2;
      textStart = i;
      continue;
    }
    if (ch === "[" || (ch === "!" && text[i + 1] === "[")) {
      const open = ch === "!" ? i + 1 : i;
      const close = text.indexOf("]", open + 1);
      if (close > 0 && close < to && text[close + 1] === "(") {
        const end = text.indexOf(")", close + 2);
        if (end > 0 && end < to && !/\s/.test(text.slice(close + 2, end).trim().replace(/ "[^"]*"$/, ""))) {
          flush(i);
          const inner = parseInline(text, opts, open + 1, close);
          const url = text.slice(close + 2, end).trim().replace(/ "[^"]*"$/, "");
          out.push(ch === "!" ? { t: "image", c: inner } : { t: "link", c: inner, url });
          i = end + 1;
          textStart = i;
          continue;
        }
      }
    }
    if (ch === "`") {
      let n = 1;
      while (text[i + n] === "`") n++;
      const fence = "`".repeat(n);
      let j = text.indexOf(fence, i + n);
      while (j >= 0 && text[j + n] === "`") j = text.indexOf(fence, j + n + 1);
      if (j >= 0 && j < to) {
        flush(i);
        out.push({ t: "code", s: i + n, e: j });
        i = j + n;
        textStart = i;
        continue;
      }
      i += n;
      continue;
    }
    if (ch === "*" || ch === "_") {
      let n = 1;
      while (text[i + n] === ch && n < 3) n++;
      const leftOk = !isSpace(text[i + n]) && !(ch === "_" && isWordChar(text[i - 1]));
      if (leftOk) {
        const delim = ch.repeat(n);
        const close = findClosing(text, i + n + 1, to, delim);
        if (close > 0) {
          flush(i);
          const inner = parseInline(text, opts, i + n, close);
          if (n === 3) out.push({ t: "strong", c: [{ t: "em", c: inner }] });
          else out.push({ t: n === 2 ? "strong" : "em", c: inner });
          i = close + n;
          textStart = i;
          continue;
        }
      }
      i += n;
      continue;
    }
    if (ch === "<") {
      const br = /^<br\s*\/?>/i.exec(text.slice(i, Math.min(to, i + 6)));
      if (br) {
        flush(i);
        out.push({ t: "br" });
        i += br[0].length;
        textStart = i;
        continue;
      }
    }
    if (ch === "\n" && text[i - 1] === " " && text[i - 2] === " ") {
      flush(i);
      out.push({ t: "br" });
      i++;
      textStart = i;
      continue;
    }
    i++;
  }
  flush(to);
  return out;
}

/* --- Recherche d'un extrait / locating an excerpt ------------------------------------------------------------- */

/** Texte replié (minuscules, sans accents, espaces fusionnés) et positions d'origine / folded text and origins. */
function foldWithMap(text: string): { folded: string; origin: number[] } {
  let folded = "";
  const origin: number[] = [];
  let prevSpace = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (/\s/.test(ch)) {
      if (!prevSpace) {
        folded += " ";
        origin.push(i);
      }
      prevSpace = true;
      continue;
    }
    prevSpace = false;
    const base = ch
      .replace(/[’ʼ]/g, "'")
      .normalize("NFD")
      .replace(/\p{M}/gu, "")
      .toLowerCase();
    for (const c of base) {
      folded += c;
      origin.push(i);
    }
  }
  origin.push(text.length);
  return { folded, origin };
}

/** Position d'un extrait dans un texte : exacte, sinon repliée / excerpt position: exact, else folded. */
export function findExcerpt(text: string, excerpt: string): [number, number] | null {
  if (!excerpt) return null;
  const exact = text.indexOf(excerpt);
  if (exact >= 0) return [exact, exact + excerpt.length];
  const a = foldWithMap(text);
  const b = foldWithMap(excerpt.trim()).folded;
  if (!b) return null;
  const k = a.folded.indexOf(b);
  if (k < 0) return null;
  const s = a.origin[k];
  const e = a.origin[k + b.length - 1] + 1;
  return [s, e];
}

/** Toutes les balises d'un texte, dans l'ordre / all placeholders of a text, in order. */
export function listTags(text: string): string[] {
  const out: string[] = [];
  for (const m of text.matchAll(TAG_RE)) out.push(`${m[1]}_${m[2]}`);
  return out;
}
