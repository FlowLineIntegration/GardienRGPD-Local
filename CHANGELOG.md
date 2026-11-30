# Journal des versions / Changelog

Format : une section par version, la plus récente en haut ; les changements de taxonomie ou d'invite y figurent
toujours, avec la mesure qui les suit. Format: one section per version, newest first; taxonomy or prompt changes are
always listed, with the measurement that follows them.

## 1.0.0

Première version publique / first public release.

Aucune version n'a été distribuée avant celle-ci. Les entrées ci-dessous décrivent la version 1.0.0 et notent aussi
des corrections faites pendant son développement, avant toute publication : quand une entrée dit « avant », « n'est
plus » ou « au lieu de », elle compare à une version de développement, et aucune version publiée n'a eu ces défauts.
No version was distributed before this one. The entries below describe version 1.0.0 and also record corrections
made during its development, before any release: when an entry says "before", "no longer" or "instead of", it
compares with a development build, and no published version ever had these problems.

**FR.**
- Application Windows (`GardienRGPD.exe`) : accueil avec dépôt de documents, bibliothèque, vue document avec versions
  protégée, originale et finale, bilan et cartes de décision, registre exportable, réglages, aide et centre de
  signalement, premier lancement en trois étapes ; interface en français et en anglais, grands caractères, thème clair
  ou sombre.
- Premier niveau : moteur GDPRGuardian 1.0.2 (roues officielles, noyau Rust), modes fort, essentiel et personnalisé,
  pays, mots toujours ou jamais masqués ; PDF, Word, PowerPoint, OpenDocument, RTF, HTML, courriels, texte, tableurs.
- Second niveau, étage LLM gouverné : Olala 1.0 mini (OVHcloud, Apache 2.0) en local par le fork llama.cpp d'OVHai,
  processeur seul ; taxonomie fermée de 15 catégories (version 1.0) ; invite `risque-1.1` : catégories nommées en
  clair pour le modèle et ramenées à leur code par le code, ordre extrait → raison → catégorie imposé par la grammaire,
  neuf exemples rendus comme de vrais échanges (dont un à deux catégories) ; extraits vérifiés par le code, niveaux
  fixés par une politique publique, filet lexical, décision humaine. L'invite a été réglée (depuis `risque-1.0`)
  uniquement sur un jeu de mise au point séparé, `eval/mise_au_point.jsonl` (96 passages fictifs écrits à part), puis
  mesurée sur le corpus d'évaluation : voir le README, « Scores mesurés ». Les mesures de `risque-1.0` restent dans
  `benchmarks/`, pour l'historique.
- Décisions stables : une décision fige ce qu'elle masque. « Masquer l'extrait » ne fait que grandir : un extrait
  vérifié qu'une analyse trouve ensuite dans le même passage est masqué aussi, rien de masqué ne réapparaît (registre
  `decision_extended`) ; « Garder » est rouvert si le niveau monte (`decision_reopened`). Une analyse arrêtée,
  interrompue ou en partie en échec est dite « partielle » et se reprend là où il manque des passages ; « Tout
  réanalyser » relit tout ; une nouvelle analyse qui échoue garde les résultats précédents et le dit ; « Appliquer les
  recommandations » n'est possible qu'une fois l'analyse terminée.
- Serveur MCP (`GardienRGPD-mcp.exe`) pour Claude Desktop et Claude Code : 7 outils ; Claude reçoit la version
  protégée et il est invité à ne pas lire l'original. Les documents confiés à Claude partent chez Anthropic dans leur
  version protégée : identifiants masqués, mais passages sensibles en clair tant qu'ils ne sont pas masqués ; chaque
  page le dit. La version finale est toujours servie dès qu'une décision existe ; l'évaluation rendue à Claude ne
  répète rien de ce que la version finale masque ; les options d'un appel ne peuvent que renforcer la protection ;
  titres, extraits et raisons arrivent dans des blocs de données encadrés ; un titre qui répète un texte masqué dans
  la version finale devient « document », dans `list_documents` comme dans les pages et les évaluations. Une
  connexion à Claude Desktop devenue invalide (application déplacée) s'affiche « À reconnecter ».
- Réglages › Claude propose « Reconnecter » dès qu'une configuration de Claude Desktop est périmée, même si une autre
  est encore connectée.
