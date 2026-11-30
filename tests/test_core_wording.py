"""W2 : aucun texte du serveur montré à l'utilisateur (ou à Claude) ne dit le résultat anonymisé, anonyme, sûr ou
sécurisé ; il est pseudonymisé (identifiants masqués). Contrat C15 : l'avertissement des tableurs.

W2: no backend text shown to the user (or to Claude) calls the output anonymised, anonymous, safe or secure; it is
pseudonymised (identifiers masked). C15: the spreadsheet warning.

Chaque constante de texte de src/gardien/**/*.py (sauf web/, l'interface construite) et de packaging/*.py (entrées
des exécutables) est lue dans l'arbre syntaxique, normalisée en NFC (un accent décomposé ne passe pas). Sont écartés :
les docstrings (sauf celle d'un outil MCP `@server.tool`, qui est sa description pour Claude), les arguments des appels
de journalisation (log.*, logger.*, logging.*) et les codes de l'API listés dans API_CODES. Les négations explicites
et les textes envoyés au seul modèle local sont listés dans ALLOWED, avec leur raison.
Every string constant of src/gardien/**/*.py (web/, the built interface, aside) and packaging/*.py is read from the
syntax tree, NFC-normalised. Docstrings (except an MCP tool's, which is its description for Claude), the arguments of
logging calls and the API codes of API_CODES are skipped. Explicit negations and texts sent to the local model only
are listed in ALLOWED, with their reason.
"""

from __future__ import annotations

import ast
import re
import unicodedata
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple

from gardien import engine

NNBSP = chr(0x202F)  # espace fine insécable / narrow no-break space
ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "gardien"
PACKAGING = ROOT / "packaging"

# Mots W2 (insensible à la casse ; texte normalisé en NFC) / W2 words (case-insensitive; NFC text). Formes du verbe,
# du nom et de l'adjectif, orthographes britannique et américaine. Un identifiant (get_anonymized, anonymize_file,
# thread_safe, secure_delete, unsafe-inline, -safe2.gguf) n'est pas un mot : `[^\W_]` s'arrête au « _ » et `\b`
# exige une frontière. « sûr » au sens de « certain » : seuls « bien sûr » et « sûr que / qu’ » sont écartés
# (« sûr qui », « sûr quand » sont visés). Verb, noun and adjective forms, British and US spellings; an identifier
# is no word; "sûr" meaning "certain": only « bien sûr » and « sûr que / qu’ » are spared.
W2_WORDS = re.compile(
    r"\banonymi[sz][^\W_]*\b"  # anonymise(r), anonymize(d), anonymisé(e)(s), anonymisation, anonymization…
    r"|\banonym(?:at|ity|ities|ous|ously|e|es|ement)\b"  # anonymat, anonymity, anonymous, anonyme(s)…
    r"|(?<!bien )\bsûr(?:e|s|es)?\b(?!\s+qu(?:e\b|['’]))"  # sûr, sûre, sûrs, sûres au sens de « safe »
    r"|\bsaf(?:e|er|est|ely)\b"  # safe, safer, safest, safely
    r"|\bs[ée]curis[^\W_]*"  # sécurisé, sécurisée, sécuriser, sécurisation…
    r"|\bsecur(?:e|ed|ely)\b"  # l'anglais de « sécurisé » / the English of "sécurisé"
    r"|\ben toute s[ée]curit[ée]\b|\bsans risques?\b|\brisk[- ]free\b",  # la même promesse / the same claim
    re.IGNORECASE)

LOG_NAMES = frozenset({"log", "logger", "logging"})

# Codes de l'API, jamais montrés tels quels (l'interface les traduit) : une constante qui vaut exactement l'un d'eux
# est écartée ; le même mot dans une phrase reste visé. API codes, never shown as such: a constant that is exactly
# one of them is skipped; the same word in a sentence is still caught.
API_CODES: dict[str, str] = {
    "anonymizing": "statut d'un document (SPEC §6) / document status",
    "anonymize": "action du registre et clé de durée (cli) / journal action and timing key",
}

