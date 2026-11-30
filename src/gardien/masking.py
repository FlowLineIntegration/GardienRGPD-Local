"""Masquage du second niveau, décidé par l'utilisateur / second-level masking, decided by the user.

Fonction pure et déterministe, sans modèle : à partir du texte protégé (premier niveau), des passages avec leurs
signalements et des décisions de l'utilisateur, elle construit la version finale.
- « mask_excerpts » : chaque extrait de la décision devient `[CATEGORIE_n]`, partout dans le document (sans tenir
  compte de la casse ni des accents, mots entiers, espaces souples, marqueurs de page `<!-- page N -->` franchis), le
  plus long d'abord ; deux occurrences qui se chevauchent sont réunies, pour ne jamais laisser un extrait à moitié en
  clair. Les extraits sont ceux que la décision a figés quand elle a été prise (`decision["excerpts"]`, voir
  `snapshot_excerpts`) : une analyse plus récente peut seulement y ajouter les extraits vérifiés qu'elle trouve en plus
  (`extend_snapshot`, contrat C2b), jamais en retirer, donc rien de masqué ne réapparaît. Sans instantané (appel
  direct), ce sont les extraits vérifiés des signalements du passage. Un extrait introuvable dans le document, ou une
  décision sans extrait utilisable, fait masquer tout le passage (jamais d'extrait laissé en clair par erreur) ;
- « mask_section » : tout le passage devient une seule balise, celle de sa catégorie la plus grave (ou celle figée par
  la décision, `decision["label"]`) ; les marqueurs de page sont gardés ;
- « keep » et « pending » : rien.
Numérotation par catégorie, dans l'ordre d'apparition dans le texte final, après le plus grand numéro déjà présent ;
une même valeur (repliée) garde le même numéro. Une balise existante n'est jamais coupée : une occurrence qui la
touche l'englobe entière. Une occurrence qui franchit un marqueur de page devient la balise suivie du marqueur.

Pure, deterministic function, no model: from the protected text (first level), the passages with their findings and
the user's decisions, it builds the final version. "mask_excerpts": every excerpt of the decision becomes
`[CATEGORY_n]` everywhere in the document (case- and accent-insensitive, whole words, flexible spaces, across
`<!-- page N -->` markers), longest first; overlapping occurrences are merged so an excerpt is never left half in
clear. The excerpts are the ones the decision froze when it was taken (`decision["excerpts"]`, see
`snapshot_excerpts`): a later analysis can only add the extra verified excerpts it finds (`extend_snapshot`, C2b),
never remove any, so nothing masked reappears; without a snapshot (direct call), the
verified excerpts of the passage's findings. An excerpt found nowhere in the document, or a decision without any
usable excerpt, masks the whole passage (fail closed). "mask_section": the whole passage becomes one tag of its most
serious category (or the one frozen by the decision, `decision["label"]`), page markers kept. "keep"/"pending":
nothing. Numbering per category by order of
appearance in the final text, after the highest number already present; the same (folded) value keeps the same
number. An existing tag is never cut: an occurrence touching it swallows it whole. An occurrence across a page marker
becomes the tag followed by the marker.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from . import taxonomy

TAG_RE = re.compile(r"\[([A-Z][A-Z0-9_]*[A-Z0-9])_([1-9][0-9]{0,6})\]")
DECISIONS = ("pending", "mask_excerpts", "mask_section", "keep")
SECTION_FALLBACK_LABEL = "PASSAGE"  # passage masqué sans signalement / passage masked without a finding
_LABEL_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,30}[A-Z0-9]$")
_PAGE_RE = re.compile(r"<!--\s*page\s+\d{1,6}\s*-->", re.IGNORECASE)
# Entre deux mots d'un extrait : des espaces, ou un marqueur de page (le texte d'un passage n'a plus ses marqueurs,
# le document les a encore ; le texte est replié, donc en minuscules). Between two words of an excerpt: spaces or a
# page marker (a passage's text has lost its markers, the document still has them; the text is folded, lower case).
_GAP = r"(?:\s|<!--\s*page\s+\d{1,6}\s*-->)+"
_MIN_EXCERPT = 2  # caractères repliés utiles / useful folded characters
_FREE_SEP_RE = re.compile(r"[_\-.]+")  # séparateurs d'un texte libre (nom de fichier) / free-text separators


def fold_with_map(text: str) -> tuple[str, list[int]]:
    """Texte replié (taxonomy.fold, caractère par caractère) et position d'origine de chaque caractère replié.

    Folded text (taxonomy.fold, char by char) and the origin offset of each folded char (plus a final sentinel).
    """
    chars: list[str] = []
    origin: list[int] = []
    for i, ch in enumerate(text):
        folded = taxonomy.fold(ch) if not ch.isascii() or ch.isupper() else ch
        for c in folded:
            chars.append(c)
            origin.append(i)
    origin.append(len(text))
    return "".join(chars), origin


def value_key(text: str) -> str:
    """Valeur repliée, espaces réduits : deux occurrences « égales » ont la même clé / folded, spaces collapsed."""
    return " ".join(taxonomy.fold(text).split())


def excerpt_key(text: str) -> str:
    """Clé d'un extrait à masquer (marqueurs de page ignorés) : deux extraits de même clé masquent le même texte /
    key of an excerpt to mask (page markers ignored): two excerpts with the same key mask the same text."""
    return value_key(_PAGE_RE.sub(" ", text))


def _excerpt_regex(excerpt: str) -> re.Pattern[str] | None:
    tokens = taxonomy.fold(_PAGE_RE.sub(" ", excerpt)).split()
    if not tokens or len("".join(tokens)) < _MIN_EXCERPT:
        return None
    body = _GAP.join(re.escape(t) for t in tokens)
    head = r"(?<!\w)" if re.match(r"\w", tokens[0]) else ""
    tail = r"(?!\w)" if re.search(r"\w$", tokens[-1]) else ""
    return re.compile(head + body + tail)


class TextIndex:
    """Texte replié une fois pour plusieurs recherches d'extraits / text folded once for several excerpt searches."""

    def __init__(self, text: str) -> None:
        self.text = text or ""
        self.folded, self.origin = fold_with_map(self.text)

    def spans(self, excerpt: str) -> list[tuple[int, int]]:
        """Occurrences de l'extrait (positions dans le texte d'origine) / occurrences, offsets in the original text."""
        rx = _excerpt_regex(excerpt) if isinstance(excerpt, str) else None
        return self.spans_of(rx) if rx is not None else []

    def spans_of(self, rx: re.Pattern[str]) -> list[tuple[int, int]]:
        out: list[tuple[int, int]] = []
        text = self.text
        for m in rx.finditer(self.folded):
            if m.end() <= m.start():
                continue
            start = self.origin[m.start()]
            end = self.origin[m.end() - 1] + 1
            while end < len(text) and not taxonomy.fold(text[end]):  # marques combinantes / combining marks
                end += 1
            out.append((start, end))
        return out

    def contains(self, excerpt: str) -> bool:
        return bool(self.spans(excerpt))


