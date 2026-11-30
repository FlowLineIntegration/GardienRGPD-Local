# Évaluation du second niveau — 2026-11-29

*Meaning-based second level — evaluation.*

> **Brouillon, non retenu / draft, not shipped.** Première mesure, avec les 4 exemples écrits dans le bloc
> développeur (empreinte `a06001772f6951f4`). Le modèle ne signalait presque rien (rappel 15 %) ; l'invite livrée
> présente les exemples comme de vrais échanges : voir `risk-2026-11-29.md` (`risque-1.0`) et
> `risk-2026-11-29-risque-1.1.md` (`risque-1.1`, livrée). Gardé pour la traçabilité.
> First measurement, examples written inside the developer block; the shipped prompts (`risque-1.0`, then
> `risque-1.1`) render them as real turns.

> Évaluation indicative par un modèle local, sur un corpus fictif de passages courts écrits et annotés par un seul annotateur, l’assistant d’IA Claude, sans second annotateur : ces chiffres ne prédisent pas la performance sur de vrais documents. Première barrière, pas une certification ; vous restez responsable.
>
> Indicative evaluation of a local model on a fictitious corpus of short passages written and labelled by a single annotator, the Claude AI assistant, with no second annotator: these figures do not predict performance on real documents. A first barrier, not a certification; you remain responsible.

## Contexte / Setup

- Corpus : `corpus_risque.jsonl` (160 passages, 110 positifs, 50 négatifs), sha256 `e2bcb59683ddd148…`
- Modèle / model : Olala-v1.0-mini-7A1B-q5_k_m.gguf (sha256 `ed353d2632c406be…`)
- Invite / prompt : `risque-1.0` (empreinte `a06001772f6951f4`), taxonomie `1.0`, moteur `55c22dca0c`
- Application : 1.0.0 ; machine : 16 cœurs physiques, 32472 Mo ; serveur : 8 fils, 2 slots, contexte 16384
- Exécution / run : 160 passages, 0 repris du cache, 164.1 s

## Détection par passage / passage-level detection

| Système / system | Précision | Rappel / recall | F1 | Faux positifs sur négatifs | Ensemble exact |
|---|---|---|---|---|---|
| Modèle seul / model only | 100 % | 15 % | 27 % | 0 % | 35 % |
| Filet lexical seul / lexical net only | 73 % | 45 % | 55 % | 36 % | 40 % |
| Modèle + filet / combined | 76 % | 51 % | 61 % | 36 % | 42 % |

## Par catégorie / per category

Précision / rappel / F1 ; « — » : non défini (aucune prédiction ou aucun positif).

| Catégorie | Niveau | Positifs | Modèle seul / model only | Filet lexical seul / lexical net only | Modèle + filet / combined |
|---|---|---|---|---|---|
| SANTE | eleve | 17 | 100 % / 35 % / 52 % | 67 % / 35 % / 46 % | 75 % / 53 % / 62 % |
| GENETIQUE | eleve | 4 | 100 % / 75 % / 86 % | 67 % / 50 % / 57 % | 75 % / 75 % / 75 % |
| BIOMETRIE | eleve | 3 | — / 0 % / — | 75 % / 100 % / 86 % | 75 % / 100 % / 86 % |
| ORIGINE | eleve | 9 | — / 0 % / — | 100 % / 11 % / 20 % | 100 % / 11 % / 20 % |
| OPINION_POLITIQUE | eleve | 9 | 100 % / 11 % / 20 % | 100 % / 22 % / 36 % | 100 % / 33 % / 50 % |
| RELIGION | eleve | 9 | 50 % / 11 % / 18 % | 75 % / 33 % / 46 % | 60 % / 33 % / 43 % |
| SYNDICAT | eleve | 9 | — / 0 % / — | 100 % / 44 % / 62 % | 100 % / 44 % / 62 % |
| VIE_SEXUELLE | eleve | 9 | 100 % / 11 % / 20 % | 100 % / 33 % / 50 % | 100 % / 33 % / 50 % |
| INFRACTION | eleve | 10 | 75 % / 30 % / 43 % | 57 % / 40 % / 47 % | 56 % / 50 % / 53 % |
| FINANCES | moyen | 10 | — / 0 % / — | 75 % / 30 % / 43 % | 75 % / 30 % / 43 % |
| SOCIAL | moyen | 12 | — / 0 % / — | 78 % / 58 % / 67 % | 78 % / 58 % / 67 % |
| MINEUR | moyen | 13 | — / 0 % / — | 88 % / 54 % / 67 % | 88 % / 54 % / 67 % |
| EVALUATION_RH | moyen | 13 | — / 0 % / — | 62 % / 38 % / 48 % | 62 % / 38 % / 48 % |
| LOCALISATION | faible | 9 | — / 0 % / — | 40 % / 22 % / 29 % | 40 % / 22 % / 29 % |
| RECOUPEMENT | moyen | 9 | — / 0 % / — | — / 0 % / — | — / 0 % / — |

| Total | | | micro F1 19 %, macro F1 40 % | micro F1 48 %, macro F1 50 % | micro F1 52 %, macro F1 54 % |

## Rappel par difficulté / recall by difficulty

| Difficulté | Modèle seul / model only | Filet lexical seul / lexical net only | Modèle + filet / combined |
|---|---|---|---|
| difficile | 8 % | 4 % | 12 % |
| facile | 17 % | 75 % | 75 % |
| moyen | 12 % | 25 % | 34 % |

## Extraits / excerpts

- Signalements du modèle : 17 ; extraits retrouvés dans le passage : 17 (100 %) — méthodes {'exact': 16, 'fuzzy': 1}
- Extraits vérifiés d’une catégorie juste qui chevauchent l’extrait de référence : 87 % (sur 15)
- Extraits réduits à une balise, écartés : 0

## Latence par passage / latency per passage

- 160 appels au modèle pendant cette exécution : moyenne 2024 ms, médiane 1738 ms, p95 4643.0 ms, max 13678.0 ms
- Débit médian : lecture 85.0 jetons/s, écriture 9.3 jetons/s ; part de l’invite reprise du cache : 95 %

## Échecs et niveaux / failures and levels

- Analyses impossibles : aucune / none
- Niveaux : positifs {'faible': 39, 'aucun': 54, 'eleve': 17}, négatifs {'aucun': 32, 'faible': 18}
- Décisions recommandées : positifs {'keep': 39, 'aucune': 54, 'mask_excerpts': 17}, négatifs {'aucune': 32, 'keep': 18}

Le niveau est fixé par le code (taxonomie publique), jamais par le modèle ; un indice lexical seul classe un passage en « risque faible », à vérifier, sans rien masquer. Le corpus sert à mesurer, pas à régler l’invite (voir `eval/README.md`).
*The level is set by code (public taxonomy), never by the model; a lexical cue alone only marks a passage "low risk", to check, without masking anything. The corpus is for measuring, not for tuning the prompt.*