# (fichier sous src/gardien, ou packaging/<nom>, texte exact qui contient le mot, raison) / (file under src/gardien,
# or packaging/<name>, exact text holding the word, reason).
ALLOWED: tuple[tuple[str, str, str], ...] = (
    # Négations explicites / explicit negations.
    ("report.py", "pseudonymisation, pas une anonymisation", "négation explicite (rapport, français)"),
    ("report.py", "pseudonymisation, not anonymisation", "explicit negation (report, English)"),
    ("mcp_server.py", "pseudonymisation, not anonymisation", "explicit negation (MCP instructions for Claude)"),
    ("mcp_server.py", "Pseudonymised, not anonymised", "explicit negation (note on the pages sent to Claude)"),
    # Liste des codes de statut de l'API (API_CODES) dans la description d'un champ pour Claude.
    ("mcp_server.py", "converting | anonymizing | ready",
     "codes de statut de l'API, des valeurs et non une promesse / API status codes, values and not a claim"),
    # Textes envoyés au seul modèle local, jamais montrés, qui ne qualifient pas le résultat.
    # Texts sent to the local model only, never shown, which say nothing about the output.
    ("risk.py", "dans un passage déjà anonymisé",
     "consigne du modèle local, jamais montrée, figée et mesurée (risk.py ne change pas) / local model prompt, "
     "never shown, frozen and measured"),
    ("llm/olala.py", "Follow user instructions whenever safe and possible.",
     "bloc système du gabarit du modèle, copie exacte envoyée au seul modèle / the model template's system block, "
     "exact copy sent to the model only"),
)


class Hit(NamedTuple):
    file: str
    line: int
    word: str
    start: int
    end: int
    text: str

    def __str__(self) -> str:
        excerpt = self.text[max(0, self.start - 50):self.end + 50]
        return f"{self.file}:{self.line} « {self.word} » dans / in {excerpt!r}"


def _chain_names(node: ast.AST) -> Iterator[str]:
    """Noms le long d'une chaîne `a.b(...).c` / names along an `a.b(...).c` chain."""
    while True:
        if isinstance(node, ast.Attribute):
            yield node.attr
            node = node.value
        elif isinstance(node, ast.Call):
            node = node.func
        elif isinstance(node, ast.Subscript):
            node = node.value
        else:
            if isinstance(node, ast.Name):
                yield node.id
            return


def _is_logging_call(node: ast.AST) -> bool:
    """`log.info(...)`, `logger.warning(...)`, `logging.getLogger(x).info(...)`, `self.log.error(...)`."""
    return (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and any(name in LOG_NAMES for name in _chain_names(node.func.value)))


def _is_mcp_tool(node: ast.AST) -> bool:
    """Fonction décorée par `@<serveur>.tool(...)` : sa docstring est sa description pour Claude."""
    if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
        return False
    for decorator in node.decorator_list:
        target = decorator.func if isinstance(decorator, ast.Call) else decorator
        if isinstance(target, ast.Attribute) and target.attr == "tool":
            return True
    return False


def w2_hits(file: str, source: str) -> list[Hit]:
    """Mots W2 des constantes de texte d'un module (NFC), docstrings, journalisation et codes de l'API à part / W2
    words of a module's string constants (NFC), docstrings, logging and API codes aside."""
    tree = ast.parse(source, filename=file)
    skipped: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef) and node.body:
            first = node.body[0]
            if (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
                    and isinstance(first.value.value, str) and not _is_mcp_tool(node)):
                skipped.add(id(first.value))
        if _is_logging_call(node):
            assert isinstance(node, ast.Call)
            for arg in [*node.args, *(k.value for k in node.keywords)]:
                skipped.update(id(sub) for sub in ast.walk(arg))
    hits: list[Hit] = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skipped
                and node.value not in API_CODES):
            text = unicodedata.normalize("NFC", node.value)  # accent décomposé / decomposed accent
            hits += [Hit(file, node.lineno, m.group(0), m.start(), m.end(), text) for m in W2_WORDS.finditer(text)]
    return sorted(hits, key=lambda h: (h.file, h.line, h.start))


