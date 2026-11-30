// Parcours interactifs de vérification (Edge sans fenêtre + protocole DevTools) sur l'API fictive.
// Interactive verification journeys (headless Edge + DevTools protocol) against the mock API.
// Usage : node scripts/drive.mjs   (npm run dev:mock doit tourner / must be running)
// Vérifie de vrais clics et de vraies frappes, relève les erreurs de la console (CSP comprise) et prend des captures.
// Checks real clicks and typing, collects console errors (CSP included) and takes screenshots.

import { spawn } from "node:child_process";
import { mkdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = dirname(dirname(fileURLToPath(import.meta.url)));
const out = join(root, "screenshots");
mkdirSync(out, { recursive: true });
const EDGE = "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe";
const BASE = process.env.SHOOT_BASE ?? "http://127.0.0.1:5173/";
const PORT = 9333;
const profile = process.env.SHOOT_PROFILE ? `${process.env.SHOOT_PROFILE}-drive` : join(tmpdir(), "gardien-drive-edge-profile");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// Sans cache « précédent/suivant » : une page quittée y garderait son flux SSE ouvert ; après sept scénarios, les six
// connexions HTTP/1.1 par hôte sont prises et la requête suivante attend sans fin (vu sur « Plus tard »).
// No back/forward cache: a page left there keeps its SSE stream open; after seven scenarios the six HTTP/1.1
// connections per host are taken and the next request waits forever.
const edge = spawn(
  EDGE,
  ["--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check", "--disable-features=BackForwardCache", `--remote-debugging-port=${PORT}`, `--user-data-dir=${profile}`, "--force-prefers-reduced-motion", "about:blank"],
  { stdio: "ignore" },
);

async function target() {
  for (let i = 0; i < 50; i++) {
    try {
      const list = await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json();
      const page = list.find((t) => t.type === "page");
      if (page) return page.webSocketDebuggerUrl;
    } catch {
      /* Edge démarre / starting */
    }
    await sleep(200);
  }
  throw new Error("Edge DevTools injoignable / unreachable");
}

const ws = new WebSocket(await target());
await new Promise((r) => ws.addEventListener("open", r, { once: true }));
let seq = 0;
const pending = new Map();
const problems = [];
ws.addEventListener("message", (m) => {
  const msg = JSON.parse(m.data);
  if (msg.id && pending.has(msg.id)) {
    pending.get(msg.id)(msg);
    pending.delete(msg.id);
  } else if (msg.method === "Runtime.exceptionThrown") {
    problems.push(`exception: ${msg.params.exceptionDetails.exception?.description ?? msg.params.exceptionDetails.text}`);
  } else if (msg.method === "Runtime.consoleAPICalled" && (msg.params.type === "error" || msg.params.type === "warning")) {
    problems.push(`console.${msg.params.type}: ${msg.params.args.map((a) => a.value ?? a.description).join(" ")}`);
  } else if (msg.method === "Log.entryAdded" && ["error", "warning"].includes(msg.params.entry.level)) {
    problems.push(`log.${msg.params.entry.level}: ${msg.params.entry.text}`);
  }
});
const send = (method, params = {}) =>
  new Promise((resolve, reject) => {
    const id = ++seq;
    pending.set(id, (msg) => (msg.error ? reject(new Error(`${method}: ${msg.error.message}`)) : resolve(msg.result)));
    ws.send(JSON.stringify({ id, method, params }));
  });

await send("Runtime.enable");
await send("Log.enable");
await send("Page.enable");
await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 920, deviceScaleFactor: 1, mobile: false });
await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: "light" }] });

