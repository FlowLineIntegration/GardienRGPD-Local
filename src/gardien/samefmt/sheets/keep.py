"""Listes blanches d'éléments et d'attributs des tableurs / element and attribute keep-lists of the spreadsheet
families (contrat D3, SPEC §4.1).

Chaque partie écrite suit un `Schema` : les éléments permis (avec, pour chacun, ses attributs permis), les éléments
dont le texte est un contenu, les espaces de noms qui peuvent être déclarés. `clean` applique la liste à la
construction (tout le reste est retiré : élément et son contenu, attribut, texte hors des éléments de texte) ;
`check` la vérifie sur le fichier écrit et refuse tout écart (« file_structure »), pour que la dérive ne revienne
pas. Seul le texte que le lecteur du moteur a lu (les unités) est gardé : un élément retiré ne rend jamais son texte.
Every written part follows a `Schema`: the allowed elements (each with its allowed attributes), the elements whose
text is content, the namespaces that may be declared. `clean` applies the list while building (everything else is
removed); `check` verifies it on the written file and refuses any deviation, so the drift cannot come back.

S'exécute dans le processus isolé seulement / runs in the isolated process only.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from lxml import etree

from ..errors import SamefmtError

XML_NS = "http://www.w3.org/XML/1998/namespace"
_DECL = re.compile(rb"""xmlns(?::[^\s=/>]+)?\s*=\s*(?:"([^"]*)"|'([^']*)')""")
# Valeur « structurée » d'un attribut énuméré ou numérique : chaque morceau est un nombre (avec unité), une couleur,
# une référence de cellule, une date ISO, une durée ou un mot de la liste de la famille / a "structured" value: every
# token is a number (with unit), a colour, a cell reference, an ISO date, a duration or a word of the family's list.
_NUM = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?(?:%|pt|mm|cm|in|pc|pi|px|em|deg|rad|grad)?"
_TOKEN_OK = re.compile(
    rf"{_NUM}|#?[0-9A-Fa-f]{{6}}(?:[0-9A-Fa-f]{{2}})?|\$?[A-Z]{{1,3}}\$?[1-9][0-9]{{0,6}}"
    r"(?::\$?[A-Z]{1,3}\$?[1-9][0-9]{0,6})?|-?[0-9]{1,4}-[0-9]{2}-[0-9]{2}(?:T[0-9:.]+(?:Z|[+-][0-9:]+)?)?"
    r"|-?P(?:[0-9.]+[YMWD])*(?:T(?:[0-9.]+[HMS])*)?")
_SPLIT = re.compile(r"[\s,;]+")
_NUMBER = re.compile(_NUM)
_COLOUR = re.compile(r"#?[0-9A-Fa-f]{6}(?:[0-9A-Fa-f]{2})?")
_INTEGER = re.compile(r"[-+]?(\d*)")
_MAX_DIGITS = 8  # partie entière d'un nombre de la norme : 21600000 (angle), 1048576 (ligne) / integer part limit


def _free_number(token: str) -> bool:
    """Nombre qu'aucun producteur n'écrit dans un attribut : zéro de tête (« 0698765432 », « 06 ») ou plus de huit
    chiffres avant la virgule (un numéro de téléphone, de sécurité sociale) / a number no producer writes in an
    attribute: a leading zero or more than eight integer digits (a phone or social security number)."""
    digits = _INTEGER.match(token).group(1)
    return (len(digits) >= 2 and digits[0] == "0") or len(digits) > _MAX_DIGITS


def structured(value: str, vocabulary: frozenset[str], *, colour: bool = False, data: bool = False) -> bool:
    """Valeur faite de nombres, couleurs, références, dates, durées et mots de `vocabulary` seulement. Un nombre a la
    forme d'une valeur de la norme (ni zéro de tête, ni plus de huit chiffres avant la virgule) et une valeur ne porte
    pas plus de deux nombres sans unité : « 06 98 76 54 32 » ou « 0698765432 » est un numéro, jamais une marge.
    `colour` : une couleur hexadécimale faite de chiffres est permise (attribut de couleur) ; `data` : la valeur d'une
    cellule (nombre quelconque). A value made of numbers, colours, references, dates, durations and `vocabulary`
    words only; a number has a standard value's shape and a value holds at most two numbers without unit. `colour`:
    an all-digit hex colour is allowed; `data`: a cell's value (any number)."""
    bare = 0
    for token in _SPLIT.split(value.strip()):
        if not token or token in vocabulary:
            continue
        if _NUMBER.fullmatch(token):
            if colour and _COLOUR.fullmatch(token):
                continue
            if not data and _free_number(token):
                return False
            if not token[-1].isalpha() and token[-1] != "%":
                bare += 1
            continue
        if not _TOKEN_OK.fullmatch(token):
            return False
    return data or bare <= 2


