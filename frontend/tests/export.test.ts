// Menu Exporter de l'écran Document (contrat « même format » §4, addendum A1) : éléments et leur ordre pour chaque
// état de `file_export`, note de ce que le fichier ne reprend pas (pluriels, quatre entrées au plus), nom proposé tiré
// du titre public (`export_title`), typographie française et mots proscrits (W2).
// The Document screen's Export menu: items and their order for each `file_export` state, the note of what the file
// leaves out (plurals, at most four entries), the proposed name from the public title, French typography, W2 words.

import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { fr } from "../src/i18n/fr.ts";
import { en } from "../src/i18n/en.ts";
import type { DocumentDetail, FileExport } from "../src/api/types.ts";
import {
  FILE_EXTS,
  PREPARING_POLL_MS,
  REMOVED_ORDER,
  REMOVED_SHOWN,
  TEXT_EXPORTS,
  exportChoices,
  exportFileName,
  fileExportOf,
  fileNotes,
  fileStem,
  isPreparing,
  removedItems,
} from "../src/lib/exports.ts";
import { PROGRESS_DELAY_MS, runExport, type ExportDeps, type ExportTexts } from "../src/lib/exportRun.ts";

const here = dirname(fileURLToPath(import.meta.url));
const src = join(here, "..", "src");
const backend = join(here, "..", "..", "src", "gardien");
const read = (p: string) => readFileSync(join(src, p), "utf8");
/** Espace fine insécable, écrite par son code / narrow no-break space, by its code. */
const N = String.fromCodePoint(0x202f);

type D = Pick<DocumentDetail, "status" | "file_export" | "export_title" | "final_markdown">;

const fe = (o: Partial<FileExport>): FileExport => ({
  state: "none",
  ext: null,
  layout: false,
  removed: {},
  reason: null,
  text_docx: false,
  text_pdf: true,
  ...o,
});
const doc = (file_export: unknown, extra: Partial<D> = {}): D => ({
  status: "analyzed",
  file_export: file_export as FileExport,
  export_title: "Lettre_[PERSONNE_1].docx",
  final_markdown: null,
  ...extra,
});
const keys = (d: D) => exportChoices(d, fr).map((c) => c.key);
const TEXT = [...TEXT_EXPORTS];

/** Raison « older_document » du serveur (samefmt/errors.py) / the server's older_document reason. */
const OLDER = {
  code: "older_document",
  fr: `Document ajouté avant cette version de Gardien${N}: ajoutez-le de nouveau pour obtenir le fichier avec sa mise en page.`,
  en: "Document added before this version of Gardien: add it again to get the file with its layout.",
};

test("§4 : fichier prêt d'abord, puis le PDF en texte seul, puis les exports en texte (ordre du contrat)", () => {
  const ready = doc(fe({ state: "ready", ext: "docx", layout: true, removed: { properties: 1 } }));
  assert.deepEqual(keys(ready), ["file", "pdf", ...TEXT]);
  const [file, pdf] = exportChoices(ready, fr);
  assert.deepEqual(file, { key: "file", format: "file", ext: "docx", label: "Word (.docx)", hint: "Même mise en page que votre document" });
  assert.deepEqual(pdf, {
    key: "pdf",
    format: "pdf",
    ext: "pdf",
    label: "PDF (.pdf)",
    hint: `Texte seul, à lire ou à imprimer${N}: la mise en page d’origine n’est pas gardée`,
  });
  const [fileEn, pdfEn] = exportChoices(ready, en);
  assert.equal(fileEn.hint, "Same layout as your document");
  assert.equal(pdfEn.hint, "Text only, to read or print: the original layout is not kept");
  // Aucune promesse que le PDF est « prêt à partager » : des décisions peuvent encore manquer (vérification UX).
  // No promise that the PDF is "ready to share": decisions may still be missing.
  for (const s of [fr.doc.exportMenu.pdfHint, en.doc.exportMenu.pdfHint]) assert.ok(!/partager|share/i.test(s), s);
  // Les exports en texte restent, inchangés / the text exports stay, unchanged.
  for (const t of [fr, en]) {
    const text = exportChoices(ready, t).slice(2);
    assert.deepEqual(
      text.map((c) => [c.format, c.ext, c.label, c.hint]),
      TEXT.map((f) => [f, f, t.doc.exportMenu[f], t.doc.exportMenu[`${f}Hint` as "mdHint"]]),
    );
  }
});

