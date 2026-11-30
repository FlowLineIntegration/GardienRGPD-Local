"""Chaîne de traitement des documents / document processing pipeline.

import → conversion (bac à sable du moteur) → masquage des identifiants (premier niveau) → passages (+ indices
lexicaux) → « ready » → analyse du sens par le modèle local (second niveau, file d'attente FIFO, un document à la
fois) → « analyzed » ; puis décisions de l'utilisateur et version finale recalculée (masking.build_final), exports.
import → conversion (engine sandbox) → identifier masking (first level) → passages (+ lexical cues) → "ready" → meaning
analysis by the local model (second level, FIFO queue, one document at a time) → "analyzed"; then the user's
decisions and the recomputed final version, exports.

États / status machine : converting → anonymizing → ready → (queued → analyzing → analyzed) | error.
Une analyse qui échoue ne met jamais le document en erreur : la version protégée reste utilisable.
A failed analysis never puts the document in error: the protected version stays usable.

Issue d'une analyse (`analysis.state`) : none, queued, running, done (chaque passage a un résultat valide du modèle),
partial (analyse arrêtée, interrompue ou en partie en échec : au moins un passage sans résultat valide), error (aucun
résultat valide), unavailable (IA locale absente). Un passage en échec n'est jamais « aucun risque » : il ne garde que
ses indices lexicaux. Le niveau du document n'est jamais « aucun » tant qu'un passage n'a pas été lu par le modèle.
Une analyse sans précision de passages reprend là où il en manque ; `all_sections=True` relit tout. Un résultat valide
n'est jamais remplacé par un échec.
Analysis outcome: done (every passage has a valid model result), partial (stopped, interrupted or partly failed),
error (no valid result), unavailable. A failed passage is never "no risk": it keeps its lexical cues only. The
document level is never "aucun" while a passage is unread by the model. A plain request resumes where passages are
missing; `all_sections=True` re-reads everything. A valid result is never replaced by a failure.

Décisions stables : une décision fige ce qu'elle masque quand elle est prise (extraits vérifiés et positions pour
« mask_excerpts », balise pour « mask_section »). Une décision « mask_excerpts » ne fait que grandir (contrat C2b) :
quand un résultat d'analyse arrive pour son passage, chaque extrait vérifié (modèle ou indice) que son instantané ne
couvre pas y est ajouté, rien n'en est retiré, la décision reste « mask_excerpts » avec `extended` (vue :
`decision_extended`), la version finale est recalculée (registre : decision_extended). Pendant une analyse, une
décision prise entre deux résultats (aussi par l'autre processus, qui ne voit pas encore les résultats en cours) est
étendue de même aux passages déjà reçus dans les `DECISION_WATCH_S` qui suivent. Une décision « keep » dont le
passage obtient ensuite un niveau plus haut redevient « pending » (registre : decision_reopened).
Stable decisions: a decision freezes what it masks when taken. A "mask_excerpts" decision only grows (C2b): when an
analysis result arrives for its passage, every verified excerpt its snapshot lacks is added, nothing is removed, the
decision stays with `extended` and the final version is rebuilt (journal: decision_extended). During an analysis, a
decision taken between two results (also by the other process, which does not see the live results yet) is extended
the same way to the passages already received within `DECISION_WATCH_S`. A "keep" decision whose passage later gets a
higher level goes back to "pending" (journal: decision_reopened).

Fichier dans son format (contrat « same-format export ») : construit APRÈS « ready » par un seul fil (FIFO, un à la
fois) qui garde les octets d'origine en mémoire jusqu'à la fin de sa construction seulement (jamais sur le disque) ;
`samefmt.protect` construit dans le processus isolé le fichier protégé dans le format du document (.docx → .docx…),
gardé chiffré avec sa carte d'ancrage (positions seulement), jamais l'original. Pendant ce temps report["file"] dit
« preparing » (l'export « file » répond 409 file_preparing) ; un « preparing » sans travail vivant (Gardien fermé)
se lit « unavailable » / file_interrupted. Son échec ne fait jamais échouer l'import. À l'export « file », la version
finale est refaite d'après `masking.final_plan` (mêmes balises que final_md). Same-format file: built AFTER "ready" by
one worker (FIFO, one at a time) that holds the original bytes in memory only until its build ends (never on disk);
stored encrypted with its anchor map, never the original. Meanwhile report["file"] says "preparing" (a "file" export
gets 409 file_preparing); a "preparing" without a live job (Gardien closed) reads "unavailable" / file_interrupted.

Titre (contrat C10 et plus) : à l'import, tant que les valeurs masquées du texte sont en mémoire, le titre est
recomposé depuis le nom du fichier et les zones d'un passage du moteur à part (`protect_title`) : une valeur que le
texte masque partout, et pour une personne chacun des mots de son nom, est remplacée par la balise du texte ; au
moindre doute le titre devient neutre. La ligne garde `title_state` ; un document jamais vérifié (d'avant cette
version, ou import en cours) n'a, hors de l'application (exports, noms de fichiers, rapport, Claude), que le titre
neutre. Title: rebuilt at import from the file name against the text's masked values (and each word of a masked
person's name); when in doubt the title becomes neutral; an unchecked document only has the neutral title outside
the application.

Registre : import, anonymize (+ file, file_code), file_build (issue du fichier dans son format), analyze_start,
analyze_done, decision, decision_reopened, decision_extended, export (+ ext pour « file »), delete (+ import_error,
analyze_cancel, retention_purge, purge_all), avec des comptes et des codes seulement. Journal: counts and codes only.
Deux processus (interface et MCP) partagent la bibliothèque : verrou par document (`Library.lock`) autour de chaque
lecture-modification-écriture, propriétaire (pid + heure de création) des travaux en cours, annulation transmise par
la base ; chacun publie sur son bus les changements faits par l'autre (veille toutes les 2 s) et reprend les travaux
d'un processus mort (toutes les 30 s). Two processes share the library: a per-document lock around every
read-modify-write, an owner (pid + create time) for running work, cancellation passed through the database; each
publishes the other's changes and takes over the work of a dead process.
"""

from __future__ import annotations

import bisect
import contextlib
import logging
import queue
import re
import secrets
import threading
import time
import weakref
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, Protocol

from . import __version__, config, masking, report, samefmt, taxonomy
from .engine import (
    ENGINE,
    MAX_BYTES,
    NNBSP,
    SUPPORTED_EXTENSIONS,
    XML_SPREADSHEET_EXTENSIONS,
    Converted,
    Engine,
    EngineError,
    TitleRun,
    describe_tag,
    plain_note,
    xml_spreadsheet_error,
)
from .events import BUS, EventBus
from .sections import split_sections
from .settings import Settings, load_settings
from .store import DOC_ID_RE, TITLE_STATES, TRANSIENT, Library, get_library, now_iso, process_alive

log = logging.getLogger("gardien.pipeline")

RISKS = ("aucun", "faible", "moyen", "eleve")
DECISIONS = masking.DECISIONS
FLAGGED = ("faible", "moyen", "eleve")
MAX_NOTE = 500
PURGE_INTERVAL_S = 3600.0
WATCH_INTERVAL_S = 2.0
RECOVER_INTERVAL_S = 30.0
PERSIST_INTERVAL_S = 1.5
# Pendant une analyse, relecture des décisions enregistrées (C2b, K1) : une décision prise entre deux résultats, par
# l'autre processus qui ne voit pas encore nos résultats en cours, est étendue sans attendre le passage suivant.
# During an analysis, the stored decisions are re-read: a decision taken between two results (by the other process,
# which does not see our live results yet) is extended without waiting for the next passage.
DECISION_WATCH_S = 0.5
_READY_OR_LATER = ("ready", "queued", "analyzing", "analyzed", "error")
_RANK = {"aucun": 0, "faible": 1, "moyen": 2, "eleve": 3}
_INTERRUPTED = {"code": "interrupted", "fr": "Analyse interrompue", "en": "Analysis interrupted"}
# Contrat C8 : nouvelle analyse dont chaque passage tenté a échoué, anciens résultats valides gardés.
# C8: a re-analysis where every attempted passage failed, older valid results kept.
_RERUN_FAILED = {"code": "rerun_failed",
                 "fr": f"La nouvelle analyse n’a pas abouti{NNBSP}; les résultats précédents sont gardés.",
                 "en": "The new analysis did not succeed; the previous results are kept."}
_PUBLIC_ANALYSIS_ERRORS = ("rerun_failed",)  # `analysis.error` du détail / detail's `analysis.error`


class RiskAnalyzer(Protocol):  # contrat du §5 (gardien.risk) / §5 contract
    def available(self) -> bool: ...
    @property
    def parallelism(self) -> int: ...
    def analyze_section(self, section_id: str, text: str, *, cues: list[taxonomy.Cue]) -> Any: ...
    def info(self) -> dict: ...


class PipelineError(EngineError):
    """Requête refusée, message bilingue sûr ; `http_status` pour l'API / refused request, safe bilingual message."""

    def __init__(self, code: str, message_fr: str, message_en: str, http_status: int = 409) -> None:
        super().__init__(code, message_fr, message_en)
        self.http_status = http_status


def _not_found() -> PipelineError:
    return PipelineError("not_found", "Document introuvable", "Document not found", 404)


def _not_ready() -> PipelineError:
    return PipelineError("not_ready", "Le document n’est pas encore prêt", "The document is not ready yet", 409)


# --- Export dans le format du document (contrat §2.6, §2.8) / same-format export ---------------------------------

def _file_unavailable(code: str) -> PipelineError:
    """Fichier dans son format indisponible : le message cite aussi le Word et le PDF en texte seul, que `export`
    accepte pour tout document qui a du texte / the message also names the text-only Word and PDF."""
    r = samefmt.reason(code)
    return PipelineError("file_unavailable", f"Fichier avec sa mise en page indisponible{NNBSP}: {r['fr']} Les "
                         "versions texte seul (Word ou PDF) et les exports en texte restent possibles.",
                         f"File with its layout unavailable: {r['en']} The text-only Word or PDF and the text exports "
                         "are still available.", 409)


def _file_final_failed(code: str) -> PipelineError:
    """Version finale impossible dans ce format : le message ne cite que des exports que le menu montre (Word et PDF
    en texte seul, que `export` accepte pour tout document qui a du texte) / the message only names exports the menu
    shows (text-only Word and PDF, which `export` accepts for any document with text)."""
    r = samefmt.reason(code)
    return PipelineError("file_final_failed", f"La version finale n’a pas pu être recréée dans ce format{NNBSP}: "
                         f"{r['fr']} Exportez plutôt la version texte seul (Word ou PDF).",
                         f"The final version could not be rebuilt in this format: {r['en']} Export the text-only "
                         "version instead (Word or PDF).", 409)


def _file_preparing() -> PipelineError:
    r = samefmt.reason("file_preparing")
    return PipelineError("file_preparing", r["fr"], r["en"], 409)


# Encodage gardé par un CSV/TSV (carte, dialecte) → nom IANA du jeu de caractères / codec kept by a CSV/TSV → charset.
_CHARSETS = {"utf-8": "utf-8", "cp1252": "windows-1252", "iso8859_15": "iso-8859-15", "utf-16-le": "utf-16le",
             "utf-16-be": "utf-16be", "utf-32-le": "utf-32le", "utf-32-be": "utf-32be"}
_BOM_CHARSETS = {"utf-16-le": "utf-16", "utf-16-be": "utf-16", "utf-32-le": "utf-32", "utf-32-be": "utf-32"}


def _file_mime(ext: str, file_map: dict) -> str:
    """Type MIME du fichier dans son format ; un CSV/TSV dit le jeu de caractères qu'il garde (celui du fichier
    d'origine), jamais un « utf-8 » ajouté par défaut / MIME type of the same-format file; a CSV/TSV states the charset
    it keeps (the original file's), never a default "utf-8"."""
    mime = samefmt.MIME[ext]
    if not mime.startswith("text/"):
        return mime
    meta = file_map.get("meta") if isinstance(file_map.get("meta"), dict) else {}
    codec = str(meta.get("codec") or "")
    charset = (_BOM_CHARSETS.get(codec) if meta.get("bom") else None) or _CHARSETS.get(codec)
    return f"{mime}; charset={charset}" if charset else mime


def _final_changed() -> PipelineError:
    return PipelineError("final_changed", f"La version finale vient d’être mise à jour{NNBSP}: relisez-la, puis "
                         "exportez de nouveau.", "The final version has just been updated: read it again, then export "
                         "again.", 409)


def _docx_failed(exc: BaseException | None = None) -> PipelineError:
    fr = getattr(exc, "fr", None) or "Le fichier Word n’a pas pu être créé. Exportez le texte (.md ou .txt)."
    en = getattr(exc, "en", None) or "The Word file could not be created. Export the text (.md or .txt)."
    return PipelineError("docx_export_failed", str(fr), str(en), 409)


def _pdf_failed(exc: BaseException | None = None) -> PipelineError:
    fr = getattr(exc, "fr", None) or "Le fichier PDF n’a pas pu être créé. Exportez le texte (.md ou .txt)."
    en = getattr(exc, "en", None) or "The PDF file could not be created. Export the text (.md or .txt)."
    return PipelineError("pdf_export_failed", str(fr), str(en), 409)


def _analysis_running() -> PipelineError:
    return PipelineError("analysis_running", f"Analyse en cours{NNBSP}: attendez sa fin",
                         "Analysis running: wait for it to finish", 409)


# --- Signalements, recommandations / findings, recommendations -------------------------------------------------

def _get(obj: Any, key: str, default: Any = None) -> Any:
    return obj.get(key, default) if isinstance(obj, dict) else getattr(obj, key, default)


def cue_finding(code: str, text: str) -> dict:
    """Indice lexical présenté comme un signalement « à vérifier » (§5.2, point 5) / lexical cue as a finding."""
    return {"category": code, "level": "faible", "excerpt": text, "verified": True,
            "reason": f"Indice lexical{NNBSP}: «{NNBSP}{text}{NNBSP}»", "source": "indice"}


def cue_findings(cues: list[dict]) -> list[dict]:
    seen: set[tuple[str, str]] = set()
    out: list[dict] = []
    for c in cues:
        key = (str(c["code"]), masking.value_key(str(c["text"])))
        if key not in seen and c["code"] in taxonomy.BY_CODE:
            seen.add(key)
            out.append(cue_finding(str(c["code"]), str(c["text"])))
    return out


def _finding_dict(f: Any) -> dict | None:
    category = str(_get(f, "category", "") or "")
    if category not in taxonomy.BY_CODE:
        return None
    level = str(_get(f, "level", "faible") or "faible")
    excerpt = _get(f, "excerpt")
    source = _get(f, "source", "modele")
    return {"category": category, "level": level if level in RISKS else "faible",
            "excerpt": str(excerpt) if excerpt is not None else None, "verified": bool(_get(f, "verified", False)),
            "reason": str(_get(f, "reason", "") or ""),
            "source": source if source in ("modele", "indice") else "modele"}


def _max_level(levels: list[str]) -> str:
    return max((taxonomy.Level.from_code(lv) for lv in levels if lv in RISKS), default=taxonomy.Level.AUCUN).code


def _rank(level: str | None) -> int:
    return _RANK.get(level or "aucun", 0)


def valid_result(result: Any) -> bool:
    """Résultat valide du modèle pour un passage (un échec ne compte pas) / a valid model result (a failure is not)."""
    return isinstance(result, dict) and result.get("ok", True) is not False


def analysis_outcome(sections: list[dict], results: dict, blob: dict | None = None) -> tuple[str, int, int, int]:
    """(état, valides, en échec, jamais analysés) d'une analyse terminée / (state, valid, failed, missing).

    done : chaque passage a un résultat valide ; partial : au moins un, mais pas tous (ou analyse arrêtée ou
    interrompue avant le premier) ; error : aucun résultat valide mais des échecs (ou un échec de toute l'analyse) ;
    none : rien. done: every passage has a valid result; partial: some but not all (or stopped/interrupted before
    the first one); error: no valid result but failures (or the whole job failed); none: nothing.
    """
    blob = blob or {}
    ids = [str(s["id"]) for s in sections]
    valid = sum(1 for sid in ids if valid_result(results.get(sid)))
    failed = sum(1 for sid in ids if sid in results and not valid_result(results.get(sid)))
    missing = len(ids) - valid - failed
    code = (blob.get("error") or {}).get("code") if isinstance(blob.get("error"), dict) else None
    if not ids:
        state = "done" if blob.get("finished_at") else "none"
    elif valid == len(ids):
        state = "done"
    elif valid:
        state = "partial"
    elif failed:
        state = "error"
    elif blob.get("cancelled") or blob.get("interrupted"):
        state = "partial"
    elif code and code != "analyzer_unavailable" and blob.get("finished_at"):
        state = "error"
    else:
        state = "none"
    return state, valid, failed, missing


def recommend(level: str | None, findings: list[dict]) -> str | None:
    """Décision conseillée (§5.2, même règle que `risk.recommended_decision`) / recommended decision (§5.2).

    « eleve » ou « moyen » avec au moins un extrait vérifié du modèle → masquer l'extrait ; « eleve » sans extrait
    vérifié → masquer le passage ; « faible » → garder (à vérifier) ; sinon pas de décision. Un « moyen » sans extrait
    vérifié ne se produit pas avec la politique de risk.py (un extrait non vérifié est plafonné à « faible »).
    "eleve"/"moyen" with ≥ 1 verified model excerpt → mask the excerpt; "eleve" without → mask the passage;
    "faible" → keep; otherwise no decision.
    """
    if level in ("eleve", "moyen"):
        if any(f.get("source") == "modele" and f.get("verified") and f.get("excerpt") for f in findings) \
                and masking.section_excerpts(findings):
            return "mask_excerpts"
        return "mask_section" if level == "eleve" else None
    if level == "faible":
        return "keep"
    return None


def _reopens(record: dict, level: str | None) -> bool:
    """« Garder » pris à un niveau plus bas que le niveau actuel / "keep" taken at a lower level than the current."""
    return record.get("decision") == "keep" and "level" in record and _rank(level) > _rank(record.get("level"))


# --- Titre du document, vérifié à l'import / document title, checked at import -------------------------------------
# Le titre vient du nom du fichier, masqué par un passage du moteur à part (`Engine.anonymize_title`) : un nom que le
# texte masque partout peut y rester en clair. Il est balayé contre les valeurs masquées du texte tant qu'elles sont en
# mémoire. The title comes from the file name, masked by a separate engine run: a name the text masks everywhere can
# stay in clear in it. It is swept against the text's masked values while they are in memory.