- Le résultat est une pseudonymisation (RGPD, art. 4, point 5), pas une anonymisation : il reste une donnée
  personnelle. Le rapport RGPD le dit, dit où est l'original, et chaque retrait d'un extrait y donne sa vraie raison
  (un extrait encore en clair n'est jamais dit masqué) ; le niveau faible s'appelle « Risque faible ».
- Garde réseau dans chaque processus Python de l'application, processus de conversion compris (connexions, UDP,
  résolutions de nom, asyncio, crochet d'audit), compteurs visibles ; `llama-server` lancé hors ligne (`--offline`) et
  compilé sans HTTPS, son code de téléchargement présent mais jamais atteint ; bibliothèque chiffrée par DPAPI ; registre
  sans contenu.
- Conservation des originaux : la durée choisie et « Garder l’original, chiffré » valent aussi pour les originaux déjà
  gardés (limitation de la conservation) ; l'application dit d'abord combien seraient effacés et demande confirmation.
- Sécurité locale : cookie de session propre au port ; chaque connexion à l'interface doit venir du compte Windows de
  l'utilisateur ; la fenêtre annule toute navigation hors de l'application et son pont natif se limite à quatre
  fonctions ; le dossier des données est créé avec des droits réservés à l'utilisateur et à SYSTEM (DACL protégée ;
  sur FAT ou exFAT, impossible : Réglages › Confidentialité l'affiche et le journal le note) ; un contenu non chiffré
  déposé dans le coffre est refusé.
- Édition portable : le modèle est rangé dans `models`, à côté de `GardienRGPD.exe`, hors du dossier `donnees`. Sur
  un support NTFS, ce dossier reste réservé au compte qui l'a créé : un autre compte ne peut pas se servir de la clé
  telle quelle et reçoit au démarrage un message qui dit quoi faire (`data_dir_denied`), jamais un plantage. Pour
  repartir de zéro, il copie l'application sans `donnees`, et `models` vient avec la copie, sans second
  téléchargement. Sur FAT ou exFAT, l'application démarre, mais les documents enregistrés sous un autre compte ne se
  déchiffrent pas.
- Dans un navigateur ordinaire, « J’ai déjà le fichier… » indique le dossier où copier le modèle, celui où
  l'application le range vraiment (`models` à côté de `GardienRGPD.exe` en édition portable).
- Interface : un ajout de plusieurs fichiers donne la raison de chaque refus, et un chemin refusé (sur un lecteur
  réseau, par exemple) n'empêche pas d'ajouter les autres ; le registre nomme l'issue d'une analyse (« Analyse en
  échec », « Analyse incomplète »…) au lieu de « Analyse terminée ».
- Registre : une analyse en échec qui garde des résultats déjà obtenus s'appelle « Analyse en échec (résultats déjà
  obtenus gardés) », une nouvelle analyse sans résultat « Nouvelle analyse sans résultat (résultats précédents
  gardés) ». Une analyse arrêtée ou interrompue garde son nom (« Analyse arrêtée », « Analyse interrompue
  (application fermée) ») même quand sa nouvelle lecture n'a rien donné : la raison est dans les détails.
- L'avertissement des tableurs dit « identifiants masqués cellule par cellule » et que la vue « Original » n'existe
  pas pour ce format.
- Tableurs : l'écran Document n'offre plus la vue « Original », qui n'existe pas pour ce format, au lieu d'y afficher
  « L’original n’est pas conservé », qui renvoyait à un réglage. Un avertissement écrit en deux langues (« fr / en »)
  s'affiche dans la langue de l'interface, et dans la langue du rapport exporté.
- Notes de lecture en clair : les remarques du moteur sur un tableur, un PDF ou un courriel sont réécrites en phrases
  simples (« Feuilles cachées non lues : 1 ; elles ne figurent pas dans la version protégée », « Formules : la version
  protégée montre la dernière valeur enregistrée dans le fichier », « Pages scannées non lues : 2… ») au lieu de
  termes de développeur (« include_hidden=True », « valeurs en cache seulement »), à l'écran, dans le rapport et pour
  Claude, aussi pour les documents déjà enregistrés.
- Listes de mots d'un autre compte : un `words.bin` illisible déjà mis de côté n'est jamais remplacé par un second
  (`words.unreadable-2.bin`…) ni gardé deux fois ; si la mise de côté est impossible, rien n'est enregistré et un
  message le dit. Sur une clé partagée par deux comptes, chacun retrouve ses propres listes gardées à part.
- Réglages, mode personnalisé : les cases à cocher envoient enfin les catégories que le moteur connaît (« Noms de
  personnes », « Adresses e-mail »…) ; avant, le serveur refusait chaque case. La France est toujours incluse dans les
  pays, comme l'écran le disait.
- Les modes essentiel et personnalisé disent en clair ce qui reste visible (« Mode personnalisé : restent visibles
  noms de personnes ; attention, les noms de personnes ne sont pas masqués »), au lieu d'une phrase coupée.
- Ligne de commande : `analyze --json` écrit du JSON en ASCII, sans perte et valide sur toute console.
- Ligne de commande : une sortie redirigée vers un fichier écrit l'espace fine des textes français comme une espace
  ordinaire, au lieu d'un code illisible.
- Textes : les messages en français de l'application (catégories, formulaires « Nous écrire », réglages) prennent
  l'apostrophe typographique ’.
- Textes : l'accueil dit « Exporter la version finale » et « Le masquage et l’analyse se font sur cet ordinateur,
  sans Internet. » ; la note de mesure nomme l'unique annotateur du corpus, l'assistant d'IA Claude ; la ligne de
  commande et la garde réseau disent que l'application fonctionne sans Internet.
- Lecteurs réseau : un fichier choisi sur un partage ou un lecteur réseau (lecteurs mappés compris) est refusé sans
  que le partage soit contacté, avec un message qui dit quoi faire : le copier sur l'ordinateur, ou le glisser dans la
  fenêtre (un fichier glissé fonctionne) ; les boîtes « Ouvrir » et « Enregistrer sous » démarrent dans un dossier
  local.
- Corpus d'évaluation fictif de 160 passages, écrit et annoté par un seul annotateur, l'assistant d'IA Claude, et
  méthode de mesure publiés ; une mesure n'est publiée dans l'application que si elle est complète, faite avec l'invite
  livrée et sans plus de 5 % de passages en échec.
