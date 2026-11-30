"""Famille « sheet », classeur OpenDocument (.ods, .ots) : refait d'après une liste blanche / family "sheet",
OpenDocument workbook (.ods, .ots): rebuilt from a keep-list (contract §2.7 ODS, D3, addendum A2).

content.xml ne garde que les feuilles émises par le moteur ; chaque cellule lue reçoit le texte que le moteur a
rendu (chaîne simple) ou garde sa valeur (nombre, date…) sans texte d'affichage. content.xml et styles.xml suivent
chacun leur liste blanche d'éléments et d'attributs (`keep`) : formules, annotations, cadres, liens, validations,
plages nommées, tableaux croisés, scénarios, sources externes, en-têtes et pieds de page, images de fond, conditions
de style et toute extension (loext, calcext…) disparaissent. Les textes littéraux des formats de nombre sont jugés
par suites (comme dans xlsx). Tous les noms de styles sont renommés en noms neutres (« Default » gardé, « Style1 »,
« PageStyle1 », « ce1 »…), références comprises : LibreOffice nomme un style de page d'après sa feuille
(« PageStyle_<feuille> »), ce nom ne doit pas survivre au masquage de la feuille. Manifeste refait, « mimetype »
d'abord et stocké, jamais mis en forme (calamine refuse les blancs entre éléments). meta.xml, settings.xml,
vignette, images, objets et macros ne sont jamais copiés. Un modèle (.ots) devient un classeur (.ods). Relu ensuite
par le lecteur du moteur, 0 écart permis.
content.xml keeps only the emitted sheets; content.xml and styles.xml each follow their element and attribute
keep-list; number-format literals are judged by runs; every style name is renamed to a neutral one, references
included (LibreOffice names a page style after its sheet). Manifest rebuilt, mimetype first and stored, never
pretty-printed. Read back by the engine's reader, zero mismatch allowed.

S'exécute dans le processus isolé seulement / runs in the isolated process only.
"""

from __future__ import annotations

import copy
import re
from collections import Counter
from typing import Any

from lxml import etree

from ..errors import SamefmtError
from ..odf import replace_fonts
from ..package import Package, local_name, open_package, to_xml, write_zip
from ..types import ProtectJob, Target, Written
from . import (
    SheetJob,
    build_units,
    check_text,
    edits_by_cell,
    keep,
    load_payload,
    reread,
    sheet_name,
    sheet_names,
    units_from_read,
    verify,
)
from .sheetmap import render_unit as _render_unit
from .xlsx import _MAX_FORMAT_LETTERS, _UNIT_OK, _letters, check_rewrite, unit_ok

OFFICE = "urn:oasis:names:tc:opendocument:xmlns:office:1.0"
TABLE = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
TEXT = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
STYLE = "urn:oasis:names:tc:opendocument:xmlns:style:1.0"
NUMBER = "urn:oasis:names:tc:opendocument:xmlns:datastyle:1.0"
FO = "urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0"
SVG = "urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0"
MANIFEST = "urn:oasis:names:tc:opendocument:xmlns:manifest:1.0"
TABLEOOO = "http://openoffice.org/2009/table"
O, T, X, S, N = (f"{{{ns}}}" for ns in (OFFICE, TABLE, TEXT, STYLE, NUMBER))  # noqa: E741 - préfixes ODF

MIME = "application/vnd.oasis.opendocument.spreadsheet"
SOURCE_MIMES = frozenset({MIME, MIME + "-template"})
CONTENT = "content.xml"
STYLES = "styles.xml"
_ROW_GROUPS = frozenset({T + "table-row-group", T + "table-header-rows", T + "table-rows"})
_COLUMN_ELEMENTS = frozenset({T + "table-column", T + "table-columns", T + "table-header-columns",
                              T + "table-column-group"})
_CELLS = frozenset({T + "table-cell", T + "covered-table-cell"})
_VALUE_ATTRS = {"float": ("value",), "percentage": ("value",), "currency": ("value", "currency"),
                "date": ("date-value",), "time": ("time-value",), "boolean": ("boolean-value",), "string": ()}
_CELL_ATTRS = frozenset({T + "style-name", T + "number-columns-spanned", T + "number-rows-spanned",
                         T + "number-columns-repeated"})
_REMOVED_IN_BODY = {"content-validations": "rules", "named-expressions": "rules", "database-ranges": "rules",
                    "data-pilot-tables": "pivots", "dde-links": "links", "tracked-changes": "revisions",
                    "label-ranges": "rules", "consolidation": "rules"}
_TABLE_ATTRS_DROP = frozenset({T + "print-ranges", T + "protected", T + "protection-key",
                               T + "protection-key-digest-algorithm", T + "protection-key-digest-algorithm-2"})

# --- Listes blanches / keep-lists ------------------------------------------------------------------------------------

_PREFIXES = {"office": OFFICE, "table": TABLE, "text": TEXT, "style": STYLE, "number": NUMBER, "fo": FO, "svg": SVG,
             "tableooo": TABLEOOO, "manifest": MANIFEST}
_BOX = ("fo:background-color fo:border fo:border-top fo:border-bottom fo:border-left fo:border-right fo:padding "
        "fo:padding-top fo:padding-bottom fo:padding-left fo:padding-right fo:margin fo:margin-top fo:margin-bottom "
        "fo:margin-left fo:margin-right style:shadow style:border-line-width style:border-line-width-top "
        "style:border-line-width-bottom style:border-line-width-left style:border-line-width-right ")
_FONT = " ".join(f"style:{p}{s}" for p in ("font-name", "font-size", "font-style", "font-weight", "font-family",
                                           "font-family-generic", "font-pitch", "font-charset", "font-style-name",
                                           "font-size-rel", "language", "country", "script")
                 for s in ("", "-asian", "-complex") if not (p in ("language", "country", "script") and not s))
_DATA_STYLE = ("style:name number:language number:country number:script number:rfc-language-tag "
               "number:automatic-order number:format-source number:truncate-on-overflow number:transliteration-format "
               "number:transliteration-language number:transliteration-country number:transliteration-style "
               "style:volatile")