# Séparateurs d'un nom de fichier et marques que strip_md retirerait (ce qui collerait deux mots) : des espaces le
# temps de la recherche, même longueur. File-name separators and marks strip_md would remove (gluing two words): spaces
# while searching, same length.
_TITLE_SEP_RE = re.compile(r"[_\-.*`~|\\#>]")
_TITLE_EXT_RE = re.compile(r"[A-Za-z0-9]{1,10}")


def _title_probe(text: str) -> str:
    return _TITLE_SEP_RE.sub(" ", text)


def _split_title(title: str) -> tuple[str, str]:
    stem, dot, ext = title.rpartition(".")
    if dot and stem and _TITLE_EXT_RE.fullmatch(ext):
        return stem, "." + ext
    return title, ""


_MD_SPECIAL = frozenset("*`~|\\#>&")  # ce que strip_md peut retirer ou changer / what strip_md may remove or change


def _value_key(value: str) -> str:
    """Clé repliée d'une valeur, comme le balayage relatif la cherche / folded key of a value, as the sweep seeks it.
    Sans aucun caractère que strip_md touche, il la rendrait telle quelle : non appelé / without any character
    strip_md touches, it would return the value unchanged: not called."""
    from .samefmt.text import strip_md

    return masking.free_text_key(strip_md(value) if _MD_SPECIAL.intersection(value) else value)


def _key_regex(key: str) -> re.Pattern[str] | None:
    """Une clé de `_value_key` en mots entiers, séparateurs souples / a `_value_key` key as whole words."""
    tokens = key.split()
    if not tokens:
        return None
    return re.compile(r"(?<!\w)" + r"\s+".join(re.escape(t) for t in tokens) + r"(?!\w)")


def _unglued(probe: str) -> tuple[str, list[int]]:
    """`probe` avec une espace à chaque jointure collée d'un nom de fichier (minuscule puis majuscule,
    « JulienVauquelinard », « CRVauquelinard », lettre et chiffre, « Vauquelinard2026 ») et la position d'origine de
    chaque caractère (une espace ajoutée prend celle du suivant) / `probe` with a space at each glued joint of a file
    name (lower then upper case, letter and digit) and the origin of each character."""
    chars: list[str] = []
    where: list[int] = []
    size = len(probe)
    for i, ch in enumerate(probe):
        if i:
            prev = probe[i - 1]
            following = probe[i + 1] if i + 1 < size else ""
            if ((prev.islower() and ch.isupper()) or (prev.isupper() and ch.isupper() and following.islower())
                    or (prev.isalpha() and ch.isdigit()) or (prev.isdigit() and ch.isalpha())):
                chars.append(" ")
                where.append(i)
        chars.append(ch)
        where.append(i)
    return "".join(chars), where


_GLUED_MIN = 4  # lettres d'un mot d'une personne cherché collé à un autre mot / letters of a person word sought glued
_GLUED_TOKEN_MAX = 100  # longueur d'un mot du titre dont on prend les morceaux / title word length whose pieces count


class _TitleViews:
    """Un titre lu de plusieurs façons pour y chercher une clé de `_value_key` en mots entiers : séparateurs devenus des
    espaces (positions gardées), jointures collées ouvertes (`_unglued`, positions gardées), et comme le balayage
    relatif le lit (marques Markdown retirées, noms encodés « _20_ » décodés). A title read several ways to look for a
    `_value_key` key as whole words: separators as spaces, glued joints opened (offsets kept), and as the relative
    sweep reads it (Markdown marks removed, encoded names decoded)."""

    def __init__(self, stem: str) -> None:
        from .samefmt import sweep

        probe = _title_probe(stem)
        unglued, where = _unglued(probe)
        folded, origin = masking.fold_with_map(unglued)
        self.mapped: list[tuple[str, list[int]]] = [
            masking.fold_with_map(probe),
            (folded, [where[i] if i < len(where) else len(stem) for i in origin])]
        self.plain = list(dict.fromkeys(_value_key(t) for t in (stem, sweep.decode_names(stem))))
        self.tokens = set(_FOLDED_WORD_RE.findall(" ".join([*(f for f, _o in self.mapped), *self.plain])))

    def words(self) -> set[str]:
        """Mots du titre et leurs morceaux d'au moins `_GLUED_MIN` caractères / title words and their pieces."""
        out = set(self.tokens)
        for token in self.tokens:
            token = token[:_GLUED_TOKEN_MAX]
            for i in range(len(token) - _GLUED_MIN + 1):
                out.update(token[i:j] for j in range(i + _GLUED_MIN, len(token) + 1))
        return out

    def _possible(self, key: str) -> bool:
        """Condition nécessaire, sans expression : chaque mot de la clé est un mot du titre / necessary condition,
        without a regex: every word of the key is a title word."""
        return self.tokens.issuperset(_FOLDED_WORD_RE.findall(key))

    def present(self, key: str) -> bool:
        rx = _key_regex(key) if self._possible(key) else None
        return rx is not None and any(rx.search(t) for t in (*self.plain, *(f for f, _o in self.mapped)))

    def spots(self, key: str) -> list[tuple[int, int]]:
        """Positions dans le nom de chaque occurrence, sans chevauchement / offsets of every occurrence, no overlap."""
        rx = _key_regex(key) if self._possible(key) else None
        found: list[tuple[int, int]] = []
        for folded, origin in self.mapped if rx is not None else ():
            for m in rx.finditer(folded):
                start, end = origin[m.start()], origin[m.end() - 1] + 1
                if m.end() > m.start() and not any(start < e and s < end for s, e in found):
                    found.append((start, end))
        return sorted(found)

    def holding(self, word: str) -> list[str]:
        """Mots du titre qui contiennent `word` sans être lui (« crvauquelinardj ») / title words holding `word`."""
        return [t for t in self.tokens if word in t and t != word]


_GAP_LINES = 8  # lignes vides entre deux lignes d'une même occurrence, au plus / blank lines inside one occurrence


class _Reference:
    """Le texte protégé, vu par la vérification du titre : une clé y est-elle en clair, selon les règles du balayage
    relatif (marques Markdown retirées, repliée, mots entiers) ? Le texte est replié une seule fois ; une clé dont un
    mot n'y est pas est absente, sans plus de calcul ; sinon le retrait des marques (ligne par ligne, comme strip_md)
    ne porte que sur les lignes qui contiennent un de ses mots, une ligne vide entre deux se lisant comme une espace et
    toute autre ligne coupant la clé. Au moindre écart, la clé est dite absente : le titre est alors masqué, jamais
    l'inverse. The protected text as the title check sees it: is a key shown in clear (relative sweep rules)? Folded
    once; a key with a word missing is absent at once; else the marks are removed only on the lines holding one of its
    words. On any gap the key is said absent: the title is then masked, never the reverse."""

    def __init__(self, text: str) -> None:
        self.text = text or ""
        self._folded: str | None = None
        self._lines: list[str] = []
        self._starts: list[int] = []
        self._seen: dict[str, bool] = {}

    def shows(self, key: str) -> bool:
        if key not in self._seen:
            self._seen[key] = self._shows(key)
        return self._seen[key]

    def _shows(self, key: str) -> bool:
        rx = _key_regex(key)
        tokens = sorted(set(key.split()), key=len, reverse=True)
        if rx is None:
            return False
        if self._folded is None:
            self._folded = taxonomy.fold(self.text)
        folded = self._folded
        if not all(t in folded for t in tokens):
            return False  # un mot manque : jamais en clair / a word is missing: never in clear
        if not self._starts:
            self._lines = self.text.split("\n")
            self._starts = [0, *(m.end() for m in re.finditer("\n", folded))]
            if len(self._starts) != len(self._lines):  # jamais (le repli garde les lignes) / never
                return rx.search(_value_key(self.text)) is not None
        hot = sorted({bisect.bisect_right(self._starts, m.start()) - 1
                      for m in re.finditer("|".join(map(re.escape, tokens)), folded)})
        parts: list[str] = []
        prev = -1
        for i in hot:
            if prev >= 0 and i - prev - 1 <= _GAP_LINES and not any(
                    self._lines[j].strip() for j in range(prev + 1, i)):
                parts += self._lines[prev + 1:i + 1]  # lignes vides puis la ligne / blank lines, then the line
            else:
                parts += [chr(0), self._lines[i]]  # coupure : jamais au milieu d'une clé / a break inside no key
            prev = i
        return rx.search(_value_key("\n".join(parts))) is not None


# Mots d'un nom de personne qui ne sont jamais cherchés seuls dans le titre (civilités, particules, mots-outils ;
# moins de 3 lettres jamais). Words of a person's name never sought alone in the title (civilities, particles,
# function words; fewer than 3 letters never).
_NAME_STOPWORDS = frozenset({
    "mme", "mmes", "mlle", "mlles", "monsieur", "madame", "mademoiselle", "messieurs", "mesdames", "docteur",
    "professeur", "maitre", "prof", "mrs", "miss", "sir", "madam", "mister", "des", "les", "van", "von", "der",
    "den", "del", "della", "dos", "das", "ben", "bin", "ibn", "and", "the", "epouse", "veuve", "vve", "nee", "dit",
    "dite", "fils", "pere", "jr", "sr", "m", "mm", "mr", "dr", "pr", "me"})
_NAME_WORD_RE = re.compile(r"[^\W\d_]{3,}")
_PERSON_LABEL = "PERSONNE"
_LABEL_OK_RE = re.compile(r"[A-Z][A-Z0-9_]{0,30}[A-Z0-9]")
_TITLE_GAP_RE = re.compile(r"[\s_\-.*`~|\\#>]*")  # entre deux balises fusionnables / between two mergeable tags


def _name_words(value: str, key: str | None = None) -> list[str]:
    """Mots d'une valeur « personne » cherchés seuls dans le titre (repliés ; `key` : sa clé déjà calculée) / words
    of a person value sought alone in the title (folded; `key`: its key already computed)."""
    key = _value_key(value) if key is None else key
    return [w for w in _NAME_WORD_RE.findall(key.replace("'", " ")) if w not in _NAME_STOPWORDS]


_FOLDED_WORD_RE = re.compile(r"[^\W_]+")


def _shares_word(value: str, words: set[str]) -> bool:
    """Un mot (replié) de `value` est dans `words` ; une valeur ASCII n'est que mise en minuscules / a folded word of
    `value` is in `words`; an ASCII value is only lower-cased."""
    folded = value.lower() if value.isascii() else taxonomy.fold(value)
    return not words.isdisjoint(_FOLDED_WORD_RE.findall(folded))


def _tag_label(tag: str | None) -> str | None:
    m = masking.TAG_RE.fullmatch(tag or "")
    return m.group(1) if m else None


def protect_title(title: str, values: list[str], tags: dict[str, str] | Callable[[], dict[str, str]],
                  reference: str, spans: list[dict] | None = None) -> tuple[str, str]:
    """(titre, état) du titre vérifié contre les valeurs masquées du texte.

    `title` est le nom du fichier tel quel, avec `spans` les zones que le passage du moteur sur ce nom a trouvées
    (`Engine.title_run`), ou un titre déjà masqué (`spans` None). Le titre est recomposé depuis ce nom : chaque valeur
    masquée du texte (`values`, balise dans `tags`, valeur → balise, ou fonction qui les rend) que `reference` (le
    texte protégé) ne montre jamais en clair devient la balise du texte ; pour une personne, et pour une valeur dont
    la balise est inconnue, chacun de ses mots (3 lettres au moins, hors civilités et particules) aussi, ainsi le nom
    de famille seul, l'ordre inverse ou un nom que le passage du titre n'a masqué qu'en partie. Les mots se cherchent
    entiers, aussi aux jointures collées d'un nom de fichier (« JulienVauquelinard », « Vauquelinard2026 ») ; un mot
    d'une personne de 4 lettres au moins encore collé à un autre mot (« dossiervauquelinard ») donne le titre neutre,
    sauf si le texte montre ce mot plus long en clair. Une zone du passage du titre qui touche une de ces valeurs prend
    sa balise si elle n'en sort que par des séparateurs, des civilités ou une initiale de la personne ; plus longue
    (« Léa Vauquelinard » quand le texte ne nomme que « Julien Vauquelinard »), ou propre au titre, elle prend la
    balise du texte pour la même valeur, sinon un numéro qui suit ceux du texte (jamais la balise d'une autre personne
    du texte). « clear » si aucune valeur du texte n'y était, « masked » si chacune a été remplacée ; au moindre doute
    (balise inconnue, mot partagé par deux personnes, mot collé, valeur encore présente après vérification)
    « neutral » et « document » + l'extension. Le texte protégé n'est replié qu'une fois (`_Reference`).
    (title, state) of the title checked against the text's masked values. `title` is the raw file name with the
    engine run's `spans` over it, or an already masked title (`spans` None). Each masked value of the text that
    `reference` never shows in clear becomes the text's tag; for a person, and for a value whose tag is unknown, each
    of its words (3 letters or more, no civility or particle) too, as whole words, also at the glued joints of a file
    name; a person word of 4 letters or more still glued to another word gives the neutral title, unless the text
    shows that longer word in clear. A title-run span touching such a value takes its tag when it extends past it only
    by separators, civilities or an initial; longer, or of the title alone, it takes the text's tag for the same
    value, else a number after the text's. "clear" when no text value was in it, "masked" when each was replaced;
    when in doubt "neutral" and "document" + the extension. The protected text is folded once."""
    from .samefmt.text import strip_md
    from .samefmt.types import MIN_SWEEP_ALNUM

    stem, ext = _split_title(title)
    neutral = "document" + ext
    if callable(tags):
        try:
            tags = tags()
        except Exception as exc:  # balises inconnues : titre neutre / tags unknown: neutral title
            log.warning("balises du titre illisibles / title tags unreadable: %s", type(exc).__name__)
            return neutral, "neutral"
    views = _TitleViews(stem)
    ref = _Reference(reference)
    # Valeurs du texte et mots des personnes : clé repliée → balises. Seules comptent les valeurs dont un mot est un
    # mot du titre, ou un morceau d'un mot du titre (nom collé), condition nécessaire vérifiée sans replier une valeur
    # ASCII. Text values and person words: folded key → tags. Only values sharing a word with the title, or with a
    # piece of a title word (glued name), matter.
    unique = list(dict.fromkeys(v for v in values if isinstance(v, str)))
    title_words = views.words()
    candidates = [v for v in unique if _shares_word(v, title_words)]
    by_key: dict[str, set[str | None]] = {}
    words: dict[str, set[str | None]] = {}
    tag_words: dict[str, set[str]] = {}  # balise d'une personne → ses mots / a person's tag → its words
    whole: set[str] = set()  # clés d'une valeur entière du texte / keys of a whole value of the text
    for value in candidates:
        tag = tags.get(value) or tags.get(value.strip())
        tag = tag if _tag_label(tag) else None
        key = _value_key(value)
        if key and sum(1 for ch in strip_md(value) if ch.isalnum()) >= MIN_SWEEP_ALNUM:
            by_key.setdefault(key, set()).add(tag)
            whole.add(key)
        # Une personne, ou une valeur dont la balise est inconnue (positions du moteur incomplètes, morceau de cellule
        # non relié) : mot par mot, une balise inconnue donnant le titre neutre / a person, or a value whose tag is
        # unknown: word by word, an unknown tag giving the neutral title.
        if tag is None or _tag_label(tag) == _PERSON_LABEL:
            for word in _name_words(value, key):
                words.setdefault(word, set()).add(tag)
                if tag is not None:
                    tag_words.setdefault(tag, set()).add(word)
    for word, word_tags in words.items():
        by_key.setdefault(word, set()).update(word_tags)
    keys = list(by_key)
    hits = [k for k in keys if views.present(k) and not ref.shows(k)]
    run = [s for s in (spans or []) if isinstance(s, dict)]
    # Zones du texte, la plus longue d'abord, sans chevauchement / text regions, longest first, never overlapping.
    # [début, fin, balises, « texte », « valeur entière »] / [start, end, tags, from the text, a whole value]
    regions: list[list[Any]] = []
    for key in sorted(hits, key=lambda k: (-len(k), k)):
        spots = [(start, end) for start, end in views.spots(key)
                 if not any(start < r[1] and r[0] < end for r in regions)]
        if not spots:
            continue  # déjà dans une valeur plus longue (sinon revu à la fin) / inside a longer value (else re-checked)
        found = by_key[key]
        if len(found) != 1 or None in found:
            return neutral, "neutral"  # balise inconnue ou mot de deux personnes / unknown tag or shared word
        tag = next(iter(found))
        regions += [[start, end, [tag], True, key in whole] for start, end in spots]
    # Zones du passage du titre ; les numéros du texte ne sont lus que pour une zone propre au titre / title-run
    # regions; the text's numbers are read only for a span of the title alone.
    top: dict[str, int] = {}
    if run:
        for m in masking.TAG_RE.finditer(reference or ""):
            top[m.group(1)] = max(top.get(m.group(1), 0), int(m.group(2)))
    own: dict[tuple[str, str], str] = {}
    for span in sorted(run, key=lambda s: int(s.get("start", -1))):
        try:
            start, end = int(span["start"]), int(span["end"])
        except (KeyError, TypeError, ValueError):
            return neutral, "neutral"
        if not 0 <= start < end <= len(stem):
            return neutral, "neutral"
        touched = [r for r in regions if start < r[1] and r[0] < end]
        if touched and _inherits(stem, start, end, touched, tag_words):  # même nom que le texte : sa balise / same
            merged = [min(start, *(r[0] for r in touched)), max(end, *(r[1] for r in touched)),
                      list(dict.fromkeys(t for r in sorted(touched) for t in r[2])), True, all(r[4] for r in touched)]
            regions = [r for r in regions if r not in touched] + [merged]
            continue
        key = _value_key(stem[start:end])
        same = by_key.get(key) or set()
        if len(same) == 1 and None not in same:
            tag = next(iter(same))
        else:
            label = _tag_label(span.get("tag")) or str(span.get("label") or "")
            if not _LABEL_OK_RE.fullmatch(label):
                return neutral, "neutral"
            tag = own.get((label, key))
            if tag is None:
                top[label] = top.get(label, 0) + 1
                tag = own[(label, key)] = f"[{label}_{top[label]}]"
        if touched:  # plus long qu'une valeur du texte : une autre valeur, qui l'englobe / longer: another value
            start, end = min(start, *(r[0] for r in touched)), max(end, *(r[1] for r in touched))
            regions = [r for r in regions if r not in touched]
        regions.append([start, end, [tag], bool(touched), False])
    regions.sort()
    # Deux zones de même balise que seuls des séparateurs séparent n'en font qu'une (« Camille Fictive » →
    # « [PERSONNE_1] ») / two regions with the same tag separated only by separators become one.
    joined: list[list[Any]] = []
    for r in regions:
        if joined and joined[-1][2] == r[2] and _TITLE_GAP_RE.fullmatch(stem[joined[-1][1]:r[0]]):
            joined[-1][1] = max(joined[-1][1], r[1])
            joined[-1][3] = joined[-1][3] or r[3]
            continue
        joined.append(list(r))
    parts: list[str] = []
    pos = 0
    for start, end, region_tags, *_flags in joined:
        parts += [stem[pos:start], " ".join(region_tags)]
        pos = end
    parts.append(stem[pos:])
    out_stem = "".join(parts)
    out = out_stem + ext
    if not out_stem.strip():
        return neutral, "neutral"
    # Vérifié de nouveau, aussi contre les valeurs dont un mot n'est apparu qu'avec les balises / re-checked, also
    # against the values sharing a word only with the tags written.
    out_views = _TitleViews(out) if joined else views
    seen = set(candidates)
    final = keys + ([_value_key(v) for v in unique if v not in seen and _shares_word(v, out_views.tokens)]
                    if joined else [])  # sans zone, aucun mot nouveau / no region, no new word
    if any(out_views.present(k) and not ref.shows(k) for k in final):
        return neutral, "neutral"
    # Un mot d'une personne (4 lettres au moins) collé à un autre mot du titre (« dupontjean ») : titre neutre, sauf si
    # le texte montre en clair ce mot plus long (« Marché » pour « Marc »). A person word glued to another title word:
    # neutral title, unless the text shows that longer word in clear.
    blank = _TitleViews(masking.TAG_RE.sub(lambda m: " " * len(m.group()), out_stem)) if joined else views
    for word in words:
        if len(word) >= _GLUED_MIN and (holders := blank.holding(word)) and not ref.shows(word) \
                and any(not ref.shows(h) for h in holders):
            return neutral, "neutral"
    return out, "masked" if any(r[3] for r in joined) else "clear"


