/* Mise en forme des nombres, tailles, dates et durées / formatting of numbers, sizes, dates and durations.
   Français : espace fine insécable comme séparateur de milliers (Intl fr-FR), virgule décimale. */

import type { Dict } from "../i18n/fr";

export type Lang = "fr" | "en";

const locale = (lang: Lang) => (lang === "fr" ? "fr-FR" : "en-GB");

/** Message bilingue du serveur ({fr, en}), code brut ou rien / bilingual server message, raw code or nothing. */
export function localized(msg: { fr?: string; en?: string; code?: string } | string | null | undefined, lang: Lang): string {
  if (!msg) return "";
  if (typeof msg === "string") return msg;
  return (lang === "fr" ? msg.fr : msg.en) ?? msg.fr ?? msg.en ?? msg.code ?? "";
}

export function formatNumber(n: number, lang: Lang, digits = 0): string {
  return new Intl.NumberFormat(locale(lang), { maximumFractionDigits: digits, minimumFractionDigits: digits }).format(n);
}

export function formatPercent(x: number, lang: Lang): string {
  // Fraction 0..1 → « 87 % » (U+202F avant % en français, comme Intl) / fraction to percent.
  return new Intl.NumberFormat(locale(lang), { style: "percent", maximumFractionDigits: 0 }).format(x);
}

/** 6 0 Go, 12,4 Mo… (unités décimales, comme l'Explorateur de fichiers les arrondit) / decimal units. */
export function formatBytes(n: number, t: Dict, lang: Lang): string {
  const nbsp = " ";
  if (!Number.isFinite(n) || n < 0) return "—";
  if (n < 1000) return `${formatNumber(n, lang)}${nbsp}${t.units.b}`;
  if (n < 1e6) return `${formatNumber(n / 1e3, lang, n < 1e4 ? 1 : 0)}${nbsp}${t.units.kb}`;
  if (n < 1e9) return `${formatNumber(n / 1e6, lang, n < 1e7 ? 1 : 0)}${nbsp}${t.units.mb}`;
  return `${formatNumber(n / 1e9, lang, 1)}${nbsp}${t.units.gb}`;
}

/** Mio → octets : le moteur compte sa mémoire en Mio (runtime.py, // 2**20) / MiB to bytes (the engine reports MiB). */
export function mibToBytes(mib: number): number {
  return mib * 2 ** 20;
}

function sameDay(a: Date, b: Date): boolean {
  return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
}

/** « aujourd'hui à 14:05 », « hier à 09:12 », « 3 novembre 2026 à 18:40 » / relative date with time. */
export function formatWhen(iso: string | null | undefined, t: Dict, lang: Lang, now = new Date()): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  const time = new Intl.DateTimeFormat(locale(lang), { hour: "2-digit", minute: "2-digit" }).format(d);
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  let day: string;
  if (sameDay(d, now)) day = t.time.today;
  else if (sameDay(d, yesterday)) day = t.time.yesterday;
  else
    day = new Intl.DateTimeFormat(locale(lang), {
      day: "numeric",
      month: "long",
      year: d.getFullYear() === now.getFullYear() ? undefined : "numeric",
    }).format(d);
  return `${day} ${t.time.at} ${time}`;
}

/** « 28 novembre 2026 » / long date without time. */
export function formatDay(iso: string | null | undefined, lang: Lang): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return new Intl.DateTimeFormat(locale(lang), { day: "numeric", month: "long", year: "numeric" }).format(d);
}

