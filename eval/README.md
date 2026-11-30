# Corpus d'évaluation du second niveau / Second-level evaluation corpus

## Français

**Ce que c'est.** `corpus_risque.jsonl` contient 160 passages courts (1 à 3 phrases), en français, dont les
identifiants sont déjà masqués comme le fait le premier niveau (`[PERSONNE_1]`, `[DATE_1]`, `[TEL_1]`, `[EMAIL_1]`…).
Il sert à mesurer si le modèle local repère les
risques « de sens » de la taxonomie fermée (`src/gardien/taxonomy.py`, version 1.0). Chaque ligne donne les catégories
attendues (`labels`), pour chacune 1 ou 2 extraits exacts du texte qui la justifient (`excerpts`), une famille de
document, une difficulté et une note.

**Contenu.** 110 passages positifs, dont 35 à 2 catégories, et 50 négatifs. Chaque catégorie a au moins 9 positifs,
sauf la génétique (4) et la biométrie (3), rares dans les documents courants ; santé : 17. 45 négatifs sur 50 sont des
pièges : un mot trompeur au sens figuré ou technique (« la santé financière de l'entreprise », « le syndicat des
copropriétaires », « l'église Saint-Martin » comme lieu de rendez-vous, « le vol Paris-Lyon »). Seuls 18 d'entre eux
déclenchent le filet lexical de l'application, qui ne contient ni « santé », ni « syndicat », ni « politique ».
Beaucoup de positifs n'ont aucun mot-clé (« ses séances de rayons », « il respecte le repos du septième jour »).
Difficultés : 64 faciles, 63 moyens, 33 difficiles.

**Tout est fictif.** Les personnes, situations, montants et numéros sont inventés. Les seuls lieux réels sont
génériques (une commune de 800 habitants du Cantal, Singapour, Milan…) et ne désignent personne.

**Comment les labels ont été posés.** Un seul auteur a écrit et annoté le corpus : l'assistant d'IA Claude, à la
demande du responsable du projet. Aucun second annotateur ne l'a relu et aucun accord inter-annotateurs n'a été
mesuré. Les labels sont donc le jugement d'un seul annotateur, un assistant d'IA, et non d'une personne. Conventions
suivies :
- une catégorie ne s'applique que si le passage renseigne sur une personne identifiable (balise masquée, « je »,
  « vous » ou description unique) ; un énoncé général, une clause type, une statistique ou un groupe d'élèves est
  négatif ;
- le salaire d'une personne compte comme FINANCES, même dans un contrat ordinaire ;
- une détention compte comme INFRACTION, même pour un motif politique à l'étranger ;
- l'extrait est le plus court passage qui justifie la catégorie. Une évaluation des extraits devrait accepter un
  chevauchement, pas seulement l'égalité exacte.

**Limites.**
- Les passages sont courts et propres : ni texte long, ni bruit de reconnaissance de caractères, ni fautes de frappe.
- La proportion de positifs (69 %) est choisie, pas observée : la précision mesurée ici ne prédit pas celle obtenue
  sur de vrais documents.
- Plusieurs cas sont discutables et d'autres annotateurs trancheraient autrement : la PrEP comptée comme vie sexuelle,
  le conflit entre collègues compté comme évaluation, le titre sportif d'un enfant compté comme recoupement.
- Le texte a été écrit par un modèle de langage. Il peut lui ressembler plus que de vrais documents ne le font.
  Ne réglez pas les invites sur ce corpus : gardez-le pour la mesure.
- La couverture est mince (génétique 4, biométrie 3, la plupart des autres catégories 9 à 13) : un ordre de
  grandeur, pas des chiffres fins.

**Vérifier.** `python eval/check_corpus.py` contrôle le JSON, l'unicité des identifiants, les codes de la taxonomie,
l'exactitude des extraits et les bornes de longueur, puis affiche les comptes.

**Jeu de mise au point.** `mise_au_point.jsonl` (96 passages : 64 positifs dont 16 à deux catégories, 32 négatifs
dont 26 pièges) sert à régler l'invite, pour que ce corpus-ci reste réservé à la mesure. Même format, mêmes
conventions, écrit séparément par le même assistant sans accès au corpus d'évaluation. Une recherche de proximité
(4-grammes de mots partagés) a trouvé deux passages trop proches du corpus d'évaluation : ils ont été remplacés avant
tout réglage ; le plus proche restant partage 16 % de ses 4-grammes. Les exemples de l'invite ne figurent dans
aucun des deux fichiers. `python eval/check_corpus.py eval/mise_au_point.jsonl` le vérifie.

