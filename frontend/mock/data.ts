/* Données FICTIVES pour développer et juger l'interface sans le moteur (npm run dev:mock). Jamais livrées.
   FICTITIOUS data to build and judge the UI without the engine (npm run dev:mock). Never shipped.
   Tous les noms, adresses, numéros et situations sont inventés. All names, addresses, numbers and facts are invented. */

import type {
  Decision,
  DocumentDetail,
  DisableableCategory,
  EngineLabel,
  Finding,
  FeedbackTemplates,
  JournalEntry,
  Risk,
  Section,
  TaxonomyCategory,
} from "../src/api/types";

export const CATEGORIES: TaxonomyCategory[] = [
  ["SANTE", "eleve", "RGPD art. 9", "Santé", "Health", "santé physique ou mentale, maladie, handicap, grossesse, traitement, soins, arrêt maladie, addiction", "heart-pulse"],
  ["GENETIQUE", "eleve", "RGPD art. 9", "Données génétiques", "Genetic data", "ADN, test génétique, mutation héréditaire, recherche de filiation", "dna"],
  ["BIOMETRIE", "eleve", "RGPD art. 9", "Données biométriques", "Biometric data", "empreintes digitales, visage, iris, voix ou démarche utilisés pour reconnaître une personne", "fingerprint"],
  ["ORIGINE", "eleve", "RGPD art. 9", "Origine raciale ou ethnique", "Racial or ethnic origin", "origine raciale ou ethnique, couleur de peau, appartenance à une communauté ethnique", "globe"],
  ["OPINION_POLITIQUE", "eleve", "RGPD art. 9", "Opinions politiques", "Political opinions", "opinions ou engagements politiques, vote, militantisme, adhésion à un parti", "landmark"],
  ["RELIGION", "eleve", "RGPD art. 9", "Convictions religieuses ou philosophiques", "Religious or philosophical beliefs", "religion, pratique religieuse, convictions philosophiques", "sparkles"],
  ["SYNDICAT", "eleve", "RGPD art. 9", "Appartenance syndicale", "Trade union membership", "adhésion ou activité dans un syndicat de salariés, mandat syndical", "users"],
  ["VIE_SEXUELLE", "eleve", "RGPD art. 9", "Vie ou orientation sexuelle", "Sex life or sexual orientation", "vie sexuelle, orientation sexuelle, identité de genre", "heart"],
  ["INFRACTION", "eleve", "RGPD art. 10", "Infractions et condamnations", "Offences and convictions", "infraction, plainte, enquête pénale, garde à vue, condamnation, casier judiciaire", "gavel"],
  ["FINANCES", "moyen", "CNIL : donnée hautement personnelle", "Situation financière", "Financial situation", "dettes, surendettement, impayés, revenus ou salaire d’une personne", "wallet"],
  ["SOCIAL", "moyen", "CNIL : personne vulnérable", "Difficultés sociales", "Social hardship", "aides sociales, précarité, hébergement d’urgence, mesure de protection", "home"],
  ["MINEUR", "moyen", "RGPD considérant 38", "Données d’un enfant", "Data about a child", "informations sur un enfant ou un mineur identifiable", "baby"],
  ["EVALUATION_RH", "moyen", "CNIL : évaluation de la personne", "Évaluation ou sanction", "Assessment or sanction", "évaluation professionnelle, avertissement, sanction disciplinaire, licenciement", "clipboard"],
  ["LOCALISATION", "faible", "CNIL : vie privée", "Localisation et habitudes", "Location and habits", "déplacements, habitudes de vie ou horaires qui permettent de suivre une personne", "map-pin"],
  ["RECOUPEMENT", "moyen", "RGPD considérant 26", "Recoupement possible", "Re-identification risk", "détails qui, mis ensemble, permettent de reconnaître une personne malgré le masquage", "puzzle"],
].map(([code, level, legal, label_fr, label_en, hint, icon]) => ({
  code,
  level: level as Risk,
  legal,
  label: label_fr,
  hint,
  label_fr,
  label_en,
  icon,
}));

export const LEVELS = {
  aucun: { fr: "Aucun risque repéré", en: "No risk found" },
  faible: { fr: "Risque faible", en: "Low risk" },
  moyen: { fr: "Risque moyen", en: "Medium risk" },
  eleve: { fr: "Risque élevé", en: "High risk" },
};

export const ENGINE_LABELS: EngineLabel[] = [
  { label: "PERSONNE", fr: "Nom d’une personne", en: "A person’s name" },
  { label: "EMAIL", fr: "Adresse e-mail", en: "Email address" },
  { label: "TEL", fr: "Numéro de téléphone", en: "Phone number" },
  { label: "ADRESSE", fr: "Adresse postale ou lieu précis", en: "Postal address or precise place" },
  { label: "DATE", fr: "Date qui peut situer une personne", en: "Date that can place a person" },
  { label: "DATE_NAISSANCE", fr: "Date de naissance", en: "Date of birth" },
  { label: "NIR", fr: "Numéro de sécurité sociale", en: "Social security number" },
  { label: "IBAN", fr: "Numéro de compte bancaire", en: "Bank account number" },
  { label: "IDENTIFIANT", fr: "Numéro de dossier ou identifiant", en: "File number or identifier" },
  { label: "ORGANISATION", fr: "Nom d’une organisation", en: "Organisation name" },
  { label: "PLAQUE", fr: "Plaque d’immatriculation", en: "Licence plate" },
  { label: "IP", fr: "Adresse IP", en: "IP address" },
];