def _inherits(stem: str, start: int, end: int, touched: list[list[Any]], tag_words: dict[str, set[str]]) -> bool:
    """Une zone du passage du titre qui touche des zones du texte en prend la balise si chacune vient d'une valeur
    entière du texte, ou si elles y retrouvent au moins deux mots du nom (le passage du titre déborde parfois sur un
    mot voisin : « Courrier Camille Dubreuil » pour « Camille Dubreuil-Martin »), ou si elle n'en sort que par des
    séparateurs, des civilités ou l'initiale d'un mot de ces personnes (« J. Vauquelinard ») ; plus longue qu'un seul
    mot d'une personne du texte (« Léa Vauquelinard » quand le texte ne nomme que « Julien Vauquelinard »), c'est une
    autre personne. A title-run span touching text regions takes their tag when each comes from a whole value of the
    text, or when they hold two words of the name or more (the title run sometimes spills over a neighbouring word),
    or when it extends past them only by separators, civilities or an initial; longer than a single word of a person
    of the text, it is another person."""
    if all(region[4] for region in touched):
        return True
    names: set[str] = set()
    for region in touched:
        for tag in region[2]:
            names |= tag_words.get(tag, set())
    inside = {w for r in touched for w in _FOLDED_WORD_RE.findall(taxonomy.fold(stem[r[0]:r[1]])) if w in names}
    if len(inside) >= 2:
        return True
    rest: list[str] = []
    pos = start
    for r_start, r_end, *_ in sorted(touched):
        rest.append(stem[pos:max(pos, r_start)])
        pos = max(pos, r_end)
    rest.append(stem[pos:end])
    for word in _FOLDED_WORD_RE.findall(taxonomy.fold(" ".join(rest))):
        if word in _NAME_STOPWORDS or (len(word) == 1 and word.isalpha() and any(n.startswith(word) for n in names)):
            continue
        return False
    return True


_PLACEHOLDER_SPLIT_RE = re.compile(r"(\[[A-Z][A-Z0-9_]{0,40}[A-Z0-9]\])")


def _tagged_parts(original: str, output: str) -> list[tuple[str, str]]:
    """Morceaux d'une cellule remplacés chacun par une balise : (morceau d'origine, balise), d'après les morceaux
    littéraux de la sortie retrouvés dans l'ordre. Un littéral de ponctuation seule (« , », « / », « ( ») coupe aussi
    (« Julien Vauquelinard, Zéphyrine Ballandier »), tant qu'aucun morceau ne contient cette ponctuation. Rien au
    moindre doute (deux balises collées ou que des espaces séparent, morceau qui contient la ponctuation qui a coupé,
    alignement impossible) : le titre balaie alors ces morceaux comme des valeurs à balise inconnue. Pieces of a cell
    each replaced by one tag, from the output's literal pieces found in order; a punctuation-only literal cuts too,
    as long as no piece holds that punctuation. Nothing when in doubt: the title then sweeps those pieces as values
    with an unknown tag."""
    pieces = _PLACEHOLDER_SPLIT_RE.split(output)  # littéral, balise, littéral… / literal, tag, literal…
    if len(pieces) < 3:
        return []
    out: list[tuple[str, str]] = []
    if not original.startswith(pieces[0]):
        return []
    marks: set[str] = set()  # ponctuation des littéraux qui ont coupé / punctuation of the cutting literals
    pos = len(pieces[0])
    for i in range(1, len(pieces), 2):
        tag, literal = pieces[i], pieces[i + 1]
        last = i + 2 >= len(pieces)
        if last:
            if literal and not original.endswith(literal):
                return []
            end = len(original) - len(literal)
        else:
            if not literal.strip():
                return []
            if not any(ch.isalnum() for ch in literal):
                marks.update(ch for ch in literal if not ch.isspace())
            end = original.find(literal, pos)
        if end <= pos:
            return []
        if masking.TAG_RE.fullmatch(tag) and original[pos:end].strip():
            out.append((original[pos:end].strip(), tag))
        pos = end + len(literal)
    if marks and any(ch in marks for part, _tag in out for ch in part):
        return []  # la ponctuation qui a coupé est aussi dans un morceau : coupe douteuse / doubtful cut
    return out


def _sheet_tags(capture: Any) -> dict[str, str]:
    """Tableur : balise de chaque valeur d'une cellule (ou d'un nom de feuille) remplacée en entier par une seule
    balise, et de chaque morceau d'une cellule remplacé par une balise / spreadsheet: tag of each cell value (or sheet
    name) replaced whole by one tag, and of each piece of a cell replaced by one tag."""
    tags: dict[str, str] = {}
    for so in capture.sheets:
        for original, output in ((so.name, so.name_out), *((co.text, co.output) for co in so.cells.values())):
            if not (isinstance(original, str) and isinstance(output, str)) or output == original:
                continue
            if masking.TAG_RE.fullmatch(output.strip()):
                tags.setdefault(original.strip(), output.strip())
                continue
            for part, tag in _tagged_parts(original, output):
                tags.setdefault(part, tag)
    return tags


def _title_values(converted: Converted, anon: Any
                  ) -> tuple[list[str], dict[str, str] | Callable[[], dict[str, str]]] | None:
    """Valeurs masquées du texte et balise de chacune, ou None si elles ne sont pas connues (tableur sans capture) /
    the text's masked values and the tag of each, or None when unknown (spreadsheet without a capture)."""
    if anon is not None:
        source = converted.markdown or ""
        values: list[str] = []
        tags: dict[str, str] = {}
        for span in getattr(anon, "spans", None) or []:
            start, end = int(span["start"]), int(span["end"])
            if not 0 <= start < end <= len(source):
                return None  # positions douteuses / doubtful offsets
            value = source[start:end]
            values.append(value)
            tag = span.get("tag")
            if tag and value not in tags:
                tags[value] = str(tag)
        return values, tags
    if converted.tabular:
        if converted.capture is None:
            return None
        try:
            from .samefmt.sheets import sheetmap

            capture = converted.capture
            return sheetmap.masked_values(capture), lambda: _sheet_tags(capture)
        except Exception as exc:
            log.warning("valeurs du tableur illisibles / spreadsheet values unreadable: %s", type(exc).__name__)
            return None
    return [], {}


# --- Fichier dans son format, construit après « ready » / same-format file, built after "ready" ------------------

_live_files: set[str] = set()  # jetons des travaux de fichier vivants dans ce processus / live file job tokens
_live_files_lock = threading.Lock()
MAX_PENDING_FILES = 6  # travaux de fichier gardés en mémoire en même temps, au plus / at most, held in memory at once


@dataclass
class _FileJob:
    """Construction d'un fichier dans son format ; garde les octets d'origine en mémoire jusqu'à `release` seulement /
    one same-format build; holds the original bytes in memory until `release` only."""

    doc_id: str
    token: str
    ext: str
    lang: str
    protected: str = field(repr=False)
    data: bytes | None = field(default=None, repr=False)
    converted: Converted | None = field(default=None, repr=False)
    anon: Any = field(default=None, repr=False)
    cancelled: bool = False
    # Construit et en cours d'enregistrement : l'arrêt le laisse finir et inscrire son issue (une seule ligne au
    # registre) / built and being stored: shutdown lets it finish and journal its outcome (a single journal row).
    storing: bool = False
    source: str = "app"  # qui a ajouté le document (registre) / who added the document (journal)

    def __post_init__(self) -> None:
        with _live_files_lock:
            _live_files.add(self.token)

    def release(self) -> None:
        """Octets, capture et textes oubliés ; le travail n'est plus vivant / bytes, capture and texts dropped."""
        self.data = None
        if self.converted is not None:
            self.converted.capture = None
        self.converted = None
        self.anon = None
        self.protected = ""
        with _live_files_lock:
            _live_files.discard(self.token)


class _LazyIndex:
    """Texte protégé (ou fonction qui le lit) replié à la première recherche seulement / protected text (or a function
    reading it) folded on first search only."""

    def __init__(self, text: str | Callable[[], str]) -> None:
        self._text = text
        self._index: masking.TextIndex | None = None

    def get(self) -> masking.TextIndex:
        if self._index is None:
            self._index = masking.TextIndex(self._text() if callable(self._text) else self._text)
        return self._index


@dataclass
class _Job:
    """Travail d'analyse : passages précis, passages sans résultat valide (reprise) ou tous / analysis job."""

    doc_id: str
    previous_status: str
    source: str = "app"
    ids: set[str] = field(default_factory=set)
    everything: bool = False
    resume: bool = False
    cancel: threading.Event = field(default_factory=threading.Event)
    cancelled: bool = False

    def targets(self, sections: list[dict], results: dict) -> list[dict]:
        if self.everything:
            return list(sections)
        return [s for s in sections
                if s["id"] in self.ids or (self.resume and not valid_result(results.get(s["id"])))]


