"""Migration unique du corpus : GENETIQUE_BIOMETRIE scindé en GENETIQUE et BIOMETRIE (balises de l'upstream).
One-off corpus migration: GENETIQUE_BIOMETRIE split into GENETIQUE and BIOMETRIE (upstream tags)."""

import json
import pathlib

MAPPING = {"c012": "BIOMETRIE", "c039": "GENETIQUE", "c062": "GENETIQUE", "c084": "GENETIQUE",
           "c106": "BIOMETRIE", "c126": "BIOMETRIE", "c149": "GENETIQUE"}
path = pathlib.Path(__file__).with_name("corpus_risque.jsonl")
out = []
for line in path.read_text(encoding="utf-8").splitlines():
    if not line.strip():
        continue
    item = json.loads(line)
    if "GENETIQUE_BIOMETRIE" in item["labels"]:
        new = MAPPING[item["id"]]
        item["labels"] = [new if lab == "GENETIQUE_BIOMETRIE" else lab for lab in item["labels"]]
        item["excerpts"] = {(new if k == "GENETIQUE_BIOMETRIE" else k): v for k, v in item["excerpts"].items()}
    out.append(json.dumps(item, ensure_ascii=False))
path.write_text("\n".join(out) + "\n", encoding="utf-8")
print("ok", len(out))