def allowed_reason(hit: Hit) -> str | None:
    """Raison de l'entrée d'ALLOWED dont le texte exact couvre ce mot, ou None / reason of the covering entry."""
    for file, text, reason in ALLOWED:
        if file != hit.file:
            continue
        at = hit.text.find(text)
        while at >= 0:
            if at <= hit.start and hit.end <= at + len(text):
                return reason
            at = hit.text.find(text, at + 1)
    return None


def _sources() -> Iterator[tuple[str, str]]:
    """Modules du paquet (nom relatif à src/gardien, web/ à part), puis packaging/*.py (nom « packaging/<nom> ») /
    package modules (name relative to src/gardien, web/ aside), then packaging/*.py."""
    for path in sorted(SRC.rglob("*.py")):
        file = path.relative_to(SRC).as_posix()
        if file.split("/", 1)[0] != "web":
            yield file, path.read_text(encoding="utf-8")
    for path in sorted(PACKAGING.glob("*.py")):
        yield f"packaging/{path.name}", path.read_text(encoding="utf-8")


def unexplained_hits() -> list[Hit]:
    return [h for file, source in _sources() for h in w2_hits(file, source) if allowed_reason(h) is None]


# --- Le dépôt / the tree -----------------------------------------------------------------------------------------

def test_backend_texts_never_call_the_output_anonymous_or_safe() -> None:
    files = {file for file, _ in _sources()}
    assert {"engine.py", "pipeline.py", "report.py", "mcp_server.py", "server/app.py", "llm/models.py",
            "cli.py"} <= files  # la recherche voit bien le serveur / the scan does see the backend
    assert {"packaging/entry_gui.py", "packaging/entry_mcp.py"} <= files  # C23 : les entrées des exécutables
    assert not any(f.startswith("web/") for f in files)
    hits = unexplained_hits()
    assert not hits, "W2 (pseudonymisé, jamais anonymisé ni sûr) :\n" + "\n".join(map(str, hits))


def test_every_allowed_text_is_still_used_and_explained() -> None:
    used = {(h.file, text) for file, source in _sources() for h in w2_hits(file, source)
            for f, text, _reason in ALLOWED if f == h.file and text in h.text}
    for file, text, reason in ALLOWED:
        assert (file, text) in used, f"entrée inutile d'ALLOWED / unused entry: {file} {text!r}"
        assert reason.strip(), (file, text)


def test_every_api_code_is_still_a_constant_of_the_backend() -> None:
    # API_CODES reste minimal : chaque code est encore une constante exacte du paquet / each code is still used.
    constants = {node.value for _file, source in _sources() for node in ast.walk(ast.parse(source))
                 if isinstance(node, ast.Constant) and isinstance(node.value, str)}
    for code, reason in API_CODES.items():
        assert code in constants and reason.strip(), code
        assert W2_WORDS.fullmatch(code), code  # sinon l'entrée ne sert à rien / otherwise the entry is useless


def test_spreadsheet_warning_says_identifiers_masked_c15() -> None:
    expected = (f"Tableur{NNBSP}: identifiants masqués cellule par cellule{NNBSP}; la vue «{NNBSP}Original{NNBSP}» "
                f"n{chr(0x2019)}existe pas pour ce format / Spreadsheet: identifiers masked cell by cell; the "
                "\"Original\" view does not exist for this format")
    assert expected == engine.TABULAR_WARNING
    assert not W2_WORDS.search(engine.TABULAR_WARNING)


# --- Contrôle négatif : l'ancien avertissement serait refusé / negative control: the old warning is refused ----------