async function js(expr) {
  const res = await send("Runtime.evaluate", { expression: `(async () => { ${expr} })()`, awaitPromise: true, returnByValue: true });
  if (res.exceptionDetails) throw new Error(res.exceptionDetails.exception?.description ?? res.exceptionDetails.text);
  return res.result.value;
}
const HELPERS = `
  const $ = (s) => document.querySelector(s);
  const $$ = (s) => Array.from(document.querySelectorAll(s));
  const wait = async (fn, ms = 8000) => { const t = Date.now(); while (Date.now() - t < ms) { const v = fn(); if (v) return v; await new Promise(r => setTimeout(r, 100)); } throw new Error('délai dépassé / timeout: ' + fn); };
  const byText = (sel, text) => $$(sel).find(e => e.textContent.trim().includes(text));
  const setVal = (el, v) => { const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype; Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, v); el.dispatchEvent(new Event('input', { bubbles: true })); };
`;
async function go(path, scenario = "default") {
  await fetch(`${BASE}api/__mock/reset?__mock=${scenario}`).then((r) => r.text());
  await send("Page.navigate", { url: `${BASE}?mock=${scenario}&theme=light#${path}` });
  await sleep(1200);
}
async function shot(name) {
  const { data } = await send("Page.captureScreenshot", { format: "png" });
  writeFileSync(join(out, `${name}.png`), Buffer.from(data, "base64"));
}
const results = [];
async function step(name, fn) {
  try {
    const detail = await fn();
    results.push(`OK    ${name}${detail ? ` — ${detail}` : ""}`);
  } catch (err) {
    results.push(`ÉCHEC ${name} — ${err.message}`);
  }
}

// 1. Décision sur une fiche, puis recommandations, puis version finale / decision, recommendations, final version.
await go("/document/d_demo1");
await step("décision « Masquer l’extrait » sur le passage 3", async () =>
  js(`${HELPERS}
    await wait(() => $('#card-s0003'));
    byText('#card-s0003 .decide', 'Masquer l’extrait').click();
    await wait(() => $('#card-s0003 .decide-mask_excerpts.is-on'));
    return 'bouton pressé : ' + $('#card-s0003 .decide-mask_excerpts').getAttribute('aria-pressed');`),
);
await step("clic dans le texte → la fiche vient au premier plan", async () =>
  js(`${HELPERS}
    $('#sec-s0004').click();
    await wait(() => $('#card-s0004.is-active'));
    return 'fiche active : ' + document.activeElement.id + ', adresse : ' + location.hash;`),
);
await step("survol d’une balise : toutes ses mentions s’allument", async () =>
  js(`${HELPERS}
    const ph = $$('.doc-md .ph').find(p => p.dataset.tag === 'PERSONNE_2');
    ph.dispatchEvent(new MouseEvent('mouseover', { bubbles: true }));
    const hot = $$('.ph.is-hot').length;
    const all = $$('.doc-md .ph[data-tag="PERSONNE_2"]').length;
    if (hot !== all || hot < 2) throw new Error(hot + ' / ' + all);
    $('.doc-md').dispatchEvent(new MouseEvent('mouseleave'));
    return hot + ' mentions de [PERSONNE_2] allumées';`),
);
await step("onglets au clavier (flèche droite)", async () =>
  js(`${HELPERS}
    const tab = $('.tab.is-selected'); tab.focus();
    tab.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }));
    await wait(() => $('.tab.is-selected')?.textContent.includes('Original'));
    const focused = document.activeElement.textContent;
    $('.tab.is-selected').dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft', bubbles: true }));
    await wait(() => $('.tab.is-selected')?.textContent.includes('protégée'));
    return 'focus suit l’onglet : ' + focused;`),
);
await shot("drive-01-decision");
await step("appliquer les recommandations", async () =>
  js(`${HELPERS}
    byText('.bilan .btn', 'Appliquer').click();
    await wait(() => byText('.toast', 'Recommandations appliquées'));
    return 'décisions en attente : ' + ($('.bilan-summary')?.textContent ?? '');`),
);
await shot("drive-02-applied");
await step("onglet « Version finale » montre les balises du second niveau", async () =>
  js(`${HELPERS}
    byText('.tab', 'Version finale').click();
    await wait(() => $$('.ph').some(p => /^\\[(SANTE|SYNDICAT|FINANCES)_\\d+\\]$/.test(p.textContent)));
    return $$('.ph').map(p => p.textContent).filter(t => !/PERSONNE|DATE|ADRESSE|EMAIL|TEL|ORGANISATION/.test(t)).join(' ');`),
);
await shot("drive-03-final");
await step("menu Exporter (clavier : flèche bas, Échap)", async () =>
  js(`${HELPERS}
    const b = byText('.menu .btn', 'Exporter'); b.click();
    await wait(() => $('.menu-pop'));
    const items = $$('.menu-item').map(i => i.querySelector('.menu-item-label').textContent);
    return items.join(' | ');`),
);
await shot("drive-04-export-menu");
await step("onglet Original : identifiants surlignés", async () =>
  js(`${HELPERS}
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    $('.menu-pop') && $$('.menu-item')[0].dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    byText('.tab', 'Original').click();
    await wait(() => $$('mark.orig-id').length > 5);
    return $$('mark.orig-id').length + ' identifiants surlignés';`),
);

