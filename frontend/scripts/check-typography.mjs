// Vérifie la typographie française des textes que l'utilisateur voit / checks French typography of user-visible text.
// Règles (SPEC §2) : apostrophe ’ (jamais '), « » avec U+202F à l'intérieur, U+202F avant : ; ! ?, … au lieu de ...
//
// Usage : node scripts/check-typography.mjs [--backend] [fichiers…]
//   sans fichier : src/i18n/fr.ts (toutes ses chaînes) et toutes les chaînes et textes JSX d'allure française des
//   autres sources de src/ (hors en.ts) ; --backend ajoute les chaînes d'allure française de ../src/gardien/**/*.py,
//   ../packaging/*.py et ../tools/*.py.
// Python : chaque littéral entre guillemets simples ou doubles est lu, ses concaténations implicites jointes (un
//   message coupé sur deux lignes est lu en entier, signe compris) ; les chaînes entre triples guillemets (docstrings
//   comprises) et les commentaires ne sont jamais lus. Un texte est lu français à ses accents, à ses mots courants ou
//   à ses élisions (pyFrench), ou à sa clé "fr" ; d'un message bilingue « fr / en », l'apostrophe n'est contrôlée que
//   du côté français. Règles du Python : apostrophe ’, espace ordinaire avant ; : ! ? (aussi pour le signe partagé
//   de « fr / en : valeur »), « » avec U+202F, … ; pas la règle du signe collé au mot (chemins, adresses et code s'y
//   trompent). Ne sont pas lus, car ce n'est pas du texte d'interface (NOT_TEXT, MODEL_INPUT) : l'entrée du modèle
//   (invite et exemples de risk.py, définitions hint_fr de taxonomy.py), les indices lexicaux, les expressions
//   régulières et les motifs de noms de fichiers.
// Without files: every string of fr.ts, plus French-looking strings and JSX text of the other src/ files (en.ts
// aside); --backend adds French-looking strings of the Python backend, packaging and tools. Python: every single- or
// double-quoted literal is read, implicit concatenations joined; triple-quoted strings (docstrings included) and
// comments are never read. Text is told French by its accents, common words or elisions, or by its "fr" key; of a
// bilingual "fr / en" message, the apostrophe is checked on the French side only. Python rules: ’, plain space before
// ; : ! ? (also the shared sign of "fr / en : value"), « » with U+202F, …; not the sign-glued-to-the-word rule. Model
// input, lexical cues, regular expressions and file-name patterns are not UI text and are not read.
//
// Échantillons de non-régression : scripts/typo-samples/ (tests/typography.test.ts) / regression samples.

import { readFileSync, readdirSync, statSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { basename, dirname, join, relative } from "node:path";

const root = dirname(dirname(fileURLToPath(import.meta.url)));
// Écrites par leur code, pour rester visibles dans la source / written by their code point, to stay visible.
const NNBSP = String.fromCodePoint(0x202f);
const NBSP = String.fromCodePoint(0xa0);
const args = process.argv.slice(2);
const backend = args.includes("--backend");
const explicit = args.filter((a) => !a.startsWith("--"));

/** Allure française : lettre accentuée, guillemets français ou apostrophe typographique / French-looking text. */
const FRENCH = /[àâäçéèêëîïôöùûüÿœæÀÂÄÇÉÈÊËÎÏÔÖÙÛÜŸŒÆ«»’]/;

function walk(dir, test, out = []) {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) {
      if (name !== "node_modules" && name !== "__pycache__" && name !== "web") walk(p, test, out);
    } else if (test(name)) out.push(p);
  }
  return out;
}

/** Décode les échappements \uXXXX d'un littéral (la source peut les écrire) / decodes \uXXXX escapes. */
const unescape = (s) => s.replace(/\\u\{?([0-9a-fA-F]{4,5})\}?/g, (_, h) => String.fromCodePoint(parseInt(h, 16)));

/* --- TypeScript / TSX : littéraux hors commentaires, ${…} remplacé par X / literals outside comments ------------ */