OLD_TABULAR_WARNING = (
    "TABULAR_WARNING = (\n"
    "    f\"Tableur{NNBSP}: anonymisé cellule par cellule par le moteur{NNBSP}; la vue «{NNBSP}Original{NNBSP}» "
    "n’existe \"\n"
    "    \"pas pour ce format / Spreadsheet: anonymised cell by cell by the engine; the \\\"Original\\\" view does "
    "not exist \"\n"
    "    \"for this format\")\n")


def test_the_scan_refuses_the_old_spreadsheet_warning() -> None:
    source = (SRC / "engine.py").read_text(encoding="utf-8") + "\n" + OLD_TABULAR_WARNING
    refused = [h for h in w2_hits("engine.py", source) if allowed_reason(h) is None]
    assert sorted(h.word for h in refused) == ["anonymised", "anonymisé"], [str(h) for h in refused]


# --- La recherche elle-même / the scan itself --------------------------------------------------------------------

def _words(source: str, file: str = "x.py") -> list[str]:
    return [h.word for h in w2_hits(file, source)]


def test_scan_skips_docstrings_and_logging_but_not_messages() -> None:
    source = (
        '"""Module : messages sûrs / safe messages."""\n'
        "import logging\n"
        "log = logging.getLogger('x')\n"
        "class E:\n"
        "    '''Erreur sûre / safe error.'''\n"
        "def f():\n"
        "    '''Texte anonymisé / anonymised text.'''\n"
        "    log.warning('titre non anonymisé / title not anonymised: %s', 1)\n"
        "    logging.getLogger('x').info(f'anonymous {1}')\n"
        "    self.log.error('safe')\n"
        "    return 'Document anonymisé'\n"
        "MSG = f'Texte{1} sécurisé et safe'\n"
        "TOOL = 'get_anonymized'\n")
    assert _words(source) == ["anonymisé", "sécurisé", "safe"]


def test_scan_reads_mcp_tool_descriptions() -> None:
    source = (
        "def build(server):\n"
        "    @server.tool(annotations=None)\n"
        "    def anonymize_text(text):\n"
        "        '''Returns an anonymous text.'''\n"
        "    def helper():\n"
        "        '''Not a tool: anonymous here is fine.'''\n")
    assert _words(source) == ["anonymous"]


def test_scan_words_and_their_false_friends() -> None:
    flagged = ("anonymisé", "Anonymisées", "anonymised", "anonymized", "une anonymisation", "anonymous", "anonymes",
               "un résultat sûr", "Sûre", "safe", "sécurisée", "secured")
    for text in flagged:
        assert W2_WORDS.search(text), text
    kept = ("bien sûr", "sûr que", "sur cet ordinateur", "sûreté", "unsafe-inline", "thread_safe", "-safe2.gguf",
            "get_anonymized", "anonymize_file", "pseudonymisé", "Social security number", "secure_delete")
    for text in kept:
        assert not W2_WORDS.search(text), text


# C23 : formes du verbe et du nom, orthographes américaines, « sûr qui / quand ». Chaque phrase est une constante
# d'un module d'essai : la recherche du module entier doit trouver ce mot, et lui seul. Each sentence is a constant
# of a sample module: the whole-module scan must find exactly this word.
C23_CAUGHT: tuple[tuple[str, str], ...] = (
    ("Gardien anonymise vos documents.", "anonymise"),
    ("Anonymiser un document en un clic", "Anonymiser"),
    ("Anonymisez vos fichiers avant de les partager.", "Anonymisez"),
    ("Anonymize your documents before sharing.", "Anonymize"),
    ("Your text is anonymized.", "anonymized"),
    ("Automatic anonymization of your files", "anonymization"),
    ("Anonymat garanti pour vos documents.", "Anonymat"),
    ("Full anonymity for your files.", "anonymity"),
    ("Files shared anonymously", "anonymously"),
    ("Share it safely with Claude.", "safely"),
    ("A safer copy of your document.", "safer"),
    ("The safest way to share", "safest"),
    ("A safe-to-share copy", "safe"),
    ("Un document sûr qui peut être partagé", "sûr"),
    ("Un résultat sûr quand il est exporté", "sûr"),
    ("Une copie sûre quoi qu’il arrive", "sûre"),
    ("Votre texte est sûr.", "sûr"),
    ("Partagez en toute sécurité.", "en toute sécurité"),
    ("Une version sans risque à partager", "sans risque"),
    ("Risk-free version", "Risk-free"),
    ("A securely shared copy", "securely"),
    ("Texte sécurisé", "sécurisé"),
)