test("§4 : intitulé par extension, et l'indication de la mise en page (gardée, format du fichier, valeurs seules)", () => {
  const FR: Record<string, string> = {
    docx: "Word (.docx)",
    pptx: "PowerPoint (.pptx)",
    xlsx: "Excel (.xlsx)",
    odt: "Texte OpenDocument (.odt)",
    odp: "Présentation OpenDocument (.odp)",
    ods: "Classeur OpenDocument (.ods)",
    csv: "Tableur CSV (.csv)",
    tsv: "Tableur TSV (.tsv)",
  };
  const EN: Record<string, string> = {
    docx: "Word (.docx)",
    pptx: "PowerPoint (.pptx)",
    xlsx: "Excel (.xlsx)",
    odt: "OpenDocument text (.odt)",
    odp: "OpenDocument presentation (.odp)",
    ods: "OpenDocument spreadsheet (.ods)",
    csv: "CSV spreadsheet (.csv)",
    tsv: "TSV spreadsheet (.tsv)",
  };
  assert.deepEqual([...FILE_EXTS].sort(), Object.keys(FR).sort());
  assert.deepEqual(fr.doc.exportMenu.file, FR);
  assert.deepEqual(en.doc.exportMenu.file, EN);
  for (const ext of FILE_EXTS) {
    const choice = exportChoices(doc(fe({ state: "ready", ext, layout: true })), fr)[0];
    assert.equal(choice.label, FR[ext]);
    assert.equal(choice.ext, ext);
    const delimited = ext === "csv" || ext === "tsv";
    assert.equal(choice.hint, delimited ? "Même format que votre fichier" : "Même mise en page que votre document", ext);
  }
  // Ancien classeur (.xls, .xlsb) ou repli : valeurs seulement, dit honnêtement / values only, said plainly.
  const values = exportChoices(doc(fe({ state: "ready", ext: "xlsx", layout: false })), fr)[0];
  assert.equal(values.label, "Excel (.xlsx)");
  assert.equal(values.hint, `Valeurs des cellules seulement${N}: la mise en page n’est pas gardée`);
  assert.equal(exportChoices(doc(fe({ state: "ready", ext: "xlsx", layout: false })), en)[0].hint, "Cell values only: the layout is not kept");
  // `layout` absent : la promesse la plus modeste / missing layout: the most modest promise.
  const raw = { state: "ready", ext: "xlsx", removed: {}, reason: null, text_docx: false, text_pdf: true };
  assert.equal(exportChoices(doc(raw), fr)[0].hint, fr.doc.exportMenu.fileHintValues);
});

test("§4 : indisponible ou sans objet, le PDF et le Word en texte seul sont offerts ; le texte collé n'a pas de Word", () => {
  // Document ajouté avant cette version : la raison du serveur, dans la langue de l'interface.
  const older = doc(fe({ state: "unavailable", reason: OLDER, text_docx: true }));
  assert.deepEqual(keys(older), ["pdf", "docx", ...TEXT]);
  const docx = exportChoices(older, fr)[1];
  assert.deepEqual(docx, { key: "docx", format: "docx", ext: "docx", label: "Word (.docx)", hint: `Texte seul${N}: la mise en page d’origine n’est pas gardée` });
  assert.equal(exportChoices(older, en)[1].hint, "Text only: the original layout is not kept");
  // Deux phrases, pas deux « : » de suite : la raison du serveur commence par une majuscule.
  // Two sentences, not two colons in a row: the server's reason starts with a capital letter.
  assert.deepEqual(fileNotes(older, fr, "fr"), [`Fichier avec sa mise en page indisponible. ${OLDER.fr}`]);
  assert.deepEqual(fileNotes(older, en, "en"), [`File with its layout unavailable. ${OLDER.en}`]);
  // Sans raison : la phrase seule / without a reason: the sentence alone.
  assert.deepEqual(fileNotes(doc(fe({ state: "unavailable", text_docx: true })), fr, "fr"), ["Fichier avec sa mise en page indisponible."]);
  // PDF, RTF, page web, courriel : sans objet, Word et PDF en texte seul / no same-format file, text-only files.
  const pdfSource = doc(fe({ state: "none", text_docx: true }));
  assert.deepEqual(keys(pdfSource), ["pdf", "docx", ...TEXT]);
  assert.deepEqual(fileNotes(pdfSource, fr, "fr"), []);
  // Texte collé, .txt, .md : les exports .md et .txt sont déjà leur format / already their own format.
  assert.deepEqual(keys(doc(fe({ state: "none", text_docx: false }))), ["pdf", ...TEXT]);
  // Rien à lire : pas de PDF non plus / nothing to read: no PDF either.
  assert.deepEqual(keys(doc(fe({ state: "none", text_docx: false, text_pdf: false }))), TEXT);
  // Jamais deux « Word (.docx) » / never two "Word (.docx)" items.
  assert.deepEqual(keys(doc(fe({ state: "ready", ext: "docx", layout: true, text_docx: true }))), ["file", "pdf", ...TEXT]);
});

test("§4 : serveur plus ancien, réponse mal formée ou document pas encore prêt : rien de nouveau n'est offert ni annoncé", () => {
  const ready = fe({ state: "ready", ext: "docx", layout: true, removed: { images: 1, properties: 1 }, text_docx: true });
  for (const d of [
    doc(undefined),
    doc(null),
    doc("ready"),
    doc({ state: "prêt" }),
    doc(fe({ state: "ready", ext: "exe" as FileExport["ext"] })),
    doc(ready, { status: "converting" }),
    doc(ready, { status: "anonymizing" }),
    doc(ready, { status: "error" }),
  ]) {
    const shown = keys(d).filter((k) => k !== "pdf" && k !== "docx");
    assert.deepEqual(shown, TEXT, JSON.stringify(d));
    assert.ok(!keys(d).includes("file"), JSON.stringify(d));
    assert.deepEqual(fileNotes(d, fr, "fr"), [], JSON.stringify(d));
  }
  assert.equal(fileExportOf(doc(ready, { status: "converting" })), null);
  assert.equal(fileExportOf(doc(undefined)), null);
  // Les autres états d'un document lisible gardent le fichier / the other readable states keep the file.
  for (const status of ["ready", "queued", "analyzing", "analyzed"] as const) assert.equal(keys(doc(ready, { status }))[0], "file", status);
});