- Construction : `tools/build.ps1` (interface, moteur local, PyInstaller, licences de tous les composants livrés,
  contrôle des chemins du poste de construction, test de fumée, zip et empreinte), édition hors ligne avec
  `-WithModel`, CI GitHub Actions (étiquette vérifiée contre la version). Sources et outils épinglés ; la construction
  n'est pas reproductible au bit près.
- Export dans le format du document : un .docx redevient un .docx, un .xlsx un .xlsx, un .pptx un .pptx (et .odt,
  .ods, .odp, .csv), avec la même mise en page ; images, commentaires, propriétés du fichier et tout ce que Gardien n'a
  pas lu sont retirés. PDF, RTF, HTML et courriels : « Word (.docx) » en texte seul.
- Le fichier est la version protégée, ou la version finale une fois vos décisions prises ; il est préparé juste après
  la lecture du document, en arrière-plan, dans le processus isolé, et gardé chiffré avec le document, jamais
  l'original. Un ancien classeur .xls ou .xlsb
  donne un .xlsx des seules valeurs. Le menu Exporter dit ce que le fichier ne reprend pas, ou pourquoi il manque
  (« Fichier avec sa mise en page indisponible »), après les décisions en attente ; au moindre doute, le fichier
  n'est pas proposé et les exports en texte restent. Le nom proposé par « Enregistrer sous » vient du titre public
  (« document » s'il répète un texte masqué), comme celui du serveur.
- « PDF (.pdf) » pour tout document qui a du texte : un nouveau PDF en texte seul, à lire ou à imprimer, fait de la
  version protégée ou finale, avec la police de Windows embarquée (texte sélectionnable, caractères français gardés) ;
  la mise en page d'origine n'est pas reprise, et ce n'est pas un PDF/A.
- Fichier dans son format, listes de ce qui est gardé : dans chaque format, les parties, les éléments et les
  attributs du fichier recréé viennent d'une liste de ce qui est gardé ; tout le reste est retiré. Chaque valeur
  d'attribut qui reste est comparée aux valeurs masquées (sauf un mot que la norme du format écrit elle-même, comme
  une couleur nommée ou le « page » d'un saut de page ; nombres, codes de langue et couleurs sont comparés aussi), et
  une correspondance refuse le fichier (les exports en texte restent). Le titre du document (souvent le nom du
  fichier), repris dans le PDF en texte seul, le rapport et les noms des fichiers exportés, est recomposé depuis le
  nom du fichier et comparé aux valeurs masquées : chaque valeur masquée qu'il répète y est remplacée par sa balise
  (« Signalement [PERSONNE_1].pdf »), et, pour une personne, chacun des mots de son nom aussi : « Entretien
  Vauquelinard.pdf » devient « Entretien [PERSONNE_1].pdf » quand le texte ne dit que « M. Julien Vauquelinard », et
  « Planning Hugo Martin-Leclerc.xlsx » ne garde plus « -Leclerc ». Un nom qui n'est que dans le titre prend le numéro
  suivant ceux du texte, jamais la balise d'une autre personne ; au moindre doute, le titre devient « document ».
  Le fichier d'un document ajouté par une version de développement de Gardien n'est pas proposé (« Document ajouté
  avant cette version de Gardien ») : ajoutez de nouveau le document.
- « Préparation du fichier… » : le fichier dans son format se prépare après la lecture du document, en arrière-plan,
  un fichier à la fois ; le document est prêt sans l'attendre (un classeur de 20 000 lignes prenait 14,4 s à ajouter
  au lieu de 3,4 s quand ce fichier était construit pendant l'ajout). Le menu Exporter montre alors l'élément grisé,
  avec une roue, et se met à jour tout seul. Si Gardien est fermé avant la fin, le menu le dit (« La préparation du
  fichier a été interrompue (Gardien a été fermé). ») ; le Word et le PDF en texte seul restent.
- Export en cours : l'Exporter du document reste grisé jusqu'à la fin et « Création du fichier… » s'affiche ; un
  second clic ne relance rien. Si la version finale ne peut pas être recréée dans le format du document, le message
  ne nomme que des exports du menu et propose d'un clic « Word (.docx), texte seul ».
- Word : les symboles insérés (cases ☐ et flèches des formulaires) et les champs simples (champs de fusion) gardent
  leur texte dans le fichier recréé, au lieu d'être retirés comme « non lus ». Un pied de page qui ne contient qu'un
  numéro de page garde ce numéro automatique, et masquer un passage voisin n'empêche plus l'export de la version
  finale en .docx.
- Présentations OpenDocument (.odp) : les tableaux sont gardés, en texte, au lieu d'être remplacés par « [image
  retirée] ».
- Un .pps ou un .pot qui contient en réalité un diaporama ou un modèle récent (.ppsx, .potx) est lu comme tel, au
  lieu d'être refusé comme « illisible ou endommagé ».
- Classeur Excel binaire (.xlsb) : son fichier dans son format est un .xlsx des seules valeurs des cellules, comme
  pour un .xls, et le menu Exporter le dit (« Valeurs des cellules seulement »). Pour un tel classeur de valeurs, la
  note du menu nomme aussi ce que le moteur n'a pas repris (feuilles cachées, commentaires, formules…) et « la mise en
  forme (styles, largeurs de colonnes, cellules fusionnées) ».