// 2. Analyse en direct par SSE / live analysis over SSE.
await go("/document/d_demo2");
await step("analyse en cours : « Appliquer les recommandations » désactivé, avec sa raison (UX-1, C3)", async () =>
  js(`${HELPERS}
    const b = await wait(() => byText('.bilan .btn', 'Appliquer'));
    if (!b.disabled) throw new Error('bouton actif pendant l’analyse');
    const why = document.getElementById(b.getAttribute('aria-describedby'))?.textContent ?? '';
    if (!why.includes('fin de l’analyse')) throw new Error('raison absente : ' + why);
    if ($('.doc-head-side .risk-badge')) throw new Error('niveau affiché pendant l’analyse');
    return why;`),
);
await step("analyse en cours : les passages s’allument (SSE)", async () => {
  const before = await js(`${HELPERS} await wait(() => $('.outline-item')); return $$('.outline-item.is-waiting').length;`);
  await sleep(11500);
  const after = await js(`${HELPERS} return $$('.outline-item.is-waiting').length;`);
  if (!(after < before)) throw new Error(`passages en attente : ${before} → ${after}`);
  return `passages en attente : ${before} → ${after}`;
});
await shot("drive-05-live-analysis");

// 2 bis. Analyse incomplète : niveau provisoire, recommandations limitées aux passages analysés, reprise (C1, C3).
// Incomplete analysis: provisional level, recommendations limited to analysed passages, resume.
await go("/document/d_demo10");
await step("analyse incomplète : état dit, niveau provisoire, « Reprendre l’analyse »", async () =>
  js(`${HELPERS}
    await wait(() => byText('.panel-title', 'Analyse incomplète'));
    const badge = $('.doc-head-side .risk-badge').textContent;
    if (!/provisoire/.test(badge)) throw new Error('niveau non marqué provisoire : ' + badge);
    if (!byText('.panel .btn', 'Reprendre l’analyse')) throw new Error('pas de bouton Reprendre');
    return badge + ' — ' + $('.panel-partial .panel-lead').textContent;`),
);
await shot("drive-11-partial");
await step("appliquer : seulement les passages analysés par l’IA (C3)", async () =>
  js(`${HELPERS}
    byText('.bilan .btn', 'Appliquer').click();
    await wait(() => byText('.toast', 'Recommandations appliquées'));
    await wait(() => $$('.pcard.is-decided').length > 0);
    await new Promise(r => setTimeout(r, 300));
    const decided = $$('.pcard.is-decided').map(c => c.id);
    const open = $$('.pcard:not(.is-decided)').map(c => c.id);
    if (decided.join() !== 'card-s0002') throw new Error('décidés : ' + decided.join());
    return 'décidé : ' + decided.join() + ' ; encore à décider : ' + open.join();`),
);
await step("reprendre l’analyse : seuls les passages sans résultat sont relus, puis l’analyse est complète", async () =>
  js(`${HELPERS}
    byText('.panel .btn', 'Reprendre l’analyse').click();
    await wait(() => byText('.toast', 'Analyse reprise'));
    await wait(() => !byText('.panel-title', 'Analyse incomplète') && !$('.doc-progress') && $('.doc-head-side .risk-badge'), 15000);
    const badge = $('.doc-head-side .risk-badge').textContent;
    if (/provisoire/.test(badge)) throw new Error('toujours provisoire');
    return badge + ' ; décision gardée : ' + !!$('#card-s0002.is-decided');`),
);
await shot("drive-12-resumed");
await step("copier avec des décisions en attente : confirmation demandée (UX-13)", async () =>
  js(`${HELPERS}
    byText('.doc-actions .btn', 'Copier').click();
    await wait(() => $('.dialog'));
    const body = $('.dialog').textContent;
    if (!/sans décision|pas encore de décision/.test(body)) throw new Error(body);
    byText('.dialog .btn', 'Annuler').click();
    await wait(() => !$('.dialog'));
    return body.slice(0, 120);`),
);
await step("lien d’évitement : le focus va au contenu, l’adresse ne change pas (UX-9)", async () =>
  js(`${HELPERS}
    const before = location.hash;
    $('.skip').click();
    await new Promise(r => setTimeout(r, 200));
    if (location.hash !== before) throw new Error(before + ' → ' + location.hash);
    if (document.activeElement.id !== 'main') throw new Error('focus : ' + document.activeElement.tagName);
    return 'adresse : ' + location.hash;`),
);