_DATE_PART = "number:style number:calendar"
_STYLE_SPEC: dict[str, str] = {
    "style:style": "style:name style:family style:parent-style-name style:next-style-name style:data-style-name "
                   "style:master-page-name style:percentage-data-style-name",
    "style:default-style": "style:family",
    "style:table-properties": "table:display table:align style:writing-mode style:width style:rel-width "
                              "fo:break-before fo:break-after style:may-break-between-rows table:border-model "
                              "style:page-number tableooo:tab-color table:tab-color " + _BOX,
    "style:table-column-properties": "style:column-width style:rel-column-width style:use-optimal-column-width "
                                     "fo:break-before fo:break-after",
    "style:table-row-properties": "style:row-height style:min-row-height style:use-optimal-row-height "
                                  "fo:break-before fo:break-after fo:background-color fo:keep-together",
    "style:table-cell-properties": "fo:wrap-option style:vertical-align style:rotation-angle style:rotation-align "
                                   "style:text-align-source style:repeat-content style:shrink-to-fit style:direction "
                                   "style:glyph-orientation-vertical style:cell-protect style:print-content "
                                   "style:decimal-places style:diagonal-bl-tr style:diagonal-tl-br "
                                   "style:writing-mode " + _BOX,
    "style:paragraph-properties": "fo:text-align fo:text-align-last fo:text-indent fo:line-height fo:keep-together "
                                  "fo:keep-with-next fo:hyphenation-ladder-count fo:widows fo:orphans "
                                  "fo:break-before fo:break-after style:writing-mode style:tab-stop-distance "
                                  "style:vertical-align style:punctuation-wrap style:font-independent-line-spacing "
                                  "style:line-break style:text-autospace style:justify-single-word "
                                  "style:line-height-at-least style:line-spacing style:auto-text-indent "
                                  "style:snap-to-layout-grid style:writing-mode-automatic " + _BOX,
    "style:tab-stops": "", "style:tab-stop": "style:position style:type",
    "style:text-properties": "fo:color fo:font-size fo:font-family fo:font-style fo:font-weight fo:font-variant "
                             "fo:text-transform fo:letter-spacing fo:text-shadow fo:language fo:country fo:script "
                             "fo:hyphenate fo:background-color style:text-underline-style style:text-underline-type "
                             "style:text-underline-width style:text-underline-color style:text-underline-mode "
                             "style:text-line-through-style style:text-line-through-type "
                             "style:text-line-through-width style:text-line-through-color "
                             "style:text-line-through-mode style:text-overline-style style:text-overline-type "
                             "style:text-overline-width style:text-overline-color style:text-overline-mode "
                             "style:text-outline style:text-position style:letter-kerning style:text-rotation-angle "
                             "style:text-rotation-scale style:font-relief style:text-emphasize style:text-blinking "
                             "style:text-scale style:text-combine style:use-window-font-color style:script-type "
                             + _FONT,
    **dict.fromkeys(("number:number-style", "number:currency-style", "number:percentage-style", "number:date-style",
                     "number:time-style", "number:boolean-style", "number:text-style"), _DATA_STYLE),
    "number:number": "number:decimal-places number:min-decimal-places number:min-integer-digits number:grouping "
                     "number:decimal-replacement number:display-factor",
    "number:embedded-text": "number:position",
    "number:scientific-number": "number:decimal-places number:min-decimal-places number:min-integer-digits "
                                "number:min-exponent-digits number:grouping number:forced-exponent-sign "
                                "number:exponent-interval",
    "number:fraction": "number:min-integer-digits number:min-numerator-digits number:min-denominator-digits "
                       "number:denominator-value number:max-denominator-value number:grouping",
    "number:currency-symbol": "number:language number:country number:script number:rfc-language-tag",
    "number:text": "", "number:text-content": "", "number:fill-character": "", "number:am-pm": "",
    "number:boolean": "", **dict.fromkeys(("number:day", "number:year", "number:era", "number:day-of-week",
                                          "number:quarter"), _DATE_PART),
    "number:month": "number:style number:textual number:possessive-form number:calendar",
    "number:week-of-year": "number:calendar", "number:hours": "number:style", "number:minutes": "number:style",
    "number:seconds": "number:style number:decimal-places",
    "office:font-face-decls": "",
    "style:font-face": "style:name svg:font-family style:font-family-generic style:font-pitch style:font-charset "
                       "style:font-adornments",
    "office:automatic-styles": "",
}
_STYLE_TEXTS = ("number:text", "number:currency-symbol", "number:embedded-text", "number:fill-character")
_ODF_NS = (OFFICE, TABLE, TEXT, STYLE, NUMBER, FO, SVG, TABLEOOO)
# Texte seulement à sa place : un paragraphe dans une cellule, un littéral de format dans un format de nombre ;
# ailleurs (colonnes, styles, déclarations de polices, mise en page) il part / text only in its place.
_DATA_STYLES = ("number:number-style number:currency-style number:percentage-style number:date-style "
                "number:time-style number:boolean-style number:text-style")
_PARENTS = {"text:p": "table:table-cell table:covered-table-cell", "text:s": "text:p", "text:tab": "text:p",
            "number:text": _DATA_STYLES, "number:currency-symbol": _DATA_STYLES,
            "number:fill-character": _DATA_STYLES, "number:text-content": "number:text-style",
            "number:embedded-text": "number:number"}
# Mots énumérés des attributs d'un classeur OpenDocument (norme ODF) / enumerated words of a workbook's attributes.
_ODS_WORDS = keep.words(
    "true false none normal bold italic oblique auto always column page even-page odd-page continuous "
    "skip-white-space font-color solid single double dotted dash long-dash dot-dash dot-dot-dash wave bold-dotted "
    "bold-dash bold-long-dash bold-dot-dash bold-dot-dot-dash bold-wave double-wave small-wave swiss roman modern "
    "decorative script system variable fixed lr-tb rl-tb tb-rl tb-lr lr rl tb ltr ttb page hanging simple left right "
    "center justify start end top bottom middle baseline automatic wrap no-wrap landscape portrait collapsing "
    "separating margins visible collapse filter hidden transparent embossed engraved accent dot circle disc above "
    "below letters lines latin asian complex ignore small-caps uppercase lowercase capitalize super sub thin medium "
    "thick fix value-type protected formula-hidden hidden-and-protected strict ideograph-alpha no-limit "
    "headers grid annotations objects charts drawings formulas zero-values horizontal vertical both all mirrored "
    "continue table-cell table-column table-row table paragraph text graphic default char short long gregorian "
    "language float percentage currency date time boolean string a A i I 1 inset outset groove ridge "
    "fixed-height scale scale-min line-height")
_LANG_ATTRS = frozenset(n for n in keep.words(
    "language country language-asian language-complex country-asian country-complex transliteration-language "
    "transliteration-country"))
_SCRIPT_ATTRS = frozenset({"script", "script-asian", "script-complex"})