**Historique d'usage du corpus d'évaluation.** Avant que le jeu de mise au point existe, ce corpus a servi trois
fois à mesurer l'invite `risque-1.0` (un brouillon, puis deux réglages d'exécution ; voir
`benchmarks/risk-2026-11-29.md`). Une décision de forme a suivi la mesure du brouillon : les exemples sont passés du
bloc développeur à de vrais échanges, et `risque-1.1` garde cette forme. L'invite livrée, `risque-1.1`, a ensuite été
réglée sur le seul jeu de mise au point, puis mesurée une seule fois sur ce corpus, sans retouche après la mesure
(`benchmarks/risk-2026-11-29-risque-1.1.md`). Le gain y est bien plus faible que sur le jeu de mise au point (F1 par
catégorie micro 60 % → 64 %, contre 57 % → 71 %) : une part du réglage ne se transpose pas, et seule la mesure sur ce
corpus est publiée comme score.

## English

**What it is.** `corpus_risque.jsonl` holds 160 short French passages (1 to 3 sentences). Their direct identifiers
are already masked by the first level (`[PERSONNE_1]`, `[DATE_1]`…). It measures whether the local model flags the
meaning-based risks of the closed taxonomy (`src/gardien/taxonomy.py`, v1.0). Each line gives the expected categories
(`labels`), 1 or 2 exact excerpts per category (`excerpts`), a document family, a difficulty and a note.

**Content.** 110 positives (35 of them with 2 categories) and 50 negatives. Every category has at least 9 positives,
except genetics (4) and biometrics (3), rare in everyday documents; health: 17. 45 of the 50 negatives are traps
built on a misleading word. Only 18 of them trip the app's lexical safety net, which does not list words such as
"santé", "syndicat" or "politique". Many positives carry no keyword at all. Difficulty: 64 easy, 63 medium, 33 hard.

**Everything is fictitious.** People, events, amounts and numbers are invented. The few real place names are generic
and point to no one.

**How labels were set.** A single author wrote and labelled the corpus: the Claude AI assistant, at the project
owner's request. No second annotator reviewed it and no inter-annotator agreement was measured, so the labels are the
judgement of a single annotator, an AI assistant, not a person. Conventions: a category applies only to information
about an identifiable person, so generic clauses, statistics and groups are negative. A person's salary counts as
FINANCES. Any detention counts as
INFRACTION. Each excerpt is the shortest justifying span, so excerpt scoring should accept overlaps.

**Limits.** The passages are short and clean, with no long documents, OCR noise or typos. The 69% positive rate was
chosen, not observed, so precision here does not predict precision on real documents. Several labels are debatable
(PrEP as sex life, a quarrel between colleagues as assessment, a child's sports title as re-identification). The
text was written by a language model and may resemble model output more than real documents do, so do not tune
prompts on it: keep it held out. Coverage of the smallest categories only supports rough figures.

**Check.** Run `python eval/check_corpus.py`.

**Tuning set.** `mise_au_point.jsonl` (96 passages: 64 positives, 16 with two categories, and 32 negatives, 26 of
them traps) is used to tune the prompt, so that this corpus stays reserved for measuring. Same format and
conventions, written separately by the same assistant without access to the evaluation corpus. A proximity search
(shared word 4-grams) found two passages too close to the evaluation corpus: they were replaced before any tuning;
the closest remaining one shares 16% of its 4-grams. The prompt examples appear in neither file. Check it with
`python eval/check_corpus.py eval/mise_au_point.jsonl`.

**How the evaluation corpus has been used.** Before the tuning set existed, this corpus was used three times to
measure the `risque-1.0` prompt (a draft, then two run settings; see `benchmarks/risk-2026-11-29.md`). One design
decision followed the draft's measurement: the examples moved from the developer block to real turns, a form
`risque-1.1` keeps. The shipped prompt, `risque-1.1`, was then tuned on the tuning set alone and measured once on
this corpus, with no change after the measurement (`benchmarks/risk-2026-11-29-risque-1.1.md`). The gain here is much
smaller than on the tuning set (category micro F1 60% → 64%, versus 57% → 71%): part of the tuning does not carry
over, and only this corpus's measurement is published as the score.