class Pipeline:
    """Travaux en arrière-plan sur la bibliothèque / background work on the library."""

    def __init__(self, library: Library | None = None, engine: Engine | None = None,
                 analyzer: RiskAnalyzer | None = None, bus: EventBus | None = None, *, workers: int = 2,
                 settings_loader: Any = None, maintenance: bool = True) -> None:
        self.library = library if library is not None else get_library()
        self.engine = engine if engine is not None else ENGINE
        self._analyzer_obj = analyzer
        self.bus = bus if bus is not None else BUS
        self._settings = settings_loader or load_settings
        self._pid = self.library.pid  # = os.getpid() ; un test peut simuler un autre processus / a test may fake one
        self._pool = ThreadPoolExecutor(max_workers=max(1, workers), thread_name_prefix="gardien-import")
        self._imports: dict[str, Future] = {}
        self._jobs: queue.Queue[_Job | None] = queue.Queue()
        self._qlock = threading.Lock()
        self._queued: dict[str, _Job] = {}
        self._running: dict[str, _Job] = {}
        self._auto_pending: set[str] = set()
        self._deleted: set[str] = set()
        self._live: dict[str, dict] = {}
        self._live_lock = threading.RLock()
        self._cond = threading.Condition()
        self._stop = threading.Event()
        self._watch_stamp = now_iso()
        self._watch_seen: set[tuple[str, str]] = set()
        self._available_cache: tuple[float, bool] | None = None
        self._retention_key: tuple[bool, int] | None = None
        self._recover(startup=True)
        self._backfill()
        try:
            self.library.sweep_orphans()  # effacements interrompus / interrupted deletions
        except Exception as exc:
            log.warning("nettoyage du coffre en échec / vault sweep failed: %s", type(exc).__name__)
        self._worker = threading.Thread(target=self._analysis_loop, name="gardien-analysis", daemon=True)
        self._worker.start()
        # Fichiers dans leur format : un seul fil, un fichier à la fois (FIFO) / same-format files: one worker, FIFO.
        self._file_jobs: queue.Queue[_FileJob | None] = queue.Queue()
        self._file_pending: dict[str, _FileJob] = {}
        self._file_worker = threading.Thread(target=self._file_loop, name="gardien-file", daemon=True)
        self._file_worker.start()
        self._maintenance: threading.Thread | None = None
        if maintenance:
            self._maintenance = threading.Thread(target=self._maintenance_loop, name="gardien-maintenance",
                                                 daemon=True)
            self._maintenance.start()
        with _running_lock:
            _running_pipelines.add(self)  # voir pipeline_for / see pipeline_for

    # --- Outils internes / internals ---------------------------------------------------------------------------

    @contextlib.contextmanager
    def _lock(self, doc_id: str) -> Iterator[None]:
        """Verrou du document, entre fils et entre processus (lève « busy », 409, après 30 s) / per-document lock."""
        if not isinstance(doc_id, str) or not DOC_ID_RE.match(doc_id):
            raise _not_found()
        with self.library.lock(doc_id):
            yield

    def _notify(self) -> None:
        with self._cond:
            self._cond.notify_all()

    def _alive(self, doc_id: str) -> bool:
        return doc_id not in self._deleted and self.library.get(doc_id) is not None

    def _publish_doc(self, doc_id: str, event: str = "document.updated") -> dict | None:
        summary = self.library.get(doc_id)
        if summary is not None:
            self.bus.publish(event, document=summary)
        self._notify()
        return summary

    def _update(self, doc_id: str, **fields: Any) -> dict | None:
        with self._lock(doc_id):
            if not self._alive(doc_id):
                return None
            self.library.update(doc_id, **fields)
        return self._publish_doc(doc_id)

    def _analyzer(self) -> RiskAnalyzer | None:
        if self._analyzer_obj is not None:
            return self._analyzer_obj
        try:
            from .risk import ANALYZER  # import paresseux : écrit par le lot « llm » / lazy: owned by "llm"
        except Exception as exc:
            log.info("analyseur indisponible / analyzer unavailable: %s", type(exc).__name__)
            return None
        self._analyzer_obj = ANALYZER
        return ANALYZER

    def _analyzer_available(self) -> bool:
        """Modèle et moteur présents (mémorisé 3 s : `detail` peut être appelé souvent) / cached for 3 s."""
        now = time.monotonic()
        if self._available_cache is not None and now - self._available_cache[0] < 3.0:
            return self._available_cache[1]
        analyzer = self._analyzer()
        value = False
        if analyzer is not None:
            try:
                value = bool(analyzer.available())
            except Exception as exc:
                log.warning(f"analyseur{NNBSP}: available() en échec / failed: %s", type(exc).__name__)
        self._available_cache = (now, value)
        return value

    # --- Reprise des travaux interrompus / recovery of interrupted work -------------------------------------------

    def _recover(self, *, startup: bool = False) -> None:
        """Travaux d'un processus mort (pid et heure de création vérifiés) remis dans un état sûr ; au démarrage, une
        ligne à notre pid vient forcément d'un processus mort. Work of a dead process (pid and create time checked)
        back to a safe state; at start-up a row with our pid necessarily comes from a dead process."""
        for summary in self.library.list(status=",".join(TRANSIENT), limit=1000):
            try:
                self._recover_row(summary["id"], startup=startup)
            except Exception as exc:  # un document ne bloque pas les autres / one document never blocks the rest
                log.warning("reprise en échec / recovery failed: %s", type(exc).__name__)

    def _orphaned(self, row: dict, startup: bool) -> bool:
        """Travail sans propriétaire vivant. En marche, nos propres travaux sont suivis ici (sauf pid recyclé :
        heure de création différente) / work without a live owner; while running, ours are tracked here (except a
        recycled pid: different create time)."""
        owner = row.get("owner_pid")
        if not owner:
            return True
        if int(owner) == self._pid and startup:
            return True
        return not self.library.owner_alive(row)

    def _recover_row(self, doc_id: str, *, startup: bool = False) -> None:
        with self._lock(doc_id):
            row = self.library.get_internal(doc_id)  # relu sous verrou / re-read under the lock
            if row is None or row["status"] not in TRANSIENT or not self._orphaned(row, startup):
                return
            reopened: list[tuple[str, str | None, str | None]] = []
            extended: list[tuple[str, str | None, str | None, int]] = []
            state = "partial"
            if row["status"] in ("converting", "anonymizing"):
                self.library.update(doc_id, status="error", progress=None, owner_pid=None, analysis_state="none",
                                    error={"code": "interrupted", "fr": f"Traitement interrompu{NNBSP}: importez "
                                           "à nouveau le document", "en": "Processing interrupted: import the "
                                           "document again"})
                interrupted = None
            else:
                blob = self.library.get_json(doc_id, "analysis", {}) or {}
                blob.setdefault("results", {})
                interrupted = row["status"] == "analyzing" or blob.get("state") == "running"
                if interrupted:  # analyse arrêtée net : jamais « terminée » / stopped dead: never "done"
                    blob["interrupted"], blob["error"] = True, dict(_INTERRUPTED)
                    blob["finished_at"] = blob.get("finished_at") or now_iso()
                state, reopened, extended = self._settle(doc_id, blob, cancel_requested=False)
        if interrupted:  # l'issue enregistrée (done, partial, error), comme le document / the stored outcome
            self.library.journal("analyze_done", doc_id=doc_id, source="app", state=state, interrupted=True)
        self._journal_changes(doc_id, reopened, extended, "app")
        self._publish_doc(doc_id)

    def _backfill(self) -> None:
        """Bibliothèque d'avant le schéma 2 : issue d'analyse, niveau et décisions figées recalculés une fois /
        library from before schema 2: outcome, level and frozen decisions computed once."""
        for doc_id in self.library.ids_without_analysis_state():
            try:
                with self._lock(doc_id):
                    row = self.library.get_internal(doc_id)
                    if row is None or row["stored_analysis_state"] is not None or row["status"] in TRANSIENT:
                        continue
                    if row["status"] not in ("ready", "analyzed"):
                        self.library.update(doc_id, analysis_state="none")
                        continue
                    blob = self.library.get_json(doc_id, "analysis", None) or {"state": "none", "results": {}}
                    if blob.get("state") == "running":
                        blob["interrupted"], blob["error"] = True, dict(_INTERRUPTED)
                    self._settle(doc_id, blob)
            except Exception as exc:
                log.warning("mise à niveau en échec / upgrade failed: %s", type(exc).__name__)

    # --- Imports ------------------------------------------------------------------------------------------------

    def _check_ext(self, filename: str) -> str:
        ext = Path(str(filename)).suffix.lower()
        if ext in XML_SPREADSHEET_EXTENSIONS:  # classeur XML : la marche à suivre plutôt qu'un refus vague (A2)
            err = xml_spreadsheet_error()
            raise PipelineError(err.code, err.fr, err.en, 415)
        if ext not in SUPPORTED_EXTENSIONS:
            raise PipelineError("unsupported_format", "Format de fichier non pris en charge",
                                "Unsupported file format", 415)
        return ext

    @staticmethod
    def _too_large() -> PipelineError:
        return PipelineError("document_too_large", "Fichier trop volumineux (50 Mo au plus)",
                             "File too large (50 MB at most)", 413)

    def _create(self, *, title: str, kind: str, source: str, size: int, settings: Settings) -> str:
        doc_id = self.library.create(title=title, kind=kind, source=source, size_bytes=size,
                                     settings=settings.snapshot())
        self.library.journal("import", doc_id=doc_id, source=source, kind=kind, size_bytes=int(size))
        self._publish_doc(doc_id, "document.created")
        return doc_id

    def import_path(self, path: Path, *, source: str = "app") -> str:
        """Importe un fichier ; rend l'identifiant tout de suite, le travail continue en arrière-plan.

        Imports a file; returns the id at once, the work goes on in the background. Lève `PipelineError` si le
        fichier manque, est trop gros ou d'un format inconnu (aucun document créé). Raises if missing, too large or of
        an unknown format (no document created).
        """
        path = Path(path)
        if not path.is_file():
            raise PipelineError("file_not_found", "Fichier introuvable", "File not found", 404)
        ext = self._check_ext(path.name)
        size = path.stat().st_size
        if size > MAX_BYTES:
            raise self._too_large()
        settings = self._settings()
        doc_id = self._create(title="document" + ext, kind=ext[1:], source=source, size=size, settings=settings)
        self._submit(doc_id, self._process, doc_id, settings, path=path, filename=path.name, source=source)
        return doc_id

    def import_bytes(self, data: bytes, filename: str, *, source: str = "app") -> str:
        ext = self._check_ext(filename)
        if len(data) > MAX_BYTES:
            raise self._too_large()
        settings = self._settings()
        doc_id = self._create(title="document" + ext, kind=ext[1:], source=source, size=len(data), settings=settings)
        self._submit(doc_id, self._process, doc_id, settings, data=bytes(data), filename=str(filename), source=source)
        return doc_id

    def import_text(self, text: str, *, title: str | None = None, source: str = "app") -> str:
        if not isinstance(text, str) or not text.strip():
            raise PipelineError("empty_text", "Le texte est vide", "The text is empty", 400)
        size = len(text.encode("utf-8"))
        if size > MAX_BYTES:
            raise self._too_large()
        settings = self._settings()
        stamp = datetime.now(UTC).astimezone()
        placeholder = (f"Texte collé du {stamp:%d/%m/%Y %H:%M}" if settings.language == "fr"
                       else f"Pasted text {stamp:%Y-%m-%d %H:%M}")
        doc_id = self._create(title=placeholder, kind="txt", source=source, size=size, settings=settings)
        self._submit(doc_id, self._process, doc_id, settings, text=text, filename=title, source=source)
        return doc_id

    def _submit(self, doc_id: str, fn: Any, *args: Any, **kwargs: Any) -> None:
        if self._stop.is_set():
            raise PipelineError("shutting_down", "Arrêt en cours", "Shutting down", 503)
        future = self._pool.submit(fn, *args, **kwargs)
        self._imports[doc_id] = future
        future.add_done_callback(lambda _f: self._imports.pop(doc_id, None))

    def _process(self, doc_id: str, settings: Settings, *, path: Path | None = None, data: bytes | None = None,
                 text: str | None = None, filename: str | None = None, source: str = "app") -> None:
        t0 = time.perf_counter()
        job: _FileJob | None = None
        try:
            title: str | None = None
            run: TitleRun | None = None
            if filename:
                # Gardé non vérifié (`title_state` vide) : hors de l'application, titre neutre jusqu'à « ready ».
                # Stored unchecked: outside the application, neutral title until "ready".
                run = self.engine.title_run(filename, settings)
                title = run.title
                self._update(doc_id, title=title)
            if text is None:
                if path is not None:
                    try:
                        data = path.read_bytes()
                    except OSError:
                        raise EngineError("file_unreadable", f"Fichier illisible (ouvert ailleurs{NNBSP}?)",
                                          "Unreadable file (open elsewhere?)") from None
                name = filename or "document.txt"
                wants_file = samefmt.target_for(Path(str(name)).suffix.lower()) is not None
                converted = self.engine.convert(data or b"", name, settings=settings, capture=wants_file)
            else:
                converted = Converted(text.replace("\r\n", "\n").replace("\r", "\n"), "txt", None)
            if not self._alive(doc_id):
                return
            self._update(doc_id, status="anonymizing", kind=converted.kind, pages=converted.pages)
            anon = None
            if converted.tabular:
                protected, engine_report, spans, original = converted.markdown, dict(converted.report or {}), [], None
            else:
                anon = self.engine.anonymize(converted.markdown, settings)
                protected, engine_report, spans, original = anon.text, anon.report, anon.spans, converted.markdown
            # Titre balayé contre les valeurs masquées du texte, tant qu'elles sont en mémoire / title swept against
            # the text's masked values while they are in memory.
            title_fields: dict[str, Any] = {"title_state": "clear"}
            if title is not None and run is not None:
                # Recomposé depuis le nom du fichier (jamais depuis le titre déjà masqué, qui peut ne masquer qu'une
                # partie d'un nom que le texte masque en entier) / rebuilt from the file name, never from the
                # already masked title, which may mask only part of a name the text masks whole.
                safe, state = "document" + run.ext, "neutral"  # au moindre doute / when in doubt
                try:
                    known = _title_values(converted, anon)
                    if known is not None and run.spans is not None:
                        safe, state = protect_title(run.stem + run.ext, known[0], known[1], protected, run.spans)
                except Exception as exc:
                    log.warning("titre non vérifié, titre neutre / title not checked, neutral title: %s",
                                type(exc).__name__)
                title_fields = {"title": safe, "title_state": state}
            run = None  # le nom réel n'est plus gardé / the real name is no longer held
            # Fichier dans son format : construit après « ready » par le fil des fichiers, qui garde les octets
            # jusque-là (contrat partagé) ; jamais un échec de l'import. Same-format file: built after "ready" by the
            # file worker, which holds the bytes until then; never fails the import.
            file_info, job = self._plan_file(doc_id, data if text is None else None, converted, anon, protected,
                                             settings, source)
            data = None  # seul le travail du fichier garde les octets / only the file job holds the bytes
            if job is None:
                converted.capture = None
            sections = []
            for sec in split_sections(protected):
                item = sec.to_dict()
                item["cues"] = [{"code": c.code, "start": c.start, "end": c.end, "text": c.text}
                                for c in taxonomy.find_cues(sec.text)]
                sections.append(item)
            warnings: list[str] = []
            for w in [*converted.warnings, *(engine_report.get("warnings") or [])]:
                if isinstance(w, str) and (note := plain_note(w)) not in warnings:  # en clair / in plain words
                    warnings.append(note)
            keep = settings.keeps_original() and original is not None
            with self._lock(doc_id):
                if not self._alive(doc_id):  # effacé entre-temps (ici ou ailleurs) / deleted meanwhile
                    return
                if keep:
                    self.library.put_blob(doc_id, "original_md", original.encode("utf-8"))
                    self.library.put_json(doc_id, "spans", spans)
                self.library.put_blob(doc_id, "protected_md", protected.encode("utf-8"))
                self.library.put_json(doc_id, "sections", sections)
                self.library.put_json(doc_id, "report", {"engine": engine_report, "warnings": warnings,
                                                         "dropped": dict(converted.dropped), "kind": converted.kind,
                                                         "tabular": converted.tabular, "pages": converted.pages,
                                                         "file": file_info})
                self.library.put_json(doc_id, "decisions", {"sections": {}, "final_counts": {}})
                views = self._views(doc_id, sections, {"results": {}}, {"sections": {}, "final_counts": {}})
                flagged, pending = self._counts(views)
                auto = settings.auto_analyze and self._analyzer_available()
                if auto:
                    self._auto_pending.add(doc_id)
                self.library.update(
                    doc_id, status="ready", chars=len(protected), pages=converted.pages,
                    identifiers_masked=int(engine_report.get("total_replaced") or 0), sensitive_sections=flagged,
                    pending_decisions=pending, original_available=keep,
                    original_expires_at=self.library.expiry_for(settings.retention_days) if keep else None,
                    error=None, progress=None, owner_pid=None, analysis_state="none", risk=None, **title_fields)
            entities = engine_report.get("entities") or {}
            self.library.journal("anonymize", doc_id=doc_id, source=source, kind=converted.kind,
                                 identifiers=int(engine_report.get("total_replaced") or 0),
                                 entities={str(k): int(v) for k, v in entities.items()}, sections=len(sections),
                                 mode=settings.mode, tabular=converted.tabular, original_kept=keep,
                                 file=file_info["state"], file_code=file_info.get("code"),
                                 duration_ms=round((time.perf_counter() - t0) * 1000))
            self._publish_doc(doc_id)
            if auto:
                try:
                    self.analyze(doc_id, source=source)
                except PipelineError as exc:
                    log.info("analyse automatique non lancée / auto analysis not started: %s", exc.code)
                finally:
                    self._auto_pending.discard(doc_id)
                    self._notify()
            if job is not None:  # après l'analyse : une file pleine ne la retarde pas / after the analysis
                self._enqueue_file(job)
                job = None
        except EngineError as exc:
            self._fail(doc_id, exc.as_dict(), source)
        except Exception as exc:
            log.error("import en échec / import failed: %s", type(exc).__name__)
            self._fail(doc_id, {"code": "internal_error", "fr": "Erreur interne pendant le traitement",
                                "en": "Internal error during processing"}, source)
        finally:
            if job is not None:  # import arrêté avant « ready » : les octets partent / stopped before "ready"
                job.release()

    def _plan_file(self, doc_id: str, data: bytes | None, converted: Converted, anon: Any, protected: str,
                   settings: Settings, source: str = "app") -> tuple[dict, _FileJob | None]:
        """report["file"] à l'import et le travail du fichier, s'il y en a un (sans rien construire) : « preparing »
        avec le format visé, ou tout de suite « none » / « unavailable » quand la réponse est déjà connue. Le format
        vient de l'extension sous laquelle le document a été lu (`Converted.route_ext`), jamais du `kind` du moteur.
        report["file"] at import and the file job, if any (nothing built): "preparing" with the target format, or at
        once "none" / "unavailable" when the answer is already known. The format comes from the routed extension."""
        ext = (converted.route_ext or "").lower()
        if data is None or not ext:  # texte collé / pasted text
            return {"state": "none", "text_docx": False}, None
        target = samefmt.target_for(ext)
        if target is None:
            return {"state": "none", "text_docx": samefmt.text_docx_offered(ext)}, None

        def unavailable(code: Any) -> tuple[dict, None]:
            code = code if isinstance(code, str) and code in samefmt.REASONS else "file_internal"
            return {"state": "unavailable", "code": code, "text_docx": True}, None

        if target.family not in samefmt.types.ENABLED_FAMILIES:
            return unavailable("file_disabled")
        if not samefmt.engine_supported():
            return unavailable("file_engine_version")
        if target.family in samefmt.SHEET_FAMILIES and converted.capture is None:
            return unavailable(converted.capture_code or "file_incomplete_read")
        if target.family in samefmt.TEXT_FAMILIES and anon is None:
            return unavailable("file_positions")
        try:
            lang = "en" if settings.language == "en" else "fr"
        except Exception:
            lang = "fr"
        job = _FileJob(doc_id, secrets.token_hex(8), ext, lang, protected, data, converted, anon, source=source)
        return {"state": "preparing", "family": target.family, "ext": target.ext, "layout": target.layout,
                "text_docx": False, "job": job.token, "pid": self._pid, "started": self.library.started}, job

    def _enqueue_file(self, job: _FileJob) -> None:
        """Met le travail en file. Chaque travail en attente garde ses octets et sa capture en mémoire : au-delà de
        `MAX_PENDING_FILES`, le fil d'import attend une place (le document est déjà « ready »). Queues the job; each
        pending job holds its bytes and capture in memory: beyond `MAX_PENDING_FILES` the import thread waits for room
        (the document is already "ready")."""
        with self._cond:
            while not self._stop.is_set():
                with self._qlock:
                    if len(self._file_pending) < MAX_PENDING_FILES:
                        break
                self._cond.wait(0.5)
        with self._qlock:
            if self._stop.is_set():  # arrêt en cours : « interrompu » / shutting down: "interrupted"
                job.release()
                return
            self._file_pending[job.doc_id] = job
            self._file_jobs.put(job)

    def _file_live(self, info: dict) -> bool:
        """Le travail d'un report["file"] « preparing » est vivant : dans ce processus (jeton), ou dans l'autre
        processus encore en vie (pid et heure de création) / the job of a "preparing" report["file"] is alive: in
        this process (token), or in the other process still running (pid and creation time)."""
        token = info.get("job")
        if not isinstance(token, str):
            return False
        with _live_files_lock:
            if token in _live_files:
                return True
        pid, started = info.get("pid"), info.get("started")
        if (not isinstance(pid, int) or isinstance(pid, bool)
                or not (started is None or (isinstance(started, int | float) and not isinstance(started, bool)))):
            return False
        mine = self.library.started
        if pid == self._pid and (started is None or mine is None or abs(float(started) - mine) <= 1.0):
            return False  # ce processus, jeton oublié : arrêté / this process, token gone: stopped
        return process_alive(pid, started)

    def _file_loop(self) -> None:
        """Fil des fichiers dans leur format : un travail à la fois, dans l'ordre / the same-format files worker."""
        while True:
            try:
                job = self._file_jobs.get(timeout=0.5)
            except queue.Empty:
                if self._stop.is_set():
                    break
                continue
            if job is None:
                break
            try:
                if not (job.cancelled or self._stop.is_set()) and self._alive(job.doc_id):
                    self._build_file(job)
            except Exception as exc:  # le fil ne meurt jamais / the worker never dies
                log.error("fichier dans son format en échec / same-format file failed: %s", type(exc).__name__)
            finally:
                with self._qlock:
                    if self._file_pending.get(job.doc_id) is job:
                        del self._file_pending[job.doc_id]
                job.release()
                self._notify()
        with self._qlock:  # travaux restés en file à l'arrêt / jobs still queued at shutdown
            for job in self._file_pending.values():
                job.cancelled = True
                job.release()
            self._file_pending.clear()

    def _build_file(self, job: _FileJob) -> None:
        """Construit le fichier et l'enregistre, si le document existe encore et attend toujours CE travail ; l'issue
        (prêt ou indisponible, avec sa raison) est inscrite au registre. Un échec d'écriture du fichier (disque plein,
        fichier tenu par un antivirus) donne « unavailable » / file_internal, jamais un « preparing » sans travail lu
        ensuite « Gardien a été fermé ». Builds the file and stores it, if the document still exists and still waits
        for THIS job; the outcome is journalled. A failed write gives "unavailable" / file_internal, never a stale
        "preparing"."""
        t0 = time.perf_counter()
        file_info, outcome = self._protect_file(job.data, job.converted, job.anon, job.protected, job.ext, job.lang)
        job.data = None  # construit : les octets d'origine partent / built: the original bytes go
        with self._qlock:  # l'arrêt ou cette construction inscrit l'issue, jamais les deux / shutdown or this build
            if job.cancelled or self._stop.is_set():
                return
            job.storing = True
        doc_id = job.doc_id
        with self._lock(doc_id):
            if not self._alive(doc_id):
                return
            rep = self.library.get_json(doc_id, "report", None)
            current = rep.get("file") if isinstance(rep, dict) else None
            if not isinstance(current, dict) or current.get("state") != "preparing" or current.get("job") != job.token:
                return
            try:
                if outcome is not None and outcome.file is not None:
                    self.library.put_blob(doc_id, "protected_file", outcome.file.data)
                    self.library.put_json(doc_id, "protected_file_map", outcome.file.map)
                else:
                    self.library.delete_blob(doc_id, "protected_file")
                    self.library.delete_blob(doc_id, "protected_file_map")
            except Exception as exc:  # fichier non enregistré : jamais servi / file not stored: never served
                log.warning("fichier dans son format non enregistré / same-format file not stored: %s",
                            type(exc).__name__)
                for kind in ("protected_file", "protected_file_map"):
                    with contextlib.suppress(Exception):
                        self.library.delete_blob(doc_id, kind)
                file_info = {"state": "unavailable", "code": "file_internal", "text_docx": True}
            rep["file"] = file_info
            self.library.put_json(doc_id, "report", rep)
            self.library.update(doc_id)  # l'autre processus voit le changement / the other process sees it
        log.info("fichier dans son format / same-format file: état=%s code=%s", file_info.get("state"),
                 file_info.get("code"))
        self._journal_file(job, file_info, round((time.perf_counter() - t0) * 1000))
        self._publish_doc(doc_id)

    def _journal_file(self, job: _FileJob, info: dict, duration_ms: int | None = None) -> None:
        """Registre : issue du fichier dans son format (famille, extension, état, raison), jamais de contenu / journal:
        outcome of the same-format file (family, extension, state, reason), never any content."""
        target = samefmt.target_for(job.ext)
        self._journal_build(job.doc_id, job.source, getattr(target, "family", None), getattr(target, "ext", None),
                            info, duration_ms)

    def _journal_build(self, doc_id: str, source: str, family: Any, ext: Any, info: dict,
                       duration_ms: int | None = None) -> None:
        details: dict[str, Any] = {"family": family if isinstance(family, str) else None,
                                   "ext": ext if isinstance(ext, str) else None,
                                   "file": info.get("state"), "file_code": info.get("code"),
                                   "duration_ms": duration_ms}
        try:
            self.library.journal("file_build", doc_id=doc_id, source=source,
                                 **{k: v for k, v in details.items() if v is not None})
        except Exception as exc:  # le registre ne fait jamais échouer le fichier / never fails the file
            log.warning("registre du fichier en échec / file journal failed: %s", type(exc).__name__)

    def _settle_interrupted(self, doc_id: str, token: Any, source: str | None = None, *,
                            timeout: float = 0.5) -> bool:
        """Un « preparing » dont le travail n'est plus vivant (Gardien fermé ou arrêté net, session Claude terminée par
        son client pendant la construction) est enregistré « unavailable » / file_interrupted et inscrit au registre,
        une seule fois : le premier qui le constate (l'arrêt de la chaîne, ou une lecture plus tard, dans l'un ou
        l'autre processus) l'écrit, sous le verrou du document pris brièvement (sinon laissé au lecteur suivant).
        Rend True s'il l'a écrit. A "preparing" whose job is no longer alive is stored "unavailable" /
        file_interrupted and journalled once: whoever sees it first writes it, under the document lock taken briefly
        (else left to the next reader). True when it wrote it."""
        try:
            with self.library.lock(doc_id, timeout=timeout):
                row = self.library.get(doc_id)
                rep = self.library.get_json(doc_id, "report", None) if row is not None else None
                current = rep.get("file") if isinstance(rep, dict) else None
                if (doc_id in self._deleted or not isinstance(current, dict) or current.get("state") != "preparing"
                        or current.get("job") != token or self._file_live(current)):
                    return False
                rep["file"] = {"state": "unavailable", "code": "file_interrupted", "text_docx": True}
                self.library.put_json(doc_id, "report", rep)
                self.library.update(doc_id)  # l'autre processus voit le changement / the other process sees it
        except Exception as exc:  # jamais une lecture en échec : le lecteur suivant / never fails a read
            log.info("fichier interrompu non noté / interrupted file not recorded: %s", type(exc).__name__)
            return False
        self._journal_build(doc_id, source or str(row.get("source") or "app"), current.get("family"),
                            current.get("ext"), {"state": "unavailable", "code": "file_interrupted"})
        return True

    @staticmethod
    def _protect_file(data: bytes | None, converted: Converted | None, anon: Any, protected: str, ext: str,
                      lang: str) -> tuple[dict, Any]:
        """Fichier protégé dans le format du document, construit dans le processus isolé (`samefmt.protect`, qui ne
        lève jamais) ; rend (report["file"], issue). Protected same-format file, built in the isolated process;
        returns (report["file"], outcome)."""
        if data is None or converted is None or not ext:
            return {"state": "unavailable", "code": "file_internal", "text_docx": True}, None
        try:
            outcome = samefmt.protect(data, ext, converted=converted, anonymized=anon, protected_md=protected,
                                      lang=lang)
        except Exception as exc:  # protect ne lève jamais ; garde de plus / protect never raises; extra guard
            log.warning("fichier dans son format en échec / same-format file failed: %s", type(exc).__name__)
            return {"state": "unavailable", "code": "file_internal", "text_docx": True}, None
        if outcome.state == "ready" and outcome.file is not None:
            pf = outcome.file
            return {"state": "ready", "v": samefmt.types.FORMAT_VERSION, "family": pf.target.family,
                    "ext": pf.target.ext, "layout": pf.target.layout, "size": len(pf.data),
                    "removed": dict(pf.removed), "checks": dict(pf.checks), "text_docx": False,
                    "ms": outcome.ms}, outcome
        if outcome.state == "unavailable":
            return {"state": "unavailable", "code": outcome.code or "file_internal", "text_docx": True,
                    "ms": outcome.ms}, None
        return {"state": "none", "text_docx": samefmt.text_docx_offered(ext)}, None

    def _fail(self, doc_id: str, error: dict, source: str) -> None:
        if self._update(doc_id, status="error", error=error, progress=None, owner_pid=None) is None:
            return
        self.library.journal("import_error", doc_id=doc_id, source=source, code=str(error.get("code")))
        self.bus.publish("toast", level="error", fr=str(error.get("fr")), en=str(error.get("en")))

    # --- Vues / views ---------------------------------------------------------------------------------------------

    def _analysis_blob(self, doc_id: str) -> dict:
        with self._live_lock:
            live = self._live.get(doc_id)
            if live is not None:
                copy = dict(live)
                copy["results"] = dict(live.get("results") or {})
                return copy
        return self.library.get_json(doc_id, "analysis", None) or {"state": "none", "results": {}}

    def _decisions_blob(self, doc_id: str) -> dict:
        blob = self.library.get_json(doc_id, "decisions", None) or {}
        return {"sections": dict(blob.get("sections") or {}), "final_counts": dict(blob.get("final_counts") or {})}

    @staticmethod
    def _view(section: dict, result: dict | None, decision: dict | None) -> dict:
        if valid_result(result):
            findings = [f for f in result.get("findings") or [] if isinstance(f, dict)]
            level = result.get("level") if result.get("level") in RISKS else _max_level([f["level"]
                                                                                          for f in findings])
            analyzed, ok = True, True
        else:  # pas encore lu, ou lecture en échec : indices lexicaux seulement / unread or failed: cues only
            findings = cue_findings(section.get("cues") or [])
            level = "faible" if findings else None
            analyzed, ok = False, result is None
        decision = decision if isinstance(decision, dict) else {}
        value = decision.get("decision")
        if _reopens(decision, level):
            value = "pending"
        return {
            "id": section["id"], "index": section["index"], "start": section["start"], "end": section["end"],
            "text": section["text"], "heading": section.get("heading"), "page": section.get("page"),
            "level": level, "analyzed": analyzed, "ok": ok, "findings": findings,
            "decision": value if value in DECISIONS else None, "recommended": recommend(level, findings),
            "note": decision.get("note"),
            # C2b : la décision « mask_excerpts » a gagné des extraits depuis le choix de l'utilisateur / the decision
            # gained excerpts since the user chose it (effacé quand l'utilisateur décide à nouveau / cleared on a new
            # user decision).
            "decision_extended": value == "mask_excerpts" and bool(decision.get("extended")),
        }

    def _views(self, doc_id: str, sections: list[dict] | None = None, analysis: dict | None = None,
               decisions: dict | None = None) -> list[dict]:
        sections = sections if sections is not None else (self.library.get_json(doc_id, "sections", []) or [])
        results = (analysis if analysis is not None else self._analysis_blob(doc_id)).get("results") or {}
        chosen = (decisions if decisions is not None else self._decisions_blob(doc_id))["sections"]
        return [self._view(s, results.get(s["id"]), chosen.get(s["id"])) for s in sections]

    @staticmethod
    def _counts(views: list[dict]) -> tuple[int, int]:
        flagged = sum(1 for v in views if v["level"] in FLAGGED)
        pending = sum(1 for v in views if v["recommended"] and v["decision"] in (None, "pending"))
        return flagged, pending

    @staticmethod
    def _risk(views: list[dict]) -> str | None:
        """Niveau du document : None tant qu'aucun passage n'a été lu par le modèle ; jamais « aucun » tant qu'un
        passage reste non lu ou en échec (le niveau connu est alors un minimum). Document level: None until a passage
        was read by the model; never "aucun" while a passage is unread or failed (the known level is then a floor)."""
        if not any(v["analyzed"] for v in views):
            return None
        level = _max_level([v["level"] for v in views if v["level"]])
        if level == "aucun" and not all(v["analyzed"] for v in views):
            return None
        return level

    def _analysis_public(self, doc_id: str, row: dict, blob: dict, sections: list[dict]) -> dict:
        status = row["status"]
        state, _valid, failed, missing = analysis_outcome(sections, blob.get("results") or {}, blob)
        done, total = int(blob.get("done") or 0), int(blob.get("total") or 0)
        if status == "queued":
            state = "queued"
        elif status == "analyzing":
            state = "running"
            progress = row.get("progress") or {}
            if doc_id not in self._live:  # analyse menée par l'autre processus / run by the other process
                done, total = int(progress.get("done") or done), int(progress.get("total") or total)
        if state == "none" and status in ("ready", "analyzed") and not self._analyzer_available():
            state = "unavailable"
        # C8 : {code, fr, en} quand la dernière analyse a échoué sur chaque passage tenté et que les anciens résultats
        # sont gardés ; les autres issues se lisent dans state, failed, missing et cancelled. C8: set when the last
        # analysis failed on every attempted passage while older results are kept; other outcomes are told by
        # state, failed, missing and cancelled.
        error = blob.get("error")
        public_error = None
        if (isinstance(error, dict) and error.get("code") in _PUBLIC_ANALYSIS_ERRORS
                and state not in ("queued", "running")):
            public_error = {"code": str(error["code"]), "fr": str(error.get("fr") or ""),
                            "en": str(error.get("en") or "")}
        return {"state": state, "done": done, "total": total, "started_at": blob.get("started_at"),
                "finished_at": blob.get("finished_at"), "duration_ms": blob.get("duration_ms"),
                "model": blob.get("model"), "prompt_version": blob.get("prompt_version"),
                "failed": failed, "missing": missing, "cancelled": bool(blob.get("cancelled")),
                "error": public_error}

    def detail(self, doc_id: str) -> dict | None:
        """DocumentDetail (§6) / document detail."""
        row = self.library.get_internal(doc_id)
        if row is None:
            return None
        rep = self.library.get_json(doc_id, "report", None) or {}
        engine_report = rep.get("engine") or {}
        sections = self.library.get_json(doc_id, "sections", []) or []
        blob = self._analysis_blob(doc_id)
        decisions = self._decisions_blob(doc_id)
        views = self._views(doc_id, sections, blob, decisions)
        entities = sorted(((str(k), int(v)) for k, v in (engine_report.get("entities") or {}).items()),
                          key=lambda kv: (-kv[1], kv[0]))
        settings = row.get("settings") or {}
        final = self.library.get_text(doc_id, "final_md")
        protected = self.library.get_text(doc_id, "protected_md") or ""
        summary = {k: row[k] for k in ("id", "title", "kind", "source", "created_at", "updated_at", "size_bytes",
                                       "pages", "chars", "status", "risk", "identifiers_masked",
                                       "sensitive_sections", "pending_decisions", "original_available",
                                       "original_expires_at", "error", "progress", "analysis_state")}
        try:
            lang = self._settings().language
        except Exception:
            lang = "fr"
        return {
            **summary,
            "settings": {"mode": settings.get("mode", "fort"), "countries": list(settings.get("countries") or ["FR"])},
            "entities": [{"label": label, "count": count, **describe_tag(label)} for label, count in entities],
            "explain": list(engine_report.get("explain") or []),
            # Notes en clair, aussi pour un document enregistré avant la table / plain notes, older documents too.
            "warnings": list(dict.fromkeys(plain_note(w) for w in rep.get("warnings") or [])),
            # C20 : tableur, sans vue « Original » (faux pour un document enregistré avant ce champ) / spreadsheet,
            # no "Original" view (False for a document stored before this field).
            "tabular": bool(rep.get("tabular")),
            "dropped": {str(k): int(v) for k, v in (rep.get("dropped") or {}).items()},
            "protected_markdown": protected,
            "final_markdown": final,
            "final_counts": decisions["final_counts"] if final is not None else {},
            "sections": views,
            "analysis": self._analysis_public(doc_id, row, blob, sections),
            # Export dans le format du document, sans déchiffrer le fichier ; titre public des noms de fichiers (C10).
            # Same-format export, without decrypting the file; public title of exported file names (C10).
            "file_export": self._file_export(doc_id, row, rep, protected),
            "export_title": self._export_title(self._outbound_title(row, lang), final, decisions, views, lang),
        }

    @staticmethod
    def _outbound_title(row: dict, lang: str) -> str:
        """Titre qui peut sortir de l'application (exports, noms de fichiers, rapport, Claude) : le titre enregistré
        s'il a été vérifié à l'import (`title_state`), sinon le titre neutre (document d'avant cette version, import
        en cours ou en échec). `row` : `Library.get_internal`. Title that may leave the application: the stored one
        when it was checked at import, else the neutral title."""
        if row.get("title_state") in TITLE_STATES:
            return str(row.get("title") or "document")
        return report.neutral_title(lang)

    def _file_export(self, doc_id: str, row: dict, rep: dict, protected: str) -> dict:
        """FileExport (§3) d'après report["file"] et `has_blob`, jamais en déchiffrant le fichier / from report["file"]
        and `has_blob`, never by decrypting the file."""
        text_pdf = bool(protected.strip())
        info = rep.get("file")
        status = row.get("status")

        def out(state: str, *, ext: str | None = None, layout: bool = False, removed: dict | None = None,
                code: str | None = None, text_docx: bool = False) -> dict:
            return {"state": state, "ext": ext, "layout": bool(layout), "removed": removed or {},
                    "reason": samefmt.reason(code) if code else None, "text_docx": bool(text_docx),
                    "text_pdf": text_pdf}

        if not isinstance(info, dict):
            if status in ("converting", "anonymizing", "error") or not rep:
                return out("none")  # pas encore lu (ou en échec) / not read yet (or failed)
            kind = str(row.get("kind") or "").lower()
            if samefmt.target_for("." + kind) is not None:
                return out("unavailable", code="older_document", text_docx=True)
            return out("none", text_docx=kind not in ("txt", "md", ""))
        state = info.get("state")
        if state == "preparing":
            if self._file_live(info):
                return out("preparing", ext=str(info.get("ext") or "") or None, layout=bool(info.get("layout")))
            # Fini entre-temps (relu une fois), sinon interrompu : Gardien fermé / finished meanwhile, else interrupted.
            fresh = (self.library.get_json(doc_id, "report", None) or {}).get("file")
            if isinstance(fresh, dict) and fresh.get("state") != "preparing":
                return self._file_export(doc_id, row, {**rep, "file": fresh}, protected)
            # Noté et inscrit au registre une fois, même si le processus du travail a été tué net / recorded and
            # journalled once, even when the job's process was killed outright.
            self._settle_interrupted(doc_id, info.get("job"), row.get("source"))
            return out("unavailable", code="file_interrupted", text_docx=True)
        if state == "ready":
            if info.get("v") != samefmt.types.FORMAT_VERSION:  # construit par une version antérieure / older build
                return out("unavailable", code="older_document", text_docx=True)
            family = info.get("family") or getattr(samefmt.target_for("." + str(info.get("ext") or "")), "family", "")
            if family and family not in samefmt.types.ENABLED_FAMILIES:
                return out("unavailable", code="file_disabled", text_docx=True)
            if not (self.library.has_blob(doc_id, "protected_file")
                    and self.library.has_blob(doc_id, "protected_file_map")):
                return out("unavailable", code="file_internal", text_docx=True)
            removed = {str(k): int(v) for k, v in (info.get("removed") or {}).items()
                       if k in samefmt.types.REMOVED_KINDS and isinstance(v, int) and v > 0}
            removed.setdefault("properties", 1)
            return out("ready", ext=str(info.get("ext") or "") or None, layout=bool(info.get("layout")),
                       removed=removed)
        if state == "unavailable":
            code = info.get("code")
            return out("unavailable", code=code if isinstance(code, str) else "file_internal", text_docx=True)
        return out("none", text_docx=bool(info.get("text_docx")))

    def _export_title(self, title: str, final: str | None, decisions: dict, views: list[dict], lang: str) -> str:
        """Titre public des noms de fichiers exportés (C10, comme `report.file_name`), avec ce que detail() a déjà lu /
        public title of exported file names, from what detail() already read."""
        if final is None:
            return title
        doc = {"sections": views, "masked_values": self._snapshot_values(decisions, views), "final_markdown": final}
        try:
            return report.Disclosure(doc).title(title, lang)
        except Exception as exc:
            log.warning("titre public illisible / public title unreadable: %s", type(exc).__name__)
            return report.neutral_title(lang)

    def original(self, doc_id: str) -> dict | None:
        """OriginalView, ou None si l'original n'est pas gardé / or None when the original is not kept."""
        row = self.library.get(doc_id)
        if row is None or not row["original_available"]:
            return None
        markdown = self.library.get_text(doc_id, "original_md")
        if markdown is None:
            return None
        spans = self.library.get_json(doc_id, "spans", []) or []
        return {"markdown": markdown, "spans": [{"start": s["start"], "end": s["end"], "tag": s.get("tag"),
                                                 "label": s.get("label")} for s in spans]}

    # --- Analyse / analysis ---------------------------------------------------------------------------------------

    def analyze(self, doc_id: str, section_ids: list[str] | None = None, *, all_sections: bool = False,
                source: str = "app") -> None:
        """Met une analyse en file (FIFO) / queues an analysis job (FIFO).

        Sans `section_ids` ni `all_sections` : reprise, seuls les passages sans résultat valide du modèle sont lus
        (rien à faire : aucun travail). `section_ids` : ces passages ; `all_sections=True` : tous.
        Without `section_ids` or `all_sections`: resume, only passages without a valid model result are read
        (nothing to do: no job). `section_ids`: those passages; `all_sections=True`: every passage.
        """
        with self._lock(doc_id):
            row = self.library.get_internal(doc_id)
            if row is None or doc_id in self._deleted:
                raise _not_found()
            if row["status"] in ("converting", "anonymizing"):
                raise _not_ready()
            if row["status"] == "error":
                raise PipelineError("document_error", "Ce document n’a pas pu être lu", "This document could not "
                                    "be read", 409)
            if not self._analyzer_available():
                raise PipelineError("analyzer_unavailable",
                                    f"IA locale non installée{NNBSP}: installez l’IA locale (Réglages › IA locale)",
                                    "Local AI not installed: install the local AI (Settings › Local AI)", 409)
            sections = self.library.get_json(doc_id, "sections", []) or []
            ids: set[str] = set()
            if section_ids:
                known = {s["id"] for s in sections}
                ids = {sid for sid in section_ids if sid in known}
                if not ids:
                    raise PipelineError("section_not_found", "Passage introuvable", "Passage not found", 404)
            resume = not ids and not all_sections
            with self._qlock:
                queued = self._queued.get(doc_id)
                running = doc_id in self._running
                if queued is not None:  # déjà en file : on élargit / already queued: widen it
                    queued.ids |= ids
                    queued.everything = queued.everything or all_sections
                    queued.resume = queued.resume or resume
                    return
            if not running and row["status"] in ("queued", "analyzing"):
                if not self._orphaned(row, False):
                    raise _analysis_running()  # menée par l'autre processus / run by the other process
                self._recover_row(doc_id)  # laissée par un processus mort / left by a dead process
                row = self.library.get_internal(doc_id) or row
            job = _Job(doc_id, {"ready": "ready", "analyzed": "analyzed",
                                "analyzing": "analyzed"}.get(row["status"], "ready"), source, ids, all_sections,
                       resume)
            results = (self.library.get_json(doc_id, "analysis", None) or {}).get("results") or {}
            total = len(job.targets(sections, results))
            if not running and total == 0:  # tout est déjà lu : rien à reprendre / all read: nothing to resume
                return
            with self._qlock:
                self._queued[doc_id] = job
                self._jobs.put(job)
            if not running:
                self.library.update(doc_id, status="queued", progress={"done": 0, "total": total},
                                    owner_pid=self._pid, cancel_requested=False)
        self._publish_doc(doc_id)

    def cancel_analysis(self, doc_id: str, *, source: str = "app") -> None:
        """Retire de la file ou arrête l'analyse en cours (les passages déjà lus sont gardés) ; une analyse menée par
        l'autre processus reçoit la demande par la base / dequeues or stops; a job run by the other process gets the
        request through the database."""
        if self._cancel_local(doc_id, source=source):
            return
        row = self.library.get_internal(doc_id)
        if row is None or row["status"] not in ("queued", "analyzing"):
            return
        if self._orphaned(row, False):
            self._recover_row(doc_id)
            return
        self._update(doc_id, cancel_requested=True)
        self.library.journal("analyze_cancel", doc_id=doc_id, source=source, remote=True)

    def _cancel_local(self, doc_id: str, *, source: str, journal: bool = True) -> bool:
        with self._qlock:
            job = self._queued.pop(doc_id, None)
            if job is not None:
                job.cancelled = True
            running = self._running.get(doc_id)
            if running is not None:
                running.cancel.set()
        if job is not None and running is None:
            self._update(doc_id, status=job.previous_status, progress=None, owner_pid=None, cancel_requested=False)
            if journal:
                self.library.journal("analyze_cancel", doc_id=doc_id, source=source, queued=True)
        return job is not None or running is not None

    def _remote_cancel(self, doc_id: str) -> bool:
        """Annulation demandée par l'autre processus, ou document effacé / cancel requested elsewhere, or deleted."""
        return self.library.cancel_requested(doc_id) is not False

    def _poll_remote_cancels(self) -> None:
        with self._qlock:
            ids = [*self._queued, *self._running]
        for doc_id in ids:
            if self.library.cancel_requested(doc_id):
                self._cancel_local(doc_id, source="app", journal=False)

    def _analysis_loop(self) -> None:
        while not self._stop.is_set():
            try:
                job = self._jobs.get(timeout=0.5)
            except queue.Empty:
                continue
            if job is None:
                break
            with self._qlock:
                if job.cancelled or self._queued.get(job.doc_id) is not job:
                    continue
                del self._queued[job.doc_id]
                self._running[job.doc_id] = job
            try:
                flag = self.library.cancel_requested(job.doc_id)
                if flag is not False:  # effacé, ou annulé ailleurs avant de partir / deleted, or cancelled elsewhere
                    if flag:
                        self._update(job.doc_id, status=job.previous_status, progress=None, owner_pid=None,
                                     cancel_requested=False)
                    continue
                self._run_analysis(job)
            except Exception as exc:
                log.error("analyse en échec / analysis failed: %s", type(exc).__name__)
                try:
                    self._analysis_failed(job, {"code": "analysis_failed", "fr": "L’analyse a échoué",
                                                "en": "The analysis failed"})
                except Exception as again:  # le fil d'analyse ne meurt jamais / the worker never dies
                    log.error(f"analyse{NNBSP}: état non enregistré / state not saved: %s", type(again).__name__)
            finally:
                with self._qlock:
                    self._running.pop(job.doc_id, None)
                with self._live_lock:
                    self._live.pop(job.doc_id, None)
                self._notify()

    def _protected_index(self, doc_id: str) -> _LazyIndex:
        return _LazyIndex(lambda: self.library.get_text(doc_id, "protected_md") or "")

    def _settle(self, doc_id: str, blob: dict, *, sections: list[dict] | None = None,
                **row_fields: Any) -> tuple[str, list[tuple[str, str | None, str | None]],
                                            list[tuple[str, str | None, str | None, int]]]:
        """Sous le verrou du document : enregistre l'issue de l'analyse, rouvre les « keep » dépassés, étend les
        « mask_excerpts » (C2b), recalcule la version finale si besoin, met la ligne à jour. Rend (état, passages
        rouverts [(id, ancien, nouveau niveau)], décisions étendues [(id, niveau de la décision, niveau, ajoutés)]).
        Under the document lock: stores the outcome, reopens outgrown "keep" decisions, extends "mask_excerpts"
        decisions (C2b), rebuilds the final version if needed, updates the row. Returns (state, reopened, extended)."""
        sections = sections if sections is not None else (self.library.get_json(doc_id, "sections", []) or [])
        results = blob.get("results") or {}
        state, valid, failed, missing = analysis_outcome(sections, results, blob)
        blob["state"], blob["failed"], blob["missing"] = state, failed, missing
        self.library.put_json(doc_id, "analysis", blob)
        decisions = self._decisions_blob(doc_id)
        views = self._views(doc_id, sections, blob, decisions)
        reopened = self._settle_reopened(decisions, views)
        extended = self._extend_decisions(decisions, sections, views, self._protected_index(doc_id))
        if reopened or extended or any(isinstance(d, dict) and d.get("decision") in ("mask_excerpts", "mask_section",
                                                                                     "keep")
                                       for d in decisions["sections"].values()):
            self._rebuild_final(doc_id, views, decisions, sections=sections)
        flagged, pending = self._counts(views)
        fields: dict[str, Any] = {"status": "analyzed" if valid else "ready", "progress": None,
                                  "risk": self._risk(views), "sensitive_sections": flagged,
                                  "pending_decisions": pending, "owner_pid": None, "analysis_state": state}
        fields.update(row_fields)
        self.library.update(doc_id, **fields)
        return state, reopened, extended

    @staticmethod
    def _extend_decisions(decisions: dict, sections: list[dict], views: list[dict],
                          index: _LazyIndex) -> list[tuple[str, str | None, str | None, int]]:
        """Contrat C2b : une décision « mask_excerpts » ne fait que grandir. Chaque extrait vérifié de la vue actuelle
        (modèle ou indice) que son instantané ne couvre pas y est ajouté avec ses positions ; rien n'est retiré, la
        décision reste « mask_excerpts » (jamais « pending », qui démasquerait l'indice) et note `extended`. Les
        décisions d'avant le schéma 2 (sans instantané) sont figées ailleurs sur la vue actuelle. Rend [(passage,
        niveau au moment de la décision, niveau actuel, extraits ajoutés)].
        C2b: a "mask_excerpts" decision only grows: every verified excerpt of the current view that its snapshot lacks
        is added with its offsets; nothing is removed; the decision stays (never "pending", which would unmask the
        cue) and records `extended`. Returns [(passage, level when decided, current level, excerpts added)]."""
        by_section = {s["id"]: s for s in sections}
        out: list[tuple[str, str | None, str | None, int]] = []
        for view in views:
            record = decisions["sections"].get(view["id"])
            section = by_section.get(view["id"])
            if (section is None or not isinstance(record, dict) or record.get("decision") != "mask_excerpts"
                    or not isinstance(record.get("excerpts"), list)):
                continue
            added = masking.extend_snapshot(index.get, section, record["excerpts"], view["findings"])
            if added:
                record["excerpts"] = [*record["excerpts"], *added]
                record["extended"] = True
                out.append((view["id"], record.get("level"), view["level"], len(added)))
        return out

    def _extend_running(self, doc_id: str, sections: list[dict], source: str) -> dict | None:
        """C2b pendant l'analyse : dès qu'un résultat arrive, les décisions « mask_excerpts » (prises ici ou par
        l'autre processus) gagnent les extraits vérifiés nouveaux et la version finale est recalculée sans attendre la
        fin de l'analyse (`sections` : les passages, qui ne changent plus après l'import). Rend les décisions par
        passage, ou None si le document n'existe plus.
        C2b during the analysis: as soon as a result arrives, "mask_excerpts" decisions (taken here or by the other
        process) gain the new verified excerpts and the final version is rebuilt without waiting for the end."""
        with self._lock(doc_id):
            if not self._alive(doc_id):
                return None
            decisions = self._decisions_blob(doc_id)
            views = self._views(doc_id, sections, None, decisions)  # résultats en cours / live results
            extended = self._extend_decisions(decisions, sections, views, self._protected_index(doc_id))
            if extended:
                self._rebuild_final(doc_id, views, decisions, sections=sections)
        if extended:
            self._journal_changes(doc_id, [], extended, source)
            self._publish_doc(doc_id)
        return decisions["sections"]

    def _follow_decisions(self, doc_id: str, sections: list[dict], source: str, seen: dict | None, *,
                          arrived: bool) -> tuple[dict, dict | None]:
        """C2b pendant l'analyse (K1) : à chaque résultat (`arrived`) ou, au plus tard `DECISION_WATCH_S` après un
        changement, dès que les décisions enregistrées diffèrent de celles vues en dernier (`seen` ; une décision prise
        par l'autre processus sur un passage déjà lu ici mais pas encore enregistré n'a qu'un instantané d'indices),
        les décisions « mask_excerpts » gagnent les extraits vérifiés de chaque passage déjà reçu (`_extend_running`).
        Rend (décisions actuelles, décisions vues) ; une extension en échec rend None comme décisions vues, donc elle
        est retentée au tour suivant.
        C2b during the analysis: on every result or, at most `DECISION_WATCH_S` after a change, as soon as the stored
        decisions differ from the ones last seen (a decision the other process took on a passage read here but not
        yet stored only has a cue snapshot), "mask_excerpts" decisions gain the verified excerpts of every passage
        already received. Returns (current decisions, decisions seen); a failed extension returns None as seen, so it
        is retried at the next tick."""
        chosen: dict = dict(seen or {})
        try:  # refait par _settle à la fin / redone at the end
            chosen = self._decisions_blob(doc_id)["sections"]
            if not (arrived or chosen != seen) or not any(isinstance(d, dict) and d.get("decision") == "mask_excerpts"
                                                          for d in chosen.values()):
                return chosen, chosen
            extended = self._extend_running(doc_id, sections, source)
        except Exception as exc:  # jamais l'analyse arrêtée pour autant / never stops the analysis
            log.warning("extension des décisions reportée / decision extension deferred: %s", type(exc).__name__)
            return chosen, None
        if extended is None:  # document effacé / deleted
            return chosen, chosen
        return extended, extended

    @staticmethod
    def _settle_reopened(decisions: dict, views: list[dict]) -> list[tuple[str, str | None, str | None]]:
        out: list[tuple[str, str | None, str | None]] = []
        stamp = now_iso()
        for view in views:
            record = decisions["sections"].get(view["id"])
            if isinstance(record, dict) and _reopens(record, view["level"]):
                out.append((view["id"], record.get("level"), view["level"]))
                decisions["sections"][view["id"]] = {"decision": "pending", "note": record.get("note"),
                                                     "at": stamp, "reopened": True}
        return out

    def _journal_changes(self, doc_id: str, reopened: list[tuple[str, str | None, str | None]],
                         extended: list[tuple[str, str | None, str | None, int]], source: str) -> None:
        """Registre des décisions changées par une analyse (contrats C2 et C2b) / journal of decisions changed by an
        analysis: decision_reopened {section, decision, level_before, level}, decision_extended {section,
        level_before, level, added}."""
        for sid, old, new in reopened:
            self.library.journal("decision_reopened", doc_id=doc_id, source=source, section=sid, decision="keep",
                                 level_before=old or "aucun", level=new or "aucun")
        for sid, old, new, added in extended:
            self.library.journal("decision_extended", doc_id=doc_id, source=source, section=sid,
                                 level_before=old or "aucun", level=new or "aucun", added=int(added))

    def _analysis_failed(self, job: _Job, error: dict) -> None:
        """Lecture qui n'a pas eu lieu ou a échoué en entier. Registre (contrat C17 b) : analyze_done {state, code,
        kept}, `kept` = passages du document qui gardent un résultat valide enregistré (0 : rien d'obtenu avant).
        A run that did not happen or failed whole. Journal (C17 b): analyze_done {state, code, kept}, `kept` = the
        document's passages that keep a valid stored result (0: nothing obtained before)."""
        doc_id = job.doc_id
        with self._lock(doc_id):
            if not self._alive(doc_id):
                return
            with self._live_lock:
                blob = self._live.pop(doc_id, None)
            blob = blob or self.library.get_json(doc_id, "analysis", None) or {}
            blob.setdefault("results", {})
            blob["error"], blob["finished_at"] = error, blob.get("finished_at") or now_iso()
            with self._qlock:
                follow_up = self._queued.get(doc_id)
            fields: dict[str, Any] = {"cancel_requested": False}
            if follow_up is not None:
                fields.update(status="queued", owner_pid=self._pid)
            sections = self.library.get_json(doc_id, "sections", []) or []
            state, reopened, extended = self._settle(doc_id, blob, sections=sections, **fields)
            results = blob.get("results") or {}
            kept = sum(1 for s in sections if valid_result(results.get(str(s["id"]))))
            if follow_up is not None:
                follow_up.previous_status = "analyzed" if state in ("done", "partial") else "ready"
        self.library.journal("analyze_done", doc_id=doc_id, source=job.source, state=state,
                             code=str(error.get("code")), kept=kept)
        self._journal_changes(doc_id, reopened, extended, job.source)
        self._publish_doc(doc_id)
        self.bus.publish("toast", level="error", fr=error["fr"], en=error["en"])

    def _analyze_one(self, analyzer: RiskAnalyzer, section: dict) -> dict:
        cues = [taxonomy.Cue(c["code"], int(c["start"]), int(c["end"]), c["text"]) for c in section.get("cues") or []]
        t0 = time.perf_counter()

        def failure(code: Any) -> dict:  # jamais « aucun » : indices lexicaux seulement (vue) / cues only (view)
            return {"level": None, "findings": [], "ok": False, "error": str(code or "analysis_failed")[:120],
                    "duration_ms": round((time.perf_counter() - t0) * 1000)}

        try:
            result = analyzer.analyze_section(section["id"], section["text"], cues=cues)
        except Exception as exc:  # repli sur les indices (§5.2, point 1) / fall back to cues
            log.warning("passage non analysé / section not analysed: %s", type(exc).__name__)
            return failure("analysis_failed")
        if not bool(_get(result, "ok", True)):
            return failure(_get(result, "error"))
        findings = [d for d in (_finding_dict(f) for f in _get(result, "findings", None) or []) if d is not None]
        level = _get(result, "level")
        if level not in RISKS:
            level = _max_level([f["level"] for f in findings])
        duration = _get(result, "duration_ms")
        return {"level": level, "findings": findings, "ok": True, "error": None,
                "duration_ms": int(duration) if isinstance(duration, int | float) else
                round((time.perf_counter() - t0) * 1000)}

    def _persist_live(self, doc_id: str, live: dict) -> None:
        with self._lock(doc_id):
            if self._alive(doc_id):
                with self._live_lock:
                    copy = dict(live)
                    copy["results"] = dict(live.get("results") or {})
                self.library.put_json(doc_id, "analysis", copy)
                self.library.update(doc_id, progress={"done": copy["done"], "total": copy["total"]})

    def _run_analysis(self, job: _Job) -> None:
        doc_id = job.doc_id
        analyzer = self._analyzer()
        if analyzer is None or not self._analyzer_available():
            self._analysis_failed(job, {"code": "analyzer_unavailable", "fr": "IA locale indisponible",
                                        "en": "Local AI unavailable"})
            return
        if not self._alive(doc_id):
            return
        try:
            info = dict(analyzer.info() or {})
        except Exception:
            info = {}
        with self._lock(doc_id):
            if not self._alive(doc_id):
                return
            sections = self.library.get_json(doc_id, "sections", []) or []
            previous = self.library.get_json(doc_id, "analysis", None) or {}
            results: dict = dict(previous.get("results") or {})
            # Décisions d'avant le schéma 2 figées sur ce qu'elles masquent avant toute nouvelle lecture.
            # Decisions from before schema 2 frozen on what they mask before any new reading.
            decisions = self._decisions_blob(doc_id)
            if decisions["sections"]:
                views = self._views(doc_id, sections, {"results": results}, decisions)
                if self._freeze_legacy(decisions, sections, views, self._protected_index(doc_id)):
                    self.library.put_json(doc_id, "decisions", decisions)
            targets = job.targets(sections, results)
            if not targets:  # rien à lire (déjà fait entre-temps) / nothing left to read
                with self._qlock:
                    follow_up = self._queued.get(doc_id)
                fields: dict[str, Any] = {"cancel_requested": False}
                if follow_up is not None:
                    fields.update(status="queued", owner_pid=self._pid)
                previous.setdefault("results", results)
                _state, reopened, extended = self._settle(doc_id, previous, sections=sections, **fields)
            else:
                live = {"state": "running", "done": 0, "total": len(targets), "started_at": now_iso(),
                        "finished_at": None, "duration_ms": None, "error": None, "cancelled": False,
                        "interrupted": False, "results": results,
                        "model": info.get("model"), "model_key": info.get("model_key"),
                        "model_sha256": info.get("model_sha256"),
                        "prompt_version": info.get("prompt_version"),
                        "taxonomy_version": info.get("taxonomy_version"), "fork_commit": info.get("fork_commit")}
                with self._live_lock:
                    self._live[doc_id] = live
                self.library.put_json(doc_id, "analysis", live)
                self.library.update(doc_id, status="analyzing", progress={"done": 0, "total": len(targets)},
                                    owner_pid=self._pid)
        if not targets:
            self._journal_changes(doc_id, reopened, extended, job.source)
            self._publish_doc(doc_id)
            return
        t0 = time.perf_counter()
        self._publish_doc(doc_id)
        self.library.journal("analyze_start", doc_id=doc_id, source=job.source, sections=len(targets),
                             model=str(info.get("model") or "") or None,
                             prompt_version=str(info.get("prompt_version") or "") or None)
        self.bus.publish("analysis.progress", document_id=doc_id, done=0, total=len(targets))
        try:
            parallel = max(1, min(8, int(analyzer.parallelism)))
        except Exception:
            parallel = 1
        failures = 0
        attempted: list[str] = []  # passages lus dans cette analyse (C8, C17 a) / passages read in this run
        last_persist = time.monotonic()
        pending = iter(targets)
        seen: dict | None = None  # décisions vues en dernier (K1) / decisions last seen
        with ThreadPoolExecutor(max_workers=parallel, thread_name_prefix="gardien-section") as pool:
            futures: dict[Future, dict] = {}

            def submit_next() -> None:
                if job.cancel.is_set() or self._stop.is_set() or doc_id in self._deleted:
                    return
                if self._remote_cancel(doc_id):  # demandée par l'autre processus, ou effacé / elsewhere or deleted
                    job.cancel.set()
                    return
                section = next(pending, None)
                if section is not None:
                    futures[pool.submit(self._analyze_one, analyzer, section)] = section

            for _ in range(parallel):
                submit_next()
            while futures:
                done, _ = wait(list(futures), timeout=DECISION_WATCH_S, return_when=FIRST_COMPLETED)
                if not done and doc_id not in self._deleted:
                    # Aucun résultat pendant ce tour : une décision prise entre-temps (ici ou par l'autre processus)
                    # est étendue aux passages déjà reçus. No result this tick: a decision taken meanwhile (here or
                    # by the other process) is extended to the passages already received.
                    _chosen, seen = self._follow_decisions(doc_id, sections, job.source, seen, arrived=False)
                for fut in done:
                    section = futures.pop(fut)
                    result = fut.result()
                    failures += 0 if result["ok"] else 1
                    attempted.append(str(section["id"]))
                    with self._live_lock:
                        # Un résultat valide n'est jamais remplacé par un échec / a valid result is never replaced
                        # by a failure.
                        if result["ok"] or not valid_result(results.get(section["id"])):
                            results[section["id"]] = result
                        live["done"] += 1
                        current = results.get(section["id"])
                    if doc_id in self._deleted:
                        continue
                    # C2b sans attendre : chaque passage déjà reçu / at once: every passage already received.
                    chosen, seen = self._follow_decisions(doc_id, sections, job.source, seen, arrived=True)
                    self.bus.publish("section.analyzed", document_id=doc_id,
                                     section=self._view(section, current, chosen.get(section["id"])))
                    self.bus.publish("analysis.progress", document_id=doc_id, done=live["done"], total=live["total"])
                    if time.monotonic() - last_persist >= PERSIST_INTERVAL_S:
                        self._persist_live(doc_id, live)
                        last_persist = time.monotonic()
                    submit_next()
        incomplete = live["done"] < live["total"]
        cancelled = job.cancel.is_set() and incomplete
        interrupted = self._stop.is_set() and incomplete and not cancelled
        duration = round((time.perf_counter() - t0) * 1000)
        with self._lock(doc_id):
            if not self._alive(doc_id):
                return
            with self._live_lock:
                live["finished_at"] = now_iso()
                live["duration_ms"] = duration
                live["cancelled"], live["interrupted"] = cancelled, interrupted
                blob = dict(live)
                blob["results"] = dict(results)
            state, _valid, failed, _missing = analysis_outcome(sections, blob["results"], blob)
            # C8 : chaque passage tenté dans cette analyse a échoué, mais chacun garde un résultat valide plus ancien
            # (registre : code « rerun_failed », contrat C17 a, quel que soit l'état final).
            # C8: every passage attempted in this run failed, but each keeps an older valid result (journal: code
            # "rerun_failed", C17 a, whatever the final state).
            rerun_failed = bool(attempted) and failures == len(attempted) and all(
                valid_result(blob["results"].get(sid)) for sid in attempted)
            if interrupted:
                blob["error"] = dict(_INTERRUPTED)
            elif state == "error":
                blob["error"] = {"code": "analysis_failed", "fr": f"Analyse impossible{NNBSP}: indices lexicaux "
                                 "seulement", "en": "Analysis failed: lexical cues only"}
            elif failed:
                blob["error"] = {"code": "sections_failed", "fr": f"Analyse impossible pour {failed} passage(s)"
                                 f"{NNBSP}: indices lexicaux seulement", "en": f"Analysis failed for {failed} "
                                 "passage(s): lexical cues only"}
            elif rerun_failed:
                blob["error"] = dict(_RERUN_FAILED)
            with self._qlock:
                follow_up = self._queued.get(doc_id)
            fields: dict[str, Any] = {"cancel_requested": False}
            if follow_up is not None:  # une nouvelle demande attend déjà / a new request is already waiting
                fields.update(status="queued", owner_pid=self._pid)
            state, reopened, extended = self._settle(doc_id, blob, sections=sections, **fields)
            if follow_up is not None:
                follow_up.previous_status = "analyzed" if state in ("done", "partial") else "ready"
            with self._live_lock:
                self._live.pop(doc_id, None)
        levels: dict[str, int] = {}
        for sid in (s["id"] for s in targets):
            res = results.get(sid)
            if valid_result(res):
                levels[res["level"]] = levels.get(res["level"], 0) + 1
        outcome: dict[str, Any] = {"code": "rerun_failed"} if rerun_failed else {}  # sinon sans code / else no code
        self.library.journal("analyze_done", doc_id=doc_id, source=job.source, state=state,
                             sections=live["done"], total=live["total"], failures=failures, levels=levels,
                             cancelled=cancelled, interrupted=interrupted, duration_ms=duration, **outcome)
        self._journal_changes(doc_id, reopened, extended, job.source)
        self._publish_doc(doc_id)
        if (blob.get("error") or {}).get("code") == "rerun_failed":
            self.bus.publish("toast", level="warning", fr=_RERUN_FAILED["fr"], en=_RERUN_FAILED["en"])

    # --- Décisions / decisions --------------------------------------------------------------------------------

    @staticmethod
    def _record(decision: str, view: dict, note: str | None, stamp: str, index: _LazyIndex,
                section: dict) -> dict:
        """Décision avec l'instantané de ce qu'elle masque et le niveau du passage à cet instant / decision with the
        snapshot of what it masks and the passage level at that time."""
        record: dict[str, Any] = {"decision": decision, "note": note, "at": stamp, "level": view["level"]}
        if decision == "mask_excerpts":
            record["excerpts"] = masking.snapshot_excerpts(index.get(), section, view["findings"])
        elif decision == "mask_section":
            record["label"] = masking.section_label(view["findings"])
        return record

    @staticmethod
    def _freeze_legacy(decisions: dict, sections: list[dict], views: list[dict], index: _LazyIndex) -> bool:
        """Fige les décisions d'avant le schéma 2 sur leur effet actuel / freezes pre-schema-2 decisions."""
        by_section = {s["id"]: s for s in sections}
        by_view = {v["id"]: v for v in views}
        changed = False
        for sid, record in decisions["sections"].items():
            if not isinstance(record, dict) or sid not in by_view:
                continue
            value, view = record.get("decision"), by_view[sid]
            if value == "mask_excerpts" and not isinstance(record.get("excerpts"), list):
                record["excerpts"] = masking.snapshot_excerpts(index.get(), by_section[sid], view["findings"])
                changed = True
            elif value == "mask_section" and "label" not in record:
                record["label"] = masking.section_label(view["findings"])
                changed = True
            elif value == "keep" and "level" not in record:
                record["level"] = view["level"]
                changed = True
        return changed

    def _rebuild_final(self, doc_id: str, views: list[dict], decisions: dict, *, sections: list[dict] | None = None,
                       protected: str | None = None) -> None:
        """Version finale recalculée (pure, déterministe) / recomputed final version (pure, deterministic)."""
        chosen = decisions["sections"]
        if not any(isinstance(d, dict) and d.get("decision") in ("mask_excerpts", "mask_section", "keep")
                   for d in chosen.values()):
            self.library.delete_blob(doc_id, "final_md")
            decisions["final_counts"] = {}
        else:
            protected = protected if protected is not None else (self.library.get_text(doc_id, "protected_md") or "")
            sections = sections if sections is not None else (self.library.get_json(doc_id, "sections", []) or [])
            self._freeze_legacy(decisions, sections, views, _LazyIndex(protected))
            final, counts = masking.build_final(protected, views, chosen)
            self.library.put_blob(doc_id, "final_md", final.encode("utf-8"))
            decisions["final_counts"] = counts
        self.library.put_json(doc_id, "decisions", decisions)

    def _decidable(self, doc_id: str) -> dict:
        summary = self.library.get(doc_id)
        if summary is None or doc_id in self._deleted:
            raise _not_found()
        if summary["status"] in ("converting", "anonymizing", "error"):
            raise _not_ready()
        return summary

    def decide(self, doc_id: str, section_id: str, decision: str, note: str | None = None, *,
               source: str = "app") -> dict:
        """Décision de l'utilisateur pour un passage ; rend le DocumentDetail / user decision; returns the detail.

        La décision fige ce qu'elle masque (extraits vérifiés et leurs positions, ou balise du passage) et le niveau
        du passage ; une nouvelle décision efface la mention `extended` (C2b). Redire « mask_excerpts » sur un passage
        qui l'a déjà garde tout son instantané et y ajoute les extraits de la vue actuelle : rien de masqué ne
        réapparaît (choisir une autre décision repart de zéro).
        The decision freezes what it masks (verified excerpts and offsets, or the passage tag) and the passage level; a
        new decision clears `extended` (C2b). Choosing "mask_excerpts" again keeps the whole snapshot and adds the
        current view's excerpts: nothing masked reappears (another decision starts afresh)."""
        if decision not in DECISIONS:
            raise PipelineError("invalid_decision", "Décision inconnue", "Unknown decision", 400)
        note = (str(note).strip()[:MAX_NOTE] or None) if note is not None else None
        with self._lock(doc_id):
            self._decidable(doc_id)
            sections = self.library.get_json(doc_id, "sections", []) or []
            decisions = self._decisions_blob(doc_id)
            views = {v["id"]: v for v in self._views(doc_id, sections, None, decisions)}
            view = views.get(section_id)
            if view is None:
                raise PipelineError("section_not_found", "Passage introuvable", "Passage not found", 404)
            section = next(s for s in sections if s["id"] == section_id)
            protected = self.library.get_text(doc_id, "protected_md") or ""
            index = _LazyIndex(protected)
            previous = decisions["sections"].get(section_id)
            if (decision == "mask_excerpts" and isinstance(previous, dict)
                    and previous.get("decision") == "mask_excerpts" and isinstance(previous.get("excerpts"), list)):
                kept = [e for e in previous["excerpts"] if isinstance(e, dict)]
                record = {"decision": decision, "note": note, "at": now_iso(), "level": view["level"],
                          "excerpts": kept + masking.extend_snapshot(index.get, section, kept, view["findings"])}
            else:
                record = self._record(decision, view, note, now_iso(), index, section)
            if decision == "mask_excerpts" and not record["excerpts"]:
                raise PipelineError("no_verified_excerpt",
                                    f"Aucun extrait vérifié dans ce passage{NNBSP}: masquez le passage entier",
                                    "No verified excerpt in this passage: mask the whole passage", 409)
            decisions["sections"][section_id] = record
            views[section_id] = {**view, "decision": decision, "note": note}
            ordered = list(views.values())
            self._rebuild_final(doc_id, ordered, decisions, sections=sections, protected=protected)
            flagged, pending = self._counts(ordered)
            self.library.update(doc_id, sensitive_sections=flagged, pending_decisions=pending)
        self.library.journal("decision", doc_id=doc_id, source=source, section=section_id, decision=decision,
                             has_note=bool(note))
        self._publish_doc(doc_id)
        return self.detail(doc_id) or {}

    def apply_recommendations(self, doc_id: str, *, source: str = "app") -> dict:
        """Applique la décision conseillée à chaque passage lu par le modèle et encore sans décision ; refusé pendant
        une analyse (409 « analysis_running »). Applies the recommended decision to every passage read by the model
        and still undecided; refused while an analysis is queued or running."""
        return self.decide_many(doc_id, lambda view: view["recommended"], source=source, mode="recommendations",
                                analyzed_only=True)

    def decide_many(self, doc_id: str, choose: Callable[[dict], str | None], *, source: str = "app",
                    mode: str = "batch", analyzed_only: bool = False) -> dict:
        """Décide en une fois pour chaque passage encore sans décision ; `choose(view)` rend la décision ou None.
        Une décision déjà prise n'est jamais remplacée ; « masquer les extraits » sans extrait vérifié devient
        « masquer le passage » ; refusé pendant une analyse ; `analyzed_only` : passages lus par le modèle seulement.
        Decides in one go for every undecided passage; existing decisions are never replaced; "mask excerpts" without
        a verified excerpt becomes "mask the passage"; refused while an analysis runs; `analyzed_only`: passages read
        by the model only."""
        applied: dict[str, int] = {}
        with self._lock(doc_id):
            summary = self._decidable(doc_id)
            if summary["status"] in ("queued", "analyzing"):
                raise _analysis_running()
            sections = self.library.get_json(doc_id, "sections", []) or []
            by_id = {s["id"]: s for s in sections}
            decisions = self._decisions_blob(doc_id)
            views = self._views(doc_id, sections, None, decisions)
            protected = self.library.get_text(doc_id, "protected_md") or ""
            index = _LazyIndex(protected)
            stamp = now_iso()
            for view in views:
                if view["decision"] not in (None, "pending"):
                    continue
                if analyzed_only and not view["analyzed"]:
                    continue
                rec = choose(view)
                if not rec or rec == "pending":
                    continue
                if rec not in DECISIONS:
                    raise PipelineError("invalid_decision", "Décision inconnue", "Unknown decision", 400)
                if rec == "mask_excerpts" and not masking.section_excerpts(view["findings"]):
                    rec = "mask_section"
                decisions["sections"][view["id"]] = self._record(rec, view, view.get("note"), stamp, index,
                                                                 by_id[view["id"]])
                view["decision"] = rec
                applied[rec] = applied.get(rec, 0) + 1
            if applied:
                self._rebuild_final(doc_id, views, decisions, sections=sections, protected=protected)
                flagged, pending = self._counts(views)
                self.library.update(doc_id, sensitive_sections=flagged, pending_decisions=pending)
        self.library.journal("decision", doc_id=doc_id, source=source, mode=mode, applied=applied)
        self._publish_doc(doc_id)
        return self.detail(doc_id) or {}

    # --- Exports, effacement / exports, deletion ------------------------------------------------------------------

    def _masked_values(self, doc_id: str, detail: dict) -> list[str]:
        """Textes que les décisions masquent (instantanés), pour que le rapport ne les répète pas / texts masked by
        the decisions (snapshots), so that the report never repeats them."""
        if detail.get("final_markdown") is None:
            return []
        return self._snapshot_values(self._decisions_blob(doc_id), detail.get("sections") or [])

    @staticmethod
    def _snapshot_values(decisions: dict, views: list[dict]) -> list[str]:
        by_view = {v["id"]: v for v in views}
        out: set[str] = set()
        for sid, record in decisions["sections"].items():
            if not isinstance(record, dict) or record.get("decision") != "mask_excerpts":
                continue
            if isinstance(record.get("excerpts"), list):
                out.update(str(e["text"]) for e in record["excerpts"] if isinstance(e, dict)
                           and isinstance(e.get("text"), str))
            elif sid in by_view:
                out.update(ex for _code, ex in masking.section_excerpts(by_view[sid]["findings"]))
        return sorted(out)

    def public_title(self, doc_id: str, lang: str = "en") -> str:
        """Contrat C10 : titre du document tel que le rapport le montre (`report.Disclosure` avec les instantanés des
        décisions) : « document » quand le titre (souvent un nom de fichier) répète un texte que la version finale
        masque ; sinon le titre enregistré. Lève « not_found » (404) si le document n'existe pas.
        C10: the document title as the report shows it (`report.Disclosure` with the decision snapshots): "document"
        when the title (often a file name) repeats a text masked in the final version; else the stored title."""
        titles = self.public_titles([doc_id], lang)
        if doc_id not in titles:
            raise _not_found()
        return titles[doc_id]

    def public_titles(self, doc_ids: Iterable[str], lang: str = "en") -> dict[str, str]:
        """`public_title` de plusieurs documents, pour une liste (100 au plus côté MCP) : un document sans version
        finale (aucune décision, rien de masqué) ne coûte que la lecture de sa ligne ; les autres ne replient leur
        version finale que si le titre contient un texte cité du document. Les documents absents sont omis. Si le
        contenu d'un document est illisible, son titre devient « document » (jamais un texte peut-être masqué).
        `public_title` of several documents, for a list: a document without a final version costs one row read; the
        others fold their final version only when the title contains a quoted text. Missing documents are omitted;
        an unreadable document gets "document" (never a possibly masked text)."""
        out: dict[str, str] = {}
        for doc_id in doc_ids:
            if not isinstance(doc_id, str) or doc_id in out or doc_id in self._deleted:
                continue
            summary = self.library.get_internal(doc_id)
            if summary is None:
                continue
            if summary.get("title_state") not in TITLE_STATES:  # jamais vérifié / never checked
                out[doc_id] = report.neutral_title(lang)
                continue
            title = str(summary.get("title") or "document")
            try:
                out[doc_id] = self._public_title(doc_id, title, lang)
            except Exception as exc:
                log.warning("titre public illisible / public title unreadable: %s", type(exc).__name__)
                out[doc_id] = report.neutral_title(lang)
        return out

    def _public_title(self, doc_id: str, title: str, lang: str) -> str:
        """`report.Disclosure(...).title` du document exporté, lu au plus juste : sans version finale, le titre tel
        quel ; un texte figé par une décision dans le titre suffit (sans lire les passages) ; la version finale n'est
        lue que si le titre contient un texte cité du document. Same answer as the export's title, reading the least:
        no final version, the title as is; a snapshot text in the title is enough; the final version is read only
        when the title contains a quoted text of the document."""
        if not self.library.has_blob(doc_id, "final_md"):
            return title  # aucune décision : le rapport dit le titre tel quel / no decision: the title as it is
        decisions = self._decisions_blob(doc_id)
        snapshots = self._snapshot_values(decisions, [])  # instantanés seuls / snapshots only
        hay = masking.free_text_key(title)
        if any(masking.key_has_value(hay, v) for v in snapshots):
            return report.neutral_title(lang)
        sections = self.library.get_json(doc_id, "sections", []) or []
        views = self._views(doc_id, sections, None, decisions)
        doc = {"sections": views, "masked_values": self._snapshot_values(decisions, views)}
        # Version finale effacée entre-temps : vide, donc aucun texte cité n'y est en clair (titre neutre au besoin).
        # Final version removed meanwhile: empty, so no quoted text is in clear (neutral title when needed).
        return report.Disclosure(doc, load_final=lambda: self.library.get_text(doc_id, "final_md") or "").title(
            title, lang)

    def export(self, doc_id: str, fmt: str, *, source: str = "app") -> tuple[bytes, str, str]:
        """(données, nom, type MIME) ; jamais l'original / (data, name, MIME type); never the original.

        Formats : `report.EXPORT_FORMATS`. « file » : le fichier protégé dans le format du document, ou sa version
        finale refaite d'après les décisions (`_export_file`) ; « docx » et « pdf » : Word et PDF en texte seul de la
        version finale, sinon protégée. "file": the protected same-format file, or its final version rebuilt from the
        decisions; "docx" and "pdf": text-only Word and PDF of the final version, else the protected one."""
        if fmt not in report.EXPORT_FORMATS:
            raise PipelineError("invalid_format", "Format d’export inconnu", "Unknown export format", 400)
        if fmt == "file":
            return self._export_file(doc_id, source)
        detail = self.detail(doc_id)
        if detail is None:
            raise _not_found()
        if detail["status"] in ("converting", "anonymizing", "error"):
            raise _not_ready()
        row = self.library.get_internal(doc_id) or {}
        blob = self._analysis_blob(doc_id)
        versions = {"app": __version__, **self.engine.versions(), "model": blob.get("model"),
                    "model_sha256": blob.get("model_sha256"), "prompt_version": blob.get("prompt_version"),
                    "taxonomy_version": blob.get("taxonomy_version") or taxonomy.TAXONOMY_VERSION,
                    "fork_commit": blob.get("fork_commit") or config.LLAMA_FORK_COMMIT}
        versions["model_file"] = blob.get("model")
        model_key = blob.get("model_key") or blob.get("model")
        if isinstance(model_key, str) and model_key in config.MODELS:  # clé du catalogue / catalogue key
            versions["model_file"] = config.MODELS[model_key].file
            versions["model_sha256"] = versions["model_sha256"] or config.MODELS[model_key].sha256
        try:
            lang = self._settings().language
        except Exception:
            lang = "fr"
        doc = {**detail, "protection": row.get("settings") or {}, "versions": versions, "generated_at": now_iso(),
               "masked_values": self._masked_values(doc_id, detail), "title": self._outbound_title(row, lang)}
        try:
            out = report.export(doc, fmt, lang=lang)  # type: ignore[arg-type]
        except PipelineError:
            raise
        except Exception as exc:
            if fmt == "docx":
                log.warning("export Word en échec / Word export failed: %s", type(exc).__name__)
                raise _docx_failed(exc) from None
            if fmt == "pdf":
                log.warning("export PDF en échec / PDF export failed: %s", type(exc).__name__)
                raise _pdf_failed(exc) from None
            raise
        self.library.journal("export", doc_id=doc_id, source=source, format=fmt,
                             final=detail["final_markdown"] is not None)
        return out

    def _export_file(self, doc_id: str, source: str) -> tuple[bytes, str, str]:
        """Le fichier protégé dans le format du document, ou sa version finale (contrat §2.6). Tout est lu sous le
        verrou du document, le processus isolé travaille hors du verrou. The protected same-format file, or its final
        version. Everything is read under the document lock; the isolated process works outside it."""
        with self._lock(doc_id):
            row = self.library.get_internal(doc_id)
            if row is None or doc_id in self._deleted:
                raise _not_found()
            if row["status"] in ("converting", "anonymizing", "error"):
                raise _not_ready()
            rep = self.library.get_json(doc_id, "report", None) or {}
            info = rep.get("file")
            if not isinstance(info, dict):
                kind = str(row.get("kind") or "").lower()
                raise _file_unavailable("older_document" if samefmt.target_for("." + kind) else "file_not_supported")
            if info.get("state") == "preparing":  # travail vivant, ou Gardien fermé / live job, or Gardien closed
                if self._file_live(info):
                    raise _file_preparing()
                raise _file_unavailable("file_interrupted")
            if info.get("state") != "ready":
                code = info.get("code") if info.get("state") == "unavailable" else "file_not_supported"
                raise _file_unavailable(code if isinstance(code, str) else "file_internal")
            if info.get("v") != samefmt.types.FORMAT_VERSION:  # construit par une version antérieure / older build
                raise _file_unavailable("older_document")
            if not self.library.has_blob(doc_id, "protected_file"):
                raise _file_unavailable("file_internal")
            data = self.library.get_blob(doc_id, "protected_file")
            file_map = self.library.get_json(doc_id, "protected_file_map", None)
            protected = self.library.get_text(doc_id, "protected_md") or ""
            sections = self.library.get_json(doc_id, "sections", []) or []
            analysis = self._analysis_blob(doc_id)
            decisions = self._decisions_blob(doc_id)
            final = self.library.get_text(doc_id, "final_md")
            views = self._views(doc_id, sections, analysis, decisions)
        try:
            lang = self._settings().language
        except Exception:
            lang = "fr"
        title = self._outbound_title(row, lang)
        if data is None or not isinstance(file_map, dict):
            raise _file_unavailable("file_internal")
        if file_map.get("v") != samefmt.types.FORMAT_VERSION:  # jamais servi tel quel / never served as is
            raise _file_unavailable("older_document")
        ext = str(info.get("ext") or file_map.get("ext") or "")
        if ext not in samefmt.MIME:
            raise _file_unavailable("file_internal")
        if final is None:
            out = data  # aucune décision : le fichier protégé tel quel / no decision: the protected file as is
        else:
            plan = masking.final_plan(protected, views, decisions["sections"])
            if plan.text != final:
                # Version finale d'une ancienne version, ou décision prise entre-temps : refaite, puis relue.
                # Final version from an older release, or a decision taken meanwhile: rebuilt, then re-read.
                with self._lock(doc_id):
                    if self.library.get(doc_id) is None or doc_id in self._deleted:
                        raise _not_found()
                    fresh = self._decisions_blob(doc_id)
                    current = self._views(doc_id, None, None, fresh)
                    self._rebuild_final(doc_id, current, fresh)
                    counts = self._counts(current)
                    self.library.update(doc_id, sensitive_sections=counts[0], pending_decisions=counts[1])
                self._publish_doc(doc_id)
                log.info("version finale refaite pour l’export du fichier / file export: final version rebuilt")
                raise _final_changed()
            ops = [(op.start, op.end, op.tag, op.kind) for op in plan.ops]
            try:
                out = samefmt.finalize(data, file_map, protected_md=protected, final_md=final, ops=ops,
                                       excerpts=self._snapshot_values(decisions, views))
            except samefmt.SamefmtError as exc:
                log.info("export du fichier refusé / file export refused: code=%s", exc.code)
                raise _file_final_failed(exc.code) from None
            except Exception as exc:
                log.warning("export du fichier en échec / file export failed: %s", type(exc).__name__)
                raise _file_final_failed("file_internal") from None
        doc = {"title": title, "final_markdown": final, "sections": views,
               "masked_values": self._snapshot_values(decisions, views)}
        name = report.file_name(doc, ext, lang, final=final is not None)
        self.library.journal("export", doc_id=doc_id, source=source, format="file", ext=ext,
                             final=final is not None)
        return bytes(out), name, _file_mime(ext, file_map)

    def public_passages(self, doc_id: str, *, lang: str = "en") -> list[dict]:
        """Passages signalés tels que le rapport peut les dire : rien de ce que la version finale masque (extraits,
        titres, raisons, notes) ; pour l'évaluation rendue à Claude. Flagged passages as the report may tell them:
        nothing the final version masks; for the assessment returned to Claude."""
        detail = self.detail(doc_id)
        if detail is None:
            raise _not_found()
        doc = {**detail, "masked_values": self._masked_values(doc_id, detail)}
        return report.report_data(doc, lang)["passages"]

    def delete(self, doc_id: str, *, source: str = "app") -> None:
        """Efface un document (ligne d'abord, puis fichiers réécrits et supprimés, sous le verrou du document) /
        erases a document (row first, then files overwritten and removed, under the document lock)."""
        with self._qlock:
            job = self._queued.pop(doc_id, None)
            if job is not None:
                job.cancelled = True
            running = self._running.get(doc_id)
            if running is not None:
                running.cancel.set()
            self._cancel_file(doc_id)
        with self._lock(doc_id):
            if self.library.get(doc_id) is None:
                raise _not_found()
            self._deleted.add(doc_id)
            with self._live_lock:
                self._live.pop(doc_id, None)
            self.library.delete(doc_id)
        self.library.journal("delete", doc_id=doc_id, source=source)
        self.bus.publish("document.deleted", id=doc_id)
        self._notify()

    def _cancel_file(self, doc_id: str) -> None:
        """Sous `_qlock` : le fichier en préparation de ce document est abandonné, ses octets oubliés tout de suite
        (une construction en cours finit, puis n'enregistre rien) / under `_qlock`: the document's pending file is
        dropped and its bytes released at once (a running build finishes, then stores nothing)."""
        file_job = self._file_pending.get(doc_id)
        if file_job is not None:
            file_job.cancelled = True
            file_job.release()

    def delete_all(self, *, source: str = "app") -> int:
        """« Tout effacer » : tous les documents (le registre, sans contenu, est gardé) / erase every document."""
        ids = self.library.ids()
        with self._qlock:
            for job in self._queued.values():
                job.cancelled = True
            self._queued.clear()
            for job in self._running.values():
                job.cancel.set()
            for doc_id in list(self._file_pending):
                self._cancel_file(doc_id)
        for doc_id in ids:
            with self._lock(doc_id):
                self._deleted.add(doc_id)
                with self._live_lock:
                    self._live.pop(doc_id, None)
        count = self.library.purge_all()
        self.library.journal("purge_all", source=source, count=count)
        for doc_id in ids:
            self.bus.publish("document.deleted", id=doc_id)
        self._notify()
        return count

    # --- Attente (MCP), maintenance, arrêt / waiting, maintenance, shutdown --------------------------------------

    def _reached(self, summary: dict, until: str) -> bool:
        status = summary["status"]
        if until == "ready":
            return status in _READY_OR_LATER
        if status == "error":
            return True
        if until == "file":  # prêt, et le fichier dans son format n'est plus en préparation / file no longer prepared
            if status not in _READY_OR_LATER:
                return False
            info = (self.library.get_json(summary["id"], "report", None) or {}).get("file")
            return not (isinstance(info, dict) and info.get("state") == "preparing" and self._file_live(info))
        doc_id = summary["id"]
        with self._qlock:
            busy = doc_id in self._queued or doc_id in self._running
        if busy or doc_id in self._auto_pending:
            return False
        if status == "analyzed":
            return True
        return status == "ready" and doc_id not in self._imports

    def file_preparing(self, doc_id: str) -> bool:
        """Le fichier dans son format de ce document est encore en préparation par un travail vivant / the document's
        same-format file is still being prepared by a live job."""
        info = (self.library.get_json(doc_id, "report", None) or {}).get("file")
        return isinstance(info, dict) and info.get("state") == "preparing" and self._file_live(info)

    def drain_files(self, timeout: float) -> bool:
        """Attend (au plus `timeout` secondes) que les fichiers en préparation dans ce processus soient finis ; rend
        True s'il n'en reste aucun. Pour le serveur MCP : la fin d'une session Claude n'abandonne pas le fichier d'un
        document que Claude vient d'ajouter. Waits (at most `timeout` seconds) for this process's files being prepared;
        True when none is left. For the MCP server: the end of a Claude session does not drop the file of a document
        Claude just added."""
        deadline = time.monotonic() + max(0.0, float(timeout))
        with self._cond:
            while True:
                with self._qlock:
                    pending = bool(self._file_pending)
                # Un import en cours mettra bientôt son fichier en file / a running import will queue its file soon.
                if not pending and all(f.done() for f in list(self._imports.values())):
                    return True
                left = deadline - time.monotonic()
                if left <= 0 or not self._file_worker.is_alive():
                    return False
                self._cond.wait(min(left, 0.5))

    def wait(self, doc_id: str, *, until: Literal["ready", "analyzed", "file"], timeout: float) -> dict:
        """Attend l'état voulu (ou la fin du délai) et rend le résumé ; « file » : prêt et le fichier dans son format
        construit (ou refusé, ou interrompu) / waits for the state (or the timeout) and returns the summary; "file":
        ready and the same-format file built (or refused, or interrupted)."""
        deadline = time.monotonic() + max(0.0, float(timeout))
        with self._cond:
            while True:
                summary = self.library.get(doc_id)
                if summary is None:
                    raise _not_found()
                if self._reached(summary, until):
                    return summary
                left = deadline - time.monotonic()
                if left <= 0:
                    return summary
                self._cond.wait(min(left, 0.5))

    def purge_expired(self) -> int:
        """Efface les originaux échus (au démarrage puis toutes les heures) / erases expired originals."""
        ids = self.library.expired_originals()
        purged = 0
        for doc_id in ids:
            with self._lock(doc_id):
                if self.library.get(doc_id) is None:
                    continue
                for kind in ("original_md", "spans"):
                    self.library.delete_blob(doc_id, kind)
                self.library.update(doc_id, original_available=False, original_expires_at=None)
                purged += 1
            self._publish_doc(doc_id)
        if purged:
            self.library.journal("retention_purge", source="app", count=purged)
        return purged

    def apply_retention(self, settings: Settings | None = None) -> int:
        """Applique la durée de conservation et « Garder l'original » aux originaux DÉJÀ gardés (échéance avancée au
        besoin ; effacement immédiat si l'original n'est plus gardé), puis efface ce qui est échu. Appelé au démarrage,
        à chaque changement des réglages et toutes les heures. Rend le nombre d'originaux effacés.
        Applies the retention period and "keep the original" to originals ALREADY stored (expiry moved earlier when
        needed; erased at once when originals are no longer kept), then erases what is due. Called at start-up, on
        every settings change and hourly. Returns how many originals were erased."""
        if settings is None:
            try:
                settings = self._settings()
            except Exception as exc:
                log.warning("réglages illisibles / unreadable settings: %s", type(exc).__name__)
                settings = None
        if settings is not None:
            days = int(settings.retention_days) if settings.keeps_original() else 0
            self.library.cap_original_expiry(days)
            self._retention_key = (settings.keeps_original(), int(settings.retention_days))
        return self.purge_expired()

    def _retention_changed(self) -> bool:
        try:
            settings = self._settings()
        except Exception:
            return False
        return (settings.keeps_original(), int(settings.retention_days)) != self._retention_key

    def _watch_other_processes(self) -> None:
        """Publie les changements faits par l'autre processus (horodatage à la milliseconde : comparaison inclusive et
        mémoire de ce qui a déjà été publié à cet instant) / publishes the other process's changes (millisecond
        stamps: inclusive comparison plus memory of what was already published at that instant)."""
        for summary in self.library.updated_since(self._watch_stamp, exclude_pid=self._pid, inclusive=True):
            key = (summary["id"], summary["updated_at"])
            if key in self._watch_seen:
                continue
            if summary["updated_at"] > self._watch_stamp:
                self._watch_stamp = summary["updated_at"]
                self._watch_seen = set()
            self._watch_seen.add(key)
            self.bus.publish("document.updated", document=summary)
            self._notify()

    def _maintenance_loop(self) -> None:
        next_purge = 0.0
        next_recover = time.monotonic() + RECOVER_INTERVAL_S
        while not self._stop.is_set():
            now = time.monotonic()
            for step in ("retention", "recover", "cancels", "watch"):
                try:
                    if step == "retention" and (now >= next_purge or self._retention_changed()):
                        self.apply_retention()
                        next_purge = now + PURGE_INTERVAL_S
                    elif step == "recover" and now >= next_recover:
                        self._recover()
                        self.library.sweep_orphans()
                        next_recover = now + RECOVER_INTERVAL_S
                    elif step == "cancels":
                        self._poll_remote_cancels()
                    elif step == "watch":
                        self._watch_other_processes()
                except Exception as exc:  # une étape en échec n'arrête pas les autres / one step never stops the rest
                    log.warning("maintenance %s : %s", step, type(exc).__name__)
            self._stop.wait(WATCH_INTERVAL_S)

    def shutdown(self, timeout: float = 5.0) -> None:
        """Arrête les fils (les passages en cours de lecture finissent ; l'analyse est notée interrompue, pas annulée,
        et reste à reprendre) / stops the threads (passages being read finish; the analysis is recorded as
        interrupted, not cancelled, and can be resumed)."""
        self._stop.set()
        with _running_lock:
            _running_pipelines.discard(self)
        with self._qlock:
            for job in self._queued.values():
                job.cancelled = True
        self._jobs.put(None)
        self._pool.shutdown(wait=False, cancel_futures=True)
        in_flight = [f for f in list(self._imports.values()) if not f.done()]
        if in_flight:  # imports en cours : attente bornée / running imports: bounded wait
            wait(in_flight, timeout=timeout)
        # Fichiers en préparation : abandonnés, notés « interrompu » (contrat partagé) et inscrits au registre ; un
        # fichier déjà construit et en cours d'enregistrement finit et inscrit lui-même son issue (une seule ligne).
        # Files being prepared: dropped, recorded "interrupted" and journalled; a file already built and being stored
        # finishes and journals its own outcome (a single row).
        with self._qlock:
            dropped = [job for job in self._file_pending.values() if not job.cancelled and not job.storing]
            storing = any(job.storing for job in self._file_pending.values())
            for doc_id, job in list(self._file_pending.items()):
                if not job.storing:
                    self._cancel_file(doc_id)
        for job in dropped:
            if job.doc_id not in self._deleted:
                self._settle_interrupted(job.doc_id, job.token, job.source, timeout=min(timeout, 2.0))
        self._file_jobs.put(None)
        if storing:  # l'enregistrement en cours finit (borné) / the store in progress ends (bounded)
            self._file_worker.join(timeout)
        self._worker.join(timeout)
        if self._maintenance is not None:
            self._maintenance.join(timeout)
        self._notify()