test("§4 : la note dit ce que le fichier ne reprend pas ; elle finit toujours par l'auteur et les propriétés", () => {
  const ready = (removed: Record<string, number>) => doc(fe({ state: "ready", ext: "docx", layout: true, removed }));
  assert.deepEqual(fileNotes(ready({ images: 2, comments: 1, properties: 1 }), fr, "fr"), [
    `Pour protéger les données, ce fichier ne reprend pas${N}: 2 images, 1 commentaire, l’auteur, certaines polices et les autres propriétés du fichier.`,
  ]);
  assert.deepEqual(fileNotes(ready({ images: 2, comments: 1, properties: 1 }), en, "en"), [
    "To protect the data, this file leaves out: 2 images, 1 comment, the author, some fonts and the other file properties.",
  ]);
  // Rien d'autre que les propriétés : la note les dit quand même / only the properties: still said.
  assert.deepEqual(removedItems({ properties: 1 }, fr), ["l’auteur, certaines polices et les autres propriétés du fichier"]);
  assert.deepEqual(removedItems({}, en), ["the author, some fonts and the other file properties"]);
  // Des polices remplacées (leur nom montrait une valeur masquée) comptent avec les propriétés : même entrée.
  // Fonts replaced (their name showed a masked value) count with the properties: same entry.
  assert.deepEqual(removedItems({ properties: 3 }, en), ["the author, some fonts and the other file properties"]);
  // Zéro, négatif ou autre chose qu'un nombre : ignorés / zero, negative or non-numbers: ignored.
  assert.deepEqual(removedItems({ images: 0, charts: -2, comments: Number.NaN }, fr), [fr.doc.exportMenu.removedProperties]);
});

test("§4 : singulier et pluriel de chaque genre retiré, dans les deux langues ; « caché », jamais « masqué »", () => {
  const one = (t: typeof fr, k: string) => t.doc.exportMenu.removed[k](1);
  const many = (t: typeof fr, k: string) => t.doc.exportMenu.removed[k](3);
  assert.deepEqual(
    REMOVED_ORDER.map((k) => [one(fr, k), many(fr, k)]),
    [
      ["1 image", "3 images"],
      ["1 graphique", "3 graphiques"],
      ["1 objet intégré", "3 objets intégrés"],
      ["1 commentaire", "3 commentaires"],
      ["1 modification suivie", "3 modifications suivies"],
      ["1 élément caché", "3 éléments cachés"],
      ["1 adresse de lien (le texte reste)", "3 adresses de lien (le texte reste)"],
      ["1 champ automatique (son texte reste)", "3 champs automatiques (leur texte reste)"],
      ["les macros", "les macros"],
      ["1 formule (remplacée par sa valeur)", "3 formules (remplacées par leur valeur)"],
      [
        "1 règle du tableur (validation, mise en forme conditionnelle, noms définis)",
        "3 règles du tableur (validation, mise en forme conditionnelle, noms définis)",
      ],
      ["1 tableau croisé dynamique", "3 tableaux croisés dynamiques"],
      [
        "la mise en forme (styles, largeurs de colonnes, cellules fusionnées)",
        "la mise en forme (styles, largeurs de colonnes, cellules fusionnées)",
      ],
      ["1 passage que Gardien n’a pas lu (texte caché, par exemple)", "3 passages que Gardien n’a pas lus (texte caché, par exemple)"],
    ],
  );
  assert.deepEqual(
    REMOVED_ORDER.map((k) => [one(en, k), many(en, k)]),
    [
      ["1 image", "3 images"],
      ["1 chart", "3 charts"],
      ["1 embedded object", "3 embedded objects"],
      ["1 comment", "3 comments"],
      ["1 tracked change", "3 tracked changes"],
      ["1 hidden item", "3 hidden items"],
      ["1 link address (the text stays)", "3 link addresses (the text stays)"],
      ["1 automatic field (its text stays)", "3 automatic fields (their text stays)"],
      ["the macros", "the macros"],
      ["1 formula (replaced by its value)", "3 formulas (replaced by their value)"],
      [
        "1 spreadsheet rule (validation, conditional formatting, defined names)",
        "3 spreadsheet rules (validation, conditional formatting, defined names)",
      ],
      ["1 pivot table", "3 pivot tables"],
      ["the formatting (styles, column widths, merged cells)", "the formatting (styles, column widths, merged cells)"],
      ["1 passage Gardien did not read (hidden text, for example)", "3 passages Gardien did not read (hidden text, for example)"],
    ],
  );
  // Les grands nombres suivent la langue (espace fine en français) / large numbers follow the language.
  assert.equal(fr.doc.exportMenu.removed.images(1200), `1${N}200 images`);
  assert.equal(en.doc.exportMenu.removed.images(1200), "1,200 images");
  // « masqué » est le mot de Gardien pour « remplacé par une balise » : jamais pour ce qui est retiré du fichier.
  for (const k of REMOVED_ORDER) for (const n of [1, 3]) assert.ok(!/masqu/i.test(fr.doc.exportMenu.removed[k](n)), k);
});

