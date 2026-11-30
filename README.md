# Gardien RGPD Local · GDPR Guardian Local

**Une application Windows qui masque les données personnelles de vos documents et repère, par leur sens, les
passages sensibles au regard du RGPD, sur votre ordinateur.** Premier niveau : le moteur open source GDPRGuardian
remplace noms, coordonnées et numéros par des balises (`[PERSONNE_1]`). Second niveau : un petit modèle d'IA local,
Olala mini (OVHcloud), ne lit que cette version protégée et signale santé, opinions, infractions… ; vous décidez de
ce qui est masqué. Le résultat est une pseudonymisation, pas une anonymisation : traitez-le comme des données
personnelles.

**A Windows application that masks the personal data in your documents and flags, by their meaning, the passages
that are sensitive under the GDPR, on your computer.** First level: the open-source GDPRGuardian engine replaces
names, contact details and numbers with placeholders (`[PERSONNE_1]`). Second level: a small local AI model, Olala
mini (OVHcloud), reads only this protected version and flags health, opinions, offences…; you decide what gets
masked. The output is pseudonymisation, not anonymisation: treat it as personal data.

![Gardien RGPD Local : l'écran d'accueil / the home screen](docs/img/accueil.png)

![Un compte rendu Word fictif : identifiants masqués, passages sensibles signalés, menu Exporter ouvert / a fictitious
Word report: identifiers masked, sensitive passages flagged, Export menu open](docs/img/document.png)

