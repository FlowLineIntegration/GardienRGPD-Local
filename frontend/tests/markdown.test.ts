// Tests du lecteur Markdown sûr / tests of the safe Markdown reader (node --test, types effacés par Node).
// Exemples fictifs uniquement / fictitious examples only.

import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { findExcerpt, listTags, parseMarkdown, parseSnippet, type Block, type Inline, type Src } from "../src/lib/markdown.ts";

/** Texte rendu d'éléments en ligne (balises entre crochets) / rendered text of inline nodes. */
function render(nodes: Inline[], src: Src): string {
  return nodes
    .map((n) => {
      switch (n.t) {
        case "text":
        case "code":
          return src.text.slice(n.s, n.e);
        case "tag":
          return `{${n.label}_${n.n}}`;
        case "strong":
          return `**${render(n.c, src)}**`;
        case "em":
          return `_${render(n.c, src)}_`;
        case "link":
          return `${render(n.c, src)}<${n.url}>`;
        case "image":
          return `[img:${render(n.c, src)}]`;
        case "br":
          return "\n";
      }
    })
    .join("");
}

function kinds(blocks: Block[]): string[] {
  return blocks.map((b) => b.t);
}

test("titres, paragraphes, listes, citation, séparateur, code", () => {
  const md = "# Titre\n\nUn paragraphe\nsur deux lignes.\n\n- un\n- deux\n  suite\n\n1. premier\n2. second\n\n> cité\n\n---\n\n```\ncode [PERSONNE_1]\n```";
  const blocks = parseMarkdown(md);
  assert.deepEqual(kinds(blocks), ["heading", "para", "list", "list", "quote", "hr", "code"]);
  const h = blocks[0] as Extract<Block, { t: "heading" }>;
  assert.equal(h.level, 1);
  assert.equal(render(h.inl, h.src), "Titre");
  const ul = blocks[2] as Extract<Block, { t: "list" }>;
  assert.equal(ul.ordered, false);
  assert.equal(ul.items.length, 2);
  const ol = blocks[3] as Extract<Block, { t: "list" }>;
  assert.equal(ol.ordered, true);
  const code = blocks[6] as Extract<Block, { t: "code" }>;
  assert.equal(render(code.inl, code.src), "code {PERSONNE_1}");
});

test("balises en puces, mise en forme, liens en texte", () => {
  const { src, inl } = parseSnippet("[PERSONNE_1] écrit à **[PERSONNE_2]** : voir [le site](https://exemple.fr) et `x_y`.");
  assert.equal(render(inl, src), "{PERSONNE_1} écrit à **{PERSONNE_2}** : voir le site<https://exemple.fr> et x_y.");
});

test("le HTML reste du texte, jamais interprété", () => {
  const { src, inl } = parseSnippet('<img src=x onerror="alert(1)"><script>alert(2)</script>');
  assert.ok(inl.every((n) => n.t === "text"));
  assert.equal(render(inl, src), '<img src=x onerror="alert(1)"><script>alert(2)</script>');
});

test("les soulignés de noms de fichiers ne deviennent pas de l'italique", () => {
  const { src, inl } = parseSnippet("Compte_rendu_[PERSONNE_1]_2026.docx et snake_case_name");
  assert.equal(render(inl, src), "Compte_rendu_{PERSONNE_1}_2026.docx et snake_case_name");
});

test("tableau pipe avec alignement et cellules échappées", () => {
  const md = "| Nom | Montant |\n|:---|---:|\n| [PERSONNE_1] | 12 \\| 3 |\n| [PERSONNE_2] | 4 |";
  const [t] = parseMarkdown(md) as Extract<Block, { t: "table" }>[];
  assert.equal(t.t, "table");
  assert.deepEqual(t.align, ["left", "right"]);
  assert.equal(t.rows.length, 2);
  assert.equal(render(t.rows[0][0].inl, t.rows[0][0].src), "{PERSONNE_1}");
  assert.equal(render(t.rows[0][1].inl, t.rows[0][1].src), "12 | 3");
});

test("marques de page des PDF", () => {
  const blocks = parseMarkdown("<!-- page 1 -->\nTexte\n\n<!-- page 2 -->\nSuite");
  assert.deepEqual(kinds(blocks), ["page", "para", "page", "para"]);
  assert.equal((blocks[2] as Extract<Block, { t: "page" }>).n, 2);
});

test("chaque caractère garde sa position dans la source (décorations exactes)", () => {
  const md = "## Situation\n\nElle est en **arrêt maladie** depuis mars.";
  const blocks = parseMarkdown(md, 100);
  const p = blocks[1] as Extract<Block, { t: "para" }>;
  const i = p.src.text.indexOf("arrêt");
  assert.equal(md[p.src.map[i] - 100], "a");
  assert.equal(md.slice(p.src.map[i] - 100, p.src.map[i] - 100 + 13), "arrêt maladie");
  // Paragraphe sur deux lignes : le saut de ligne a lui aussi sa position / newline mapped too.
  const two = parseMarkdown("ligne un\nligne deux")[0] as Extract<Block, { t: "para" }>;
  assert.equal(two.src.map[8], 8);
  assert.equal(two.src.map[9], 9);
});

test("extrait : exact, puis replié (casse, accents, espaces)", () => {
  const text = "Il a été en Arrêt  Maladie de mars à mai.";
  assert.deepEqual(findExcerpt(text, "Arrêt  Maladie"), [12, 26]);
  const folded = findExcerpt(text, "arret maladie");
  assert.ok(folded);
  assert.equal(text.slice(folded![0], folded![1]), "Arrêt  Maladie");
  assert.equal(findExcerpt(text, "absent du texte"), null);
});

test("liste des balises", () => {
  assert.deepEqual(listTags("[PERSONNE_1] et [EMAIL_12], pas [x_1] ni [PERSONNE_0]"), ["PERSONNE_1", "EMAIL_12"]);
});

test("aucun dangerouslySetInnerHTML, innerHTML ou eval dans l'interface", () => {
  const root = join(dirname(fileURLToPath(import.meta.url)), "..", "src");
  const files: string[] = [];
  const walk = (d: string) => {
    for (const f of readdirSync(d)) {
      const p = join(d, f);
      if (statSync(p).isDirectory()) walk(p);
      else if (/\.(ts|tsx)$/.test(f)) files.push(p);
    }
  };
  walk(root);
  assert.ok(files.length > 20);
  for (const f of files) {
    const src = readFileSync(f, "utf8");
    assert.ok(!/dangerouslySetInnerHTML|\.innerHTML\s*=|\beval\(|new Function\(/.test(src), f);
  }
});
