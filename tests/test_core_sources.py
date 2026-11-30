"""C24 : aucun caractère invisible écrit tel quel dans un source Python / no literal invisible character in Python.

Une espace insécable (U+00A0), fine insécable (U+202F), de chiffre (U+2007), fine (U+2009), une espace sans chasse
(U+200B) ou une marque d'ordre des octets (U+FEFF) ne se voit pas dans un éditeur : écrite telle quelle, elle se
confond avec une espace ordinaire et se perd ou se double à la première retouche. Le code les nomme (NNBSP =
chr(0x202F), NBSP = chr(0xA0)) et les place par des f-strings. Sont lus tous les .py de src/gardien, tests, tools et
packaging ; le frontend et l'interface construite (src/gardien/web) sont à part. Aucune exception.
These characters are invisible in an editor: written literally, they pass for an ordinary space and get lost or
doubled at the first edit. The code names them and places them with f-strings. Every .py file of src/gardien, tests,
tools and packaging is read; the frontend and the built interface are aside. No allowlist.
"""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]
DIRS = ("src/gardien", "tests", "tools", "packaging")
WEB = ROOT / "src" / "gardien" / "web"
INVISIBLE: dict[int, str] = {
    0x00A0: "espace insécable / no-break space",
    0x202F: "espace fine insécable / narrow no-break space",
    0x2007: "espace de chiffre / figure space",
    0x2009: "espace fine / thin space",
    0x200B: "espace sans chasse / zero width space",
    0xFEFF: "marque d'ordre des octets / byte order mark",
}


class Found(NamedTuple):
    file: str
    line: int
    column: int
    code: int

    def __str__(self) -> str:
        return f"{self.file}:{self.line}:{self.column} U+{self.code:04X} ({INVISIBLE[self.code]})"


def invisible_characters(file: str, text: str) -> list[Found]:
    """Caractères invisibles d'un texte, avec ligne et colonne (1…n) / invisible characters, with line and column."""
    return [Found(file, n, col, ord(ch)) for n, line in enumerate(text.split("\n"), 1)
            for col, ch in enumerate(line, 1) if ord(ch) in INVISIBLE]


def python_sources() -> list[Path]:
    out: list[Path] = []
    for name in DIRS:
        out += [p for p in sorted((ROOT / name).rglob("*.py")) if not p.is_relative_to(WEB)]
    return out


def test_no_literal_invisible_character_in_any_python_source_c24() -> None:
    files = python_sources()
    names = {p.relative_to(ROOT).as_posix() for p in files}
    # La recherche voit bien chaque dossier / the scan does see each folder.
    assert {"src/gardien/engine.py", "src/gardien/server/app.py", "tests/test_core_sources.py",
            "tools/gen_taxonomy_table.py", "packaging/entry_mcp.py"} <= names
    assert not any(n.startswith(("frontend/", "src/gardien/web/")) for n in names)
    found = [f for p in files for f in invisible_characters(p.relative_to(ROOT).as_posix(),
                                                            p.read_text(encoding="utf-8"))]
    assert not found, ("caractère invisible écrit tel quel (le nommer : NNBSP = chr(0x202F), NBSP = chr(0xA0)) / "
                       "literal invisible character:\n" + "\n".join(map(str, found)))


def test_the_scan_finds_each_invisible_character_and_where() -> None:
    # Contrôle négatif : chaque caractère, construit par chr(), est trouvé à sa place ; le texte nommé ne l'est pas.
    # Negative control: each character, built with chr(), is found in place; the named form is not.
    for code in INVISIBLE:
        sample = f"A = 1\nMSG = 'Texte{chr(code)}: oui'\n"
        assert invisible_characters("x.py", sample) == [Found("x.py", 2, 13, code)], hex(code)
    bom = chr(0xFEFF) + "A = 1\n"  # une marque en tête de fichier compte aussi / a leading BOM counts too
    assert invisible_characters("x.py", bom) == [Found("x.py", 1, 1, 0xFEFF)]
    named = "NNBSP = chr(0x202F)\nMSG = f'Texte{NNBSP}: oui'  # espace fine\n"
    assert invisible_characters("x.py", named) == []
    assert invisible_characters("x.py", "A = '\\u202f\\xa0'\n") == []  # un échappement écrit se voit / visible escape
