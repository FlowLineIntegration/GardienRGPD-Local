# Contribuer / Contributing

1. Lire [docs/SPEC.md](docs/SPEC.md) (contrats entre modules, règles d'honnêteté), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
   et [docs/GOUVERNANCE.md](docs/GOUVERNANCE.md). Invariants : l'application n'ouvre aucune connexion vers
   l'extérieur (seule exception : le téléchargement du modèle demandé ; ce que l'utilisateur confie à Claude part chez
   Anthropic, et les textes le disent), la garde réseau s'installe dans chaque processus Python, processus de
   conversion compris, un chemin reçu passe par `winutil.check_local_path` avant tout accès au disque, le modèle ne
   lit que la version protégée, aucun contenu dans les journaux, le code décide des niveaux et l'humain du masquage,
   une décision de masquage ne fait que grandir.
   Read the spec, architecture and governance documents first; keep the invariants.
2. Identifiants en anglais ; docstrings et commentaires courts, en français puis en anglais ; textes de l'interface en
   français d'abord, avec leur version anglaise, typographie française (apostrophe ’, « », espace fine insécable
   U+202F avant « : ; ! ? » et dans « »). En Python, écrivez-la `NNBSP = chr(0x202F)` ou `"\u202f"` (l'échappement,
   jamais le caractère invisible) ; vérifiez avec `npm run check:typo` et `npm run check:typo:backend` dans
   `frontend/`.
   English identifiers; short FR then EN docstrings and comments; UI text French first with its English version,
   French typography checked by the two `check:typo` scripts (in Python, U+202F is written `"\u202f"` or
   `chr(0x202F)`, never as the invisible character).
3. `uv sync --frozen`, puis, dans `frontend/`, `npm ci` : les tests Python lisent les textes de licence des paquets
   de l'interface dans `frontend/node_modules`. Ensuite `uv run ruff check .` et `uv run pytest -m "not llm"` ; les
   tests marqués `llm` demandent le modèle et `llama-server` (`tools\build_llama.ps1`). Interface, dans `frontend/` :
   `npm run typecheck`, `npm test`, `npm run check:typo` (interface) et `npm run check:typo:backend` (messages du
   backend Python) ; la CI lance les mêmes commandes.
   `uv sync --frozen`, then `npm ci` in `frontend/`: the Python tests read the UI packages' licence texts from
   `frontend/node_modules`. Then `uv run ruff check .` and `uv run pytest -m "not llm"`; tests marked `llm` need the
   model and `llama-server`. UI, in `frontend/`: `npm run typecheck`, `npm test`, `npm run check:typo` (UI) and
   `npm run check:typo:backend` (Python backend messages); CI runs the same commands.
4. Une dépendance de plus seulement si elle est indispensable ; puis `uv run python tools/gen_third_party.py --write`.
   Une catégorie, un niveau ou un indice qui change : changer `TAXONOMY_VERSION`, lancer
   `uv run python tools/gen_taxonomy_table.py --write`, noter le changement dans le [CHANGELOG](CHANGELOG.md) et
   publier une nouvelle mesure. Une invite qui change : changer `PROMPT_VERSION`, même suite ; elle se règle sur
   `eval/mise_au_point.jsonl`, jamais sur `eval/corpus_risque.jsonl`, gardé pour la mesure.
   Add a dependency only if indispensable, then regenerate THIRD_PARTY.md. A taxonomy or prompt change bumps its
   version, regenerates the table, goes into the changelog and is followed by a new published measurement; a prompt is
   tuned on `eval/mise_au_point.jsonl`, never on the evaluation corpus.
5. Ne jamais réécrire un résultat de mesure moins bon : on publie la nouvelle mesure à côté. Pas de « conforme RGPD »,
   « anonyme », « garanti », « certifié » ni « zéro fuite » dans les textes ; dire « première barrière, pas une
   certification », « évaluation indicative ». Le résultat est une pseudonymisation : dans l'interface, « protéger »,
   « masquer les identifiants », « version protégée », jamais « anonyme » ni « sûr ». Une affirmation sur le réseau,
   la construction ou les licences doit être vérifiable dans le code ou par un test.
   Never rewrite a worse measurement: publish the new one alongside. No compliance, anonymity, guarantee,
   certification or zero-leak claims. The output is pseudonymisation: in the UI say "protect", "mask identifiers",
   "protected version", never "anonymous" or "safe". A claim about the network, the build or licences must be checkable
   in the code or by a test.
6. Une roue Python qui ne livre pas de texte de licence : l'ajouter dans `licenses/python/<paquet>-<version>/`, sinon
   `tools/build.ps1` échoue. A wheel shipping no licence text: add it under `licenses/python/<package>-<version>/`,
   otherwise the build fails.
7. Données de test : uniquement fictives. Jamais de vraies données personnelles, ni dans le dépôt, ni dans une issue,
   ni dans une capture d'écran.
   Test data: fictitious only. Never real personal data, in the repository, an issue or a screenshot.