- Ajout lu d'après le contenu : une page web ou un classeur XML enregistré en .xls ou .csv n'est plus lu comme un
  tableur (son balisage, ses scripts et le nom de son auteur pouvaient passer dans la version protégée) : la page est
  lue comme une page web, le classeur XML (Excel 2003, OpenDocument « plat », .fods) est refusé avec un message qui
  dit quoi faire. Les .doc, .dot, .ppt, .pps et .pot sont acceptés : un RTF ou une page web enregistrés ainsi sont
  lus, un vrai Word ou PowerPoint 97-2003 est refusé avec un message qui dit comment l'enregistrer en .docx ou .pptx.
  Les modèles OpenDocument .ots et .otg sont acceptés. Le registre nomme ces raisons. Une page web qui commence par
  une ligne de texte (« Export du 03/03/2026 »), par un second BOM ou par un caractère invisible est elle aussi lue
  comme une page web, son texte de tête compris ; une page qui déclare l'espace de noms du tableur Excel n'est plus
  refusée comme classeur XML.
- Nom de famille en gras ou en italique (« Mme Camille **PETIT** », une convention courante dans Word) : il est
  désormais masqué avec le prénom ; seul le prénom l'était, le nom restait en clair dans la version protégée et chaque
  export. La mise en forme reste, autour de la balise.
- Commentaires des présentations LibreOffice (Impress, Draw) : ils ne sont plus lus comme du texte de la diapositive
  (ils passaient dans la version protégée et les exports en texte) ; ils sont retirés et comptés comme les autres
  commentaires. Le contenu d'un champ masqué d'un texte OpenDocument n'est plus lu non plus.
- Claude : `anonymize_file` attend aussi le fichier dans son format, dans le même délai de 20 s, et la fin de la
  session laisse finir les fichiers en préparation au lieu de les abandonner, tant que le client attend la fin du
  serveur. Un fichier qui n'a pas pu être
  enregistré (disque plein) est dit « indisponible » avec sa raison, jamais « interrompu (Gardien a été fermé) ». Le
  registre note l'issue de chaque préparation (« Préparation du fichier avec sa mise en page » : famille de format,
  extension, créé ou indisponible, raison), jamais aucun contenu.
- Polices du fichier dans son format : les noms de polices sont désormais comparés aux valeurs masquées dans tous les
  formats, Word et PowerPoint compris. Une police dont le nom montre une valeur masquée (la police « Marianne », quand
  ce prénom est masqué) est remplacée partout dans le fichier par une police courante, Calibri pour Word, PowerPoint et
  Excel, Liberation Sans pour OpenDocument, au lieu de faire refuser le fichier ; le menu Exporter le compte avec les
  propriétés (« l’auteur, certaines polices et les autres propriétés du fichier »). Les autres polices restent. Les
  noms du thème (Word, PowerPoint, Excel) deviennent « Office » au lieu de faire refuser le fichier.
- Réglages invisibles du fichier : une valeur d'attribut n'échappe à la comparaison aux valeurs masquées que si elle
  est un mot que la norme du format écrit elle-même à cette place (couleur nommée, mot énuméré) ; nombres, codes de
  langue et couleurs sont comparés aussi, et une couleur ou un code de langue qui n'a pas sa forme est retiré. Un mot
  de la norme écrit comme elle l'écrit n'est plus comparé : un nom de famille « Page » ne fait plus refuser un Word
  qui contient un saut de page.
- Tableurs : un classeur dont la mise en page garderait une valeur masquée donne le .xlsx des seules valeurs des
  cellules, au lieu de n'offrir aucun fichier dans son format. Les mots d'unité des formats de nombre (« 15 jours »,
  « N° 1234 », « 12 personnes ») restent, au lieu d'être retirés et comptés comme du texte non lu.
- Word : un groupe de zones de texte garde ses zones, en texte (seules ses images partent), au lieu d'être remplacé
  par « [objet retiré] » ; les marques de conflit de la coédition partent avec leur contenu, comme le convertisseur les
  lit, et comptent parmi les modifications suivies ; la puce « o » d'une liste reste « o ». Dans Word, PowerPoint et
  OpenDocument, une ponctuation seule (le « . » après un appel de note) n'est jamais traitée comme un texte à part :
  elle reste telle quelle.
- Version finale dans son format : « Masquer le passage » ne s'étend plus à un texte court répété ailleurs (« Oui »,
  un pied de page, une formule de fin) que la version finale montre encore en clair. Quand tout un paragraphe devient
  une balise, ses numéros de page automatiques partent avec lui (« Page 1 sur 3 » ne reste plus collé à la balise), et
  les mots d'un champ automatique ne restent jamais ; un paragraphe qui n'est qu'un numéro de page reste automatique.
- Fichier dans son format, listes resserrées : du texte que Gardien n'avait pas lu pouvait encore passer par certains
  endroits du fichier ; il est désormais retiré, ou le fichier refusé. Dans Word et PowerPoint, chaque partie est
  écrite avec les seules déclarations d'espaces de noms de la norme, et les attributs inconnus et le texte placé hors
  des textes lus partent ; le texte affiché d'un numéro de page dans une note devient un numéro neutre. Dans les
  tableurs, le texte placé hors des cellules et les propriétés du texte enrichi sont vérifiés. Dans OpenDocument, les
  attributs qui peuvent porter du texte libre sont ramenés à leur grammaire, et les nombres qu'ils contiennent sont
  comparés aux valeurs masquées.