test("§4 : quatre genres nommés au plus, dans l'ordre du serveur, puis « … », puis les propriétés", () => {
  assert.equal(REMOVED_SHOWN, 4);
  const removed = { pivots: 1, images: 2, links: 3, comments: 1, fields: 2, unread_text: 1, properties: 1 };
  assert.deepEqual(removedItems(removed, fr), [
    "2 images",
    "1 commentaire",
    "3 adresses de lien (le texte reste)",
    "2 champs automatiques (leur texte reste)",
    "…",
    "l’auteur, certaines polices et les autres propriétés du fichier",
  ]);
  // Exactement quatre : pas de « … » / exactly four: no "…".
  assert.deepEqual(removedItems({ images: 1, charts: 1, objects: 1, comments: 1 }, en), [
    "1 image",
    "1 chart",
    "1 embedded object",
    "1 comment",
    "the author, some fonts and the other file properties",
  ]);
  // Un genre que l'interface ne connaît pas encore n'est pas tu : « … » le dit / an unknown kind is not hidden.
  assert.deepEqual(removedItems({ images: 1, scripts: 2, properties: 1 }, fr), [
    "1 image",
    "…",
    "l’auteur, certaines polices et les autres propriétés du fichier",
  ]);
});

test("§4 : le nom proposé vient du titre public (export_title), jamais du titre stocké, comme celui du serveur", () => {
  const ready = fe({ state: "ready", ext: "xlsx", layout: true });
  // Le titre stocké répète un texte masqué dans la version finale : le titre public est « document » (C10).
  const masked = { ...doc(ready, { export_title: "document", final_markdown: "texte" }), title: "Suivi_Jean_Dupont.xlsx" };
  for (const c of exportChoices(masked, fr)) {
    const name = exportFileName(masked, c, fr);
    assert.ok(!name.includes("Dupont"), name);
    assert.ok(name.endsWith(`.${c.ext}`), name);
  }
  const names = (d: D, t: typeof fr) => exportChoices(d, t).map((c) => exportFileName(d, c, t));
  assert.deepEqual(names(masked, fr), [
    "document - version finale.xlsx",
    "document - version finale.pdf",
    "document - version finale.md",
    "document - version finale.txt",
    "document - rapport RGPD.html",
    "document - rapport RGPD.json",
  ]);
  const protectedDoc = doc(fe({ state: "none", text_docx: true }), { export_title: "Relance_loyers_[PERSONNE_1]_octobre.pdf" });
  assert.deepEqual(names(protectedDoc, en).slice(0, 3), [
    "Relance_loyers_[PERSONNE_1]_octobre - protected version.pdf",
    "Relance_loyers_[PERSONNE_1]_octobre - protected version.docx",
    "Relance_loyers_[PERSONNE_1]_octobre - protected version.md",
  ]);
  // Titre absent (serveur plus ancien), vide ou fait de signes interdits : « document » / missing or empty title.
  assert.equal(fileStem(undefined), "document");
  assert.equal(fileStem("   "), "document");
  assert.equal(fileStem("..."), "document");
  assert.equal(fileStem('a<b>c:d"e/f\\g|h?i*j.docx'), "a_b_c_d_e_f_g_h_i_j");
  assert.equal(fileStem("Note  //  ??x.pdf"), "Note  _  _x"); // une suite de signes interdits → un seul « _ »
  assert.equal(fileStem(`Bilan${String.fromCodePoint(1)}${String.fromCodePoint(31)}2026.md`), "Bilan_2026");
  assert.equal(fileStem("a".repeat(200) + ".docx").length, 120);
  assert.equal(fileStem("version.2.final"), "version.2");
  // Les mots des noms sont ceux du serveur (report.py, _T) / the name words are the server's.
  const report = readFileSync(join(backend, "report.py"), "utf8");
  for (const [key, ui] of [
    ["file_protected", "nameProtected"],
    ["file_final", "nameFinal"],
    ["file_report", "nameReport"],
  ] as const) {
    const m = new RegExp(`"${key}": \\{"fr": "([^"]+)", "en": "([^"]+)"\\}`).exec(report);
    assert.ok(m, key);
    assert.equal(fr.doc.exportMenu[ui], m![1], key);
    assert.equal(en.doc.exportMenu[ui], m![2], key);
  }
});