# Ni un usage au sens de « certain », ni un identifiant, ni un mot voisin / neither "certain", nor an identifier.
C23_KEPT: tuple[str, ...] = (
    "bien sûr", "Bien sûr, vous restez responsable.", "Je suis sûr que le fichier est là.", "Elle est sûre qu’il part.",
    "sûr qu'il part", "sûrs que oui", "sur cet ordinateur", "sûreté", "get_anonymized", "anonymize_file",
    "anonymize_document", "anonymize_title", "thread_safe", "unsafe-inline", "style-src 'unsafe-inline'",
    "-safe2.gguf", "secure_delete", "Social security number", "Numéro de sécurité sociale", "pseudonymisé",
    "pseudonymised", "anonymizing", "anonymize", "insurance", "safety net",
)


def _module(*texts: str) -> str:
    return "".join(f"MSG_{i} = {text!r}\n" for i, text in enumerate(texts))


def test_scan_catches_every_c23_word_form() -> None:
    for text, word in C23_CAUGHT:
        assert _words(_module(text)) == [word], (text, _words(_module(text)))
    assert _words(_module(*(t for t, _w in C23_CAUGHT))) == [w for _t, w in C23_CAUGHT]


def test_scan_spares_certain_identifiers_and_neighbours() -> None:
    for text in C23_KEPT:
        assert _words(_module(text)) == [], text


def test_api_codes_are_skipped_only_as_whole_constants() -> None:
    assert _words(_module("anonymizing", "anonymize")) == []
    assert _words(_module("Status: anonymizing", "anonymize it now")) == ["anonymizing", "anonymize"]
    assert _words("STATUS = f'{1} anonymizing'\n") == ["anonymizing"]


def test_scan_normalises_decomposed_accents() -> None:
    acute, circumflex = chr(0x301), chr(0x302)
    decomposed = (f"Texte anonymise{acute}.", f"Votre texte est su{circumflex}r.", f"Texte se{acute}curise{acute}")
    assert all(unicodedata.normalize("NFC", t) != t for t in decomposed)
    assert _words(_module(*decomposed)) == ["anonymisé", "sûr", "sécurisé"]
    assert _words(_module(f"bien su{circumflex}r", f"su{circumflex}r que oui")) == []


def test_scan_reads_packaging_entry_points() -> None:
    sources = dict(_sources())
    for name in ("packaging/entry_gui.py", "packaging/entry_mcp.py"):
        assert sources[name] == (ROOT / name).read_text(encoding="utf-8")
    sample = sources["packaging/entry_mcp.py"] + "\nMSG = 'Une copie anonymisée et sûre'\n"
    assert _words(sample, "packaging/entry_mcp.py") == ["anonymisée", "sûre"]


def test_an_allowed_negation_covers_only_its_own_words() -> None:
    source = "NOTE = 'Pseudonymised, not anonymised: still personal data. Anonymised elsewhere.'\n"
    hits = w2_hits("mcp_server.py", source)
    assert [(h.word, allowed_reason(h) is not None) for h in hits] == [("anonymised", True), ("Anonymised", False)]
    assert all(allowed_reason(h) is None for h in w2_hits("engine.py", source))  # autre fichier / another file