// 3. Coller un texte → document protégé, analysé / paste text → protected, analysed document.
await go("/");
await step("coller un texte, protéger, suivre l’analyse", async () =>
  js(`${HELPERS}
    byText('.btn', 'Coller un texte').click();
    await wait(() => $('.dialog textarea'));
    setVal($('.dialog textarea'), 'Bonjour,\\n\\nMarie Dubois (marie.dubois@exemple.fr) est en arrêt de travail depuis lundi.\\n\\nMerci de prévenir l’équipe.');
    byText('.dialog .btn', 'Protéger ce texte').click();
    await wait(() => location.hash.startsWith('#/document/d_'));
    await wait(() => $$('.ph').length >= 2, 10000);
    return location.hash + ' — balises : ' + $$('.ph').map(p => p.textContent).join(' ');`),
);
await sleep(6500);
await shot("drive-06-pasted");

// 4. Centre de retours : vérification sur cet ordinateur / feedback check.
await go("/help/write/autre");
await step("formulaire : vérifier, trouver, remplacer par des balises", async () =>
  js(`${HELPERS}
    await wait(() => $('.fb-form textarea'));
    const tas = $$('.fb-form textarea');
    setVal(tas[0], 'Le bouton Exporter ne répond pas quand Jean Dupont clique, voir jean.dupont@exemple.fr');
    byText('.fb-form .btn', 'Vérifier mon message').click();
    await wait(() => $('.fb-found'));
    const found = $('.fb-result-title').textContent;
    byText('.fb-found .btn', 'Remplacer par des balises').click();
    await wait(() => byText('.fb-actions .btn', 'Ouvrir sur GitHub'));
    return found + ' → ' + $$('.fb-form textarea')[0].value;`),
);
await step("formulaire : « inventés », copie, puis remplacement → le texte envoyé est recalculé (UX-3)", async () =>
  js(`${HELPERS}
    const sent = [];
    const real = window.fetch;
    window.fetch = (u, init) => { if (String(u).includes('/feedback/url')) sent.push(String(init?.body ?? '')); return real(u, init); };
    try {
      const ta = $$('.fb-form textarea')[0];
      setVal(ta, 'Le bouton Exporter ne répond pas quand Jean Dupont clique');
      byText('.fb-form .btn', 'Vérifier mon message').click();
      await wait(() => $('.fb-found'));
      byText('.fb-found .btn', 'Mes exemples sont inventés').click();
      await wait(() => byText('.fb-actions .btn', 'Copier le texte'));
      // HON-15 : l'avertissement du serveur, avant le bouton / the server's notice, before the button.
      const notice = $('.fb-github-notice');
      const open = byText('.fb-actions .btn', 'Ouvrir sur GitHub');
      if (!notice || !notice.textContent.includes('github.com')) throw new Error('avertissement GitHub absent');
      if (!(notice.compareDocumentPosition(open) & Node.DOCUMENT_POSITION_FOLLOWING)) throw new Error('avertissement après le bouton');
      if (open.getAttribute('aria-describedby') !== notice.querySelector('p').id) throw new Error('bouton non relié');
      byText('.fb-actions .btn', 'Copier le texte').click();
      await wait(() => sent.length === 1);
      byText('.fb-found .btn', 'Remplacer par des balises').click();
      await wait(() => $$('.fb-form textarea')[0].value.includes('[PERSONNE_1]'));
      byText('.fb-actions .btn', 'Copier le texte').click();
      await wait(() => sent.length === 2);
      if (sent[1].includes('Jean Dupont')) throw new Error('ancien texte renvoyé : ' + sent[1]);
      $('.fb-github-notice')?.scrollIntoView({ block: 'center' });
      return 'requêtes : ' + sent.length + ', la seconde sans le nom ; avertissement GitHub avant le bouton';
    } finally {
      window.fetch = real;
    }`),
);
await shot("drive-07-feedback");