test("§4 : l'écran branche le menu sur exports.ts, garde les notes d'avant en tête, et passe l'extension", () => {
  const screen = read("screens/Document.tsx");
  assert.ok(screen.includes("exportChoices(detail, t).map((choice) =>"), "éléments du menu");
  assert.ok(
    screen.includes("saveExport(detail.id, choice.format, choice.ext, exportFileName(detail, choice, t), exportTexts, docxName);"),
    "nom, extension et nom du Word en texte seul",
  );
  assert.ok(screen.includes('const docxName = exportFileName(detail, { format: "docx", ext: "docx" }, t);'), "nom du Word en texte seul");
  // Élément en préparation : grisé, avec une roue ; menu occupé pendant un export de ce document.
  // Item being prepared: greyed out, with a spinner; menu busy while an export of this document runs.
  assert.ok(screen.includes("disabled: choice.preparing,") && screen.includes("busy: choice.preparing,"), "élément en préparation");
  assert.ok(screen.includes("const exporting = useApp((s) => isExporting(s, id));") && screen.includes("busy={exporting}"), "menu occupé");
  assert.ok(!/exportName\(detail\.title|exportFileName\([^)]*detail\.title/.test(screen), "jamais le titre stocké");
  assert.ok(screen.includes("const exportNotes = fileNotes(detail, t, lang);"), "notes du fichier");
  // Décisions en attente et analyse inachevée d'abord, puis le fichier, puis « La version … sera exportée. »
  const a = screen.indexOf("{shareNotes.map(");
  const b = screen.indexOf("{exportNotes.map(");
  const c = screen.indexOf("t.doc.exportMenu.final : t.doc.exportMenu.protected");
  assert.ok(a > 0 && a < b && b < c, `${a} ${b} ${c}`);
  // La boîte « Enregistrer sous » reçoit l'extension ; le téléchargement aussi, pour le nom de secours.
  const run = read("lib/exportRun.ts");
  assert.ok(run.includes("const path = await deps.saveFile(req.defaultName, req.ext);"));
  assert.ok(run.includes("const dl = await deps.exportDownload(req.docId, req.format, req.ext);"));
  const store = read("state/store.ts");
  assert.ok(store.includes("saveFile: (name, fileExt) => native.saveFile(name, fileExt),"));
  assert.ok(store.includes("exportDownload: (id, fmt, fileExt) => api.exportDownload(id, fmt, fileExt),"));
  assert.ok(store.includes("return runExport({ docId, format, ext, defaultName, docxName }, texts, {"));
  const client = read("api/client.ts");
  assert.ok(client.includes("dispositionName(res.headers.get(\"Content-Disposition\"), `document.${ext}`)"));
  const types = read("api/types.ts");
  assert.ok(types.includes('export type ExportFormat = "md" | "txt" | "html" | "json" | "file" | "docx" | "pdf";'));
});

test("§4 : typographie française (U+202F avant « : ») et aucun mot proscrit (W2) dans le menu", () => {
  const all = (t: typeof fr) => {
    const m = t.doc.exportMenu;
    const out = [
      ...Object.values(m.file),
      m.fileHint,
      m.fileHintDelimited,
      m.fileHintValues,
      m.filePreparing,
      t.doc.exporting,
      t.doc.exportTextDocx,
      m.pdf,
      m.pdfHint,
      m.docx,
      m.docxHint,
      m.removedMore,
      m.removedProperties,
      m.unavailable("x"),
      m.unavailable(""),
      m.removedNote(["x", "y"]),
      ...REMOVED_ORDER.flatMap((k) => [m.removed[k](1), m.removed[k](2)]),
      ...Object.values(t.journal.values.file),
      ...Object.values(t.journal.values.format),
    ];
    return out;
  };
  for (const s of all(fr)) {
    assert.ok(!/ [:;!?]/.test(s), `espace ordinaire avant un signe double : ${s}`);
    assert.ok(!s.includes("'"), `apostrophe droite : ${s}`);
  }
  for (const s of [fr.doc.exportMenu.fileHintValues, fr.doc.exportMenu.pdfHint, fr.doc.exportMenu.docxHint, fr.doc.exportMenu.removedNote(["x"])])
    assert.ok(s.includes(`${N}:`), s);
  // Hors parenthèses, une entrée de la liste n'a pas de virgule : la liste se lit sans ambiguïté.
  // Outside brackets an entry has no comma, so the list reads unambiguously.
  for (const t of [fr, en])
    for (const k of REMOVED_ORDER)
      for (const n of [1, 3]) assert.ok(!t.doc.exportMenu.removed[k](n).replace(/\([^)]*\)/g, "").includes(","), `${t.lang} ${k}`);
  const banned = {
    fr: /anonym|(?<!\p{L})sûre?s?(?!\p{L})|sécuris|garanti|certifi|conforme/iu,
    en: /anonym|\bsafe(r|st|ly)?\b|\bsecure[ds]?\b|guarantee|certif|compliant/i,
  };
  for (const [t, re] of [
    [fr, banned.fr],
    [en, banned.en],
  ] as const) {
    for (const s of all(t)) assert.ok(!re.test(s), `${t.lang}: ${s}`);
    // Les raisons et codes du registre aussi / the log's codes too.
    for (const s of Object.values(t.journal.codes)) assert.ok(!re.test(s), `${t.lang}: ${s}`);
  }
  // « PDF » seulement, jamais « PDF/A » (addendum A1) / "PDF" only, never "PDF/A".
  for (const s of [...all(fr), ...all(en)]) assert.ok(!/PDF\/A/.test(s), s);
});

test("Aide : une question dit où trouver le fichier dans son format, ce qu'il ne reprend pas, et le texte seul", () => {
  for (const [t, q, words] of [
    [
      fr,
      "son format",
      [
        `«${N}Exporter${N}»`,
        "l’auteur, certaines polices et les autres propriétés du fichier",
        "est remplacée par une police courante",
        "Word (.docx)",
        "PDF (.pdf)",
        "n’est pas proposé",
      ],
    ],
    [
      en,
      "its own format",
      [
        "“Export”",
        "the author, some fonts and the other file properties",
        "is replaced by a common font",
        "Word (.docx)",
        "PDF (.pdf)",
        "it is not offered",
      ],
    ],
  ] as const) {
    const entry = t.help.faq.find((f) => f.q.includes(q));
    assert.ok(entry, t.lang);
    const text = entry!.a.join(" ");
    for (const w of words) assert.ok(text.includes(w), `${t.lang}: ${w}`);
    // Les réponses citées par les tests d'avant gardent leur place / the answers older tests quote keep their place.
    assert.ok(t.help.faq.indexOf(entry!) > 4, t.lang);
  }
});

