# Interface de Gardien RGPD Local / GDPR Guardian Local UI

React 19 + TypeScript 7 + Vite 8, sans autre dépendance d’exécution que `lucide-react`. Construite dans
`../src/gardien/web`, servie par l’application (FastAPI) sur `127.0.0.1`. Aucune ressource distante, aucun
`dangerouslySetInnerHTML`, aucun `eval` : le texte des documents passe par notre propre lecteur Markdown
(`src/lib/markdown.ts`), qui produit des données rendues en éléments React.

React 19 + TypeScript 7 + Vite 8, no runtime dependency besides `lucide-react`. Built into `../src/gardien/web` and
served by the app on `127.0.0.1`. No remote resource, no `dangerouslySetInnerHTML`, no `eval`: document text goes
through our own Markdown reader, which outputs data rendered as React elements.

## Commandes / commands

| Commande | Rôle |
|---|---|
| `npm run dev:mock` | Interface + **API fictive** (données inventées, `mock/`), sans moteur. `?mock=empty`, `first`, `nomodel`, `download`, `stale` (entrée de Claude Desktop périmée), `mixed` (une configuration de Claude Desktop connectée, une autre périmée), `verifying` (empreinte du modèle vérifiée au bout de 4 s), `noacl` (mode portable sur un support exFAT : avertissement en tête de Réglages › Confidentialité, C11) changent de scénario. Le document `d_demo10` montre une analyse incomplète (C1), `d_demo1` un masquage étendu par l’IA (C2b), `d_demo6` une nouvelle analyse sans résultat (C8) ; Réglages › Confidentialité demande confirmation avant d’effacer des originaux déjà gardés (C6). |
| `npm run dev` | Interface ; `/api` relayé vers `gardien serve --dev` sur `127.0.0.1:8765` (ouvrir d’abord `http://127.0.0.1:8765/?k=<clé>` une fois pour le cookie). |
| `npm run build` | Vérification des types puis construction de production dans `../src/gardien/web`. |
| `npm run typecheck` | Types de l’interface et de l’API fictive. |
| `npm test` | Tests (`node --test`) : lecteur Markdown sûr, garde-fou « pas de HTML brut », règles d’affichage pures de `src/lib/` (état de l’analyse, recommandations, registre, retours, mesure de qualité), textes (pseudonymisation, Claude) et vérificateur de typographie (échantillons de `scripts/typo-samples/`). |
| `npm run check:typo` | Typographie française (’, « », espace fine U+202F avant : ; ! ?) de `src/i18n/fr.ts` et de toute chaîne ou texte JSX d’allure française des autres sources de `src/`. |
| `npm run check:typo:backend` | Même contrôle sur les chaînes en français du backend Python (`../src/gardien`, `../packaging/*.py`, `../tools/*.py`). Chaque littéral entre guillemets simples ou doubles est lu, ses concaténations implicites jointes (un message coupé sur deux lignes est lu en entier) ; les chaînes entre triples guillemets (toutes, pas seulement les docstrings) et les commentaires ne le sont jamais. Une chaîne est lue française à ses accents, à ses mots courants (« fichier », « erreur », « vous »…), à ses élisions (« l’ », « d’ ») ou à sa clé `"fr"`. Règles du Python : élision écrite avec l’apostrophe droite (utiliser ’), espace ordinaire avant ; : ! ? (U+202F attendue, y compris pour le signe partagé de « fr / en : valeur »), « » sans U+202F, « ... » ; la règle du signe collé au mot ne vaut que pour l’interface. Ne sont pas lus : l’entrée du modèle (invite et exemples de `risk.py`, définitions `hint_fr` de `taxonomy.py`), les indices lexicaux (`cues`), les expressions régulières, les motifs de noms de fichiers et une source Python générée. Échantillons de non-régression : `scripts/typo-samples/` (`tests/typography.test.ts`). |
| `npm run shots [light\|dark\|sizes\|focus\|all]` | Captures Edge sans fenêtre de chaque écran (API fictive lancée) dans `screenshots/`. |
| `npm run drive` | Parcours interactifs réels (clics, frappe, SSE) par le protocole DevTools d’Edge ; relève les erreurs console et CSP. |

L’API fictive n’est chargée qu’en mode `mock` (import dynamique dans `vite.config.ts`) et n’entre jamais dans la
construction de production. The mock API is only loaded in `mock` mode and never reaches the production build.

## Organisation / layout

```
src/api/        types.ts (miroir de SPEC §6-7), client.ts (fetch, SSE avec reconnexion, pont pywebview)
src/state/      store.ts (magasin externe + crochets, routage par #/…, actions)
src/i18n/       fr.ts (référence), en.ts (mêmes clés, vérifiées par le type), index.ts
src/lib/        markdown.ts (lecteur sûr, positions au caractère), format.ts (nombres, dates, tailles), règles pures
                testées : analysis.ts (état de l’analyse, niveau, recommandations, filtres), journal.ts (registre),
                evaluation.ts (mesure de qualité), retention.ts (confirmation avant effacement), claude.ts, drop.ts,
                status.ts, feedback.ts, notify.ts (messages et ajouts refusés) ; ces modules n’importent rien à
                l’exécution, pour que `node --test` les charge tels quels
src/components/ boutons, badges de risque, puces, dialogue piégeant le focus, messages, onglets, choix, Markdown sûr…
src/screens/    Accueil, Document (plan · texte · bilan et fiches), Mes documents, Registre, Réglages, Aide, Nous écrire,
                Premier lancement
src/styles/     tokens.css (clair/sombre, tailles 18/20/22 px), base.css, components.css, screens.css
mock/           API fictive de développement (données inventées)
scripts/        vérifications : typographie, captures, parcours interactifs
```

Adresses internes (utiles aux captures) : `#/document/<id>?tab=original&section=s0003`, `#/settings/ai`,
`#/help/write/detection`, `#/onboarding?step=2`. En développement : `?theme=dark&size=xlarge&lang=en`, et pour les
captures `?focus=<sélecteur>` (focus clavier) ou `?click=<sélecteur>` (ouvre par exemple une confirmation).

Polices : GR Sans et GR Mono (sous-ensembles de Red Hat Text / Red Hat Mono, SIL OFL 1.1), licences dans
`public/fonts/`, copiées telles quelles dans la construction.
