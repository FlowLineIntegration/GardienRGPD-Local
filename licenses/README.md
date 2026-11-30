# Licences de tiers / Third-party licences

Textes de licence livrés avec l'application. La liste complète des composants et de leurs licences est dans
[THIRD_PARTY.md](../THIRD_PARTY.md). *Licence texts shipped with the application; the full list is in THIRD_PARTY.md.*

| Dossier / folder | Composant / component | Licence |
|---|---|---|
| `gdprguardian/` | GDPRGuardian 1.0.2, moteur du premier niveau / first-level engine | MIT |
| `olala/` | Olala 1.0 mini (OVH LLM SAS) : `LICENSE` et `NOTICE`, à garder avec le modèle / to keep with the model | Apache-2.0 |
| `fonts/` | GR Sans, GR Mono (Red Hat Text, Red Hat Mono) : textes complets et modifications / full texts and changes | SIL OFL 1.1 |
| `winpthreads/` | `libwinpthread-1.dll` (mingw-w64), livrée avec `llama-server.exe` : texte complet de la chaîne / shipped with it: full toolchain text | MIT AND BSD-3-Clause |
| `webview2/` | SDK WebView2 de Microsoft 1.0.3856.49 (`Microsoft.Web.WebView2.*.dll`, `WebView2Loader.dll`), dans la roue pywebview / inside the pywebview wheel | licence de type BSD de Microsoft / Microsoft BSD-style |
| `python/<paquet>-<version>/` | textes des roues qui n'en livrent pas : `cobble` 0.1.4, `proxy-tools` 0.1.0 / texts for wheels that ship none | BSD-2-Clause |

Ajoutés par la construction, dans le dossier `licenses\` de `dist\GardienRGPD\` / added by the build:

- `llama.cpp\` : copie de `runtime/llama/licenses/`, que `tools/build_llama.ps1` produit depuis la source du fork
  épinglé et la chaîne llvm-mingw : `llama.cpp-LICENSE.txt` (MIT, The ggml authors), `cpp-httplib-LICENSE.txt`,
  `nlohmann-json-LICENSE.txt`, `rotate-bits-LICENSE.txt` (MIT), `sha256-LICENSE.txt` (domaine public / public
  domain), `xxhash-LICENSE.txt` (BSD-2-Clause), `ggml-cpu-file-notices.txt` (avis MIT propres à deux fichiers / MIT
  notices of two files), `llvm-mingw-LICENSE.txt` (licence LLVM de `libc++`, `libunwind`, `libomp` ; Apache-2.0 WITH
  LLVM-exception), `winpthreads-COPYING.txt`, `mingw-w64-runtime-COPYING.txt` (code d'amorçage lié dans chaque
  binaire / start-up code linked into every binary). `tools/build.ps1` échoue s'il en manque un / fails when one is
  missing.
- `python\<paquet>-<version>\`, `frontend\<paquet>-<version>\` : textes copiés des paquets embarqués par
  `tools/gen_third_party.py --collect-licenses`, qui échoue si un paquet livré n'en a pas / texts copied from the
  bundled packages; fails when a shipped package has none.

Le contenu de ce dossier du dépôt est aussi copié dans `_internal\licenses\` ; les licences du moteur local sont
aussi dans `_internal\runtime\llama\licenses\`. *This repository folder is also copied into `_internal\licenses\`;
the local engine's licences also sit in `_internal\runtime\llama\licenses\`.*