- Titre du document : un nom de famille reste masqué dans le titre quand une cellule nomme plusieurs personnes (« Julien
  Vauquelinard, Zéphyrine Ballandier », « A / B ») ou un nom et son téléphone (« Julien Vauquelinard (06…) »), quand
  le nom est collé à un autre mot du nom du fichier (« JulienVauquelinard.docx », « CR-VauquelinardJ.docx »,
  « Vauquelinard2026 »), et quand les balises du moteur ne se relient pas à ses positions (un commentaire HTML qui
  nomme la personne dans une note .md) : le titre devient alors « document ». Un prénom du titre qui n'est pas celui
  du texte (« Dossier Léa Vauquelinard.docx » quand le texte ne nomme que M. Julien Vauquelinard) prend un nouveau
  numéro, plus la balise de l'autre personne. La vérification du titre d'un classeur de 60 000 lignes nommé d'après
  une personne prend environ une seconde au lieu de 3 à 4 ; le repli des longs textes est plus rapide partout.
- Ajout lu d'après le contenu : un pouce isolé dans la ligne de tête (« écrans 24" ») ne fait plus lire une page web
  enregistrée en .csv ou .xls comme un tableur ; un TSV ou un CSV dont la première colonne tient un corps de message
  HTML ou une charge XML reste un tableau (toutes ses lignes lues, au lieu de s'arrêter au premier </html> ou d'être
  refusé), comme un CSV dont une cellule entre guillemets commence par <table>.
- Version protégée : un prénom et un nom en gras chacun (« **Camille** **Vauquelinard** ») donnent « **[PERSONNE_1]** »,
  plus « ****[PERSONNE_1]**** » que le Word et le PDF en texte seul imprimaient tels quels.
- Claude : quand le client met fin au serveur pendant la préparation du fichier (la bibliothèque MCP le tue 2 s après
  la fin de la session), la préparation perdue est inscrite au registre (« interrompue ») à la première lecture du
  document, une seule fois. Un fichier en cours d'enregistrement à l'arrêt de Gardien finit et n'est plus inscrit
  deux fois (« prêt » et « interrompu »).
- Symboles du fichier dans son format : un symbole seul (✡, ♿, ☒) est un texte comme un autre, et « Masquer le
  passage » le masque avec le passage, dans Word, PowerPoint et OpenDocument ; les symboles ou les lettres cerclées
  que Gardien n'a jamais lus sont retirés.
- Réglages invisibles du fichier : les nombres, les codes de langue et les couleurs sont comparés aux valeurs
  masquées dans tous les formats (un téléphone écrit dans un réglage, « fr-Camille-Fictive ») ; dans Word, un renvoi
  vers un style qui n'existe pas est retiré.
- Word : un symbole dans une police ordinaire, ou dans un en-tête ou un pied de page, est retiré et compté comme
  texte non lu ; les traits, les cadres et les zones de dessin restent (seules leurs images partent), au lieu de
  devenir « [objet retiré] » ; dans Word et PowerPoint, les couleurs prédéfinies « ltGray » et « dkBlue » restent, au
  lieu de devenir noires.
- Tableurs : une marge, une version ou un code de langue qui portait un nombre prend sa valeur par défaut, ou est
  retiré ; un attribut qu'Excel exige prend sa valeur par défaut, ou son élément part, au lieu de manquer (Excel
  refusait alors le fichier) ; une étiquette de formulaire « Téléphone : » écrite avec une espace insécable avant les
  deux-points ne fait plus refuser le fichier.
- PowerPoint : un arrière-plan en image devient la couleur d'arrière-plan du thème, et la présentation s'ouvre de
  nouveau (PowerPoint la refusait).
- Version finale dans son format : un style dont le nom montre un extrait masqué est renommé (« Style perso 1 » dans
  Word, « Style1 » dans OpenDocument) au lieu de faire refuser le fichier, et les noms internes du paquet
  (« document » dans word/document.xml) ne font plus refuser le fichier quand « document » est un extrait masqué.

**EN.**
- Windows application: home with document drop, library, document view with protected, original and final versions,
  summary and decision cards, exportable register, settings, help and feedback centre, three-step first launch;
  French and English UI, large type, light or dark theme.
- First level: GDPRGuardian 1.0.2 engine (official wheels, Rust core), strong, essential and custom modes, countries,
  always/never-mask words; PDF, Word, PowerPoint, OpenDocument, RTF, HTML, e-mails, text, spreadsheets.
- Second level, governed LLM stage: Olala 1.0 mini (OVHcloud, Apache 2.0) run locally by OVHai's llama.cpp fork, CPU
  only; closed 15-category taxonomy (version 1.0); prompt `risque-1.1`: categories named in plain French for the
  model and mapped back to their code by the code, excerpt → reason → category order enforced by the grammar, nine
  examples rendered as real turns (one with two categories); code-verified excerpts, levels set by a public policy,
  lexical safety net, human decision. The prompt was tuned (from `risque-1.0`) only on a separate tuning set,
  `eval/mise_au_point.jsonl` (96 fictitious passages written separately), then measured on the evaluation corpus: see
  the README, "Measured scores". The `risque-1.0` measurements stay in `benchmarks/` as history.
- Stable decisions: a decision freezes what it masks. "Mask the excerpt" only grows: a verified excerpt that a later
  analysis finds in the same passage is masked too, nothing masked reappears (`decision_extended`); "Keep" is reopened
  when the level rises (`decision_reopened`). A stopped, interrupted or partly failed analysis is "partial" and resumes
  where passages are missing; "Re-analyse everything" reads all again; a failed re-analysis keeps the previous results
  and says so; "Apply the recommendations" is only possible once the analysis has ended.
