# Sécurité / Security

## Signaler une vulnérabilité / Reporting a vulnerability

**Français.** Ne signalez jamais une faille dans une issue publique, ni une donnée personnelle qui traverse le
masquage des identifiants sans être remplacée. Utilisez le signalement privé de GitHub du projet GDPRGuardian, dont cette
application fait partie :
[Report a vulnerability](https://github.com/FlowLineIntegration/GDPRGuardian/security/advisories/new), ou écrivez à
`contact@gardienrgpd.fr`. Précisez « Gardien RGPD Local » et la version, décrivez le problème avec des données
fictives uniquement, et indiquez l'impact estimé. Nous accusons réception sous sept jours et publions un correctif
avant toute divulgation.

**English.** Never report a vulnerability, or personal data passing through unmasked, in a public issue. Use the
private GitHub reporting of the GDPRGuardian project, which this application belongs to:
[Report a vulnerability](https://github.com/FlowLineIntegration/GDPRGuardian/security/advisories/new), or write to
`contact@gardienrgpd.fr`. Mention "Gardien RGPD Local" and the version, describe the problem with fictitious data
only, and give the estimated impact. We acknowledge within seven days and ship a fix before any disclosure.

## Périmètre / Scope

- Toute connexion réseau sortante non demandée par l'utilisateur, ou toute voie pour contourner la garde réseau
  depuis du code Python de l'application, processus de conversion compris (les limites connues sont dans
  [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) § 5) / any outbound network connection the user did not ask for, or
  any way around the network guard from the app's Python code, conversion processes included (known limits in the
  architecture document).
- Tout moyen de faire télécharger quelque chose à `llama-server` tel que l'application le lance / any way to make
  `llama-server`, as the app starts it, download anything.
- Tout accès à l'API locale, au serveur `llama-server` ou aux documents depuis un autre logiciel ou une page web
  (contournement de la clé de lancement, du cookie, du contrôle du compte Windows de l'appelant, des contrôles
  `Host`/`Origin`, de la politique de sécurité du contenu, des gardes de navigation de la fenêtre ou du pont pywebview)
  / any access to the local API, the `llama-server` or the documents from another program or a web page (bypassing the
  launch key, the cookie, the caller's Windows-account check, the `Host`/`Origin` checks, the CSP, the window's
  navigation guards or the pywebview bridge).
- Un chemin reçu qui fait contacter un partage réseau malgré le contrôle des chemins (UNC, lecteur réseau, lien vers un
  partage) / a received path that makes the app contact a network share despite the path check.