def value_ok(tag: str, key: str, value: str) -> bool:
    """Valeur d'un attribut énuméré ou numérique (`_NOT_FREE`) avec la forme de son type ; les autres (noms, polices)
    sont balayés / an enumerated or numeric attribute's value has its type's shape; the others are swept."""
    attr = local_name(key)
    if attr not in _NOT_FREE:
        return True
    v = value.strip()
    if attr in _LANG_ATTRS:
        return re.fullmatch(r"[a-z]{2,3}|[A-Z]{2}|none", v) is not None
    if attr in _SCRIPT_ATTRS:
        return re.fullmatch(r"[A-Z][a-z]{3}", v) is not None
    if attr == "currency":
        return re.fullmatch(r"[A-Z]{3}", v) is not None
    if attr == "rfc-language-tag":  # une variante au plus, et balayée (free_texts) / one variant at most, and swept
        return _RFC_LANG.fullmatch(v) is not None
    if attr == "version":  # version d'ODF : un numéro de la norme / an ODF version number
        return _VERSION.fullmatch(v) is not None
    if attr in ("full-path", "media-type"):
        return True  # manifeste refait par ce module / manifest rebuilt here
    return keep.structured(v.replace("*", ""), _ODS_WORDS, colour=attr.endswith("color"), data=attr in _DATA_ATTRS)


_RFC_LANG = re.compile(r"[a-z]{2,3}(?:-[A-Z][a-z]{3})?(?:-(?:[A-Z]{2}|\d{3}))?(?:-(?:[a-z0-9]{5,8}|\d[a-z0-9]{3}))?")
_VERSION = re.compile(r"1\.[0-4]")
_DATA_ATTRS = frozenset({"value", "date-value", "time-value", "boolean-value"})  # valeur d'une cellule / cell value
_ROOT_VERSION = "1.2"  # version écrite quand celle du fichier n'en a pas la forme / written when the file's is off
_CELL_SPEC = ("table:style-name table:number-columns-spanned table:number-rows-spanned table:number-columns-repeated "
              "office:value-type office:value office:currency office:date-value office:time-value "
              "office:boolean-value")
CONTENT_SCHEMA = keep.schema(_PREFIXES, {
    **_STYLE_SPEC, "office:document-content": "office:version", "office:body": "", "office:spreadsheet": "",
    "table:table": "table:name table:style-name table:print",
    "table:table-column": "table:style-name table:number-columns-repeated table:default-cell-style-name "
                          "table:visibility",
    "table:table-columns": "", "table:table-header-columns": "", "table:table-column-group": "table:display",
    "table:table-row": "table:style-name table:number-rows-repeated table:default-cell-style-name "
                       "table:visibility",
    "table:table-rows": "", "table:table-header-rows": "", "table:table-row-group": "table:display",
    "table:table-cell": _CELL_SPEC, "table:covered-table-cell": _CELL_SPEC,
    "text:p": "", "text:s": "text:c", "text:tab": "",
}, texts=("text:p", *_STYLE_TEXTS), namespaces=_ODF_NS, parents=_PARENTS, values=value_ok,
    defaults={(f"{{{OFFICE}}}document-content", f"{{{OFFICE}}}version"): _ROOT_VERSION})
STYLES_SCHEMA = keep.schema(_PREFIXES, {
    **_STYLE_SPEC, "office:document-styles": "office:version", "office:styles": "", "office:master-styles": "",
    "style:default-page-layout": "", "style:page-layout": "style:name style:page-usage",
    "style:page-layout-properties": "fo:page-width fo:page-height style:print-orientation style:print "
                                    "style:print-page-order style:first-page-number style:scale-to "
                                    "style:scale-to-pages style:scale-to-X style:scale-to-Y style:table-centering "
                                    "style:writing-mode style:num-format " + _BOX,
    "style:header-style": "", "style:footer-style": "",
    "style:header-footer-properties": "fo:min-height svg:height style:dynamic-spacing " + _BOX,
    "style:master-page": "style:name style:page-layout-name style:next-style-name",
}, texts=_STYLE_TEXTS, namespaces=_ODF_NS, parents=_PARENTS, values=value_ok,
    defaults={(f"{{{OFFICE}}}document-styles", f"{{{OFFICE}}}version"): _ROOT_VERSION})
MANIFEST_SCHEMA = keep.schema(_PREFIXES, {
    "manifest:manifest": "manifest:version",
    "manifest:file-entry": "manifest:full-path manifest:media-type manifest:version"}, namespaces=(MANIFEST,))

# Attributs énumérés ou numériques, jamais rendus comme texte libre (liste mesurée) ; les noms de styles, de polices
# et tout le reste le sont / enumerated or numeric attributes never returned as free text (measured list).
_NOT_FREE = keep.words(
    "version value-type value date-value time-value boolean-value currency family number-columns-repeated "
    "number-rows-repeated number-columns-spanned number-rows-spanned visibility display print align border-model "
    "tab-color c full-path media-type decimal-places min-decimal-places min-integer-digits grouping display-factor "
    "position min-exponent-digits forced-exponent-sign exponent-interval min-numerator-digits "
    "min-denominator-digits denominator-value max-denominator-value style textual possessive-form calendar "
    "language country script rfc-language-tag automatic-order format-source truncate-on-overflow "
    "transliteration-format transliteration-language transliteration-country transliteration-style volatile "
    "page-usage writing-mode width rel-width break-before break-after may-break-between-rows page-number "
    "column-width rel-column-width use-optimal-column-width row-height min-row-height use-optimal-row-height "
    "keep-together wrap-option vertical-align rotation-angle rotation-align text-align-source repeat-content "
    "shrink-to-fit direction glyph-orientation-vertical cell-protect print-content diagonal-bl-tr diagonal-tl-br "
    "background-color border border-top border-bottom border-left border-right padding padding-top padding-bottom "
    "padding-left padding-right margin margin-top margin-bottom margin-left margin-right shadow border-line-width "
    "border-line-width-top border-line-width-bottom border-line-width-left border-line-width-right text-align "
    "text-align-last text-indent line-height keep-with-next hyphenation-ladder-count widows orphans "
    "tab-stop-distance punctuation-wrap font-independent-line-spacing line-break text-autospace "
    "justify-single-word line-height-at-least line-spacing auto-text-indent snap-to-layout-grid "
    "writing-mode-automatic type color font-size font-style font-weight font-variant text-transform "
    "letter-spacing text-shadow hyphenate text-underline-style text-underline-type text-underline-width "
    "text-underline-color text-underline-mode text-line-through-style text-line-through-type "
    "text-line-through-width text-line-through-color text-line-through-mode text-overline-style "
    "text-overline-type text-overline-width text-overline-color text-overline-mode text-outline text-position "
    "letter-kerning text-rotation-angle text-rotation-scale font-relief text-emphasize text-blinking text-scale "
    "text-combine use-window-font-color script-type font-size-asian font-size-complex font-style-asian "
    "font-style-complex font-weight-asian font-weight-complex font-family-generic font-family-generic-asian "
    "font-family-generic-complex font-pitch font-pitch-asian font-pitch-complex font-charset font-charset-asian "
    "font-charset-complex font-size-rel font-size-rel-asian font-size-rel-complex language-asian "
    "language-complex country-asian country-complex script-asian script-complex page-width page-height "
    "print-orientation print-page-order first-page-number scale-to scale-to-pages scale-to-X scale-to-Y "
    "table-centering num-format min-height height dynamic-spacing")