/** Une barre oblique ouvre-t-elle une expression régulière (et non une division) ? / does a slash start a regex? */
function regexStart(src, i) {
  let k = i - 1;
  while (k >= 0 && /\s/.test(src[k])) k--;
  if (k < 0) return true;
  if ("(,=:[!&|?{};+-*%<>~^".includes(src[k])) return true;
  const word = /[A-Za-z_$]+$/.exec(src.slice(Math.max(0, k - 10), k + 1))?.[0];
  return word !== undefined && /^(return|typeof|case|in|of|void|yield|await|else|do)$/.test(word);
}

function* tsStrings(src) {
  let i = 0;
  const n = src.length;
  const line = (at) => src.slice(0, at).split("\n").length;
  // Pile des modèles ouverts : chaque entrée garde le texte déjà lu et la profondeur d'accolades de son ${…}.
  // Stack of open templates: each keeps the text read so far and the brace depth of its ${…}.
  const stack = [];
  let depth = 0;
  const readTemplate = (start, prefix) => {
    // Lit un modèle depuis `start` (après ` ou après la } d'un ${…}) / reads a template from `start`.
    let text = prefix;
    let j = start;
    while (j < n) {
      const c = src[j];
      if (c === "\\") {
        text += src.slice(j, j + 2);
        j += 2;
      } else if (c === "`") {
        return { end: j + 1, text, open: false };
      } else if (c === "$" && src[j + 1] === "{") {
        return { end: j + 2, text: `${text}X`, open: true };
      } else {
        text += c;
        j++;
      }
    }
    return { end: n, text, open: false };
  };
  while (i < n) {
    const c = src[i];
    const d = src[i + 1];
    if (c === "/" && d === "/") {
      const e = src.indexOf("\n", i);
      i = e < 0 ? n : e;
    } else if (c === "/" && d === "*") {
      const e = src.indexOf("*/", i + 2);
      i = e < 0 ? n : e + 2;
    } else if (c === "/" && regexStart(src, i)) {
      // Expression régulière : sautée en entier (elle peut contenir ` ou ") / regex literal: skipped whole.
      let j = i + 1;
      let inClass = false;
      while (j < n && src[j] !== "\n") {
        const ch = src[j];
        if (ch === "\\") j += 2;
        else {
          if (ch === "[") inClass = true;
          else if (ch === "]") inClass = false;
          else if (ch === "/" && !inClass) break;
          j++;
        }
      }
      i = j + 1;
    } else if (c === '"' || c === "'") {
      let j = i + 1;
      let text = "";
      while (j < n && src[j] !== c && src[j] !== "\n") {
        if (src[j] === "\\") {
          text += src.slice(j, j + 2);
          j += 2;
        } else text += src[j++];
      }
      yield { value: unescape(text), line: line(i) };
      i = j + 1;
    } else if (c === "`") {
      const r = readTemplate(i + 1, "");
      if (r.open) {
        stack.push({ text: r.text, depth, at: i });
        depth = 0;
      } else yield { value: unescape(r.text), line: line(i) };
      i = r.end;
    } else if (c === "{") {
      depth++;
      i++;
    } else if (c === "}") {
      if (depth === 0 && stack.length) {
        const top = stack.pop();
        const r = readTemplate(i + 1, top.text);
        depth = top.depth;
        if (r.open) {
          stack.push({ text: r.text, depth, at: top.at });
          depth = 0;
        } else yield { value: unescape(r.text), line: line(top.at) };
        i = r.end;
      } else {
        depth = Math.max(0, depth - 1);
        i++;
      }
    } else i++;
  }
}