def long_number(value: str) -> bool:
    """Au moins six chiffres : une valeur numérique ainsi faite est aussi balayée (free_texts) / at least six digits:
    such a numeric value is swept too."""
    return sum(ch.isdigit() for ch in value) >= 6


@dataclass(frozen=True)
class Schema:
    elements: Mapping[str, frozenset[str]]  # balise (notation de Clark) → attributs permis / tag → allowed attributes
    texts: frozenset[str]  # balises dont le texte (et la queue des enfants) est un contenu / text-bearing tags
    namespaces: frozenset[str]  # espaces de noms qui peuvent être déclarés / namespaces that may be declared
    # Parents permis d'un élément (les éléments de texte surtout) ; absent : partout / allowed parents of an element.
    parents: Mapping[str, frozenset[str]] = field(default_factory=dict)
    # Forme d'une valeur d'attribut : (balise, attribut, valeur) → vraie si gardée / shape of an attribute value.
    values: Callable[[str, str, str], bool] | None = None
    # Valeur par défaut d'un attribut exigé dont la valeur n'a pas la forme / default of a required attribute.
    defaults: Mapping[tuple[str, str], str] = field(default_factory=dict)
    # Attributs exigés par la norme : absents, ils prennent leur valeur par défaut, sinon l'élément part (un fichier
    # sans eux est refusé par Excel) / attributes the standard requires: missing, they take their default, else the
    # element goes (Excel refuses a file without them).
    required: Mapping[str, frozenset[str]] = field(default_factory=dict)
    # Conteneurs qui exigent au moins un enfant : vides, ils partent / containers needing a child: empty, they go.
    nonempty: frozenset[str] = frozenset()


def words(text: str) -> frozenset[str]:
    """Liste écrite en une chaîne (« a b c ») → ensemble / a list written as one string → a set."""
    return frozenset(text.split())


def _qname(name: str, prefixes: Mapping[str, str], default: str | None) -> str:
    prefix, sep, local = name.partition(":")
    if not sep:
        return f"{{{default}}}{name}" if default else name
    if prefix == "xml":
        return f"{{{XML_NS}}}{local}"
    return f"{{{prefixes[prefix]}}}{local}"


def schema(prefixes: Mapping[str, str], spec: Mapping[str, Iterable[str] | str], *, element_ns: str | None = None,
           texts: Iterable[str] = (), namespaces: Iterable[str] = (),
           parents: Mapping[str, Iterable[str] | str] | None = None,
           values: Callable[[str, str, str], bool] | None = None,
           defaults: Mapping[tuple[str, str], str] | None = None,
           required: Mapping[str, Iterable[str] | str] | None = None,
           nonempty: Iterable[str] = ()) -> Schema:
    """Schéma écrit en noms préfixés (« style:style ») ; un élément sans préfixe est dans `element_ns`, un attribut
    sans préfixe n'a pas d'espace de noms / schema written with prefixed names."""
    elements: dict[str, frozenset[str]] = {}
    for name, attrs in spec.items():
        words = attrs.split() if isinstance(attrs, str) else list(attrs)
        tag = _qname(name, prefixes, element_ns)
        elements[tag] = elements.get(tag, frozenset()) | frozenset(_qname(a, prefixes, None) for a in words)
    allowed: dict[str, frozenset[str]] = {}
    for name, ups in (parents or {}).items():
        words = ups.split() if isinstance(ups, str) else list(ups)
        allowed[_qname(name, prefixes, element_ns)] = frozenset(_qname(u, prefixes, element_ns) for u in words)
    needs: dict[str, frozenset[str]] = {}
    for name, attrs in (required or {}).items():
        words = attrs.split() if isinstance(attrs, str) else list(attrs)
        needs[_qname(name, prefixes, element_ns)] = frozenset(_qname(a, prefixes, None) for a in words)
    return Schema(elements, frozenset(_qname(t, prefixes, element_ns) for t in texts), frozenset(namespaces),
                  allowed, values, dict(defaults or {}), needs,
                  frozenset(_qname(n, prefixes, element_ns) for n in nonempty))


def _misplaced(child: Any, parent: Any, sch: Schema) -> bool:
    ups = sch.parents.get(child.tag)
    return ups is not None and parent.tag not in ups


def _value_problem(el: Any, key: str, sch: Schema) -> bool:
    return sch.values is not None and not sch.values(el.tag, key, el.attrib[key])


def _drop(child: Any, keep_tail: bool) -> None:
    """Retire un élément ; sa queue reste quand le parent porte du texte / removes an element, keeping its tail when
    the parent is text-bearing."""
    parent = child.getparent()
    tail = child.tail if keep_tail else None
    if tail:
        previous = child.getprevious()
        if previous is not None:
            previous.tail = (previous.tail or "") + tail
        else:
            parent.text = (parent.text or "") + tail
    parent.remove(child)