_ODF_NAME = re.compile(r"_([0-9A-Fa-f]{2})_")  # « _20_ » = espace dans un nom ODF / "_20_" = space in an ODF name

# Noms neutres des styles renommés / neutral names of renamed styles.
_FAMILY_PREFIX = {"table-cell": "ce", "table-column": "co", "table-row": "ro", "table": "ta", "paragraph": "P",
                  "text": "T", "graphic": "gr"}
_DATA_TAGS = frozenset(N + t for t in ("number-style", "currency-style", "percentage-style", "date-style",
                                       "time-style", "boolean-style", "text-style"))
_NAME_PATTERNS = {
    "common": re.compile(r"^(?:Default|Style[1-9][0-9]*)$"),
    "auto": re.compile(r"^M?(?:ce|co|ro|ta|P|T|gr|st)[1-9][0-9]*$"),
    "data": re.compile(r"^(?:M?N|NC)[1-9][0-9]*$"),
    "layout": re.compile(r"^pm[1-9][0-9]*$"),
    "master": re.compile(r"^(?:Default|PageStyle[1-9][0-9]*)$"),
}


def _expect(condition: bool, code: str = "file_structure") -> None:
    if not condition:
        raise SamefmtError(code)


def _literal_runs(style: Any) -> list[list[Any]]:
    """Suites de textes littéraux d'un format de nombre affichés côte à côte (« number:text », symbole monétaire,
    remplissage ; les propriétés de texte ne coupent pas une suite), puis chaque texte intercalé dans les chiffres /
    runs of adjacent shown literals of a number style, then each text embedded in the digits."""
    runs: list[list[Any]] = []
    current: list[Any] = []
    for child in style:
        if not isinstance(child.tag, str):
            continue
        if child.tag in (N + "text", N + "currency-symbol", N + "fill-character"):
            current.append(child)
        elif child.tag in (S + "text-properties", S + "map"):
            continue
        else:
            if current:
                runs.append(current)
            current = []
    if current:
        runs.append(current)
    runs.extend([emb] for emb in style.iter(N + "embedded-text"))
    return runs


def _neutral_numbers(root: Any, removed: Counter) -> None:
    """Textes littéraux des formats de nombre jugés par suites (une courte unité seulement, quatre lettres au plus
    par format), remplacement des décimales jugé de même ; conditions de styles (« style:map ») retirées /
    number-format literals judged by runs (a short unit only, four letters per format at most); style conditions
    removed."""
    for style in root.iter(*_DATA_TAGS):
        runs = _literal_runs(style)
        texts = ["".join("".join(el.itertext()) for el in run) for run in runs]
        ok = [unit_ok(t) for t in texts]
        numbers = [el for el in style.iter(N + "number") if el.get(N + "decimal-replacement") is not None]
        replacements = [el.get(N + "decimal-replacement") or "" for el in numbers]
        letters = sum(_letters(t) for t, good in zip(texts, ok, strict=True) if good)
        letters += sum(sum(ch.isalpha() for ch in r) for r in replacements if _UNIT_OK.match(r))
        if letters > _MAX_FORMAT_LETTERS:
            ok = [good and _letters(t) == 0 for t, good in zip(texts, ok, strict=True)]
        for run, good in zip(runs, ok, strict=True):
            if good:
                continue
            for el in run:
                for child in list(el):
                    el.remove(child)
                el.text = ""
            removed["unread_text"] += 1
        for el, value in zip(numbers, replacements, strict=True):
            if not _UNIT_OK.match(value) or (letters > _MAX_FORMAT_LETTERS and any(ch.isalpha() for ch in value)):
                del el.attrib[N + "decimal-replacement"]
                removed["unread_text"] += 1
    for el in list(root.iter(S + "map")):
        el.getparent().remove(el)
        removed["rules"] += 1


def _count_images(root: Any, removed: Counter) -> None:
    """Images de fond des styles (« style:background-image », données intégrées comprises), retirées par la liste
    blanche / style background images, removed by the keep-list."""
    for el in root.iter(S + "background-image"):
        if len(el) or any(local_name(k) == "href" for k in el.attrib):
            removed["images"] += 1


# --- Noms de styles / style names ------------------------------------------------------------------------------------

class _Names:
    """Renomme tous les styles en noms neutres, références comprises ; « Default » est gardé / renames every style
    to a neutral name, references included; "Default" is kept."""

    def __init__(self) -> None:
        self.counts: Counter = Counter()

    def _next(self, prefix: str) -> str:
        self.counts[prefix] += 1
        return f"{prefix}{self.counts[prefix]}"

    def define(self, container: Any, auto: str | None, data_prefix: str) -> dict[tuple[str, str], str]:
        """Noms des styles d'un conteneur (office:styles si `auto` est None, sinon automatiques, préfixe `auto`) /
        names of a container's styles."""
        found: dict[tuple[str, str], str] = {}
        if container is None:
            return found
        for el in container:
            if not isinstance(el.tag, str):
                continue
            name = el.get(S + "name")
            if name is None:
                continue
            if el.tag == S + "style":
                family = el.get(S + "family") or ""
                key = (family, name)
                if auto is None:
                    new = "Default" if name == "Default" else self._next("Style")
                else:
                    new = self._next(auto + _FAMILY_PREFIX.get(family, "st"))
            elif el.tag in _DATA_TAGS:
                key, new = ("data", name), self._next(data_prefix)
            elif el.tag == S + "page-layout":
                key, new = ("layout", name), self._next("pm")
            else:
                continue
            found[key] = new
            el.set(S + "name", new)
        return found

    def masters(self, container: Any) -> dict[tuple[str, str], str]:
        found: dict[tuple[str, str], str] = {}
        if container is None:
            return found
        for el in container.iter(S + "master-page"):
            name = el.get(S + "name")
            if name is None:
                continue
            new = found[("master", name)] = "Default" if name == "Default" else self._next("PageStyle")
            el.set(S + "name", new)
        return found