def appears_in(text: str, excerpt: str) -> bool:
    """L'extrait figure-t-il en clair dans `text` (mêmes règles que le masquage) / is the excerpt in clear in `text`."""
    return TextIndex(text).contains(excerpt)


def contains_value(text: str | None, value: str) -> bool:
    """`value` (repliée, mots entiers) figure dans un texte libre (raison, note, titre : « _ », « - » et « . » valent
    des espaces) / does the folded value occur, as whole words, in a free text (reason, note, title)."""
    if not text or not value:
        return False
    return key_has_value(free_text_key(text), value)


def free_text_key(text: str) -> str:
    """Clé d'un texte libre pour `key_has_value` (repliée une fois pour plusieurs valeurs) / key of a free text for
    `key_has_value` (folded once for several values)."""
    return value_key(_FREE_SEP_RE.sub(" ", text or ""))


def key_has_value(hay: str, value: str) -> bool:
    """`contains_value` sur la clé déjà calculée du texte libre (`free_text_key`) / `contains_value` on the free
    text's key already computed."""
    if not hay or not value:
        return False
    needle = free_text_key(value)
    if len(needle.replace(" ", "")) < _MIN_EXCERPT:
        return False
    return re.search(r"(?<!\w)" + re.escape(needle) + r"(?!\w)", hay) is not None


def _only_tags(text: str) -> bool:
    return not TAG_RE.sub("", text).strip(" \t\r\n.,;:!?()«»\"'-")


