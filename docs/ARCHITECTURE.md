# Architecture

[Gardien RGPD Local](../README.md) 1.0.0. Comment l'application est découpée, où vont les données, comment elle se
protège et comment on vérifie qu'elle reste hors ligne. Le contrat détaillé entre modules est dans
[SPEC.md](SPEC.md) ; la gouvernance de l'étage LLM dans [GOUVERNANCE.md](GOUVERNANCE.md) ; le moteur local dans
[LOCAL-LLM.md](LOCAL-LLM.md).

**EN.** How the application is split, where data goes, how it protects itself and how to check that it stays
offline. The module contract is in [SPEC.md](SPEC.md); the LLM stage governance in [GOUVERNANCE.md](GOUVERNANCE.md);
the local engine in [LOCAL-LLM.md](LOCAL-LLM.md).

## 1. Invariants

1. **Aucune connexion de l'application vers l'extérieur**, sauf une, explicite et demandée : le téléchargement unique
   du modèle. Si vous connectez Claude, les documents que vous lui confiez partent chez Anthropic dans leur version
   protégée : identifiants masqués, mais passages sensibles en clair tant que vous (ou Claude) ne les avez pas
   masqués. Sans Claude, rien ne quitte cet ordinateur.
   *No outbound connection from the app except one, explicit and requested: the one-time model download. If you
   connect Claude, the documents you give it go to Anthropic in their protected version: identifiers masked, but
   sensitive passages in clear until you (or Claude) mask them. Without Claude, nothing leaves this computer.*
2. **Le modèle ne lit que la version protégée** : le texte dont le premier niveau a déjà masqué les identifiants.
   Ce texte est pseudonymisé, pas anonymisé, au sens du RGPD ([GOUVERNANCE.md](GOUVERNANCE.md) § 2 bis).
   *The model only reads the protected version, whose identifiers the first level has already masked; that text is
   pseudonymised, not anonymised, under the GDPR.*
3. **Aucun contenu dans les journaux** : ni texte, ni extrait, ni valeur, ni nom de fichier.
   *No content in logs: no text, excerpt, value or file name.*
4. **Le code décide des niveaux, l'humain décide du masquage.**
   *Code sets the levels; the human decides the masking.*
