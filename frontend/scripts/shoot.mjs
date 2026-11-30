// Captures d'écran de vérification visuelle (Edge sans fenêtre) sur l'API fictive (`npm run dev:mock` lancé).
// Visual-check screenshots (headless Edge) against the mock API (`npm run dev:mock` running).
// Usage : node scripts/shoot.mjs [ensemble|nom…]   ensembles : all, light, dark, sizes, doc, focus
// Sortie : screenshots/<nom>.png (dossier ignoré par git).

import { execFileSync } from "node:child_process";
import { mkdirSync, existsSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = dirname(dirname(fileURLToPath(import.meta.url)));
const out = join(root, "screenshots");
mkdirSync(out, { recursive: true });
const EDGE = "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe";
const BASE = process.env.SHOOT_BASE ?? "http://127.0.0.1:5173/";
// Profil Edge jetable, hors du projet (sinon l'observateur de Vite s'y perd) / throwaway Edge profile, outside the project.
const profile = process.env.SHOOT_PROFILE ?? join(tmpdir(), "gardien-shoot-edge-profile");

/** [nom, adresse (requête ? et route #), largeur, hauteur] / [name, address, width, height] */
const SCREENS = [
  ["home", "?mock=default#/", 1440, 920],
  ["home-first", "?mock=empty#/", 1440, 920],
  // Page entière : « Comment ça marche » et ses trois étapes sont en bas / full page: the three steps are at the bottom.
  ["home-full", "?mock=default#/", 1440, 1400],
  ["home-full-en", "?mock=default&lang=en#/", 1440, 1400],
  ["document", "?mock=default#/document/d_demo1?section=s0003", 1440, 920],
  ["document-original", "?mock=default#/document/d_demo1?tab=original", 1440, 920],
  ["document-final", "?mock=default#/document/d_demo1?tab=final", 1440, 920],
  ["document-analyzing", "?mock=default#/document/d_demo2", 1440, 920],
  ["document-partial", "?mock=default#/document/d_demo10", 1440, 920],
  // Contrat C2b : masquage étendu par l'IA ; contrat C8 : nouvelle analyse sans résultat / C2b and C8 states.
  ["document-extended", "?mock=default#/document/d_demo1?section=s0002", 1440, 920],
  ["document-rerun-failed", "?mock=default#/document/d_demo6", 1440, 920],
  ["document-en", "?mock=default&lang=en#/document/d_demo1?section=s0004", 1440, 920],
  ["document-ready", "?mock=default#/document/d_demo3", 1440, 920],
  ["document-nomodel", "?mock=nomodel#/document/d_demo3", 1440, 920],
  ["document-converting", "?mock=default#/document/d_demo7", 1440, 920],
  ["document-error", "?mock=default#/document/d_demo5", 1440, 920],
  ["document-none", "?mock=default#/document/d_demo4", 1440, 920],
  // Contrat C15 : tableur, remarque de lecture du serveur en bas du bilan / spreadsheet, the server's reading note.
  ["document-sheet-full", "?mock=default#/document/d_demo4", 1440, 1500],
  // Contrat C20 : pas d'onglet « Original » ; la remarque dans la langue de l'interface / no "Original" tab; UI language.
  ["document-sheet-full-en", "?mock=default&lang=en#/document/d_demo4", 1440, 1500],
  ["library", "?mock=default#/library", 1440, 920],
  ["library-empty", "?mock=empty#/library", 1440, 920],
  ["journal", "?mock=default#/journal", 1440, 920],
  // Page entière : toutes les formes de lignes du serveur (F2) / full page: every row shape the backend writes.
  ["journal-full", "?mock=default#/journal", 1440, 6200],
  ["settings-protection", "?mock=default#/settings/protection", 1440, 920],
  ["settings-ai", "?mock=default#/settings/ai", 1440, 920],
  ["settings-ai-download", "?mock=download#/settings/ai", 1440, 920],
  ["settings-ai-nomeasure", "?mock=empty#/settings/ai", 1440, 920],
  // Page entière : la mesure de qualité (HON-8) est en bas / full page: the quality measurement is at the bottom.
  ["settings-ai-full", "?mock=default#/settings/ai", 1440, 2000],
  ["settings-claude-full", "?mock=default#/settings/claude", 1440, 1300],
  ["settings-privacy", "?mock=default#/settings/privacy", 1440, 920],
  // Contrat C11 : support sans droits d'accès (exFAT, mode portable), avertissement du serveur en tête.
  // Contract C11: drive without access rights (exFAT, portable mode), the server's warning on top.
  ["settings-privacy-noacl", "?mock=noacl#/settings/privacy", 1440, 920],
  ["settings-privacy-noacl-en", "?mock=noacl&lang=en#/settings/privacy", 1440, 920],
  // Contrat C6 : confirmation avant d'effacer des originaux déjà gardés (délai d'un jour choisi).
  // Contract C6: confirmation before erasing originals already kept (one-day period picked).
  ["settings-privacy-confirm", "?mock=default&click=.segmented .seg:first-child#/settings/privacy", 1440, 920],
  ["settings-display", "?mock=default#/settings/display", 1440, 920],
  ["settings-claude", "?mock=default#/settings/claude", 1440, 920],
  ["settings-claude-stale", "?mock=stale#/settings/claude", 1440, 920],
  // Une configuration connectée, une autre périmée : « Reconnecter » est proposé / one connected, one stale.
  ["settings-claude-mixed", "?mock=mixed#/settings/claude", 1440, 920],
  ["settings-ai-verifying", "?mock=verifying#/settings/ai", 1440, 920],
  // Contrat C16 : « J'ai déjà le fichier… » dans un navigateur, consigne avec le dossier des modèles du serveur.
  // Contract C16: "I already have the file…" in a browser, hint with the server's models folder.
  ["settings-ai-havefile", "?mock=nomodel&click=.dl-box .btn-row .btn-secondary#/settings/ai", 1440, 1100],
  ["settings-ai-havefile-en", "?mock=nomodel&lang=en&click=.dl-box .btn-row .btn-secondary#/settings/ai", 1440, 1100],
  ["settings-about", "?mock=default#/settings/about", 1440, 920],
  ["help", "?mock=default#/help", 1440, 920],
  ["feedback", "?mock=default#/help/write/detection", 1440, 920],
  ["onboarding-1", "?mock=first#/onboarding", 1440, 920],
  ["onboarding-2", "?mock=first#/onboarding?step=2", 1440, 920],
  ["onboarding-3", "?mock=first#/onboarding?step=3", 1440, 920],
];

function variants(set) {
  const list = [];
  const add = (name, addr, w, h, extra = "") => {
    const [q, hash] = addr.split("#");
    const query = `${q}&shot=1${extra ? `&${extra}` : ""}`;
    list.push({ name, url: `${BASE}${query}#${hash ?? "/"}`, w, h });
  };
  if (set === "light" || set === "all") for (const [n, a, w, h] of SCREENS) add(`${n}-light`, a, w, h, "theme=light");
  if (set === "dark" || set === "all") for (const [n, a, w, h] of SCREENS) add(`${n}-dark`, a, w, h, "theme=dark");
  if (set === "sizes" || set === "all") {
    for (const n of ["home", "document", "library", "settings-ai", "feedback"]) {
      const [, a] = SCREENS.find((s) => s[0] === n);
      add(`${n}-xlarge-1440`, a, 1440, 920, "theme=light&size=xlarge");
      add(`${n}-1280`, a, 1280, 800, "theme=light");
      add(`${n}-xlarge-1280`, a, 1280, 800, "theme=dark&size=xlarge");
      add(`${n}-1920`, a, 1920, 1080, "theme=light");
    }
  }
  if (set === "doc") {
    for (const [n, a, w, h] of SCREENS.filter((s) => s[0].startsWith("document"))) add(`${n}-light`, a, w, h, "theme=light");
  }
  if (set === "focus" || set === "all") {
    add("focus-home", "?mock=default#/", 1440, 920, "theme=light&focus=.dropzone .btn-primary");
    add("focus-doc-card", "?mock=default#/document/d_demo1?section=s0003", 1440, 920, "theme=light&focus=%23card-s0003 .decide-mask_excerpts");
    add("focus-dark-nav", "?mock=default#/library", 1440, 920, "theme=dark&focus=.nav-item.is-current");
    // UX-17 : anneau de focus de l'option choisie d'un choix segmenté, en sombre / focus ring on the selected option.
    add("focus-dark-seg", "?mock=default#/library", 1440, 920, "theme=dark&focus=.segmented .seg.is-on");
  }
  return list;
}

const args = process.argv.slice(2);
const sets = ["all", "light", "dark", "sizes", "doc", "focus"];
let shots = [];
for (const a of args.length ? args : ["light"]) {
  if (sets.includes(a)) shots.push(...variants(a));
  else shots.push(...variants("all").filter((s) => s.name === a || s.name.startsWith(`${a}-`)));
}

async function reset(url) {
  const scenario = new URL(url).searchParams.get("mock") ?? "default";
  // Quelques essais : une connexion réutilisée peut avoir été fermée par le serveur / a reused socket may be closed.
  for (let attempt = 0; attempt < 4; attempt++) {
    try {
      const res = await fetch(`${BASE}api/__mock/reset?__mock=${encodeURIComponent(scenario)}`);
      await res.text();
      return;
    } catch {
      await new Promise((r) => setTimeout(r, 400));
    }
  }
  console.error("API fictive injoignable : lancez « npm run dev:mock » / mock API unreachable");
  process.exit(2);
}

if (!existsSync(EDGE)) {
  console.error(`Edge introuvable : ${EDGE}`);
  process.exit(2);
}
for (const s of shots) {
  await reset(s.url);
  const file = join(out, `${s.name}.png`);
  execFileSync(
    EDGE,
    [
      "--headless=new",
      "--disable-gpu",
      "--hide-scrollbars",
      "--no-first-run",
      "--no-default-browser-check",
      "--force-device-scale-factor=1",
      "--force-prefers-reduced-motion",
      `--user-data-dir=${profile}`,
      `--window-size=${s.w},${s.h}`,
      "--virtual-time-budget=5000",
      `--screenshot=${file}`,
      s.url,
    ],
    { stdio: "ignore", timeout: 45_000 },
  );
  console.log(`${s.name}  ${s.w}x${s.h}  ${file}`);
}