/** Date et heure compactes pour un tableau / compact date-time for a table: 28/11/2026 14:05. */
export function formatStamp(iso: string | null | undefined, lang: Lang): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return new Intl.DateTimeFormat(locale(lang), {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(d);
}

export function formatDuration(ms: number | null | undefined, t: Dict): string {
  if (ms === null || ms === undefined || !Number.isFinite(ms)) return "—";
  const s = Math.max(0, Math.round(ms / 1000));
  if (s < 60) return t.time.seconds(s);
  const m = Math.floor(s / 60);
  if (m < 60) return t.time.minutes(m, s % 60);
  return t.time.hours(Math.floor(m / 60), m % 60);
}

/** « RGPD art. 9 » → « RGPD, article 9 » ; en anglais « GDPR Art. 9 » / plain legal basis. */
export function legalPlain(legal: string, lang: Lang): string {
  if (lang === "fr") {
    return legal.replace(/^RGPD art\.\s*/i, "RGPD, article ").replace(/^RGPD considérant\s*/i, "RGPD, considérant ");
  }
  const map: [RegExp, string][] = [
    [/^RGPD art\.\s*/i, "GDPR Art. "],
    [/^RGPD considérant\s*/i, "GDPR Recital "],
    [/^CNIL\s*:\s*donnée hautement personnelle/i, "CNIL: highly personal data"],
    [/^CNIL\s*:\s*personne vulnérable/i, "CNIL: vulnerable person"],
    [/^CNIL\s*:\s*évaluation de la personne/i, "CNIL: assessment of a person"],
    [/^CNIL\s*:\s*vie privée/i, "CNIL: privacy"],
  ];
  for (const [re, rep] of map) if (re.test(legal)) return legal.replace(re, rep);
  return legal;
}

/** Court intitulé juridique pour une puce : « art. 9 », « CNIL » / short legal tag for a chip. */
export function legalShort(legal: string, lang: Lang): string {
  const art = /art\.\s*(\d+)/i.exec(legal);
  if (art) return lang === "fr" ? `RGPD art. ${art[1]}` : `GDPR Art. ${art[1]}`;
  const rec = /considérant\s*(\d+)/i.exec(legal);
  if (rec) return lang === "fr" ? `RGPD cons. ${rec[1]}` : `GDPR Rec. ${rec[1]}`;
  if (/^CNIL/i.test(legal)) return "CNIL";
  return legal;
}

/** Remarque du serveur dans la langue de l'interface (contrat C20) : un texte « fr / en » est coupé au premier « / »
 *  (convention de settings.describe_error, la même que report.warning_text) ; un texte sans « / », ou dont un côté
 *  est vide, est rendu entier. / A server warning in the UI language: "fr / en" is split at the first " / ", like
 *  report.warning_text; a warning without it, or with an empty side, is shown whole. En français, la même typographie
 *  que report.french_typography, pour que l'écran et le rapport exporté disent le même texte. / In French, the same
 *  typography as report.french_typography, so the screen and the exported report show the same text. */
export function warningText(warning: string, lang: Lang): string {
  const text = String(warning).trim();
  const at = text.indexOf(" / ");
  const fr = at < 0 ? "" : text.slice(0, at).trim();
  const en = at < 0 ? "" : text.slice(at + 3).trim();
  if (!fr || !en) return lang === "fr" ? frenchTypography(text) : text;
  return lang === "fr" ? frenchTypography(fr) : en;
}

const NNBSP = String.fromCodePoint(0x202f);
const OPEN_QUOTE = String.fromCodePoint(0xab); // « (écrit par son code : la règle ci-dessous le vise) / by its code

/** Espace fine insécable avant « : ; ! ? » et à l'intérieur des guillemets, comme report.french_typography (une
 *  espace simple seulement : un texte déjà espacé reste tel quel). / Narrow no-break space before ": ; ! ?" and inside
 *  French quotes, like report.french_typography (plain spaces only: an already-spaced text is unchanged). */
export function frenchTypography(text: string): string {
  return text.replace(/ ([:;!?»])/g, `${NNBSP}$1`).replaceAll(`${OPEN_QUOTE} `, OPEN_QUOTE + NNBSP);
}

/** « Besoin / Need » → « Besoin » (fr) ou « Need » (en) / picks one side of a bilingual upstream label. */
export function splitBilingual(label: string, lang: Lang): string {
  const parts = label.split(" / ");
  if (parts.length !== 2) return label;
  return (lang === "fr" ? parts[0] : parts[1]).trim();
}

export type KindKey = keyof Dict["kinds"];

/** Famille d'un type de document (extension ou type du convertisseur) / family of a document kind. */
export function kindKey(kind: string): KindKey {
  const k = kind.toLowerCase().replace(/^\./, "");
  if (k === "pdf") return "pdf";
  if (/^(docx|docm|dotx|dotm|doc|dot|word)$/.test(k)) return "word";
  if (/^(pptx|pptm|ppsx|potx|ppt|pps|pot|powerpoint)$/.test(k)) return "powerpoint";
  if (/^(xlsx|xlsm|xls|xlsb|excel|spreadsheet)$/.test(k)) return "excel";
  if (/^(odt|ott|fodt|odp|otp|fodp|odg|otg|ods|ots|opendocument)$/.test(k)) return "opendocument";
  if (k === "rtf") return "rtf";
  if (/^(html|htm|xhtml)$/.test(k)) return "html";
  if (/^(eml|msg|mht|mhtml|email)$/.test(k)) return "email";
  if (/^(md|markdown)$/.test(k)) return "markdown";
  if (/^(csv|tsv)$/.test(k)) return "csv";
  if (k === "paste") return "paste";
  return "text";
}