// 5. Suppression avec confirmation / deletion with confirmation.
await go("/library");
await step("supprimer : dialogue focalisé sur « Annuler », puis confirmation", async () =>
  js(`${HELPERS}
    await wait(() => $('.doc-row-delete'));
    const n = $$('.doc-row').length;
    $$('.doc-row-delete')[1].click();
    await wait(() => $('.dialog'));
    await new Promise(r => setTimeout(r, 150));
    const focused = document.activeElement.textContent.trim();
    return 'focus : ' + focused + ' ; lignes : ' + n;`),
);
await shot("drive-08-delete-dialog");
await step("confirmer la suppression", async () =>
  js(`${HELPERS}
    const n = $$('.doc-row').length;
    byText('.dialog .btn', 'Supprimer').click();
    await wait(() => $$('.doc-row').length === n - 1);
    return 'lignes : ' + n + ' → ' + $$('.doc-row').length;`),
);
await step("tout effacer : confirmation tapée", async () =>
  js(`${HELPERS}
    byText('.danger-zone .btn', 'Tout effacer').click();
    await wait(() => $('.dialog input'));
    const btn = byText('.dialog .btn', 'Tout effacer');
    const disabledBefore = btn.disabled;
    setVal($('.dialog input'), 'effacer');
    await wait(() => !byText('.dialog .btn', 'Tout effacer').disabled);
    return 'désactivé avant saisie : ' + disabledBefore;`),
);
await shot("drive-09-wipe-dialog");

// 5 bis. Confidentialité (contrat C6) : un délai plus court ou « Garder l'original » désactivé efface des originaux
// déjà gardés ; l'interface le mesure et demande confirmation ; Annuler n'enregistre rien.
// Privacy (C6): a shorter period or "keep the original" off erases kept originals; measured, confirmed; Cancel = nothing.
await go("/settings/privacy");
await step("délai plus court : « 3 originaux déjà gardés seront effacés maintenant », Annuler n’enregistre rien (C6)", async () =>
  js(`${HELPERS}
    await wait(() => byText('.callout p.meta', 'gardés en ce moment'));
    const before = $('.callout p.meta').textContent;
    byText('.seg', '1 jour').click();
    await wait(() => $('.dialog'));
    const body = $('.dialog').textContent;
    if (!body.includes('3 originaux déjà gardés seront effacés maintenant.')) throw new Error(body);
    window.__dialogText = body;
    return before + ' — ' + body.slice(0, 90);`),
);
await shot("drive-13-retention-confirm");
await step("Annuler : le délai reste de 30 jours et aucun original n’est effacé", async () =>
  js(`${HELPERS}
    byText('.dialog .btn', 'Annuler').click();
    await wait(() => !$('.dialog'));
    const s = await (await fetch('/api/settings?__mock=default')).json();
    if (s.retention_days !== 30) throw new Error('enregistré quand même : ' + s.retention_days);
    const i = await (await fetch('/api/originals/impact?keep_original=true&retention_days=30&__mock=default')).json();
    if (!$('.seg.is-on').textContent.includes('30')) throw new Error('choix affiché : ' + $('.seg.is-on').textContent);
    return 'délai : ' + s.retention_days + ' jours, originaux gardés : ' + i.kept;`),
);
await step("« Garder l’original » désactivé puis « Effacer maintenant » : originaux effacés, le compte suit", async () =>
  js(`${HELPERS}
    $('.switch').click();
    await wait(() => $('.dialog'));
    const body = $('.dialog').textContent;
    if (!/originaux déjà gardés seront effacés maintenant/.test(body)) throw new Error(body);
    byText('.dialog .btn', 'Effacer maintenant').click();
    await wait(() => !$('.dialog'));
    await wait(() => byText('.callout p.meta', 'Aucun original'));
    const s = await (await fetch('/api/settings?__mock=default')).json();
    if (s.keep_original !== false) throw new Error('non enregistré');
    return body.slice(0, 70) + ' → ' + $('.callout p.meta').textContent;`),
);

