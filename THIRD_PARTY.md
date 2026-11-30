# Tiers : composants, modèle et polices / Third party: components, model and fonts

Le code de Gardien RGPD Local est sous licence MIT ([LICENSE](LICENSE)). L'application embarque aussi des composants
de tiers, chacun sous sa propre licence ; toutes permettent la redistribution, sous réserve des attributions
ci-dessous. Les textes de licence sont dans [`licenses/`](licenses/) et, dans l'application construite, dans le
dossier `licenses\` à côté de `GardienRGPD.exe` (textes des paquets Python et de l'interface copiés par
`tools/gen_third_party.py --collect-licenses`).

**EN.** Gardien RGPD Local's code is MIT-licensed. The application also bundles third-party components, each under its
own licence; all allow redistribution, with the attributions below. Licence texts are in [`licenses/`](licenses/) and,
in the built application, in the `licenses\` folder next to `GardienRGPD.exe` (Python and UI package texts copied by
`tools/gen_third_party.py --collect-licenses`).

## 1. Composants principaux / Main components

| Composant / component | Version | Licence | Où / where | Attribution, texte / attribution, text |
|---|---|---|---|---|
| GDPRGuardian (`gdprguardian`, `gdprguardian-core`), moteur du premier niveau / first-level engine | 1.0.2 | MIT | `_internal\` (roues de l'archive officielle, empreintes de l'amont / official archive wheels, upstream digests) | Guillaume CLEMENT, Flow Line Intégration ; [`licenses/gdprguardian/LICENSE`](licenses/gdprguardian/LICENSE). Les crates Rust compilées dans `gdprguardian-core` sont listées dans son SBOM CycloneDX (copié avec ses licences) / the Rust crates compiled into `gdprguardian-core` are listed in its CycloneDX SBOM |
| Fork llama.cpp d'OVHai / OVHai's llama.cpp fork ([OVHai-LLM/llama.cpp](https://github.com/OVHai-LLM/llama.cpp)) | commit `55c22dca0c987f247c21b427c3b3a09e1a28187f` | MIT | `_internal\runtime\llama\` (`llama-server.exe`, `libllama`, `ggml*`) | The ggml authors ; `licenses\llama.cpp\llama.cpp-LICENSE.txt` (copié de la source par / copied from the source by `tools/build_llama.ps1`) |
| Avis propres à deux fichiers du fork / per-file notices of two fork files : `llamafile/sgemm.cpp`, `rope_yarn` | même commit / same commit | MIT | `ggml-cpu-*.dll` | Copyright 2024 Mozilla Foundation ; Copyright (c) 2023 Jeffrey Quesnelle and Bowen Peng ; `licenses\llama.cpp\ggml-cpu-file-notices.txt` |
| cpp-httplib (client et serveur HTTP de llama.cpp / llama.cpp's HTTP client and server) | vendu par le fork / vendored in the fork | MIT | `libllama-common.dll`, `libllama-server-impl.dll` | Copyright (c) 2017 yhirose ; `licenses\llama.cpp\cpp-httplib-LICENSE.txt` |
| nlohmann/json | vendu par le fork / vendored in the fork | MIT | `libllama-common.dll` | Copyright (c) 2013-2025 Niels Lohmann ; `licenses\llama.cpp\nlohmann-json-LICENSE.txt` |
| rotate-bits, sha256 (empreintes de `libmtmd` / `libmtmd` hashing) | vendus par le fork / vendored in the fork | MIT ; domaine public / public domain | `libmtmd.dll` | Copyright (c) 2021 William Casarin ; Igor Pavlov (domaine public) ; `licenses\llama.cpp\rotate-bits-LICENSE.txt`, `sha256-LICENSE.txt` |
| xxHash | vendu par le fork / vendored in the fork | BSD-2-Clause | compilé dans la bibliothèque statique `vendor-hash`, non référencé par les DLL livrées ; texte livré par précaution / compiled into the static `vendor-hash` library, not referenced by the shipped DLLs; text shipped as a precaution | Copyright (c) 2012-2021 Yann Collet ; `licenses\llama.cpp\xxhash-LICENSE.txt` |
| stb_image, miniaudio, subprocess.h (sheredom), sha1 | vendus par le fork / vendored in the fork | domaine public (stb_image et miniaudio en proposent le choix), Unlicense / public domain (offered as a choice by stb_image and miniaudio), Unlicense | `libmtmd.dll`, `libllama-common.dll` | aucune attribution requise / no attribution required |
| Bibliothèques d'exécution de llvm-mingw / llvm-mingw runtime libraries (`libc++`, `libunwind`, `libomp`) | 20261117 | Apache-2.0 WITH LLVM-exception | `_internal\runtime\llama\` | `licenses\llama.cpp\llvm-mingw-LICENSE.txt` |
| winpthreads (`libwinpthread-1.dll`), projet mingw-w64 | 20261117 | MIT AND BSD-3-Clause (parties dérivées de / parts derived from Lockless Inc.) | `_internal\runtime\llama\` | [`licenses/winpthreads/COPYING.txt`](licenses/winpthreads/COPYING.txt) (texte complet de la chaîne / full toolchain text), aussi / also `licenses\llama.cpp\winpthreads-COPYING.txt` |
| Code d'amorçage mingw-w64 lié dans chaque binaire du moteur / mingw-w64 start-up code linked into every engine binary | 20261117 | ZPL-2.1 et autres, voir le texte / and others, see the text | `_internal\runtime\llama\` | `licenses\llama.cpp\mingw-w64-runtime-COPYING.txt` |
| GR Sans, GR Mono (sous-ensembles de / subsets of Red Hat Text, Red Hat Mono) | 2024 | SIL Open Font License 1.1, sans nom de fonte réservé / no Reserved Font Name | interface / UI | Copyright 2024 The Red Hat Project Authors ; [`licenses/fonts/`](licenses/fonts/) (textes complets et modifications / full texts and changes) |
| Icônes Lucide / Lucide icons (`lucide-react`) | voir § 3 / see § 3 | ISC | interface / UI | Lucide Contributors ; texte copié depuis `node_modules` / text copied from `node_modules` |
| SDK WebView2 de Microsoft / Microsoft WebView2 SDK (`Microsoft.Web.WebView2.Core.dll`, `…WinForms.dll`, `WebView2Loader.dll`) | 1.0.3856.49, fourni par / shipped with pywebview 6.2.1 | licence de type BSD du paquet NuGet `Microsoft.Web.WebView2` / BSD-style licence of the NuGet package | `_internal\webview\lib\` | Copyright (C) Microsoft Corporation ; [`licenses/webview2/LICENSE.txt`](licenses/webview2/LICENSE.txt). Le runtime WebView2 lui-même n'est pas redistribué (composant de Windows) / the WebView2 runtime itself is not redistributed (Windows component) |

**FreeType.** Ce logiciel utilise le code de FreeType, par PDFium dans pypdfium2 : portions of this software are
copyright © The FreeType Project (www.freetype.org). All rights reserved.

Certaines roues Python embarquent du code compilé de tiers (OpenSSL dans `cryptography`, PDFium dans `pypdfium2`,
crates Rust dans `pydantic-core`, `python-calamine`, `rpds-py`…) ; leurs textes sont dans le dossier `.dist-info` de
chaque roue, copié dans `licenses\python\`. Deux roues ne livrent pas de texte ; le dépôt le fournit, dans
`licenses/python/` : `cobble` 0.1.4 (BSD-2-Clause, Michael Williamson, <https://github.com/mwilliamson/python-cobble> ;
le dépôt de l'amont n'a ni fichier de licence ni ligne de copyright, son README déclare la BSD à deux clauses) et
`proxy-tools` 0.1.0 (déclarée MIT dans ses métadonnées ; le `LICENSE.txt` de <https://github.com/jtushman/proxy_tools>
est une BSD à deux clauses, Armin Ronacher et Jonathan Tushman, recopiée telle quelle). `tools/gen_third_party.py
--collect-licenses` fait échouer la construction si un paquet livré n'a pas de texte.

**Chemins venus de l'amont / paths from upstream.** Des roues compilées contiennent des chemins du poste de
construction de leur amont (registre de crates Cargo d'un profil Windows), laissés par le compilateur Rust : la roue
officielle `gdprguardian_core` (`gdprguardian_core.pyd`, noyau Rust), et cinq roues qui citent
`C:\Users\runneradmin`, le compte partagé des exécuteurs de GitHub Actions, sans nom de personne (`ahocorasick-rs`,
`cryptography`, `pydantic-core`, `python-calamine`, `rpds-py`). Nous livrons ces roues telles que publiées, empreinte
vérifiée : ces chemins ne peuvent pas être retirés de notre côté ; la correction relève d'une reconstruction en amont
(`--remap-path-prefix`). Ils ne viennent pas de notre poste : la construction refuse tout fichier qui cite le chemin
du dépôt ou le profil Windows de qui construit (`tools/build.ps1`, `tools/build_helpers.py scan-paths`) ; sur un
exécuteur hébergé par GitHub, dont le profil est ce compte partagé, elle ne cherche que le chemin du dépôt.

**EN.** Some Python wheels bundle compiled third-party code (OpenSSL in `cryptography`, PDFium in `pypdfium2`, Rust
crates in `pydantic-core`, `python-calamine`, `rpds-py`…); their texts are in each wheel's `.dist-info` folder, copied
into `licenses\python\`. Two wheels ship no text, so the repository provides it under `licenses/python/`: `cobble`
0.1.4 (BSD-2-Clause; upstream has no licence file or copyright line, its README declares 2-clause BSD) and
`proxy-tools` 0.1.0 (MIT in its metadata; its repository's `LICENSE.txt` is a 2-clause BSD naming Armin Ronacher and
Jonathan Tushman, copied as is). The build fails when a shipped package has no text. **Paths from upstream**:
compiled wheels contain paths from their upstream's build machine (a Windows profile's Cargo registry), left by the
Rust compiler: the official `gdprguardian_core` wheel (`gdprguardian_core.pyd`, Rust core), and five wheels quoting
`C:\Users\runneradmin`, the shared account of GitHub Actions runners, with no person's name (`ahocorasick-rs`,
`cryptography`, `pydantic-core`, `python-calamine`, `rpds-py`). We ship these wheels as published, digest checked, so
the paths cannot be removed on our side (an upstream rebuild with `--remap-path-prefix` would). They do not come from
our machine: the build rejects any file quoting the repository path or the builder's Windows profile; on a
GitHub-hosted runner, whose profile is that shared account, it only searches for the repository path.

## 2. Paquets Python embarqués / Bundled Python packages

Fermeture des dépendances d'exécution de `uv.lock` pour Windows x64 (sans les outils de développement), licence telle
que déclarée par chaque paquet ; l'exécutable n'embarque que les modules effectivement importés. Générée par
`tools/gen_third_party.py --write`, vérifiée par la CI.

**EN.** Closure of the run-time dependencies in `uv.lock` for Windows x64 (without development tools), licence as
declared by each package; the executable only bundles the modules actually imported. Generated by
`tools/gen_third_party.py --write`, checked by CI.

<!-- python:debut -->
| Paquet / package | Version | Licence déclarée / declared licence | Requis par / required by |
|---|---|---|---|
| CPython (interpréteur embarqué / bundled interpreter) | 3.12 | PSF-2.0 | PyInstaller |
| PyInstaller (chargeur des .exe / executables' bootloader) | 6.22.3 | GPL-2.0-or-later avec exception pour le chargeur / with bootloader exception | construction / build |
| ahocorasick-rs | 1.0.4 | Apache 2.0 | gdprguardian |
| annotated-doc | 0.0.7 | MIT | fastapi |
| annotated-types | 0.8.0 | MIT | pydantic |
| anyio | 4.16.0 | MIT | fastapi |
| attrs | 26.1.0 | MIT | jsonschema |
| beautifulsoup4 | 4.15.0 | MIT License | gdprguardian |
| bottle | 0.13.5 | MIT | pywebview |
| certifi | 2026.11.20 | MPL-2.0 | gardien-rgpd-local |
| cffi | 2.1.1 | MIT-0 | cryptography |
| charset-normalizer | 3.5.3 | MIT | gdprguardian |
| click | 8.5.1 | BSD-3-Clause | uvicorn |
| clr-loader | 0.3.1 | MIT (d’après le texte / from the text) | pythonnet |
| cobble | 0.1.4 | BSD | mammoth |
| cryptography | 50.0.2 | Apache-2.0 OR BSD-3-Clause | pyjwt |
| defusedxml | 0.7.1 | PSFL | gdprguardian |
| fastapi | 0.165.0 | MIT | gardien-rgpd-local |
| gdprguardian | 1.0.2 | MIT | gardien-rgpd-local |
| gdprguardian-core | 1.0.2 | MIT | gardien-rgpd-local |
| h11 | 0.16.0 | MIT | uvicorn |
| httpcore | 1.0.9 | BSD-3-Clause | httpx |
| httpcore2 | 2.16.2 | BSD-3-Clause | httpx2 |
| httpx | 0.29.0 | BSD-3-Clause | gardien-rgpd-local |
| httpx2 | 2.16.2 | BSD-3-Clause | mcp |
| idna | 3.20 | BSD-3-Clause | httpx |
| jsonschema | 4.26.0 | MIT | mcp |
| jsonschema-specifications | 2025.9.1 | MIT | jsonschema |
| lxml | 6.2.0 | BSD-3-Clause | gardien-rgpd-local |
| mammoth | 1.13.0 | BSD-2-Clause | gdprguardian |
| markdownify | 1.2.4 | MIT | gdprguardian |
| mcp | 2.3.0 | MIT | gardien-rgpd-local |
| mcp-types | 2.3.0 | MIT | mcp |
| olefile | 0.47 | BSD | gdprguardian |
| opentelemetry-api | 1.45.2 | Apache-2.0 | fastapi |
| phonenumberslite | 9.0.44 | Apache-2.0 | gdprguardian |
| pillow | 13.0.0 | MIT-CMU | python-pptx |
| proxy-tools | 0.1.0 | MIT | pywebview |
| psutil | 7.2.2 | BSD-3-Clause | gardien-rgpd-local |
| pycparser | 3.12 | BSD-3-Clause | cffi |
| pydantic | 2.14.4 | MIT | fastapi |
| pydantic-core | 2.50.5 | MIT | pydantic |
| pyjwt | 2.15.1 | MIT | mcp |
| pypdf | 7.2.0 | BSD-3-Clause | gdprguardian |
| pypdfium2 | 5.15.2 | BSD-3-Clause, Apache-2.0, dependency licenses | gdprguardian |
| python-calamine | 0.10.0 | MIT | gdprguardian |
| python-docx | 1.2.0 | MIT | gardien-rgpd-local |
| python-multipart | 0.0.34 | Apache-2.0 | gardien-rgpd-local |
| python-oxmsg | 0.0.2 | MIT | gdprguardian |
| python-pptx | 1.0.2 | MIT | gdprguardian |
| pythonnet | 3.2.1 | MIT | pywebview |
| pywebview | 6.2.1 | BSD | gardien-rgpd-local |
| pywin32 | 312 | PSF | mcp |
| referencing | 0.37.0 | MIT | jsonschema |
| rpds-py | 2026.9.1 | MIT | jsonschema |
| soupsieve | 4.1.3 | MIT | beautifulsoup4 |
| sse-starlette | 3.7.1 | BSD-3-Clause | mcp |
| starlette | 1.10.0 | BSD-3-Clause | fastapi |
| truststore | 0.10.5 | MIT | httpx2 |
| typing-extensions | 4.16.0 | PSF-2.0 | fastapi |
| typing-inspection | 0.4.5 | MIT | fastapi |
| uvicorn | 0.55.0 | BSD-3-Clause | gardien-rgpd-local |
| xlsxwriter | 3.3.4 | BSD-2-Clause | python-pptx |
<!-- python:fin -->

PyInstaller lui-même n'est pas redistribué ; seul son chargeur, au début de chaque `.exe`, l'est, sous l'exception de
sa licence qui permet de distribuer l'application sous la licence de son choix. *PyInstaller itself is not
redistributed; only its bootloader, at the start of each `.exe`, is, under its licence's exception that lets the
application be distributed under any licence.*

## 3. Interface : paquets embarqués / UI: bundled packages

Dépendances d'exécution de `frontend/package-lock.json`, compilées dans `src/gardien/web` par Vite. Générée par le même
script. *Run-time dependencies of `frontend/package-lock.json`, compiled into `src/gardien/web` by Vite.*

<!-- frontend:debut -->
| Paquet / package | Version | Licence | Requis par / required by |
|---|---|---|---|
| lucide-react | 1.83.0 | ISC | frontend |
| react | 19.3.1 | MIT | frontend |
| react-dom | 19.3.1 | MIT | frontend |
| scheduler | 0.28.0 | MIT | react-dom |
<!-- frontend:fin -->

## 4. Ce qui n'est pas dans l'archive / What is not in the archive

| Élément / item | Licence | Comment l'obtenir / how to get it |
|---|---|---|
| **Olala 1.0 mini**, OVH LLM SAS (OVHai LLM, groupe OVHcloud), fichiers GGUF / GGUF files | Apache-2.0 ; tokeniseur du projet Qwen, Apache-2.0 / tokenizer from the Qwen project | téléchargé une fois depuis l'application (`OVHaiLLM/Olala-v1.0-mini-7A1B-GGUF`, révision épinglée, SHA-256 vérifié) ; inclus dans l'édition hors ligne. `NOTICE` et licence : [`licenses/olala/`](licenses/olala/), livrés dans tous les cas / downloaded once from the app; included in the offline edition. `NOTICE` and licence ship in every case |
| Runtime Microsoft Edge WebView2 | licence de Microsoft / Microsoft licence | composant de Windows 11 et de la plupart des Windows 10 / Windows component |

## 5. Outils de construction, non redistribués / Build tools, not redistributed

llvm-mingw 20261117 (clang, lld ; Apache-2.0 WITH LLVM-exception, et les licences de ses composants / and its
components' licences), CMake 4.4.5 (BSD-3-Clause) et Ninja 1.13.2 (Apache-2.0) en roues Python, PyInstaller (GPL-2.0-or-later avec
exception pour le chargeur / with bootloader exception), Node.js, Vite (MIT), TypeScript (Apache-2.0),
`@vitejs/plugin-react` (MIT), pytest (MIT), ruff (MIT).

## 6. Données / Data

Le corpus d'évaluation `eval/corpus_risque.jsonl` est **fictif**, écrit pour ce projet (MIT) : personnes, situations,
montants et numéros inventés. Les listes d'indices lexicaux de `src/gardien/taxonomy.py` sont rédigées pour ce projet
(MIT). *The evaluation corpus is **fictitious**, written for this project (MIT); the lexical cue lists are written for
this project (MIT).*