/* --- Fichier préparé après « ready » (contrat « preparing ») / file prepared after "ready" ----------------------- */

test("preparing : l'élément du fichier est grisé, « Préparation du fichier… », le PDF reste ; l'en-tête n'ajoute rien", () => {
  const prep = doc(fe({ state: "preparing", ext: "xlsx", layout: true }));
  assert.deepEqual(keys(prep), ["file", "pdf", ...TEXT]);
  assert.deepEqual(exportChoices(prep, fr)[0], {
    key: "file",
    format: "file",
    ext: "xlsx",
    label: "Excel (.xlsx)",
    hint: "Préparation du fichier…",
    preparing: true,
  });
  assert.equal(exportChoices(prep, en)[0].hint, "Preparing the file…");
  assert.equal(exportChoices(prep, en)[0].label, "Excel (.xlsx)");
  // Le contrat cite l'extension visée avec son point (« .xlsx ») : lue de même / the dotted form reads the same.
  const dotted = doc(fe({ state: "preparing", ext: ".xlsx" as FileExport["ext"], layout: true }));
  assert.deepEqual(exportChoices(dotted, fr)[0], exportChoices(prep, fr)[0]);
  assert.equal(isPreparing(dotted), true);
  assert.equal(exportChoices(doc(fe({ state: "ready", ext: ".docx" as FileExport["ext"], layout: true })), fr)[0].ext, "docx");
  // Les autres éléments restent actifs / the other items stay active.
  assert.ok(exportChoices(prep, fr).slice(1).every((c) => !c.preparing));
  assert.deepEqual(fileNotes(prep, fr, "fr"), []);
  assert.equal(isPreparing(prep), true);
  assert.equal(PREPARING_POLL_MS, 2000);
  // Une fois prêt : actif, et la relecture s'arrête / once ready: active, and the polling stops.
  const ready = doc(fe({ state: "ready", ext: "xlsx", layout: true }));
  assert.equal(isPreparing(ready), false);
  assert.ok(!exportChoices(ready, fr)[0].preparing);
  // Un Word en préparation n'ajoute pas de second « Word (.docx) » / no second Word item while a .docx is prepared.
  assert.deepEqual(keys(doc(fe({ state: "preparing", ext: "docx", layout: true, text_docx: true }))), ["file", "pdf", ...TEXT]);
  // Sans extension connue, ou document pas encore lisible : rien n'est offert ni relu / nothing offered nor polled.
  for (const d of [
    doc(fe({ state: "preparing", ext: null })),
    doc(fe({ state: "preparing", ext: "exe" as FileExport["ext"] })),
    doc(fe({ state: "preparing", ext: "xlsx" }), { status: "anonymizing" }),
  ]) {
    assert.ok(!keys(d).includes("file"), JSON.stringify(d));
    assert.equal(isPreparing(d), false, JSON.stringify(d));
  }
  // Ni genres retirés ni raison pendant la préparation / neither removed kinds nor a reason while preparing.
  const parsed = fileExportOf(doc({ ...fe({ state: "preparing", ext: "ods" }), removed: { images: 2 }, reason: OLDER }));
  assert.deepEqual(parsed && { state: parsed.state, ext: parsed.ext, removed: parsed.removed, reason: parsed.reason }, {
    state: "preparing",
    ext: "ods",
    removed: {},
    reason: null,
  });
});

test("preparing : Gardien fermé pendant la préparation, la raison file_interrupted se lit comme les autres", () => {
  const INTERRUPTED = {
    code: "file_interrupted",
    fr: "La préparation du fichier a été interrompue (Gardien a été fermé). Ajoutez de nouveau le document pour obtenir le fichier.",
    en: "Preparing the file was interrupted (Gardien was closed). Add the document again to get the file.",
  };
  const d = doc(fe({ state: "unavailable", reason: INTERRUPTED, text_docx: true }));
  assert.deepEqual(keys(d), ["pdf", "docx", ...TEXT]);
  assert.deepEqual(fileNotes(d, fr, "fr"), [`Fichier avec sa mise en page indisponible. ${INTERRUPTED.fr}`]);
  assert.deepEqual(fileNotes(d, en, "en"), [`File with its layout unavailable. ${INTERRUPTED.en}`]);
  // Le registre dit ces codes et l'état « en préparation » / the log tells these codes and the preparing state.
  for (const t of [fr, en]) for (const code of ["file_preparing", "file_interrupted"]) assert.ok(t.journal.codes[code], `${t.lang} ${code}`);
  assert.equal(fr.journal.values.file.preparing, "en préparation");
  assert.equal(en.journal.values.file.preparing, "being prepared");
});