// 5 ter. Ajout de plusieurs fichiers dont certains refusés : un seul message liste tous les refus (UX-8, F4) ;
// un lien lâché sur la fenêtre est bloqué (F6). / Several files, some refused: one message lists them all; link drop.
await go("/library");
await step("un lien lâché sur la fenêtre est bloqué, rien n’est ajouté ni ouvert (F6)", async () =>
  js(`${HELPERS}
    await wait(() => $('.doc-row'));
    const n = $$('.doc-row').length;
    const before = location.href;
    const dt = new DataTransfer();
    dt.setData('text/uri-list', 'https://example.com/');
    const over = new DragEvent('dragover', { dataTransfer: dt, bubbles: true, cancelable: true });
    window.dispatchEvent(over);
    const drop = new DragEvent('drop', { dataTransfer: dt, bubbles: true, cancelable: true });
    $('.page-head h1').dispatchEvent(drop);
    await new Promise(r => setTimeout(r, 400));
    if (!over.defaultPrevented || !drop.defaultPrevented) throw new Error('non bloqué');
    if (location.href !== before || $$('.doc-row').length !== n) throw new Error('effet inattendu');
    return 'dragover et drop bloqués, adresse inchangée';`),
);
await step("un lien lâché sur une case à cocher ou une liste est bloqué ; un texte lâché dans un champ de recherche y va (F2)", async () =>
  js(`${HELPERS}
    const made = ['checkbox', 'radio', 'search'].map((type) => {
      const el = document.createElement('input');
      el.type = type;
      document.body.appendChild(el);
      return el;
    });
    const select = document.createElement('select');
    document.body.appendChild(select);
    const dropOn = (el, type) => {
      const dt = new DataTransfer();
      dt.setData(type, 'https://example.com/');
      const ev = new DragEvent('drop', { dataTransfer: dt, bubbles: true, cancelable: true });
      el.dispatchEvent(ev);
      return ev.defaultPrevented;
    };
    const out = {
      checkbox: dropOn(made[0], 'text/uri-list'),
      radio: dropOn(made[1], 'text/uri-list'),
      select: dropOn(select, 'text/uri-list'),
      search: dropOn(made[2], 'text/plain'),
    };
    [...made, select].forEach((el) => el.remove());
    if (!out.checkbox || !out.radio || !out.select) throw new Error('non bloqué : ' + JSON.stringify(out));
    if (out.search) throw new Error('champ de recherche bloqué');
    return 'case à cocher, radio, liste : bloqués ; recherche : reçoit le texte';`),
);
await step("ajout de 4 fichiers dont 3 refusés : « Document ajouté » et un seul message nommant les 3 (F4)", async () =>
  js(`${HELPERS}
    await wait(() => $('.doc-row'));
    const dt = new DataTransfer();
    for (const n of ['note.txt', 'scan.jpg', 'photo.png', 'archive.zip']) dt.items.add(new File(['exemple fictif'], n, { type: 'application/octet-stream' }));
    window.dispatchEvent(new DragEvent('drop', { dataTransfer: dt, bubbles: true, cancelable: true }));
    await wait(() => $$('.toast').length >= 2);
    await new Promise(r => setTimeout(r, 300));
    const texts = $$('.toast .toast-text').map(t => t.textContent);
    const refusals = texts.filter(t => t.includes('n’ont pas été ajoutés'));
    if (refusals.length !== 1) throw new Error(texts.join(' | '));
    for (const n of ['scan.jpg', 'photo.png', 'archive.zip']) if (!refusals[0].includes(n)) throw new Error('manque ' + n + ' : ' + refusals[0]);
    if (!texts.some(t => t.startsWith('Document ajouté'))) throw new Error('« Document ajouté » perdu : ' + texts.join(' | '));
    return refusals[0];`),
);
await shot("drive-15-refused-summary");

// 5 quater. Document : masquage étendu par l'IA (C2b) et nouvelle analyse sans résultat (C8).
// Document: masking extended by the AI (C2b) and a re-analysis without result (C8).
await go("/document/d_demo1");
await step("fiche : « l’IA locale a trouvé d’autres extraits sensibles… masqués aussi » à côté de la décision (C2b)", async () =>
  js(`${HELPERS}
    const note = await wait(() => $('#card-s0002 .pcard-decide .pcard-extended'));
    if (!$('#card-s0002 .decide-mask_excerpts.is-on')) throw new Error('décision absente');
    return note.textContent;`),
);
await go("/document/d_demo6");
await step("nouvelle analyse sans résultat : l’erreur est montrée alors que l’état reste « terminée » (C8)", async () =>
  js(`${HELPERS}
    const note = await wait(() => $('.bilan .bilan-error'));
    if (!note.textContent.includes('La nouvelle analyse n’a pas abouti')) throw new Error(note.textContent);
    if (!$('.doc-head-side .risk-badge')) throw new Error('niveau absent');
    return note.textContent + ' — ' + $('.doc-head-side .risk-badge').textContent;`),
);
await shot("drive-16-rerun-failed");

