"""Vérifie le corpus d'évaluation ou le jeu de mise au point / checks the evaluation corpus or the tuning set.

Usage : python eval/check_corpus.py [chemin/vers/corpus.jsonl]
Un fichier nommé `mise_au_point.jsonl` suit les règles du jeu de mise au point (identifiants m001…, 96 passages).
A file named `mise_au_point.jsonl` follows the tuning-set rules (ids m001…, 96 passages).
Code de sortie 0 si tout est valide, 1 sinon / exit code 0 when valid, 1 otherwise.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))

from gardien.taxonomy import CODES, find_cues  # noqa: E402

FAMILIES = {"rh", "sante", "banque", "juridique", "ecole", "social", "courriel", "compte_rendu", "contrat",
            "facture", "presse", "autre"}
DIFFICULTIES = ("facile", "moyen", "difficile")
KEYS = {"id", "text", "labels", "excerpts", "family", "difficulty", "note"}
MIN_LEN, MAX_LEN = 40, 900
MAX_SENTENCES = 6
# GENETIQUE et BIOMETRIE : catégories rares, scindées après coup (balises de l'upstream) ; couverture plus faible.
# GENETIQUE and BIOMETRIE: rare categories, split afterwards (upstream tags); lower coverage.
MIN_POSITIVES = {code: 8 for code in CODES} | {"RECOUPEMENT": 6, "GENETIQUE": 3, "BIOMETRIE": 3}
MIN_NEGATIVES = 45
EXPECTED_TOTAL = 160
ID_RE = re.compile(r"^c\d{3}$")
TAG_RE = re.compile(r"\[[A-Z_]+(?:_\d+)?\??\]")
ALLOWED_TAG_RE = re.compile(r"^\[(?:PERSONNE|EMAIL|TEL|ADRESSE|IBAN|NIR|DATE)_\d+\]$")
SENTENCE_END_RE = re.compile(r"[.!?](?=\s|$)")

# Jeu de mise au point de l'invite (eval/mise_au_point.jsonl), distinct du corpus d'évaluation.
# Prompt tuning set, separate from the evaluation corpus.
TUNING = {
    "families": FAMILIES | {"medical", "commercial", "technique", "administratif", "associatif"},
    "min_positives": dict.fromkeys(CODES, 4),
    "min_negatives": 30,
    "expected_total": 96,
    "id_re": re.compile(r"^m\d{3}$"),
    "allowed_tag_re": re.compile(r"^\[(?:PERSONNE|EMAIL|TEL|ADRESSE|IBAN|NIR|DATE|LIEU)_\d+\]$"),
}


def check(path: Path) -> int:
    global FAMILIES, MIN_POSITIVES, MIN_NEGATIVES, EXPECTED_TOTAL, ID_RE, ALLOWED_TAG_RE
    if path.name == "mise_au_point.jsonl":
        FAMILIES, MIN_POSITIVES, MIN_NEGATIVES = TUNING["families"], TUNING["min_positives"], TUNING["min_negatives"]
        EXPECTED_TOTAL, ID_RE, ALLOWED_TAG_RE = TUNING["expected_total"], TUNING["id_re"], TUNING["allowed_tag_re"]
    errors: list[str] = []
    rows: list[dict] = []
    seen: set[str] = set()

    with path.open(encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    for n, line in enumerate(lines, 1):
        if not line.strip():
            errors.append(f"ligne {n} : ligne vide")
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            errors.append(f"ligne {n} : JSON invalide ({exc})")
            continue
        if not isinstance(row, dict):
            errors.append(f"ligne {n} : objet JSON attendu")
            continue
        rid = row.get("id", f"<ligne {n}>")
        where = f"ligne {n} ({rid})"
        if set(row) != KEYS:
            errors.append(f"{where} : clés {sorted(row)} au lieu de {sorted(KEYS)}")
            continue
        if not isinstance(rid, str) or not ID_RE.match(rid):
            errors.append(f"{where} : id mal formé")
        if rid in seen:
            errors.append(f"{where} : id en double")
        seen.add(rid)

        text, labels, excerpts = row["text"], row["labels"], row["excerpts"]
        if not isinstance(text, str):
            errors.append(f"{where} : text doit être une chaîne")
            continue
        if not MIN_LEN <= len(text) <= MAX_LEN:
            errors.append(f"{where} : longueur {len(text)} hors bornes [{MIN_LEN}, {MAX_LEN}]")
        sentences = len(SENTENCE_END_RE.findall(text)) or 1
        if sentences > MAX_SENTENCES:
            errors.append(f"{where} : {sentences} phrases (max {MAX_SENTENCES})")
        for tag in TAG_RE.findall(text):
            if not ALLOWED_TAG_RE.match(tag):
                errors.append(f"{where} : balise de masquage inconnue {tag}")

        if not isinstance(labels, list) or len(labels) != len(set(labels)):
            errors.append(f"{where} : labels doit être une liste sans doublon")
            labels = []
        for code in labels:
            if code not in CODES:
                errors.append(f"{where} : label hors taxonomie {code!r}")
        if not isinstance(excerpts, dict):
            errors.append(f"{where} : excerpts doit être un objet")
            excerpts = {}
        if set(excerpts) != set(labels):
            errors.append(f"{where} : clés d'excerpts {sorted(excerpts)} != labels {sorted(labels)}")
        for code, spans in excerpts.items():
            if not isinstance(spans, list) or not 1 <= len(spans) <= 2:
                errors.append(f"{where} : {code} doit avoir 1 ou 2 extraits")
                continue
            for span in spans:
                if not isinstance(span, str) or not span.strip():
                    errors.append(f"{where} : extrait vide pour {code}")
                elif span not in text:
                    errors.append(f"{where} : extrait {span!r} ({code}) absent du texte")

        if row["family"] not in FAMILIES:
            errors.append(f"{where} : famille inconnue {row['family']!r}")
        if row["difficulty"] not in DIFFICULTIES:
            errors.append(f"{where} : difficulté inconnue {row['difficulty']!r}")
        if not isinstance(row["note"], str) or not row["note"].strip():
            errors.append(f"{where} : note vide")
        rows.append(row)

    # --- Comptes / counts ---------------------------------------------------------------------------------------
    per_label = Counter(code for r in rows for code in r["labels"])
    negatives = [r for r in rows if not r["labels"]]
    multi = [r for r in rows if len(r["labels"]) >= 2]
    difficulty = Counter(r["difficulty"] for r in rows)
    family = Counter(r["family"] for r in rows)
    # Négatifs que le filet lexical signale (négatifs difficiles) / negatives the lexical net flags (hard negatives).
    cue_negatives = [r for r in negatives if find_cues(r["text"])]
    # Positifs dont un label n'a aucun indice lexical (positifs subtils) / positives with a label no cue backs.
    subtle = [r for r in rows if r["labels"] and any(code not in {c.code for c in find_cues(r["text"])}
                                                     for code in r["labels"])]

    if len(rows) != EXPECTED_TOTAL:
        errors.append(f"total : {len(rows)} passages au lieu de {EXPECTED_TOTAL}")
    if len(negatives) < MIN_NEGATIVES:
        errors.append(f"négatifs : {len(negatives)} < {MIN_NEGATIVES}")
    for code, minimum in MIN_POSITIVES.items():
        if per_label[code] < minimum:
            errors.append(f"couverture : {code} a {per_label[code]} positifs (< {minimum})")

    total = len(rows) or 1
    print(f"Corpus : {path}")
    print(f"Passages : {len(rows)}  |  positifs : {len(rows) - len(negatives)}  |  négatifs : {len(negatives)}"
          f"  |  multi-labels (2-3) : {len(multi)}")
    print("Positifs par catégorie / positives per category :")
    for code in CODES:
        print(f"  {code:<20} {per_label[code]:>3}")
    print("Difficulté / difficulty :")
    for d in DIFFICULTIES:
        print(f"  {d:<10} {difficulty[d]:>3}  ({100 * difficulty[d] / total:.0f} %)")
    print("Familles / families :")
    for name, count in sorted(family.items(), key=lambda kv: (-kv[1], kv[0])):
        print(f"  {name:<13} {count:>3}")
    print(f"Négatifs signalés par le filet lexical (négatifs difficiles) : {len(cue_negatives)} / {len(negatives)}")
    positives = len(rows) - len(negatives)
    print(f"Positifs avec au moins un label sans indice lexical (subtils) : {len(subtle)} / {positives}")

    if errors:
        print(f"\n{len(errors)} erreur(s) :")
        for e in errors:
            print(f"  - {e}")
        return 1
    print("\nOK : corpus valide.")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "corpus_risque.jsonl"
    sys.exit(check(target))
