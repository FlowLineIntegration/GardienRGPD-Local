"""Table de la taxonomie dans docs/GOUVERNANCE.md, tirée de `src/gardien/taxonomy.py` / taxonomy table, from the code.

La documentation publique ne peut pas diverger du code : la table est générée, et `--check` (CI) échoue si elle est
périmée. The public documentation cannot drift from the code: the table is generated and `--check` (CI) fails when it
is stale.

Usage : .venv\\Scripts\\python.exe tools\\gen_taxonomy_table.py [--write | --check]
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from doc_blocks import mode_from_args, sync  # noqa: E402

from gardien import taxonomy  # noqa: E402

DOC = ROOT / "docs" / "GOUVERNANCE.md"
BLOCK = "taxonomie"


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").strip()


def render() -> str:
    """Table Markdown de la taxonomie / Markdown table of the taxonomy."""
    head = (
        f"Taxonomie version {taxonomy.TAXONOMY_VERSION}, {len(taxonomy.CATEGORIES)} catégories, ordre du code. "
        f"Taxonomy version {taxonomy.TAXONOMY_VERSION}, {len(taxonomy.CATEGORIES)} categories, in code order.\n\n"
        "| Code | Catégorie | Category | Référence / reference | Niveau / level | Définition (donnée au modèle) | "
        "Definition | Indices lexicaux / lexical cues |\n"
        "|---|---|---|---|---|---|---|---:|\n"
    )
    rows = []
    for c in taxonomy.CATEGORIES:
        level = taxonomy.LEVEL_LABELS[c.level.code]
        cues = str(len(c.cues))
        if c.code == "MINEUR":
            cues += " + âge / age"
        rows.append(
            f"| `{c.code}` | {_cell(c.label_fr)} | {_cell(c.label_en)} | {_cell(c.legal)} | "
            f"{level['fr']} / {level['en']} | {_cell(c.hint_fr)} | {_cell(c.hint_en)} | {cues} |"
        )
    return head + "\n".join(rows) + "\n"


def main(argv: list[str] | None = None) -> int:
    return sync(DOC, {BLOCK: render()}, mode=mode_from_args(sys.argv[1:] if argv is None else argv))


if __name__ == "__main__":
    sys.exit(main())