def _rewrite_refs(root: Any, maps: list[dict[tuple[str, str], str]]) -> None:
    """Réécrit chaque référence à un style ; une référence sans style connu est retirée (« Default » reste) /
    rewrites every style reference; a reference to no known style is removed ("Default" stays)."""
    def resolve(kind: str, name: str) -> str | None:
        for mapping in maps:
            found = mapping.get((kind, name))
            if found is not None:
                return found
        return "Default" if name == "Default" and kind not in ("data", "layout") else None

    def put(el: Any, attr: str, kind: str) -> None:
        name = el.get(attr)
        if name is None:
            return
        new = resolve(kind, name)
        if new is None:
            del el.attrib[attr]
        else:
            el.set(attr, new)

    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        tag = el.tag
        if tag == S + "style":
            family = el.get(S + "family") or ""
            put(el, S + "parent-style-name", family)
            put(el, S + "next-style-name", family)
            put(el, S + "data-style-name", "data")
            put(el, S + "percentage-data-style-name", "data")
            put(el, S + "master-page-name", "master")
        elif tag == S + "master-page":
            put(el, S + "page-layout-name", "layout")
            put(el, S + "next-style-name", "master")
        elif tag == T + "table":
            put(el, T + "style-name", "table")
        elif tag in (T + "table-column", T + "table-row"):
            put(el, T + "style-name", "table-column" if tag == T + "table-column" else "table-row")
            put(el, T + "default-cell-style-name", "table-cell")
        elif tag in _CELLS:
            put(el, T + "style-name", "table-cell")


def _rename_styles(content: Any, styles: Any | None) -> None:
    """Noms neutres pour tous les styles des deux parties, références réécrites / neutral names for every style of
    both parts, references rewritten."""
    names = _Names()
    common: dict = {}
    styles_auto: dict = {}
    masters: dict = {}
    if styles is not None:
        common = names.define(styles.find(O + "styles"), None, "NC")
        styles_auto = names.define(styles.find(O + "automatic-styles"), "M", "MN")
        masters = names.masters(styles.find(O + "master-styles"))
    content_auto = names.define(content.find(O + "automatic-styles"), "", "N")
    _rewrite_refs(content, [content_auto, common, masters])
    if styles is not None:
        _rewrite_refs(styles, [styles_auto, common, masters])


# --- Cellules / cells ----------------------------------------------------------------------------------------------

def paragraphs(text: str) -> list[Any]:
    """Texte → éléments text:p : une ligne par paragraphe, espaces en suite ou en bord en text:s, tabulations en
    text:tab (ODF réduit les blancs ; le lecteur lit text:s c=k comme k espaces) / text → text:p elements."""
    if _XML_BAD.search(text):
        raise SamefmtError("file_structure")  # caractère interdit en XML (le repli « valeurs » sait l'écrire)
    out = []
    for line in check_text(text).split("\n"):
        p = etree.Element(X + "p")
        last = None
        for m in _TOKEN.finditer(line):
            token = m.group()
            edge = m.start() == 0 or m.end() == len(line)
            if token == "\t":
                last = etree.SubElement(p, X + "tab")
            elif token[0] == " " and (len(token) > 1 or edge):
                last = etree.SubElement(p, X + "s")
                if len(token) > 1:
                    last.set(X + "c", str(len(token)))
            elif last is None:
                p.text = (p.text or "") + token
            else:
                last.tail = (last.tail or "") + token
        out.append(p)
    return out


_TOKEN = re.compile(r"\t| +|[^\t ]+")
_XML_BAD = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\U0000fffe\U0000ffff]")
_NUMBER = re.compile(r"^[0-9.,+\- ]+$")


def _set_string(cell: Any, text: str) -> None:
    for key in list(cell.attrib):
        if key not in _CELL_ATTRS:
            del cell.attrib[key]
    for child in list(cell):
        cell.remove(child)
    cell.set(O + "value-type", "string")
    for p in paragraphs(text):
        cell.append(p)


def _keep_value(cell: Any) -> None:
    """Valeur gardée (nombre, date…), texte d'affichage retiré (recalculé par le tableur) / value kept, display
    text removed (recomputed by the spreadsheet)."""
    vtype = cell.get(O + "value-type")
    kept = {O + "value-type"} | {O + a for a in _VALUE_ATTRS.get(vtype or "", ())} | _CELL_ATTRS
    for key in list(cell.attrib):
        if key not in kept:
            del cell.attrib[key]
    for child in list(cell):
        cell.remove(child)


def _clear(cell: Any) -> None:
    for key in list(cell.attrib):
        if key not in _CELL_ATTRS:
            del cell.attrib[key]
    for child in list(cell):
        cell.remove(child)


def _cell_text(cell: Any) -> str:
    """Texte d'une cellule chaîne comme le lit calamine : text:p et text:h joints par des retours à la ligne /
    the string text calamine reads."""
    parts = []
    for child in cell:
        if child.tag in (X + "p", X + "h"):
            parts.append(_inline_text(child))
    return "\n".join(parts)


def _inline_text(el: Any) -> str:
    out = [el.text or ""]
    for child in el:
        if child.tag == X + "s":
            try:
                out.append(" " * max(1, int(child.get(X + "c", "1"))))
            except ValueError:
                raise SamefmtError("file_structure") from None
        elif child.tag == X + "tab":
            out.append("\t")
        elif child.tag == X + "line-break":
            out.append("\n")
        elif child.tag in (X + "span", X + "a"):
            out.append(_inline_text(child))
        out.append(child.tail or "")
    return "".join(out)


def _reads(cell: Any) -> bool:
    """Le lecteur du moteur verrait-il une valeur dans cette cellule / would the engine's reader see a value."""
    vtype = cell.get(O + "value-type")
    if vtype is None:
        return False
    if vtype == "string":
        text = cell.get(O + "string-value")
        text = text if text is not None else _cell_text(cell)
        return bool(text) and not text.isspace()
    return any(cell.get(O + a) for a in _VALUE_ATTRS.get(vtype, ("value",))) or vtype not in _VALUE_ATTRS