- Exécution de code ou lecture de fichiers depuis un document piégé (conversion, rendu de l'interface, pont pywebview)
  / code execution or file reading from a crafted document.
- Injection d'instructions qui fait sortir le modèle local de son rôle au-delà de ce que décrit
  [docs/GOUVERNANCE.md](docs/GOUVERNANCE.md) § 11 / prompt injection that takes the local model beyond what the threat
  model describes.
- Contenu de document, extrait ou nom de fichier écrit dans un journal ou dans le registre / document content,
  excerpt or file name written to a log or the register.
- Déchiffrement du coffre par un autre compte Windows, ou accès d'un autre compte au dossier des données qu'elle a créé
  sur un disque NTFS / decryption of the vault by another Windows account, or another account reaching the data folder
  the app created on an NTFS drive.
- Donnée personnelle qui traverse le premier niveau sans être remplacée : signalez-la aussi au moteur GDPRGuardian
  (même lien) / personal data passing through the first level unmasked: also report it to the GDPRGuardian engine.

## Modèle de menace, en bref / Threat model, in short

| Menace / threat | Parade principale / main mitigation |
|---|---|
| Fuite réseau / network leak | Garde réseau dans chaque processus Python de l'application, processus de conversion compris (connexions, UDP, résolutions de nom, asyncio, crochet d'audit pour `_socket`) ; `llama-server` lancé hors ligne (`--offline`, modèle local, sans adresse distante ; son code de téléchargement est présent mais jamais atteint), compilé sans HTTPS, sur 127.0.0.1, clé aléatoire ; CSP `connect-src 'self'` / network guard in every Python process, conversion processes included; llama-server started offline (its download code is present, never reached), built without HTTPS, loopback only, random key; strict CSP |
| Transmission à Claude / transfer to Claude | Seule la version protégée (ou finale) est rendue à Claude ; ce texte part chez Anthropic, passages sensibles en clair tant qu'ils ne sont pas masqués : c'est dit à l'utilisateur, qui en reste responsable / only the protected (or final) version is returned to Claude; it goes to Anthropic, sensitive passages in clear until masked: the user is told and remains responsible |
| Autre logiciel ou page web qui interroge l'API locale / another program or web page calling the local API | Clé de lancement, cookie `gardien_session_<port>` `HttpOnly` `SameSite=Strict`, chaque connexion vérifiée comme venant du compte Windows du serveur (403 `peer_refused` sinon), contrôles `Host` et `Origin` ; un programme lancé sous le même compte n'est pas arrêté / launch key, per-port cookie, every connection checked to come from the server's Windows account, `Host` and `Origin` checks; a program running under the same account is not stopped |
| Document piégé / crafted document | Conversion dans un processus isolé (Job Object : mémoire plafonnée, pas de sous-processus) ; rendu sans HTML ni script ; toute navigation hors de `http://127.0.0.1:<port>/` annulée dans la fenêtre ; pont pywebview réduit à quatre fonctions / sandboxed conversion; rendering without HTML or script; every navigation outside the local origin cancelled; bridge limited to four functions |
| Chemin vers un partage réseau / path to a network share | Chemins reçus jugés avant tout accès au disque : UNC, lecteur réseau, lien vers un partage refusés sans contact ; boîtes de dialogue ouvertes dans un dossier local / received paths judged before any disk access, network locations refused without contact; dialogs open in a local folder |
| Injection d'instructions, refus, extraits inventés / prompt injection, refusals, hallucinated excerpts | Grammaire de sortie, extraits vérifiés par le code, niveaux fixés par la politique, filet lexical, décision humaine ([GOUVERNANCE.md](docs/GOUVERNANCE.md)) |
| Accès au disque par un autre compte / disk access by another account | Coffre chiffré par DPAPI, portée utilisateur ; contenu non chiffré déposé dans le coffre refusé ; dossier des données créé avec des droits réservés à l'utilisateur et à SYSTEM (sur NTFS ; FAT et exFAT n'en gardent pas, l'application le signale en haut de Réglages › Confidentialité et dans son journal) ; sur une clé NTFS, un autre compte qui lance l'édition portable reçoit un message clair (`data_dir_denied`), jamais un plantage ; sur FAT ou exFAT, l'application démarre, mais ce compte ne déchiffre pas les documents enregistrés sous un autre compte / DPAPI-encrypted vault, user scope; planted plain blobs refused; data folder created with rights reserved to the user and SYSTEM (on NTFS; FAT/exFAT keep none: shown at the top of Settings > Privacy and logged); on an NTFS key, another account starting the portable edition gets a clear message (`data_dir_denied`), never a crash; on FAT or exFAT the app starts, but that account cannot decrypt documents saved under another account |
| Contenu dans les journaux / content in logs | Aucun contenu journalisé, par construction / no content logged, by design |
| Fichier exporté dans le format du document (.docx, .xlsx, .pptx, .odt, .ods, .odp, .csv) : ce que le convertisseur n'a pas lu (commentaires, texte caché, propriétés du fichier, cibles de liens, images) / same-format export file: what the converter did not read (comments, hidden text, file properties, link targets, images) | Fichier reconstruit, dans chaque format, à partir de listes de ce qui est gardé (parties, éléments et attributs) : tout le reste est retiré, jamais « nettoyé sur place » ; propriétés du fichier (auteur…) toujours retirées ; texte jamais lu retiré et compté ; chaque texte gardé est relié à la version protégée et vérifié identique, à l'ajout puis à l'export ; chaque valeur masquée est cherchée dans les textes du fichier et dans chaque valeur d'attribut qui reste, hors mots que la norme du format écrit elle-même (couleur nommée, mot énuméré) ; nombres, codes de langue et couleurs compris (`file_residual`) ; les noms de polices aussi, dans tous les formats : une police dont le nom montre une valeur masquée est remplacée par une police courante (Calibri, Liberation Sans), et les noms du thème deviennent « Office » ; pour un tableur, un reste dans la mise en page donne le classeur des seules valeurs ; un fichier préparé par une version antérieure de Gardien n'est jamais servi (`older_document`) ; le titre du document, repris dans le PDF, le rapport et les noms des fichiers, aussi, recomposé depuis le nom du fichier, où chaque mot du nom d'une personne masquée est cherché lui aussi ; tout doute refuse le fichier, les exports en texte restent / file rebuilt, in every format, from keep-lists of parts, elements and attributes: everything else is dropped, never scrubbed in place; file properties (author…) always dropped; text never read is removed and counted; every kept text is anchored to the protected version and checked equal, at import and again at export; every masked value is searched in the file's texts and in every attribute value left, except words the format's standard itself writes (a colour name, an enumerated word); numbers, language codes and colours included (`file_residual`); font names too, in every format: a font whose name shows a masked value is replaced by a common font (Calibri, Liberation Sans), and theme names become "Office"; for a spreadsheet, a residue in the layout gives the values-only workbook; every masked value is also searched in the document title used by the PDF, the report and the file names, rebuilt from the file name, where each word of a masked person's name is sought too; a file prepared by an earlier version of Gardien is never served (`older_document`); any doubt refuses the file, the text exports stay |
| Fichier Office ou OpenDocument piégé, lu pour le recréer / crafted Office or OpenDocument file, read to rebuild it | Lecture et écriture dans le processus isolé du moteur (`gardien.samefmt.worker`), avec les limites de son convertisseur (taille, taux de compression, profondeur XML), aucune DTD ni entité externe ; fichier chiffré refusé ; aucun repli dans le processus principal ; préparé après la lecture du document par un seul travailleur de fond, qui garde les octets de l'original en mémoire, jamais sur le disque, le temps de cette préparation (Gardien fermé avant la fin : `file_interrupted`) / read and written in the engine's sandbox, with its converter's limits, no DTD or external entity; encrypted files refused; no in-process fallback; prepared after the document is read by one background worker, which holds the original's bytes in memory, never on disk, while it builds (Gardien closed before the end: `file_interrupted`) |
| Empreinte de la mise en page (modèles, styles, polices) / layout fingerprint (templates, styles, fonts) | Risque résiduel, dit : la mise en page gardée peut laisser deviner l'organisation d'origine ; une police n'est remplacée que si son nom montre une valeur masquée, les autres restent ; le Word et le PDF en texte seul ne gardent rien de la mise en page / residual risk, stated: the kept layout may hint at the source organisation; a font is replaced only when its name shows a masked value, the others stay; the text-only Word and PDF files keep none of it |
| Confiance dans un format familier / trust in a familiar file format | Un Word ou un Excel familier inspire confiance : le menu Exporter dit d'abord les décisions en attente et l'analyse inachevée, puis ce que le fichier ne reprend pas / a familiar Word or Excel file inspires trust: the Export menu first states pending decisions and an unfinished analysis, then what the file leaves out |
| Fichier déguisé à l'ajout (page web ou classeur XML enregistré en .xls ou .csv) / disguised file at import (web page or XML workbook saved as .xls or .csv) | Contenu vérifié avant la lecture : une page web est lue comme une page web, un classeur XML (Excel 2003, OpenDocument « plat ») est refusé avec un message qui dit quoi faire (`xml_spreadsheet`), au lieu d'être lu comme du texte avec son balisage et ses propriétés ; un vrai Word ou PowerPoint 97-2003 est refusé (`legacy_office`) / content checked before reading: a web page is read as a web page, an XML workbook is refused with a message that says what to do, instead of being read as text with its markup and properties; a real Word or PowerPoint 97-2003 file is refused |