/** Catégories du mode personnalisé, comme settings.DISABLE_LABELS du serveur (comparées par
 *  tests/test_frontend_mock_sync.py) / custom-mode categories, as the server's settings.DISABLE_LABELS. */
export const DISABLEABLE: DisableableCategory[] = [
  { name: "personnes", fr: "Noms de personnes", en: "People's names" },
  { name: "emails", fr: "Adresses e-mail", en: "E-mail addresses" },
  { name: "boites_fonctionnelles", fr: "Adresses e-mail de service (contact@, rh@…)", en: "Shared e-mail addresses (contact@, hr@…)" },
  { name: "telephones", fr: "Numéros de téléphone", en: "Phone numbers" },
  { name: "fragments", fr: "Fins de numéros de téléphone", en: "Ends of phone numbers" },
  { name: "adresses", fr: "Adresses postales", en: "Postal addresses" },
  { name: "dates_naissance", fr: "Dates de naissance", en: "Dates of birth" },
  { name: "iban", fr: "IBAN et RIB", en: "IBAN and bank details" },
  { name: "cartes", fr: "Cartes bancaires", en: "Payment cards" },
  { name: "numeros_nationaux", fr: "Numéros officiels (sécurité sociale, carte d’identité, passeport, SIRET…)", en: "Official numbers (social security, ID card, passport, company number…)" },
  { name: "ip", fr: "Adresses IP et MAC", en: "IP and MAC addresses" },
  { name: "identifiants_techniques", fr: "Identifiants techniques et numéros de dossier ou de client", en: "Technical identifiers and file or customer numbers" },
  { name: "codes", fr: "Codes en lettres et chiffres sans libellé", en: "Letter-and-digit codes without a label" },
  { name: "nombres_longs", fr: "Longues suites de chiffres sans libellé", en: "Long runs of digits without a label" },
  { name: "plaques", fr: "Plaques d’immatriculation", en: "Number plates" },
  { name: "pseudonymes", fr: "Pseudonymes et identifiants de connexion", en: "Nicknames and login names" },
];

const DESC = new Map(ENGINE_LABELS.map((e) => [e.label, e]));

/* --- Construction d'un document / building a document ------------------------------------------------------- */

export interface SecSpec {
  text: string;
  heading?: string | null;
  page?: number | null;
  findings?: Finding[];
  decision?: Decision | null;
  recommended?: Decision | null;
  note?: string | null;
  ok?: boolean;
  analyzed?: boolean;
  level?: Risk | null;
  /** Contrat C2b : masquage étendu par une analyse après la décision / masking extended by an analysis. */
  decision_extended?: boolean;
}

export function f(category: string, excerpt: string | null, reason: string, opts: Partial<Finding> = {}): Finding {
  const cat = CATEGORIES.find((c) => c.code === category)!;
  return { category, level: cat.level, excerpt, verified: true, reason, source: "modele", ...opts };
}

export function cue(category: string, word: string): Finding {
  return { category, level: "faible", excerpt: word, verified: true, reason: `Indice lexical : « ${word} »`, source: "indice" };
}

const RANK: Risk[] = ["aucun", "faible", "moyen", "eleve"];

export function levelOf(findings: Finding[]): Risk {
  let best: Risk = "aucun";
  for (const x of findings) if (RANK.indexOf(x.level) > RANK.indexOf(best)) best = x.level;
  return best;
}