Offert gratuitement par [Flow Line Intégration](https://www.flowlineintegration.com/) · conçu par
[Guillaume CLEMENT](https://www.linkedin.com/in/guillaume-clement-erp-cloud/), CTO Data & IA · Licence MIT.
Offered free of charge by Flow Line Intégration · designed by Guillaume CLEMENT, CTO Data & AI · MIT licence.
Version 1.0.0, outil expérimental / experimental tool.

---

## Pourquoi / Why

Chaque jour, des documents partent vers des IA en ligne. GDPRGuardian, le moteur du premier niveau, remplace les
identifiants directs par des balises, de façon explicable et mesurée, mais il ne lit pas le sens : un arrêt maladie,
une appartenance syndicale ou une condamnation restent en clair. Son projet l'annonçait : la suite est « un étage LLM
gouverné », pour ce qui dépend du sens, sans date annoncée. Gardien RGPD Local en propose une réalisation, et elle
tourne chez vous : le modèle est local, il ne lit que la version protégée, ses réponses sont limitées à une liste
fermée de catégories, vérifiées par le code, et mesurées sur un corpus publié. Sans Claude, l'application n'envoie
rien : ni nous ni un fournisseur d'IA ne voyons vos documents ; ceux que vous confiez à Claude partent chez Anthropic
(voir « Utiliser avec Claude »). Elle est pensée pour des non-spécialistes : grands caractères, peu d'écrans, des
phrases simples.

**EN.** Every day, documents are sent to online AIs. GDPRGuardian, the first-level engine, replaces direct
identifiers with placeholders, explainably and measurably, but it does not read meaning: sick leave, union membership
or a conviction stay in clear. Its project said so: the next step is "a governed LLM stage" for what depends on
meaning, with no date announced. Gardien RGPD Local offers one implementation of it, running on your machine: the
model is local, it reads only the protected version, its answers are limited to a closed list of categories, checked
by code, and measured on a published corpus. Without Claude, the application sends nothing: neither we nor any AI
provider see your documents; those you give to Claude go to Anthropic (see "Use with Claude"). It is designed for
non-specialists: large type, few screens, plain sentences.

## Comment ça marche / How it works

```
votre document / your document (PDF, Word, PowerPoint, Excel, courriel / e-mail, HTML, texte…)
   │  conversion en texte, dans un processus isolé / converted to text in an isolated process
   ▼
1er niveau / first level : GDPRGuardian
   │  noms, téléphones, adresses, NIR, IBAN… → [PERSONNE_1], [TEL_1]…  (une raison par balise / one reason per tag)
   ▼
version protégée / protected version : sans table de correspondance / no mapping table in it
   ▼
sections (≈ 900 caractères / characters)
   ▼
2e niveau / second level : Olala mini, local et gouverné / local and governed
   │  15 catégories fermées (santé, opinions, infractions, finances…), extrait exact vérifié par le code,
   │  niveau fixé par une politique publique, filet lexical indépendant du modèle
   ▼
votre décision / your decision : masquer l'extrait · masquer le passage · garder (avec une note)
   ▼
export : texte (.md, .txt), même format que le document (.docx, .xlsx, .pptx, .odt, .ods, .odp, .csv),
         Word ou PDF en texte seul, rapport RGPD (.html), données (.json) ; jamais l'original / never the original
```

**Formats.** La version protégée (ou finale, une fois vos décisions prises) s'exporte dans le format du document : un
.docx redevient un .docx, un .xlsx un .xlsx, un .pptx un .pptx, de même pour .odt, .ods, .odp, .csv et .tsv, avec la
même mise en page ; un ancien classeur .xls ou .xlsb donne un .xlsx des seules valeurs des cellules. Ce fichier se
prépare juste après la lecture du document, en arrière-plan : pour un grand classeur, le menu Exporter affiche
« Préparation du fichier… » pendant quelques secondes. Pour protéger les données, il ne reprend pas les images,
graphiques et objets intégrés, les commentaires, les modifications suivies, le texte caché, les diapositives et les
feuilles cachées, les adresses des liens (leur texte reste), les macros, les formules (remplacées par leur valeur),
l'auteur et les autres propriétés du fichier, ni tout passage que Gardien n'a pas lu ; les lignes et les colonnes
cachées d'un tableur restent cachées, leurs identifiants remplacés comme le reste. Le menu Exporter dit ce qui est
retiré. Dans Word, un symbole inséré que Gardien ne lit pas comme un caractère (dans un en-tête ou un pied de page,
ou dans une police ordinaire) est retiré et compté comme texte non lu ; les formes simples (traits, cadres) et les
zones de dessin restent, seules leurs images partent. Dans PowerPoint, un arrière-plan en image devient la couleur
d'arrière-plan du thème. Le fichier est reconstruit, dans chaque format, à partir de listes de ce qui est gardé
(parties, éléments et attributs) ; chaque texte gardé est vérifié identique à la version protégée, et chaque valeur
d'attribut qui reste (les réglages invisibles du fichier) est comparée aux valeurs masquées, sauf un mot que la norme
du format écrit elle-même à cette place (une couleur nommée, un mot énuméré comme le « page » d'un saut de page) :
les nombres, les codes de langue et les couleurs sont comparés eux aussi, car un numéro masqué tient dans un nombre
et un nom dans un code de langue. Les noms de polices sont comparés eux aussi, dans tous les formats : une police
dont le nom montre une valeur masquée (la police « Marianne », quand ce prénom est masqué) est remplacée par une
police courante, Calibri (Word, PowerPoint, Excel) ou Liberation Sans (OpenDocument), et les noms du thème
deviennent « Office ». Au moindre doute, le fichier n'est pas proposé et le menu dit pourquoi ; pour un tableur
dont la mise en page garderait une valeur masquée, Gardien propose à la place le .xlsx des seules valeurs des
cellules. Le titre du document, repris dans le PDF, le rapport et les noms des fichiers
exportés, est recomposé depuis le nom du fichier et comparé aux valeurs masquées : une valeur masquée qu'il répète y
est remplacée par sa balise, et, pour une personne, chacun des mots de son nom aussi (nom de famille seul, initiale,
ordre inverse, capitales, nom collé à un autre mot comme « JulienVauquelinard ») ; un mot que la version protégée
montre en clair reste ; au moindre doute (balise inconnue, nom pris dans un mot plus long), le titre devient
« document ». Pour un PDF, un RTF, une page web ou un courriel, dont la mise en page ne peut pas être reprise,
Gardien propose « Word (.docx) » en texte seul ; « PDF (.pdf) », en texte seul, à lire ou à imprimer, est proposé
pour tout document qui a du texte (c'est un PDF ordinaire, pas un PDF/A d'archivage).
Si la version finale ne peut pas être recréée dans le format du document, le message d'erreur propose d'un clic le
Word en texte seul. Les exports en texte restent toujours possibles. Un ancien Word ou PowerPoint 97-2003 (.doc,
.ppt) est refusé avec un message qui dit comment l'enregistrer en .docx ou .pptx ; un .doc qui est en réalité un RTF
ou une page web est lu, de même qu'un .pps ou un .pot qui contient en réalité un diaporama ou un modèle récent.
Une page web ou un classeur XML enregistré sous l'extension .xls ou .csv n'est jamais lu comme un tableur : la page
est lue comme une page web, le classeur XML est refusé avec un message qui dit quoi faire.

**EN.** The protected version (or the final one, once you have decided) exports in the document's own format: a
.docx becomes a .docx again, an .xlsx an .xlsx, a .pptx a .pptx, and likewise .odt, .ods, .odp, .csv and .tsv, with
the same layout; an old .xls or .xlsb workbook gives an .xlsx of the cell values only. That file is prepared right
after the document is read, in the background: for a large workbook the Export menu shows "Preparing the file…" for
a few seconds. To protect the data, it leaves out images, charts and embedded objects, comments, tracked changes,
hidden text, hidden slides and sheets, link addresses (their text stays), macros, formulas (replaced by their value),
the author and the other file properties, and any passage Gardien did not read; hidden rows and columns of a
spreadsheet stay hidden, their identifiers replaced like the rest. The Export menu says what was removed. In Word,
an inserted symbol that Gardien does not read as a character (in a header or footer, or in an ordinary font) is
removed and counted as text not read; plain shapes (lines, frames) and drawing canvases stay, only their pictures
go. In PowerPoint, a picture background becomes the theme's background colour. In every format the file is rebuilt
from lists of what is kept (parts, elements and attributes); every kept text is checked equal to the protected
version, and every attribute value left (the file's invisible settings) is checked against the masked values, except
a word the format's standard itself writes there (a colour name, an enumerated word such as the "page" of a page
break): numbers, language codes and colours are checked too, since a masked number fits in a number and a name in a
language code. Font names are checked too, in every format: a font whose name shows a masked value (the "Marianne"
font, when that first name is masked) is replaced by a common font, Calibri (Word, PowerPoint, Excel) or Liberation
Sans (OpenDocument), and theme names become "Office". At the slightest doubt the file is not offered and the menu
says why; for a spreadsheet whose layout would keep a masked value, Gardien offers the .xlsx of the cell
values only instead. The document title, used in the PDF, the report and the exported file names, is rebuilt from
the file name and checked against the masked values: a masked value it repeats is replaced by its tag, and, for a
person, so is each word of the name (surname alone, initial, reverse order, capitals, a name glued to another word
such as "JulienVauquelinard"); a word the protected version shows in clear stays; at the slightest doubt (unknown
tag, a name inside a longer word), the title becomes "document". For a PDF, an RTF, a web page or an
e-mail, whose layout cannot be kept, Gardien offers "Word (.docx)", text only; "PDF (.pdf)", text only, to
read or print, is offered for every document with text (a plain PDF, not an archival PDF/A). When the final version
cannot be rebuilt in the document's format, the error message offers the text-only Word file in one click. The text
exports are always available. An old Word or PowerPoint 97-2003 file (.doc, .ppt) is refused with a message saying
how to save it as .docx or .pptx; a .doc that is really RTF or a web page is read, and so is a .pps or .pot that
really holds a recent slideshow or template. A web page or an XML workbook saved with an .xls or .csv extension is
never read as a spreadsheet: the page is read as a web page, the XML workbook is refused with a message that says
what to do.

Le modèle ne fixe jamais le niveau de risque : c'est une table publique, dans le code. Chaque signalement doit citer un
extrait que le code retrouve dans le passage ; sinon il est déclassé. Tout est journalisé sans contenu, dans un
registre exportable. Le protocole complet, la taxonomie et le modèle de menace : [docs/GOUVERNANCE.md](docs/GOUVERNANCE.md).
Processus, données et sécurité : [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Le moteur local :
[docs/LOCAL-LLM.md](docs/LOCAL-LLM.md).

**EN.** The model never sets the risk level: a public table in the code does. Every flag must quote an excerpt the
code finds in the passage, or it is downgraded. Everything is logged without content, in an exportable register. The
full protocol, taxonomy and threat model: [docs/GOUVERNANCE.md](docs/GOUVERNANCE.md). Processes, data and security:
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). The local engine: [docs/LOCAL-LLM.md](docs/LOCAL-LLM.md).

## Pseudonymisation, pas anonymisation / Pseudonymisation, not anonymisation

Les identifiants directs sont remplacés par des balises ; le texte produit ne contient aucune table de
correspondance. Au sens du RGPD (art. 4, point 5, et considérant 26), c'est une pseudonymisation, pas une
anonymisation : des détails de contexte peuvent encore permettre de reconnaître quelqu'un, et l'original reste chiffré
sur cet ordinateur pendant la durée de conservation choisie. Traitez le résultat comme des données personnelles.
Détail : [docs/GOUVERNANCE.md](docs/GOUVERNANCE.md) § 2 bis.

**EN.** Direct identifiers are replaced with placeholders; the output contains no mapping table. Under the GDPR
(Art. 4(5) and Recital 26), this is pseudonymisation, not anonymisation: context details may still let someone be
recognised, and the original stays encrypted on this computer for the retention period you chose. Treat the output as
personal data.

## Local et hors ligne / Local and offline

**Sans Claude, rien ne quitte cet ordinateur.** Si vous connectez Claude, les documents que vous lui confiez partent
chez Anthropic dans leur version protégée : identifiants masqués, mais passages sensibles en clair tant que vous (ou
Claude) ne les avez pas masqués (voir « Utiliser avec Claude »).

**Ce que fait l'application.** Une garde réseau, installée dans chaque processus Python de l'application, y compris
ceux qui convertissent les documents, refuse les connexions et les résolutions de nom vers l'extérieur : connexions
TCP, envois UDP, résolutions de nom (`getaddrinfo`, `gethostbyname`…), connexions d'asyncio et, en filet, les mêmes
appels faits directement au module C `_socket`. Seule l'adresse de l'ordinateur lui-même passe (127.0.0.1, ::1).
Chaque tentative refusée est comptée. Le moteur d'IA (`llama-server.exe`, programme natif) contient du code de
téléchargement de llama.cpp, mais l'application le lance hors ligne (`--offline`, modèle local donné par son chemin,
sans adresse de modèle distant, variables `LLAMA_*` et `HF_*` retirées de son environnement), avec une clé aléatoire,
et il n'écoute que 127.0.0.1 ; il est compilé sans HTTPS. L'affichage (WebView2 de Microsoft Edge) est un composant de
Windows qui a son propre trafic (mises à jour, contrôles de sécurité), sans accès à vos documents ; la page de
l'interface, elle, ne peut joindre que 127.0.0.1. Seule exception, à votre demande : le téléchargement unique du
modèle depuis `huggingface.co` (révision épinglée, empreinte SHA-256 vérifiée), compté à part.

**Ce que la garde ne couvre pas.** Elle agit dans Python : un code natif (C, Rust, .NET) qui ouvrirait ses propres
connexions n'y passe pas ; c'est pourquoi les vérifications ci-dessous regardent les connexions dans Windows. Les
compteurs de la fenêtre montrent les tentatives refusées dans le processus de la fenêtre et les connexions en cours
vers une autre machine de la fenêtre et de ses processus enfants (conversion, llama-server, WebView2). Une tentative
refusée dans un processus de conversion ou dans le serveur MCP l'est de la même façon, mais comptée dans ce
processus-là ; le serveur MCP rend ses compteurs à Claude (`guardian_status`).

**Le vérifier vous-même.**

1. Moniteur de ressources (`resmon`) > Réseau > Connexions TCP : `GardienRGPD.exe`, `GardienRGPD-mcp.exe` et
   `llama-server.exe` n'ont que des adresses 127.0.0.1.
2. Ou dans PowerShell, pendant une analyse :

   ```powershell
   Get-NetTCPConnection -OwningProcess (Get-Process GardienRGPD, llama-server -ErrorAction SilentlyContinue).Id |
     Select-Object LocalAddress, LocalPort, RemoteAddress, RemotePort, State
   ```

3. Le modèle une fois téléchargé, coupez le réseau (mode avion) : tout continue de fonctionner, sauf Claude.
4. `GardienRGPD-mcp.exe selftest`, dans un terminal : la garde est vérifiée dans le processus principal et dans un
   processus de conversion (tentatives TCP, UDP et DNS refusées avant tout envoi).

Les processus `msedgewebview2.exe` appartiennent au runtime WebView2 de Microsoft, qui affiche l'interface ; leur
trafic propre est indépendant de l'application et sans accès à vos documents.

**EN.** **Without Claude, nothing leaves this computer.** If you connect Claude, the documents you give it go to
Anthropic in their protected version: identifiers masked, but sensitive passages in clear until you (or Claude) mask
them (see "Use with Claude"). **What the app does.** A network guard, installed in every Python process of the
application, including those that convert documents, refuses outbound connections and name lookups: TCP connections,
UDP sends, name lookups (`getaddrinfo`, `gethostbyname`…), asyncio connections and, as a backstop, the same calls made
directly to the `_socket` C module. Only the computer's own address gets through (127.0.0.1, ::1). Every refused
attempt is counted. The AI engine (`llama-server.exe`, a native program) contains llama.cpp's download code, but the
application starts it offline (`--offline`, local model given by its path, no remote model address, `LLAMA_*` and
`HF_*` variables removed from its environment), with a random key, and it only listens on 127.0.0.1; it is built
without HTTPS. The display (Microsoft Edge WebView2) is a Windows component with its own traffic (updates, security
checks), without access to your documents; the UI page itself can only reach 127.0.0.1. One exception, on your
request: the one-time model download from `huggingface.co` (pinned revision, SHA-256 checked), counted separately.
**What the guard does not cover.** It acts inside Python: native code (C, Rust, .NET) opening its own connections does
not go through it, which is why the checks below look at connections in Windows. The window's counters show the
attempts refused in the window's process and the live connections to another machine from the window and its child
processes (conversion, llama-server, WebView2). An attempt refused in a conversion process or in the MCP server is
refused the same way but counted in that process; the MCP server reports its counters to Claude (`guardian_status`).
**Check for yourself:** Resource Monitor (`resmon`) > Network > TCP Connections shows only 127.0.0.1 for
`GardienRGPD.exe`, `GardienRGPD-mcp.exe` and `llama-server.exe`; or run the PowerShell command above during an
analysis; or, once the model is downloaded, turn on airplane mode: everything keeps working except Claude; or run
`GardienRGPD-mcp.exe selftest` in a terminal: the guard is checked in the main process and in a conversion process.
The `msedgewebview2.exe` processes belong to Microsoft's WebView2 runtime, which renders the UI; their own traffic is
independent of the app and without access to your documents.

## Télécharger et lancer / Download and run

1. Sur la page [Releases](../../releases), téléchargez `GardienRGPD-1.0.0-windows-x64.zip` et son fichier `.sha256`.
   Pour vérifier l'archive : `Get-FileHash .\GardienRGPD-1.0.0-windows-x64.zip` doit donner la même empreinte.
2. Décompressez-la (clic droit > Extraire tout) dans un dossier dont le chemin ne contient pas de crochets `[ ]`, par
   exemple `C:\Users\<vous>\Applications\GardienRGPD`.
3. Ouvrez `GardienRGPD.exe`. L'exécutable n'est pas signé : si Windows affiche « Windows a protégé votre ordinateur »,
   cliquez sur « Informations complémentaires », puis « Exécuter quand même ».
4. Premier lancement, trois étapes : ce que fait l'application ; ce qui reste sur l'ordinateur ; l'installation de
   l'IA locale, **6 Go à télécharger une seule fois**. « Plus tard » est possible : le masquage des identifiants
   fonctionne sans elle, et elle s'installe ensuite depuis Réglages › IA locale, où « J’ai déjà le fichier… » importe
   un fichier déjà téléchargé.
5. **Édition hors ligne, pour une clé USB ou un poste sans Internet** : le modèle est inclus et les données restent à
   côté de l'exécutable (`portable.txt`, dossier `donnees`). Avec le modèle, l'archive dépasse 6 Go, au-delà de la
   limite de 2 Go par fichier de GitHub : elle se construit avec `tools\build.ps1 -WithModel <fichier.gguf>` (voir plus
   bas). Le modèle est rangé dans le dossier `models` à côté de `GardienRGPD.exe` (c'est aussi là qu'il se télécharge ou
   s'importe, si l'édition n'en a pas), hors du dossier `donnees` : une copie de l'application faite par un autre compte
   Windows emporte le modèle, sans second téléchargement. Les documents restent chiffrés avec la session Windows qui les
   a enregistrés : sur un autre poste, ils ne se rouvrent pas. Sur un support NTFS, l'application crée le dossier
   `donnees` avec des droits d'accès réservés à votre compte Windows (et à SYSTEM) : un autre compte, ou un autre
   ordinateur, ne peut donc pas se servir de la clé telle quelle. Il n'obtient pas de plantage mais ce message, au
   démarrage : « Le dossier des données de Gardien RGPD (« donnees », à côté de l’application) appartient à un autre
   compte Windows. Ouvrez la session Windows qui l’a créé, ou copiez l’application sans ce dossier pour repartir de
   zéro. » Cet autre compte copie alors l'application sans le dossier `donnees` : le dossier `models` vient avec la
   copie, et le modèle ne se télécharge pas une deuxième fois. Une clé formatée en FAT ou exFAT ne garde pas de droits
   d'accès : l'application y démarre pour n'importe quel compte, mais un autre compte ne déchiffre pas les documents
   enregistrés sous le vôtre. D'autres personnes peuvent alors ouvrir le dossier, où le contenu et le titre des
   documents ainsi que vos listes de mots toujours ou jamais masqués restent chiffrés, mais pas les réglages ni le
   registre des actions (qui ne contient aucun texte des documents) ; l'application l'affiche en haut de Réglages ›
   Confidentialité et le note dans son journal technique.

**EN.** (1) From the [Releases](../../releases) page, download `GardienRGPD-1.0.0-windows-x64.zip` and its `.sha256`
file; `Get-FileHash` must give the same digest. (2) Unzip (right-click > Extract all) into a folder whose path has no
square brackets `[ ]`. (3) Open `GardienRGPD.exe`; it is not signed, so if Windows shows "Windows protected your PC",
click "More info", then "Run anyway". (4) First launch, three steps, including the local AI: **a 6 GB download, once**.
"Later" is possible: identifier masking works without it, and you can install it afterwards from Settings > Local AI,
where "I already have the file…" imports a file you already downloaded. (5) **Offline edition, for a USB key or a
computer without Internet**: the model is included and data stays next to the executable. With the model the archive
exceeds 6 GB, beyond GitHub's 2 GB per-file limit, so you build it with `tools\build.ps1 -WithModel <file.gguf>`. The
model is stored in the `models` folder next to `GardienRGPD.exe` (also where it is downloaded or imported, if the
edition has none), outside the `donnees` folder: a copy of the application made by another Windows account takes the
model along, with no second download. Documents stay encrypted with the Windows session that saved them: on another
computer they cannot be reopened. On an NTFS drive the app creates the `donnees` folder with access rights reserved to
your Windows account (and SYSTEM), so another account, or another computer, cannot use the key as it is. It gets no
crash but this message at start: "Gardien RGPD's data folder ("donnees", next to the application) belongs to another
Windows account. Sign in to the Windows session that created it, or copy the application without that folder to start
afresh." That other account then copies the application without the `donnees` folder: the `models` folder comes along
with the copy, so the model is not downloaded a second time. A FAT or exFAT key keeps no access rights: the app starts
for any account, but another account cannot decrypt the documents saved under yours. Other people can then open the
folder, where document contents and titles, and your lists of words always or never masked, stay encrypted, but not the
settings or the action journal (which holds no document text); the app shows it at the top of Settings > Privacy and
notes it in its technical log.

## Configuration requise / Requirements

| | Minimum | Conseillé / recommended |
|---|---|---|
| Système / system | Windows 10 ou 11, 64 bits (x64) | Windows 11 |
| Mémoire / memory | 8 Go / GB (mode économie de mémoire, automatique sous 12 Go / low-memory mode, automatic below 12 GB) | 16 Go / GB |
| Disque / disk | environ 8 Go libres (modèle 6 Go, application, documents) / about 8 GB free | SSD |
| Processeur / CPU | x64 ; jeu d'instructions AVX2 conseillé / AVX2 recommended | 4 cœurs physiques ou plus / 4+ physical cores |
| Composant / component | Microsoft Edge WebView2 Runtime (présent sur Windows 11 et la plupart des Windows 10 / present on Windows 11 and most Windows 10) | |

Aucune carte graphique n'est utilisée : tout tourne sur le processeur. Windows sur ARM n'est pas testé.
*No graphics card is used: everything runs on the CPU. Windows on ARM is not tested.*

## Utiliser avec Claude / Use with Claude

L'application comprend un serveur MCP, `GardienRGPD-mcp.exe`, pour que Claude travaille sur vos documents à partir
de leur version protégée : Claude donne un chemin, l'application convertit le fichier et en masque les identifiants
sur l'ordinateur, et Claude reçoit la version protégée, présentée comme une donnée non fiable. Les documents traités par
Claude apparaissent dans « Mes documents » (source : Claude) et dans le registre.

**Ce qui part chez Anthropic.** Si vous connectez Claude, les documents que vous lui confiez partent chez Anthropic
dans leur version protégée : identifiants masqués, mais passages sensibles en clair tant que vous (ou Claude) ne les
avez pas masqués. Sans Claude, rien ne quitte cet ordinateur. Ce texte reste une donnée personnelle
(pseudonymisation) : le confier à Claude est un transfert de données personnelles à un fournisseur, Anthropic, qui
demande votre propre base légale et, dans un cadre professionnel, un accord de traitement des données ; tant qu'ils
ne sont pas masqués, il peut contenir des passages de santé, d'opinion, d'appartenance syndicale ou d'infraction
(RGPD, art. 9 et 10). Pour masquer d'abord : faites analyser le sens et appliquez vos décisions, dans l'application ou
avec `assess_gdpr_risk` puis `mask_sensitive`, puis demandez la version finale. Claude est invité à ne pas lire
l'original ; dans Claude Code, le garde-fou du plugin `gdprguardian` du projet GDPRGuardian, à installer à part, est
fait pour l'en empêcher : sans lui, rien n'empêche Claude Code d'ouvrir le fichier avec ses propres outils.

- **Claude Desktop** : Réglages › Claude › Claude Desktop › « Connecter ». L'application ajoute `gardien-rgpd` au
  fichier `claude_desktop_config.json` (une copie de sauvegarde `.bak-gardien` est gardée), puis quittez complètement
  Claude (y compris depuis la zone de notification) et relancez-le. Si vous déplacez ensuite le dossier de
  l'application, Claude ne peut plus la lancer : Réglages › Claude affiche « À reconnecter » ; cliquez sur
  « Reconnecter ».
- **Claude Code** : Réglages › Claude › Claude Code affiche la commande, avec un bouton pour la copier :

  ```
  claude mcp add --transport stdio --scope user gardien-rgpd -- "C:\Users\<vous>\Applications\GardienRGPD\GardienRGPD-mcp.exe"
  ```

- **À la main / by hand** :

  ```json
  {"mcpServers": {"gardien-rgpd": {"command": "C:\\Users\\<vous>\\Applications\\GardienRGPD\\GardienRGPD-mcp.exe", "args": []}}}
  ```

| Outil / tool | Ce qu'il fait / what it does |
|---|---|
| `anonymize_file` | Convertit un fichier local et en masque les identifiants, le range dans la bibliothèque, rend la première page de la version protégée / converts a local file and masks its identifiers, stores it, returns page 1 of the protected version |
| `get_anonymized` | Pages suivantes ; par défaut la version finale dès qu'une décision existe, sinon la version protégée, avec une note : passages sensibles pas encore masqués / next pages; by default the final version once a decision exists, otherwise the protected version, with a note that sensitive passages are not masked yet |
| `anonymize_text` | Masque les identifiants d'un texte sans le ranger / masks a text's identifiers without storing it |
| `assess_gdpr_risk` | Lance, reprend ou attend l'analyse du sens par le modèle local ; niveaux, catégories, extraits de la version protégée, sauf ce que la version finale masque / runs, resumes or awaits the local meaning analysis; levels, categories, excerpts, except what the final version masks |
| `mask_sensitive` | Applique les décisions (recommandées, toutes, ou risque élevé seulement) / applies decisions |
| `list_documents` | Liste la bibliothèque ; un titre qui répète un texte masqué dans la version finale devient « document » / lists the library; a title that repeats text masked in the final version becomes "document" |
| `guardian_status` | Versions, modèle, compteurs de la garde réseau du serveur MCP / versions, model, the MCP server's network guard counters |

Les options `mode` et `countries` d'un appel ne peuvent que renforcer la protection choisie dans l'application (mode
« fort », pays en plus), jamais l'affaiblir. Un fichier sur un lecteur réseau est refusé : copiez-le d'abord sur
l'ordinateur, ou glissez-le dans la fenêtre de l'application, puis demandez à Claude de le retrouver dans la
bibliothèque (`list_documents`). Les signalements du second niveau viennent d'un modèle local : ils sont indicatifs,
et vous restez responsable. Dans claude.ai (navigateur), un fichier joint à la conversation part chez Anthropic tel
quel, original compris : avec Claude Desktop ou Claude Code, donnez plutôt le chemin du fichier, pour que seule sa
version protégée parte. Les noms d'outils restent ceux que le garde-fou de GDPRGuardian pour Claude Code laisse passer
(`anonymize_file`, `get_anonymized`, `anonymize_text`), même si l'opération est une pseudonymisation.

**EN.** The application includes an MCP server, `GardienRGPD-mcp.exe`, so Claude can work on your documents from their
protected version: Claude gives a path, the app converts the file and masks its identifiers on the computer, and
Claude receives the protected version, framed as untrusted data. **What goes to Anthropic.** If you connect Claude,
the documents you give it go to Anthropic in their protected version: identifiers masked, but sensitive passages in
clear until you (or Claude) mask them. Without Claude, nothing leaves this computer. That text is still personal data
(pseudonymisation): giving it to Claude is a transfer of personal data to a provider, Anthropic, which needs your own
legal basis and, in a professional setting, a data processing agreement; until they are masked, it may contain
health, opinion, trade-union or offence passages (GDPR Art. 9 and 10). To mask first: have the meaning analysed and
apply your decisions, in the app or with `assess_gdpr_risk` then `mask_sensitive`, then ask for the final version.
Claude is asked not to read the original; in Claude Code, the guardrail of the GDPRGuardian project's `gdprguardian`
plugin, installed separately, is designed to prevent it: without it, nothing stops Claude Code from opening the file
with its own tools. Claude Desktop: Settings > Claude > Claude Desktop > "Connect", then fully quit and restart
Claude; if you later move the application's folder, Settings > Claude shows "Needs reconnecting": click "Reconnect".
Claude Code: copy the command shown in Settings > Claude > Claude Code. A call's `mode` and `countries` options can
only strengthen the protection chosen in the app ("fort" mode, extra countries), never weaken it. A file on a network
drive is refused: copy it to the computer first, or drag it into the app's window, then ask Claude to find it in the
library (`list_documents`). Second-level flags come from a local model: they are indicative and you remain
responsible. In claude.ai (browser), a file attached to the conversation
goes to Anthropic as is, original included: with Claude Desktop or Claude Code, give the file path instead, so that
only its protected version goes. Tool names stay those that GDPRGuardian's Claude Code guardrail lets through, even
though the operation is pseudonymisation.

## Scores mesurés / Measured scores

Le second niveau est probabiliste : nous publions ses scores, bons ou mauvais, avec la méthode. **Corpus** :
`eval/corpus_risque.jsonl`, 160 passages courts en français, fictifs et dont les identifiants sont déjà masqués (110
positifs, dont 35 à deux catégories ; 50 négatifs, dont 45 pièges comme « la santé financière de l'entreprise »).
**Annotation** : un seul annotateur, l'assistant d'IA Claude, qui a aussi écrit les textes, à la demande du responsable
du projet ; aucun second annotateur, aucun accord inter-annotateurs mesuré. **Méthode** : chaque passage traverse la
chaîne complète ; précision, rappel et F1 par catégorie présente ou absente, taux de faux positifs sur les négatifs,
part d'extraits vérifiés, latence ; le filet lexical seul, le modèle seul et les deux ensemble, pour que l'apport de
chacun soit visible. **Portée** : des passages courts et propres, écrits par un modèle de langage, une proportion de
positifs choisie : ces scores sont **indicatifs** et ne prédisent pas ceux obtenus sur vos documents. **Réglage** :
l'invite livrée, `risque-1.1`, a été réglée uniquement sur un jeu de mise au point séparé
(`eval/mise_au_point.jsonl`, 96 passages fictifs écrits à part), jamais sur ce corpus, qui ne sert qu'à mesurer ; les
mesures de l'invite précédente, `risque-1.0`, restent dans `benchmarks/`. Détail : [eval/README.md](eval/README.md),
[docs/GOUVERNANCE.md](docs/GOUVERNANCE.md) § 5 et § 10.

**EN.** The second level is probabilistic: we publish its scores, good or bad, with the method. **Corpus**: 160 short
French passages, fictitious, with identifiers already masked (110 positives, 35 with two categories; 50 negatives, 45
of them traps). **Labelling**: a single annotator, the Claude AI assistant, which also wrote the texts, at the project
owner's request; no second annotator, no inter-annotator agreement measured. **Method**: each passage goes through
the whole chain; precision, recall and F1 per category present or absent, false-positive rate on negatives,
verified-excerpt rate, latency; lexical net alone, model alone and both together. **Scope**: short clean
model-written passages and a chosen positive rate: these scores are **indicative** and do not predict results on
your documents. **Tuning**: the shipped prompt, `risque-1.1`, was tuned only on a separate tuning set
(`eval/mise_au_point.jsonl`, 96 fictitious passages written separately), never on this corpus, which is only used to
measure; the previous prompt's (`risque-1.0`) measurements stay in `benchmarks/`.

<!-- mesures:debut -->
Mesure du 29 novembre 2026 : version 1.0.0, invite `risque-1.1` (empreinte `27168e1e195c8c53`), modèle
`Olala-v1.0-mini-7A1B-q5_k_m.gguf` (sha256 `ed353d2632c406be…`), fork llama.cpp d'OVHai `55c22dca0c`, PC de 16
cœurs et 32 Go, calcul sur le processeur seul, une requête à la fois ; 160 passages en 319 s, aucune analyse
impossible. Rapport
complet : [benchmarks/risk-2026-11-29-risque-1.1.md](benchmarks/risk-2026-11-29-risque-1.1.md). *Measured on
29 November 2026 with the same setup; full report linked above.*

| Configuration | Précision / precision | Rappel / recall | F1 | Négatifs signalés à tort / false positives on negatives | Extraits vérifiés / verified excerpts | Latence médiane par passage / median latency per passage |
|---|---:|---:|---:|---:|---:|---:|
| Filet lexical seul / lexical net alone | 73 % | 45 % | 55 % | 36 % | — | — |
| Modèle seul / model alone | 96 % | 96 % | 96 % | 8 % | 99 % | 1,8 s |
| Modèle et filet (l'application) / model and net (the app) | 83 % | 98 % | 90 % | 44 % | 99 % | 1,8 s |

« — » : sans objet (le filet cite le mot qu'il a trouvé ; il ne fait pas appel au modèle). *"—": not applicable (the
net quotes the word it found and does not call the model).*

**Lire ces chiffres.**
- Le tableau compte les passages : un passage sensible est-il signalé, un passage anodin laissé tel quel ? Nommer la
  bonne catégorie est plus difficile : F1 par catégorie (micro / macro) de 64 % / 65 % pour le modèle seul et de
  66 % / 68 % pour l'application. Les catégories les plus faibles dans l'application : personne reconnaissable
  (29 %), infraction (53 %), évaluation au travail (54 %), habitudes et déplacements (55 %).
- Dans l'application, 44 % des passages anodins reçoivent au moins un signalement, surtout du filet lexical, au
  niveau « Risque faible » : rien n'est masqué sans vous, et le masquage n'est recommandé que pour 4 passages anodins
  sur 50 (8 %).
- 149 des 150 extraits cités par le modèle se retrouvent dans le passage (99 %) ; un extrait introuvable ne peut pas
  dépasser « Risque faible ». Ces extraits recoupent l'extrait de référence dans 74 % des cas.
- Un passage court (1 à 3 phrases) prend 1,8 s en médiane, 3,6 s pour les 5 % les plus lents, sur ce PC.
- Par rapport à l'invite précédente, `risque-1.0` (même corpus, même modèle,
  [benchmarks/risk-2026-11-29.md](benchmarks/risk-2026-11-29.md)) : F1 par passage 95 % → 96 %, F1 par catégorie
  micro 60 % → 64 % et macro 61 % → 65 %, rappel de l'application 95 % → 98 % ; en contrepartie, recoupement des
  extraits 86 % → 74 % et latence médiane 1,69 s → 1,83 s. Sur le jeu de mise au point, le réglage avait fait gagner
  bien plus (micro 57 % → 71 %) : c'est la mesure sur ce corpus, jamais utilisé pour régler `risque-1.1`, qui compte.

**Reading these figures.**
- The table counts passages: is a sensitive passage flagged, an innocuous one left alone? Naming the right category
  is harder: per-category F1 (micro / macro) of 64% / 65% for the model alone and 66% / 68% for the app. Weakest
  categories in the app: re-identification (29%), offences (53%), workplace assessment (54%), habits and movements
  (55%).
- In the app, 44% of innocuous passages get at least one flag, mostly from the lexical net, at the "Low risk" level:
  nothing is masked without you, and masking is recommended for only 4 innocuous passages out of 50 (8%).
- 149 of the model's 150 excerpts are found in the passage (99%); an excerpt that cannot be found never goes above
  "Low risk". These excerpts overlap the reference excerpt in 74% of cases.
- A short passage (1 to 3 sentences) takes 1.8 s at the median, 3.6 s for the slowest 5%, on this PC.
- Versus the previous prompt, `risque-1.0` (same corpus and model): passage F1 95% → 96%, category micro F1
  60% → 64% and macro 61% → 65%, app recall 95% → 98%; in exchange, excerpt overlap 86% → 74% and median latency
  1.69 s → 1.83 s. On the tuning set the gain was much larger (micro 57% → 71%): the figure to trust is this corpus,
  never used to tune `risque-1.1`.
<!-- mesures:fin -->

Le premier niveau a ses propres scores, publiés par GDPRGuardian selon son protocole public : ils ne mesurent que les
identifiants directs. *The first level has its own scores, published by GDPRGuardian under its public protocol: they
only measure direct identifiers.*

## Limites / Limits

- **Une première barrière, pas une certification.** Le premier niveau masque des identifiants directs, pas tous ; le
  second repère des passages sensibles, pas tous. Des détails de contexte (fonction rare, lieu, date) peuvent encore
  permettre de reconnaître quelqu'un. *A first barrier, not a certification; context details may still identify
  someone.*
- **Un nom de famille rare qui est aussi un mot courant peut rester en clair** après un prénom écrit sans civilité :
  « Camille Lapin » devient « [PERSONNE_1] Lapin ». Les noms fréquents (Petit, Blanc, Fontaine…) sont masqués. Le mot
  reste visible à la relecture, juste après la balise ; ajoutez-le dans Réglages › Protection › « Toujours masquer »
  pour les prochains documents, ou masquez le passage. *A rare surname that is also a common word may stay in clear
  after a given name written without a civility ("Camille Lapin" becomes "[PERSONNE_1] Lapin"); frequent ones are
  masked. It stays visible in the review, right after the tag: add it under Settings > Protection > "Always mask" for
  the next documents, or mask the passage.*
- **Une pseudonymisation, pas une anonymisation** : le texte produit reste une donnée personnelle au sens du RGPD.
  *Pseudonymisation, not anonymisation: the output is still personal data under the GDPR.*
- **Le modèle peut se tromper dans les deux sens** : manquer un passage sensible, en particulier une révélation
  indirecte, ou en signaler un à tort. L'évaluation est indicative ; c'est vous qui décidez. *The model can be wrong
  either way; the assessment is indicative and you decide.*
- **Avec Claude, la version protégée part chez Anthropic**, passages sensibles compris tant qu'ils ne sont pas
  masqués. *With Claude, the protected version goes to Anthropic, sensitive passages included until masked.*
- **Pas d'OCR** : une page numérisée sans couche de texte n'est pas lue ; elle est signalée « page numérisée sans
  texte ». *No OCR: a scanned page without a text layer is not read; it is reported as such.*
- **Le français d'abord** : la taxonomie, les indices lexicaux, l'invite et le corpus de mesure sont en français ;
  d'autres langues ne sont pas mesurées. *French first: other languages are not measured.*
- **Sur le processeur** : l'analyse du sens prend du temps, davantage en mode économie de mémoire ; un long document
  demande de la patience. *On the CPU: meaning analysis takes time, more in low-memory mode.*
- **Le fichier dans son format garde la mise en page**, et une mise en page (modèle, styles, polices) peut laisser
  deviner l'organisation d'origine ; une police n'est remplacée que si son nom montre une valeur masquée, les autres
  restent ; le Word ou le PDF en texte seul ne gardent pas la mise en page. Les symboles décoratifs Word d'un en-tête
  ou d'un pied de page (flèches Wingdings…) sont retirés, comptés comme texte non lu, car Gardien ne les lit pas ; une
  zone de texte Word remplie d'une image devient encore « [objet retiré] ». Un fichier recréé peut, sur certaines
  versions d'Office, proposer une réparation. Le texte seul est toujours là. *The same-format file keeps the layout,
  and a layout (template, styles, fonts) may hint at the source organisation; a font is replaced only when its name
  shows a masked value, the others stay; the text-only Word or PDF file keeps no layout. Decorative Word symbols in a
  header or footer (Wingdings arrows…) are removed and counted as text not read, since Gardien does not read them; a
  Word text box filled with a picture still becomes "[object removed]". A rebuilt file may make some Office versions
  offer a repair. Text only is always available.*
- **Un grand classeur demande du temps** : son fichier dans son format se prépare après la lecture (le menu affiche
  « Préparation du fichier… » : environ 8 s après la lecture pour 20 000 lignes, 26 s pour 60 000), et l'export de
  sa version finale prend aussi quelques secondes (environ 9 s pour 20 000 lignes, 35 s pour 60 000) ; mesuré sur un
  Intel Core i7-14650HX. Sur un ordinateur plus lent ou très chargé, comptez plusieurs fois plus : le même PC, ralenti
  par une charge prolongée, a mis 114 s à préparer le classeur de 60 000 lignes. Le délai accordé à la création du
  fichier grandit donc avec la taille du document. Pendant un export, l'Exporter de ce document est grisé et
  « Création du fichier… » s'affiche. *A large workbook takes time: its same-format file is prepared after reading
  (the menu shows "Preparing the file…": about 8 s after reading for 20,000 rows, 26 s for 60,000), and exporting its
  final version takes seconds too (about 9 s for 20,000 rows, 35 s for 60,000); measured on an Intel Core i7-14650HX.
  On a slower or very busy computer, expect several times more: the same PC, slowed down by sustained load, took
  114 s to prepare the 60,000-row workbook, so the time allowed to build the file grows with the document's size.
  During an export that document's Export menu is greyed out and "Creating the file…" is shown.*
- **Windows seulement**, exécutable non signé (avertissement SmartScreen). *Windows only; unsigned executable.*
- **L'original reste chiffré sur l'ordinateur** tant que la durée de conservation choisie n'est pas écoulée (30 jours
  par défaut, réglable dans Réglages › Confidentialité), pour la vue « Original » ; désactivez « Garder l’original,
  chiffré » pour ne garder que la version protégée. Ces deux réglages valent aussi pour les originaux déjà gardés :
  désactiver « Garder l’original, chiffré » les efface, raccourcir la durée efface ceux qui l'ont dépassée.
  L'application dit d'abord combien d'originaux seraient effacés et demande de confirmer (« Effacer maintenant ») ;
  « Annuler » ne change rien. *The original stays encrypted on the computer for the chosen retention period (30 days
  by default, set in Settings > Privacy); turn off "Keep the original, encrypted" to keep only the protected version.
  Both settings also apply to originals already kept: turning it off erases them, a shorter period erases those past
  it; the app first says how many would be erased and asks you to confirm ("Erase now"); "Cancel" changes nothing.*
- **Pas d'import par chemin depuis un lecteur réseau.** Dans la fenêtre de l'application, un fichier choisi sur un
  partage, un lecteur réseau (y compris un lecteur mappé comme `H:`) ou par un lien vers un partage est refusé, sans
  que le partage soit contacté : « Ce fichier est sur un lecteur réseau. Copiez-le d’abord sur cet ordinateur, ou
  glissez-le dans la fenêtre. » Glisser le même fichier dans la fenêtre fonctionne : son contenu est envoyé en
  mémoire. La boîte « Ouvrir » démarre dans « Documents » seulement s'il est sur un disque local, sinon dans votre
  dossier de profil local. Le modèle d'IA et les exports suivent la même règle (copier le modèle sur l'ordinateur ;
  enregistrer dans un dossier de cet ordinateur).
  *No import by path from a network drive: in the application window, a file picked on a share, a network drive
  (mapped drives such as `H:` included) or through a link to a share is refused without contacting the share: "This
  file is on a network drive. Copy it to this computer first, or drag it into the window." Dragging the same file
  into the window works: its content is uploaded in memory. The Open dialog starts in Documents only when it is on a
  local disk, otherwise in your local profile folder. The AI model and exports follow the same rule.*

## Construire depuis les sources / Build from source

```powershell
uv sync                           # Python 3.12 et dépendances dans .venv / Python 3.12 and dependencies in .venv
pwsh -File tools\build.ps1        # interface, moteur local, exécutables, licences, test de fumée, zip
uv run pytest -m "not llm"        # tests rapides / fast tests
```

Il faut aussi Node.js 22.18 ou plus (interface) et git. `tools\build.ps1` compile au besoin le moteur local avec
`tools\build_llama.ps1`, sans rien installer sur le poste ; `-WithModel <fichier.gguf>` produit l'édition hors ligne.
Les sources et les outils sont épinglés (commit du fork, llvm-mingw, CMake, Ninja, `uv.lock`, `package-lock.json`) ;
la construction n'est pas reproductible au bit près : deux constructions du même commit donnent des empreintes
différentes. Elle refuse de livrer un fichier qui cite le chemin du dépôt ou le profil Windows de qui construit. Des
roues de l'amont contiennent des chemins de leur propre poste de construction : `gdprguardian_core`, et cinq roues
qui citent `C:\Users\runneradmin`, le compte partagé des exécuteurs de GitHub Actions (voir
[THIRD_PARTY.md](THIRD_PARTY.md)). La CI construit de même ([.github/workflows](.github/workflows)), mais sur ces
exécuteurs elle ne cherche que le chemin du dépôt : leur profil Windows est ce compte partagé, sans nom de personne.
Contribuer : [CONTRIBUTING.md](CONTRIBUTING.md).

**EN.** You also need Node.js 22.18+ (UI) and git. `tools\build.ps1` builds the local engine when needed with
`tools\build_llama.ps1`, installing nothing system-wide; `-WithModel <file.gguf>` produces the offline edition. Sources
and tools are pinned (fork commit, llvm-mingw, CMake, Ninja, lock files); the build is not bit-for-bit reproducible:
two builds of the same commit give different digests. It refuses to ship a file that quotes the repository path or
the builder's Windows profile. Upstream wheels contain paths from their own build machines: `gdprguardian_core`, and
five wheels quoting `C:\Users\runneradmin`, the shared account of GitHub Actions runners (see THIRD_PARTY.md). CI
builds the same way, but on those runners it only searches for the repository path: their Windows profile is that
shared account, with no person's name. Contributing: [CONTRIBUTING.md](CONTRIBUTING.md).

## Nous écrire / Contact us

**FR.** Dans l'application, Aide › Nous écrire : quatre formulaires guidés, « Proposer une idée », « Signaler une
lenteur », « Un identifiant mal traité » et « Autre problème » ; votre message est d'abord vérifié par le moteur
lui-même pour y repérer des données personnelles, puis la page GitHub s'ouvre dans votre navigateur, préremplie :
l'application n'envoie rien elle-même, c'est votre navigateur qui transmet le texte à github.com, dans l'adresse de la
page ; il ne devient public que si vous l'envoyez sur GitHub. Ces formulaires sont ceux du projet GDPRGuardian
([ouvrir une issue](https://github.com/FlowLineIntegration/GDPRGuardian/issues/new/choose)) : un identifiant resté
visible ou masqué à tort y est signalé au moteur du premier niveau. Un passage que l'IA locale a mal jugé (passage
sensible non signalé, ou signalé à tort) se signale dans les issues de ce dépôt, avec le formulaire « Identifiant ou
passage mal traité » ([ouvrir une issue](../../issues/new/choose)). **Ne collez jamais de données personnelles
réelles**, ni dans l'application ni sur GitHub : reproduisez le problème avec un exemple fictif. Une faille de
sécurité se signale en privé ([SECURITY.md](SECURITY.md)).

**EN.** In the app, Help > Write to us: four guided forms, "Suggest an idea", "Report slowness", "A mishandled
identifier" and "Another problem"; your message is first checked by the engine itself for personal data, then the
prefilled GitHub page opens in your browser: the app sends nothing itself, your browser passes the text to github.com
in the page address, and it only becomes public if you submit it on GitHub. These forms are the GDPRGuardian
project's ([open an issue](https://github.com/FlowLineIntegration/GDPRGuardian/issues/new/choose)): an identifier
left visible or masked by mistake is reported there, to the first-level engine. A passage the local AI judged wrongly
(a sensitive passage not flagged, or one flagged by mistake) is reported in this repository's issues, with the
"Mishandled identifier or passage" form ([open an issue](../../issues/new/choose)). **Never paste real personal
data**, in the app or on GitHub: reproduce the problem with a fictitious example. Report security vulnerabilities
privately ([SECURITY.md](SECURITY.md)).

## Crédits / Credits

- [Flow Line Intégration](https://www.flowlineintegration.com/) offre l'application ; conception : Guillaume CLEMENT,
  CTO Data & IA. *Flow Line Intégration offers the application; design: Guillaume CLEMENT, CTO Data & AI.*
- [GDPRGuardian](https://github.com/FlowLineIntegration/GDPRGuardian) 1.0.2, le moteur du premier niveau (MIT).
- **Olala 1.0 mini**, d'OVH LLM SAS (OVHai LLM, groupe OVHcloud), Apache 2.0, avec son fichier `NOTICE`
  ([licenses/olala](licenses/olala)).
- Le **fork llama.cpp d'OVHai** ([OVHai-LLM/llama.cpp](https://github.com/OVHai-LLM/llama.cpp)), MIT, The ggml
  authors, avec les composants qu'il embarque (cpp-httplib, nlohmann/json…) ; compilé avec llvm-mingw.
- Polices **GR Sans** et **GR Mono**, sous-ensembles de Red Hat Text et Red Hat Mono, SIL Open Font License 1.1 ;
  icônes **Lucide**, ISC.
- pywebview, le SDK WebView2 de Microsoft, FastAPI, le SDK MCP et les autres composants, avec leurs licences :
  [THIRD_PARTY.md](THIRD_PARTY.md).

## Avertissement / Disclaimer

**FR.** Gardien RGPD Local est un outil expérimental et open source, pour contribuer au respect du RGPD : il aide à
repérer et à masquer les données personnelles de vos documents avant de les partager, sans suffire à assurer la
conformité. Le logiciel (licence MIT) est fourni en l'état, sans garantie. Le premier niveau masque des identifiants
directs, pas tous. Le second niveau lit le sens, à titre indicatif : un modèle d'IA local signale des passages
sensibles (santé, opinions, infractions…) ; il peut en manquer et en signaler à tort, et c'est vous qui décidez de
les masquer. Les identifiants directs sont remplacés par des balises ; le texte produit ne contient aucune table de
correspondance. Au sens du RGPD, c'est une pseudonymisation, pas une anonymisation : des détails de contexte peuvent
encore permettre de reconnaître quelqu'un, et l'original reste chiffré sur cet ordinateur pendant la durée de
conservation choisie. Traitez le résultat comme des données personnelles et vérifiez-le avant de vous y fier. Passer
un document dans l'outil est déjà un traitement de données personnelles : vous en restez responsable. Le traitement a
lieu sur votre ordinateur. Sans Claude, l'application n'envoie aucun document à Flow Line Intégration ni à un tiers. Si
vous connectez Claude, les documents que vous lui confiez partent chez Anthropic dans leur version protégée : identifiants
masqués, mais passages sensibles en clair tant que vous (ou Claude) ne les avez pas masqués ; ce transfert relève de
votre responsabilité. Dans toute la mesure permise par la loi, et sans préjudice des droits qu'elle ne permet pas
d'écarter, Flow Line Intégration et les auteurs du projet déclinent toute responsabilité quant à l'usage que vous
faites de l'outil et de ses résultats. Ni certification ni conseil juridique.

**EN.** GDPR Guardian Local is an experimental, open-source tool to help with GDPR compliance: it helps you find and
mask the personal data in your documents before sharing them, but is not enough on its own to ensure compliance. The
software (MIT licence) is provided as is, without warranty. The first level masks direct identifiers, not all of
them. The second level reads meaning, as an indication: a local AI model flags sensitive passages (health, opinions,
offences…); it can miss some and flag others wrongly, and you decide whether to mask them. Direct identifiers are
replaced with placeholders; the output contains no mapping table. Under the GDPR, this is pseudonymisation, not
anonymisation: context details may still let someone be recognised, and the original stays encrypted on this computer
for the retention period you chose. Treat the output as personal data and check it before relying on it. Running a
document through the tool is itself processing of personal data: you remain responsible for it. Processing happens on
your computer. Without Claude, the application sends no document to Flow Line Intégration or to any third party. If
you connect Claude, the documents you give it go to Anthropic in their protected version: identifiers masked, but sensitive
passages in clear until you (or Claude) mask them; that transfer is your responsibility. To the fullest extent
permitted by law, and without prejudice to rights it does not allow to be excluded, Flow Line Intégration and the
project's authors accept no liability for the use you make of the tool or of its results. Neither a certification nor
legal advice.

## Licence / License

MIT ([LICENSE](LICENSE)). Les composants de tiers gardent leur licence : [THIRD_PARTY.md](THIRD_PARTY.md),
[licenses/](licenses/). *Third-party components keep their own licences.*
