"""Types partagés de l'export dans le format du document / shared types of the same-format export.

Contrat §2.2 : chaque groupe code contre ces classes. Aucune ne porte de texte du document, sauf les travaux envoyés au
processus isolé (`ProtectJob`, `FinalJob`), qui ne sont jamais stockés ni journalisés. Une unité (`Unit`) est un
morceau de texte du fichier rendu (paragraphe, cellule, nom de feuille) : sa clé `key` n'est unique que dans sa
partie, donc les dictionnaires de `plan.apply` et des `rewrite` des familles sont indexés par `unit_id(part, key)`.
Contract §2.2: every group codes against these classes. None holds document text, except the jobs sent to the
isolated process (`ProtectJob`, `FinalJob`), which are never stored nor logged. A unit is one piece of text of the
output file (paragraph, cell, sheet name); its `key` is unique only within its part, so the dicts of `plan.apply` and
of the families' `rewrite` are keyed by `unit_id(part, key)`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

# Schéma de protected_file_map, aussi noté dans report["file"] ; 2 : écrivains à listes à garder ; 3 : symboles
# comptés comme unités, toute valeur d'attribut balayée (nombres, codes de langue compris). Un fichier d'une version
# antérieure n'est plus servi : « older_document ». protected_file_map schema, also noted in report["file"]; 2:
# keep-list writers; 3: symbols are units, every attribute value swept (numbers and language codes included). A file
# from an earlier version is no longer served.
FORMAT_VERSION = 3
PINNED_ENGINE = "1.0.2"  # gdprguardian et gdprguardian-core / gdprguardian and gdprguardian-core
FILE_TIMEOUT_S = 120.0  # délai de base d'un appel du processus isolé (protect ou finalize) / base delay of one call
FILE_TIMEOUT_PER_MCHAR_S = 30.0  # en plus, par million de caractères de la version protégée / extra per million chars
FILE_TIMEOUT_MAX_S = 600.0  # plafond / cap
MAX_ALT_ANCHORS = 16  # ancrages de rechange gardés par unité / extra candidate anchors kept per unit
MIN_SWEEP_ALNUM = 3  # lettres ou chiffres d'une valeur balayée / letters or digits of a swept value
MAX_FILE_BYTES = 50 * 1024 * 1024  # = engine.MAX_BYTES, sans importer le moteur dans l'enfant / without the engine


def file_timeout_s(text_len: int) -> float:
    """Délai d'un appel du processus isolé selon la longueur du texte protégé : 120 s, plus 30 s par million de
    caractères, au plus 600 s. Mesuré : 114 s pour préparer un classeur de 60 000 lignes (6,4 millions de caractères)
    sur un portable ralenti par une charge prolongée, 26 s sans ; un délai fixe de 120 s l'aurait refusé sur un
    ordinateur plus lent. Un petit document garde 120 s ; un gros fichier presque vide n'allonge rien, car seul le
    texte compte. One worker call's delay by the protected text's length: 120 s plus 30 s per million characters, at
    most 600 s. A 60,000-row workbook took 114 s on a throttled laptop (26 s otherwise); a fixed 120 s would have
    refused it on a slower computer. A small document keeps 120 s; a large, nearly empty file extends nothing."""
    return min(FILE_TIMEOUT_MAX_S, FILE_TIMEOUT_S + FILE_TIMEOUT_PER_MCHAR_S * max(0, text_len) / 1_000_000)


@dataclass(frozen=True, slots=True)
class Target:
    family: str  # "word" | "slides" | "odf_text" | "odf_slides" | "sheet" | "delimited" | "values"
    ext: str  # extension de sortie sans point / output extension without dot: docx|pptx|odt|odp|xlsx|ods|csv|tsv
    layout: bool  # False pour « values » seulement / False only for "values"


_WORD = Target("word", "docx", True)
_SLIDES = Target("slides", "pptx", True)
_ODT = Target("odf_text", "odt", True)
_ODP = Target("odf_slides", "odp", True)
_XLSX = Target("sheet", "xlsx", True)
_ODS = Target("sheet", "ods", True)
_VALUES = Target("values", "xlsx", False)

# Extension source → cible (tableau D1, addendum A2 : .ots) / source extension → target (D1 table, addendum A2).
FAMILY: dict[str, Target] = {
    ".docx": _WORD, ".docm": _WORD, ".dotx": _WORD, ".dotm": _WORD,
    ".pptx": _SLIDES, ".pptm": _SLIDES, ".ppsx": _SLIDES, ".potx": _SLIDES,
    ".odt": _ODT, ".ott": _ODT,
    ".odp": _ODP, ".otp": _ODP,
    ".xlsx": _XLSX, ".xlsm": _XLSX,
    ".ods": _ODS, ".ots": _ODS,
    ".csv": Target("delimited", "csv", True), ".tsv": Target("delimited", "tsv", True),
    ".xls": _VALUES, ".xlsb": _VALUES,
}
# Repli quand la mise en page d'un tableur ne peut pas être refaite (contrat D1) / layout fallback for spreadsheets.
# Un reste de valeur masquée dans la mise en page (file_residual) y mène aussi : le classeur de valeurs n'en garde
# aucune (ni police, ni style), seulement les cellules rendues par le moteur, balayées à leur tour. A masked value
# left in the layout also leads there: the values workbook keeps none of the layout, only the engine's cells.
VALUES_TARGET = _VALUES
VALUES_FALLBACK_CODES = frozenset({"file_structure", "file_unreadable", "file_kind_mismatch", "file_residual"})

# « Word (.docx) » en texte seul / text-only Word. Addendum A2 : .otg, et les anciens .doc/.ppt lus d'après leur
# contenu (RTF ou HTML enregistré sous ce nom). Addendum A2: .otg, and old .doc/.ppt read by content.
TEXT_DOCX_EXTS: frozenset[str] = frozenset({
    ".pdf", ".rtf", ".html", ".htm", ".xhtml", ".eml", ".mht", ".mhtml", ".msg", ".odg", ".otg", ".fodt", ".fodp",
    ".doc", ".dot", ".ppt", ".pps", ".pot",
})
# Texte brut : les exports .md/.txt sont déjà le même format / plain text: .md/.txt already are the same format.
PLAIN_EXTS: frozenset[str] = frozenset({".txt", ".text", ".md", ".markdown"})

# Familles activées ; un groupe retire la sienne si ses tests ne sont pas verts (§7) / enabled families.
ENABLED_FAMILIES: frozenset[str] = frozenset({"word", "slides", "odf_text", "odf_slides", "sheet", "delimited",
                                              "values"})

MIME: dict[str, str] = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "odt": "application/vnd.oasis.opendocument.text",
    "odp": "application/vnd.oasis.opendocument.presentation",
    "ods": "application/vnd.oasis.opendocument.spreadsheet",
    "csv": "text/csv", "tsv": "text/tab-separated-values",
    "pdf": "application/pdf",
}
REMOVED_KINDS = ("images", "charts", "objects", "comments", "revisions", "hidden", "links", "fields", "macros",
                 "formulas", "rules", "pivots", "formatting", "unread_text", "properties")
UNIT_MODES = ("t", "w", "m")


@dataclass(frozen=True, slots=True)
class Unit:  # une unité de texte du fichier rendu ; JAMAIS de texte / one text unit of the output file; NEVER text
    part: str  # membre du zip (« word/document.xml ») ; « » pour csv/tsv / zip member; "" for csv/tsv
    key: str  # repère de la famille, stable pour un fichier donné : « p17 », « S0!C4 », « S0#name »
    anchors: tuple[tuple[int, int], ...]  # plages de protected_md ; [0] principale ; ≤ 1 + MAX_ALT_ANCHORS
    mode: str = "t"  # "t" : car. par car. ; "w" : unité entière ; "m" : texte pris dans protected_md[anchors[0]]
    lead: int = 0  # mode "t" des cellules : position du texte rendu dans le texte de la cellule

    @property
    def uid(self) -> str:
        return unit_id(self.part, self.key)


def unit_id(part: str, key: str) -> str:
    """Identifiant d'une unité dans les dictionnaires `texts` et `edits` (clé unique dans sa partie seulement) /
    identifier of a unit in the `texts` and `edits` dicts (a key is unique within its part only)."""
    return f"{part}\x00{key}"


@dataclass(frozen=True, slots=True)
class Edit:  # ce qu'il faut écrire dans une unité / what to write into one unit
    base: str  # texte protégé actuel de l'unité (texte du fichier, ou tranche du md en mode "m")
    repl: tuple[tuple[int, int, str], ...]  # [début, fin) de `base` → balise ("" = retirer), triées, disjointes

    def apply(self) -> str:
        """Texte de l'unité après les remplacements / the unit's text after the replacements."""
        out: list[str] = []
        pos = 0
        for start, end, tag in self.repl:
            out.append(self.base[pos:start])
            out.append(tag)
            pos = end
        out.append(self.base[pos:])
        return "".join(out)


@dataclass
class Written:  # résultat de protect() d'une famille / a family's protect() result
    data: bytes
    units: list[Unit]
    removed: dict[str, int]
    meta: dict  # données de la famille SANS texte du document (dialecte csv, nombre de feuilles…)


@dataclass
class ProtectJob:  # parent → enfant (JSON) / parent → child (JSON)
    target: Target
    src_ext: str
    lang: str  # "fr" | "en" (textes de remplacement / placeholders)
    source_md: str  # Markdown du convertisseur (familles texte) ; « » pour les tableurs
    protected_md: str
    spans: list[tuple[int, int, str]]  # (début, fin, balise) sur source_md ; familles texte
    values: list[str]  # valeurs masquées pour le balayage relatif (toutes familles)
    cells: dict | None  # tableurs : sheetmap.job_payload(...)


@dataclass
class FinalJob:  # parent → enfant (JSON) / parent → child (JSON)
    target: Target
    units: list[Unit]  # de la carte stockée / from the stored map
    meta: dict
    protected_md: str
    final_md: str
    ops: list[tuple[int, int, str, str]]  # (début, fin, balise, sorte) de masking.final_plan
    excerpts: list[str]  # textes des extraits des décisions (balayage strict) / decision excerpts (strict sweep)


@dataclass
class ProtectedFile:  # résultat côté parent / parent-side result
    data: bytes
    target: Target
    map: dict  # JSON de protected_file_map
    removed: dict[str, int]
    checks: dict[str, int] = field(default_factory=dict)  # comptes : units, ambiguous, unread, swept


# --- JSON (parent ↔ enfant, carte stockée) / JSON (parent ↔ child, stored map) ----------------------------------

def target_to_json(target: Target) -> list[Any]:
    return [target.family, target.ext, bool(target.layout)]


def target_from_json(raw: Any) -> Target:
    if not (isinstance(raw, list) and len(raw) == 3 and isinstance(raw[0], str) and isinstance(raw[1], str)
            and isinstance(raw[2], bool)):
        raise ValueError("target")
    return Target(raw[0], raw[1], raw[2])


def unit_to_json(unit: Unit) -> list[Any]:
    return [unit.part, unit.key, [[int(s), int(e)] for s, e in unit.anchors], unit.mode, int(unit.lead)]


def unit_from_json(raw: Any) -> Unit:
    """Unité relue (forme vérifiée) ; lève ValueError / unit read back (shape checked); raises ValueError."""
    if not (isinstance(raw, list) and len(raw) == 5 and isinstance(raw[0], str) and isinstance(raw[1], str)
            and isinstance(raw[2], list) and raw[3] in UNIT_MODES and type(raw[4]) is int and raw[4] >= 0):
        raise ValueError("unit")
    anchors: list[tuple[int, int]] = []
    for pair in raw[2]:
        if not (isinstance(pair, list) and len(pair) == 2 and all(type(x) is int for x in pair)
                and 0 <= pair[0] < pair[1]):
            raise ValueError("anchor")
        anchors.append((pair[0], pair[1]))
    if not 1 <= len(anchors) <= 1 + MAX_ALT_ANCHORS:
        raise ValueError("anchors")
    return Unit(raw[0], raw[1], tuple(anchors), raw[3], raw[4])


def dump_protect_job(job: ProtectJob) -> str:
    return json.dumps({
        "target": target_to_json(job.target), "src_ext": job.src_ext, "lang": job.lang,
        "source_md": job.source_md, "protected_md": job.protected_md,
        "spans": [[int(s), int(e), str(t)] for s, e, t in job.spans], "values": [str(v) for v in job.values],
        "cells": job.cells}, ensure_ascii=False)


def load_protect_job(raw: str) -> ProtectJob:
    d = json.loads(raw)
    return ProtectJob(target_from_json(d["target"]), str(d["src_ext"]), str(d["lang"]), str(d["source_md"]),
                      str(d["protected_md"]), [(int(s), int(e), str(t)) for s, e, t in d["spans"]],
                      [str(v) for v in d["values"]], d.get("cells"))


def dump_final_job(job: FinalJob) -> str:
    return json.dumps({
        "target": target_to_json(job.target), "units": [unit_to_json(u) for u in job.units], "meta": job.meta,
        "protected_md": job.protected_md, "final_md": job.final_md,
        "ops": [[int(s), int(e), str(t), str(k)] for s, e, t, k in job.ops],
        "excerpts": [str(x) for x in job.excerpts]}, ensure_ascii=False)


def load_final_job(raw: str) -> FinalJob:
    d = json.loads(raw)
    return FinalJob(target_from_json(d["target"]), [unit_from_json(u) for u in d["units"]], dict(d["meta"] or {}),
                    str(d["protected_md"]), str(d["final_md"]),
                    [(int(s), int(e), str(t), str(k)) for s, e, t, k in d["ops"]], [str(x) for x in d["excerpts"]])


def map_to_json(target: Target, units: list[Unit], meta: dict, md_len: int, engine: str = PINNED_ENGINE) -> dict:
    """Carte d'ancrage stockée (positions seulement, jamais de texte) / stored anchor map (offsets only, no text)."""
    parts: list[str] = []
    index: dict[str, int] = {}
    rows: list[list[Any]] = []
    for u in units:
        if u.part not in index:
            index[u.part] = len(parts)
            parts.append(u.part)
        rows.append([index[u.part], u.key, [[int(s), int(e)] for s, e in u.anchors], u.mode, int(u.lead)])
    return {"v": FORMAT_VERSION, "family": target.family, "ext": target.ext, "layout": bool(target.layout),
            "engine": engine, "md_len": int(md_len), "parts": parts, "units": rows, "meta": meta or {}}


def map_from_json(raw: Any) -> tuple[Target, list[Unit], dict, int]:
    """(cible, unités, méta, md_len) d'une carte stockée ; lève ValueError si la forme est fausse / from a map."""
    if not isinstance(raw, dict) or raw.get("v") != FORMAT_VERSION:
        raise ValueError("map version")
    target = Target(str(raw["family"]), str(raw["ext"]), bool(raw["layout"]))
    parts = raw["parts"]
    if not isinstance(parts, list) or not all(isinstance(p, str) for p in parts):
        raise ValueError("map parts")
    units: list[Unit] = []
    for row in raw["units"]:
        if not (isinstance(row, list) and len(row) == 5 and type(row[0]) is int and 0 <= row[0] < len(parts)):
            raise ValueError("map unit")
        units.append(unit_from_json([parts[row[0]], *row[1:]]))
    md_len = raw.get("md_len")
    if type(md_len) is not int or md_len < 0:
        raise ValueError("map md_len")
    meta = raw.get("meta") or {}
    if not isinstance(meta, dict):
        raise ValueError("map meta")
    return target, units, meta, md_len