5. **Tout est épinglé et vérifiable** : roues du moteur (empreintes de l'amont), fork llama.cpp (commit), modèle
   (révision et SHA-256), dépendances (`uv.lock`, `package-lock.json`).
   *Everything is pinned and checkable: engine wheels, fork commit, model revision and SHA-256, lock files.*

## 2. Processus / Processes

```
GardienRGPD.exe  (fenêtre / windowed, une seule instance / single instance)
 ├─ fil principal / main thread : pywebview 6 (WinForms + WebView2)
 │     └─ affiche / shows  http://127.0.0.1:<port>/?k=<clé de lancement / launch key>
 ├─ serveur FastAPI + uvicorn sur / on 127.0.0.1:<port aléatoire / random port>
 │     API JSON, flux d'événements (SSE), interface construite (Vite)
 ├─ pipeline (fils de travail / worker threads) :
 │     import → conversion → identifiants masqués → sections → indices → analyse → décisions → exports
 ├─ enfants « bac à sable » de conversion (multiprocessing spawn, Job Object : mémoire plafonnée,
 │     aucun sous-processus, tués avec le parent ; garde réseau installée à leur naissance)
 │     / conversion sandbox children (network guard installed at birth)
 │     y compris le fichier dans son format / including the same-format file :
 │     gardien.samefmt.worker:protect (juste après « prêt », un fichier à la fois / right after "ready", one
 │     file at a time), :finalize (à l'export / at export),
 │     :as_presentation (.ppsx/.potx avant conversion / before conversion)
 └─ llama-server.exe  (Job Object KILL_ON_JOB_CLOSE : meurt avec son parent / dies with its owner)
       127.0.0.1, port libre, clé d'API aléatoire, --no-webui, --device none (processeur seul / CPU only)

GardienRGPD-mcp.exe  (console masquée / hidden console, lancé par Claude / started by Claude)
 ├─ JSON-RPC sur stdin/stdout (SDK MCP 2.x), s'arrête à la fin de stdin / exits on stdin EOF
 ├─ même bibliothèque que la fenêtre / same library as the window (SQLite WAL + coffre / vault)
 └─ réutilise le llama-server de la fenêtre (data\llm\server.json) ou lance le sien
       / reuses the window's llama-server or starts its own

msedgewebview2.exe  (runtime WebView2 de Microsoft / Microsoft's WebView2 runtime) : rendu de l'interface
```

- **Deux exécutables, un dossier.** PyInstaller « onedir » : `GardienRGPD.exe` et `GardienRGPD-mcp.exe` partagent
  `_internal\` (Python, dépendances, interface, `runtime\llama`, licences). Chaque point d'entrée installe la garde
  réseau puis appelle `multiprocessing.freeze_support()`, avant tout le reste : le bac à sable de conversion relance
  l'exécutable, et chaque processus de conversion exécute ces deux lignes avant que `freeze_support()` lui donne la
  main.
  *Two executables, one folder, sharing `_internal\`; each entry point installs the network guard and then calls
  `freeze_support()`, before anything else: the conversion sandbox relaunches the executable, and each conversion
  process runs those two lines before `freeze_support()` takes over.*
- **Une seule fenêtre.** Un mutex nommé empêche une seconde instance de l'interface ; le serveur MCP n'en a pas :
  Claude Desktop et Claude Code lancent chacun le leur.
  *A named mutex prevents a second UI instance; the MCP server has none: each Claude client starts its own.*
- **Un seul llama-server partagé.** `server.json` (pid, port, clé, empreinte du modèle, propriétaire) et un verrou
  permettent à un processus de réutiliser un serveur sain plutôt que d'en charger un second (6 Go de modèle).
  *One shared llama-server: `server.json` plus a lock let a process reuse a healthy server instead of loading a
  second one.*
- **Une bibliothèque partagée.** La fenêtre et le serveur MCP lisent et écrivent la même bibliothèque : chaque
  lecture-modification-écriture d'un document se fait sous un verrou du système propre à ce document
  (`locks\<id>.lock`) ; une analyse a un propriétaire (pid et heure de création du processus) ; une demande d'arrêt
  passe par la base ; chaque processus montre les changements de l'autre (veille toutes les 2 s) et remet dans un état
  sûr le travail d'un processus arrêté (toutes les 30 s) : les passages déjà lus sont gardés et, s'il en manque,
  l'analyse est dite partielle et se reprend ensuite là où il manque des passages.
  *One shared library: every read-modify-write of a document runs under a per-document OS lock; an analysis has an
  owner (pid plus process create time); a stop request goes through the database; each process shows the other's
  changes (every 2 s) and puts the work of a stopped process back in a safe state (every 30 s): passages already read
  are kept and, if some are missing, the analysis is marked partial and can then be resumed where they are missing.*
- **Le fichier dans son format, lu et écrit dans le bac à sable.** Pour un .docx, .pptx, .xlsx, .odt, .odp, .ods,
  .csv ou .tsv (et un .xls ou .xlsb, rendu en .xlsx de valeurs seulement), la version protégée est aussi recréée dans
  le format du document, juste après que le document est prêt : un seul travailleur de fond, dans l'ordre d'arrivée
  et un fichier à la fois, garde les octets de l'original en mémoire, jamais sur le disque, jusqu'à la fin de cette
  préparation (état « preparing », que l'interface montre par « Préparation du fichier… »). Construit pendant l'ajout,
  ce fichier retardait les grands classeurs : 14,4 s au lieu de 3,4 s pour 20 000 lignes. Si Gardien se ferme avant
  la fin, le fichier est dit indisponible (`file_interrupted`) au lancement suivant ; les exports en texte, le Word et
  le PDF en texte seul restent. Toute lecture ou écriture d'un fichier zip ou XML du document se fait dans un enfant
  du bac à sable de conversion du moteur (`gardien.samefmt.worker:protect` pendant cette préparation,
  `gardien.samefmt.worker:finalize` à l'export de la version finale ; `gardien.samefmt.worker:as_presentation` remet
  un diaporama .ppsx ou un modèle .potx au type « présentation » que le convertisseur accepte, contenu inchangé), avec
  les limites du convertisseur (taille, taux de compression, profondeur XML, aucune DTD) ; il ne rend que du JSON ou
  le fichier en base64. Le fichier est reconstruit à partir de listes de ce qui est gardé (parties, éléments,
  attributs) ; chaque valeur d'attribut qui reste est comparée aux valeurs masquées (hors mots que la norme du format
  écrit elle-même, comme une couleur nommée ou un mot énuméré ; nombres, codes de langue et couleurs compris), et une
  correspondance refuse le fichier (`file_residual`) ; un tableur passe alors au classeur des seules valeurs. Les
  noms de polices sont comparés dans tous les formats : une police dont le nom montre une valeur masquée est
  remplacée par une police courante (Calibri, Liberation Sans) au lieu de faire refuser le fichier. Un fichier
  préparé avec un format de carte plus ancien (carte sans `"v": 3`) n'est jamais servi (`older_document`). Sans bac
  à sable, pas de fichier (`file_sandbox`), jamais de repli dans le processus principal ; les exports en texte
  restent.
  Le Word et le PDF en texte seul sont construits dans le processus principal à partir du Markdown de Gardien : ils ne
  lisent aucun fichier du document (seulement la police de Windows, pour le PDF, et le modèle vierge de python-docx,
  pour le Word).
  *The same-format file, read and written in the sandbox: for a .docx, .pptx, .xlsx, .odt, .odp, .ods, .csv or .tsv
  (and an .xls or .xlsb, written as a values-only .xlsx) the protected version is also rebuilt in the document's own
  format, right after the document is ready: one background worker, first come first served and one file at a time,
  holds the original's bytes in memory, never on disk, until that build ends (state "preparing", which the UI shows as
  "Preparing the file…"). Built during the import, that file delayed large workbooks: 14.4 s instead of 3.4 s for
  20,000 rows. If Gardien closes before the end, the file is reported unavailable (`file_interrupted`) at the next
  start; the text exports and the text-only Word and PDF files stay. Every zip or XML parse or write of a document
  file runs in a child of the engine's conversion sandbox (`gardien.samefmt.worker:protect` during that build,
  `gardien.samefmt.worker:finalize` when the final version is exported; `gardien.samefmt.worker:as_presentation`
  gives a .ppsx slideshow or .potx template the presentation type the converter accepts, content unchanged), with the
  converter's own limits; it returns only JSON or the file in base64. The file is rebuilt from lists of what is kept
  (parts, elements, attributes); every attribute value left is checked against the masked values (except words the
  format's standard itself writes, such as a colour name or an enumerated word; numbers, language codes and colours
  included), and a match refuses the file (`file_residual`); a spreadsheet then falls back to the values-only
  workbook. Font names are checked in every format: a font whose name shows a masked value is replaced by a common
  font (Calibri, Liberation Sans) instead of refusing the file. A file prepared with an older map format (map without
  `"v": 3`) is never served (`older_document`). Without the sandbox there is no file (`file_sandbox`), never an
  in-process fallback; the text exports stay. The text-only Word and PDF files are built in the main process from
  Gardien's own Markdown: they parse no document file (only the Windows font, for the PDF, and python-docx's blank
  template, for the Word file).*
- **Démarrage.** La garde réseau s'installe en premier dans chaque processus Python de l'application, y compris
  ceux qui convertissent les documents (§ 5) ; le bac à sable de conversion est préchauffé en arrière-plan ; le
  modèle n'est chargé qu'à la première analyse.
  *Start-up: the network guard is installed first in every Python process of the app, conversion processes included
  (§ 5); the sandbox is prewarmed; the model loads at the first analysis.*

## 3. Données / Data

Dossier de données / data folder : `%LOCALAPPDATA%\GardienRGPD` ; ou `GARDIEN_HOME` ; ou, en édition portable
(`portable.txt` à côté de l'exécutable), le dossier `donnees` à côté de l'exécutable. En édition portable, le modèle
est rangé à part, dans le dossier `models` à côté de `GardienRGPD.exe` (téléchargé ou importé là), hors du dossier
`donnees` protégé : une copie de l'application emporte le modèle. Cela ne permet pas à un autre compte Windows de se
servir de la clé telle quelle : sur NTFS, il est arrêté au démarrage (`data_dir_denied`, ci-dessous) ; il copie alors
l'application sans le dossier `donnees`, et le dossier `models` vient avec la copie : pas de second téléchargement.
Sur FAT ou exFAT, sans droits d'accès, l'application démarre, mais les documents enregistrés sous un autre compte ne
se déchiffrent pas (DPAPI, ci-dessous). Un modèle déjà rangé dans `donnees\models` est encore trouvé. Hors édition
portable, le modèle se télécharge dans le dossier de données (`models\`) ; un modèle posé dans `models` à côté de
l'exécutable reste trouvé, par exemple après la suppression de `portable.txt`, et rien n'est téléchargé de nouveau.
*Data folder: `%LOCALAPPDATA%\GardienRGPD`, or `GARDIEN_HOME`, or, in the portable edition, `donnees` next to the
executable. In the portable edition the model is stored apart, in the `models` folder next to `GardienRGPD.exe`
(downloaded or imported there), outside the protected `donnees` folder, so a copy of the application takes the model
along. That does not let another Windows account use the key as it is: on NTFS it is stopped at start
(`data_dir_denied`, below), then copies the application without the `donnees` folder, and the `models` folder comes
along with the copy, with no second download. On FAT/exFAT (no access rights) the app starts, but documents saved
under another account cannot be decrypted (DPAPI, below). A model already in `donnees\models` is still found.
Otherwise the model is downloaded to the data folder; a model in `models` next to the executable is still found, for
example after `portable.txt` is deleted, and nothing is downloaded again.*

**Droits d'accès du dossier.** Quand l'application crée ce dossier, elle lui donne une liste d'accès protégée (DACL,
SDDL `D:P(A;OICI;FA;;;<SID de l'utilisateur>)(A;OICI;FA;;;SY)`) : l'utilisateur courant et SYSTEM, contrôle total,
sans héritage du dossier parent ; tout ce qui est créé dedans en hérite, et les administrateurs n'y figurent plus. Un
dossier qui existe déjà est laissé tel quel. Un échec ne bloque jamais le démarrage : le dossier est créé normalement
et le journal technique le note. En édition portable sur un support NTFS, le dossier `donnees` n'est donc utilisable
que par le compte Windows qui l'a créé (ses documents, chiffrés par DPAPI, sont de toute façon illisibles pour un
autre compte). Un autre compte qui lance l'application n'obtient ni plantage ni trace d'erreur : la fenêtre, le
serveur MCP et la ligne de commande s'arrêtent avec le code `data_dir_denied` et ce message : « Le dossier des données
de Gardien RGPD (« donnees », à côté de l’application) appartient à un autre compte Windows. Ouvrez la session Windows
qui l’a créé, ou copiez l’application sans ce dossier pour repartir de zéro. » Sur un support FAT ou exFAT (clé USB),
qui ne garde pas de droits d'accès, la protection est impossible : l'application le note dans son journal technique
et dans son état (`Status.storage.acl` = false, avec un avertissement bilingue), et l'interface affiche cet
avertissement en haut de Réglages › Confidentialité. Le contenu et le titre des documents (coffre et
`library.sqlite`) ainsi que vos listes de mots toujours ou jamais masqués (`words.bin`) restent chiffrés pour la
session Windows, mais pas les réglages (`settings.json`) ni le registre des actions, qui ne contient aucun texte des
documents.
*Folder access rights: when the app creates this folder it gets a protected DACL (current user and SYSTEM, full
control, no inheritance; Administrators no longer listed); an existing folder is left as is; a failure never blocks
start-up (logged). Portable edition on NTFS: the `donnees` folder is usable only by the Windows account that created
it (its DPAPI documents are unreadable for another account anyway). Another account that starts the app gets no crash
and no traceback: the window, the MCP server and the command line stop with code `data_dir_denied` and this message:
"Gardien RGPD's data folder ("donnees", next to the application) belongs to another Windows account. Sign in to the
Windows session that created it, or copy the application without that folder to start afresh." On FAT/exFAT (no
ACLs) the protection is impossible: logged and reported in `Status.storage` (acl false, bilingual warning), and the UI
shows that warning at the top of Settings > Privacy; document contents and titles (vault and `library.sqlite`) and the
always-mask and never-mask word lists (`words.bin`) stay encrypted for the Windows session, but not the settings
(`settings.json`) or the action journal, which holds no document text.*