test("preparing : l'écran relit le détail toutes les 2 s tant que le fichier se prépare, et s'arrête en partant", () => {
  const hook = read("screens/document/useDocument.ts");
  assert.ok(hook.includes("const preparing = isPreparing(detail);"), "état lu par exports.ts");
  assert.ok(hook.includes("timer = window.setTimeout(() => void tick(), PREPARING_POLL_MS);"), "relecture");
  assert.ok(hook.includes("stopped = true;") && hook.includes("if (timer !== null) window.clearTimeout(timer);"), "arrêt");
  assert.ok(hook.includes("}, [preparing, reload]);"), "arrêt dès que l'état change");
  // Élément grisé : atteint au clavier, sans action ; menu occupé : garde le focus, ne s'ouvre pas.
  // Greyed-out item: reachable, no action; busy menu: keeps the focus, does not open.
  const menu = read("components/Menu.tsx");
  assert.ok(menu.includes("aria-disabled={it.disabled || undefined}") && menu.includes("if (it.disabled) return;"));
  assert.ok(menu.includes("aria-disabled={busy || undefined}") && menu.includes("if (!busy) setOpen((o) => !o);"));
  assert.ok(!/[^-]disabled=\{busy/.test(menu), "jamais disabled : le focus se perdrait");
});

/* --- Déroulé d'un export (lib/exportRun.ts) / how an export runs ------------------------------------------------ */

const TEXTS: ExportTexts = {
  exported: fr.doc.exported,
  downloaded: fr.doc.downloaded,
  reveal: fr.doc.reveal,
  exporting: fr.doc.exporting,
  textDocx: fr.doc.exportTextDocx,
};

interface FakeToast {
  id: number;
  level: string;
  text: string;
  action?: { label: string; run: () => void };
  busy?: boolean;
}

/** Dépendances fictives : chaque appel noté, minuteries déclenchées à la main, export lent sur demande.
 *  Fake dependencies: every call logged, timers fired by hand, a slow export on request. */
function fake(opts: { path?: string | null; browser?: boolean; fail?: { code: string; text: string }; slow?: boolean } = {}) {
  const calls: string[] = [];
  const toasts: FakeToast[] = [];
  const dismissed: number[] = [];
  const busy = new Set<string>();
  const timers: { fn: () => void; ms: number; live: boolean }[] = [];
  let release: () => void = () => {};
  let seq = 1;
  const work = (format: string) => {
    const done = opts.slow ? new Promise<void>((r) => (release = r)) : Promise.resolve();
    return done.then(() => {
      if (opts.fail && format === "file") throw opts.fail;
    });
  };
  const deps: ExportDeps = {
    whenReady: async () => true,
    saveFile: async (name, ext) => {
      calls.push(`saveFile ${name} | ${ext}`);
      return opts.browser ? undefined : opts.path === undefined ? "C:\\Exports\\lettre" : opts.path;
    },
    exportTo: async (id, format, path) => {
      calls.push(`exportTo ${id} ${format}`);
      await work(format);
      return { path: `${path}.${format === "file" ? "xlsx" : format}` };
    },
    exportDownload: async (id, format, ext) => {
      calls.push(`exportDownload ${id} ${format} ${ext}`);
      await work(format);
      return { blob: new Blob(["x"]), filename: `lettre.${ext}` };
    },
    saveBlob: (dl) => calls.push(`saveBlob ${dl.filename}`),
    reveal: (path) => calls.push(`reveal ${path}`),
    toast: (level, text, action, o) => {
      const id = seq++;
      toasts.push({ id, level, text, action, busy: o?.busy });
      return id;
    },
    dismissToast: (id) => dismissed.push(id),
    errorText: (err) => (err as { text: string }).text,
    errorCode: (err) => (err as { code?: string }).code ?? null,
    isBusy: (id) => busy.has(id),
    setBusy: (id, b) => {
      calls.push(`busy ${id} ${b}`);
      if (b) busy.add(id);
      else busy.delete(id);
    },
    later: (fn, ms) => {
      timers.push({ fn, ms, live: true });
      return timers.length - 1;
    },
    cancel: (handle) => {
      timers[handle as number].live = false;
    },
  };
  const fire = () => {
    for (const t of timers) {
      if (!t.live) continue;
      t.live = false;
      t.fn();
    }
  };
  return { deps, calls, toasts, dismissed, busy, timers, fire, release: () => release() };
}

const settle = () => new Promise<void>((r) => setTimeout(r, 0));

test("export : enregistré par la fenêtre, document occupé pendant l'export, « Afficher » offert ; rien de plus", async () => {
  const f = fake();
  const out = await runExport({ docId: "d1", format: "file", ext: "xlsx", defaultName: "Suivi - version protégée.xlsx" }, TEXTS, f.deps);
  assert.equal(out, "done");
  assert.deepEqual(f.calls, ["busy d1 true", "saveFile Suivi - version protégée.xlsx | xlsx", "exportTo d1 file", "busy d1 false"]);
  // Export rapide : la minuterie de « Création du fichier… » est annulée avant d'avoir sonné / quick: no progress toast.
  assert.deepEqual(f.timers.map((t) => [t.ms, t.live]), [[PROGRESS_DELAY_MS, false]]);
  assert.equal(f.toasts.length, 1);
  assert.equal(f.toasts[0].level, "success");
  assert.equal(f.toasts[0].text, `Enregistré${N}: C:\\Exports\\lettre.xlsx`);
  assert.equal(f.toasts[0].action?.label, "Afficher");
  f.toasts[0].action!.run();
  assert.equal(f.calls.at(-1), "reveal C:\\Exports\\lettre.xlsx");
});

test("export : un export long montre « Création du fichier… » jusqu'à sa fin, et un second clic ne relance rien", async () => {
  const f = fake({ slow: true });
  const first = runExport({ docId: "d1", format: "file", ext: "xlsx", defaultName: "a.xlsx" }, TEXTS, f.deps);
  await settle();
  assert.ok(f.busy.has("d1"), "occupé pendant l'export");
  // Deuxième clic sur le même document : refusé, aucun dialogue, aucun export / second click: refused.
  assert.equal(await runExport({ docId: "d1", format: "pdf", ext: "pdf", defaultName: "a.pdf" }, TEXTS, f.deps), "busy");
  assert.equal(f.calls.filter((c) => c.startsWith("saveFile")).length, 1);
  // Un autre document peut s'exporter / another document can export.
  assert.ok(!f.deps.isBusy("d2"));
  f.fire();
  assert.deepEqual(f.toasts.map((t) => [t.level, t.text, t.busy]), [["info", "Création du fichier…", true]]);
  f.release();
  assert.equal(await first, "done");
  assert.deepEqual(f.dismissed, [f.toasts[0].id], "le message de progression est retiré");
  assert.equal(f.toasts.at(-1)?.level, "success");
  assert.ok(!f.busy.has("d1"), "plus occupé");
});

test("export : annulé dans « Enregistrer sous », ou téléchargé par le navigateur", async () => {
  const cancelled = fake({ path: null });
  assert.equal(await runExport({ docId: "d1", format: "md", ext: "md", defaultName: "a.md" }, TEXTS, cancelled.deps), "cancelled");
  assert.deepEqual(cancelled.calls, ["busy d1 true", "saveFile a.md | md", "busy d1 false"]);
  assert.equal(cancelled.toasts.length, 0);
  const browser = fake({ browser: true });
  assert.equal(await runExport({ docId: "d1", format: "file", ext: "ods", defaultName: "a.ods" }, TEXTS, browser.deps), "done");
  assert.deepEqual(browser.calls.slice(2, 4), ["exportDownload d1 file ods", "saveBlob lettre.ods"]);
  assert.equal(browser.toasts.at(-1)?.text, "lettre.ods enregistré dans vos téléchargements.");
});

test("export : file_final_failed offre d'un clic « Word (.docx), texte seul », qui exporte le format docx", async () => {
  const text = "Les identifiants masqués n’ont pas pu être replacés dans le fichier. Exportez plutôt la version texte seul (Word ou PDF).";
  const f = fake({ fail: { code: "file_final_failed", text } });
  const req = { docId: "d1", format: "file" as const, ext: "odt", defaultName: "Lettre - version finale.odt", docxName: "Lettre - version finale.docx" };
  assert.equal(await runExport(req, TEXTS, f.deps), "error");
  assert.ok(!f.busy.has("d1"));
  const err = f.toasts.at(-1)!;
  assert.equal(err.level, "error");
  assert.equal(err.text, text);
  assert.equal(err.action?.label, "Word (.docx), texte seul");
  assert.equal(en.doc.exportTextDocx, "Word (.docx), text only");
  err.action!.run();
  await settle();
  await settle();
  assert.deepEqual(f.calls.slice(-4), ["busy d1 true", "saveFile Lettre - version finale.docx | docx", "exportTo d1 docx", "busy d1 false"]);
  assert.equal(f.toasts.at(-1)?.level, "success");
  // Une autre erreur, un autre format, ou pas de nom pour le Word : pas d'action / otherwise: no action.
  for (const [fail, r] of [
    [{ code: "file_unavailable", text: "x" }, req],
    [{ code: "file_final_failed", text: "x" }, { ...req, docxName: undefined }],
  ] as const) {
    const g = fake({ fail });
    await runExport(r, TEXTS, g.deps);
    assert.equal(g.toasts.at(-1)?.level, "error");
    assert.equal(g.toasts.at(-1)?.action, undefined, JSON.stringify(fail));
  }
});

/* --- Relecture des sources du serveur, quand elles existent / backend sources, when present ------------------- */

test("contrat : genres retirés, extensions et formats d'export sont ceux du serveur (samefmt/types.py, report.py)", (t) => {
  const typesPy = join(backend, "samefmt", "types.py");
  if (!existsSync(typesPy)) {
    t.skip("samefmt/types.py absent : le groupe du cœur ne l'a pas encore livré / not delivered yet");
    return;
  }
  const py = readFileSync(typesPy, "utf8");
  const kinds = /REMOVED_KINDS\s*(?::[^=]+)?=\s*\(([^)]*)\)/.exec(py);
  assert.ok(kinds, "REMOVED_KINDS");
  const list = [...kinds![1].matchAll(/"([a-z_]+)"/g)].map((m) => m[1]);
  assert.deepEqual(list, [...REMOVED_ORDER, "properties"]);
  const mime = /MIME\s*(?::[^=]+)?=\s*\{([\s\S]*?)\}/.exec(py);
  assert.ok(mime, "MIME");
  const exts = new Set([...mime![1].matchAll(/"([a-z]+)"\s*:/g)].map((m) => m[1]));
  for (const ext of FILE_EXTS) assert.ok(exts.has(ext), ext);
  const report = readFileSync(join(backend, "report.py"), "utf8");
  const formats = /EXPORT_FORMATS\s*(?::[^=]+)?=\s*\(([^)]*)\)/.exec(report);
  if (formats) {
    const served = [...formats[1].matchAll(/"([a-z]+)"/g)].map((m) => m[1]).sort();
    const types = read("api/types.ts");
    const declared = /export type ExportFormat = ([^;]+);/.exec(types)![1];
    assert.deepEqual([...declared.matchAll(/"([a-z]+)"/g)].map((m) => m[1]).sort(), served);
  }
});