/** Texte JSX entre balises, hors chaînes et commentaires / JSX text between tags, strings and comments aside. */
function* jsxText(src) {
  const code = src
    .replace(/\/\*[\s\S]*?\*\//g, " ")
    .replace(/(^|[^:])\/\/.*$/gm, "$1")
    .replace(/"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*'|`(?:[^`\\]|\\.)*`/g, '""');
  const re = />([^<>{}]+)</g;
  let m;
  while ((m = re.exec(code))) {
    const value = m[1].trim();
    if (value) yield { value, line: code.slice(0, m.index).split("\n").length };
  }
}

/* --- Python : littéraux, concaténations implicites jointes ; triples guillemets et commentaires sautés ---------- */

const PY_ESCAPES = { n: "\n", t: "\t", r: "\r", "\\": "\\", '"': '"', "'": "'" };
/** \N{…} d'un littéral Python : les noms des signes de la typographie française / names of the typography signs. */
const PY_NAMED = {
  "NARROW NO-BREAK SPACE": NNBSP,
  "NO-BREAK SPACE": NBSP,
  "RIGHT SINGLE QUOTATION MARK": "’",
  "LEFT-POINTING DOUBLE ANGLE QUOTATION MARK": "«",
  "RIGHT-POINTING DOUBLE ANGLE QUOTATION MARK": "»",
  "HORIZONTAL ELLIPSIS": "…",
};

/** Échappements d'un littéral Python non brut, décodés en un passage (\n, \t, \\, \xHH, \uXXXX, \N{…}, fin de ligne
 *  échappée) ; un littéral brut (r"…") est gardé tel quel. / Escapes of a non-raw literal, decoded in one pass. */
function pyDecode(text, raw) {
  if (raw) return text;
  return text.replace(
    /\\(?:u([0-9a-fA-F]{4})|U([0-9a-fA-F]{8})|x([0-9a-fA-F]{2})|N\{([^}]*)\}|\r?\n|(.))/g,
    (m, u, big, x, name, simple) => {
      const hex = u ?? big ?? x;
      if (hex) return String.fromCodePoint(parseInt(hex, 16));
      if (name !== undefined) return PY_NAMED[name.toUpperCase()] ?? "X";
      if (simple === undefined) return ""; // barre puis fin de ligne : la ligne continue / line continuation
      return PY_ESCAPES[simple] ?? m; // échappement inconnu gardé, comme Python (« \d ») / unknown escape kept
    },
  );
}

/** Expression régulière plutôt que texte : littéral brut avec un échappement d'expression (\s, \w, \d, \b, \.…), ou
 *  littéral ordinaire avec \s, \w, \d (échappements invalides en Python). \n et \t ne suffisent pas : un message peut
 *  les contenir. La barre doit être seule ou en nombre impair : « C:\\donnees » (barre échappée, puis « d ») est un
 *  chemin, pas \d. / A regex rather than text: a raw literal with a regex escape, or an ordinary one with \s, \w, \d;
 *  the backslash must be odd-numbered: "C:\\donnees" (escaped backslash, then "d") is a path, not \d. */
const ODD_BACKSLASH = String.raw`(?<!\\)(?:\\\\)*\\`;
const REGEX_ESCAPE = new RegExp(`${ODD_BACKSLASH}[sSwWdD]`);
const REGEX_ESCAPE_RAW = new RegExp(`${ODD_BACKSLASH}[sSwWdDbB.()[\\]{}|?*+^$]`);
const pyRegexLike = (text, raw) => (raw ? REGEX_ESCAPE_RAW : REGEX_ESCAPE).test(text);

/** Mots avant « ( » qui n'appellent rien / words before "(" that call nothing. */
const PY_NOT_CALLEE = new Set([
  "if", "elif", "while", "for", "in", "not", "and", "or", "return", "yield", "assert", "lambda", "else", "is",
  "await", "with", "del", "except", "raise", "from", "import", "case", "match",
]);

/** Fin d'un champ {…} de f-chaîne commençant en `j` (chaînes et crochets imbriqués compris, Python 3.12).
 *  End of an f-string replacement field starting at `j` (nested strings and brackets included). */
function fieldEnd(src, j) {
  let depth = 0;
  for (let k = j; k < src.length; k++) {
    const ch = src[k];
    if (ch === "\n") return k;
    if (ch === "'" || ch === '"') {
      const e = src.indexOf(ch, k + 1);
      if (e < 0) return src.length;
      k = e;
    } else if ("([{".includes(ch)) depth++;
    else if (")]}".includes(ch) && --depth === 0) return k + 1;
  }
  return src.length;
}

/** Littéraux d'une ligne d'une source Python, dans l'ordre, avec l'appel qui les contient (nom, rang de l'argument,
 *  mot-clé) ; {NNBSP} d'une f-chaîne vaut U+202F, tout autre champ X. / One-line literals of a Python source, in
 *  order, with their enclosing call (name, argument rank, keyword); an f-string's {NNBSP} is U+202F, any field X. */
function pyLiterals(src) {
  const out = [];
  const stack = [];
  const n = src.length;
  const keywordBefore = (frame, at) => /^\s*(\w+)\s*=\s*$/.exec(src.slice(frame.argStart, at).replace(/#[^\n]*/g, ""))?.[1] ?? null;
  let i = 0;
  while (i < n) {
    const c = src[i];
    if (c === "#") {
      const e = src.indexOf("\n", i);
      i = e < 0 ? n : e;
    } else if (c === '"' || c === "'") {
      let p = i;
      while (p > 0 && i - p < 2 && /[rRbBfFuU]/.test(src[p - 1])) p--;
      if (p > 0 && /\w/.test(src[p - 1])) p = i; // fin d'un nom (« or"x" ») : pas de préfixe / end of a name
      const prefix = src.slice(p, i);
      if (src.startsWith(c.repeat(3), i)) {
        // Triples guillemets (docstrings comprises) : jamais lus / triple-quoted strings: never read.
        const close = c.repeat(3);
        let j = i + 3;
        while (j < n && !src.startsWith(close, j)) j += src[j] === "\\" ? 2 : 1;
        i = j + 3;
        continue;
      }
      const fstr = /f/i.test(prefix);
      let j = i + 1;
      let text = "";
      while (j < n && src[j] !== c && src[j] !== "\n") {
        const ch = src[j];
        if (ch === "\\") {
          text += src.slice(j, j + 2);
          j += 2;
        } else if (fstr && (ch === "{" || ch === "}") && src[j + 1] === ch) {
          text += ch;
          j += 2;
        } else if (fstr && ch === "{") {
          // {NNBSP}, {nbsp}… : une espace insécable par son nom (U+00A0 pour le Bloc-notes dans tools/build_helpers.py).
          // A no-break space by its name; any other field reads as X.
          const k = fieldEnd(src, j);
          text += /^\s*n?nbsp\s*$/i.test(src.slice(j + 1, k - 1)) ? NNBSP : "X";
          j = k;
        } else {
          text += ch;
          j++;
        }
      }
      const top = stack[stack.length - 1];
      out.push({
        start: p,
        end: j + 1,
        text,
        raw: /r/i.test(prefix),
        depth: stack.length,
        // Valeur d'une clé « fr » (dictionnaire {"fr": …} ou argument fr=…) : française, même sans accent.
        // Value of an "fr" key (dict or keyword argument): French, even without accents.
        frKey: /(?:["']fr["']\s*:|(?<![\w.])fr\s*=)\s*\(?\s*$/.test(src.slice(Math.max(0, p - 80), p)),
        top: top ? { open: top.open, callee: top.callee, inArg: top.inArg, inKw: top.inKw } : null,
        below: stack.length > 1 ? { callee: stack[stack.length - 2].callee } : null,
        arg: top ? top.arg : 0,
        kw: top ? keywordBefore(top, p) : null,
      });
      i = j + 1;
    } else if (c === "(" || c === "[" || c === "{") {
      let callee = null;
      if (c === "(") {
        const m = /([A-Za-z_][\w.]*)\s*$/.exec(src.slice(Math.max(0, i - 120), i));
        if (m && !PY_NOT_CALLEE.has(m[1])) callee = m[1];
      }
      const parent = stack[stack.length - 1];
      stack.push({
        open: c,
        callee,
        arg: 0,
        argStart: i + 1,
        inArg: parent ? parent.arg : 0,
        inKw: parent ? keywordBefore(parent, i) : null,
      });
      i++;
    } else if (c === ")" || c === "]" || c === "}") {
      stack.pop();
      i++;
    } else if (c === "," && stack.length) {
      const top = stack[stack.length - 1];
      top.arg++;
      top.argStart = i + 1;
      i++;
    } else i++;
  }
  return out;
}

/** Littéraux voisins (blancs, commentaires ou fins de ligne échappées entre eux ; fin de ligne nue seulement entre
 *  parenthèses) joints en une valeur, comme Python les joint. / Adjacent literals joined into one value, as Python
 *  joins them (a bare line break only inside brackets). */
function* pyStrings(src) {
  const starts = [0];
  for (let k = 0; k < src.length; k++) if (src[k] === "\n") starts.push(k + 1);
  const lineOf = (pos) => {
    let lo = 0;
    let hi = starts.length - 1;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if (starts[mid] <= pos) lo = mid;
      else hi = mid - 1;
    }
    return lo + 1;
  };
  const groups = [];
  for (const lit of pyLiterals(src)) {
    const group = groups[groups.length - 1];
    const last = group?.[group.length - 1];
    const gap = last ? src.slice(last.end, lit.start) : "";
    const joined =
      last &&
      last.depth === lit.depth &&
      /^(?:[ \t\f\r\n]|\\\r?\n|#[^\n]*)*$/.test(gap) &&
      (lit.depth > 0 || !/\n/.test(gap.replace(/\\\r?\n/g, "")));
    if (joined) group.push(lit);
    else groups.push([lit]);
  }
  for (const parts of groups) {
    const first = parts[0];
    yield {
      value: parts.map((p) => pyDecode(p.text, p.raw)).join(""),
      line: lineOf(first.start),
      lines: parts.map((p) => lineOf(p.start)),
      regex: parts.some((p) => pyRegexLike(p.text, p.raw)),
      frKey: first.frKey,
      top: first.top,
      below: first.below,
      arg: first.arg,
      kw: first.kw,
    };
  }
}

/* --- Ce qui n'est pas du texte d'interface / what is not UI text ------------------------------------------------ */

// L'invite de risk.py (noms des catégories pour le modèle, consignes, exemples, passage de mise en route) est lue par
// l'IA locale, jamais montrée à l'utilisateur ; elle est figée et versionnée (PROMPT_VERSION) : la changer pour la
// typographie changerait l'invite mesurée. Ses messages d'erreur (ERRORS), eux, restent vérifiés.
// risk.py's prompt (category names for the model, instructions, examples, warm-up passage) is read by the local AI,
// never shown to the user, and frozen and versioned: changing it for typography would change the measured prompt.
// Its user-visible error messages (ERRORS) are still checked.
const MODEL_INPUT = {
  "risk.py": [
    { from: /^MODEL_LABELS\b/, to: /^EXAMPLE_TURNS\b/ },
    { line: /\.analyze_section\(\s*"warm-up"/ },
  ],
};

/** Lignes (1…n) d'un fichier Python qui sont de l'entrée du modèle / lines that are model input. */
function modelInputLines(file, src) {
  const rules = MODEL_INPUT[basename(file)] ?? [];
  const lines = src.split("\n");
  const skip = new Set();
  for (const r of rules) {
    if (r.line) lines.forEach((l, k) => r.line.test(l) && skip.add(k + 1));
    if (r.from) {
      const a = lines.findIndex((l) => r.from.test(l));
      const b = a < 0 ? -1 : lines.findIndex((l, k) => k > a && r.to.test(l));
      // Les deux bornes sont exigées : une borne renommée remet le texte sous contrôle / both anchors required.
      if (a >= 0 && b >= 0) for (let k = a; k <= b; k++) skip.add(k + 1);
    }
  }
  return skip;
}

/** Arguments de taxonomy.Category, dans l'ordre de la classe / taxonomy.Category arguments, in field order. */
const CATEGORY_ARGS = ["code", "level", "legal", "label_fr", "label_en", "hint_fr", "hint_en", "icon", "cues"];

/** Fonctions qui reçoivent un motif de nom de fichier (glob), avec le rang de cet argument : glob("*.md"),
 *  Path.rglob(…), fnmatch(nom, motif), fnmatch.filter(noms, motif). / Calls taking a file-name pattern, and its rank. */
const FILE_PATTERN_CALLS = [
  [/(?:^|\.)(?:glob|rglob|iglob)$/, 0],
  [/(?:^|\.)(?:fnmatch|fnmatchcase)$/, 1],
  [/^fnmatch\.filter$/, 1],
];

/** Rôle d'un littéral qui n'est pas du texte d'interface, ou null. Chaque exception dit pourquoi.
 *  Role of a literal that is not UI text, or null. Each exemption says why. */
function notText(file, item) {
  const { top, below, arg, kw, value } = item;
  // Source Python générée (en-tête « # -*- coding: … ») : ses lignes de commentaire ne sont lues que par l'outil qui
  // charge le fichier (version_info.txt de packaging/make_version_info.py, pour PyInstaller), comme le dit
  // tests/test_platform_typography.py. / Generated Python source: its comment lines are only read by the tool.
  if (/^#[^\n]*-\*-\s*coding[:=]/.test(value)) return "generated-code";
  // Expression régulière : premier argument de re.compile, re.search… (pyRegexLike prend les autres).
  // Regex: first argument of re.compile, re.search… (pyRegexLike catches the others).
  if (top?.callee && /^re\.(?:compile|search|match|fullmatch|sub|subn|split|findall|finditer)$/.test(top.callee) && arg === 0) {
    return "regex";
  }
  // Motif de nom de fichier (« *.md », « Lisez-moi*.txt ») : comparé à des noms de fichiers, jamais affiché.
  // File-name pattern: matched against file names, never displayed.
  if (top?.callee && FILE_PATTERN_CALLS.some(([re, rank]) => re.test(top.callee) && arg === rank)) return "file-pattern";
  if (basename(file) === "taxonomy.py") {
    // hint_fr est la définition que l'invite de risk.py donne au modèle (« - NOM : hint_fr ») : figée comme elle.
    // hint_fr is the definition risk.py's prompt gives the model: frozen like the prompt.
    if (top?.callee === "Category" && (kw ?? CATEGORY_ARGS[arg]) === "hint_fr") return "model-input";
    // Indices lexicaux (cues) : formes repliées sans accent, comparées au texte replié du document, jamais affichées
    // telles quelles ; l'apostrophe droite y est voulue. / Lexical cues: folded forms matched against folded text.
    if (top && !top.callee && below?.callee === "Category" && (top.inKw ?? CATEGORY_ARGS[top.inArg]) === "cues") return "cue";
  }
  return null;
}

function* pyUiStrings(file, src) {
  const skip = modelInputLines(file, src);
  for (const item of pyStrings(src)) {
    if (item.lines.some((l) => skip.has(l))) continue;
    yield { ...item, role: notText(file, item) };
  }
}

/* --- Règles / rules ------------------------------------------------------------------------------------------ */

// Code : identifiant, langue, adresse, ou « #/route », « .gguf », « /api/… » sans blanc (un titre Markdown
// « ## Données… » est un texte). / Code: identifier, language, URL, or a route, extension or path without whitespace.
const isCode = (s) =>
  /^[a-z_]+$/.test(s) || /^[A-Z_]+$/.test(s) || /^(fr|en|fr-FR|en-GB)$/.test(s) || /^[.#/]\S*$|^https?:/.test(s);

/** Mots français courants, sans accent : un message comme « Fichier introuvable : demandez-le » n'a ni accent ni
 *  guillemet, mais se lit français. Un mot fort suffit (aucun homonyme anglais courant) ; il en faut deux faibles
 *  (« les » de « Les Paul », « du » de « du -sh », « dossier », « lecture », « impossible » existent en anglais).
 *  Common unaccented French words: one strong word is enough (no common English homonym); two weak ones are needed. */
const STRONG_WORDS = new Set([
  "vous", "votre", "vos", "nous", "notre", "dans", "avec", "cette", "sont", "aucun", "aucune", "peut", "doit", "puis",
  "fichier", "fichiers", "erreur", "erreurs", "introuvable", "introuvables", "chemin", "lecteur", "texte", "serveur",
  "valeur", "invalide", "ligne", "nombre", "commande", "illisible", "inconnu", "inconnue", "registre", "voir", "deja",
  "ouvrez", "copiez", "relancez", "choisissez", "essayez", "demandez", "lancez", "fermez", "attendez", "indiquez",
  "utilisez", "verifiez", "reessayez", "redemarrez", "enregistrez", "supprimez",
]);
// « donnees » est aussi le nom du dossier des données, cité tel quel dans les messages anglais / also a folder name.
const WEAK_WORDS = new Set([
  "les", "des", "une", "un", "est", "pas", "sur", "ou", "et", "aux", "du", "au", "ne", "qui", "que", "leur", "le",
  "la", "de", "mots", "dossier", "dossiers", "lecture", "impossible", "langue", "lire", "analyse", "donnees",
]);
const WORD = /(?<![\p{L}\p{N}_-])\p{L}+(?![\p{L}\p{N}_])/gu;
/** Élision française (« l'original », « d'un », « qu'il », « n'est », « aujourd'hui ») : jamais de lettre juste avant,
 *  contrairement à l'apostrophe anglaise (« don't », « it's », « RGPD's »). / French elision: never a letter just
 *  before it, unlike the English apostrophe. */
const ELIDED = String.raw`(?<![\p{L}\p{N}_])(?:[cdjlmnst]|qu|jusqu|lorsqu|puisqu|quoiqu|quelqu|presqu|aujourd|prud)`;
const ELISION = new RegExp(`${ELIDED}['’](?=\\p{L})`, "iu");
/** Élision écrite avec l'apostrophe droite : la règle de l'apostrophe en Python. Un texte anglais qui cite un mot
 *  français (« the "Réglages" screen, it's… ») garde son apostrophe anglaise. / A French elision written with ':
 *  the Python apostrophe rule; an English text quoting a French word keeps its English apostrophe. */
const STRAIGHT_ELISION = new RegExp(`${ELIDED}'(?=\\p{L})`, "iu");

/** Allure française d'un texte Python : accent, guillemets, apostrophe typographique, élision, un mot fort ou deux
 *  mots distincts (un seul suffit du côté français d'un message bilingue « fr / en »). / French-looking Python text. */
function pyFrench(value) {
  if (FRENCH.test(value)) return true;
  const parts = value.split(" / ");
  if (ELISION.test(parts[0])) return true;
  const words = new Set([...parts[0].matchAll(WORD)].map((m) => m[0].toLowerCase()).filter((w) => STRONG_WORDS.has(w) || WEAK_WORDS.has(w)));
  if ([...words].some((w) => STRONG_WORDS.has(w))) return true;
  return words.size >= (parts.length > 1 ? 1 : 2);
}

const PLAIN_SPACE_SIGN = new RegExp(`[ ${NBSP}]([;:!?])(?=\\s|$|")`);
const OPEN_QUOTE = new RegExp(`«(?!${NNBSP})`);
const CLOSE_QUOTE = new RegExp(`(?<!${NNBSP})»`);
const DOUBLE_SPACE = new RegExp(` ${NNBSP}|${NNBSP} `);

let problems = 0;
const scanned = new Set();

function check(file, items, { all = false, python = false } = {}) {
  scanned.add(file);
  for (const { value, line, regex, frKey, role } of items) {
    if (isCode(value) || !/[a-zà-ÿ]/i.test(value)) continue;
    // Python : expression régulière, entrée du modèle, indice lexical, motif de fichier (notText) : pas un texte.
    // Python: a regex, model input, lexical cue or file pattern is no text.
    if (python && (regex || role)) continue;
    if (!all && !(python ? frKey || pyFrench(value) : FRENCH.test(value))) continue;
    const report = (msg) => {
      problems++;
      console.log(`${relative(root, file)}:${line}: ${msg}: ${JSON.stringify(value)}`);
    };
    const text = value.replace(/https?:\/\/\S+/g, "");
    // Côté français : tout le texte d'une clé « fr », sinon ce qui précède le premier « / » d'un message bilingue
    // (« fr / en »). / French side: the whole "fr" value, else what comes before the first " / ".
    const slash = frKey ? -1 : text.indexOf(" / ");
    const frSide = slash < 0 ? text : text.slice(0, slash);
    const after = slash < 0 ? "" : text.slice(slash);
    // Python : une élision française écrite avec ' est cherchée dans tout le message, car l'apostrophe anglaise n'en
    // est jamais une (« ÉCHEC / FAILED : le serveur ne s'arrête… / … it's » est vu). / Python: a French elision with '
    // is looked for in the whole message, as an English apostrophe never is one.
    if (python ? STRAIGHT_ELISION.test(text) : /[A-Za-zÀ-ÿ]'[A-Za-zÀ-ÿ]/.test(value)) report("apostrophe droite (utiliser ’)");
    if (value.includes("...")) report("trois points (utiliser …)");
    if (!python && /[^\d\s(]([;:!?])/.test(frSide)) report("signe double sans U+202F");
    if (PLAIN_SPACE_SIGN.test(frSide)) report("espace ordinaire avant un signe double (utiliser U+202F)");
    // Après le côté français : l'anglais n'a jamais d'espace avant le signe ; une espace ordinaire y est donc un signe
    // partagé (« Risque / risk : X ») ou une faute anglaise. / After the French side: English never has a space before
    // the sign, so a plain one is a shared sign ("Risque / risk : X") or an English mistake.
    else if (PLAIN_SPACE_SIGN.test(after)) {
      report("espace ordinaire avant un signe double après « / » (U+202F si le signe vaut pour les deux langues, sinon aucune espace)");
    }
    if (OPEN_QUOTE.test(value)) report("« sans U+202F");
    if (CLOSE_QUOTE.test(value)) report("» sans U+202F");
    if (DOUBLE_SPACE.test(value)) report("double espace autour de U+202F");
  }
}

if (explicit.length) {
  for (const f of explicit) {
    const src = readFileSync(f, "utf8");
    if (f.endsWith(".py")) check(f, pyUiStrings(f, src), { python: true });
    else {
      check(f, tsStrings(src), { all: true });
      if (f.endsWith(".tsx")) check(f, jsxText(src));
    }
  }
} else {
  const fr = join(root, "src", "i18n", "fr.ts");
  check(fr, tsStrings(readFileSync(fr, "utf8")), { all: true });
  const others = walk(join(root, "src"), (n) => /\.(ts|tsx)$/.test(n)).filter(
    (p) => p !== fr && p !== join(root, "src", "i18n", "en.ts"),
  );
  for (const f of others) {
    const src = readFileSync(f, "utf8");
    check(f, tsStrings(src));
    if (f.endsWith(".tsx")) check(f, jsxText(src));
  }
}
if (backend) {
  // Paquet Python, puis les scripts de construction et d'outillage (packaging : entrées des exécutables, messages
  // montrés au lancement ; tools : sorties lues par la personne qui construit).
  // The Python package, then the build and tooling scripts (packaging: executables' entry points; tools).
  for (const dir of [join("src", "gardien"), "packaging", "tools"]) {
    for (const f of walk(join(root, "..", dir), (n) => n.endsWith(".py"))) {
      check(f, pyUiStrings(f, readFileSync(f, "utf8")), { python: true });
    }
  }
}

if (problems) {
  console.log(`\n${problems} problème(s) de typographie (${scanned.size} fichier(s)).`);
  process.exit(1);
}
console.log(`Typographie : OK (${scanned.size} fichier(s)${backend ? ", backend compris" : ""}). Espace fine U+202F : ${NNBSP.codePointAt(0).toString(16)}.`);
