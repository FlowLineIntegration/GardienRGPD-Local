/* Textes de l'interface, en français (langue de référence) / UI strings, French (reference language).
   Typographie : apostrophe ’, « » avec espace fine insécable U+202F à l'intérieur, U+202F avant : ; ! ?, points de
   suspension …, vouvoiement, boutons = verbes de 1 à 3 mots. Vérifié par le script check:typo (package.json).
   Honnêteté (SPEC §0) : jamais « conforme RGPD », « anonyme », « garanti », « certifié », « zéro fuite ».
   Le résultat est une pseudonymisation (RGPD art. 4.5) : on dit « protéger », « masquer les identifiants », « version
   protégée », jamais « anonymisé » ni « sûr ». Avec Claude, la version protégée part chez Anthropic : on le dit. */

const plural = (n: number, one: string, other: string) => (n < 2 ? one : other);
const fmtN = (n: number) => new Intl.NumberFormat("fr-FR").format(n);

export const fr = {
  lang: "fr",
  app: {
    name: "Gardien RGPD Local",
    brand: "Gardien RGPD",
    local: "Local",
    skip: "Aller au contenu",
    disclaimer: "Première barrière, pas une certification : relisez avant de partager, vous restez responsable.",
  },
  nav: {
    label: "Navigation principale",
    home: "Accueil",
    library: "Mes documents",
    journal: "Registre",
    settings: "Réglages",
    help: "Aide",
    pendingBadge: (n: number) =>
      `${fmtN(n)} ${plural(n, "document a des décisions en attente", "documents ont des décisions en attente")}`,
  },
  side: {
    title: "Gardien RGPD n’envoie rien",
    titleGuardOff: "Garde réseau inactive",
    titleDownload: "Téléchargement de l’IA locale, autorisé par vous",
    titleOutbound: "Connexion vers Internet en cours",
    guardOn: "Garde réseau active",
    guardOff: "Garde réseau inactive",
    outbound: (n: number) => `${fmtN(n)} ${plural(n, "connexion", "connexions")} vers Internet`,
    blocked: (n: number) => `${fmtN(n)} ${plural(n, "tentative bloquée", "tentatives bloquées")}`,
    allowed: (n: number) => `${fmtN(n)} ${plural(n, "téléchargement autorisé", "téléchargements autorisés")} par vous`,
    claude: "Claude Desktop connecté",
    ai: "IA locale",
    details: "Voir l’état de l’IA locale",
  },
  common: {
    close: "Fermer",
    less: "Afficher moins",
    cancel: "Annuler",
    back: "Retour",
    retry: "Réessayer",
    copy: "Copier",
    copied: "Copié.",
    save: "Enregistrer",
    saved: "Enregistré.",
    loading: "Chargement…",
    more: "Afficher plus",
    delete: "Supprimer",
    open: "Ouvrir",
    continue: "Continuer",
    optional: "facultatif",
    required: "obligatoire",
    error: "Une erreur est survenue.",
    learnMore: "En savoir plus",
    copyFailed: "La copie n’a pas fonctionné. Sélectionnez le texte et copiez-le avec Ctrl + C.",
  },
  risk: {
    aucun: "Aucun risque repéré",
    faible: "Risque faible",
    moyen: "Risque moyen",
    eleve: "Risque élevé",
    none: "Pas encore analysé",
    short: { aucun: "Rien repéré", faible: "Faible", moyen: "Moyen", eleve: "Élevé" },
    level: "Niveau de risque",
    provisional: "provisoire",
    incomplete: "Analyse incomplète",
    incompleteShort: "Incomplète",
    running: "Analyse en cours",
  },
  status: {
    converting: "Lecture du document…",
    anonymizing: "Masquage des identifiants…",
    ready: "Identifiants masqués",
    queued: "En attente d’analyse",
    analyzing: "Analyse en cours…",
    analyzed: "Analysé",
    error: "Erreur",
  },
  source: {
    app: "ajouté ici",
    claude: "ajouté par Claude",
    paste: "texte collé",
  },
  kinds: {
    pdf: "PDF",
    word: "Word",
    powerpoint: "PowerPoint",
    excel: "Excel",
    opendocument: "OpenDocument",
    rtf: "RTF",
    html: "Page web",
    email: "E-mail",
    text: "Texte",
    markdown: "Markdown",
    csv: "Tableau CSV",
    paste: "Texte collé",
  },
  units: { b: "o", kb: "Ko", mb: "Mo", gb: "Go" },
  time: {
    today: "aujourd’hui",
    yesterday: "hier",
    at: "à",
    seconds: (s: number) => `${s} s`,
    minutes: (m: number, s: number) => (s ? `${m} min ${s} s` : `${m} min`),
    hours: (h: number, m: number) => (m ? `${h} h ${String(m).padStart(2, "0")}` : `${h} h`),
  },
  conn: {
    lost: "Connexion au moteur local interrompue.",
    retry: (s: number) => `Nouvelle tentative dans ${s} s…`,
    connecting: "Connexion au moteur local…",
    back: "Connexion rétablie.",
  },
  boot: {
    title: "L’application ne répond pas",
    body: "L’interface n’arrive pas à joindre le moteur local de Gardien RGPD. Fermez la fenêtre, relancez l’application, puis réessayez.",
    retry: "Réessayer",
  },

  home: {
    title: "Protégez un document avant de le partager",
    lead: "Gardien RGPD remplace les noms, adresses et numéros par des balises, puis repère les passages sensibles par leur sens. Le masquage et l’analyse se font sur cet ordinateur, sans Internet.",
    dropTitle: "Déposez un document ici",
    dropActive: "Lâchez pour protéger",
    or: "ou",
    choose: "Choisir un document",
    paste: "Coller un texte",
    formats: "PDF, Word, Excel, PowerPoint, OpenDocument, RTF, e-mail, page web, texte",
    trustTitle: "Gardien RGPD n’envoie rien",
    trustClaude: "Claude Desktop est connecté : les documents que vous lui confiez partent chez Anthropic.",
    trustOutbound: (n: number) => plural(n, "connexion vers Internet", "connexions vers Internet"),
    trustBlocked: (n: number) => plural(n, "tentative bloquée", "tentatives bloquées"),
    trustGuard: "garde réseau active",
    trustHow: "Comment le vérifier ?",
    howTitle: "Comment ça marche",
    steps: [
      {
        title: "Masquer les identifiants",
        body: "Les noms, e-mails, numéros et adresses deviennent des balises. Le texte produit ne contient aucune table de correspondance.",
      },
      {
        title: "Repérer les passages sensibles",
        body: "Une IA installée sur cet ordinateur signale la santé, les opinions, les infractions… Évaluation indicative.",
      },
      {
        title: "Exporter la version finale",
        body: "Vous décidez de chaque masquage, puis vous enregistrez le résultat. Vous restez responsable de son usage.",
      },
    ],
    exampleName: "Jean Dupont",
    exampleSensitive: "« en arrêt maladie »",
    exampleDecide: "Masquer l’extrait",
    recentTitle: "Documents récents",
    recentAll: "Tout voir",
    recentEmpty: "Vos documents apparaîtront ici.",
  },
  importing: {
    started: (n: number) =>
      n < 2 ? "Document ajouté : lecture en cours." : `${n} documents ajoutés : lecture en cours.`,
    failed: "Le document n’a pas pu être ajouté.",
    // Chaque raison du serveur arrive déjà mise en forme : minuscule initiale, sans point final (lib/notify.ts).
    // Each server reason arrives already formatted: lowercase first letter, no final full stop.
    refusedMany: (n: number, groups: { names: (string | null)[]; reason: string }[]) => {
      const list = groups
        .map((g) => {
          const names = joinFr(g.names.map((x) => (x ? `« ${x} »` : "un fichier sans nom")));
          return g.reason ? `${names} (${g.reason})` : names;
        })
        .join(" ; ");
      return `${fmtN(n)} fichiers n’ont pas été ajoutés : ${list}.`;
    },
    noneAdded: (names: (string | null)[], reason: string) => {
      const list = names.map((x) => (x ? `« ${x} »` : "un fichier sans nom")).join(", ");
      const why = reason ? ` Raison du premier refus : ${reason}.` : "";
      return `Aucun des ${fmtN(names.length)} fichiers n’a été ajouté (${list}).${why}`;
    },
    refused: (name: string | null, reason: string) => {
      const why = reason.replace(/[.\s]+$/, "");
      if (!why) return name ? `« ${name} » n’a pas été ajouté.` : "Un fichier n’a pas été ajouté.";
      return name ? `« ${name} » n’a pas été ajouté : ${why}.` : `Un fichier n’a pas été ajouté : ${why}.`;
    },
  },
  paste: {
    title: "Coller un texte",
    lead: "Le texte est protégé sur cet ordinateur, comme un document.",
    label: "Texte à protéger",
    placeholder: "Collez votre texte ici (Ctrl + V)",
    titleLabel: "Titre",
    titleHint: "Les identifiants du titre sont masqués aussi.",
    submit: "Protéger ce texte",
    empty: "Collez d’abord un texte.",
  },

  doc: {
    back: "Mes documents",
    pages: (n: number) => `${fmtN(n)} ${plural(n, "page", "pages")}`,
    chars: (n: number) => `${fmtN(n)} ${plural(n, "caractère", "caractères")}`,
    added: (when: string) => `ajouté ${when}`,
    copy: "Copier",
    export: "Exporter",
    delete: "Supprimer",
    copiedFinal: "Version finale copiée.",
    copiedProtected: "Version protégée copiée.",
    copiedProtectedRaw: "Version protégée copiée : identifiants masqués, passages sensibles non masqués.",
    copyConfirmTitle: "Copier quand même ?",
    copyConfirm: "Copier quand même",
    copyPending: (n: number) =>
      n < 2
        ? "1 passage n’a pas encore de décision : il sera copié tel quel."
        : `${fmtN(n)} passages n’ont pas encore de décision : ils seront copiés tels quels.`,
    shareIncomplete:
      "L’analyse du sens n’est pas terminée : des passages sensibles peuvent ne pas encore être signalés.",
    tabs: {
      label: "Version affichée",
      protected: "Version protégée",
      original: "Original",
      final: "Version finale",
      protectedShort: "Protégée",
      finalShort: "Finale",
    },
    steps: {
      label: "Avancement",
      reading: "Lecture",
      masking: "Masquage des identifiants",
      analysis: "Analyse du sens par l’IA locale",
      done: "terminé",
      current: "en cours",
      waiting: "à venir",
    },
    progress: (done: number, total: number) =>
      `${fmtN(done)} ${plural(done, "passage analysé", "passages analysés")} sur ${fmtN(total)}`,
    queued: "En attente : un autre document est en cours d’analyse.",
    cancel: "Arrêter l’analyse",
    cancelled: "Analyse arrêtée. Les passages déjà lus restent signalés, et vous pourrez reprendre l’analyse.",
    outline: {
      title: "Plan",
      filter: "Seulement les passages signalés",
      empty: "Aucun passage signalé.",
      open: "Plan",
      close: "Fermer le plan",
      passage: (n: number) => `Passage ${n}`,
      page: (n: number) => `p. ${n}`,
      waiting: "pas encore lu",
      failed: "analyse en échec",
    },
    text: {
      label: "Texte du document",
      page: (n: number) => `Page ${n}`,
      seeAdvice: "Voir le conseil",
      decided: "Décision prise",
      originalBanner: (date: string | null) =>
        date
          ? `Original : il contient les données personnelles. Il reste chiffré sur cet ordinateur et sera effacé le ${date}.`
          : "Original : il contient les données personnelles. Il reste chiffré sur cet ordinateur.",
      originalLegend: "Surligné : ce qui est remplacé par une balise dans la version protégée.",
      originalMissingTitle: "L’original n’est pas conservé",
      originalMissing:
        "Seule la version protégée est gardée pour ce document (réglage, ou délai de conservation dépassé). C’est ce qui garde le moins de données.",
      originalTabular: "La vue « Original » n’existe pas pour un tableur : les identifiants y sont masqués cellule par cellule.",
      finalEmptyTitle: "Pas encore de version finale",
      finalEmpty:
        "Décidez pour chaque passage signalé, ou appliquez les recommandations : la version finale apparaîtra ici.",
      finalLegend: (n: number) =>
        n === 0
          ? "Version finale : la version protégée, avec vos décisions."
          : `Version finale : la version protégée, avec ${fmtN(n)} ${plural(n, "masquage", "masquages")} de plus selon vos décisions.`,
      loading: "Lecture du document…",
      empty: "Ce document ne contient pas de texte lisible.",
    },
    deleteTitle: "Supprimer ce document ?",
    deleteBody:
      "Le document, son original chiffré et ses analyses seront effacés de cet ordinateur. Le registre garde la trace de la suppression, sans aucun contenu.",
    deleteConfirm: "Supprimer",
    deleted: "Document supprimé.",
    notFoundTitle: "Ce document n’existe plus",
    notFound: "Il a peut-être été supprimé. Retrouvez vos documents dans « Mes documents ».",
    errorTitle: "Ce document n’a pas pu être traité",
    warnings: "Remarques de lecture",
    exportMenu: {
      title: "Exporter",
      md: "Texte (.md)",
      mdHint: "Pour une IA ou un traitement de texte",
      txt: "Texte brut (.txt)",
      txtHint: "Sans mise en forme",
      html: "Rapport RGPD (.html)",
      htmlHint: "À imprimer ou à archiver",
      json: "Données (.json)",
      jsonHint: "Pour un autre logiciel",
      // Le fichier dans le format du document, par extension (SPEC §11) / the same-format file, by extension.
      file: {
        docx: "Word (.docx)",
        pptx: "PowerPoint (.pptx)",
        xlsx: "Excel (.xlsx)",
        odt: "Texte OpenDocument (.odt)",
        odp: "Présentation OpenDocument (.odp)",
        ods: "Classeur OpenDocument (.ods)",
        csv: "Tableur CSV (.csv)",
        tsv: "Tableur TSV (.tsv)",
      } as Record<string, string>,
      fileHint: "Même mise en page que votre document",
      fileHintDelimited: "Même format que votre fichier",
      fileHintValues: "Valeurs des cellules seulement : la mise en page n’est pas gardée",
      // Grisé, avec une roue, tant que le fichier se prépare (contrat « preparing ») / greyed out while being prepared.
      filePreparing: "Préparation du fichier…",
      pdf: "PDF (.pdf)",
      // Aucune promesse sur le partage : des décisions peuvent encore manquer / no sharing promise: decisions may be pending.
      pdfHint: "Texte seul, à lire ou à imprimer : la mise en page d’origine n’est pas gardée",
      docx: "Word (.docx)",
      docxHint: "Texte seul : la mise en page d’origine n’est pas gardée",
      // Ce que le fichier ne reprend pas : « caché », jamais « masqué » (le mot de Gardien pour « remplacé par une
      // balise ») / what the file leaves out: "caché" (hidden), never "masqué", Gardien's word for pseudonymised.
      removedNote: (items: string[]) => `Pour protéger les données, ce fichier ne reprend pas : ${items.join(", ")}.`,
      removed: {
        images: (n: number) => `${fmtN(n)} ${plural(n, "image", "images")}`,
        charts: (n: number) => `${fmtN(n)} ${plural(n, "graphique", "graphiques")}`,
        objects: (n: number) => `${fmtN(n)} ${plural(n, "objet intégré", "objets intégrés")}`,
        comments: (n: number) => `${fmtN(n)} ${plural(n, "commentaire", "commentaires")}`,
        revisions: (n: number) => `${fmtN(n)} ${plural(n, "modification suivie", "modifications suivies")}`,
        hidden: (n: number) => `${fmtN(n)} ${plural(n, "élément caché", "éléments cachés")}`,
        links: (n: number) => `${fmtN(n)} ${plural(n, "adresse de lien", "adresses de lien")} (le texte reste)`,
        fields: (n: number) =>
          `${fmtN(n)} ${plural(n, "champ automatique (son texte reste)", "champs automatiques (leur texte reste)")}`,
        macros: (_n: number) => "les macros",
        formulas: (n: number) =>
          `${fmtN(n)} ${plural(n, "formule (remplacée par sa valeur)", "formules (remplacées par leur valeur)")}`,
        rules: (n: number) =>
          `${fmtN(n)} ${plural(n, "règle", "règles")} du tableur (validation, mise en forme conditionnelle, noms définis)`,
        pivots: (n: number) => `${fmtN(n)} ${plural(n, "tableau croisé dynamique", "tableaux croisés dynamiques")}`,
        formatting: (_n: number) => "la mise en forme (styles, largeurs de colonnes, cellules fusionnées)",
        unread_text: (n: number) =>
          n < 2
            ? "1 passage que Gardien n’a pas lu (texte caché, par exemple)"
            : `${fmtN(n)} passages que Gardien n’a pas lus (texte caché, par exemple)`,
      } as Record<string, (n: number) => string>,
      removedMore: "…",
      // Une police dont le nom montre une valeur masquée est remplacée par une police courante, comptée ici
      // (removed.properties) / a font whose name shows a masked value is replaced by a common font, counted here.
      removedProperties: "l’auteur, certaines polices et les autres propriétés du fichier",
      unavailable: (reason: string) =>
        reason ? `Fichier avec sa mise en page indisponible. ${reason}` : "Fichier avec sa mise en page indisponible.",
      // Noms de fichiers proposés, ceux du serveur (report.py, _T) / proposed file names, the server's.
      nameProtected: "version protégée",
      nameFinal: "version finale",
      nameReport: "rapport RGPD",
      pending: (n: number) =>
        n < 2
          ? "1 passage n’a pas encore de décision : il sera exporté tel quel."
          : `${fmtN(n)} passages n’ont pas encore de décision : ils seront exportés tels quels.`,
      final: "La version finale sera exportée.",
      protected: "La version protégée sera exportée.",
    },
    exported: (path: string) => `Enregistré : ${path}`,
    downloaded: (name: string) => `${name} enregistré dans vos téléchargements.`,
    reveal: "Afficher",
    // Export long (grand classeur) : message qui reste jusqu'à la fin / long export: a message that stays to the end.
    exporting: "Création du fichier…",
    // Sur l'erreur file_final_failed : l'action qui exporte le Word en texte seul / the one-click text-only Word.
    exportTextDocx: "Word (.docx), texte seul",
  },
  bilan: {
    title: "Bilan",
    summary: (flagged: number, total: number) =>
      flagged === 0
        ? `Aucun passage signalé sur ${fmtN(total)}.`
        : `${fmtN(flagged)} ${plural(flagged, "passage signalé", "passages signalés")} sur ${fmtN(total)}.`,
    pending: (n: number) =>
      n === 0 ? "Toutes les décisions sont prises." : `${fmtN(n)} ${plural(n, "décision", "décisions")} en attente.`,
    identifiers: "Identifiants masqués",
    identifiersNone: "Aucun identifiant direct trouvé.",
    passages: "Passages par niveau",
    apply: "Appliquer les recommandations",
    applied: "Recommandations appliquées : la version finale est prête.",
    applyBlocked: {
      running: "Disponible à la fin de l’analyse du sens.",
      not_analysed: "Les recommandations viennent de l’IA locale : lancez d’abord l’analyse du sens.",
      failed: "L’analyse n’a pas abouti : aucune recommandation de l’IA à appliquer.",
      cue_only:
        "Les passages restants n’ont pas été analysés par l’IA : décidez-les un par un, ou reprenez l’analyse.",
    },
    applyScope: (n: number) =>
      `S’applique ${plural(n, "au passage analysé", `aux ${fmtN(n)} passages analysés`)} par l’IA ; les passages signalés par un simple indice restent à décider.`,
    analysisRunning: "L’analyse est en cours : attendez sa fin pour appliquer les recommandations.",
    seeFinal: "Voir la version finale",
    notice:
      "Évaluation indicative par l’IA locale. Première barrière, pas une certification : vous restez responsable de ce que vous partagez.",
    notAnalyzed: "Le sens n’a pas encore été analysé.",
    runningLevel: "Le niveau s’affichera à la fin de l’analyse.",
    provisional: "Niveau provisoire : tous les passages n’ont pas été analysés par l’IA.",
    model: (m: string) => `IA locale : ${m}`,
    duration: (d: string) => `analyse en ${d}`,
    reanalyze: "Tout réanalyser",
  },
  analyze: {
    title: "Analyser le sens",
    body: "L’IA locale lit la version protégée, passage par passage, et signale ce qui touche à la santé, aux opinions, à la religion, aux infractions… L’analyse se fait sur cet ordinateur.",
    button: "Analyser le sens (IA locale)",
    duration: "La durée dépend de la longueur du document et de la puissance de cet ordinateur.",
    cues: (n: number) =>
      `En attendant, ${fmtN(n)} ${plural(n, "indice repéré", "indices repérés")} par simple recherche de mots, sans IA.`,
    started: "Analyse lancée.",
    installTitle: "Installez l’IA locale",
    installBody:
      "L’analyse du sens a besoin d’Olala mini, une IA d’OVHcloud qui tourne sur cet ordinateur. Elle se télécharge une seule fois. Le masquage des identifiants fonctionne déjà sans elle.",
    install: "Installer l’IA locale",
    downloading: "Téléchargement de l’IA locale…",
    runtimeMissing:
      "Le moteur de l’IA locale (llama-server) est absent de cette installation. Réinstallez Gardien RGPD Local.",
    failedTitle: "L’analyse n’a pas abouti",
    retry: "Relancer l’analyse",
    partialTitle: "Analyse incomplète",
    partialBody: (missing: number, failed: number) => {
      const parts: string[] = [];
      if (missing) parts.push(`${fmtN(missing)} ${plural(missing, "passage n’a pas été lu", "passages n’ont pas été lus")}`);
      if (failed) parts.push(`${fmtN(failed)} ${plural(failed, "passage n’a pas pu être analysé", "passages n’ont pas pu être analysés")}`);
      const what = parts.length ? `${joinFr(parts)} par l’IA locale` : "Des passages n’ont pas été analysés par l’IA locale";
      return `${what.charAt(0).toUpperCase()}${what.slice(1)}. Le niveau affiché ne vaut que pour les passages analysés.`;
    },
    resume: "Reprendre l’analyse",
    resumeHint: "Seuls les passages sans résultat sont analysés.",
    reanalyze: "Tout réanalyser",
    resumed: "Analyse reprise.",
  },
  card: {
    listTitle: "Passages signalés",
    passage: (n: number) => `Passage ${n}`,
    page: (n: number) => `page ${n}`,
    quote: (text: string) => `« ${text} »`,
    sentence: (parts: string[]) => `Ce passage parle ${joinFr(parts)}.`,
    cueSentence: (word: string, label: string) =>
      `Le mot « ${word} » peut évoquer un sujet sensible (${label.toLowerCase()}). L’IA locale ne l’a pas confirmé : vérifiez.`,
    recommend: {
      mask_excerpts: "Nous vous conseillons de masquer l’extrait.",
      mask_section: "Nous vous conseillons de masquer tout le passage.",
      keep: "Vous pouvez sans doute le garder : vérifiez.",
      pending: "",
    },
    why: "Pourquoi : ",
    sourceModel: "Repéré par l’IA locale",
    sourceCue: "Indice lexical, sans IA",
    unverified: "L’IA n’a pas pu citer l’extrait exact : seul le masquage du passage entier est possible.",
    unverifiedOne: "Cet extrait n’a pas pu être cité exactement : il ne sera masqué qu’avec le passage entier.",
    failed: "L’IA n’a pas pu analyser ce passage : seuls les indices lexicaux sont montrés. Reprenez l’analyse pour réessayer.",
    decisionLabel: "Votre décision",
    actions: {
      mask_excerpts: "Masquer l’extrait",
      mask_section: "Masquer le passage",
      keep: "Garder",
    },
    recommended: "Conseillé",
    decided: {
      mask_excerpts: "Extrait masqué",
      mask_section: "Passage masqué",
      keep: "Gardé tel quel",
      pending: "En attente",
    },
    undo: "Annuler la décision",
    extended:
      "Après votre décision, l’IA locale a trouvé d’autres extraits sensibles dans ce passage : ils sont masqués aussi.",
    noteLabel: "Pourquoi le garder ?",
    noteHint: "Facultatif. La note reste sur cet ordinateur et figure dans le rapport.",
    noteSave: "Enregistrer la note",
    noteSaved: "Note enregistrée.",
    showInText: "Voir dans le texte",
    excerpt: "Extrait",
    noneTitle: "Rien de sensible repéré",
    noneBody: "L’IA locale n’a signalé aucun passage. Relisez quand même : c’est une évaluation indicative.",
    filteredNone: "Aucun passage signalé pour l’instant.",
  },
  cat: {
    about: {
      SANTE: "de la santé d’une personne",
      GENETIQUE: "de données génétiques",
      BIOMETRIE: "de données biométriques",
      ORIGINE: "de l’origine raciale ou ethnique d’une personne",
      OPINION_POLITIQUE: "des opinions politiques d’une personne",
      RELIGION: "des convictions religieuses ou philosophiques d’une personne",
      SYNDICAT: "de l’appartenance syndicale d’une personne",
      VIE_SEXUELLE: "de la vie ou de l’orientation sexuelle d’une personne",
      INFRACTION: "d’une infraction ou d’une condamnation",
      FINANCES: "de la situation financière d’une personne",
      SOCIAL: "de difficultés sociales",
      MINEUR: "d’un enfant",
      EVALUATION_RH: "de l’évaluation ou de la sanction d’une personne au travail",
      LOCALISATION: "des déplacements ou des habitudes d’une personne",
      RECOUPEMENT: "de détails qui, ensemble, peuvent faire reconnaître une personne",
    } as Record<string, string>,
    aboutFallback: "d’une information sensible",
  },

  library: {
    title: "Mes documents",
    lead: (n: number, size: string) =>
      `${fmtN(n)} ${plural(n, "document", "documents")} sur cet ordinateur · ${size}`,
    add: "Choisir un document",
    searchLabel: "Rechercher dans les titres",
    searchPlaceholder: "Rechercher",
    filterLabel: "Afficher",
    filters: { all: "Tous", review: "À décider", todo: "À analyser", done: "Terminés", errors: "Erreurs" },
    incomplete: "Analyse incomplète",
    deleteLabel: (title: string) => `Supprimer « ${title} »`,
    emptyTitle: "Aucun document pour l’instant",
    emptyBody: "Les documents que vous protégez apparaissent ici. Ils restent sur cet ordinateur.",
    noResultsTitle: "Aucun document ne correspond",
    noResultsBody: "Essayez un autre mot, ou affichez tous les documents.",
    showAll: "Tout afficher",
    pending: (n: number) => `${fmtN(n)} ${plural(n, "décision", "décisions")} en attente`,
    identifiers: (n: number) => `${fmtN(n)} ${plural(n, "identifiant masqué", "identifiants masqués")}`,
    dangerTitle: "Tout effacer",
    dangerBody:
      "Efface tous les documents, leurs originaux chiffrés et leurs analyses. Le registre reste, sans contenu.",
    wipe: "Tout effacer",
    wipeTitle: "Effacer tous les documents ?",
    wipeBody: (n: number) =>
      n < 2
        ? "Le document de cet ordinateur sera effacé définitivement, original compris. C’est irréversible."
        : `Les ${fmtN(n)} documents de cet ordinateur seront effacés définitivement, originaux compris. C’est irréversible.`,
    wipeType: "Pour confirmer, tapez EFFACER",
    wipeWord: "EFFACER",
    wipeConfirm: "Tout effacer",
    wiped: (n: number) => `${fmtN(n)} ${plural(n, "document effacé", "documents effacés")}.`,
  },
  journal: {
    title: "Registre",
    lead: "Le registre garde la trace de chaque action : quoi, quand, sur quel document, par l’application ou par Claude. Jamais le contenu.",
    why: "Il vous aide à rendre compte de vos traitements : c’est le principe de responsabilité du RGPD (article 5, paragraphe 2).",
    export: "Exporter en CSV",
    exported: "Registre exporté.",
    columns: { date: "Date", action: "Action", document: "Document", source: "Par", details: "Détails" },
    actions: {
      import: "Ajout",
      anonymize: "Identifiants masqués",
      analyze_start: "Analyse lancée",
      analyze_done: "Analyse terminée",
      analyze_partial: "Analyse incomplète",
      analyze_cancel: "Analyse arrêtée",
      analyze_cancel_remote: "Arrêt transmis à l’analyse menée pour Claude ou en ligne de commande",
      analyze_cancel_queued: "Analyse annulée avant son départ",
      analyze_error: "Analyse en échec",
      analyze_failed_kept: "Analyse en échec (résultats déjà obtenus gardés)",
      analyze_interrupted: "Analyse interrompue (application fermée)",
      analyze_rerun_failed: "Nouvelle analyse sans résultat (résultats précédents gardés)",
      decision: "Décision",
      decision_batch: "Décisions groupées",
      decision_reopened: "Décision rouverte (niveau relevé)",
      decision_extended: "Masquage étendu par l’IA locale",
      apply_recommendations: "Recommandations appliquées",
      export: "Export",
      delete: "Suppression",
      purge: "Tout effacé",
      purge_all: "Tout effacé",
      purge_expired: "Originaux expirés effacés",
      settings: "Réglages modifiés",
      import_error: "Ajout en échec",
      retention_purge: "Originaux expirés effacés",
      model_download: "Téléchargement de l’IA locale",
      model_import: "IA locale installée",
      claude_connect: "Claude connecté",
      claude_disconnect: "Claude déconnecté",
      original_view: "Original consulté",
      mcp_anonymize_file: "Fichier protégé par Claude",
      mcp_get_anonymized: "Version protégée lue par Claude",
      mcp_anonymize_text: "Texte protégé par Claude",
      mcp_assess_gdpr_risk: "Analyse du sens demandée par Claude",
      mcp_mask_sensitive: "Passages sensibles masqués par Claude",
      mcp_list_documents: "Liste des documents lue par Claude",
      mcp_guardian_status: "État de Gardien lu par Claude",
      // Issue de la construction différée du fichier dans son format (pipeline.py) / deferred same-format build.
      file_build: "Préparation du fichier avec sa mise en page",
    } as Record<string, string>,
    sources: { app: "Application", claude: "Claude", cli: "Ligne de commande", mcp: "Claude" } as Record<string, string>,
    details: {
      format: "format",
      decision: "décision",
      count: "nombre",
      duration_ms: "durée",
      sections: "passages",
      flagged: "signalés",
      identifiers: "identifiants",
      level: "niveau",
      kind: "type",
      size_bytes: "taille",
      pages: "pages",
      deleted: "effacés",
      mode: "mode",
      policy: "règle",
      state: "état",
      status: "statut",
      queued: "en attente",
      applied: "appliquées",
      page: "page",
      version: "version",
      ok: "réussi",
      code: "raison",
      chars: "caractères",
      configs: "configurations",
      key: "modèle",
      keys: "réglages",
      section: "passage",
      total: "sur",
      failures: "en échec",
      failed: "en échec",
      missing: "non lus",
      levels: "niveaux",
      cancelled: "arrêtée",
      model: "IA locale",
      prompt_version: "version des consignes",
      entities: "par type",
      tabular: "tableur",
      original_kept: "original gardé",
      has_note: "avec une note",
      final: "version",
      started: "analyse lancée",
      previous_level: "niveau avant",
      new_level: "niveau après",
      level_before: "niveau avant",
      level_after: "niveau après",
      decision_before: "décision d’avant",
      added: "extraits ajoutés",
      interrupted: "interrompue",
      remote: "menée ailleurs",
      kept: "résultats gardés",
      // Fichier dans le format du document (anonymize {file, file_code}, export {ext}) / the same-format file.
      file: "fichier avec sa mise en page",
      file_code: "raison",
      ext: "extension",
      family: "famille de format",
    } as Record<string, string>,
    /** Codes d'erreur écrits au registre (src/gardien) / error codes written to the log. */
    codes: {
      analyzer_unavailable: "IA locale indisponible",
      analysis_failed: "analyse impossible",
      sections_failed: "passages en échec",
      rerun_failed: "nouvelle analyse sans résultat",
      interrupted: "interrompue",
      analysis_running: "analyse déjà en cours",
      unsupported_format: "format de fichier non pris en charge",
      document_too_large: "fichier trop volumineux",
      document_error: "document illisible",
      encrypted_document: "document protégé par un mot de passe",
      malicious_document: "document refusé (contenu suspect)",
      conversion_timeout: "lecture trop longue",
      anonymize_error: "masquage des identifiants impossible",
      invalid_settings: "réglages invalides",
      invalid_options: "options invalides",
      weaker_protection_refused: "protection plus faible refusée",
      file_unreadable: "fichier illisible",
      file_not_found: "fichier introuvable",
      network_path: "fichier sur un lecteur réseau",
      invalid_path: "chemin invalide",
      not_found: "document introuvable",
      not_ready: "document pas encore prêt",
      empty_text: "texte vide",
      text_too_large: "texte trop long",
      page_out_of_range: "page hors du document",
      shutting_down: "arrêt de l’application en cours",
      busy: "document occupé",
      invalid_decision: "décision invalide",
      invalid_format: "format d’export invalide",
      no_verified_excerpt: "aucun extrait vérifié",
      section_not_found: "passage introuvable",
      internal_error: "erreur interne",
      // Ajout : formats que Gardien lit par leur contenu (addendum A2) / import: formats read by their content.
      xml_spreadsheet: "classeur enregistré au format XML",
      legacy_office: "ancien format Office 97-2003",
      // Fichier dans le format du document (samefmt/errors.py, SPEC §4) / the same-format file.
      file_not_supported: "format sans fichier avec sa mise en page",
      file_disabled: "mise en page de ce format pas encore reprise",
      older_document: "document ajouté avant cette version",
      file_engine_version: "version du moteur de protection non prise en charge",
      file_kind_mismatch: "contenu différent de l’extension",
      file_positions: "identifiants impossibles à replacer dans le fichier",
      file_unchecked_text: "texte impossible à vérifier dans le fichier",
      file_incomplete_read: "tableur lu en partie seulement",
      file_residual: "texte masqué encore visible dans le fichier",
      file_structure: "contrôles de cohérence non passés",
      file_too_large: "fichier recréé trop volumineux",
      file_timeout: "création du fichier trop longue",
      file_sandbox: "processus isolé sans réponse",
      file_internal: "erreur interne pendant la création du fichier",
      // Création différée après « ready » (contrat « preparing ») / build deferred after "ready".
      file_preparing: "fichier encore en préparation",
      file_interrupted: "préparation du fichier interrompue (Gardien fermé)",
      // Exports (pipeline.py, server/app.py) / exports.
      file_unavailable: "fichier avec sa mise en page indisponible",
      file_final_failed: "version finale impossible à recréer dans ce format",
      final_changed: "version finale mise à jour entre-temps",
      docx_export_failed: "fichier Word impossible à créer",
      pdf_export_failed: "fichier PDF impossible à créer",
      export_write_failed: "enregistrement de l’export impossible",
    } as Record<string, string>,
    values: {
      yes: "oui",
      no: "non",
      state: {
        none: "pas d’analyse",
        queued: "en attente",
        running: "en cours",
        done: "terminée",
        partial: "incomplète",
        error: "en échec",
        unavailable: "IA locale absente",
        started: "lancé",
        cancelled: "interrompu",
      } as Record<string, string>,
      policy: {
        recommended: "recommandations",
        recommendations: "recommandations",
        all: "tout masquer",
        high_only: "risque élevé seulement",
        batch: "groupées",
      } as Record<string, string>,
      // « auto » : Claude n'a pas précisé la version (finale si une décision existe) / Claude did not say which.
      version: { protected: "protégée", final: "finale", auto: "par défaut" },
      // anonymize {file} : le fichier dans le format du document / the same-format file.
      file: { ready: "créé", unavailable: "indisponible", none: "sans objet", preparing: "en préparation" } as Record<string, string>,
      // file_build {family} (samefmt : familles de formats) / format families.
      family: {
        word: "Word",
        slides: "PowerPoint",
        odf_text: "Texte OpenDocument",
        odf_slides: "Présentation OpenDocument",
        sheet: "Classeur",
        delimited: "CSV ou TSV",
        values: "Classeur (valeurs seules)",
      } as Record<string, string>,
      // export {format} hors du menu texte (journal.ts) / export formats outside the text items.
      format: {
        file: "Même format que le document",
        docx: "Word, texte seul (.docx)",
        pdf: "PDF, texte seul (.pdf)",
      } as Record<string, string>,
      settingKeys: {
        mode: "façon de masquer",
        disable: "catégories laissées visibles",
        countries: "pays",
        always_mask: "toujours masquer",
        never_mask: "ne jamais masquer",
        model_key: "version du modèle",
        low_memory: "économie de mémoire",
        auto_analyze: "analyse automatique",
        keep_original: "garder l’original",
        retention_days: "durée de conservation",
        theme: "apparence",
        text_size: "taille du texte",
        language: "langue",
        onboarding_done: "premier lancement terminé",
      } as Record<string, string>,
    },
    deletedDoc: "document supprimé",
    emptyTitle: "Le registre est vide",
    emptyBody: "Chaque ajout, analyse, décision ou export s’inscrira ici, sans aucun contenu.",
  },

  settings: {
    title: "Réglages",
    sectionsLabel: "Rubriques des réglages",
    saved: "Réglage enregistré.",
    sections: {
      protection: "Protection",
      ai: "IA locale",
      privacy: "Confidentialité",
      display: "Affichage",
      claude: "Claude",
      about: "À propos",
    },
    protection: {
      lead: "Ce que le premier niveau masque. Les changements valent pour les prochains documents.",
      modeLegend: "Façon de masquer",
      modes: {
        fort: { title: "Fort", tag: "Recommandé", body: "Masque tout ce qu’il peut, codes et numéros internes compris." },
        essentiel: {
          title: "Essentiel",
          tag: "",
          body: "Masque les identifiants directs ; garde lisibles les codes, les boîtes partagées et les pseudonymes.",
        },
        personnalise: {
          title: "Personnalisé",
          tag: "",
          body: "Le mode fort, en laissant visibles les catégories que vous choisissez.",
        },
      },
      disableLegend: "Laisser visibles",
      disableHint: "Cochez ce qui ne doit pas être masqué.",
      disableNone: "La liste des catégories n’est pas disponible.",
      countriesLegend: "Pays des identifiants",
      countriesHint:
        "Les numéros propres à ces pays (sécurité sociale, TVA, téléphone…) sont reconnus. La France est toujours incluse.",
      countries: {
        FR: "France",
        BE: "Belgique",
        CH: "Suisse",
        DE: "Allemagne",
        ES: "Espagne",
        IT: "Italie",
        LU: "Luxembourg",
        MC: "Monaco",
        NL: "Pays-Bas",
        PT: "Portugal",
      } as Record<string, string>,
      alwaysLegend: "Toujours masquer",
      alwaysHint: "Des noms ou des mots propres à votre organisation, à masquer partout.",
      alwaysPlaceholder: "Ex. : Projet Hirondelle",
      typeLabel: "Balise",
      add: "Ajouter",
      remove: (term: string) => `Retirer « ${term} »`,
      neverLegend: "Ne jamais masquer",
      neverHint: "Des mots que le moteur prendrait à tort pour un nom : une marque, un lieu public…",
      neverPlaceholder: "Ex. : Saint-Malo",
      emptyList: "Aucun mot pour l’instant.",
    },
    ai: {
      lead: "Olala mini (OVHcloud, licence Apache 2.0) tourne sur cet ordinateur, sans Internet ni carte graphique. Elle ne lit que la version déjà protégée.",
      name: "Olala 1.0 mini",
      by: "OVHcloud · 7 milliards de paramètres, dont 1 milliard actifs",
      states: {
        missing_model: "Pas encore installée",
        missing_binary: "Moteur absent",
        stopped: "Installée, au repos",
        starting: "Démarrage…",
        ready: "Prête",
        error: "En erreur",
      } as Record<string, string>,
      file: "Fichier",
      size: "Taille",
      sha: "Empreinte",
      verified: "Empreinte SHA-256 vérifiée",
      notVerified: "Empreinte non vérifiée",
      checkingSha: "Vérification de l’empreinte en cours…",
      quantLegend: "Version du modèle",
      download: (size: string) => `Télécharger (${size})`,
      downloadOnce:
        "Une seule fois, depuis Hugging Face (OVHaiLLM). C’est la seule connexion à Internet de Gardien RGPD : elle apparaît dans les compteurs.",
      downloadOf: (a: string, b: string) => `${a} sur ${b}`,
      speed: (s: string) => `${s}/s`,
      eta: (t: string) => `encore ${t}`,
      verifying: "Vérification de l’empreinte…",
      done: "IA locale installée et vérifiée.",
      cancel: "Annuler",
      cancelled: "Téléchargement interrompu : il reprendra où il s’est arrêté.",
      failed: "Le téléchargement a échoué.",
      resume: "Reprendre",
      haveFile: "J’ai déjà le fichier…",
      // Contrat C16 : dossier dit par le serveur (models.dir) ; la phrase suivante, faite du dossier des données, reste
      // pour un serveur qui ne le dit pas. / C16: folder told by the server; the next sentence stays for an older one.
      haveFileBrowserModels: (dir: string) =>
        `Copiez le fichier .gguf dans le dossier des modèles (${dir}), puis relancez l’application.`,
      haveFileBrowser: (dir: string) =>
        `Copiez le fichier .gguf dans le dossier « models » de vos données (${dir}), puis relancez l’application.`,
      importStarted: "Vérification du fichier… L’IA locale sera installée si son empreinte est la bonne.",
      verifyingImport: "Vérification du fichier choisi…",
      importFailed: "L’import du fichier n’a pas abouti.",
      memoryLegend: "Économie de mémoire",
      memoryHint:
        "Utilise moins de mémoire, au prix d’une analyse plus lente. « Auto » l’active sous 12 Go de mémoire.",
      memory: { auto: "Auto", on: "Activée", off: "Désactivée" },
      autoLabel: "Analyser chaque nouveau document",
      autoHint: "Sinon, vous lancez l’analyse vous-même, depuis le document.",
      perfTitle: "Fonctionnement",
      threads: "Cœurs utilisés",
      parallel: "Passages en parallèle",
      ctx: "Contexte",
      tokens: (n: number) => `${fmtN(n)} jetons`,
      rss: "Mémoire utilisée (hors fichier du modèle)",
      start: "Démarrer",
      stop: "Arrêter",
      measureTitle: "Qualité mesurée",
      measureNone: "La qualité de l’IA locale n’est pas mesurée dans cette version de l’application.",
      measureHow: "Quand elle l’est, la mesure porte sur des passages fictifs annotés, publiés avec le code.",
      measure: (date: string, n: number | null, prompt: string | null) => {
        const on = n ? `, sur ${fmtN(n)} passages fictifs annotés` : "";
        const version = prompt ? ` (consignes ${prompt})` : "";
        return `Mesure du ${date}${on}${version}.`;
      },
      passageTitle: "Repérage des passages sensibles",
      passageHint:
        "Un passage compte comme repéré s’il porte au moins un signalement, même dans une autre catégorie que la bonne.",
      categoryTitle: "Bonne catégorie RGPD",
      categoryHint: "La catégorie signalée (santé, syndicat, finances…) est-elle la bonne ? Le F1 mêle oublis et erreurs.",
      categoryNone: "Cette mesure ne donne pas le résultat par catégorie.",
      precision: "Précision",
      recall: "Rappel",
      f1: "F1",
      fpr: "Fausses alertes sur les passages sans donnée sensible",
      microF1: "F1 micro (tous signalements)",
      macroF1: "F1 macro (moyenne des catégories)",
      maskRate: (p: string) => `Masquage conseillé à tort sur ${p} des passages sans donnée sensible.`,
      measureNote:
        "Évaluation indicative, sur un corpus fictif de passages courts écrits et annotés par un seul annotateur, l’assistant d’IA Claude, sans second annotateur : ces chiffres ne prédisent pas la qualité sur vos documents. L’IA peut oublier un passage ou en signaler un à tort.",
    },
    privacy: {
      lead: "Ce que l’application garde sur cet ordinateur, et combien de temps.",
      // Contrat C6 : ces réglages valent aussi pour les originaux déjà gardés (le serveur les applique aussitôt).
      // Contract C6: these settings also apply to originals already kept (the server applies them at once).
      appliesKept:
        "Ces deux réglages valent aussi pour les originaux déjà gardés. Sans « Garder l’original », ils sont tous effacés ; avec un délai plus court, leur date d’effacement est avancée et ceux qui l’ont dépassé sont effacés tout de suite. Avant tout effacement, l’application vous dit combien d’originaux sont concernés et vous demande de confirmer.",
      confirmTitle: "Effacer des originaux maintenant ?",
      erasedNow: (n: number) =>
        n < 2
          ? "1 original déjà gardé sera effacé maintenant."
          : `${fmtN(n)} originaux déjà gardés seront effacés maintenant.`,
      eraseAllUnknown: "Tous les originaux déjà gardés seront effacés maintenant.",
      eraseOlderUnknown: (d: string) =>
        `Les originaux gardés depuis plus longtemps que le nouveau délai (${d}) seront effacés maintenant.`,
      eraseAfter: "Seule la version protégée de ces documents restera. C’est irréversible.",
      confirmErase: "Effacer maintenant",
      existing: (n: number) =>
        n === 0
          ? "Aucun original n’est gardé en ce moment."
          : `${fmtN(n)} ${plural(n, "original chiffré est gardé", "originaux chiffrés sont gardés")} en ce moment.`,
      keepLabel: "Garder l’original, chiffré",
      keepHint:
        "Pour la vue « Original ». Il est chiffré avec votre session Windows. Sans lui, seule la version protégée est gardée.",
      retentionLegend: "Effacer les originaux après",
      retention: (d: number) => (d === 365 ? "1 an" : `${d} ${plural(d, "jour", "jours")}`),
      whereTitle: "Emplacement des données",
      portable: "Édition portable : les données sont à côté de l’application.",
      openFolder: "Ouvrir le dossier",
    },
    display: {
      lead: "Le confort de lecture.",
      themeLegend: "Apparence",
      theme: { system: "Comme Windows", light: "Clair", dark: "Sombre" },
      sizeLegend: "Taille du texte",
      size: { normal: "Normale", large: "Grande", xlarge: "Très grande" },
      preview: "Aperçu : [PERSONNE_1] a rendez-vous lundi avec [PERSONNE_2].",
      languageLegend: "Langue",
      language: { fr: "Français", en: "English" },
    },
    claude: {
      lead: "Claude peut travailler sur vos documents à partir de leur version protégée, qu’il demande à Gardien RGPD. Il est invité à ne jamais ouvrir l’original lui-même ; avec Claude Code, le garde-fou de GDPRGuardian peut l’en empêcher.",
      sendTitle: "Ce qui part chez Anthropic",
      send: "Si vous connectez Claude, les documents que vous lui confiez partent chez Anthropic dans leur version protégée : identifiants masqués, mais passages sensibles en clair tant que vous (ou Claude) ne les avez pas masqués. Sans Claude, rien ne quitte cet ordinateur.",
      personal:
        "Ce texte reste une donnée personnelle (pseudonymisée) : le confier à Anthropic relève de vos propres obligations RGPD. Masquez d’abord les passages sensibles, dans le document ou en demandant à Claude de le faire.",
      desktopTitle: "Claude Desktop",
      notFound: "Claude Desktop n’a pas été trouvé sur cet ordinateur.",
      connected: "Connecté",
      notConnected: "Pas connecté",
      stale: "À reconnecter",
      staleTag: "à reconnecter",
      staleBody:
        "L’application a été déplacée, ou son dossier de données a changé : Claude ne peut plus la lancer. Reconnectez-la pour mettre à jour la configuration de Claude Desktop.",
      reconnect: "Reconnecter",
      connect: "Connecter",
      disconnect: "Déconnecter",
      restart: "Quittez Claude Desktop puis relancez-le pour que le changement prenne effet.",
      config: "Fichier de configuration",
      codeTitle: "Claude Code",
      codeHint: "Collez cette commande dans un terminal :",
      copyCommand: "Copier la commande",
      copiedCommand: "Commande copiée.",
      honest:
        "Les signalements de sens restent indicatifs, y compris pour Claude ; vous restez responsable de ce que vous lui confiez.",
    },
    about: {
      lead: "Versions, licences et limites.",
      versionsTitle: "Versions",
      app: "Application",
      engine: "Moteur GDPRGuardian",
      native: "Cœur natif",
      nativeOn: "actif",
      nativeOff: "absent",
      model: "Modèle",
      sha: "Empreinte du modèle",
      fork: "Moteur llama.cpp (fork d’OVHai)",
      prompt: "Version des consignes",
      taxonomy: "Version de la liste des catégories",
      creditsTitle: "Logiciels libres utilisés",
      credits: [
        { name: "GDPRGuardian", license: "MIT", role: "moteur de masquage des identifiants" },
        { name: "Olala 1.0 mini (OVHcloud)", license: "Apache 2.0 + NOTICE", role: "IA locale d’analyse du sens" },
        { name: "llama.cpp, fork d’OVHai", license: "MIT", role: "exécution de l’IA sur le processeur" },
        { name: "Red Hat Text et Red Hat Mono", license: "SIL OFL 1.1", role: "polices GR Sans et GR Mono (sous-ensembles)" },
        { name: "Lucide", license: "ISC", role: "icônes" },
        { name: "React", license: "MIT", role: "interface" },
      ],
      disclaimerTitle: "Limites",
      disclaimer:
        "Gardien RGPD Local est un outil expérimental, fourni sans garantie. C’est une première barrière, pas une certification : le résultat peut encore permettre de reconnaître quelqu’un. Relisez-le ; vous restez responsable de son usage.",
      pseudoTitle: "Pseudonymisation, pas anonymisation",
      pseudo:
        "Les identifiants directs sont remplacés par des balises ; le texte produit ne contient aucune table de correspondance. Au sens du RGPD, c’est une pseudonymisation, pas une anonymisation : des détails de contexte peuvent encore permettre de reconnaître quelqu’un, et l’original reste chiffré sur cet ordinateur pendant la durée de conservation choisie. Traitez le résultat comme des données personnelles.",
      license: "Code source sous licence MIT.",
    },
  },

  help: {
    title: "Aide",
    lead: "Les réponses aux questions fréquentes, et un moyen simple de nous écrire.",
    faqTitle: "Questions fréquentes",
    faq: [
      {
        q: "Mes documents partent-ils sur Internet ?",
        a: [
          "Non, sauf si vous connectez Claude. La lecture, le masquage et l’analyse par l’IA locale se font sur cet ordinateur.",
          "Une garde réseau, installée dans chaque processus Python de l’application, y compris ceux qui convertissent les documents, refuse les connexions et les résolutions de nom vers l’extérieur. Le moteur d’IA (llama-server, programme natif) contient du code de téléchargement de llama.cpp, mais l’application le lance hors ligne (--offline), sans adresse de modèle distant, et il n’écoute que 127.0.0.1. L’affichage (WebView2 de Microsoft Edge) est un composant de Windows qui a son propre trafic, sans accès à vos documents. Les compteurs sont visibles en bas à gauche.",
          "Seule connexion de Gardien RGPD, si vous la demandez : le téléchargement unique de l’IA locale (6 Go, depuis Hugging Face).",
          "Si vous connectez Claude, les documents que vous lui confiez partent chez Anthropic dans leur version protégée : identifiants masqués, mais passages sensibles en clair tant que vous (ou Claude) ne les avez pas masqués. Sans Claude, rien ne quitte cet ordinateur.",
        ],
      },
      {
        q: "Que veut dire [PERSONNE_1] ?",
        a: [
          "C’est une balise : elle remplace un nom. Le même nom garde la même balise dans tout le document, pour que le texte reste compréhensible : « [PERSONNE_1] écrit à [PERSONNE_2] ».",
          "Le texte produit ne contient aucune table de correspondance. Au sens du RGPD, c’est une pseudonymisation, pas une anonymisation : des détails de contexte peuvent encore permettre de reconnaître quelqu’un, et l’original reste chiffré sur cet ordinateur pendant la durée de conservation choisie. Traitez le résultat comme des données personnelles.",
        ],
      },
      {
        q: "L’IA peut-elle se tromper ?",
        a: [
          "Oui. L’IA locale donne une évaluation indicative : elle peut oublier un passage sensible, ou en signaler un qui ne l’est pas. C’est pourquoi vous décidez de chaque masquage, et pourquoi relire reste indispensable.",
          "Gardien RGPD est une première barrière, pas une certification : vous restez responsable de ce que vous partagez.",
        ],
      },
      {
        q: "Quelle différence entre les deux niveaux ?",
        a: [
          "Le premier niveau masque les identifiants directs (noms, e-mails, numéros, adresses…) avec des règles fixes : même résultat à chaque fois, une raison pour chaque balise.",
          "Le second, l’IA locale, lit la version déjà protégée et repère ce qui est sensible par le sens : santé, opinions, religion, syndicat, infractions, situation financière… Elle signale ; c’est vous qui décidez.",
        ],
      },
      {
        q: "Comment effacer mes documents ?",
        a: [
          "Dans « Mes documents », la corbeille à droite d’un document l’efface ; « Tout effacer » vide toute la bibliothèque. Les fichiers sont écrasés, puis supprimés.",
          "Chaque original chiffré s’efface aussi de lui-même au bout du délai choisi dans Réglages › Confidentialité, compté depuis son ajout. Ce réglage vaut aussi pour les originaux déjà gardés : raccourcir le délai, ou désactiver « Garder l’original », peut en effacer tout de suite. L’application dit alors combien et demande de confirmer.",
        ],
      },
      {
        q: "Puis-je récupérer mon document dans son format, Word ou Excel ?",
        a: [
          "Oui, pour un document Word, Excel, PowerPoint ou OpenDocument, et pour un tableau CSV : le menu « Exporter » propose le fichier dans son format, avec la même mise en page. Il contient la version protégée, ou la version finale une fois vos décisions prises. Ce fichier se prépare juste après la lecture du document : pour un grand classeur, comptez quelques secondes, pendant lesquelles le menu affiche « Préparation du fichier… ».",
          "Pour protéger les données, ce fichier ne reprend pas les images, les commentaires, l’auteur, certaines polices et les autres propriétés du fichier, ni ce que Gardien RGPD n’a pas lu (du texte caché, par exemple). Une police dont le nom reprend une donnée masquée est remplacée par une police courante. Le menu dit ce qui a été retiré.",
          "Pour un PDF, une page web ou un e-mail, la mise en page ne peut pas être reprise : « Exporter » propose un Word (.docx) et un PDF (.pdf) en texte seul. Le PDF en texte seul est aussi proposé pour tous les autres documents.",
          "Si le fichier dans son format n’a pas pu être vérifié, il n’est pas proposé et le menu dit pourquoi ; les autres exports restent possibles.",
        ],
      },
      {
        q: "Puis-je utiliser Gardien RGPD avec Claude ?",
        a: [
          "Oui. Une fois connecté (Réglages › Claude), Claude demande à Gardien RGPD la version protégée d’un document plutôt que l’original, qu’il est invité à ne jamais ouvrir lui-même.",
          "Les documents que vous lui confiez partent alors chez Anthropic dans cette version protégée : identifiants masqués, mais passages sensibles en clair tant que vous (ou Claude) ne les avez pas masqués. C’est encore une donnée personnelle (pseudonymisée).",
        ],
      },
    ],
    writeTitle: "Nous écrire",
    writeLead:
      "Votre message est vérifié ici, sur cet ordinateur. Puis votre navigateur ouvre la page GitHub avec le texte dans son adresse : le texte part alors chez github.com, mais il ne devient public que si vous l’envoyez.",
    cards: {
      evolution: { title: "Proposer une idée", body: "Une fonction qui vous manque, une amélioration." },
      performance: { title: "Signaler une lenteur", body: "Un document trop long à traiter, une attente anormale." },
      detection: { title: "Un identifiant mal traité", body: "Un nom resté visible, ou un mot masqué à tort." },
      autre: { title: "Autre problème", body: "Une erreur, un comportement inattendu." },
    } as Record<string, { title: string; body: string }>,
    securityTitle: "Une faille de sécurité ?",
    securityBody: "Signalez-la en privé, jamais dans un message public.",
    securityButton: "Signaler en privé",
  },
  feedback: {
    back: "Aide",
    noticeTitle: "Données fictives uniquement",
    notice:
      "Un message sur GitHub est public et permanent. N’y mettez jamais un vrai nom, un vrai numéro ou un vrai document : inventez des valeurs de même forme.",
    pickOnGithub: (label: string, option: string) =>
      `Sur GitHub, dans « ${label} », choisissez « ${option} ».`,
    pickYours: (label: string) => `Sur GitHub, dans « ${label} », choisissez la même réponse.`,
    tickOnGithub: "Sur GitHub, cochez aussi cette case.",
    check: "Vérifier mon message",
    checking: "Vérification sur cet ordinateur…",
    cleanTitle: "Rien de personnel repéré",
    cleanBody: "Le moteur n’a trouvé aucune donnée personnelle. Relisez quand même avant d’envoyer.",
    foundTitle: (n: number) =>
      `${fmtN(n)} ${plural(n, "élément ressemble", "éléments ressemblent")} à des données personnelles`,
    foundField: (label: string, n: number) => `${label} : ${fmtN(n)}`,
    invented: "Mes exemples sont inventés : continuer",
    foundBody: "Remplacez-les par des balises, ou modifiez votre texte, puis vérifiez à nouveau.",
    preview: "Aperçu après remplacement",
    replace: "Remplacer par des balises",
    replaced: "Remplacé par des balises.",
    open: "Ouvrir sur GitHub",
    copy: "Copier le texte",
    copied: "Texte copié : collez-le dans la page GitHub.",
    opened:
      "La page GitHub s’ouvre dans votre navigateur : votre texte est déjà parti chez github.com, mais il ne devient public que si vous l’envoyez.",
    githubNoticeTitle: "Avant d’ouvrir GitHub",
    // Repli si le serveur ne donne pas son avertissement (feedback.GITHUB_NOTICE) / fallback for an older server.
    githubNotice:
      "Le texte de votre message est placé dans l’adresse de la page GitHub : votre navigateur l’envoie à github.com dès que la page s’ouvre, et le garde dans son historique. Il ne devient public que si vous l’envoyez.",
    truncated:
      "Votre message est trop long pour l’adresse : il a été raccourci. Copiez le texte complet et collez-le dans la page GitHub.",
    account: "Il faut un compte GitHub (gratuit) pour envoyer le message.",
    missing: (label: string) => `Remplissez « ${label} ».`,
    stepWrite: "Écrire",
    stepCheck: "Vérifier",
    stepSend: "Envoyer",
    edited: "Le texte a changé : vérifiez-le à nouveau.",
    loadFailed: "Les formulaires n’ont pas pu être chargés.",
  },
  onboarding: {
    label: "Premier lancement",
    step: (n: number, total: number) => `Étape ${n} sur ${total}`,
    s1Title: "Bienvenue dans Gardien RGPD",
    s1Lead: "Avant de partager un document, Gardien RGPD le protège en trois temps.",
    s1Points: [
      "Il remplace les noms, adresses et numéros par des balises comme [PERSONNE_1].",
      "Il repère, par leur sens, les passages sensibles : santé, opinions, infractions…",
      "Vous décidez de ce qui est masqué, puis vous exportez.",
    ],
    s2Title: "Gardien RGPD travaille hors ligne",
    s2Lead:
      "Gardien RGPD n’envoie pas vos documents : l’application refuse les connexions vers Internet. Vérifiez-le quand vous voulez :",
    s2Note: "Seule exception, si vous la demandez : le téléchargement unique de l’IA locale.",
    s2Claude:
      "Si vous connectez Claude plus tard, les documents que vous lui confiez partiront chez Anthropic, dans leur version protégée (Réglages › Claude).",
    s3Title: "Installer l’IA locale",
    s3Lead:
      "Pour repérer les passages sensibles, Gardien RGPD utilise Olala mini, une IA d’OVHcloud qui tourne sur cet ordinateur.",
    s3Size: (size: string) => `${size} à télécharger, une seule fois.`,
    s3Installed: "L’IA locale est déjà installée : tout est prêt.",
    install: "Installer maintenant",
    later: "Plus tard",
    laterNote: "Le masquage des identifiants fonctionne déjà sans elle. Vous pourrez l’installer depuis les Réglages.",
    next: "Continuer",
    back: "Retour",
    finish: "Commencer",
  },
  errors: {
    loadFailed: "Impossible de charger ces informations.",
  },
};

export type Dict = typeof fr;

/** « a, b et c » / joins a French list. */
export function joinFr(parts: string[]): string {
  if (parts.length <= 1) return parts[0] ?? "";
  return `${parts.slice(0, -1).join(", ")} et ${parts[parts.length - 1]}`;
}