def _count_removed(cell: Any, removed: Counter) -> None:
    for el in cell.iter():
        if not isinstance(el.tag, str):
            continue
        if el.tag == O + "annotation":
            removed["comments"] += 1
        elif el.tag == X + "a" and el.get("{http://www.w3.org/1999/xlink}href"):
            removed["links"] += 1
        elif local_name(el.tag) == "frame":
            removed["objects"] += 1
    if cell.get(T + "formula"):
        removed["formulas"] += 1


def _rows(container: Any) -> Any:
    for child in container:
        if child.tag == T + "table-row":
            yield child
        elif child.tag in _ROW_GROUPS:
            yield from _rows(child)


def _count(el: Any, attr: str) -> int:
    try:
        count = int(el.get(attr, "1"))
    except ValueError:
        raise SamefmtError("file_structure") from None
    _expect(count >= 1)
    return count


def _has_content(el: Any) -> bool:
    return any(isinstance(c.tag, str) for c in el) or el.get(O + "value-type") is not None


def _expand(el: Any, attr: str) -> list[Any]:
    """Répétition développée quand l'élément a un contenu (chaque copie peut recevoir sa propre sortie) /
    repeat expanded when the element holds content."""
    try:
        count = int(el.get(attr, "1"))
    except ValueError:
        raise SamefmtError("file_structure") from None
    _expect(count >= 1)
    if count == 1 or not _has_content(el):
        return [el]
    _expect(count <= 1_048_576)
    el.attrib.pop(attr)
    parent = el.getparent()
    at = parent.index(el)
    copies = [el]
    for k in range(1, count):
        clone = copy.deepcopy(el)
        parent.insert(at + k, clone)
        copies.append(clone)
    return copies


def _table(table: Any, sheet: SheetJob, removed: Counter) -> None:
    """Feuille réécrite en place : position de chaque cellule comme calamine (répétitions, cellules couvertes) /
    sheet rewritten in place: each cell placed as calamine places it."""
    for child in list(table):
        if not isinstance(child.tag, str):
            continue
        if child.tag in _COLUMN_ELEMENTS or child.tag in _ROW_GROUPS or child.tag == T + "table-row":
            continue
        name = local_name(child.tag)
        if name == "shapes":
            removed["objects"] += len(child)
        elif name in ("table-source", "dde-source"):
            removed["links"] += 1
        elif name in ("named-expressions", "conditional-formats"):
            removed["rules"] += max(1, len(child))
        elif name in ("title", "desc"):
            removed["unread_text"] += 1
        table.remove(child)
    for key in _TABLE_ATTRS_DROP:
        table.attrib.pop(key, None)
    for row in _rows(table):
        for cell in row:
            if cell.tag in _CELLS:
                _count_removed(cell, removed)
    for nested in table.iter(T + "table"):
        _expect(nested is table)  # tableau imbriqué / nested table
    seen: set[tuple[int, int]] = set()
    row_index = 0
    for row in list(_rows(table)):
        try:
            repeat = int(row.get(T + "number-rows-repeated", "1"))
        except ValueError:
            raise SamefmtError("file_structure") from None
        _expect(repeat >= 1)
        if not any(_has_content(c) for c in row if c.tag in _CELLS):
            for cell in row:
                if cell.tag in _CELLS:
                    _clear(cell)
            row_index += repeat
            continue
        for copy_row in _expand(row, T + "number-rows-repeated"):
            _row(copy_row, row_index, sheet, removed, seen)
            row_index += 1
    _expect(all(key in seen for key in sheet.cells))  # une cellule lue introuvable / an engine cell not found


def _row(row: Any, row_index: int, sheet: SheetJob, removed: Counter, seen: set[tuple[int, int]]) -> None:
    col = 0
    for cell in list(row):
        if cell.tag not in _CELLS:
            row.remove(cell)
            continue
        try:
            span = int(cell.get(T + "number-columns-repeated", "1"))
        except ValueError:
            raise SamefmtError("file_structure") from None
        _expect(span >= 1)
        targets = _expand(cell, T + "number-columns-repeated")
        if len(targets) == 1 and span > 1:  # cellules vides répétées / repeated empty cells
            _clear(cell)
            col += span
            continue
        for target in targets:
            key = (row_index, col)
            col += 1
            mapped = sheet.cells.get(key)
            if mapped is None:
                if _reads(target):  # texte que le moteur n'a pas lu / text the engine did not read
                    raise SamefmtError("file_positions")
                _clear(target)
                continue
            seen.add(key)
            vtype = target.get(O + "value-type")
            if mapped.changed:
                _set_string(target, mapped.output)
            elif type(mapped.raw) is str:
                _expect(vtype == "string")
                _set_string(target, mapped.raw)  # ce que le moteur a lu (string-value comprise) / what was read
            else:
                _expect(vtype in _VALUE_ATTRS and vtype != "string")
                _keep_value(target)


def _inventory(pkg: Package, removed: Counter) -> None:
    for name in pkg.names:
        low = name.lower()
        if low.startswith("pictures/"):
            removed["images"] += 1
        elif re.match(r"^object ?\d+/content\.xml$", low):
            removed["objects"] += 1
        elif low.startswith(("basic/", "scripts/")) and not low.endswith("/"):
            removed["macros"] = 1


def _content_root(pkg: Package) -> tuple[Any, Any]:
    content = pkg.xml(CONTENT)
    if content is None or content.tag != O + "document-content":
        raise SamefmtError("file_kind_mismatch")
    body = content.find(f"{O}body/{O}spreadsheet")
    if body is None:
        raise SamefmtError("file_kind_mismatch")
    return content, body


def _mimetype(pkg: Package) -> str:
    raw = pkg.read("mimetype")
    mime = raw.decode("ascii", errors="replace").strip() if raw is not None else ""
    if not mime:
        manifest = pkg.xml("META-INF/manifest.xml")
        if manifest is not None:
            for entry in manifest.iter(f"{{{MANIFEST}}}file-entry"):
                if entry.get(f"{{{MANIFEST}}}full-path") == "/":
                    mime = entry.get(f"{{{MANIFEST}}}media-type") or ""
    return mime


def _hidden_tables(*roots: Any) -> set[str]:
    """Styles de feuille masquée (table:display="false"), dans content.xml ou styles.xml / hidden-sheet styles."""
    hidden = set()
    for root in roots:
        if root is None:
            continue
        for style in root.iter(S + "style"):
            props = style.find(S + "table-properties")
            if props is not None and props.get(T + "display") == "false":
                hidden.add(style.get(S + "name") or "")
    return hidden