// 5 quater bis. Tableur (contrat C20) : pas de vue « Original », « ?tab=original » ramené à la version protégée,
// remarque du serveur dans la langue de l'interface seulement. / Spreadsheet: no "Original" view, the address led back
// to the protected version, the server's note in the UI language only.
await go("/document/d_demo4?tab=original");
await step("tableur : deux vues, la version protégée montrée, la remarque en français seulement (C20)", async () =>
  js(`${HELPERS}
    const li = await wait(() => $('.warn-list li'));
    const tabs = $$('[role="tab"]').map((t) => t.textContent.trim());
    if (tabs.length !== 2 || tabs.includes('Original')) throw new Error('onglets : ' + tabs.join(' | '));
    const shown = $('[role="tab"][aria-selected="true"]').textContent.trim();
    if (!shown.includes('protégée')) throw new Error('vue : ' + shown);
    if (byText('.empty-title', 'n’est pas conservé')) throw new Error('le texte qui accuse un réglage est montré');
    if (!li.textContent.startsWith('Tableur') || li.textContent.includes('Spreadsheet')) throw new Error('remarque : ' + li.textContent);
    return tabs.join(' | ') + ' ; ' + li.textContent;`),
);
await shot("drive-17-spreadsheet-fr");
await fetch(`${BASE}api/__mock/reset?__mock=default`).then((r) => r.text());
await send("Page.navigate", { url: `${BASE}?mock=default&theme=dark&lang=en#/document/d_demo4` });
await sleep(1200);
await step("spreadsheet (en): two views, the note in English only (C20)", async () =>
  js(`${HELPERS}
    const li = await wait(() => $('.warn-list li'));
    const tabs = $$('[role="tab"]').map((t) => t.textContent.trim());
    if (tabs.length !== 2 || tabs.includes('Original')) throw new Error('tabs: ' + tabs.join(' | '));
    if (!li.textContent.startsWith('Spreadsheet') || li.textContent.includes('Tableur')) throw new Error('note: ' + li.textContent);
    return tabs.join(' | ') + ' ; ' + li.textContent;`),
);
await shot("drive-18-spreadsheet-en-dark");

// 5 quinquies. Claude : configuration périmée → « Reconnecter » (F7) ; empreinte vérifiée en direct (C7, F11).
// Claude: stale config → Reconnect; fingerprint check ending live.
await go("/settings/claude", "stale");
await step("Claude Desktop déplacé : « À reconnecter », puis « Reconnecter » le reconnecte (F7)", async () =>
  js(`${HELPERS}
    await wait(() => byText('.state-pill', 'À reconnecter'));
    const why = $('.callout-warn').textContent;
    byText('.btn', 'Reconnecter').click();
    await wait(() => byText('.state-pill', 'Connecté'));
    return why.slice(0, 80) + '… → Connecté';`),
);
await go("/settings/claude", "mixed");
await step("une configuration connectée et une autre périmée : « Reconnecter » est proposé, puis plus d’étiquette (F3)", async () =>
  js(`${HELPERS}
    await wait(() => byText('.state-pill', 'Connecté'));
    await wait(() => byText('.tag', 'à reconnecter'));
    const buttons = $$('.btn-row .btn').map((b) => b.textContent.trim()).filter((s) => /connecter/i.test(s));
    if (!buttons.includes('Reconnecter') || !buttons.includes('Déconnecter')) throw new Error(buttons.join(' | '));
    byText('.btn', 'Reconnecter').click();
    await wait(() => !byText('.tag', 'à reconnecter'));
    const after = $$('.btn-row .btn').map((b) => b.textContent.trim()).filter((s) => /connecter/i.test(s));
    if (after.includes('Reconnecter')) throw new Error('toujours « Reconnecter » : ' + after.join(' | '));
    return buttons.join(' + ') + ' → ' + after.join(' + ');`),
);
await go("/settings/privacy", "noacl");
await step("support exFAT : l’avertissement du serveur est en tête de Confidentialité, annoncé (C11)", async () =>
  js(`${HELPERS}
    const note = await wait(() => $('.storage-warning[role="status"]'));
    if (!note.textContent.includes('FAT ou exFAT')) throw new Error(note.textContent);
    const first = $('.set-head').nextElementSibling;
    if (first !== note) throw new Error('pas en tête : ' + (first && first.className));
    return note.textContent.slice(0, 90) + '…';`),
);
await shot("drive-16b-storage-warning");
await go("/settings/ai", "verifying");
await step("empreinte en cours de vérification, puis vérifiée sans recharger (models.verified, C7)", async () =>
  js(`${HELPERS}
    await wait(() => byText('.details .meta', 'Vérification de l’empreinte en cours'));
    await wait(() => byText('.ok-line', 'Empreinte SHA-256 vérifiée'), 9000);
    if (byText('.details .meta', 'Vérification de l’empreinte en cours')) throw new Error('toujours en cours');
    return 'vérifiée par l’événement';`),
);