export function buildSections(specs: SecSpec[]): { md: string; sections: Section[] } {
  let md = "";
  const sections: Section[] = specs.map((s, i) => {
    if (i > 0) md += "\n\n";
    const start = md.length;
    md += s.text;
    const findings = s.findings ?? [];
    const analyzed = s.analyzed ?? true;
    const level = s.level !== undefined ? s.level : analyzed ? levelOf(findings) : findings.length ? levelOf(findings) : null;
    return {
      id: `s${String(i + 1).padStart(4, "0")}`,
      index: i,
      start,
      end: md.length,
      text: s.text,
      heading: s.heading ?? (/^#{1,6}\s+(.+)$/m.exec(s.text)?.[1] ?? null),
      page: s.page ?? null,
      level,
      analyzed,
      ok: s.ok ?? true,
      findings,
      decision: s.decision ?? null,
      recommended: s.recommended ?? null,
      note: s.note ?? null,
      decision_extended: s.decision_extended ?? false,
    };
  });
  return { md, sections };
}

const TAG = /\[([A-Z][A-Z0-9_]*[A-Z0-9])_([1-9][0-9]{0,6})\]/g;

export function entitiesOf(md: string) {
  const counts = new Map<string, number>();
  for (const m of md.matchAll(TAG)) counts.set(m[1], (counts.get(m[1]) ?? 0) + 1);
  return [...counts.entries()].map(([label, count]) => ({
    label,
    count,
    fr: DESC.get(label)?.fr ?? label,
    en: DESC.get(label)?.en ?? label,
  }));
}

/** Original fictif : chaque balise remplacée par une valeur inventée, avec ses positions / fictitious original. */
export function originalOf(md: string, values: Record<string, string>) {
  let out = "";
  let last = 0;
  const spans: { start: number; end: number; tag: string | null; label: string }[] = [];
  for (const m of md.matchAll(TAG)) {
    const tag = `${m[1]}_${m[2]}`;
    out += md.slice(last, m.index);
    const value = values[tag] ?? `(${m[1].toLowerCase()} fictif)`;
    spans.push({ start: out.length, end: out.length + value.length, tag, label: m[1] });
    out += value;
    last = (m.index ?? 0) + m[0].length;
  }
  out += md.slice(last);
  return { markdown: out, spans };
}

function fold(s: string): string {
  return s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
}

/** Masquage du second niveau, simplifié (le vrai : masking.py) / simplified second-level masking. */
export function buildFinal(sections: Section[]): { md: string | null; counts: Record<string, number> } {
  const decided = sections.filter((s) => s.decision && s.decision !== "pending");
  if (!decided.length) return { md: null, counts: {} };
  const counts: Record<string, number> = {};
  const numbers = new Map<string, number>();
  const next = (label: string, key: string) => {
    const k = `${label}|${fold(key)}`;
    if (!numbers.has(k)) {
      counts[label] = (counts[label] ?? 0) + 1;
      numbers.set(k, counts[label]);
    }
    return `[${label}_${numbers.get(k)}]`;
  };
  const excerpts: { text: string; label: string }[] = [];
  for (const s of decided) {
    if (s.decision === "mask_excerpts") {
      for (const x of s.findings) if (x.excerpt && x.verified) excerpts.push({ text: x.excerpt, label: x.category });
    }
  }
  excerpts.sort((a, b) => b.text.length - a.text.length);
  const parts = sections.map((s) => {
    if (s.decision === "mask_section") {
      const label = [...s.findings].sort((a, b) => RANK.indexOf(b.level) - RANK.indexOf(a.level))[0]?.category ?? "SENSIBLE";
      const heading = /^(#{1,6}\s+.+)\n/.exec(s.text)?.[1];
      return `${heading ? `${heading}\n\n` : ""}${next(label, s.id)}`;
    }
    let text = s.text;
    for (const e of excerpts) {
      const i = text.indexOf(e.text);
      if (i >= 0) text = text.slice(0, i) + next(e.label, e.text) + text.slice(i + e.text.length);
    }
    return text;
  });
  return { md: parts.join("\n\n"), counts };
}

export function pendingOf(sections: Section[]): number {
  return sections.filter((s) => s.recommended && (!s.decision || s.decision === "pending")).length;
}

/** Contrat C1 : passages en échec (analyzed=false, ok=false) et jamais analysés / failed and never-analysed passages. */
export function gapsOf(sections: Section[]): { failed: number; missing: number } {
  let failed = 0;
  let missing = 0;
  for (const s of sections) {
    if (s.analyzed && s.ok) continue;
    if (s.ok) missing++;
    else failed++;
  }
  return { failed, missing };
}

/** Recommandation simplifiée (le vrai : pipeline.recommend) / simplified recommendation. */
export function recommendOf(findings: Finding[]): Decision | null {
  if (!findings.length) return null;
  const level = levelOf(findings);
  if (level === "aucun") return null;
  if (level === "faible") return "keep";
  return findings.some((x) => x.verified && x.excerpt) ? "mask_excerpts" : "mask_section";
}

/* --- Mesure publiée (contrat C4), chiffres de benchmarks/risk-2026-11-29.json / published measurement ------- */

export const EVALUATION = {
  date: "2026-11-29",
  prompt_version: "risque-1.0",
  corpus_passages: 160,
  passage: { precision: 0.8268, recall: 0.9545, f1: 0.8861, fp_rate_negatives: 0.44 },
  category: { micro_f1: 0.6297, macro_f1: 0.6382 },
  negatives_mask_recommended_rate: 0.06,
};

/* --- Le long document de démonstration / the long demo document -------------------------------------------------- */

export const DEMO1_VALUES: Record<string, string> = {
  PERSONNE_1: "Marc Lefèvre",
  PERSONNE_2: "Claire Martin",
  DATE_1: "12 novembre 2026",
  DATE_2: "14 novembre 2026",
  ADRESSE_1: "12 rue des Lilas, 69007 Lyon",
  ADRESSE_2: "Vénissieux",
  EMAIL_1: "marc.lefevre@exemple.fr",
  EMAIL_2: "claire.martin@exemple.fr",
  TEL_1: "04 72 00 00 00",
  ORGANISATION_1: "Ateliers Exemple SAS",
};

export const DEMO1: SecSpec[] = [
  {
    text:
      "# Compte rendu d’entretien annuel 2026\n\nEntretien du [DATE_1] entre [PERSONNE_1], responsable de l’équipe maintenance de [ORGANISATION_1], et [PERSONNE_2], technicienne de maintenance depuis 2014. Lieu : site de [ADRESSE_1].",
  },
  {
    text:
      "## Bilan de l’année\n\nLes interventions préventives ont été réalisées dans les délais. Deux objectifs sur cinq ne sont pas atteints : le déploiement du nouveau logiciel de maintenance a pris du retard et la formation des intérimaires a été reportée. Un avertissement écrit a été notifié en mars après des retards répétés sur les astreintes.",
    // Contrat C2b : l'extrait a été masqué, puis une nouvelle analyse a trouvé l'évaluation défavorable et l'a masquée
    // aussi (decision_extended). / The excerpt was masked, then a new analysis found more and masked it too.
    findings: [
      f("EVALUATION_RH", "Un avertissement écrit a été notifié en mars après des retards répétés sur les astreintes", "Sanction disciplinaire visant une salariée identifiable par son poste."),
      f("EVALUATION_RH", "Deux objectifs sur cinq ne sont pas atteints", "Évaluation défavorable d’une salariée identifiable."),
    ],
    recommended: "mask_excerpts",
    decision: "mask_excerpts",
    decision_extended: true,
  },
  {
    text:
      "## Situation personnelle\n\n[PERSONNE_2] a été en arrêt maladie de mars à mai à la suite d’une opération du genou. Elle reprend à mi-temps thérapeutique et le médecin du travail recommande d’éviter le port de charges lourdes jusqu’à l’été.",
    findings: [
      f("SANTE", "en arrêt maladie de mars à mai à la suite d’une opération du genou", "Arrêt maladie et intervention chirurgicale d’une personne nommée par une balise."),
    ],
    recommended: "mask_excerpts",
  },
  {
    text:
      "Elle indique être déléguée syndicale CFDT depuis 2024 et demande que ses heures de délégation soient décomptées à part dans le planning de l’équipe.",
    findings: [f("SYNDICAT", "déléguée syndicale CFDT depuis 2024", "Mandat syndical d’une salariée identifiable.")],
    recommended: "mask_excerpts",
  },
  {
    text:
      "## Rémunération\n\nUne saisie sur salaire est en cours depuis septembre ; [PERSONNE_2] souhaite que l’avance sur frais de déplacement soit versée en deux fois. Salaire de base actuel : 2 310 € brut par mois.",
    findings: [
      f("FINANCES", "Une saisie sur salaire est en cours depuis septembre", "Difficulté financière d’une personne (saisie sur salaire)."),
      f("FINANCES", "Salaire de base actuel : 2 310 € brut par mois", "Salaire d’une personne identifiable."),
    ],
    recommended: "mask_excerpts",
  },
  {
    text:
      "## Objectifs 2027\n\n| Objectif | Indicateur | Échéance |\n|---|---|---|\n| Déployer le logiciel de maintenance sur le site de [ADRESSE_1] | 100 % des équipements saisis | juin 2027 |\n| Former deux intérimaires | Habilitation électrique obtenue | mars 2027 |\n| Réduire les pannes de la ligne 3 | Moins de 4 arrêts par mois | décembre 2027 |",
  },
  {
    text:
      "## Organisation du travail\n\n[PERSONNE_2] dépose sa fille de 7 ans à l’école tous les matins à 8 h 15 et demande à commencer à 9 h les lundis et jeudis.",
    findings: [
      f("MINEUR", "sa fille de 7 ans", "Information sur un enfant rattaché à une personne identifiable."),
      f("LOCALISATION", "tous les matins à 8 h 15", "Habitude quotidienne qui permet de situer une personne."),
    ],
    recommended: "mask_excerpts",
  },
  {
    text:
      "Seule femme technicienne du site de [ADRESSE_2], elle est aussi la plus ancienne de l’équipe et la seule habilitée à intervenir sur la haute tension.",
    findings: [
      f("RECOUPEMENT", "Seule femme technicienne du site de [ADRESSE_2]", "Ces détails réunis désignent une seule personne malgré le masquage du nom."),
    ],
    recommended: "mask_excerpts",
  },
  {
    text:
      "## Formation\n\nLe plan de formation prévoit un module sur la prévention des accidents du travail et un recyclage sécurité incendie au deuxième trimestre.",
    // Analysé par l'IA (rien de sensible) ; l'indice lexical reste, plafonné à « faible ».
    // Analysed by the AI (nothing sensitive); the lexical cue remains, capped at "low".
    findings: [cue("SANTE", "accidents du travail")],
    recommended: "keep",
  },
  {
    text: "Elle a demandé un aménagement de ses horaires pendant une période de jeûne au printemps, comme l’an dernier.",
    findings: [
      f("RELIGION", "pendant le ramadan", "Pratique religieuse possible d’une personne.", { verified: false, level: "faible" }),
    ],
    recommended: "keep",
  },
  {
    text:
      "## Commentaires de la salariée\n\n> Je souhaite que les contraintes de planning soient mieux anticipées. Je reste motivée pour former les nouveaux arrivants et pour participer au projet de la ligne 3.",
  },
  {
    text:
      "## Signatures\n\nFait à [ADRESSE_1], le [DATE_2].\n\n- [PERSONNE_1], [EMAIL_1], [TEL_1]\n- [PERSONNE_2], [EMAIL_2]",
  },
];

/* --- Document en cours d'analyse / document being analysed -------------------------------------------------------- */

export const DEMO2: SecSpec[] = [
  {
    text: "# Relance pour loyers impayés\n\nMadame [PERSONNE_1],\n\nVotre bail du logement situé [ADRESSE_1] (référence [IDENTIFIANT_1]) nous amène à vous écrire.",
    page: 1,
  },
  {
    text: "Nous constatons que les loyers d’août, de septembre et d’octobre restent impayés, soit 2 145,00 € au total à ce jour.",
    page: 1,
    findings: [f("FINANCES", "les loyers d’août, de septembre et d’octobre restent impayés", "Impayés d’une personne identifiable.")],
    recommended: "mask_excerpts",
  },
  {
    text: "Nous savons que votre situation est difficile depuis votre licenciement et que vous percevez désormais le RSA.",
    page: 1,
    findings: [
      f("EVALUATION_RH", "depuis votre licenciement", "Perte d’emploi d’une personne."),
      f("SOCIAL", "vous percevez désormais le RSA", "Aide sociale perçue par une personne."),
    ],
    recommended: "mask_excerpts",
  },
  {
    text: "Pour éviter une procédure d’expulsion, nous vous proposons un plan d’apurement sur douze mois. L’assistante sociale de la mairie de [ADRESSE_2] peut vous accompagner.",
    page: 1,
    findings: [f("SOCIAL", "Pour éviter une procédure d’expulsion", "Menace d’expulsion locative.")],
    recommended: "mask_excerpts",
  },
  {
    text: "## Coordonnées du bailleur\n\n[ORGANISATION_1], [ADRESSE_3], [TEL_1].",
    page: 2,
  },
  {
    text: "Veuillez agréer, Madame, l’expression de nos salutations distinguées.\n\n[PERSONNE_2], gestionnaire locative",
    page: 2,
  },
];

export const DEMO3: SecSpec[] = [
  {
    text: "Bonjour,\n\nJe vous écris au sujet du remboursement de mes lecteurs de glycémie. Mon diabète est suivi par le docteur [PERSONNE_2] depuis 2019.",
    findings: [cue("SANTE", "diabète")],
    analyzed: false,
    level: null,
  },
  {
    text: "Pouvez-vous me rappeler au [TEL_1] ou m’écrire à [EMAIL_1] ? Mon numéro d’adhérent est [IDENTIFIANT_1].\n\nMerci d’avance,\n\n[PERSONNE_1]",
    analyzed: false,
    level: null,
  },
];

export const DEMO4: SecSpec[] = [
  {
    text: "| Nom | Commune | Activité | Cotisation |\n|---|---|---|---|\n| [PERSONNE_1] | [ADRESSE_1] | Randonnée | Payée |\n| [PERSONNE_2] | [ADRESSE_2] | Aquarelle | Payée |\n| [PERSONNE_3] | [ADRESSE_1] | Randonnée | En attente |\n| [PERSONNE_4] | [ADRESSE_3] | Chorale | Payée |",
  },
  {
    text: "| Nom | Commune | Activité | Cotisation |\n|---|---|---|---|\n| [PERSONNE_5] | [ADRESSE_2] | Chorale | Payée |\n| [PERSONNE_6] | [ADRESSE_4] | Aquarelle | Payée |",
  },
];

/* --- Analyse incomplète (arrêtée après 2 passages, 1 en échec) / incomplete analysis (stopped, 1 failed) ------- */

/** Résultats complets, révélés si l'on reprend l'analyse / full results, revealed when the analysis is resumed. */
export const DEMO10_TRUTH: SecSpec[] = [
  { text: "# Signalement au service RH\n\nObjet : situation de [PERSONNE_1], agent d’accueil du site de [ADRESSE_1]." },
  {
    text: "[PERSONNE_1] est suivi pour une dépression depuis l’été et a été arrêté deux fois ce trimestre.",
    findings: [f("SANTE", "suivi pour une dépression depuis l’été", "Trouble de santé mentale d’une personne identifiable.")],
    recommended: "mask_excerpts",
  },
  {
    text: "Il a demandé l’aide de son délégué syndical pour préparer l’entretien du [DATE_1].",
    findings: [f("SYNDICAT", "l’aide de son délégué syndical", "Contact syndical d’un salarié identifiable.")],
    recommended: "mask_excerpts",
  },
  {
    text: "Un collègue évoque une ancienne condamnation pour conduite en état d’ivresse, sans preuve écrite.",
    findings: [f("INFRACTION", "une ancienne condamnation pour conduite en état d’ivresse", "Condamnation pénale alléguée.")],
    recommended: "mask_excerpts",
  },
  { text: "Merci de nous proposer un rendez-vous la semaine prochaine.\n\n[PERSONNE_2], responsable de site" },
];

/** État après l'arrêt : 2 passages lus, 1 en échec (indice seulement), 2 jamais lus / state after the stop. */
export const DEMO10: SecSpec[] = [
  DEMO10_TRUTH[0],
  DEMO10_TRUTH[1],
  { text: DEMO10_TRUTH[2].text, analyzed: false, ok: false, findings: [cue("SYNDICAT", "délégué syndical")], recommended: "keep" },
  { text: DEMO10_TRUTH[3].text, analyzed: false, findings: [cue("INFRACTION", "condamnation")], recommended: "keep" },
  { text: DEMO10_TRUTH[4].text, analyzed: false, level: null },
];

export const DEMO6: SecSpec[] = [
  { text: "# Notes de réunion du comité social\n\nPrésents : [PERSONNE_1], [PERSONNE_2], [PERSONNE_3]." },
  {
    text: "[PERSONNE_4] a été placé en garde à vue le mois dernier ; son retour au poste est en discussion avec la direction.",
    findings: [f("INFRACTION", "a été placé en garde à vue le mois dernier", "Mesure pénale concernant une personne identifiable.")],
    recommended: "mask_excerpts",
  },
  {
    text: "La demande de mutation de [PERSONNE_5] est motivée par un handicap reconnu (RQTH) qui l’empêche de travailler debout.",
    findings: [f("SANTE", "un handicap reconnu (RQTH) qui l’empêche de travailler debout", "Handicap d’une personne nommée par une balise.")],
    recommended: "mask_excerpts",
  },
  { text: "Prochaine réunion le [DATE_1] à 14 h, salle B." },
];

/* --- Registre / journal ----------------------------------------------------------------------------------------- */

/** Registre fictif, aux formes exactes qu'écrit le serveur (pipeline.py, mcp_server.py, server/app.py).
 *  Fictitious log, in the exact shapes the backend writes. */
export function demoJournal(now: number, titles: Record<string, string>): JournalEntry[] {
  const h = 3600_000;
  const model = "Olala-v1.0-mini-7A1B-q5_k_m.gguf";
  const prompt = "risque-1.1";
  const done = (sections: number, levels: Record<string, number>, duration_ms: number, failures = 0) => ({
    state: "done",
    sections,
    total: sections,
    failures,
    levels,
    cancelled: false,
    interrupted: false,
    duration_ms,
  });
  const raw: [number, string, string | null, string, Record<string, unknown>][] = [
    // Contrat « preparing » : le document est prêt avant son fichier, construit ensuite par un travailleur de fond.
    // "preparing" contract: the document is ready before its file, which a background worker builds afterwards.
    [0.009, "anonymize", "d_demo12", "app", { kind: "xlsx", identifiers: 4, entities: { PERSONNE: 2, DATE: 2 }, sections: 1, mode: "fort", tabular: true, original_kept: false, duration_ms: 3_400, file: "preparing", file_code: null }],
    [0.01, "import", "d_demo12", "app", { kind: "xlsx", size_bytes: 4_812_330 }],
    // Exports dans le format du document (« file », avec son extension) et en texte seul (« pdf », « docx »).
    // Same-format exports ("file", with its extension) and text-only ones ("pdf", "docx").
    [0.02, "export", "d_demo1", "app", { format: "file", ext: "docx", final: true }],
    [0.03, "export", "d_demo9", "app", { format: "pdf", final: false }],
    [0.04, "export", "d_demo9", "app", { format: "docx", final: false }],
    [0.05, "decision", "d_demo1", "app", { section: "s0003", decision: "mask_excerpts", has_note: false }],
    [0.2, "analyze_done", "d_demo10", "app", { state: "partial", sections: 2, total: 5, failures: 1, levels: { aucun: 1, eleve: 1 }, cancelled: true, interrupted: false, duration_ms: 14_200 }],
    [0.25, "analyze_start", "d_demo10", "app", { sections: 5, model, prompt_version: prompt }],
    [0.3, "anonymize", "d_demo10", "app", { kind: "docx", identifiers: 4, entities: { PERSONNE: 3, ADRESSE: 1 }, sections: 5, mode: "fort", tabular: false, original_kept: true, duration_ms: 388 }],
    [0.31, "import", "d_demo10", "app", { kind: "docx", size_bytes: 24_610 }],
    [0.4, "analyze_start", "d_demo2", "app", { sections: 6, model, prompt_version: prompt }],
    [0.42, "anonymize", "d_demo2", "app", { kind: "pdf", identifiers: 9, entities: { PERSONNE: 3, ADRESSE: 3, IDENTIFIANT: 1, TEL: 1, ORGANISATION: 1 }, sections: 6, mode: "fort", tabular: false, original_kept: true, duration_ms: 812, file: "none", file_code: null }],
    [0.43, "import", "d_demo2", "app", { kind: "pdf", size_bytes: 48_213 }],
    // Formes de Pipeline._analysis_failed (contrat C17 b, {state, code, kept}) : IA locale retirée pendant que le
    // document attendait son tour, sans résultat d'avant (kept 0) ou avec deux passages déjà analysés, gardés.
    // _analysis_failed shapes (C17 b): nothing before (kept 0), or two passages already analysed, kept.
    [0.7, "analyze_done", "d_demo3", "app", { state: "none", code: "analyzer_unavailable", kept: 0 }],
    [0.72, "analyze_done", "d_demo8", "app", { state: "done", code: "analyzer_unavailable", kept: 2 }],
    [0.9, "import", "d_demo7", "app", { kind: "pptx", size_bytes: 2_418_330 }],
    [1, "original_view", "d_demo1", "app", {}],
    [2.1, "export", "d_demo4", "app", { format: "md", final: false }],
    [2.3, "analyze_done", "d_demo4", "app", done(2, { aucun: 2 }, 9_400)],
    [2.35, "analyze_start", "d_demo4", "app", { sections: 2, model, prompt_version: prompt }],
    [2.39, "anonymize", "d_demo4", "app", { kind: "xlsx", identifiers: 10, entities: { PERSONNE: 6, ADRESSE: 4 }, sections: 2, mode: "fort", tabular: true, original_kept: false, duration_ms: 1_240, file: "ready", file_code: null }],
    [2.4, "import", "d_demo4", "app", { kind: "xlsx", size_bytes: 18_770 }],
    // Contrat C8 : la nouvelle analyse demandée n'a rien donné, les résultats précédents sont gardés ; la ligne de fin
    // porte code « rerun_failed » (C17 a). / C8 re-analysis produced nothing, previous results kept; C17 a code.
    [3.95, "analyze_done", "d_demo6", "app", { ...done(4, {}, 2_100, 4), code: "rerun_failed" }],
    [4, "analyze_start", "d_demo6", "app", { sections: 4, model, prompt_version: prompt }],
    [4.9, "mcp_get_anonymized", "d_demo6", "claude", { page: 7, version: "auto", ok: false }],
    [4.95, "mcp_mask_sensitive", "d_demo6", "claude", { policy: "recommended", applied: {} }],
    [5, "mcp_get_anonymized", "d_demo6", "claude", { page: 1, version: "protected" }],
    [5.1, "analyze_done", "d_demo6", "claude", done(4, { aucun: 2, eleve: 2 }, 21_300)],
    [5.2, "mcp_assess_gdpr_risk", "d_demo6", "claude", { state: "queued", level: null, flagged: 0, started: true }],
    [5.21, "analyze_start", "d_demo6", "claude", { sections: 4, model, prompt_version: prompt }],
    [5.28, "mcp_anonymize_file", "d_demo6", "claude", { ok: true, status: "ready" }],
    [5.29, "anonymize", "d_demo6", "claude", { kind: "md", identifiers: 6, entities: { PERSONNE: 5, DATE: 1 }, sections: 4, mode: "fort", tabular: false, original_kept: true, duration_ms: 210, file: "none", file_code: null }],
    [5.3, "import", "d_demo6", "claude", { kind: "md", size_bytes: 1_204 }],
    [5.4, "mcp_list_documents", null, "claude", { count: 7 }],
    [5.41, "mcp_guardian_status", null, "claude", {}],
    // Gardien fermé pendant la préparation du fichier : le document reste, son fichier est indisponible.
    // Gardien closed while the file was being prepared: the document stays, its file is unavailable.
    [6.1, "analyze_done", "d_demo13", "app", done(1, { aucun: 1 }, 3_900)],
    [6.15, "analyze_start", "d_demo13", "app", { sections: 1, model, prompt_version: prompt }],
    [6.19, "anonymize", "d_demo13", "app", { kind: "pptx", identifiers: 3, entities: { PERSONNE: 2, TEL: 1 }, sections: 1, mode: "fort", tabular: false, original_kept: true, duration_ms: 520, file: "preparing", file_code: null }],
    [6.2, "import", "d_demo13", "app", { kind: "pptx", size_bytes: 1_204_771 }],
    [26, "export", "d_demo1", "app", { format: "html", final: true }],
    [26.1, "decision", "d_demo1", "app", { mode: "recommendations", applied: { mask_excerpts: 3 } }],
    // Contrats C2 et C2b : après la nouvelle analyse, « garder » rouvert, « masquer l'extrait » étendu.
    // Contracts C2 and C2b: after the re-analysis, "keep" reopened, "mask the excerpt" extended.
    [26.18, "decision_reopened", "d_demo1", "app", { section: "s0004", decision: "keep", level_before: "faible", level: "eleve" }],
    [26.19, "decision_extended", "d_demo1", "app", { section: "s0002", level_before: "moyen", level: "moyen", added: 1 }],
    [26.2, "analyze_done", "d_demo1", "app", done(12, { aucun: 4, faible: 2, moyen: 3, eleve: 3 }, 48_200)],
    [26.3, "analyze_start", "d_demo1", "app", { sections: 12, model, prompt_version: prompt }],
    [26.4, "decision", "d_demo1", "app", { section: "s0004", decision: "keep", has_note: true }],
    [26.41, "decision", "d_demo1", "app", { section: "s0002", decision: "mask_excerpts", has_note: false }],
    [26.5, "analyze_done", "d_demo1", "app", done(12, { aucun: 5, faible: 3, moyen: 2, eleve: 2 }, 47_900)],
    [26.9, "analyze_start", "d_demo1", "app", { sections: 12, model, prompt_version: prompt }],
    [27, "anonymize", "d_demo1", "app", { kind: "docx", identifiers: 21, entities: { PERSONNE: 9, DATE: 2, ADRESSE: 5, EMAIL: 2, TEL: 1, ORGANISATION: 2 }, sections: 12, mode: "fort", tabular: false, original_kept: true, duration_ms: 604, file: "ready", file_code: null }],
    [27.01, "import", "d_demo1", "app", { kind: "docx", size_bytes: 86_402 }],
    [29.99, "import_error", "d_demo5", "app", { code: "encrypted_document" }],
    [30, "import", "d_demo5", "app", { kind: "pdf", size_bytes: 1_906_880 }],
    [50, "delete", "d_gone1", "app", {}],
    // Arrêt demandé dans la fenêtre d'une analyse menée par le serveur de Claude (transmis par la base).
    // Stop requested in the window for an analysis run by Claude's server (passed through the database).
    [50.4, "analyze_done", "d_gone1", "claude", { state: "partial", sections: 1, total: 3, failures: 0, levels: { faible: 1 }, cancelled: true, interrupted: false, duration_ms: 4_000 }],
    [50.41, "analyze_cancel", "d_gone1", "app", { remote: true }],
    [50.5, "analyze_start", "d_gone1", "claude", { sections: 3, model, prompt_version: prompt }],
    // Fichier dans son format refusé (un texte n'a pas pu être vérifié) : les exports en texte restaient possibles.
    // Same-format file refused (a text could not be checked): the text exports stayed available.
    [50.9, "anonymize", "d_gone1", "claude", { kind: "docx", identifiers: 3, entities: { PERSONNE: 3 }, sections: 3, mode: "fort", tabular: false, original_kept: true, duration_ms: 455, file: "unavailable", file_code: "file_unchecked_text" }],
    [51, "import", "d_gone1", "claude", { kind: "docx", size_bytes: 33_120 }],
    [51.5, "analyze_done", "d_demo8", "app", done(2, { aucun: 1, moyen: 1 }, 6_100)],
    [51.6, "analyze_start", "d_demo8", "app", { sections: 2, model, prompt_version: prompt }],
    // Application fermée pendant l'analyse : reprise au lancement suivant / app closed during the analysis.
    [51.9, "analyze_done", "d_demo8", "app", { state: "partial", interrupted: true }],
    [52, "import", "d_demo8", "app", { kind: "odt", size_bytes: 22_908 }],
    // Ancien Word 97-2003 refusé avec un message qui dit quoi faire (addendum A2), puis supprimé.
    // Old Word 97-2003 file refused with a message that says what to do, then deleted.
    [60, "delete", "d_gone2", "app", {}],
    [60.1, "import_error", "d_gone2", "app", { code: "legacy_office" }],
    [60.2, "import", "d_gone2", "app", { kind: "doc", size_bytes: 61_440 }],
    [69.9, "retention_purge", null, "app", { count: 2 }],
    [70, "settings", null, "app", { keys: ["mode", "retention_days"] }],
    [70.1, "model_download", null, "app", { key: "olala-mini-q5", state: "started" }],
    [96, "claude_connect", null, "app", { configs: 1 }],
    [120, "retention_purge", null, "app", { count: 1 }],
  ];
  return raw.map(([hoursAgo, action, doc_id, source, details], i) => ({
    id: 1000 - i,
    at: new Date(now - hoursAgo * h).toISOString(),
    action,
    doc_id,
    doc_title: doc_id ? titles[doc_id] ?? null : null,
    source,
    details,
  }));
}

/* --- Centre de retours (copie des modèles GitHub) / feedback centre (copy of the GitHub templates) ------------ */

/** Copie de feedback.GITHUB_NOTICE / copy of the server's notice. */
export const GITHUB_NOTICE = {
  fr: "Le texte de votre message est placé dans l’adresse de la page GitHub : votre navigateur l’envoie à github.com dès que la page s’ouvre, et le garde dans son historique, même si vous fermez l’onglet sans envoyer. Le message ne devient public que si vous l’envoyez sur GitHub. Ôtez toute donnée réelle avant d’ouvrir la page.",
  en: "Your message text is placed in the GitHub page address: your browser sends it to github.com as soon as the page opens, and keeps it in its history, even if you close the tab without submitting. The message only becomes public if you submit it on GitHub. Remove any real data before opening the page.",
};

export const FEEDBACK: FeedbackTemplates = {
  security_url: "https://github.com/FlowLineIntegration/GDPRGuardian/security/advisories/new",
  templates: [
    {
      id: "evolution",
      file: "1-evolution.yml",
      name: "Demande d’évolution / Feature request",
      description: "Proposer une nouvelle fonction ou une amélioration / suggest a new feature or an improvement.",
      labels: ["évolution"],
      fields: [
        { id: "need", type: "textarea", label: "Besoin / Need", description: "Ce que vous voulez faire et pourquoi / what you want to do and why.", required: true },
        { id: "proposal", type: "textarea", label: "Proposition / Proposal", description: "Comment vous l’imaginez (facultatif) / how you picture it (optional)." },
        {
          id: "channel",
          type: "dropdown",
          label: "Où / Where",
          options: ["Site / Website", "API REST", "MCP en ligne / online MCP", "MCP local / local MCP", "Bibliothèque Python / Python library", "Autre / Other"],
          required: true,
          pick: "Autre / Other",
        },
      ],
    },
    {
      id: "performance",
      file: "2-performance.yml",
      name: "Problème de performance / Performance problem",
      description: "Lenteur, délai dépassé, limite atteinte / slowness, timeout, limit reached.",
      labels: ["performance"],
      fields: [
        {
          id: "channel",
          type: "dropdown",
          label: "Où / Where",
          options: ["Site / Website", "API REST", "MCP en ligne / online MCP", "MCP local / local MCP", "Bibliothèque Python / Python library"],
          required: true,
          pick: "MCP local / local MCP",
        },
        { id: "document", type: "input", label: "Document (type, taille, pages) / Document (kind, size, pages)", placeholder: "PDF, 8 Mo, 120 pages", required: true },
        { id: "observed", type: "textarea", label: "Constaté / Observed", description: "Temps mesuré, code d’erreur, heure approximative / measured time, error code, time.", required: true },
        { id: "version", type: "input", label: "Version", placeholder: "1.0.0" },
      ],
    },
    {
      id: "detection",
      file: "3-detection.yml",
      name: "Identifiant mal traité / Mishandled identifier",
      description: "Un identifiant non masqué, ou un texte masqué à tort / an identifier left visible, or text masked wrongly.",
      labels: ["détection"],
      fields: [
        {
          id: "kind",
          type: "dropdown",
          label: "Cas / Case",
          options: ["Identifiant resté visible / identifier left visible", "Texte masqué à tort / text masked by mistake", "Balises incohérentes / inconsistent placeholders"],
          required: true,
        },
        { id: "type", type: "input", label: "Type d’identifiant / Identifier type", placeholder: "nom, IBAN, NIR, téléphone, adresse…", required: true },
        { id: "input", type: "textarea", label: "Exemple FICTIF en entrée / FICTITIOUS input example", render: "text", required: true },
        { id: "output", type: "textarea", label: "Sortie obtenue / Output obtained", render: "text", required: true },
        { id: "options", type: "input", label: "Options (pays, profil) / Options (countries, profile)", placeholder: "countries=FR, profile=standard" },
        {
          id: "consent",
          type: "checkboxes",
          label: "Confirmation",
          options: [{ label: "Mon exemple ne contient aucune donnée personnelle réelle / my example contains no real personal data.", required: true }],
        },
      ],
    },
    {
      id: "autre",
      file: "4-autre.yml",
      name: "Autre problème / Other problem",
      description: "Erreur, comportement inattendu, documentation / error, unexpected behaviour, documentation.",
      labels: ["bug"],
      fields: [
        { id: "what", type: "textarea", label: "Ce qui se passe / What happens", required: true },
        { id: "expected", type: "textarea", label: "Ce qui était attendu / What was expected" },
        { id: "steps", type: "textarea", label: "Étapes pour reproduire / Steps to reproduce" },
        { id: "version", type: "input", label: "Version et canal / Version and channel", placeholder: "1.0.0, site / API / MCP" },
      ],
    },
  ],
};

export type { DocumentDetail };