def _package(content: Any, styles: Any | None) -> bytes:
    manifest = etree.Element(f"{{{MANIFEST}}}manifest", nsmap={"manifest": MANIFEST})
    version = content.get(O + "version") or ""
    if not _VERSION.fullmatch(version):  # jamais une valeur du fichier sans sa forme / never an off-shape value
        version = _ROOT_VERSION
        content.set(O + "version", version)
    manifest.set(f"{{{MANIFEST}}}version", version)
    entries = [("/", MIME), (CONTENT, "text/xml")] + ([(STYLES, "text/xml")] if styles is not None else [])
    for path, mtype in entries:
        entry = etree.SubElement(manifest, f"{{{MANIFEST}}}file-entry")
        entry.set(f"{{{MANIFEST}}}full-path", path)
        entry.set(f"{{{MANIFEST}}}media-type", mtype)
        if path == "/":
            entry.set(f"{{{MANIFEST}}}version", version)
    parts = [("mimetype", MIME.encode("ascii"), True), (CONTENT, to_xml(content, standalone=None), False)]
    if styles is not None:
        parts.append((STYLES, to_xml(styles, standalone=None), False))
    parts.append(("META-INF/manifest.xml", to_xml(manifest, standalone=None), False))
    return write_zip(parts)


def _clean_styles(styles: Any | None, removed: Counter) -> Any | None:
    if styles is None:
        return None
    if styles.tag != O + "document-styles":
        raise SamefmtError("file_structure")
    for el in list(styles):
        if el.tag == O + "scripts":
            styles.remove(el)
    for page in styles.iter(S + "master-page"):
        for child in list(page):
            if "".join(child.itertext()).strip():
                removed["unread_text"] += 1
            page.remove(child)  # en-têtes, pieds de page, dessins de la page / headers, footers, page drawings
    _count_images(styles, removed)
    _neutral_numbers(styles, removed)
    removed["unread_text"] += keep.clean(styles, STYLES_SCHEMA)
    return styles


# --- Protocole de la famille / family protocol -----------------------------------------------------------------------

def protect(data: bytes | None, job: ProtectJob) -> Written:
    """ods/ots protégé, même mise en page ; lève SamefmtError / protected ods, same layout."""
    if not data:
        raise SamefmtError("file_unreadable")
    payload = load_payload(job)
    if payload.kind != "ods":
        raise SamefmtError("file_kind_mismatch")
    pkg = open_package(data)
    if _mimetype(pkg) not in SOURCE_MIMES:
        raise SamefmtError("file_kind_mismatch")
    content, body = _content_root(pkg)
    removed: Counter = Counter()
    _inventory(pkg, removed)
    for el in list(content):
        if not isinstance(el.tag, str) or el.tag not in (O + "automatic-styles", O + "font-face-decls", O + "body"):
            if isinstance(el.tag, str) and el.tag == O + "scripts" and len(el):
                removed["macros"] = 1
            content.remove(el)
    for el in list(content.find(O + "body")):
        if el is not body:
            content.find(O + "body").remove(el)
    styles_root = pkg.xml(STYLES)
    hidden_styles = _hidden_tables(content, styles_root)
    captured = {s.source: s for s in payload.sheets}
    order: list[SheetJob] = []
    tables: list[Any] = []
    for child in list(body):
        if child.tag != T + "table":
            name = local_name(child.tag) if isinstance(child.tag, str) else ""
            if name in _REMOVED_IN_BODY:
                removed[_REMOVED_IN_BODY[name]] += max(1, len(child))
            body.remove(child)
            continue
        sheet = captured.pop(child.get(T + "name", ""), None)
        if sheet is None:
            if child.get(T + "style-name") in hidden_styles:
                removed["hidden"] += 1
                body.remove(child)
                continue
            raise SamefmtError("file_incomplete_read")  # feuille visible non lue / visible sheet not read
        order.append(sheet)
        tables.append(child)
    if captured or [s.index for s in order] != list(range(len(payload.sheets))) or not order:
        raise SamefmtError("file_structure")
    names = sheet_names([s.name for s in payload.sheets])
    for table, sheet, name in zip(tables, order, names, strict=True):
        _table(table, sheet, removed)
        table.set(T + "name", name)
    automatic = content.find(O + "automatic-styles")
    if automatic is not None:
        _count_images(automatic, removed)
        _neutral_numbers(automatic, removed)
    # « text » reste déclaré : l'export final écrit des text:p même dans un classeur sans texte / "text" stays
    # declared: the final export writes text:p even in a workbook without text.
    removed["unread_text"] += keep.clean(content, CONTENT_SCHEMA, ("office", "table", "text"))
    styles = _clean_styles(styles_root, removed)
    _rename_styles(content, styles)
    # Décision du propriétaire : police dont le nom montre une valeur masquée → Liberation Sans / owner's decision.
    fonts = replace_fonts([r for r in (content, styles) if r is not None], list(job.values), job.protected_md)
    out = _package(content, styles)
    verify(reread(out, "ods", payload.booleans), payload.sheets, names)
    units, meta = build_units(payload.sheets, _part, _part)
    meta["booleans"] = list(payload.booleans)
    meta["sheets"] = len(payload.sheets)
    removed["properties"] = 1 + fonts
    return Written(out, units, {k: int(v) for k, v in removed.items() if v}, meta)


def _part(_index: int, _is_name: bool = False) -> str:
    return CONTENT


def read_units(data: bytes, target: Target, meta: dict) -> list[tuple[str, str, str]]:
    booleans = meta.get("booleans") or ["VRAI", "FAUX"]
    if not (isinstance(booleans, list) and len(booleans) == 2):
        raise SamefmtError("file_unchecked_text")
    return units_from_read(reread(data, "ods", (str(booleans[0]), str(booleans[1]))), meta, _part, _part)


def render_unit(text: str, unit: Any) -> str:
    return _render_unit(text, unit)