def clean(root: Any, sch: Schema, keep_prefixes: tuple[str, ...] = ()) -> int:
    """Applique la liste blanche en place (la racine doit y figurer) ; rend le nombre de textes non vides retirés
    (contenus que le moteur n'a pas lus). Les déclarations d'espaces de noms inutilisées partent, sauf celles des
    préfixes `keep_prefixes` (les éléments écrits plus tard, à l'export, les réutilisent) / applies the keep-list in
    place; returns the number of non-empty texts removed. Unused namespace declarations go, except `keep_prefixes`
    (elements written later, at export, reuse them)."""
    if not isinstance(root.tag, str) or root.tag not in sch.elements:
        raise SamefmtError("file_structure")
    dropped = 0
    stack = [root]
    while stack:
        el = stack.pop()
        allowed = sch.elements[el.tag]
        for key in list(el.attrib):
            if key not in allowed:
                del el.attrib[key]
            elif _value_problem(el, key, sch):  # valeur sans la forme de son type / value off its type's shape
                if re.search(r"[^\W\d_]{3,}", el.attrib[key]):
                    dropped += 1
                default = sch.defaults.get((el.tag, key))
                if default is not None:
                    el.set(key, default)
                else:
                    del el.attrib[key]
        missing = [key for key in sch.required.get(el.tag, ()) if key not in el.attrib]
        for key in missing:  # attribut exigé absent : sa valeur par défaut / required attribute missing: its default
            default = sch.defaults.get((el.tag, key))
            if default is not None:
                el.set(key, default)
        parent = el.getparent()
        if parent is not None and any(key not in el.attrib for key in missing):
            if "".join(el.itertext()).strip():  # sans défaut : l'élément part / no default: the element goes
                dropped += 1
            _drop(el, parent.tag in sch.texts)
            continue
        texty = el.tag in sch.texts
        if not texty and el.text is not None and el.text.strip():
            el.text = None
            dropped += 1
        for child in list(el):
            if not isinstance(child.tag, str) or child.tag not in sch.elements or _misplaced(child, el, sch):
                if isinstance(child.tag, str) and "".join(child.itertext()).strip():
                    dropped += 1
                _drop(child, texty)
                continue
            if not texty and child.tail is not None and child.tail.strip():
                child.tail = None
                dropped += 1
            stack.append(child)
    if sch.nonempty:  # conteneur resté vide (« cols » sans « col ») : il part / container left empty: it goes
        for el in reversed(list(root.iter(*sch.nonempty))):
            if el is not root and not any(isinstance(c.tag, str) for c in el):
                _drop(el, el.getparent().tag in sch.texts)
    etree.cleanup_namespaces(root, keep_ns_prefixes=list(keep_prefixes) or None)
    return dropped


def check(root: Any, sch: Schema) -> None:
    """Refuse (« file_structure ») tout élément ou attribut hors de la liste, et tout texte hors des éléments de
    texte / refuses any element or attribute outside the list, and any text outside text-bearing elements."""
    elements, texts = sch.elements, sch.texts
    for el in root.iter():  # commentaires et instructions : balise non textuelle, refusée / comments refused
        tag = el.tag
        allowed = elements.get(tag) if isinstance(tag, str) else None
        if allowed is None:
            raise SamefmtError("file_structure")
        parent = el.getparent()
        if parent is not None and _misplaced(el, parent, sch):
            raise SamefmtError("file_structure")  # élément hors de ses parents permis / element off its parents
        for key in el.attrib:
            if key not in allowed or _value_problem(el, key, sch):
                raise SamefmtError("file_structure")
        if any(key not in el.attrib for key in sch.required.get(tag, ())):
            raise SamefmtError("file_structure")  # attribut exigé absent / required attribute missing
        if tag in sch.nonempty and not any(isinstance(c.tag, str) for c in el):
            raise SamefmtError("file_structure")  # conteneur vide / empty container
        if tag not in texts:
            text = el.text
            if text is not None and text.strip():
                raise SamefmtError("file_structure")
        tail = el.tail
        if tail is not None and tail.strip():
            parent = el.getparent()
            if parent is None or parent.tag not in texts:
                raise SamefmtError("file_structure")


def check_namespaces(raw: bytes, sch: Schema) -> None:
    """Chaque espace de noms déclaré dans la partie est permis / every namespace declared in the part is allowed."""
    for m in _DECL.finditer(raw):
        uri = (m.group(1) if m.group(1) is not None else m.group(2)).decode("utf-8", "replace")
        if uri not in sch.namespaces:
            raise SamefmtError("file_structure")


__all__ = ["Schema", "check", "check_namespaces", "clean", "long_number", "schema", "structured", "words"]
