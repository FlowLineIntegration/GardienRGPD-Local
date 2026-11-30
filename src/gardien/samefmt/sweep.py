"""Balayages des valeurs masquées dans le fichier rendu / sweeps of masked values in the output file (contract D5).

- `relative` (import) : une valeur masquée (au moins MIN_SWEEP_ALNUM lettres ou chiffres, marques Markdown retirées)
  que protected_md ne montre jamais en clair ne doit apparaître en clair dans aucun texte du fichier. Règles de
  masking.free_text_key / key_has_value (repliée, mots entiers, « _ - . » valent des espaces), une seule expression
  pour toutes les valeurs, la plus longue d'abord.
- `strict` (export) : un extrait d'une décision que final_md ne montre jamais en clair ne doit apparaître en clair
  dans aucun texte du fichier (règles de masking._excerpt_regex).
Les deux rendent des INDICES seulement, jamais de texte. Chaque texte du fichier est aussi lu une seconde fois avec
les noms encodés décodés (défense en profondeur) : ODF écrit « _20_ » pour une espace et « _5f_ » pour « _ » dans les
noms de styles (« PageStyle_5f_Laurent_20_Exemple »), OOXML « _x0020_ ».
- `relative` (import): a masked value (at least MIN_SWEEP_ALNUM letters or digits, Markdown marks removed) that
  protected_md never shows in clear must not appear in clear in any text of the file (free_text_key / key_has_value
  rules, one combined regex, longest first).
- `strict` (export): a decision excerpt that final_md never shows in clear must not appear in clear in any text of
  the file (_excerpt_regex rules).
Both return INDICES only, never text. Every text of the file is also read a second time with encoded names decoded
(defence in depth): ODF writes "_20_" for a space and "_5f_" for "_" in style names, OOXML "_x0020_".
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator

from .. import masking
from .text import strip_md
from .types import MIN_SWEEP_ALNUM

_SEP = "\x00"  # séparateur des textes réunis : jamais dans une clé, jamais \w / separator, never in a key
_WORD = re.compile(r"\w")
_RUN = re.compile(r"[^\W_]+")  # mot d'une clé (« _ » y vaut une espace) / a word of a key ("_" is a space there)
_MD_CHARS = frozenset("\\*`~|#>&")  # ce que strip_md peut retirer ou changer / what strip_md may remove or change
# Noms encodés : ODF « _20_ », « _5f_ », « _e9_ », « _20ac_ » ; OOXML « _x0020_ » / encoded names: ODF and OOXML.
_ENCODED_RE = re.compile(r"_(?:x([0-9A-Fa-f]{4})|([0-9A-Fa-f]{2,4}))_")


def _decode_char(m: re.Match[str]) -> str:
    code = int(m.group(1) or m.group(2), 16)
    if code < 0x20 or 0xD800 <= code <= 0xDFFF:
        return m.group(0)  # caractère de contrôle ou moitié de paire : laissé tel quel / control or surrogate: as is
    return chr(code)


def decode_names(text: str) -> str:
    """Texte avec les noms encodés d'ODF (« _20_ ») et d'OOXML (« _x0020_ ») décodés / text with ODF and OOXML
    encoded names decoded."""
    if not text or "_" not in text:
        return text
    return _ENCODED_RE.sub(_decode_char, text)


def _variants(texts: Iterable[str]) -> Iterator[str]:
    """Chaque texte, puis sa forme décodée si elle diffère / each text, then its decoded form when it differs."""
    for t in texts:
        if not t:
            continue
        yield t
        decoded = decode_names(t)
        if decoded != t:
            yield decoded


def _key(text: str) -> str:
    return masking.free_text_key(strip_md(text or ""))


def _hay(texts: Iterable[str]) -> str:
    return _SEP.join(_key(t) for t in _variants(texts))


def _alnum(s: str) -> int:
    return sum(1 for ch in s if ch.isalnum())


def relative(values: Iterable[str], reference: str, texts: Iterable[str]) -> list[int]:
    """Indices des valeurs que `reference` ne montre jamais en clair mais qu'un des `texts` montre / indices of the
    values `reference` never shows in clear but one of `texts` shows.

    Le plus court des deux textes repliés est cherché d'abord (même réponse) : pour un titre, seules les quelques
    valeurs qu'il contient sont cherchées dans `reference`, et une valeur ASCII sans marque Markdown dont un mot
    manque au titre est écartée sans être repliée (condition nécessaire exacte : chaque mot d'une valeur trouvée en
    mots entiers est un mot du texte). The shorter folded text is searched first (same answer): for a title, only the
    few values it holds are looked up in `reference`, and an ASCII value without Markdown marks one of whose words is
    missing from the title is skipped without folding (exact necessary condition)."""
    hay = _hay(texts)
    if not hay:
        return []
    short = len(hay) < len(reference or "")
    words = set(_RUN.findall(hay)) if short else None
    needles: dict[str, list[int]] = {}
    for i, value in enumerate(values):
        if not isinstance(value, str):
            continue
        if (words is not None and value.isascii() and not _MD_CHARS.intersection(value)
                and not words.issuperset(_RUN.findall(value.lower()))):
            continue  # un de ses mots manque au texte : jamais trouvée / one of its words is missing: never found
        stripped = strip_md(value)
        if _alnum(stripped) < MIN_SWEEP_ALNUM:
            continue
        needle = masking.free_text_key(stripped)
        if len(needle.replace(" ", "")) < 2:
            continue
        needles.setdefault(needle, []).append(i)
    if not needles:
        return []
    if short:  # peu de texte à balayer : ses valeurs d'abord / little to sweep: its values first
        present = sorted(_present_in(hay, list(needles)))
        found = set(_absent_from(_key(reference), present)) if present else set()
    else:
        candidates = _absent_from(_key(reference), list(needles))
        found = _present_in(hay, candidates) if candidates else set()
    return sorted(i for needle in found for i in needles[needle])


def _present_in(hay: str, needles: list[str]) -> set[str]:
    """Clés présentes dans `hay`, en mots entiers (règles de key_has_value). Un seul passage d'Aho-Corasick
    (ahocorasick_rs, livré avec le moteur) donne toutes les occurrences, chevauchements compris ; les limites de mots
    sont vérifiées ensuite. Needles present in `hay` as whole words: one Aho-Corasick pass gives every occurrence,
    overlapping ones included; word boundaries are checked afterwards."""
    unique = sorted(set(needles))
    if not hay or not unique:
        return set()
    try:
        import ahocorasick_rs
    except ImportError:  # repli : une expression par clé / fallback: one regex per needle
        return {n for n in unique if re.search(r"(?<!\w)" + re.escape(n) + r"(?!\w)", hay)}
    automaton = ahocorasick_rs.AhoCorasick(unique, matchkind=ahocorasick_rs.MATCHKIND_STANDARD)
    found: set[str] = set()
    size = len(hay)
    for index, start, end in automaton.find_matches_as_indexes(hay, overlapping=True):
        needle = unique[index]
        if needle in found:
            continue
        if (start == 0 or not _WORD.match(hay, start - 1)) and (end == size or not _WORD.match(hay, end)):
            found.add(needle)
    return found


def _absent_from(ref: str, needles: list[str]) -> list[str]:
    shown = _present_in(ref, needles)
    return [n for n in needles if n not in shown]


def strict(excerpts: Iterable[str], reference: str, texts: Iterable[str]) -> list[int]:
    """Indices des extraits que `reference` ne montre jamais en clair mais qu'un des `texts` montre (règles de
    masking._excerpt_regex, marques Markdown retirées des deux côtés) / indices of the excerpts `reference` never
    shows in clear but one of `texts` shows."""
    ref_folded = masking.fold_with_map(strip_md(reference or ""))[0]
    # Repli caractère par caractère : replier les textes réunis une seule fois revient au même, en bien plus rapide.
    # Folding is per character: folding the joined texts once gives the same hay, much faster.
    hay = masking.fold_with_map(_SEP.join(strip_md(t) for t in _variants(texts)))[0]
    hits: list[int] = []
    for i, excerpt in enumerate(excerpts):
        if not isinstance(excerpt, str):
            continue
        rx = masking._excerpt_regex(strip_md(excerpt))
        if rx is None or rx.search(ref_folded):
            continue
        if rx.search(hay):
            hits.append(i)
    return hits


def masked_names(names: Iterable[str | None], values: Iterable[str], reference: str) -> set[str]:
    """Noms (de police…) qui montrent une valeur masquée que `reference` ne montre jamais en clair (règles de
    `relative`) : chacun est cherché seul, pour savoir lequel remplacer / names (fonts…) showing a masked value that
    `reference` never shows in clear (`relative` rules), each looked up alone, to know which one to replace."""
    pool = [v for v in values if isinstance(v, str)]
    candidates = sorted({n for n in names if isinstance(n, str) and n.strip()})
    out: set[str] = set()
    hits = relative(pool, reference, candidates) if pool and candidates else []
    if not hits:  # cas courant : un seul balayage / common case: a single sweep
        return out
    sub = [pool[i] for i in hits]
    for name in candidates:
        if relative(sub, reference, [name]):
            out.add(name)
    return out


def eligible(values: Iterable[str]) -> int:
    """Nombre de valeurs assez longues pour le balayage relatif (compte pour report.file.checks) / number of values
    long enough for the relative sweep."""
    return sum(1 for v in values if isinstance(v, str) and _alnum(strip_md(v)) >= MIN_SWEEP_ALNUM)


__all__ = ["decode_names", "eligible", "masked_names", "relative", "strict"]
