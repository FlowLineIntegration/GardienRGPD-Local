"""Typographie française des messages des modules de la plateforme (UX-21) / French typography of the platform
modules' messages.

Plus strict que `npm run check:typo:backend`, qui ne lit que les littéraux d'allure française (accent, guillemets) :
ici tout littéral d'une ligne (docstrings et commentaires exclus) est lu, son côté français seulement (avant « / »).
Règles : U+202F avant « : ; ! ? », et à l'intérieur de « ». Stricter than the npm checker, which only reads
French-looking literals: every one-line literal is read here (French side only, before " / ").
"""

from __future__ import annotations

import io
import tokenize
from pathlib import Path

import pytest

from gardien import mcp_server, settings
from gardien.llm import runtime

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "gardien"
PLATFORM = ("server/app.py", "server/__init__.py", "mcp_server.py", "desktop.py", "winutil.py", "config.py",
            "crypto.py", "llm/runtime.py", "llm/models.py", "llm/olala.py", "claude_connect.py", "settings.py",
            "netguard.py", "feedback.py", "events.py", "cli.py", "__main__.py")
# Points d'entrée et outils de construction : ni `npm run check:typo:backend` ni la liste ci-dessus ne les lisent.
# Entry points and build tools: neither the npm checker nor the list above reads them.
BUILD = tuple(sorted(p.relative_to(ROOT).as_posix() for p in (*(ROOT / "packaging").glob("*.py"),
                                                              *(ROOT / "tools").glob("*.py"))
                     if p.name != "gen_taxonomy_table.py"))
# Littéraux qui ne sont pas des messages : (fichier, extrait) / literals that are not messages: (file, excerpt).
NOT_MESSAGES = (
    ("tools/build_helpers.py", "« "),  # french_spaces() cherche « suivi d'un espace / french_spaces() looks for it
)
NNBSP = chr(0x202F)  # espace fine insécable / narrow no-break space
INVISIBLE = {chr(0xA0): "U+00A0", NNBSP: "U+202F", chr(0x2009): "U+2009", chr(0x200B): "U+200B",
             chr(0xFEFF): "U+FEFF"}


def _literals(path: Path) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    middle = getattr(tokenize, "FSTRING_MIDDLE", None)
    for tok in tokenize.generate_tokens(io.StringIO(path.read_text(encoding="utf-8")).readline):
        if tok.type == tokenize.STRING:
            text = tok.string.lstrip("rRbBuUfF")
            if text.startswith(('"""', "'''")):
                continue  # docstring
            out.append((tok.start[0], text[1:-1]))
        elif middle is not None and tok.type == middle:
            out.append((tok.start[0], tok.string))
    return out


def _problems(text: str) -> list[str]:
    french = text.split(" / ")[0]
    found = []
    for mark in ":;!?":
        index = french.find(" " + mark)
        while index >= 0:
            after = french[index + 2:index + 3]
            if after in ("", " ", '"', "'", "\\"):
                found.append(f"espace ordinaire avant « {mark} »")
                break
            index = french.find(" " + mark, index + 1)
    if "« " in text or " »" in text:
        found.append("guillemets sans U+202F")
    return found


@pytest.mark.parametrize("name", PLATFORM)
def test_platform_messages_use_narrow_no_break_spaces(name: str) -> None:
    path = SRC / name
    bad = [f"{name}:{line}: {', '.join(p)}: {text[:80]!r}" for line, text in _literals(path)
           if (p := _problems(text))]
    assert bad == []


@pytest.mark.parametrize("name", BUILD)
def test_entry_points_and_build_tools_use_narrow_no_break_spaces(name: str) -> None:
    """Revue (P10) : messages des points d'entrée (packaging) et des outils de construction (tools) / messages of the
    entry points and build tools."""
    allowed = [excerpt for file, excerpt in NOT_MESSAGES if file == name]
    bad = [f"{name}:{line}: {', '.join(p)}: {text[:80]!r}" for line, text in _literals(ROOT / name)
           if (p := _problems(text)) and not any(excerpt in text for excerpt in allowed)]
    assert bad == []


@pytest.mark.parametrize("name", (*(f"src/gardien/{n}" for n in PLATFORM), *BUILD))
def test_no_literal_invisible_character_in_the_sources(name: str) -> None:
    """Espaces fines et insécables écrites `chr(0x202F)`, `chr(0xA0)` (constante NNBSP), jamais en caractère invisible
    dans la source / narrow and no-break spaces are written with chr(), never as an invisible character."""
    text = (ROOT / name).read_text(encoding="utf-8")
    bad = [f"{name}:{n}: {label}" for n, line in enumerate(text.splitlines(), 1)
           for char, label in INVISIBLE.items() if char in line]
    assert bad == []


def test_double_click_message_of_the_mcp_executable() -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location("entry_mcp_typo", ROOT / "packaging" / "entry_mcp.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.DOUBLE_CLICK_MESSAGE.startswith(
        f"Ce programme est le serveur MCP de Gardien RGPD Local{NNBSP}: c’est Claude qui le lance, pas vous.\n")
    assert "GDPR Guardian Local: Claude starts it, not you." in module.DOUBLE_CLICK_MESSAGE


def test_the_scanner_catches_plain_spaces() -> None:
    assert _problems("Fichier introuvable : demandez") and _problems("« secrets » ne se coupe")
    assert _problems("attendez sa fin ; relancez") and not _problems(f"Fichier introuvable{NNBSP}: demandez")
    assert not _problems("French side ok / English side : not checked")


def test_user_visible_messages_read_as_specified() -> None:
    fr, en = runtime.ERRORS["out_of_memory"]
    assert fr == f"Mémoire insuffisante pour le modèle{NNBSP}: activez l’économie de mémoire (Réglages › IA locale)."
    assert en == "Not enough memory for the model: turn on memory saving (Settings › Local AI)."
    err = settings.describe_error(settings.SettingsError(
        f"catégorie inconnue, choisissez parmi{NNBSP}: a, b / unknown category, choose among: a, b"))
    assert err["fr"].endswith(f"parmi{NNBSP}: a, b") and err["en"] == "unknown category, choose among: a, b"
    with pytest.raises(ValueError) as info:
        settings.Settings.model_validate({"disable": ["inconnue"]})
    body = settings.describe_error(info.value)
    assert "choisissez parmi" in body["fr"] and "choisissez" not in body["en"] and "personnes" in body["en"]
    with pytest.raises(ValueError) as info:
        settings.Settings.model_validate({"retention_days": 400})
    assert settings.describe_error(info.value)["fr"] == f"retention_days{NNBSP}: valeur invalide"
    assert mcp_server.INSTRUCTIONS.count(f"FR{NNBSP}:") == 1