Hors périmètre : un attaquant qui contrôle déjà la session Windows de l'utilisateur (il lit tout ce que l'utilisateur
lit), le trafic propre du runtime WebView2 de Microsoft, et ce qu'Anthropic fait des textes que l'utilisateur confie à
Claude. *Out of scope: an attacker who already controls the user's Windows session, Microsoft's WebView2 runtime's
own traffic, and what Anthropic does with the texts the user gives to Claude.*

## Principes / Principles

- L'application n'ouvre aucune connexion vers l'extérieur, sauf le téléchargement du modèle demandé par
  l'utilisateur. Si vous connectez Claude, les documents que vous lui confiez partent chez Anthropic dans leur version
  protégée : identifiants masqués, mais passages sensibles en clair tant que vous (ou Claude) ne les avez pas masqués.
  Sans Claude, rien ne quitte cet ordinateur. / The app opens no outbound connection except the user-requested model
  download. If you connect Claude, the documents you give it go to Anthropic in their protected version: identifiers
  masked, but sensitive passages in clear until you (or Claude) mask them. Without Claude, nothing leaves this
  computer.
- Le texte produit est pseudonymisé, pas anonymisé : il reste une donnée personnelle / the output is pseudonymised,
  not anonymised: it is still personal data.
- Aucun contenu dans les journaux ; documents chiffrés au repos / no content in logs; documents encrypted at rest.
- Composants épinglés et vérifiés : roues du moteur, commit du fork, modèle (SHA-256), fichiers de verrouillage /
  pinned and checked components.