- MCP server (`GardienRGPD-mcp.exe`) for Claude Desktop and Claude Code: 7 tools; Claude receives the protected
  version and is asked not to read the original. Documents given to Claude go to Anthropic in their protected version:
  identifiers masked, but sensitive passages in clear until masked; every page says so. The final version is always
  served once a decision exists; the assessment returned to Claude repeats nothing the final version masks; call
  options can only strengthen the protection; titles, excerpts and reasons come in framed data blocks; a title that
  repeats text masked in the final version becomes "document", in `list_documents` as in pages and assessments. A
  Claude Desktop entry that no longer works (app moved) shows "Needs reconnecting".
- Settings > Claude offers "Reconnect" whenever a Claude Desktop configuration is stale, even if another one is still
  connected.
- The output is pseudonymisation (GDPR Art. 4(5)), not anonymisation: it is still personal data. The GDPR report says
  so and where the original is, and every withheld excerpt gives its true reason (an excerpt still in clear is never
  called masked); the low level is called "Low risk".
- Network guard in every Python process of the app, conversion processes included (connections, UDP, name lookups,
  asyncio, audit hook), with visible counters; `llama-server` started offline (`--offline`) and built without HTTPS,
  its download code present but never reached; DPAPI-encrypted library; register without content.
- Retention of originals: the chosen period and "Keep the original, encrypted" also apply to originals already kept
  (storage limitation); the app first says how many would be erased and asks for confirmation.
- Local security: per-port session cookie; every connection to the UI must come from the user's Windows account; the
  window cancels any navigation outside the app and its native bridge is limited to four functions; the data folder
  is created with rights reserved to the user and SYSTEM (protected DACL; impossible on FAT or exFAT: shown in
  Settings > Privacy and logged); a plain blob planted in the vault is refused.
- Portable edition: the model is stored in `models`, next to `GardienRGPD.exe`, outside the `donnees` folder. On an
  NTFS drive that folder stays reserved to the account that created it: another account cannot use the key as it is
  and gets a message that says what to do at start (`data_dir_denied`), never a crash. To start afresh, it copies the
  application without `donnees`, and `models` comes along with the copy, with no second download. On FAT or exFAT the
  app starts, but documents saved under another account cannot be decrypted.
- In a plain browser, "I already have the file…" names the folder to copy the model into, the one the application
  really uses (`models` next to `GardienRGPD.exe` in the portable edition).
- Interface: importing several files gives each refusal's reason, and a refused path (on a network drive, for
  example) does not stop the others from being added; the register names an analysis's outcome ("Analysis failed",
  "Incomplete analysis"…) instead of "Analysis finished".
- Register: a failed analysis that keeps results already obtained is called "Analysis failed (results already obtained
  kept)", a new analysis without results "New analysis without result (previous results kept)". A stopped or
  interrupted analysis keeps its name ("Analysis stopped", "Analysis interrupted (application closed)") even when its
  new reading gave nothing: the reason is in the details.
- The spreadsheet warning says "identifiers masked cell by cell" and that the "Original" view does not exist for this
  format.
- Spreadsheets: the Document screen no longer offers the "Original" view, which does not exist for this format,
  instead of showing "The original is not kept" there, which pointed to a setting. A warning written in two languages
  ("fr / en") is shown in the UI language, and in the exported report's language.
