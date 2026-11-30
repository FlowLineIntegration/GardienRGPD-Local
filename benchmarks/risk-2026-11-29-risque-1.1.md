# Évaluation du second niveau — 2026-11-29

*Meaning-based second level — evaluation.*

> **Méthode / method.** L'invite livrée, `risque-1.1`, a été réglée uniquement sur le jeu de mise au point
> (`eval/mise_au_point.jsonl`, 96 passages fictifs écrits à part) ; ce corpus ne l'a vue qu'une fois, pour cette
> mesure, sans retouche ensuite. Comparaison avec `risque-1.0` (même corpus, même modèle, `risk-2026-11-29.md`) :
> F1 par passage du modèle seul 95 % → 96 %, F1 par catégorie micro 60 % → 64 % et macro 61 % → 65 %. Sur le jeu de
> mise au point, le gain était plus grand (micro 57 % → 71 %) : une part du réglage ne se transpose pas, et c'est
> la mesure de ce corpus-ci qui compte. La latence médiane monte de 8 % (1,69 s → 1,83 s), comme sur le jeu de mise
> au point mesuré sur une machine au repos (1,80 s → 1,95 s) : les réponses sont plus longues (la raison précède
> la catégorie). Environ une minute de cette exécution a coïncidé avec d'autres travaux sur la
> machine : la latence peut en être un peu surestimée ; les scores, eux, ne dépendent pas du temps de calcul
> (température 0, une requête à la fois). The shipped prompt, `risque-1.1`, was tuned only on the separate tuning set;
> this corpus saw it once, for this run, with no change afterwards. Versus `risque-1.0` (same corpus and model):
> model-only passage F1 95% → 96%, category micro F1 60% → 64%, macro 61% → 65%. The gain on the tuning set was
> larger (micro 57% → 71%): part of the tuning does not carry over, and this corpus is the figure to trust. Median
> latency rises by 8% (1.69 s → 1.83 s), as on the tuning set measured on an idle machine (1.80 s → 1.95 s): answers
> are longer (the reason comes before the category). About one
> minute of this run overlapped other work on the machine, so latency may be slightly overstated; scores do not
> depend on timing (temperature 0, one request at a time).

> Évaluation indicative par un modèle local, sur un corpus fictif de passages courts écrits et annotés par un seul annotateur, l’assistant d’IA Claude, sans second annotateur : ces chiffres ne prédisent pas la performance sur de vrais documents. Première barrière, pas une certification ; vous restez responsable.
>
> Indicative evaluation of a local model on a fictitious corpus of short passages written and labelled by a single annotator, the Claude AI assistant, with no second annotator: these figures do not predict performance on real documents. A first barrier, not a certification; you remain responsible.

## Contexte / Setup

- Corpus : `corpus_risque.jsonl` (160 passages, 110 positifs, 50 négatifs), sha256 `e2bcb59683ddd148…`
- Modèle / model : Olala-v1.0-mini-7A1B-q5_k_m.gguf (sha256 `ed353d2632c406be…`)
- Invite / prompt : `risque-1.1` (empreinte `27168e1e195c8c53`), taxonomie `1.0`, moteur `55c22dca0c`
- Application : 1.0.0 ; machine : 16 cœurs physiques, 32472 Mo ; serveur : 8 fils, 2 slots, contexte 16384
- Exécution / run : 160 passages, 0 repris du cache, 319.2 s

## Détection par passage / passage-level detection

| Système / system | Précision | Rappel / recall | F1 | Faux positifs sur négatifs | Ensemble exact |
|---|---|---|---|---|---|
| Modèle seul / model only | 96 % | 96 % | 96 % | 8 % | 62 % |
| Filet lexical seul / lexical net only | 73 % | 45 % | 55 % | 36 % | 40 % |
| Modèle + filet / combined | 83 % | 98 % | 90 % | 44 % | 52 % |

## Par catégorie / per category

Précision / rappel / F1 ; « — » : non défini (aucune prédiction ou aucun positif).