_pipeline: Pipeline | None = None
_pipeline_lock = threading.Lock()
_running_pipelines: weakref.WeakSet[Pipeline] = weakref.WeakSet()
_running_lock = threading.Lock()


def pipeline_for(doc_id: Any) -> Pipeline | None:
    """Chaîne en service dans ce processus dont la bibliothèque a ce document, ou None (contrat C10 : le serveur MCP
    met en forme un détail sans sa chaîne et lui demande le titre public). Ne déchiffre rien.
    Running pipeline of this process whose library holds this document, or None (C10: the MCP server formats a detail
    without its pipeline and asks it for the public title). Decrypts nothing."""
    if not isinstance(doc_id, str) or not DOC_ID_RE.match(doc_id):
        return None
    with _running_lock:
        candidates = list(_running_pipelines)
    for pipe in candidates:
        if pipe._stop.is_set():
            continue
        try:
            if pipe.library.cancel_requested(doc_id) is not None:  # la ligne existe / the row exists
                return pipe
        except Exception:  # bibliothèque fermée / closed library
            continue
    return None


def get_pipeline() -> Pipeline:
    """Chaîne du processus (bibliothèque, moteur, analyseur et bus par défaut) / process-wide pipeline."""
    global _pipeline
    with _pipeline_lock:
        if _pipeline is None:
            _pipeline = Pipeline()
        return _pipeline