def _get(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _level(finding: Any) -> int:
    try:
        return int(taxonomy.Level.from_code(str(_get(finding, "level", "aucun"))))
    except KeyError:
        return 0


def section_label(findings: Iterable[Any]) -> str:
    """Balise d'un passage masqué en entier : sa catégorie la plus grave / tag of a fully masked passage.

    Ordre : niveau du signalement, puis niveau de la catégorie dans la politique, puis ordre de la taxonomie.
    Order: finding level, then the category's policy level, then taxonomy order.
    """
    best: tuple[int, int, int] | None = None
    label = SECTION_FALLBACK_LABEL
    for finding in findings:
        code = str(_get(finding, "category", "") or "")
        if not _LABEL_RE.match(code):
            continue
        cat = taxonomy.BY_CODE.get(code)
        rank = (_level(finding), int(cat.level) if cat else 0,
                -taxonomy.CODES.index(code) if code in taxonomy.CODES else -len(taxonomy.CODES))
        if best is None or rank > best:
            best, label = rank, code
    return label


def section_excerpts(findings: Iterable[Any]) -> list[tuple[str, str]]:
    """(catégorie, extrait) des signalements vérifiés utilisables / (category, excerpt) of usable verified findings."""
    out: list[tuple[str, str]] = []
    for finding in findings:
        excerpt = _get(finding, "excerpt")
        code = str(_get(finding, "category", "") or "")
        if not _get(finding, "verified", False) or not isinstance(excerpt, str) or not _LABEL_RE.match(code):
            continue
        if _only_tags(excerpt) or _excerpt_regex(excerpt) is None:
            continue
        out.append((code, excerpt))
    return out


def snapshot_excerpts(index: TextIndex, section: dict, findings: Iterable[Any]) -> list[dict]:
    """Instantané d'une décision « mask_excerpts » : chaque extrait vérifié utilisable du passage, avec la position
    (dans le texte protégé) de son occurrence dans le passage, sinon de la première du document, sinon None.
    Snapshot of a "mask_excerpts" decision: each usable verified excerpt of the passage with the offsets (in the
    protected text) of its occurrence inside the passage, else the first one in the document, else None."""
    return _snapshot_entries(index, section, section_excerpts(findings), set())


def _snapshot_entries(index: TextIndex | Callable[[], TextIndex], section: dict, excerpts: list[tuple[str, str]],
                      seen: set[str]) -> list[dict]:
    lo, hi = int(_get(section, "start", 0) or 0), int(_get(section, "end", 0) or 0)
    out: list[dict] = []
    for code, excerpt in excerpts:
        key = excerpt_key(excerpt)
        if key in seen:
            continue
        seen.add(key)
        if not isinstance(index, TextIndex):  # repli du document à la première recherche / folded on first search
            index = index()
        spans = index.spans(excerpt)
        inside = [sp for sp in spans if lo <= sp[0] and sp[1] <= hi]
        start, end = (inside or spans or [(None, None)])[0]
        out.append({"category": code, "text": excerpt, "start": start, "end": end})
    return out


def extend_snapshot(index: TextIndex | Callable[[], TextIndex], section: dict, snapshot: list[Any],
                    findings: Iterable[Any]) -> list[dict]:
    """Entrées à ajouter à l'instantané d'une décision « mask_excerpts » (contrat C2b) : chaque extrait vérifié
    utilisable de `findings` (modèle ou indice) dont l'instantané n'a pas déjà la clé (`excerpt_key`), avec ses
    positions, comme `snapshot_excerpts`. Rien n'est jamais retiré : l'appelant ajoute ces entrées à la suite, donc
    ce qui était masqué le reste ; une même lecture rend une liste vide. `index` peut être une fonction (le texte n'est
    replié que s'il y a quelque chose à ajouter).
    Entries to add to a "mask_excerpts" decision's snapshot (C2b): every usable verified excerpt of `findings` whose
    key the snapshot lacks, with offsets. Nothing is ever removed: the caller appends them, so what was masked stays
    masked; the same reading returns an empty list. `index` may be a callable (folded only when something is new)."""
    seen = {excerpt_key(e["text"]) for e in snapshot if isinstance(e, dict) and isinstance(e.get("text"), str)}
    return _snapshot_entries(index, section, section_excerpts(findings), seen)


def _decision(decisions: dict, section_id: str) -> str:
    d = decisions.get(section_id)
    value = d.get("decision") if isinstance(d, dict) else d
    return value if value in DECISIONS else "pending"


def _decision_excerpts(record: Any, section: Any) -> list[tuple[str, str, Any, Any]]:
    """(catégorie, extrait, début, fin) qu'une décision masque : son instantané, sinon les extraits vérifiés actuels /
    what a decision masks: its snapshot, else the current verified excerpts."""
    snap = record.get("excerpts") if isinstance(record, dict) else None
    if isinstance(snap, list):
        out = []
        for e in snap:
            if not isinstance(e, dict):
                continue
            code, excerpt = str(e.get("category") or ""), e.get("text")
            if _LABEL_RE.match(code) and isinstance(excerpt, str) and excerpt.strip():
                out.append((code, excerpt, e.get("start"), e.get("end")))
        return out
    return [(code, excerpt, None, None) for code, excerpt in section_excerpts(_get(section, "findings", None) or [])]


def _offsets_ok(text: str, start: Any, end: Any, excerpt: str) -> bool:
    """Les positions figées pointent encore sur l'extrait / the frozen offsets still point at the excerpt."""
    if not isinstance(start, int) or not isinstance(end, int) or not 0 <= start < end <= len(text):
        return False
    return value_key(_PAGE_RE.sub(" ", text[start:end])) == value_key(_PAGE_RE.sub(" ", excerpt))


@dataclass(frozen=True, slots=True)
class PlanOp:
    """Opération réunie de la version finale (positions dans protected_md) et sa balise numérotée / merged operation
    of the final version (offsets in protected_md) and its numbered tag."""

    start: int
    end: int
    tag: str
    kind: str  # "excerpt" | "section"


@dataclass(frozen=True, slots=True)
class FinalPlan:
    """Version finale, comptes par catégorie et opérations appliquées / final text, counts and applied operations."""

    text: str
    counts: dict[str, int]
    ops: tuple[PlanOp, ...]


def build_final(protected_md: str, sections: list[dict], decisions: dict[str, dict]) -> tuple[str, dict]:
    """Version finale et nombre de remplacements par balise / final version and replacements per tag.

    `sections` : dicts avec au moins `id`, `start`, `end`, `findings` (offsets dans `protected_md`) ;
    `decisions[section_id] = {"decision": ..., "note": ..., "excerpts"?: [{category, text, start, end}],
    "label"?: str}`. Rend `(final_md, {"SANTE": 2, ...})`. Délègue à `final_plan` / delegates to `final_plan`.
    """
    plan = final_plan(protected_md, sections, decisions)
    return plan.text, plan.counts


def final_plan(protected_md: str, sections: list[dict], decisions: dict[str, dict]) -> FinalPlan:
    """Comme `build_final`, avec les opérations réunies et leur balise (celle du texte final) : l'export dans le
    format du document applique exactement ces balises / like `build_final`, plus the merged operations and their tag
    (the one in the final text): the same-format export applies exactly these tags."""
    text = protected_md or ""
    ordered = sorted(sections, key=lambda s: (int(_get(s, "start", 0)), int(_get(s, "end", 0)), str(_get(s, "id"))))

    # Opérations : [début, fin, balise, sorte, rang] / operations: [start, end, label, kind, rank].
    ops: list[list[Any]] = []
    whole: set[str] = set()  # passages masqués en entier / passages masked whole

    def mask_whole(s: Any, label: str) -> None:
        sid = str(_get(s, "id"))
        start, end = max(0, int(_get(s, "start", 0))), min(len(text), int(_get(s, "end", 0)))
        if sid not in whole and end > start:
            whole.add(sid)
            ops.append([start, end, label, "section", (3, 0, 0)])

    for s in ordered:
        sid = str(_get(s, "id"))
        if _decision(decisions, sid) != "mask_section":
            continue
        record = decisions.get(sid)
        frozen = record.get("label") if isinstance(record, dict) else None
        label = frozen if isinstance(frozen, str) and _LABEL_RE.match(frozen) else \
            section_label(_get(s, "findings", None) or [])
        mask_whole(s, label)

    # Extraits, dédoublonnés par valeur repliée ; la première catégorie rencontrée l'emporte.
    # Excerpts, deduplicated by folded value; the first category met wins.
    wanted: dict[str, dict] = {}
    for s in ordered:
        sid = str(_get(s, "id"))
        if _decision(decisions, sid) != "mask_excerpts":
            continue
        excerpts = _decision_excerpts(decisions.get(sid), s)
        if not excerpts:  # rien d'identifiable à masquer : tout le passage / nothing identifiable: the whole passage
            mask_whole(s, section_label(_get(s, "findings", None) or []))
            continue
        for code, excerpt, start, end in excerpts:
            key = excerpt_key(excerpt)
            entry = wanted.setdefault(key, {"code": code, "rx": _excerpt_regex(excerpt), "requests": []})
            entry["requests"].append((s, excerpt, start, end))
    if wanted:
        index = TextIndex(text)
        # Le plus long d'abord : à chevauchement égal, la catégorie de l'extrait le plus long l'emporte.
        # Longest first: on overlap, the longest excerpt's category wins.
        for order, (_key, entry) in enumerate(sorted(wanted.items(), key=lambda kv: (-len(kv[0]), kv[0]))):
            code = entry["code"]
            hits = index.spans_of(entry["rx"]) if entry["rx"] is not None else []
            for start, end in hits:
                ops.append([start, end, code, "excerpt", (0, end - start, -order)])
            if hits:
                continue
            # Introuvable : positions figées si elles tiennent encore, sinon tout le passage (jamais en clair).
            # Not found: the frozen offsets if they still hold, else the whole passage (never left in clear).
            for s, excerpt, start, end in entry["requests"]:
                if _offsets_ok(text, start, end, excerpt):
                    ops.append([start, end, code, "excerpt", (0, end - start, -order)])
                else:
                    mask_whole(s, code)

    if not ops:
        return FinalPlan(text, {}, ())

    # Jamais une balise coupée : une opération qui en touche une l'englobe / never cut a tag.
    existing = [(m.start(), m.end()) for m in TAG_RE.finditer(text)]
    for op in ops:
        for ts, te in existing:
            if ts < op[0] < te:
                op[0] = ts
            if ts < op[1] < te:
                op[1] = te

    # Réunion des chevauchements ; un passage masqué absorbe les extraits qui le touchent.
    # Union of overlaps; a masked passage absorbs the excerpts touching it.
    ops.sort(key=lambda op: (op[0], -op[1]))
    merged: list[list[Any]] = []
    for op in ops:
        if merged and op[0] < merged[-1][1]:
            last = merged[-1]
            last[1] = max(last[1], op[1])
            if (op[3] == "section") > (last[3] == "section") or (op[3] == last[3] and op[4] > last[4]):
                last[2], last[3], last[4] = op[2], op[3], op[4]
            continue
        merged.append(list(op))

    # Numérotation : après le plus grand numéro existant, même valeur → même numéro.
    # Numbering: after the highest existing number, same value → same number.
    next_n: dict[str, int] = {}
    for m in TAG_RE.finditer(text):
        next_n[m.group(1)] = max(next_n.get(m.group(1), 0), int(m.group(2)))
    assigned: dict[tuple[str, str], int] = {}
    counts: dict[str, int] = {}
    out: list[str] = []
    applied: list[PlanOp] = []
    pos = 0
    after_marker = False
    for start, end, label, kind, _rank in merged:
        segment = text[start:end]
        key = (label, value_key(_PAGE_RE.sub(" ", segment)))
        n = assigned.get(key)
        if n is None:
            n = next_n.get(label, 0) + 1
            next_n[label] = n
            assigned[key] = n
        tag = f"[{label}_{n}]"
        applied.append(PlanOp(start, end, tag, kind))
        between = text[pos:start]
        out.append(between.lstrip(" \t") if after_marker else between)
        if kind == "section":
            out.append(_section_replacement(segment, tag))
            after_marker = False
        else:
            markers = _PAGE_RE.findall(segment)  # extrait à cheval sur deux pages / excerpt across a page break
            out.append(tag + "".join(f"\n\n{m}\n\n" for m in markers))
            after_marker = bool(markers)
        counts[label] = counts.get(label, 0) + 1
        pos = end
    rest = text[pos:]
    out.append(rest.lstrip(" \t") if after_marker else rest)
    return FinalPlan("".join(out), dict(sorted(counts.items())), tuple(applied))


def _section_replacement(segment: str, tag: str) -> str:
    """Un passage → une balise ; les marqueurs de page restent ; des lignes de tableau → une ligne de tableau.

    A passage → one tag; page markers stay; table rows → one table row.
    """
    markers = _PAGE_RE.findall(segment)
    body = _PAGE_RE.sub("", segment)
    lines = [ln for ln in body.splitlines() if ln.strip()]
    core = f"| {tag} |" if lines and all(ln.lstrip().startswith("|") for ln in lines) else tag
    return core + "".join(f"\n\n{m}" for m in markers)
