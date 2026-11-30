// Vérificateur de typographie (scripts/check-typography.mjs) : échantillons de non-régression du Python
// (scripts/typo-samples), où chaque ligne qui finit par le commentaire « report » doit être signalée, et elle seule.
// Typography checker: Python regression samples, where every line ending with the "report" comment must be reported,
// and no other line. Exemples fictifs uniquement / fictitious examples only.

import { test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { basename, dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const script = join(here, "..", "scripts", "check-typography.mjs");
const samples = join(here, "..", "scripts", "typo-samples");

interface Run {
  status: number | null;
  out: string;
  /** Lignes signalées, sans doublon, dans l'ordre / reported lines, unique, in order. */
  lines: number[];
}

function check(file: string): Run {
  const run = spawnSync(process.execPath, [script, file], { encoding: "utf8" });
  const name = basename(file);
  const lines = run.stdout
    .split("\n")
    .filter((l) => l.includes(`${name}:`))
    .map((l) => Number(l.slice(l.indexOf(`${name}:`) + name.length + 1).split(":")[0]));
  return { status: run.status, out: run.stdout, lines: [...new Set(lines)].sort((a, b) => a - b) };
}

/** Lignes marquées « # report » en fin de ligne / lines ending with "# report". */
function marked(file: string): number[] {
  return readFileSync(file, "utf8")
    .split("\n")
    .flatMap((l, k) => (/\s#\s*report\s*$/.test(l) ? [k + 1] : []));
}

/** Messages du vérificateur pour une ligne / the checker's messages for one line. */
function messages(run: Run, file: string, line: number): string[] {
  const at = `${basename(file)}:${line}: `;
  return run.out.split("\n").filter((l) => l.includes(at)).map((l) => l.slice(l.indexOf(at) + at.length));
}

const files = readdirSync(samples).filter((n) => n.endsWith(".py"));

test("F13 : les échantillons du vérificateur existent (messages, taxonomy.py)", () => {
  assert.deepEqual(files.sort(), ["backend_samples.py", "taxonomy.py"]);
});

for (const name of files) {
  test(`F13 : check:typo, échantillons ${name} : chaque ligne « report » est signalée, aucune autre`, () => {
    const file = join(samples, name);
    const want = marked(file);
    assert.ok(want.length >= 3, "l'échantillon attend des signalements");
    const run = check(file);
    assert.equal(run.status, 1, run.out);
    assert.deepEqual(run.lines, want, run.out);
  });
}

test("F13 (a-e) : barre échappée, français sans accent, suite d'une valeur fr, signe coupé, signe partagé", () => {
  const file = join(samples, "backend_samples.py");
  const src = readFileSync(file, "utf8").split("\n");
  const lineOf = (start: string) => src.findIndex((l) => l.startsWith(start)) + 1;
  const run = check(file);
  const space = "espace ordinaire avant un signe double";
  // (a) « C:\\donnees » : une barre échappée puis d, pas \d / an escaped backslash then d, not \d.
  for (const v of ["A1 =", "A2 =", "A3 ="]) assert.ok(messages(run, file, lineOf(v))[0]?.startsWith(space), v);
  assert.deepEqual(messages(run, file, lineOf("A4 =")), [], "une vraie expression régulière reste sautée");
  // (b) « Erreur : %s », « Impossible de lire le fichier : %s », « Lecture impossible : %s ».
  for (const v of ["B1 =", "B2 =", "B3 =", "B4 ="]) assert.ok(messages(run, file, lineOf(v)).length === 1, v);
  for (const v of ["B6 =", "B7 =", "B8 =", "B9 =", "B10 =", "B11 =", "B12 ="]) assert.deepEqual(messages(run, file, lineOf(v)), [], `${v} : anglais`);
  // (c) et (d) : le message est lu en entier, signalé à sa première ligne / read whole, reported at its first line.
  assert.ok(run.out.includes('"La premiere partie du message, suite : X"'), run.out);
  assert.ok(run.out.includes('"Le fichier est verrouille : attendez"'), run.out);
  assert.deepEqual(messages(run, file, lineOf("D3 =")), [], "deux éléments d'une liste ne sont pas joints");
  // (e) « FR / EN : X » : le signe partagé suit le côté anglais / the shared sign follows the English side.
  assert.ok(messages(run, file, lineOf("E1 ="))[0]?.includes("après « / »"), run.out);
  assert.deepEqual(messages(run, file, lineOf("E3 =")), [], "côté anglais à l'anglaise : rien");
});

test("F13 / C22 : l'apostrophe droite d'une élision française est signalée en Python, jamais l'apostrophe anglaise", () => {
  const file = join(samples, "backend_samples.py");
  const src = readFileSync(file, "utf8").split("\n");
  const lineOf = (start: string) => src.findIndex((l) => l.startsWith(start)) + 1;
  const run = check(file);
  for (const v of ["P1 =", "P4 =", "P6 =", "publish(", "P7 ="]) {
    assert.deepEqual(messages(run, file, lineOf(v)).map((m) => m.split(":")[0]), ["apostrophe droite (utiliser ’)"], v);
  }
  for (const v of ["P2 =", "P3 =", "P5 ="]) assert.deepEqual(messages(run, file, lineOf(v)), [], v);
  // Exemptions commentées : expression régulière, motif de fichier, source générée, triples guillemets.
  for (const v of ["N1 =", "N2 =", "N3 =", "N4 =", "N5 =", "N6 =", "N7 ="]) assert.deepEqual(messages(run, file, lineOf(v)), [], v);
  const checker = readFileSync(script, "utf8");
  for (const role of ['"regex"', '"file-pattern"', '"model-input"', '"cue"', '"generated-code"']) assert.ok(checker.includes(`return ${role}`), role);
});

test("F13 / C22 : taxonomy.py, hint_fr (entrée du modèle) et indices lexicaux exemptés, libellés lus", () => {
  const file = join(samples, "taxonomy.py");
  const run = check(file);
  assert.ok(run.out.includes('"Situation d\'une personne"') && run.out.includes('"Données d\'un enfant"'), run.out);
  assert.ok(!/salaire d'une personne|informations sur l'enfant|avis d'imposition|juge d'instruction|hébergement d'urgence/.test(run.out), run.out);
  // Le même texte hors de taxonomy.py est lu : l'exemption tient au fichier / the same text elsewhere is read.
  const dir = mkdtempSync(join(tmpdir(), "gardien-typo-tax-"));
  try {
    const other = join(dir, "categories.py");
    writeFileSync(other, readFileSync(file, "utf8"));
    const elsewhere = check(other);
    assert.ok(elsewhere.out.includes("salaire d'une personne") && elsewhere.out.includes("avis d'imposition"), elsewhere.out);
  } finally {
    rmSync(dir, { recursive: true, force: true }); // dossier temporaire de ce test seulement / this test's temp dir only
  }
});

test("F13 : le vérificateur écrit U+202F et U+00A0 par leur code (aucun caractère invisible dans sa source)", () => {
  const checker = readFileSync(script, "utf8");
  const invisible = [...checker].filter((c) => [0x202f, 0xa0, 0x2007, 0x2009, 0x200b, 0xfeff].includes(c.codePointAt(0)!));
  assert.deepEqual(invisible, []);
  assert.ok(checker.includes("String.fromCodePoint(0x202f)"));
});