- Reading notes in plain words: the engine's remarks on a spreadsheet, a PDF or an e-mail are rewritten as simple
  sentences ("Hidden sheets not read: 1; they are not in the protected version", "Formulas: the protected version
  shows the last value saved in the file", "Scanned pages not read: 2…") instead of developer terms
  ("include_hidden=True", "cached values only"), on screen, in the report and for Claude, for documents already
  stored too.
- Word lists of another account: an unreadable `words.bin` already set aside is never replaced by a second one
  (`words.unreadable-2.bin`…) nor kept twice; if it cannot be set aside, nothing is saved and a message says so. On a
  key shared by two accounts, each gets its own lists back.
- Settings, custom mode: the checkboxes now send the categories the engine knows ("People's names", "E-mail
  addresses"…); before, the server refused every box. France is always included in the countries, as the screen said.
- The essential and custom modes say plainly what stays visible ("Custom mode: still visible: people's names;
  warning: people's names are not masked"), instead of a cut sentence.
- Command line: `analyze --json` writes ASCII JSON, lossless and valid on any console.
- Command line: output redirected to a file writes the narrow space of French text as an ordinary space, instead of
  an unreadable code.
- Wording: the application's French messages (categories, "Write to us" forms, settings) use the typographic
  apostrophe ’.
- Wording: the home screen says "Export the final version" and "Masking and analysis run on this computer, without
  the Internet."; the measurement note names the corpus's single annotator, the Claude AI assistant; the command line
  and the network guard say the application works without the Internet.
- Network drives: a file picked on a share or a network drive (mapped drives included) is refused without contacting
  the share, with a message that says what to do: copy it to the computer, or drag it into the window (a dropped file
  works); the Open and Save as dialogs start in a local folder.
- Fictitious 160-passage evaluation corpus, written and labelled by a single annotator, the Claude AI assistant, and
  measurement method published; a measurement is published in the app only if it is complete, made with the shipped
  prompt and with at most 5 % failed passages.
- Build: `tools/build.ps1` (UI, local engine, PyInstaller, licences of every shipped component, build-machine path
  check, smoke test, zip and digest), offline edition with `-WithModel`, GitHub Actions CI (tag checked against the
  version). Pinned sources and tools; the build is not bit-for-bit reproducible.
- Export in the document's own format: a .docx becomes a .docx again, an .xlsx an .xlsx, a .pptx a .pptx (and .odt,
  .ods, .odp, .csv), with the same layout; images, comments, file properties and anything Gardien did not read are
  removed. PDF, RTF, HTML and e-mails: "Word (.docx)", text only.
- The file is the protected version, or the final one once you have decided; it is prepared right after the document
  is read, in the background, in the isolated process, and kept encrypted with the document, never the original. An
  old .xls or .xlsb workbook gives a
  values-only .xlsx. The Export menu says what the file leaves out, or why it is missing ("File with its layout
  unavailable"), after the pending decisions; at the slightest doubt the file is not offered and the text exports
  stay. The name offered by Save as comes from the public title ("document" when it repeats a masked text), like the
  server's.
- "PDF (.pdf)" for every document with text: a new text-only PDF, to read or print, made from the protected or final
  version, with the Windows font embedded (selectable text, French characters kept); the original layout is not kept,
  and it is not a PDF/A.
- Same-format file, keep-lists: in every format, the parts, elements and attributes of the rebuilt file come from a
  list of what is kept; everything else is dropped. Every attribute value left is checked against the masked values
  (except a word the format's standard itself writes, such as a colour name or the "page" of a page break; numbers,
  language codes and colours are checked too), and a match refuses the file (the text exports stay). The document
  title (often the file name), used in the text-only PDF, the report and the exported file names, is rebuilt from
  the file name and checked against the masked values: each masked value it repeats is replaced by its tag
  ("Signalement [PERSONNE_1].pdf"), and, for a person, so is each word of the name: "Entretien Vauquelinard.pdf"
  becomes "Entretien [PERSONNE_1].pdf" when the text only says "M. Julien Vauquelinard", and "Planning Hugo
  Martin-Leclerc.xlsx" no longer keeps "-Leclerc". A name found only in the title takes the next number after the
  text's, never another person's tag; at the slightest doubt, the title becomes "document". The file of a document
  added by a development build of Gardien is not offered ("Document added before this version of Gardien"): add the
  document again.
- "Preparing the file…": the same-format file is prepared after the document is read, in the background, one file at
  a time; the document is ready without waiting for it (a 20,000-row workbook took 14.4 s to add instead of 3.4 s when
  that file was built during the import). The Export menu then shows the item greyed out, with a spinner, and updates
  itself. If Gardien is closed before the end, the menu says so ("Preparing the file was interrupted (Gardien was
  closed)."); the text-only Word and PDF files stay.
- Export under way: the document's Export menu stays greyed out until the end and "Creating the file…" is shown; a
  second click starts nothing. When the final version cannot be rebuilt in the document's format, the message names
  only exports the menu shows and offers "Word (.docx), text only" in one click.
- Word: inserted symbols (the ☐ boxes and arrows of forms) and simple fields (merge fields) keep their text in the
  rebuilt file instead of being removed as "not read". A footer holding only a page number keeps that automatic
  number, and masking a nearby passage no longer blocks the final .docx export.
- OpenDocument presentations (.odp): tables are kept, as text, instead of being replaced by "[image removed]".
- A .pps or .pot that really holds a recent slideshow or template (.ppsx, .potx) is read as such, instead of being
  refused as "unreadable or damaged".
- Excel binary workbook (.xlsb): its same-format file is an .xlsx of the cell values only, as for an .xls, and the
  Export menu says so ("Cell values only"). For such a values workbook, the menu note also names what the engine did
  not carry over (hidden sheets, comments, formulas…) and "the formatting (styles, column widths, merged cells)".
- Import read by content: a web page or an XML workbook saved as .xls or .csv is no longer read as a spreadsheet (its
  markup, scripts and author name could reach the protected version): the page is read as a web page, the XML
  workbook (Excel 2003, flat OpenDocument, .fods) is refused with a message that says what to do. .doc, .dot, .ppt,
  .pps and .pot are accepted: an RTF or a web page saved that way is read, a real Word or PowerPoint 97-2003 file is
  refused with a message saying how to save it as .docx or .pptx. The OpenDocument templates .ots and .otg are
  accepted. The register names these reasons. A web page that starts with a text line ("Export du 03/03/2026"), a
  second BOM or an invisible character is read as a web page too, its leading text included; a page that declares
  the Excel spreadsheet namespace is no longer refused as an XML workbook.
- Surname in bold or italics ("Mme Camille **PETIT**", a common convention in Word): it is now masked with the given
  name; only the given name was, and the surname stayed in clear in the protected version and every export. The
  formatting stays, around the tag.
- Comments of LibreOffice presentations (Impress, Draw): they are no longer read as slide text (they reached the
  protected version and the text exports); they are removed and counted like the other comments. The content of a
  hidden field in an OpenDocument text is no longer read either.
- Claude: `anonymize_file` also waits for the same-format file, within the same 20 s, and the end of the session
  lets the files being prepared finish instead of dropping them, as long as the client waits for the server to
  exit. A file that could not be stored (disk full) is
  told "unavailable" with its reason, never "interrupted (Gardien was closed)". The register records the outcome of
  each preparation ("File with its layout prepared": format family, extension, created or unavailable, reason),
  never any content.
- Fonts of the same-format file: font names are now checked against the masked values in every format, Word and
  PowerPoint included. A font whose name shows a masked value (the "Marianne" font, when that first name is masked) is
  replaced throughout the file by a common font, Calibri for Word, PowerPoint and Excel, Liberation Sans for
  OpenDocument, instead of refusing the file; the Export menu counts it with the properties ("the author, some fonts
  and the other file properties"). Other fonts stay. Theme names (Word, PowerPoint, Excel) become "Office" instead of
  refusing the file.
- The file's invisible settings: an attribute value escapes the check against the masked values only when it is a
  word the format's standard itself writes there (a colour name, an enumerated word); numbers, language codes and
  colours are checked too, and a colour or a language code without its shape is removed. A word of the standard
  written as the standard writes it is no longer checked: a surname "Page" no longer refuses a Word file holding a
  page break.
- Spreadsheets: a workbook whose layout would keep a masked value gives the .xlsx of the cell values only, instead of
  no same-format file at all. Unit words of number formats ("15 jours", "N° 1234", "12 personnes") stay, instead of
  being removed and counted as unread text.
- Word: a group of text boxes keeps its boxes, as text (only its pictures go), instead of being replaced by "[object
  removed]"; co-authoring conflict marks go with their content, as the converter reads them, and count as tracked
  changes; a list's "o" bullet stays "o". In Word, PowerPoint and OpenDocument, punctuation alone (the "." after a
  footnote call) is never treated as a text of its own: it stays as it is.
- Final version in the document's format: "Mask the passage" no longer spreads to a short text repeated elsewhere
  ("Oui", a footer, a closing formula) that the final version still shows in clear. When a whole paragraph becomes a
  tag, its automatic page numbers go with it ("Page 1 of 3" no longer stays glued to the tag), and the words of an
  automatic field never stay; a paragraph that is only a page number stays automatic.
- Same-format file, tighter keep-lists: text Gardien had not read could still pass through some places of the file;
  it is now removed, or the file refused. In Word and PowerPoint, every part is written with the standard's namespace
  declarations only, and unknown attributes and text placed outside the read stories go; the shown text of a page
  number in a note becomes a neutral number. In spreadsheets, text placed outside the cells and rich-text properties
  are checked. In OpenDocument, attributes that can carry free text are reduced to their grammar, and the numbers they
  hold are checked against the masked values.
- Document title: a surname stays masked in the title when a cell names several people ("Julien Vauquelinard, Zéphyrine
  Ballandier", "A / B") or a name and its phone ("Julien Vauquelinard (06…)"), when the name is glued to another word
  of the file name ("JulienVauquelinard.docx", "CR-VauquelinardJ.docx", "Vauquelinard2026"), and when the engine's
  tags cannot be linked to its positions (an HTML comment naming the person in a .md note): the title then becomes
  "document". A given name in the title that is not the text's ("Dossier Léa Vauquelinard.docx" when the text only
  names Mr Julien Vauquelinard) takes a new number, no longer the other person's tag. Checking the title of a
  60,000-row workbook named after a person takes about a second instead of 3 to 4; folding long texts is faster
  everywhere.
- Content-based reading: a stray inch mark in the leading line ("écrans 24"") no longer makes a web page saved as
  .csv or .xls read as a spreadsheet; a TSV or CSV whose first column holds an HTML message body or an XML payload
  stays a table (every row read, instead of stopping at the first </html> or being refused), like a CSV whose quoted
  cell starts with <table>.
- Protected version: a given name and a surname each in bold ("**Camille** **Vauquelinard**") give
  "**[PERSONNE_1]**", no longer "****[PERSONNE_1]****", which the text-only Word and PDF printed as is.
- Claude: when the client ends the server while the file is being prepared (the MCP library kills it 2 s after the
  session ends), the lost preparation is journalled ("interrupted") the first time the document is read, once. A file
  being stored when Gardien stops finishes and is no longer journalled twice ("ready" and "interrupted").
- Symbols of the same-format file: a symbol alone (✡, ♿, ☒) is text like any other, and "Mask the passage" masks it
  with the passage, in Word, PowerPoint and OpenDocument; symbols or circled letters Gardien never read are removed.
- The file's invisible settings: numbers, language codes and colours are checked against the masked values in every
  format (a phone written into a setting, "fr-Camille-Fictive"); in Word, a reference to a style that does not exist
  is removed.
- Word: a symbol in an ordinary font, or in a header or footer, is removed and counted as text not read; lines,
  frames and drawing canvases stay (only their pictures go), instead of becoming "[object removed]"; in Word and
  PowerPoint, the preset colours "ltGray" and "dkBlue" stay, instead of turning black.
- Spreadsheets: a margin, a version or a language code that held a number gets its default value, or is removed; an
  attribute Excel requires gets its default value, or its element goes, instead of being missing (Excel then refused
  the file); a form label "Téléphone :" written with a no-break space before the colon no longer refuses the file.
- PowerPoint: a picture background becomes the theme's background colour, and the deck opens again (PowerPoint
  refused it).
- Final version in the document's format: a style whose name shows a masked excerpt is renamed ("Custom style 1" in
  Word, "Style1" in OpenDocument) instead of refusing the file, and the package's internal names ("document" in
  word/document.xml) no longer refuse the file when "document" is a masked excerpt.