| Chemin / path | Contenu / content | Protection |
|---|---|---|
| `settings.json` | réglages, sans les listes de mots / settings, without the word lists | en clair, écriture atomique / plain, atomic write |
| `words.bin` | listes de mots toujours masqués et jamais masqués (Réglages › Protection) ; un ancien `settings.json` qui les contenait en clair est migré à la première lecture / always-mask and never-mask word lists; an older plain `settings.json` holding them is migrated on first read | chiffré par DPAPI, portée utilisateur, écriture atomique / DPAPI-encrypted, user scope, atomic write |
| `library.sqlite` (WAL, schéma 2) | fiches des documents (titre, statut, niveaux, comptes, issue de l'analyse) et registre / document rows (title, status, levels, counts, analysis outcome) and register | sans contenu de document ; titre chiffré par DPAPI / no document content; title DPAPI-encrypted |
| `locks\<id>.lock` | verrou du document entre la fenêtre et le serveur MCP / per-document lock shared by the window and the MCP server | vide / empty |
| `vault\<id>\*.bin` | original converti (si conservé), versions protégée et finale, sections, analyses, décisions, fichier protégé dans son format et sa carte d’ancrage (positions seulement) / converted original (if kept), protected and final versions, sections, analyses, decisions, protected same-format file and its anchor map (offsets only) | chiffré par DPAPI, portée utilisateur / DPAPI-encrypted, user scope |
| `models\` (édition portable : à côté de l'exécutable / portable edition: next to the executable) | fichier GGUF du modèle / model GGUF file | SHA-256 vérifié / checked |
| `llm\server.json` | port, clé et pid du llama-server partagé / shared llama-server details | profil de l'utilisateur / user profile |
| `logs\gardien.log`, `logs\llama-server.log` | événements, durées, comptes, codes d'erreur / events, durations, counts, error codes | rotation 1 Mo × 3, sans contenu / no content |

- **Chiffrement au repos.** DPAPI (`CryptProtectData`, portée utilisateur, sel d'application) : un autre compte de
  l'ordinateur, ou le disque lu ailleurs, ne déchiffre ni le coffre, ni les titres, ni `words.bin`. Aucun mot de
  passe à retenir. Conséquence assumée : sur un autre poste, les documents d'une clé USB portable ne se rouvrent pas.
  Un `words.bin` illisible laisse les listes de mots vides et n'est jamais écrasé : quand vous changez vos listes, il
  est d'abord mis de côté sous `words.unreadable.bin`, puis les nouvelles listes sont écrites. Un fichier déjà mis de
  côté n'est jamais remplacé (le suivant s'appelle `words.unreadable-2.bin`, puis `-3`…) ; si la mise de côté est
  impossible, rien n'est enregistré et un message le dit. Là où DPAPI existe, un contenu non chiffré déposé dans le
  coffre est refusé comme illisible.
  *Encryption at rest with DPAPI, user scope: another account, or the disk read elsewhere, cannot decrypt the vault,
  the titles or `words.bin`. Consequence: on another computer, the documents on a portable USB key cannot be reopened.
  An unreadable `words.bin` leaves the word lists empty and is never overwritten: when you change the lists, it is
  first moved aside to `words.unreadable.bin`, then the new lists are written. An earlier aside file is never replaced
  (the next one is `words.unreadable-2.bin`, then `-3`…); if it cannot be set aside, nothing is saved and a message
  says so. Where DPAPI exists, an unencrypted blob planted in the vault is refused as unreadable.*
- **Rétention.** L'original n'est gardé que pour la vue « Original », et effacé après `retention_days` (30 par
  défaut ; 1, 7, 30, 90 ou 365 jours dans Réglages › Confidentialité), compté depuis son ajout. « Garder l’original,
  chiffré » désactivé (`keep_original`), il n'est plus gardé. Ces deux réglages valent aussi pour les originaux déjà
  gardés, comme le veut la limitation de la conservation (RGPD, art. 5.1 e) : désactiver « Garder l’original » les
  efface tous, raccourcir la durée efface ceux qui l'ont dépassée. Avant d'enregistrer un tel changement, l'interface
  demande au serveur combien d'originaux seraient effacés (`GET /api/originals/impact`) et, s'il y en a, demande de
  confirmer (« Effacer maintenant ») ; « Annuler » n'enregistre rien. Une fois le réglage enregistré, la conservation
  s'applique aussitôt (`pipeline.apply_retention`), puis au démarrage et toutes les heures. Les versions protégée et
  finale restent jusqu'à leur suppression, comme le fichier protégé dans son format (`protected_file`) et sa carte
  d'ancrage (`protected_file_map`, des positions seulement, jamais de texte) : ils vivent avec le document, la
  conservation ne les efface jamais, la suppression du document les efface. Les octets du fichier d'origine ne sont
  jamais gardés sur le disque : le travailleur qui prépare le fichier dans son format les tient en mémoire, le temps
  de cette préparation. Tant que l'original est là, l'application peut relier une balise à sa valeur : c'est l'une des
  raisons pour lesquelles le résultat est une pseudonymisation.
  *Retention: the original is kept only for the "Original" view and erased after `retention_days` (default 30; 1, 7,
  30, 90 or 365 days in Settings > Privacy), counted from when it was added. With "Keep the original, encrypted" off
  (`keep_original`), it is no longer kept. Both settings also apply to originals already kept, as GDPR storage
  limitation requires (Art. 5(1)(e)): turning "Keep the original" off erases them all, a shorter period erases those
  past it. Before saving such a change the UI asks the server how many would be erased (`GET /api/originals/impact`)
  and, if any, asks for confirmation ("Erase now"); "Cancel" saves nothing. Once saved, the retention applies at once,
  then at start-up and hourly. The protected and final versions stay until deleted, like the protected same-format
  file (`protected_file`) and its anchor map (`protected_file_map`, offsets only, never text): they live with the
  document, retention never erases them, deleting the document does. The source file's bytes are never kept on disk:
  the worker that prepares the same-format file holds them in memory while it does. While
  the original is there, the app can link a tag to its value: one of the reasons the output is pseudonymisation.*
- **Suppression.** Sous le verrou du document, la ligne est effacée d'abord, puis les fichiers du coffre sont réécrits
  avec des zéros et supprimés ; un dossier du coffre resté sans ligne (effacement interrompu) est effacé au démarrage
  et par la maintenance. Sur un SSD, la réécriture ne garantit pas l'effacement physique (répartition de l'usure) :
  c'est le chiffrement qui protège les blocs restants. « Tout effacer » demande une confirmation tapée ; un document
  ajouté au même moment par l'autre processus garde ses fichiers.
  *Deletion, under the document lock: the row first, then vault files overwritten with zeros and unlinked; a vault
  folder left without a row is erased at start-up and by maintenance; on an SSD this does not guarantee physical
  erasure (wear levelling): encryption is what protects leftover blocks.*

## 4. Sécurité de l'interface locale / Local UI security

Le serveur n'écoute que sur 127.0.0.1, sur un port aléatoire. Un autre logiciel de l'ordinateur, ou une page web
ouverte dans un navigateur, ne doit pas pouvoir s'en servir :

- **Clé de lancement.** La fenêtre ouvre `/?k=<clé aléatoire>` ; une clé valide pose un cookie de session
  `gardien_session_<port>` (`HttpOnly`, `SameSite=Strict`, propre au port) puis redirige vers `/`. Toute requête
  `/api/*` exige ce cookie.
- **Compte Windows de l'appelant.** Chaque connexion, à chaque requête, doit venir d'un processus du même compte
  Windows que le serveur (table TCP du système : le processus qui a ouvert la connexion, puis son compte) ; sinon,
  refus 403 `peer_refused`. Les cookies ne séparent pas les ports : en mode navigateur, la page d'un autre utilisateur
  de l'ordinateur servie sur 127.0.0.1 recevrait notre cookie ; ce contrôle le rend inutile hors de votre session.
  Limite : un programme lancé sous votre propre compte n'est pas arrêté (il peut de toute façon lire vos fichiers).
- **En-têtes `Host` et `Origin`.** `Host` doit valoir `127.0.0.1:<port>` (parade au DNS rebinding) ; toute requête
  qui modifie quelque chose doit porter `Origin: http://127.0.0.1:<port>` (parade au CSRF).
- **Politique de sécurité du contenu.** `default-src 'self'`, `connect-src 'self'`, `object-src 'none'`,
  `frame-ancestors 'none'`, `form-action 'none'` : la page ne peut charger ni joindre aucune autre adresse. Plus
  `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY`, des en-têtes
  d'isolement (`Cross-Origin-Opener-Policy`, `Cross-Origin-Resource-Policy`) et `Cache-Control: no-store` pour l'API.
- **Rendu sûr.** Le texte des documents est affiché par un rendu Markdown maison vers React : ni
  `dangerouslySetInnerHTML`, ni `eval`, ni ressource distante ; les liens sont du texte, le HTML aussi.
- **Fenêtre gardée.** Toute navigation hors de `http://127.0.0.1:<port>/` est annulée (événements `NavigationStarting`
  et `FrameNavigationStarting` de WebView2) : un lien glissé dans la fenêtre, une redirection ou une URL `file://` n'y
  chargent rien. Une demande de nouvelle fenêtre (`window.open`, lien `target=_blank`) passe par la même liste blanche
  que « ouvrir un lien » : pages `https://` du dépôt GitHub du projet et d'OVHai sur Hugging Face, ouvertes dans votre
  navigateur. Si ces gardes ne peuvent pas être posées, la fenêtre se ferme (l'ouverture dans le navigateur est
  proposée).
- **Pont natif limité.** pywebview 6.2 ne voit qu'un objet scellé, sans aucun attribut, et exactement quatre
  fonctions enregistrées par leur nom : `pickFiles`, `saveFile`, `openExternal`, `revealInExplorer` (choisir des
  fichiers, enregistrer, ouvrir une page de la liste blanche, montrer un fichier exporté ou le dossier de données) ;
  rien d'autre n'est atteignable depuis la page, et chacune ne rend que du JSON.
- **Chemins reçus.** Un chemin donné à l'application (« Choisir un document », import du modèle, dossier d'export,
  outil MCP `anonymize_file`) est jugé avant tout accès au disque : partage UNC, lecteur réseau (y compris un lecteur
  mappé comme `H:`), lien ou jonction vers un partage sont refusés sans être contactés, avec un message qui dit quoi
  faire (copier le fichier sur cet ordinateur, ou le glisser dans la fenêtre : un fichier glissé est envoyé en
  mémoire et fonctionne). Les boîtes « Ouvrir » et « Enregistrer sous » s'ouvrent dans « Documents » seulement s'il est
  sur un disque local, sinon dans le dossier local du profil (`%USERPROFILE%`), sans contacter le partage.
- **Serveur MCP.** Seul `anonymize_file` reçoit un chemin ; les autres outils ne prennent que des identifiants. Le
  texte rendu à Claude est encadré par des marqueurs à nonce aléatoire et présenté comme une donnée non fiable ; les
  titres, intitulés, extraits et raisons passent dans des blocs de données à nonce, jamais dans le texte de cadre. Ce
  texte, la version protégée ou finale, part ensuite chez Anthropic avec la conversation : identifiants masqués, mais
  passages sensibles en clair tant qu'ils ne sont pas masqués ; chaque page le dit. Les options d'un appel (mode,
  pays) ne peuvent que renforcer la protection choisie. L'instruction donnée à Claude de ne pas lire l'original
  n'est qu'une consigne ; dans Claude Code, c'est le garde-fou du plugin `gdprguardian` de GDPRGuardian qui est fait
  pour l'en empêcher.

**EN.** The server listens on 127.0.0.1 only, on a random port. Launch key → HttpOnly SameSite=Strict per-port session
cookie `gardien_session_<port>` required on every `/api/*` call; every connection must come from a process of the
server's own Windows account (403 `peer_refused` otherwise: in browser mode, another local user's page on 127.0.0.1
would receive our cookie, and this check makes it useless; a program running under your own account is not stopped);
`Host` must be `127.0.0.1:<port>` (DNS rebinding) and state-changing requests must carry the matching `Origin` (CSRF);
a strict CSP keeps the page from loading or reaching any other address; document text is rendered by our own
Markdown-to-React renderer (no `dangerouslySetInnerHTML`, no `eval`, no remote resource). The window cancels every
navigation outside `http://127.0.0.1:<port>/` and routes new-window requests through the `openExternal` allow-list (the
project's GitHub pages and OVHai's Hugging Face pages, opened in your browser); it closes if these guards cannot be
installed. The pywebview bridge sees a sealed object and exactly four functions registered by name (`pickFiles`,
`saveFile`, `openExternal`, `revealInExplorer`). Paths given to the app are judged before any disk access: UNC shares,
network drives (mapped ones such as `H:` included) and links to a share are refused without being contacted, with a
message that says what to do (copy the file to this computer, or drag it into the window: a dropped file is uploaded in
memory and works); the Open and Save as dialogs start in Documents only when it is local, otherwise in the local
profile folder. The MCP server takes a path in `anonymize_file` only, frames returned text with random-nonce markers as
untrusted data and puts titles, headings, excerpts and reasons in nonce data blocks; that text (protected or final
version) then goes to Anthropic with the conversation, sensitive passages in clear until masked, and every page says
so; call options can only strengthen the protection. Telling Claude not to read the original is only an instruction;
in Claude Code, the guardrail of GDPRGuardian's `gdprguardian` plugin is what is designed to prevent it.

## 5. Garde réseau / Network guard

Une garde réseau, installée dans chaque processus Python de l'application, y compris ceux qui convertissent les
documents, refuse les connexions et les résolutions de nom vers l'extérieur. Le moteur d'IA (llama-server, programme
natif) contient du code de téléchargement de llama.cpp mais l'application le lance hors ligne (`--offline`), sans
adresse de modèle distant, et il n'écoute que 127.0.0.1. L'affichage (WebView2 de Microsoft Edge) est un composant de
Windows qui a son propre trafic, sans accès à vos documents.

**Où elle s'installe.** `gardien.netguard.install()` passe en premier dans `gardien.cli.main()` (toutes les
sous-commandes), dans `python -m gardien` et dans les deux lanceurs `packaging/entry_*.py`, avant
`multiprocessing.freeze_support()`. Elle enveloppe aussi la cible de chaque `multiprocessing.Process.start()` : un
processus enfant, en particulier un processus de conversion de GDPRGuardian (méthode « spawn »), installe la garde en
dépliant sa cible, avant même de charger le module de celle-ci. Dans l'exécutable figé, l'enfant exécute en plus le
lanceur jusqu'à `freeze_support()`, garde comprise. `selftest` le vérifie dans un vrai processus de conversion
(contrôle `netguard_sandbox`) ; le test de fumée de la construction le lance sur l'exécutable figé.

**Ce qu'elle refuse**, sauf vers l'ordinateur lui-même (127.0.0.0/8, `::1`, `localhost`), en comptant chaque
tentative (jamais son contenu) :

| Voie / path | Couverture / coverage |
|---|---|
| Prises Python / Python sockets | `connect`, `connect_ex` ; envois UDP adressés `sendto`, `sendmsg` |
| Résolutions de nom / name lookups | `getaddrinfo`, `gethostbyname`, `gethostbyname_ex`, `gethostbyaddr`, `getnameinfo` (et donc `getfqdn`, `create_connection`) |
| asyncio, boucle « selector » | passe par `socket.connect` et `sendto` |
| asyncio, boucle « proactor » de Windows (uvicorn, SDK MCP) | `IocpProactor.connect` (`ConnectEx`, `WSAConnect`) et `IocpProactor.sendto` (`WSASendTo`) ne passent ni par `socket.connect` ni par l'audit : couverts dès le chargement de `asyncio.windows_events` |
| Module C `_socket` appelé directement / called directly | crochet d'audit (`sys.addaudithook`, impossible à retirer) sur `socket.connect`, `socket.sendto`, `socket.sendmsg`, `socket.getaddrinfo`, `socket.gethostbyname`, `socket.gethostbyaddr`, `socket.getnameinfo` |

**Ce qu'elle ne couvre pas.** Le code natif qui ouvre ses propres connexions sans passer par Python (llama-server, le
runtime WebView2, une bibliothèque C, Rust ou .NET chargée par l'application) ; un processus lancé autrement que par
`multiprocessing` ; un enfant `multiprocessing` dont la classe remplace `run()` sans cible. Pour ces cas, la preuve
est du côté de Windows : connexions de chaque processus (README, « Local et hors ligne ») et compteur des connexions
sortantes de l'interface, qui interroge le système (psutil) pour la fenêtre et tous ses processus enfants.

**Compteurs.** Chaque processus compte ses propres refus. L'interface affiche ceux du processus de la fenêtre, plus
les connexions en cours vers une autre machine de la fenêtre et de ses enfants (conversion, llama-server, WebView2).
Un refus dans un processus de conversion ou dans le serveur MCP n'apparaît pas dans le compteur de la fenêtre : le
serveur MCP rend les siens à Claude (`guardian_status`).

**Exception.** Le téléchargement du modèle, quand vous le demandez, s'exécute dans `netguard.allow_network("…")`,
limité au fil qui télécharge et à la durée du bloc (le crochet d'audit suit la même règle), depuis `huggingface.co`
(révision épinglée, empreinte SHA-256 vérifiée avant usage).

**llama-server.** Ce n'est pas un processus Python. Le fork ne permet plus d'exclure le code de téléchargement de
llama.cpp (`LLAMA_CURL` y est ignoré ; `common/download.cpp` et cpp-httplib sont toujours compilés) : il est donc
présent dans `libllama-common.dll`. Il n'est jamais atteint : l'application passe un modèle local par `-m` et
`--offline` (le serveur refuse alors tout accès réseau pour un modèle), jamais `-hf` ni `--model-url` ; elle retire
de son environnement les variables `LLAMA_*`, `OLALA_*`, `GGML_*` et `HF_*` ; le binaire est compilé sans HTTPS
(`LLAMA_OPENSSL=OFF`) ; il écoute sur 127.0.0.1, avec une clé aléatoire, sans interface web (`--no-webui`). La
construction vérifie que `llama-server --help` propose bien `--offline`. La page de l'application, elle, ne peut
joindre que 127.0.0.1 (politique de sécurité du contenu ci-dessus).

**EN.** A network guard, installed in every Python process of the application, including those that convert
documents, refuses outbound connections and name lookups. The AI engine (llama-server, a native program) contains
llama.cpp's download code but the application starts it offline (`--offline`), with no remote model address, and it
only listens on 127.0.0.1. The display (Microsoft Edge WebView2) is a Windows component with its own traffic, without
access to your documents. **Where.** `install()` runs first in `gardien.cli.main()`, `python -m gardien` and both
launchers, before `freeze_support()`; it also wraps the target of every `multiprocessing.Process.start()`, so a child,
in particular a GDPRGuardian conversion process, installs the guard while unpickling its target, before even loading
its module; in the frozen executable the child also runs the launcher down to `freeze_support()`. `selftest` checks it
in a real conversion process. **What it refuses** (table above): Python socket connections and addressed UDP sends;
`getaddrinfo`, `gethostbyname[_ex]`, `gethostbyaddr`, `getnameinfo`; asyncio's selector loop (through
`socket.connect`) and Windows proactor loop (`IocpProactor.connect`/`sendto`, which bypass both `socket.connect` and
the audit events); and, through an audit hook, the same operations made directly on the `_socket` C module. **What it
does not cover**: native code opening its own connections without Python (llama-server, WebView2, a C, Rust or .NET
library), a process not started through `multiprocessing`, a `multiprocessing` child overriding `run()` without a
target; for those, the evidence comes from Windows (per-process connections, and the UI's outbound counter, which asks
the system about the window and all its children). **Counters**: each process counts its own refusals; the UI shows
the window process's, plus live outbound connections of the window and its children; refusals in a conversion process
or in the MCP server do not appear there (the MCP server reports its own to Claude). **Exception**: the user-requested
model download, inside `netguard.allow_network("…")`, scoped to the downloading thread and the block (the audit hook
follows the same rule). **llama-server**: the fork no longer lets the download code be left out (`LLAMA_CURL` is
ignored), so it is present in `libllama-common.dll`; it is never reached: local model through `-m` plus `--offline`,
never `-hf` or `--model-url`, `LLAMA_*`, `OLALA_*`, `GGML_*` and `HF_*` variables removed, built without HTTPS
(`LLAMA_OPENSSL=OFF`), bound to 127.0.0.1 with a random key and no web UI; the build checks that `--help` offers
`--offline`.

**Vérifier vous-même / check for yourself** : [README](../README.md#local-et-hors-ligne--local-and-offline), section
« Local et hors ligne / Local and offline » (Moniteur de ressources, `Get-NetTCPConnection`, mode avion / Resource
Monitor, `Get-NetTCPConnection`, airplane mode).

## 6. Construction / Build

| Étape / step | Outil / tool | Sortie / output |
|---|---|---|
| Interface / UI | React 19, TypeScript, Vite (`frontend/`) | `src/gardien/web/` |
| Moteur local / local engine | `tools/build_llama.ps1` : llvm-mingw, CMake, Ninja, fork épinglé / pinned fork | `runtime/llama/` |
| Exécutables / executables | PyInstaller 6, `packaging/GardienRGPD.spec` (deux EXE, un COLLECT) | `dist/GardienRGPD/` |
| Tout / everything | `tools/build.ps1` : les trois, licences, `LISEZMOI.txt`, contrôle des chemins, test de fumée, zip + `.sha256` | `dist/GardienRGPD-<version>-windows-x64.zip` |
| CI | `.github/workflows/build-windows.yml`, `tests.yml` | artefact, version brouillon sur étiquette (étiquette = `v<version>`, vérifiée) / draft release on tag (tag checked against the version) ; `tests.yml` : ruff, `npm ci` dans / in `frontend/` (textes de licence des paquets de l'interface / UI packages' licence texts), pytest (sans le modèle / without the model), tables générées / generated tables, et, pour l'interface / and, for the UI : `npm run typecheck`, `npm test`, `npm run check:typo`, `npm run check:typo:backend` |

- **Licences.** `tools/build_llama.ps1` copie dans `runtime/llama/licenses/` les textes de tout ce que contient le
  moteur local (fork, cpp-httplib, nlohmann/json, rotate-bits, sha256, xxHash, avis propres à deux fichiers de
  ggml-cpu, llvm-mingw, winpthreads, code d'amorçage mingw-w64) ; `tools/gen_third_party.py --collect-licenses`
  ceux des paquets Python et de l'interface, et fait échouer la construction s'il en manque un.
- **Chemins du poste.** `-ffile-prefix-map` remplace dans les DLL du moteur les chemins absolus de la source et de la
  chaîne ; la spec PyInstaller écarte `direct_url.json` et `uv_cache.json` des `.dist-info` ; `tools/build.ps1`
  refuse un paquet dont un fichier, un membre de ZIP ou un module de l'archive Python des exécutables cite le chemin
  du dépôt ou le profil Windows de qui construit ; sur un exécuteur hébergé par GitHub, seulement le chemin du dépôt,
  car le profil y est le compte partagé `runneradmin`, que des roues de l'amont citent déjà. Reste ce qui vient tel
  quel des roues de l'amont ([THIRD_PARTY.md](../THIRD_PARTY.md)).
- **Pas de construction reproductible au bit près.** Sources et outils sont épinglés ; les dates des fichiers du zip,
  le bytecode et les en-têtes des exécutables varient d'une construction à l'autre. Le `.sha256` publié sert à
  vérifier un téléchargement, pas une reconstruction.

Le test de fumée parle au serveur MCP construit comme le ferait Claude (initialize, liste des 7 outils, masquage des
identifiants d'un exemple fictif, arrêt à la fin de l'entrée standard), lance `llama-server.exe --version` et
`--help` (qui doit proposer `--offline`) depuis le paquet, et `GardienRGPD.exe selftest`, dont le contrôle
`netguard_sandbox` vérifie la garde dans un processus de conversion de l'exécutable figé.

**EN.** Licences: `tools/build_llama.ps1` copies the texts of everything inside the local engine into
`runtime/llama/licenses/`; `tools/gen_third_party.py --collect-licenses` copies the Python and UI package texts and
fails the build when one is missing. Build-machine paths: `-ffile-prefix-map` rewrites the engine DLLs' absolute
source and toolchain paths; the PyInstaller spec drops `direct_url.json` and `uv_cache.json`; `tools/build.ps1`
rejects a bundle in which a file, a ZIP member or a module of the executables' Python archive quotes the repository
path or the builder's Windows profile (on a GitHub-hosted runner only the repository path, since the profile there is
the shared `runneradmin` account, already quoted by upstream wheels); what comes as is from upstream wheels remains
(THIRD_PARTY.md). Not bit-for-bit reproducible: sources and tools are pinned, but zip dates, bytecode and executable
headers vary between builds; the published `.sha256` checks a download, not a rebuild. The smoke test talks to the
built MCP server as Claude would (initialize, the 7 tools, masking a fictitious example's identifiers, exit on stdin
EOF), runs `llama-server.exe --version` and `--help` (which must offer `--offline`) from the bundle, and
`GardienRGPD.exe selftest`, whose `netguard_sandbox` check verifies the guard in a conversion process of the frozen
executable.