def rewrite(data: bytes, target: Target, meta: dict, edits: dict) -> bytes:
    """Version finale : cellules et noms modifiés écrits en chaînes simples ; relu ensuite, 0 écart / final
    version: edited cells and names written as plain strings; read back, zero mismatch."""
    cells, names = edits_by_cell(edits, _part)
    booleans = meta.get("booleans") or ["VRAI", "FAUX"]
    booleans = (str(booleans[0]), str(booleans[1]))
    before = reread(data, "ods", booleans)
    pkg = open_package(data)
    content, body = _content_root(pkg)
    tables = [t for t in body if t.tag == T + "table"]
    _expect(len(tables) == len(before))
    used: set[str] = set()
    new_names = [sheet_name(names.get(i, t.get(T + "name", "")), used) for i, t in enumerate(tables)]
    for i, (table, name) in enumerate(zip(tables, new_names, strict=True)):
        table.set(T + "name", name)
        todo = dict(cells.get(i, {}))
        row_index = 0
        # `protect` a développé toute répétition qui porte un contenu : une unité n'est jamais répétée /
        # `protect` expanded every repeat holding content: a unit is never repeated.
        for row in _rows(table):
            repeat = _count(row, T + "number-rows-repeated")
            col = 0
            for cell in row:
                if cell.tag not in _CELLS:
                    continue
                span = _count(cell, T + "number-columns-repeated")
                key = (row_index, col)
                if key in todo and repeat == 1 and span == 1:
                    text = todo.pop(key)
                    if text and not text.isspace():
                        _set_string(cell, text)
                    else:
                        _clear(cell)
                col += span
            row_index += repeat
        _expect(not todo, "file_unchecked_text")
    styles = pkg.xml(STYLES)
    out = _package(content, styles)
    check_rewrite(before, cells, new_names, reread(out, "ods", booleans))
    return out


def _decoded(value: str) -> list[str]:
    """Formes lisibles d'un nom ODF (« _20_ » → espace, « _ » → espace) / readable forms of an ODF name."""
    if "_" not in value:
        return []
    decoded = _ODF_NAME.sub(lambda m: chr(int(m.group(1), 16)), value)
    return [decoded, decoded.replace("_", " "), value.replace("_", " ")]


def free_texts(data: bytes, target: Target) -> list[str]:
    """Chaque nœud de texte et chaque valeur d'attribut hors des unités (les lignes de cellules et les noms de
    feuilles sont des unités, balayées à part), sauf les attributs énumérés ou numériques (`_NOT_FREE`) de moins de
    six chiffres et qui ne sont pas une étiquette de langue ; les noms ODF sont aussi rendus décodés (« _20_ » →
    espace) / every text node and attribute value outside the units, except enumerated or numeric attributes of fewer
    than six digits that are not a language tag; ODF names are also given decoded."""
    pkg = open_package(data)
    out: list[str] = []
    for name in pkg.names:
        if name.endswith("/") or name == "mimetype":
            continue
        root = pkg.xml(name)
        if root is None:
            continue
        stack = [root]
        while stack:
            el = stack.pop()
            if not isinstance(el.tag, str) or el.tag == T + "table-row":
                continue
            if el.text and el.text.strip():
                out.append(el.text)
            for child in el:
                if child.tail and child.tail.strip():
                    out.append(child.tail)
            for key, value in el.attrib.items():
                if not value or key == T + "name":
                    continue
                # Un attribut énuméré ou numérique n'est pas balayé, sauf une étiquette de langue ou une valeur d'au
                # moins six chiffres (un numéro y tiendrait) / an enumerated or numeric attribute is not swept, except
                # a language tag or a value of six digits or more (a phone number would fit there).
                if (local_name(key) in _NOT_FREE or _NUMBER.match(value)) \
                        and local_name(key) != "rfc-language-tag" and not keep.long_number(value):
                    continue
                out.append(value)
                out.extend(_decoded(value))
            stack.extend(el)
    return out


def _check_names(root: Any) -> None:
    """Tous les styles portent un nom neutre / every style carries a neutral name."""
    for container, kind in ((root.find(O + "styles"), "common"), (root.find(O + "automatic-styles"), "auto")):
        if container is None:
            continue
        for el in container:
            name = el.get(S + "name")
            if name is None:
                continue
            pattern = _NAME_PATTERNS["data" if el.tag in _DATA_TAGS else "layout" if el.tag == S + "page-layout"
                                     else kind]
            _expect(bool(pattern.match(name)))
    for el in root.iter(S + "master-page"):
        _expect(bool(_NAME_PATTERNS["master"].match(el.get(S + "name") or "")))


def check_structure(data: bytes, target: Target) -> None:
    """« mimetype » d'abord et stocké, manifeste == parties, content.xml et styles.xml lisibles et conformes à leur
    liste blanche (éléments, attributs, texte, espaces de noms, noms de styles neutres), relu par le lecteur du
    moteur ; lève « file_structure » / mimetype first and stored, manifest equals parts, content.xml and styles.xml
    follow their keep-list, read back."""
    try:
        import io
        import zipfile

        with zipfile.ZipFile(io.BytesIO(data)) as z:
            infos = z.infolist()
            _expect(bool(infos) and infos[0].filename == "mimetype" and infos[0].compress_type == zipfile.ZIP_STORED)
            _expect(z.read("mimetype") == MIME.encode("ascii"))
        pkg = open_package(data)
        manifest = pkg.xml("META-INF/manifest.xml")
        _expect(manifest is not None)
        listed = {e.get(f"{{{MANIFEST}}}full-path") for e in manifest.iter(f"{{{MANIFEST}}}file-entry")}
        parts = {n for n in pkg.names if not n.endswith("/") and n not in ("mimetype", "META-INF/manifest.xml")}
        _expect(listed == parts | {"/"} and parts <= {CONTENT, STYLES})
        keep.check(manifest, MANIFEST_SCHEMA)
        _expect(all(_VERSION.fullmatch(e.get(f"{{{MANIFEST}}}version") or "1.2") for e in manifest.iter()))
        keep.check_namespaces(pkg.read("META-INF/manifest.xml") or b"", MANIFEST_SCHEMA)
        content, _body = _content_root(pkg)
        keep.check(content, CONTENT_SCHEMA)
        keep.check_namespaces(pkg.read(CONTENT) or b"", CONTENT_SCHEMA)
        _check_names(content)
        styles = pkg.xml(STYLES)
        if styles is not None:
            _expect(styles.tag == O + "document-styles")
            keep.check(styles, STYLES_SCHEMA)
            keep.check_namespaces(pkg.read(STYLES) or b"", STYLES_SCHEMA)
            _check_names(styles)
        reread(data, "ods", ("VRAI", "FAUX"))
    except SamefmtError as exc:
        if exc.code == "file_timeout":
            raise
        raise SamefmtError("file_structure") from None


__all__ = ["check_structure", "free_texts", "paragraphs", "protect", "read_units", "render_unit", "rewrite"]