| Catégorie | Niveau | Positifs | Modèle seul / model only | Filet lexical seul / lexical net only | Modèle + filet / combined |
|---|---|---|---|---|---|
| SANTE | eleve | 17 | 100 % / 65 % / 79 % | 67 % / 35 % / 46 % | 80 % / 71 % / 75 % |
| GENETIQUE | eleve | 4 | 100 % / 75 % / 86 % | 67 % / 50 % / 57 % | 80 % / 100 % / 89 % |
| BIOMETRIE | eleve | 3 | 60 % / 100 % / 75 % | 75 % / 100 % / 86 % | 50 % / 100 % / 67 % |
| ORIGINE | eleve | 9 | 73 % / 89 % / 80 % | 100 % / 11 % / 20 % | 73 % / 89 % / 80 % |
| OPINION_POLITIQUE | eleve | 9 | 89 % / 89 % / 89 % | 100 % / 22 % / 36 % | 89 % / 89 % / 89 % |
| RELIGION | eleve | 9 | 100 % / 56 % / 71 % | 75 % / 33 % / 46 % | 86 % / 67 % / 75 % |
| SYNDICAT | eleve | 9 | 57 % / 44 % / 50 % | 100 % / 44 % / 62 % | 70 % / 78 % / 74 % |
| VIE_SEXUELLE | eleve | 9 | 75 % / 67 % / 71 % | 100 % / 33 % / 50 % | 75 % / 67 % / 71 % |
| INFRACTION | eleve | 10 | 44 % / 70 % / 54 % | 57 % / 40 % / 47 % | 40 % / 80 % / 53 % |
| FINANCES | moyen | 10 | 75 % / 60 % / 67 % | 75 % / 30 % / 43 % | 70 % / 70 % / 70 % |
| SOCIAL | moyen | 12 | 58 % / 58 % / 58 % | 78 % / 58 % / 67 % | 56 % / 75 % / 64 % |
| MINEUR | moyen | 13 | 75 % / 69 % / 72 % | 88 % / 54 % / 67 % | 71 % / 77 % / 74 % |
| EVALUATION_RH | moyen | 13 | 57 % / 31 % / 40 % | 62 % / 38 % / 48 % | 54 % / 54 % / 54 % |
| LOCALISATION | faible | 9 | 56 % / 56 % / 56 % | 40 % / 22 % / 29 % | 46 % / 67 % / 55 % |
| RECOUPEMENT | moyen | 9 | 25 % / 33 % / 29 % | — / 0 % / — | 25 % / 33 % / 29 % |

| Total | | | micro F1 64 %, macro F1 65 % | micro F1 48 %, macro F1 50 % | micro F1 66 %, macro F1 68 % |

## Rappel par difficulté / recall by difficulty

| Difficulté | Modèle seul / model only | Filet lexical seul / lexical net only | Modèle + filet / combined |
|---|---|---|---|
| difficile | 54 % | 4 % | 58 % |
| facile | 79 % | 75 % | 96 % |
| moyen | 81 % | 25 % | 81 % |

## Extraits / excerpts

- Signalements du modèle : 150 ; extraits retrouvés dans le passage : 149 (99 %) — méthodes {'exact': 142, 'folded': 4, 'fuzzy': 4}
- Extraits vérifiés d’une catégorie juste qui chevauchent l’extrait de référence : 74 % (sur 103)
- Extraits réduits à une balise, écartés : 2

## Latence par passage / latency per passage

- 160 appels au modèle pendant cette exécution : moyenne 1966 ms, médiane 1826 ms, p95 3554.0 ms, max 16025.0 ms
- Débit médian : lecture 84.5 jetons/s, écriture 32.3 jetons/s ; part de l’invite reprise du cache : 96 %

## Échecs et niveaux / failures and levels

- Analyses impossibles : aucune / none
- Niveaux : positifs {'eleve': 71, 'moyen': 30, 'aucun': 2, 'faible': 7}, négatifs {'aucun': 28, 'faible': 18, 'eleve': 1, 'moyen': 3}
- Décisions recommandées : positifs {'mask_excerpts': 101, 'aucune': 2, 'keep': 7}, négatifs {'aucune': 28, 'keep': 18, 'mask_excerpts': 4}

Le niveau est fixé par le code (taxonomie publique), jamais par le modèle ; un indice lexical seul classe un passage en « risque faible », à vérifier, sans rien masquer. Le corpus sert à mesurer, pas à régler l’invite (voir `eval/README.md`).
*The level is set by code (public taxonomy), never by the model; a lexical cue alone only marks a passage "low risk", to check, without masking anything. The corpus is for measuring, not for tuning the prompt.*