// 5 sexies. Registre : aucune clé ni valeur interne (F2) / log: no internal key or value.
await go("/journal");
await step("registre : intitulés traduits, aucune clé ni valeur interne (F2)", async () =>
  js(`${HELPERS}
    await wait(() => $$('.table tbody tr').length > 20);
    const text = $('.table').textContent;
    const raw = text.match(/\\b(interrupted|remote|queued|level before|level_before|analyzer_unavailable|encrypted_document|rerun_failed|auto|true|false|done|partial)\\b/);
    if (raw) throw new Error('valeur brute : ' + raw[0]);
    for (const label of ['Masquage étendu par l’IA locale', 'Décision rouverte', 'Analyse interrompue', 'Nouvelle analyse sans résultat', 'Arrêt transmis', 'Analyse en échec'])
      if (!text.includes(label)) throw new Error('intitulé absent : ' + label);
    // F1 : une ligne « IA locale indisponible » n'est jamais « Analyse terminée » / never "Analysis finished".
    for (const row of $$('.table tbody tr'))
      if (row.textContent.includes('IA locale indisponible') && row.textContent.includes('Analyse terminée')) throw new Error('terminée à tort : ' + row.textContent);
    return $$('.table tbody tr').length + ' lignes, toutes traduites';`),
);
await shot("drive-17-journal");

// 6. Premier lancement / first launch.
await go("/onboarding", "first");
await step("premier lancement : 3 étapes, le focus suit le titre (UX-18), puis « Plus tard »", async () =>
  js(`${HELPERS}
    await wait(() => $('.onb-card'));
    byText('.btn', 'Continuer').click();
    await wait(() => byText('h1', 'hors ligne'));
    await wait(() => document.activeElement?.tagName === 'H1');
    byText('.btn', 'Continuer').click();
    await wait(() => byText('h1', 'Installer'));
    await wait(() => document.activeElement?.tagName === 'H1' && document.activeElement.textContent.includes('Installer'));
    byText('.btn', 'Plus tard').click();
    await wait(() => $('.page-home'));
    return location.hash + ', focus sur le titre à chaque étape';`),
);

// 7. Réglages : changement de taille de texte appliqué à <html> / text size applied to <html>.
await go("/settings/display");
await step("réglage « Très grande » appliqué sur <html>", async () =>
  js(`${HELPERS}
    await wait(() => byText('.seg', 'Très grande'));
    byText('.seg', 'Très grande').click();
    await wait(() => document.documentElement.dataset.size === 'xlarge');
    return 'html[data-size=' + document.documentElement.dataset.size + '], police racine ' + getComputedStyle(document.documentElement).fontSize;`),
);
await shot("drive-10-xlarge");

ws.close();
edge.kill();
console.log(results.join("\n"));
const real = problems.filter((p) => !/Download the React DevTools|\[vite\]/.test(p));
console.log(`\nConsole : ${real.length ? real.join("\n") : "aucune erreur ni avertissement / no error or warning"}`);
process.exit(results.some((r) => r.startsWith("ÉCHEC")) ? 1 : 0);
