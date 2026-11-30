# Le moteur local : Olala mini et le fork llama.cpp d'OVHai / The local engine: Olala mini and OVHai's llama.cpp fork

[Gardien RGPD Local](../README.md) 1.0.0. Ce document explique quel modèle lit vos passages, avec quel programme, comment
ce programme est compilé sans rien installer, avec quels réglages et pourquoi. Les règles que le modèle doit suivre
sont dans [GOUVERNANCE.md](GOUVERNANCE.md).

**EN.** Which model reads your passages, with which program, how that program is built without installing anything,
with which settings and why. The rules the model must follow are in [GOUVERNANCE.md](GOUVERNANCE.md).

## 1. Le modèle / The model

**Olala 1.0 mini** (OVH LLM SAS, sous le nom OVHai LLM, groupe OVHcloud), licence Apache 2.0, publié le 19 novembre
2026 : 7 milliards de paramètres dont environ 1 milliard actif par jeton (mélange d'experts), mémoire hybride
récurrente. C'est le plus petit modèle Olala. Son tokeniseur vient du projet Qwen (Apache 2.0). Le fichier `NOTICE`
du modèle est livré dans [`licenses/olala/`](../licenses/olala/).

**EN.** Olala 1.0 mini (OVH LLM SAS, trading as OVHai LLM, OVHcloud group), Apache 2.0, released on 19 November 2026:
7 billion parameters, about 1 billion active per token (mixture of experts), hybrid recurrent memory; the smallest
Olala model. Its tokenizer comes from the Qwen project (Apache 2.0). The model's `NOTICE` ships in `licenses/olala/`.

| Choix / choice | Fichier / file | Taille / size | SHA-256 |
|---|---|---|---|
| 5 bits, **par défaut / default** | `Olala-v1.0-mini-7A1B-q5_k_m.gguf` | 6,0 Go / GB | `ed353d2632c406be9ca2022b35e4c13049d6f8f7390b1c1bb61d6a7d6b971860` |
| 6 bits | `Olala-v1.0-mini-7A1B-q6_k.gguf` | 6,3 Go / GB | `58a2b658158290687a431705c3c256c1331580ad4e8e99db55d03a8131d223c8` |
| 8 bits | `Olala-v1.0-mini-7A1B-q8_0-safe2.gguf` | 6,9 Go / GB | `0bb4560fa6800b41d16a15507ad1843ca17c0849ce0cc989bca337dcf55136d7` |

- **Source** : dépôt Hugging Face `OVHaiLLM/Olala-v1.0-mini-7A1B-GGUF`, révision épinglée
  `f0bade9a063e59c30c6418b1f1e38700a93fc6c9` (`src/gardien/config.py`).
  *Source: Hugging Face repository, pinned revision.*
- **Téléchargement** : une fois, à votre demande, 4 connexions parallèles, reprise possible après coupure, empreinte
  SHA-256 vérifiée avant tout usage, renommage atomique. C'est la seule connexion réseau de l'application. « J'ai déjà
  le fichier… » importe un fichier existant après vérification de sa taille et de son empreinte ; l'édition hors ligne
  le lit dans le dossier `models` à côté de l'exécutable. En mode portable, c'est aussi là que le modèle se télécharge
  ou s'importe, hors du dossier `donnees` protégé : une copie de l'application emporte le modèle. Un autre compte
  Windows ne peut pas pour autant se servir de la clé telle quelle : sur une clé NTFS, arrêté au démarrage, il copie
  l'application sans le dossier `donnees`, et le dossier `models` vient avec la copie, sans second téléchargement ; sur
  une clé FAT ou exFAT, l'application démarre, mais les documents enregistrés sous un autre compte ne se déchiffrent
  pas. Un modèle déjà rangé dans `donnees\models` est encore trouvé. Hors mode portable, il se télécharge dans le
  dossier de données (`models\`), et un modèle posé dans `models` à côté de l'exécutable reste trouvé (après la
  suppression de `portable.txt`, rien n'est retéléchargé).
  *Download: once, on request, 4 parallel connections, resumable, SHA-256 checked before any use, atomic rename; the
  application's only network connection. An existing file can be imported (size and digest checked); the offline edition
  reads it from the `models` folder next to the executable. In portable mode that is also where the model is downloaded
  or imported, outside the protected `donnees` folder, so a copy of the application takes the model along. Another
  Windows account still cannot use the key as it is: on an NTFS key it is stopped at start, then copies the application
  without the `donnees` folder, and the `models` folder comes along with the copy, with no second download; on a FAT or
  exFAT key the application starts, but documents saved under another account cannot be decrypted. A model already in
  `donnees\models` is still found. Otherwise it is downloaded to the data folder, and a model in `models` next to the
  executable is still found (after `portable.txt` is deleted, nothing is downloaded again).*
- **Pourquoi 5 bits** : c'est la quantification que la documentation du fork recommande sur x86. Il n'existe pas de
  fichier 4 bits : les quantifications qui ne respectent pas la recette « sûre » d'OVHai produisent des valeurs NaN.
  N'utilisez que les fichiers publiés.
  *Why 5-bit: the fork's documentation recommends it on x86. There is no 4-bit file: quantisations that do not follow
  OVHai's "safe" recipe produce NaN values. Use only the published files.*
- **Contexte** : le fichier déclare 100 000 jetons, la fiche du modèle 32 768 ; l'application en utilise 16 384
  (partagés entre deux requêtes parallèles) ou 8 192 en mode économie de mémoire. Une section fait au plus 1 600
  caractères.
  *Context: the file declares 100,000 tokens, the model card 32,768; the app uses 16,384 (shared by two parallel
  requests) or 8,192 in low-memory mode. A section is at most 1,600 characters.*

## 2. Pourquoi le fork d'OVHai / Why OVHai's fork

L'architecture d'Olala (mémoire hybride récurrente, format de conversation à canaux, chargement paresseux des experts)
est prise en charge par le fork de llama.cpp publié par OVHai, `github.com/OVHai-LLM/llama.cpp`. Nous l'utilisons
**épinglé sur le commit `55c22dca0c987f247c21b427c3b3a09e1a28187f`** : la source est fixée, comme la chaîne de
compilation (llvm-mingw `20261117`, CMake `4.4.5`, Ninja `1.13.2`). Nous ne prétendons pas pour autant à un binaire
identique au bit près d'une construction à l'autre : ce n'est pas vérifié. Le fork ne publie pas de binaires ; nous le
compilons.

**EN.** Olala's architecture (hybrid recurrent memory, channel-based chat format, lazy expert loading) is supported by
OVHai's llama.cpp fork. We use it **pinned to commit `55c22dca…`**: the source is fixed, as is the toolchain
(llvm-mingw `20261117`, CMake `4.4.5`, Ninja `1.13.2`). We do not claim a bit-for-bit identical binary from one build
to the next: that is not checked. The fork publishes no binaries; we build it.

## 3. Compiler sans rien installer / Building without installing anything

```powershell
pwsh -File tools\build_llama.ps1        # git, uv, curl.exe et tar.exe (fournis avec Windows 10 et 11)
```

Tout se passe dans `.build\` (ignoré par git) ; rien n'est installé sur le poste ni ajouté au `PATH` du système :

1. **llvm-mingw** (clang, lld, en-têtes mingw-w64 UCRT), version `20261117`, archive officielle du projet.
2. **CMake `4.4.5` et Ninja `1.13.2`**, versions exactes, en roues Python dans un environnement `uv` dédié.
3. **Le fork**, cloné puis placé sur le commit épinglé (sans accès réseau si le commit est déjà là).
4. Compilation de `llama-server` et copie dans `runtime\llama\` : `llama-server.exe`, ses DLL (`libllama`, `ggml`,
   une DLL `ggml-cpu-*` par famille de processeurs), les DLL d'exécution de llvm-mingw (`libc++`, `libunwind`,
   `libomp`, `libwinpthread-1`), les licences dans `runtime\llama\licenses\` (fork, cpp-httplib, nlohmann/json,
   rotate-bits, sha256, xxHash, avis propres à deux fichiers de ggml-cpu, llvm-mingw, winpthreads, code d'amorçage
   mingw-w64) et `BUILD.json` (fork, commit, chaîne, versions de CMake et Ninja, options).
5. Vérifications : aucun binaire ne cite le chemin du dépôt ; `llama-server --help` propose `--offline`.

| Option CMake / CMake option | Pourquoi / why |
|---|---|
| `GGML_BACKEND_DL=ON`, `GGML_CPU_ALL_VARIANTS=ON`, `GGML_NATIVE=OFF` | Une DLL par famille de processeurs (SSE4.2, AVX, AVX2, AVX-512, Zen 4…), choisie au lancement : le même dossier tourne sur tout PC x64 récent, au mieux de ses instructions / one DLL per CPU family, picked at start-up |
| `LLAMA_OPENSSL=OFF` (et ni BoringSSL ni LibreSSL / and neither BoringSSL nor LibreSSL) | Aucune bibliothèque TLS : le client HTTP de llama.cpp ne parle pas HTTPS, et le résultat ne dépend pas d'un OpenSSL trouvé sur le poste / no TLS library: llama.cpp's HTTP client cannot speak HTTPS, and the result does not depend on an OpenSSL found on the build machine |
| `LLAMA_USE_PREBUILT_UI=OFF` (+ `--no-webui` au lancement) | Pas d'interface web embarquée / no embedded web UI |
| `BUILD_SHARED_LIBS=ON` | Bibliothèques partagées, requises par le chargement dynamique des variantes / needed by dynamic variant loading |
| `-ffile-prefix-map` (source, construction, chaîne) | Les chemins cités par `__FILE__` dans les messages d'assertion deviennent `llama.cpp\…`, `build\…`, `llvm-mingw\…` : rien du poste de construction / paths quoted through `__FILE__` become neutral names |
| Aucun backend GPU / no GPU backend | Voir § 4 / see § 4 |

**Code de téléchargement.** Ce fork ne permet plus de l'exclure : l'option `LLAMA_CURL` y est ignorée (dépréciée),
et `common/download.cpp` (téléchargement depuis Hugging Face, Docker ou une URL) est toujours compilé avec le client
HTTP cpp-httplib dans `libllama-common.dll`. Ce code n'est jamais atteint par l'application : elle donne un modèle
local par `-m` avec `--offline` (« prevents network access »), jamais `-hf`, `-hfr` ni `--model-url`, et retire de
l'environnement de llama-server les variables `LLAMA_*`, `OLALA_*`, `GGML_*` et `HF_*`, qui pourraient fournir ces
options ; le serveur n'écoute que 127.0.0.1, avec une clé aléatoire.
*Download code: this fork no longer lets it be left out (`LLAMA_CURL` is ignored); `common/download.cpp` is always
compiled with the cpp-httplib HTTP client into `libllama-common.dll`. The app never reaches it: local model through
`-m` with `--offline`, never `-hf`, `-hfr` or `--model-url`, and the `LLAMA_*`, `OLALA_*`, `GGML_*` and `HF_*`
variables, which could supply those options, are removed from llama-server's environment; the server only listens on
127.0.0.1, with a random key.*

La CI utilise le même script, avec un cache indexé par le commit du fork, la version de llvm-mingw et le contenu du
script. *CI runs the same script, cached by fork commit, llvm-mingw version and script content.*

## 4. Réglages au lancement et pourquoi / Launch settings and why

| Option | Valeur / value | Pourquoi / why |
|---|---|---|
| `-m` | chemin du fichier GGUF vérifié / path of the checked GGUF file | Modèle local, jamais une adresse de dépôt ou d'URL / local model, never a repository or URL |
| `--offline` | | Le serveur refuse tout accès réseau pour ses modèles : son code de téléchargement reste inerte / the server refuses network access for its models: its download code stays inert |
| `--host`, `--port` | `127.0.0.1`, port libre / free port | Joignable depuis l'ordinateur seul / reachable from this computer only |
| `--api-key` | aléatoire à chaque lancement / random at each start | Un autre logiciel ne peut pas s'en servir sans `server.json` / another program cannot use it without `server.json` |
| `--no-webui` | | Pas d'interface web / no web UI |
| `--device none` | processeur seul / CPU only | Sur GPU, les poids quantifiés d'Olala donnent des NaN (dépassement des activations en fp16, documenté par OVHai) ; et le résultat ne dépend pas de la carte graphique / on GPU quantised Olala weights give NaN; results do not depend on the graphics card |
| `-t` | cœurs performants sur un processeur hybride, sinon cœurs physiques ; 16 au plus / performance cores on a hybrid CPU, otherwise physical cores; at most 16 | Génération : un fil par cœur performant, les cœurs économes restent libres (un processeur de 16 cœurs dont 8 performants reçoit 8 fils) / generation: one thread per performance core, efficiency cores stay free (a 16-core CPU with 8 performance cores gets 8 threads) |
| `-tb` | cœurs physiques / physical cores | Lecture de l'invite, qui profite de tous les cœurs (recommandation du fork) / prompt processing, which uses every core (fork's recommendation) |
| `-fa on`, `-ctk q8_0`, `-ctv q8_0` | | Attention optimisée et cache compact, recommandés sur processeur / recommended on CPU |
| `-nr` | | Pas de réarrangement des poids : plus rapide pour ce mélange d'experts sur x86 / no weight repacking: faster for this MoE on x86 |
| `-c`, `-np`, `-ctxcp`, `-cram` | normal : `16384`, `2`, `8`, `2048` ; économie : `8192`, `1`, `4`, `0` | Contexte, requêtes parallèles, points de reprise du cache, cache en mémoire / context, parallel requests, cache checkpoints, RAM cache |
| `--lazy-mode on --lazy-cache 512M` | économie de mémoire seulement / low-memory only | § 5 |
| jamais / never `--no-mmap` | | Le mode paresseux lit le fichier projeté en mémoire / lazy mode reads the memory-mapped file |

Le mode normal est choisi quand l'ordinateur a au moins 12 Go de mémoire et que le réglage n'impose pas l'économie.
La verbosité reste celle par défaut, qui n'écrit pas les invites dans `logs\llama-server.log`.

**EN.** Normal mode is used when the computer has at least 12 GB of memory and the setting does not force low-memory
mode. Verbosity stays at its default, which does not write prompts to `logs\llama-server.log`.

## 5. Mode économie de mémoire / Low-memory mode

Avec `--lazy-mode on`, les experts du modèle et la table des jetons restent sur le disque, dans le fichier projeté en
mémoire, et ne sont lus que couche par couche, quand il le faut. OVHai mesure environ 1,2 Gio de mémoire résidente pour
le fichier 5 bits (sous Linux) ; c'est plus lent, et un peu plus encore sous Windows, où la lecture passe par des
défauts de page. **Un SSD est fortement conseillé.** Réglages > IA locale : automatique (sous 12 Go de mémoire),
activé ou désactivé.

**EN.** With `--lazy-mode on`, the model's experts and token table stay on disk in the memory-mapped file and are read
layer by layer when needed. OVHai measures about 1.2 GiB resident memory for the 5-bit file (on Linux); it is slower,
a little more so on Windows, where reads go through page faults. **An SSD is strongly recommended.** Settings > Local
AI: automatic (below 12 GB of memory), on or off.

## 6. Invite et cache de préfixe / Prompt and prefix cache

**L'invite `risque-1.1`.** Chaque passage est envoyé par une requête brute `POST /completion`, construite octet pour
octet au format du modèle (`src/gardien/llm/olala.py`, `build_prompt`), raisonnement désactivé, dans cet ordre :
1. le bloc système intégré du modèle (copie exacte du gabarit) ;
2. le bloc « développeur » de `src/gardien/risk.py` : le rôle protecteur, les 15 catégories nommées en clair
   (« santé », « argent et dettes », « personne reconnaissable »…, `MODEL_LABELS`) avec leur définition, et 7 règles ;
3. neuf exemples fictifs, rendus comme de vrais échanges : un tour utilisateur `Passage : <<< … >>>`, puis la réponse
   de l'assistant dans son canal final (cinq positifs, dont un à deux catégories, et quatre pièges) ;
4. le passage à lire, seul, dans le dernier tour utilisateur ; puis le canal final de l'assistant est ouvert.

La réponse est contrainte par un schéma JSON que le serveur compile en grammaire : au plus 4 signalements, chacun
écrit dans l'ordre **extrait, raison, catégorie** (l'ordre des propriétés du schéma est l'ordre de génération), la
catégorie étant l'un des 15 noms en clair ; le code la ramène à son code de taxonomie. Température 0, `top_k` 1. Le
contenu exact, la méthode de réglage (sur `eval/mise_au_point.jsonl` seulement) et la validation par le code sont
dans [GOUVERNANCE.md](GOUVERNANCE.md) § 5 et § 6. Au démarrage, `self_test` compare l'invite construite au rendu du
serveur (`POST /apply-template`, avec et sans échange d'exemple) et vérifie qu'un passage contenant `<|im_end|>`
n'ajoute aucun jeton de contrôle.

**Cache de préfixe.** La mémoire récurrente d'Olala ne se « rembobine » pas partiellement : le serveur restaure des
points de reprise. La requête indique où commence chaque bloc utilisateur (`message_delimiters`) ; le serveur pose un
point de reprise juste avant, si bien que, d'une section à l'autre, tout ce qui précède le passage (bloc système, bloc
développeur, neuf exemples) est repris du cache : seuls le passage et la fin de l'invite sont recalculés. C'est
pourquoi les instructions et les exemples doivent rester identiques octet pour octet. Quand le modèle est installé,
la fenêtre démarre llama-server d'avance si la mémoire le permet, puis lui fait lire une fois ce préfixe sur un
passage neutre et fictif (`warm_up`), pour que la première vraie analyse parte du cache.

**EN.** **Prompt `risque-1.1`.** Each passage is sent as a raw `POST /completion`, built byte for byte in the model's
format with reasoning disabled, in this order: the model's built-in system block; the developer block of
`src/gardien/risk.py` (protective role, the 15 categories named in plain French with their definitions, 7 rules); nine
fictitious examples rendered as real turns (a user turn `Passage : <<< … >>>`, then the assistant's answer in its final
channel; five positives, one with two categories, and four traps); the passage alone in the last user turn, then the
assistant's final channel is opened. The answer is constrained by a JSON schema compiled into a grammar: at most 4
flags, each written in the order **excerpt, reason, category** (schema property order is generation order), the
category being one of the 15 plain names, mapped back to its taxonomy code by the code. Temperature 0, `top_k` 1. Exact
content, tuning method (on `eval/mise_au_point.jsonl` only) and validation: GOUVERNANCE.md § 5 and § 6. At start-up,
`self_test` compares the built prompt with the server's rendering (with and without an example turn) and checks that a
passage containing `<|im_end|>` adds no control token. **Prefix cache.** Olala's recurrent memory cannot be partially
rewound: the server restores checkpoints. The request marks where each user block starts (`message_delimiters`); the
server checkpoints just before it, so from one section to the next everything before the passage (system block,
developer block, nine examples) comes from the cache and only the passage and the prompt's end are recomputed. That is
why instructions and examples must stay byte-identical. When the model is installed, the window starts llama-server
ahead if memory allows, then has it read this prefix once on a neutral fictitious passage (`warm_up`), so the first
real analysis starts from the cache.

## 7. Performances / Performance

<!-- perf:debut -->
Mesures sur des ordinateurs ordinaires à publier ici, avec la date, le modèle et la commande. Measurements on ordinary
computers to be published here, with the date, model and command.

| Ordinateur / computer | Mémoire / memory | Mode | Modèle / model | Chargement / load | Section de 900 caractères / 900-char section | Mémoire utilisée / memory used |
|---|---|---|---|---|---|---|
| à mesurer / to be measured | | | | | | |
<!-- perf:fin -->

Méthode : latence par section de `uv run gardien eval` sur le corpus d'évaluation, et `llama-bench` (construit avec
`llama-server`) pour la vitesse brute. Pour ordre de grandeur seulement, chiffres publiés par OVHai sur ses propres
machines, pas les nôtres : en mode paresseux sous Linux, mémoire plafonnée à 2 Gio, 174 jetons/s pour lire une invite
et 27,5 jetons/s pour écrire (fichier 5 bits).

**EN.** Method: per-section latency from `uv run gardien eval` on the evaluation corpus, and `llama-bench` for raw
speed. For order of magnitude only, figures published by OVHai on its own machines, not ours: lazy mode on Linux under
a 2 GiB memory cap, 174 tokens/s prompt processing and 27.5 tokens/s generation (5-bit file).

## 8. Dépannage / Troubleshooting

- **L'IA locale ne démarre pas** : Réglages > IA locale montre l'état et l'erreur ; le détail technique (sans contenu)
  est dans `logs\llama-server.log` du dossier de données. Un antivirus peut bloquer `llama-server.exe` au premier
  lancement. *The local AI does not start: Settings > Local AI shows the state and error; technical details (no
  content) are in `logs\llama-server.log`. An antivirus may block `llama-server.exe` on first run.*
- **Analyse lente** : vérifiez que le modèle est sur un SSD et si le mode économie de mémoire est actif ; fermez les
  applications gourmandes. *Slow analysis: check that the model is on an SSD and whether low-memory mode is on.*
- **Empreinte refusée** : le fichier est incomplet ou différent du catalogue ; supprimez-le et relancez le
  téléchargement. *Digest rejected: the file is incomplete or not the catalogue's; delete it and download again.*
