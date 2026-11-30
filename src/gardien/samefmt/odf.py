"""Familles « odf_text » (.odt, .ott → .odt) et « odf_slides » (.odp, .otp → .odp) / OpenDocument families.

Le fichier protégé est REBÂTI à partir de listes de ce qui est gardé (contrat §2.7, D3), jamais nettoyé sur place :
- paquet : `mimetype` en premier et non compressé (jamais celui d'un modèle), content.xml, styles.xml et un
  META-INF/manifest.xml refait qui liste exactement ces parties ; meta.xml, settings.xml, Thumbnails, Pictures,
  Basic, Scripts, Configurations2, « Object N », ObjectReplacements, manifest.rdf et tout le reste sont laissés ;
- éléments : seuls ceux de la liste `_KEEP_ELEMENTS` (texte, mise en page, structure) restent ; un élément inconnu
  qui porte des paragraphes est remplacé par ses enfants (le convertisseur lit ces paragraphes, l'alignement retire
  ceux qu'il n'a pas lus), sinon il part avec son contenu ;
- attributs : seuls les espaces de noms OASIS de mise en page (style, text, table, draw, fo, svg, number,
  presentation, smil, dr3d), `office:version`, `loext:num-list-format` (nettoyé) et les identifiants refaits
  restent ; tout le reste part (liens, scripts, RDFa, rsid, espaces de noms étrangers…) ;
- retirés : commentaires, modifications suivies (acceptées : le texte supprimé n'est jamais lu), texte, paragraphes,
  sections et diapositives cachés, déclarations de champs et de variables, marques d'index et de table des matières,
  signets et renvois, formulaires et contrôles, macros, scripts et actions, animations et sons, diaporamas
  personnalisés, textes de remplacement (svg:title, svg:desc), polices incorporées, images de fond, lignes de
  signature, plages d'impression ;
- champs figés en leur texte affiché, sauf numéro et nombre de pages, qui restent vivants : leur texte ne reçoit
  jamais de balise ; index et tables des matières figés, liens déroulés (le texte reste, l'adresse part) ;
- images, objets, graphiques et formules remplacés par un cadre de texte visible (« [image retirée] »…) ; un
  tableau de présentation garde son texte et perd seulement son image de remplacement ;
- noms de sections, tableaux, cadres et diapositives rendus génériques (Section1, Tableau1, Cadre1, page1), renvois
  (cadres chaînés, copies, listes continuées, connecteurs) suivis ; un nom de style qui contient une valeur masquée
  est renommé ; préfixes et formats de numérotation (num-prefix, num-suffix, num-list-format) réduits aux mots de
  numérotation courants ;
- ODP : texte des pages maîtresses vidé (le convertisseur ne le lit pas), sauf les champs de numéro et de date ;
- le texte que le convertisseur n'a pas lu est retiré (compté « unread_text ») ; tout autre texte du fichier est
  vidé à la fin (seuls restent le texte des unités, la ponctuation seule, les numéros d'appel de note, les textes de
  remplacement et les littéraux de format sans lettre ni chiffre).
`free_texts` rend tout texte hors des unités et la valeur de chaque attribut gardé, sauf les identifiants refaits
(`idN`) et une courte liste mesurée d'attributs énumérés ou numériques dont la valeur a la forme attendue et compte
moins de trois chiffres : une valeur masquée restée dans un attribut fait refuser le fichier (file_residual).
`check_structure` refuse tout élément, attribut ou espace de noms hors de ces listes. Chaque unité (morceau d'un
text:p, text:h, presentation:header-decl ou footer-decl, coupé aux appels de note) est alignée sur le Markdown du
convertisseur (align.py), reçoit les balises du moteur, puis est ancrée dans protected_md. Tout ce module ne tourne
que dans le processus isolé (contrat §2.1).

The protected file is REBUILT from keep-lists (contract §2.7, D3), never scrubbed in place: mimetype first and
stored, content.xml, styles.xml and a rebuilt manifest listing exactly those parts; only listed elements (text,
layout, structure) stay, an unknown element holding paragraphs is replaced by its children (alignment removes what
the converter never read), any other is removed with its content; only the OASIS layout namespaces' attributes,
office:version, a cleaned loext:num-list-format and rebuilt ids stay. Comments, tracked changes (accepted), hidden
content, field declarations, index marks, bookmarks, forms, macros, animations, custom shows, alt text, embedded fonts,
background images, signature lines and print ranges are removed; fields and indexes are frozen (page number and count
stay live and never receive a tag), links unwrapped; images and objects become a visible placeholder, a presentation
table keeps its text and only loses its replacement image; names become generic and references follow; numbering
affixes and formats keep only common numbering words. `free_texts` returns every text outside the units and every
kept attribute value except rebuilt ids (`idN`) and a short measured allowlist of enumerated or numeric attributes
whose value has the expected shape and fewer than three digits, so a masked value left in an attribute refuses the
file.
`check_structure` refuses any element, attribute or namespace outside these lists. This module runs in the isolated
process only.
"""

from __future__ import annotations

import io
import re
import zipfile
from collections import Counter
from collections.abc import Callable, Iterator
from typing import Any

from lxml import etree

from .. import taxonomy
from . import align, sweep
from .errors import SamefmtError
from .package import open_package, parse_xml, to_xml, write_zip
from .text import page_shaped
from .types import MIME, Edit, ProtectJob, Target, Unit, Written, unit_id

# --- Espaces de noms / namespaces ----------------------------------------------------------------------------------

_OASIS = "urn:oasis:names:tc:opendocument:xmlns:"
NS: dict[str, str] = {
    "office": _OASIS + "office:1.0", "style": _OASIS + "style:1.0", "text": _OASIS + "text:1.0",
    "table": _OASIS + "table:1.0", "draw": _OASIS + "drawing:1.0", "fo": _OASIS + "xsl-fo-compatible:1.0",
    "number": _OASIS + "datastyle:1.0", "presentation": _OASIS + "presentation:1.0",
    "svg": _OASIS + "svg-compatible:1.0", "chart": _OASIS + "chart:1.0", "dr3d": _OASIS + "dr3d:1.0",
    "form": _OASIS + "form:1.0", "script": _OASIS + "script:1.0", "config": _OASIS + "config:1.0",
    "anim": _OASIS + "animation:1.0", "smil": _OASIS + "smil-compatible:1.0", "meta": _OASIS + "meta:1.0",
    "manifest": _OASIS + "manifest:1.0", "db": _OASIS + "database:1.0",
    "xlink": "http://www.w3.org/1999/xlink", "dc": "http://purl.org/dc/elements/1.1/",
    "math": "http://www.w3.org/1998/Math/MathML", "xhtml": "http://www.w3.org/1999/xhtml",
    "grddl": "http://www.w3.org/2003/g/data-view#", "xforms": "http://www.w3.org/2002/xforms",
    "dom": "http://www.w3.org/2001/xml-events", "officeooo": "http://openoffice.org/2009/office",
    "ooo": "http://openoffice.org/2004/office",
    "loext": "urn:org:documentfoundation:names:experimental:office:xmlns:loext:1.0",
    "xml": "http://www.w3.org/XML/1998/namespace",
}


def _q(name: str) -> str:
    prefix, local = name.split(":", 1)
    return f"{{{NS[prefix]}}}{local}"


def _qs(*names: str) -> frozenset[str]:
    return frozenset(_q(n) for n in names)


def _ns(tag: Any) -> str:
    return tag[1:].split("}", 1)[0] if isinstance(tag, str) and tag.startswith("{") else ""


def _local(tag: Any) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


FAMILIES = ("odf_text", "odf_slides")
_OUT_MIME = {"odf_text": MIME["odt"], "odf_slides": MIME["odp"]}
_OD = "application/vnd.oasis.opendocument."
_IN_MIMES = {
    "odf_text": frozenset({_OD + "text", _OD + "text-template", _OD + "text-master", _OD + "text-master-template"}),
    "odf_slides": frozenset({_OD + "presentation", _OD + "presentation-template"}),
}
_EXT = {"odf_text": ".odt", "odf_slides": ".odp"}
_KIND = {"odf_text": "odt", "odf_slides": "odp"}
PARTS = ("content.xml", "styles.xml")
MANIFEST = "META-INF/manifest.xml"

OFFICE_BODY, OFFICE_TEXT, OFFICE_PRESENTATION = _q("office:body"), _q("office:text"), _q("office:presentation")
_BODY = {"odf_text": OFFICE_TEXT, "odf_slides": OFFICE_PRESENTATION}
DOC_CONTENT, DOC_STYLES = _q("office:document-content"), _q("office:document-styles")
TEXT_P, TEXT_H, TEXT_SPAN, TEXT_A = _q("text:p"), _q("text:h"), _q("text:span"), _q("text:a")
TEXT_S, TEXT_TAB, TEXT_LINE_BREAK = _q("text:s"), _q("text:tab"), _q("text:line-break")
TEXT_NOTE, TEXT_NOTE_CITATION, TEXT_NOTE_BODY = _q("text:note"), _q("text:note-citation"), _q("text:note-body")
TEXT_SECTION, TEXT_HIDDEN_PARAGRAPH, TEXT_HIDDEN_TEXT = (_q("text:section"), _q("text:hidden-paragraph"),
                                                         _q("text:hidden-text"))
TEXT_STYLE_NAME, TEXT_DISPLAY, TEXT_IS_HIDDEN = _q("text:style-name"), _q("text:display"), _q("text:is-hidden")
TEXT_NAME, TEXT_INDEX_BODY, TEXT_INDEX_TITLE = _q("text:name"), _q("text:index-body"), _q("text:index-title")
TEXT_EXECUTE_MACRO, TEXT_META, TEXT_ID = _q("text:execute-macro"), _q("text:meta"), _q("text:id")
TEXT_LIST_IMAGE, TEXT_LIST_BULLET = _q("text:list-level-style-image"), _q("text:list-level-style-bullet")
TABLE_TABLE, TABLE_NAME = _q("table:table"), _q("table:name")
DRAW_FRAME, DRAW_TEXT_BOX, DRAW_PAGE, DRAW_A = (_q("draw:frame"), _q("draw:text-box"), _q("draw:page"),
                                                _q("draw:a"))
DRAW_NAME, DRAW_STYLE_NAME, DRAW_OBJECT, DRAW_IMAGE = (_q("draw:name"), _q("draw:style-name"), _q("draw:object"),
                                                       _q("draw:image"))
DRAW_CONTROL, DR3D_SCENE, DRAW_CHAIN = _q("draw:control"), _q("dr3d:scene"), _q("draw:chain-next-name")
DRAW_COPY_OF, DRAW_ID, XML_ID = _q("draw:copy-of"), _q("draw:id"), _q("xml:id")
PRES_NOTES, PRES_CLASS, PRES_VISIBILITY = (_q("presentation:notes"), _q("presentation:class"),
                                           _q("presentation:visibility"))
PRES_HEADER_DECL, PRES_FOOTER_DECL, PRES_DATE_DECL = (_q("presentation:header-decl"), _q("presentation:footer-decl"),
                                                      _q("presentation:date-time-decl"))
STYLE_STYLE, STYLE_NAME, STYLE_DISPLAY_NAME, STYLE_FAMILY = (_q("style:style"), _q("style:name"),
                                                             _q("style:display-name"), _q("style:family"))
STYLE_TEXT_PROPS, STYLE_PAGE_PROPS = _q("style:text-properties"), _q("style:drawing-page-properties")
STYLE_LEADER_TEXT, STYLE_MAP, STYLE_CONDITION = _q("style:leader-text"), _q("style:map"), _q("style:condition")
MASTER_PAGE, HANDOUT_MASTER = _q("style:master-page"), _q("style:handout-master")
NUMBER_TEXT, NUMBER_CURRENCY = _q("number:text"), _q("number:currency-symbol")
XLINK_HREF, MATH_MATH = _q("xlink:href"), _q("math:math")
LOEXT_SIGNATURE = _q("loext:signatureline")
MF_ENTRY, MF_PATH, MF_TYPE, MF_VERSION = (_q("manifest:file-entry"), _q("manifest:full-path"),
                                          _q("manifest:media-type"), _q("manifest:version"))
OFFICE_VERSION = _q("office:version")

HOLDER_TAGS = (TEXT_P, TEXT_H)
DECL_HOLDERS = (PRES_HEADER_DECL, PRES_FOOTER_DECL)  # lus par le convertisseur (ODP) / read by the converter (ODP)
HEADER_FOOTERS = _qs("style:header", "style:header-first", "style:header-left", "style:footer", "style:footer-first",
                     "style:footer-left")
MASTERS = (MASTER_PAGE, HANDOUT_MASTER)

# Textes de remplacement visibles : ceux d'align.py (mêmes mots que Word et PowerPoint) / visible placeholders: the
# align.py ones (same words as Word and PowerPoint).
_PLACEHOLDER_TEXTS = align.PLACEHOLDER_TEXTS

# --- Ce qui est gardé ou retiré / what is kept or removed -----------------------------------------------------------

_CONTENT_TOP = _qs("office:font-face-decls", "office:automatic-styles", "office:body")
_STYLES_TOP = _qs("office:font-face-decls", "office:styles", "office:automatic-styles", "office:master-styles")
# Éléments retirés avec leur contenu, partout, avant la liste de ce qui est gardé : ils portent du texte que le
# convertisseur ne lit pas (commentaires, révisions…) et sont comptés / elements removed with their content first:
# they hold text the converter never reads, and are counted.
_DROP = _qs(
    "office:annotation", "office:annotation-end", "officeooo:annotation", "officeooo:annotation-end",
    "text:tracked-changes", "text:change", "text:change-start", "text:change-end",
    "text:user-field-decls", "text:variable-decls", "text:sequence-decls", "text:dde-connection-decls",
    "text:alphabetical-index-mark", "text:alphabetical-index-mark-start", "text:alphabetical-index-mark-end",
    "text:toc-mark", "text:toc-mark-start", "text:toc-mark-end", "text:user-index-mark",
    "text:user-index-mark-start", "text:user-index-mark-end", "text:bookmark", "text:bookmark-start",
    "text:bookmark-end", "text:reference-mark", "text:reference-mark-start", "text:reference-mark-end",
    "text:hidden-paragraph", "text:script", "text:section-source", "office:dde-source", "table:table-source",
    "table:title", "table:desc", "svg:title", "svg:desc", "draw:image-map", "draw:contour-polygon",
    "draw:contour-path", "office:forms", "office:event-listeners", "script:event-listener",
    "presentation:event-listener", "office:scripts", "presentation:animations", "presentation:sound",
    "presentation:settings", "presentation:show", "text:linenumbering-separator",
    "text:note-continuation-notice-forward", "text:note-continuation-notice-backward",
    "text:bibliography-configuration", "svg:font-face-src", "style:background-image", "draw:fill-image",
    "office:binary-data", "text:number", "text:alphabetical-index-auto-mark-file",
    # Déclarations de tableur permises dans un texte (messages d'aide, noms, plages) / spreadsheet declarations.
    "table:calculation-settings", "table:content-validations", "table:label-ranges", "table:named-expressions",
    "table:database-ranges", "table:data-pilot-tables", "table:consolidation", "table:dde-links",
    "table:tracked-changes", "table:scenario")
_DROP_NS = frozenset(NS[p] for p in ("dc", "meta", "anim", "form", "script", "xforms", "chart"))
_COMMENTS = _qs("office:annotation", "officeooo:annotation")
_MACROS = _qs("office:scripts", "office:event-listeners", "script:event-listener", "presentation:event-listener",
              "text:script")
_BG_IMAGES = _qs("style:background-image", "draw:fill-image")
_INDEXES = _qs("text:table-of-content", "text:illustration-index", "text:table-index", "text:object-index",
               "text:user-index", "text:alphabetical-index", "text:bibliography")
_OBJECT_CHILDREN = _qs("draw:image", "draw:object", "draw:object-ole", "draw:plugin", "draw:applet",
                       "draw:floating-frame") | {LOEXT_SIGNATURE}
# Contenu de texte d'un cadre : un cadre qui en porte n'est jamais un objet (tableau de présentation avec son image de
# remplacement) / text content of a frame: such a frame is never an object (presentation table + replacement image).
_FRAME_TEXT = (TABLE_TABLE, DRAW_TEXT_BOX)
# Gardés dans un paragraphe (le reste est déroulé : champs, liens, méta) / kept inside a paragraph (rest unwrapped).
_INLINE_KEEP = _qs("text:span", "text:s", "text:tab", "text:line-break", "text:soft-page-break", "text:ruby",
                   "text:ruby-base", "text:ruby-text", "text:page-number", "text:page-count", "presentation:header",
                   "presentation:footer", "presentation:date-time")
# Champs vivants des pages maîtresses ODP seulement / live fields of ODP master pages only.
_MASTER_ONLY = _qs("text:date", "text:time")
_MASTER_LIVE = _INLINE_KEEP | _MASTER_ONLY
# Champs vivants : leur texte (numéro de page en cache) ne reçoit jamais de balise et reste tel quel / live fields:
# their cached text never receives a tag and stays as it is.
_LIVE_FIELDS = _qs("text:page-number", "text:page-count", "presentation:header", "presentation:footer",
                   "presentation:date-time") | _MASTER_ONLY
_CONTENT_CONTROLS = _qs("loext:content-control", "loext:contentcontrol")
_VIRTUAL = {TEXT_TAB: "\t", TEXT_LINE_BREAK: "\n"}
_NESTED_NS = frozenset({NS["draw"], NS["dr3d"], NS["table"]})
_GEOMETRY = tuple(_q(n) for n in (
    "text:anchor-type", "text:anchor-page-number", "svg:x", "svg:y", "svg:width", "svg:height", "draw:z-index",
    "draw:style-name", "draw:text-style-name", "presentation:style-name", "draw:layer", "draw:transform",
    "style:rel-width", "style:rel-height", "table:end-x", "table:end-y"))

# Liste des éléments gardés (texte, mise en page, structure) ; tout autre élément part / element keep-list.
_KEEP_ELEMENTS = _qs(
    # racines et parties / roots and parts
    "office:document-content", "office:document-styles", "office:font-face-decls", "office:automatic-styles",
    "office:styles", "office:master-styles", "office:body", "office:text", "office:presentation",
    # styles et pages / styles and pages
    "style:style", "style:default-style", "style:default-page-layout", "style:page-layout",
    "style:page-layout-properties", "style:header-style", "style:footer-style", "style:header-footer-properties",
    "style:master-page", "style:handout-master", "style:presentation-page-layout", "style:font-face",
    "style:text-properties", "style:paragraph-properties", "style:section-properties", "style:ruby-properties",
    "style:list-level-properties", "style:list-level-label-alignment", "style:graphic-properties",
    "style:drawing-page-properties", "style:table-properties", "style:table-column-properties",
    "style:table-row-properties", "style:table-cell-properties", "style:tab-stops", "style:tab-stop",
    "style:drop-cap", "style:columns", "style:column", "style:column-sep", "style:footnote-sep", "style:map",
    "style:header", "style:header-left", "style:header-first", "style:footer", "style:footer-left",
    "style:footer-first",
    # listes, plans et notes / lists, outlines and notes
    "text:list-style", "text:list-level-style-number", "text:list-level-style-bullet", "text:outline-style",
    "text:outline-level-style", "text:notes-configuration", "text:linenumbering-configuration",
    # texte / text
    "text:p", "text:h", "text:span", "text:s", "text:tab", "text:line-break", "text:soft-page-break",
    "text:list", "text:list-item", "text:list-header", "text:numbered-paragraph", "text:section", "text:note",
    "text:note-citation", "text:note-body", "text:ruby", "text:ruby-base", "text:ruby-text",
    "text:page-number", "text:page-count", "text:date", "text:time",
    # tableaux / tables
    "table:table", "table:table-column", "table:table-columns", "table:table-column-group",
    "table:table-header-columns", "table:table-row", "table:table-rows", "table:table-row-group",
    "table:table-header-rows", "table:table-cell", "table:covered-table-cell", "table:table-template",
    "table:first-row", "table:last-row", "table:first-column", "table:last-column", "table:body",
    "table:even-rows", "table:odd-rows", "table:even-columns", "table:odd-columns", "table:background",
    # dessins / drawings
    "draw:page", "draw:frame", "draw:text-box", "draw:g", "draw:custom-shape", "draw:enhanced-geometry",
    "draw:equation", "draw:handle", "draw:rect", "draw:line", "draw:polyline", "draw:polygon",
    "draw:regular-polygon", "draw:path", "draw:circle", "draw:ellipse", "draw:connector", "draw:caption",
    "draw:measure", "draw:glue-point", "draw:page-thumbnail", "draw:layer-set", "draw:layer", "draw:gradient",
    "draw:hatch", "draw:marker", "draw:stroke-dash", "draw:opacity", "svg:linearGradient", "svg:radialGradient",
    "svg:stop",
    # présentation / presentation
    "presentation:notes", "presentation:header-decl", "presentation:footer-decl", "presentation:date-time-decl",
    "presentation:placeholder", "presentation:header", "presentation:footer", "presentation:date-time",
    # formats de nombre / number formats
    "number:number-style", "number:currency-style", "number:percentage-style", "number:date-style",
    "number:time-style", "number:boolean-style", "number:text-style", "number:number", "number:scientific-number",
    "number:fraction", "number:currency-symbol", "number:text", "number:text-content", "number:embedded-text",
    "number:fill-character", "number:day", "number:month", "number:year", "number:era", "number:day-of-week",
    "number:week-of-year", "number:quarter", "number:hours", "number:minutes", "number:seconds", "number:am-pm",
    "number:boolean")

# Attributs : espaces de noms gardés (mise en page OASIS), puis les exceptions / attribute keep-list: kept
# namespaces (OASIS layout), then the exceptions.
_KEEP_ATTR_NS = frozenset(NS[p] for p in ("style", "text", "table", "draw", "fo", "svg", "number", "presentation",
                                          "smil", "dr3d"))
_LOEXT_KEEP = _qs("loext:num-list-format")  # nettoyé comme num-prefix / cleaned like num-prefix
# Attributs retirés dans les espaces gardés (texte libre, liens, protections, valeurs) / removed in kept namespaces.
_DROP_ATTRS = _qs(
    "table:formula", "table:content-validation-name", "table:condition", "table:protected", "table:protection-key",
    "table:protection-key-digest-algorithm", "text:protection-key", "text:protection-key-digest-algorithm",
    "text:protected", "text:condition", "text:string-value", "text:label", "text:global", "text:description",
    "presentation:pages", "presentation:start-page", "presentation:show", "draw:data", "draw:engine",
    "draw:nav-order", "draw:notify-on-update-of-ranges")
_RANGE_RE = re.compile(r"range|address")  # plages et adresses de cellules (print-ranges…) / cell ranges, addresses
_IDS = (XML_ID, DRAW_ID)
# Renvois vers un identifiant refait / references to a rebuilt id.
_ID_REFS = _qs("text:continue-list", "text:list-id", "draw:start-shape", "draw:end-shape", "draw:caption-id")
_ID_RE = re.compile(r"id\d+")
_AFFIXES = _qs("style:num-prefix", "style:num-suffix")
_NUM_FORMATS = _qs("style:num-list-format", "loext:num-list-format")
_PLACEHOLDER_RE = re.compile(r"(%(?:10|[1-9])%)")  # « %1% » à « %10% » d'un format de numérotation / placeholder
# Condition d'un style:map (style conditionnel, format de nombre) : une fonction sans argument, comparée ou non à un
# nombre ; toute autre forme (texte libre) fait partir le style:map / style:map condition: an argument-less function,
# optionally compared to a number; any other shape (free text) removes the style:map.
_CONDITION_RE = re.compile(r"[a-z-]+\(\)(?:\s*(?:<=|>=|!=|=|<|>)\s*[-+]?\d+(?:[.,]\d+)?)?")
TABLE_TEMPLATE = _q("table:table-template")
# Renvois vers une définition nommée : sans définition, le renvoi part (calque, modèle de tableau) / references to a
# named definition: without one, the reference goes (layer, table template).
_DEF_REFS = {_q("draw:layer"): (_q("draw:layer"), DRAW_NAME), _q("table:template-name"): (TABLE_TEMPLATE, TABLE_NAME)}
# Définitions dont le nom est du texte libre / definitions whose name is free text.
_DRAW_DEFS = _qs("draw:gradient", "draw:hatch", "draw:marker", "draw:stroke-dash", "draw:opacity", "draw:layer",
                 "svg:linearGradient", "svg:radialGradient")
# draw:name gardé : cadres et pages (renommés), définitions, équations (« f0 », renvoyées par « ?f0 ») / kept draw:name.
_DRAW_NAMED = _DRAW_DEFS | _qs("draw:frame", "draw:page", "draw:equation")
DRAW_LAYER = _q("draw:layer")  # élément (définition) et attribut (renvoi) / element (definition) and attribute (ref)
# Calques standard de LibreOffice, gardés ; un autre nom de calque devient « CalqueN » / LibreOffice standard layers,
# kept; any other layer name becomes "CalqueN".
_STD_LAYERS = frozenset({"layout", "background", "backgroundobjects", "controls", "measurelines"})
_GENERIC = {(DRAW_FRAME, DRAW_NAME): re.compile(r"Cadre\d+"), (DRAW_PAGE, DRAW_NAME): re.compile(r"page\d+"),
            (TABLE_TABLE, TABLE_NAME): re.compile(r"Tableau\d+"), (TEXT_SECTION, TEXT_NAME): re.compile(r"Section\d+"),
            (TEXT_NOTE, TEXT_ID): re.compile(r"(?:ftn|edn)\d+"),
            (DRAW_LAYER, DRAW_NAME): re.compile(r"Calque\d+|" + "|".join(sorted(_STD_LAYERS)))}
# Mots de numérotation gardés dans un préfixe ou suffixe de liste (jamais lus par le convertisseur, donc sans contrôle
# possible) / numbering words kept in a list prefix or suffix (never read by the converter, so uncheckable).
NUMBERING_WORDS = frozenset({
    "article", "articles", "chapitre", "section", "annexe", "partie", "titre", "etape", "point", "clause", "livre",
    "paragraphe", "alinea", "tome", "volume", "chapter", "part", "step", "appendix", "annex", "item", "art", "chap",
    "sect", "page", "no", "n", "num", "fig", "figure", "tableau", "table", "question", "reponse", "q", "r"})
_WORD_RE = re.compile(r"[^\W\d_]+")
_CURRENCY_RE = re.compile(r"[^\w\s]{1,3}|[A-Z]{3}")

# Balayage : attributs énumérés, numériques ou identifiants refaits, laissés hors de free_texts quand leur valeur a la
# forme attendue (nombre, longueur, couleur, mot de la liste). Liste mesurée : les attributs typés les plus fréquents
# des fichiers d'essai (PowerPoint, fixtures). Tout autre attribut est balayé.
# Sweep: enumerated, numeric or rebuilt-id attributes kept out of free_texts when their value has the expected shape;
# measured list (most frequent typed attributes of the sample files). Every other attribute is swept.
_PLAIN_ATTRS = _qs(
    "office:version",
    "fo:font-size", "fo:color", "fo:font-style", "fo:font-weight", "fo:font-variant", "fo:letter-spacing",
    "fo:text-transform", "fo:line-height", "fo:margin", "fo:margin-top", "fo:margin-bottom", "fo:margin-left",
    "fo:margin-right", "fo:padding", "fo:padding-top", "fo:padding-bottom", "fo:padding-left", "fo:padding-right",
    "fo:text-indent", "fo:text-align", "fo:wrap-option", "fo:background-color", "fo:page-width", "fo:page-height",
    "fo:border", "fo:border-top", "fo:border-bottom", "fo:border-left", "fo:border-right", "fo:country",
    "fo:language", "fo:min-height", "fo:hyphenate",
    "style:family", "style:class", "style:text-underline-style", "style:text-underline-type",
    "style:text-underline-width", "style:text-underline-mode", "style:text-underline-color",
    "style:text-line-through-style", "style:text-line-through-type", "style:text-line-through-width",
    "style:text-line-through-color", "style:text-position", "style:font-size-asian", "style:font-size-complex",
    "style:font-style-asian", "style:font-style-complex", "style:font-weight-asian", "style:font-weight-complex",
    "style:letter-kerning", "style:font-family-generic", "style:font-pitch", "style:writing-mode",
    "style:vertical-align", "style:punctuation-wrap", "style:tab-stop-distance", "style:num-format",
    "style:shrink-to-fit", "style:font-independent-line-spacing", "style:print-orientation", "style:row-height",
    "style:column-width", "style:rel-width", "style:rel-height", "style:position", "style:width",
    "text:level", "text:space-before", "text:min-label-width", "text:outline-level", "text:anchor-type",
    "text:display", "text:fixed", "text:select-page", "text:note-class", "text:c", "text:start-value",
    "text:list-level-position-and-space-mode", "text:number-lines", "text:offset", "text:footnotes-position",
    "text:start-numbering-at",
    "draw:auto-grow-height", "draw:auto-grow-width", "draw:fill", "draw:fill-color", "draw:stroke",
    "draw:stroke-linejoin", "draw:textarea-horizontal-align", "draw:textarea-vertical-align", "draw:opacity",
    "draw:background-size", "draw:z-index", "draw:page-number", "draw:protected", "draw:modifiers",
    "presentation:class", "presentation:object", "presentation:placeholder", "presentation:display-date-time",
    "presentation:display-footer", "presentation:display-header", "presentation:display-page-number",
    "presentation:background-visible", "presentation:background-objects-visible", "presentation:visibility",
    "presentation:transition-type", "presentation:transition-speed", "presentation:source",
    "svg:x", "svg:y", "svg:width", "svg:height", "svg:stroke-color", "svg:stroke-opacity", "svg:stroke-width",
    "svg:stroke-linecap", "svg:viewBox",
    "number:calendar", "number:style", "number:transliteration-style",
    "table:number-columns-repeated", "table:number-rows-repeated", "table:number-columns-spanned",
    "table:number-rows-spanned")
# Mots énumérés de ces attributs (mesurés, plus les valeurs courantes de la norme) ; un autre mot est balayé /
# enumerated words of these attributes (measured, plus the standard's common values); any other word is swept.
_ENUM_WORDS = frozenset({
    "none", "normal", "bold", "italic", "oblique", "auto", "continuous", "skip-white-space", "font-color", "solid",
    "single", "double", "dotted", "dash", "long-dash", "dot-dash", "wave", "bold-dotted", "true", "false", "swiss",
    "roman", "modern", "decorative", "script", "system", "variable", "fixed", "lr-tb", "rl-tb", "tb-rl", "tb-lr",
    "page", "hanging", "simple", "left", "right", "center", "justify", "start", "end", "top", "bottom", "middle",
    "baseline", "wrap", "no-wrap", "border", "landscape", "portrait", "scale", "scale-min", "paragraph", "text",
    "char", "as-char", "frame", "graphic", "section", "table", "table-column", "table-row", "table-cell",
    "drawing-page", "presentation", "default", "ruby", "chapter", "list", "index", "extra", "html", "current",
    "previous", "next", "footnote", "endnote", "label-alignment", "label-width-and-position", "title", "subtitle",
    "outline", "notes", "object", "orgchart", "page-number", "date-time", "header", "footer", "handout", "visible",
    "hidden", "manual", "automatic", "semi-automatic", "slow", "medium", "fast", "gregorian", "long", "short",
    "small-caps", "uppercase", "lowercase", "capitalize", "miter", "round", "bevel", "butt", "square", "gradient",
    "hatch", "bitmap", "super", "sub", "inside", "outside", "transparent", "document", "condition", "stretch",
    "repeat", "no-repeat", "full", "thin", "thick", "condensed", "expanded"})
_NUMBER_RE = re.compile(r"[-+]?(?:\d{1,5}(?:\.\d+)?|\.\d+)(?:%|in|cm|mm|pt|pc|px|em)?")
_COLOR_RE = re.compile(r"#[0-9a-fA-F]{6}")
_CODE_RE = re.compile(r"[A-Za-z]{2}")  # code de pays ou de langue : jamais assez long pour être balayé / too short
_ENCODED_RE = re.compile(r"_([0-9a-fA-F]{2,6})_")  # « Lettre_20_Dupont » : nom encodé ODF / ODF-encoded name

# Espaces de noms permis dans le fichier rendu (éléments, attributs, déclarations) / namespaces allowed in the output.
_OUT_NS = _KEEP_ATTR_NS | {NS["office"], NS["loext"], NS["xml"]}


# --- Arbres / trees ------------------------------------------------------------------------------------------------

class _Doc:
    """content.xml et styles.xml d'un paquet ODF vérifié / content.xml and styles.xml of a checked ODF package."""

    __slots__ = ("content", "family", "manifest", "media", "names", "styles")

    def __init__(self, data: bytes | None, target: Target) -> None:
        family = target.family
        if family not in FAMILIES:
            raise SamefmtError("file_internal")
        if data is None:
            raise SamefmtError("file_unreadable")
        self.family = family
        pkg = open_package(data)
        self.names = pkg.names
        raw = pkg.read("mimetype")
        if raw is not None:
            if raw.strip().decode("ascii", "replace") not in _IN_MIMES[family]:
                raise SamefmtError("file_kind_mismatch")
        elif not (pkg.has("content.xml") and pkg.has(MANIFEST)):
            raise SamefmtError("file_kind_mismatch")
        manifest = pkg.read(MANIFEST) or b""
        if b"encryption-data" in manifest:
            raise SamefmtError("file_unreadable")
        self.manifest = manifest
        self.media: dict[str, str] = {}
        if manifest:
            for entry in parse_xml(manifest).iter(MF_ENTRY):
                self.media[entry.get(MF_PATH) or ""] = entry.get(MF_TYPE) or ""
        content = pkg.xml("content.xml")
        if content is None or content.tag != DOC_CONTENT:
            raise SamefmtError("file_kind_mismatch")
        body = content.find(OFFICE_BODY)
        if body is None or body.find(_BODY[family]) is None:
            raise SamefmtError("file_kind_mismatch")
        styles = pkg.xml("styles.xml")
        if styles is not None and styles.tag != DOC_STYLES:
            raise SamefmtError("file_unreadable")
        self.content: etree._Element = content
        self.styles: etree._Element | None = styles

    def roots(self) -> list[tuple[str, etree._Element]]:
        out = [("content.xml", self.content)]
        if self.styles is not None:
            out.append(("styles.xml", self.styles))
        return out

    def body(self) -> etree._Element:
        return self.content.find(OFFICE_BODY).find(_BODY[self.family])


# --- Petites opérations sur l'arbre / small tree operations --------------------------------------------------------

def _append_text(parent: etree._Element, index: int, text: str | None) -> None:
    """Ajoute `text` juste avant l'enfant `index` de `parent` / appends `text` right before child `index`."""
    if not text:
        return
    if index == 0:
        parent.text = (parent.text or "") + text
    else:
        prev = parent[index - 1]
        prev.tail = (prev.tail or "") + text


def _drop(el: etree._Element) -> None:
    """Retire l'élément et son contenu, garde le texte qui le suit / removes the element, keeps its tail."""
    parent = el.getparent()
    if parent is None:
        return
    index = parent.index(el)
    tail, el.tail = el.tail, None
    parent.remove(el)
    _append_text(parent, index, tail)


def _unwrap(el: etree._Element) -> None:
    """Remplace l'élément par son contenu (texte et enfants) / replaces the element by its content."""
    parent = el.getparent()
    if parent is None:
        return
    index = parent.index(el)
    _append_text(parent, index, el.text)
    el.text = None
    children = list(el)
    tail, el.tail = el.tail, None
    for offset, child in enumerate(children):
        parent.insert(index + offset, child)
    parent.remove(el)
    _append_text(parent, index + len(children), tail)


def _hoist(el: etree._Element) -> bool:
    """Remplace l'élément par ses éléments enfants ; son propre texte et les queues de ses enfants, que le
    convertisseur ne lit jamais hors d'un paragraphe, partent. Rend True si un texte est parti / replaces the element
    by its child elements; its own text and its children's tails (never read outside a paragraph) go."""
    parent = el.getparent()
    if parent is None:
        return False
    index = parent.index(el)
    children = [child for child in el if isinstance(child.tag, str)]
    lost = bool((el.text or "").strip()) or any((child.tail or "").strip() for child in el)
    tail, el.tail = el.tail, None
    parent.remove(el)
    for offset, child in enumerate(children):
        child.tail = None
        parent.insert(index + offset, child)
    _append_text(parent, index + len(children), tail)
    return lost


def _remove_where(root: etree._Element, pred: Any) -> None:
    """Retire chaque élément où `pred` est vrai, sans descendre dans ce qui est retiré / removes every element where
    `pred` holds, never descending into removed ones."""
    todo = [root]
    while todo:
        el = todo.pop()
        for child in list(el):
            if not isinstance(child.tag, str) or pred(child):
                _drop(child)
            else:
                todo.append(child)


def _ancestor(el: etree._Element, tags: frozenset[str] | tuple[str, ...]) -> bool:
    node = el.getparent()
    while node is not None:
        if node.tag in tags:
            return True
        node = node.getparent()
    return False


def _is_placeholder(el: etree._Element) -> bool:
    parent = el.getparent()
    return (el.tag == TEXT_P and len(el) == 0 and parent is not None and parent.tag == DRAW_TEXT_BOX
            and (el.text or "") in _PLACEHOLDER_TEXTS)


# --- Unités / units --------------------------------------------------------------------------------------------------

class Slot:
    """Texte ou queue d'un élément, lu et écrit en direct (align.rewrite_piece). Le texte d'un champ vivant (numéro ou
    nombre de pages) est verrouillé : il ne reçoit jamais de balise / an element's text or tail, read and written
    live; a live field's text (page number or count) is locked and never receives a tag."""

    __slots__ = ("attr", "el", "locked")
    tag = ""  # jamais un w:t / never a w:t

    def __init__(self, el: etree._Element, attr: str, locked: bool = False) -> None:
        self.el = el
        self.attr = attr
        self.locked = locked

    @property
    def accepts_tag(self) -> bool:
        return not self.locked

    @property
    def text(self) -> str:
        return (self.el.text if self.attr == "text" else self.el.tail) or ""

    @text.setter
    def text(self, value: str) -> None:
        if self.attr == "text":
            self.el.text = value or None
        else:
            self.el.tail = value or None

    def set(self, *_args: Any) -> None:  # xml:space n'existe pas en ODF / no xml:space in ODF
        return None

    def ident(self) -> tuple[etree._Element, str]:
        return self.el, self.attr


Piece = list[tuple[Slot | None, str]]


def _pieces(holder: etree._Element) -> list[Piece]:
    """Morceaux d'un paragraphe, coupés aux appels de note ; les cadres et formes ancrés n'en font pas partie (leur
    texte est lu à part), leur queue si (comme le convertisseur) ; le texte d'un champ vivant est verrouillé / pieces
    of a paragraph, split at note citations; anchored frames and shapes are not part of them (read apart), their
    tails are (as the converter does); a live field's text is locked."""
    pieces: list[Piece] = [[]]

    def add(el: etree._Element, attr: str, text: str | None, locked: bool) -> None:
        if text:
            pieces[-1].append((Slot(el, attr, locked), text))

    def walk(el: etree._Element, locked: bool) -> None:
        add(el, "text", el.text, locked)
        for child in el:
            tag = child.tag
            if tag == TEXT_S:
                try:
                    count = max(int(child.get(_q("text:c")) or 1), 1)
                except ValueError:
                    count = 1
                pieces[-1].append((None, " " * min(count, 16)))
            elif tag in _VIRTUAL:
                pieces[-1].append((None, _VIRTUAL[tag]))
            elif tag == TEXT_NOTE:
                pieces.append([])
            elif _ns(tag) in _NESTED_NS or tag in HOLDER_TAGS:
                pass  # lu à part / read apart
            elif isinstance(tag, str):
                walk(child, locked or tag in _LIVE_FIELDS)
            add(child, "tail", child.tail, locked)

    walk(holder, False)
    return pieces


def _piece_text(piece: Piece) -> str:
    return "".join(slot.text if slot is not None else virtual for slot, virtual in piece)


def _holders(doc: _Doc) -> Iterator[tuple[str, etree._Element]]:
    """Paragraphes lus par le convertisseur, dans l'ordre de chaque partie / paragraphs the converter reads, in each
    part's order: content (corps), styles (en-têtes et pieds de page des pages maîtresses, ODT seulement)."""
    tags = HOLDER_TAGS + (DECL_HOLDERS if doc.family == "odf_slides" else ())
    for el in doc.body().iter(*tags):
        if not _is_placeholder(el):
            yield "content.xml", el
    if doc.family == "odf_text" and doc.styles is not None:
        for master in doc.styles.iter(MASTER_PAGE):
            for child in master:
                if child.tag in HEADER_FOOTERS:
                    for el in child.iter(*HOLDER_TAGS):
                        if not _is_placeholder(el):
                            yield "styles.xml", el


_ALNUM_RE = re.compile(r"[^\W_]")  # une lettre ou un chiffre / a letter or a digit
UnitRow = tuple[str, str, etree._Element, int, Piece, str]
SlotSet = set[tuple[etree._Element, str]]


def _is_unit(text: str) -> bool:
    """Un morceau est une unité s'il porte autre chose que de la ponctuation et des blancs : lettre, chiffre ou
    symbole (✡, ♿, ☒ disent une donnée de l'article 9 ; des lettres cerclées épellent un mot), règle commune
    (align.is_unit_text). Un morceau de ponctuation seule (le « . » qui suit un appel de note, « — » dans une cellule)
    ne peut porter aucun identifiant : il n'est jamais une unité et reste tel quel. L'aligner le trouverait partout,
    et l'union des masques de tous ces endroits l'effacerait. A piece is a unit when it holds anything but
    punctuation and blanks: a letter, a digit or a symbol (common rule, align.is_unit_text). A punctuation-only piece
    cannot hold any identifier: never a unit, kept as is; aligned, it would match everywhere and the union of masks
    would erase it."""
    return align.is_unit_text(text)


def _inventory(doc: _Doc) -> tuple[list[UnitRow], SlotSet, SlotSet]:
    """En un passage : les unités (partie, clé, porteur, rang du morceau, morceau, texte ; « p17 » = 17e unité de la
    partie), leurs morceaux, et les morceaux de ponctuation seule (« . », « — », « * * * »), jamais des unités mais
    gardés tels quels / in one pass: the units, their slots, and the punctuation-only pieces (kept as they are)."""
    units: list[UnitRow] = []
    unit_slots: SlotSet = set()
    mark_slots: SlotSet = set()
    counts: Counter[str] = Counter()
    for part, holder in _holders(doc):
        for index, piece in enumerate(_pieces(holder)):
            text = _piece_text(piece)
            if _is_unit(text):
                units.append((part, f"p{counts[part]}", holder, index, piece, text))
                counts[part] += 1
                unit_slots.update(slot.ident() for slot, _v in piece if slot is not None)
            elif text.strip():
                mark_slots.update(slot.ident() for slot, _v in piece if slot is not None)
    return units, unit_slots, mark_slots


def _units(doc: _Doc) -> list[UnitRow]:
    return _inventory(doc)[0]


def _md_order(doc: _Doc) -> list[etree._Element]:
    """Porteurs dans l'ordre du Markdown du convertisseur (le curseur d'alignement le suit) : corps, puis en-têtes et
    pieds de page, puis notes ; ODP : par diapositive le titre, le reste, les notes, puis les déclarations.
    Holders in the converter's Markdown order (the alignment cursor follows it)."""
    holders = [h for _p, h in _holders(doc)]
    known = set(holders)
    order: list[etree._Element] = []
    notes: list[etree._Element] = []
    seen: set[etree._Element] = set()
    tags = HOLDER_TAGS + (DECL_HOLDERS if doc.family == "odf_slides" else ())

    def take(el: etree._Element) -> None:
        for h in el.iter(*tags):  # l'élément lui-même compris / the element itself included
            if h in known and h not in seen:
                seen.add(h)
                (notes if _ancestor(h, (TEXT_NOTE_BODY,)) else order).append(h)

    body = doc.body()
    if doc.family == "odf_text":
        take(body)
        if doc.styles is not None:
            for master in doc.styles.iter(MASTER_PAGE):
                for child in master:
                    if child.tag in HEADER_FOOTERS:
                        take(child)
    else:
        for page in body.iterchildren(DRAW_PAGE):
            title = next((c for c in page if c.tag == DRAW_FRAME and c.get(PRES_CLASS) == "title"), None)
            if title is not None:
                take(title)
            for child in page:
                if child is not title and child.tag != PRES_NOTES:
                    take(child)
            for child in page.iterchildren(PRES_NOTES):
                take(child)
        for decl in body.iterchildren(*DECL_HOLDERS):
            take(decl)
    order.extend(notes)
    order.extend(h for h in holders if h not in seen)
    return order


# --- Nettoyage par liste de ce qui est gardé / keep-list cleaning --------------------------------------------------

def _hidden_styles(doc: _Doc) -> tuple[frozenset[str], frozenset[str]]:
    """Styles cachés comme le convertisseur les lit : diapositives (visibility=hidden) et texte (display=none) /
    hidden styles as the converter reads them."""
    pages: set[str] = set()
    text: set[str] = set()
    for _part, root in doc.roots():
        for style in root.iter(STYLE_STYLE):
            family = style.get(STYLE_FAMILY)
            if family == "drawing-page":
                props = style.find(STYLE_PAGE_PROPS)
                if props is not None and props.get(PRES_VISIBILITY) == "hidden":
                    pages.add(style.get(STYLE_NAME, ""))
            elif family in ("text", "paragraph"):
                props = style.find(STYLE_TEXT_PROPS)
                if props is not None and props.get(TEXT_DISPLAY) == "none":
                    text.add(style.get(STYLE_NAME, ""))
    return frozenset(pages), frozenset(text)


def _prune_top(doc: _Doc, removed: Counter[str]) -> None:
    for child in list(doc.content):
        if child.tag not in _CONTENT_TOP:
            if child.tag == _q("office:scripts") and len(child):
                removed["macros"] = 1
            _drop(child)
    body = doc.content.find(OFFICE_BODY)
    for child in list(body):
        if child.tag != _BODY[doc.family]:
            _drop(child)
    if doc.styles is None:
        return
    for child in list(doc.styles):
        if child.tag not in _STYLES_TOP:
            if child.tag == _q("office:scripts") and len(child):
                removed["macros"] = 1
            _drop(child)
    masters = doc.styles.find(_q("office:master-styles"))
    if masters is not None and doc.family == "odf_text":
        for child in list(masters):
            if child.tag != MASTER_PAGE:
                _drop(child)
        for master in masters.iter(MASTER_PAGE):
            for child in list(master):  # le convertisseur ne lit que les en-têtes et pieds / only headers and footers
                if child.tag not in HEADER_FOOTERS:
                    _drop(child)


def _remove_hidden(doc: _Doc, removed: Counter[str]) -> None:
    hidden_pages, hidden_text = _hidden_styles(doc)
    if doc.family == "odf_slides":
        for page in list(doc.body().iterchildren(DRAW_PAGE)):
            if page.get(DRAW_STYLE_NAME) in hidden_pages:
                _drop(page)
                removed["hidden"] += 1

    def hidden(el: etree._Element) -> bool:
        tag = el.tag
        if tag == TEXT_SECTION:
            found = el.get(TEXT_DISPLAY) == "none"
        elif tag in HOLDER_TAGS:
            marker = el.find(TEXT_HIDDEN_PARAGRAPH)
            found = el.get(TEXT_STYLE_NAME) in hidden_text or (
                marker is not None and marker.get(TEXT_IS_HIDDEN) == "true")
        elif tag == TEXT_SPAN:
            found = el.get(TEXT_STYLE_NAME) in hidden_text
        else:
            found = tag == TEXT_HIDDEN_TEXT
        if found:
            removed["hidden"] += 1
        return found

    for _part, root in doc.roots():
        _remove_where(root, hidden)
        for section in root.iter(TEXT_SECTION):
            if section.get(TEXT_DISPLAY) == "condition":
                section.set(TEXT_DISPLAY, "true")


def _remove_unread(doc: _Doc, removed: Counter[str], parts: list[str]) -> None:
    if any(n.split("/", 1)[0] in ("Basic", "Scripts") for n in parts):
        removed["macros"] = 1

    def unwanted(el: etree._Element) -> bool:
        tag = el.tag
        if tag in _DROP or _ns(tag) in _DROP_NS:
            if tag in _COMMENTS:
                removed["comments"] += 1
            elif tag == _q("text:tracked-changes"):
                removed["revisions"] += sum(1 for _ in el.iter(_q("text:changed-region"))) or 1
            elif tag in _MACROS:
                removed["macros"] = 1
            elif tag in _BG_IMAGES and (el.get(XLINK_HREF) or len(el)):
                removed["images"] += 1
            return True
        return False

    for _part, root in doc.roots():
        _remove_where(root, unwanted)


def _freeze_indexes(doc: _Doc, removed: Counter[str]) -> None:
    """Tables des matières et index figés : leur texte reste, leurs modèles partent / indexes frozen."""
    for _part, root in doc.roots():
        for index in list(root.iter(*_INDEXES)):
            body = index.find(TEXT_INDEX_BODY)
            for child in list(index):
                if child is not body:
                    _drop(child)
            if body is not None:
                for title in list(body.iter(TEXT_INDEX_TITLE)):
                    _unwrap(title)
                _unwrap(body)
            _unwrap(index)
            removed["fields"] += 1


def _object_kind(frame: etree._Element, media: dict[str, str]) -> str:
    """« image », « chart », « math » ou « object », d'après le manifeste d'origine / from the source manifest."""
    for child in frame:
        if child.tag == DRAW_OBJECT:
            if child.find(MATH_MATH) is not None:
                return "math"
            href = (child.get(XLINK_HREF) or "").removeprefix("./").rstrip("/")
            kind = media.get(href + "/") or media.get(href) or ""
            if "opendocument.chart" in kind:
                return "chart"
            if "opendocument.formula" in kind:
                return "math"
            return "object"
        if child.tag in _OBJECT_CHILDREN and child.tag not in (DRAW_IMAGE, LOEXT_SIGNATURE):
            return "object"
    return "image"


def _placeholder(el: etree._Element, kind: str, lang: str) -> None:
    """Cadre de texte visible à la place de l'objet, même position et même taille / visible text box in place of the
    object, same position and size."""
    parent = el.getparent()
    index = parent.index(el)
    frame = etree.SubElement(parent, DRAW_FRAME)
    parent.insert(index, frame)
    for attr in _GEOMETRY:
        value = el.get(attr)
        if value is not None:
            frame.set(attr, value)
    if frame.get(_q("svg:width")) is None:  # un cadre sans largeur ne montrerait rien / no width shows nothing
        frame.set(_q("svg:width"), "4cm")
    box = etree.SubElement(frame, DRAW_TEXT_BOX)
    if frame.get(_q("svg:height")) is None:
        box.set(_q("fo:min-height"), "0.5cm")
    para = etree.SubElement(box, TEXT_P)
    para.text = align.placeholder_text(kind, lang)
    _drop(el)


def _replace_objects(doc: _Doc, lang: str, removed: Counter[str]) -> None:
    """Images, objets, ligne de signature : cadre visible. Un cadre qui porte un tableau ou une zone de texte reste du
    texte : seule son image de remplacement part (tableau de présentation, aperçu non compté) / images, objects,
    signature lines become a visible placeholder; a frame holding a table or a text box stays text and only loses its
    replacement image (presentation table preview, not counted)."""
    for _part, root in doc.roots():
        todo = [root]
        while todo:
            el = todo.pop()
            for child in list(el):
                tag = child.tag
                if tag == DRAW_FRAME and any(c.tag in _OBJECT_CHILDREN for c in child):
                    if any(c.tag in _FRAME_TEXT for c in child):
                        for c in list(child):
                            if c.tag in _OBJECT_CHILDREN:  # l'image d'aperçu n'est pas comptée / preview not counted
                                if c.tag == LOEXT_SIGNATURE:
                                    removed["images"] += 1
                                elif c.tag != DRAW_IMAGE:
                                    removed["objects"] += 1
                                _drop(c)
                        todo.append(child)
                        continue
                    kind = _object_kind(child, doc.media)
                elif tag in (DR3D_SCENE, DRAW_CONTROL):
                    kind = "object"
                else:
                    todo.append(child)
                    continue
                _placeholder(child, kind, lang)
                removed[align.PLACEHOLDER_COUNT[kind]] += 1


def _clean_inline(el: etree._Element, keep: frozenset[str], removed: Counter[str]) -> None:
    """Contenu d'un paragraphe : champs, méta et contrôles déroulés en leur texte affiché / paragraph content: fields,
    meta and content controls unwrapped into their shown text."""
    i = 0
    while i < len(el):
        child = el[i]
        tag = child.tag
        if tag == TEXT_NOTE or _ns(tag) in _NESTED_NS:
            i += 1
        elif tag in keep:
            _clean_inline(child, keep, removed)
            i += 1
        else:
            if tag == TEXT_EXECUTE_MACRO:
                removed["macros"] = 1
            elif tag in _CONTENT_CONTROLS or (_ns(tag) == NS["text"] and tag != TEXT_META):
                removed["fields"] += 1
            _unwrap(child)


def _clean_notes(doc: _Doc) -> None:
    """Numéros d'appel de note refaits (jamais un libellé choisi), identifiants refaits / note citations renumbered
    (never a custom label), ids rebuilt."""
    for _part, root in doc.roots():
        numbers: Counter[str] = Counter()
        for note in root.iter(TEXT_NOTE):
            kind = note.get(_q("text:note-class")) or "footnote"
            numbers[kind] += 1
            if note.get(TEXT_ID) is not None:
                note.set(TEXT_ID, f"{'edn' if kind == 'endnote' else 'ftn'}{sum(numbers.values())}")
            for child in list(note):
                if child.tag not in (TEXT_NOTE_CITATION, TEXT_NOTE_BODY):
                    _drop(child)
            citation = note.find(TEXT_NOTE_CITATION)
            if citation is not None:
                for child in list(citation):
                    _drop(child)
                citation.attrib.clear()
                citation.text = str(numbers[kind])


def _clean_paragraphs(doc: _Doc, removed: Counter[str]) -> None:
    for _part, root in doc.roots():
        for a in list(root.iter(TEXT_A, DRAW_A)):
            if a.get(XLINK_HREF):
                removed["links"] += 1
            _unwrap(a)
    masters: set[etree._Element] = set()
    if doc.family == "odf_slides" and doc.styles is not None:
        for master in doc.styles.iter(*MASTERS):
            masters.update(master.iter(*HOLDER_TAGS))
    for _part, root in doc.roots():
        for holder in list(root.iter(*HOLDER_TAGS)):
            _clean_inline(holder, _MASTER_LIVE if holder in masters else _INLINE_KEEP, removed)
    _clean_notes(doc)


def _image_bullets(doc: _Doc, removed: Counter[str]) -> None:
    """Puce image devenue puce « • » (l'image part) / picture bullet becomes a "•" bullet (the picture goes)."""
    for _part, root in doc.roots():
        for level in list(root.iter(TEXT_LIST_IMAGE)):
            bullet = etree.SubElement(level.getparent(), TEXT_LIST_BULLET)
            level.getparent().insert(level.getparent().index(level), bullet)
            for name in (_q("text:level"), _q("text:style-name")):
                if level.get(name) is not None:
                    bullet.set(name, level.get(name))
            bullet.set(_q("text:bullet-char"), "•")
            for child in list(level):
                if child.tag == _q("style:list-level-properties"):
                    bullet.append(child)
            _drop(level)
            removed["images"] += 1


def _element_kept(tag: Any, slides: bool, in_master: bool) -> bool:
    """Liste de ce qui est gardé, élément par élément ; text:date et text:time seulement dans une page maîtresse ODP
    (champs vivants) / element keep-list; text:date and text:time only in an ODP master page (live fields)."""
    return isinstance(tag, str) and tag in _KEEP_ELEMENTS and (tag not in _MASTER_ONLY or (slides and in_master))


def _keep_elements(doc: _Doc, removed: Counter[str]) -> None:
    """Un élément hors de la liste qui porte des paragraphes est remplacé par ses enfants (le convertisseur lit ces
    paragraphes ; l'alignement retire ceux qu'il n'a pas lus), sinon il part avec son contenu ; un texte qui part est
    compté « unread_text » / an element outside the keep-list holding paragraphs is replaced by its children (the
    converter reads those paragraphs; alignment removes those it did not), otherwise it goes with its content."""
    slides = doc.family == "odf_slides"
    for _part, root in doc.roots():
        # Pile plutôt qu'index : len() et el[i] parcourent les enfants avec lxml / a stack, not indexes (lxml len() and
        # el[i] walk the children).
        stack = [(child, False) for child in reversed(root)]
        while stack:
            child, in_master = stack.pop()
            tag = child.tag
            if _element_kept(tag, slides, in_master):
                inner = in_master or tag in MASTERS
                stack.extend((c, inner) for c in reversed(child))
            elif isinstance(tag, str) and any(True for _ in child.iter(*HOLDER_TAGS)):
                kids = [c for c in child if isinstance(c.tag, str)]
                if _hoist(child):
                    removed["unread_text"] += 1
                stack.extend((c, in_master) for c in reversed(kids))
            else:
                if isinstance(tag, str) and "".join(child.itertext()).strip():
                    removed["unread_text"] += 1
                _drop(child)


def _attr_kept(tag: str, name: str) -> bool:
    """Liste de ce qui est gardé, attribut par attribut / attribute keep-list."""
    ns = _ns(name)
    if name in _DROP_ATTRS:
        return False
    if ns == NS["office"]:
        return name == OFFICE_VERSION and tag in (DOC_CONTENT, DOC_STYLES)
    if ns == NS["loext"]:
        return name in _LOEXT_KEEP
    if ns == NS["xml"]:
        return name == XML_ID
    if ns == NS["table"] and _RANGE_RE.search(_local(name)):
        return False
    if name == DRAW_NAME:
        return tag in _DRAW_NAMED
    if name == TABLE_NAME:
        return tag in (TABLE_TABLE, TABLE_TEMPLATE)
    if name == TEXT_NAME:
        return tag == TEXT_SECTION
    if name == TEXT_ID:
        return tag == TEXT_NOTE
    return ns in _KEEP_ATTR_NS


def _affix(value: str) -> str:
    """Préfixe ou suffixe de numérotation : mots courants gardés, autres lettres retirées ; au-delà de trois chiffres
    (un numéro, un morceau d'IBAN ou de téléphone), tous les chiffres partent / numbering affix: common words kept,
    other letters removed; beyond three digits (a number, part of an IBAN or phone), every digit goes."""
    if not all(taxonomy.fold(w) in NUMBERING_WORDS for w in _WORD_RE.findall(value)):
        value = _WORD_RE.sub("", value)
    if sum(ch.isdigit() for ch in value) > 3:
        value = re.sub(r"\d", "", value)
    return value


def _num_list_format(value: str) -> str:
    """Format de numérotation (« Article %1%. ») : les « %N% » restent, chaque partie littérale est nettoyée comme un
    préfixe / numbering format: the "%N%" stay, each literal part is cleaned like an affix."""
    parts = _PLACEHOLDER_RE.split(value)
    return "".join(part if i % 2 else _affix(part) for i, part in enumerate(parts))


_OFFICE_VERSIONS = frozenset({"1.0", "1.1", "1.2", "1.3", "1.4"})
_WORD_SPLIT_RE = re.compile(r"\S+")
_FREE_DROPPED = _qs("style:paper-tray-name", "number:title", "style:base-cell-address")
_FORMULA_RE = re.compile(
    r"(?:\?f\d+|\$\d+|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?|[-+*/(),\s]|(?<![A-Za-z])(?:sin|cos|tan|atan2|atan|"
    r"abs|sqrt|min|max|if|left|right|top|bottom|width|height|logwidth|logheight|xstretch|ystretch|hasstroke|"
    r"hasfill|pi)(?![A-Za-z]))*")
_ISO_RE = re.compile(r"-?\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})?)?")
_DRAW_TYPE_RE = re.compile(r"[a-z][a-z0-9-]{0,40}|non-primitive")
_SMIL_RE = re.compile(r"[a-z][A-Za-z]{1,30}")
_SMIL_WORDS = frozenset(_WORD_SPLIT_RE.findall(
    "barwipe boxwipe fourboxwipe barndoorwipe diagonalwipe bowtiewipe miscdiagonalwipe veewipe barnveewipe "
    "zigzagwipe barnzigzagwipe iriswipe trianglewipe arrowheadwipe pentagonwipe hexagonwipe ellipsewipe eyewipe "
    "roundrectwipe starwipe miscshapewipe clockwipe pinwheelwipe singlesweepwipe fanwipe doublefanwipe "
    "doublesweepwipe saloondoorwipe windshieldwipe snakewipe spiralwipe parallelsnakeswipe boxsnakeswipe "
    "waterfallwipe pushwipe slidewipe fade checkerboardwipe dissolve random lefttoright toptobottom topleft "
    "topright bottomright bottomleft topcenter rightcenter bottomcenter leftcenter cornersin cornersout vertical "
    "horizontal diagonalbottomleft diagonaltopleft doublebarndoor doublediamond down left up right rectangle "
    "diamond triangle arrowhead pentagon hexagon circle oval fourpoint fivepoint sixpoint heart keyhole "
    "clockwisetwelve clockwisethree clockwisesix clockwisenine twobladevertical twobladehorizontal fourblade "
    "fromleft fromtop fromright frombottom crossfade fadetocolor fadefromcolor fadeovercolor threeblade eightblade "
    "onblade fanoutvertical fanouthorizontal faninvertical faninhorizontal combhorizontal combvertical "
    "acrosscorners"))


def _fixed_value(tag: str, name: str, value: str) -> str | None:
    """Valeur d'un attribut gardé capable de porter du texte libre, réduite à sa grammaire : la valeur elle-même si
    elle a sa forme, une valeur neutre, ou None (l'attribut part) / a kept attribute able to hold free text, reduced to
    its grammar: the value itself when shaped, a neutral value, or None (the attribute goes)."""
    if name in _FREE_DROPPED or (name == _q("text:formula") and tag in HOLDER_TAGS):
        return None
    if name == OFFICE_VERSION:
        return value if value in _OFFICE_VERSIONS else "1.2"
    if name == _q("svg:viewBox"):
        return value if re.fullmatch(r"\s*(?:[-+]?\d+(?:\.\d+)?\s+){3}[-+]?\d+(?:\.\d+)?\s*", value) else None
    if name == _q("text:bullet-char"):
        return value if len(value) <= 2 else "•"
    if name in (_q("draw:formula"), _q("draw:text-areas")):
        return value if _FORMULA_RE.fullmatch(value) else None
    if name == _q("draw:type"):
        return value if _DRAW_TYPE_RE.fullmatch(value) else None
    if name in (_q("smil:type"), _q("smil:subtype")):
        return value if _SMIL_RE.fullmatch(value) and value.lower() in _SMIL_WORDS else None
    if name in (_q("text:date-value"), _q("text:time-value")):
        return value if _ISO_RE.fullmatch(value) or re.fullmatch(r"-?P[0-9TYMDHS.]+", value) else None
    if name == _q("number:decimal-replacement"):  # « -- » d'un format monétaire, jamais un mot / never a word
        return value if _ALNUM_RE.search(value) is None else None
    return value


def _style_ref(name: str) -> bool:
    """Attribut qui renvoie à un style, une page maîtresse ou une mise en page par son nom / a reference by name."""
    local = _local(name)
    return local.endswith("style-name") or local in ("master-page-name", "page-layout-name")


def _style_names(doc: _Doc) -> set[str]:
    return {el.get(STYLE_NAME) for _p, root in doc.roots() for el in root.iter()
            if isinstance(el.tag, str) and el.get(STYLE_NAME) is not None}


def _drop_dangling(doc: _Doc) -> None:
    """Un renvoi vers un style qui n'existe dans aucune partie est du texte libre : il part / a reference to a style
    defined in no part is free text: it goes."""
    names = _style_names(doc)
    for _p, root in doc.roots():
        for el in root.iter():
            if not isinstance(el.tag, str):
                continue
            for key in [k for k in el.attrib if _style_ref(k) and el.attrib[k] not in names]:
                del el.attrib[key]


def _attr_clean(tag: str, name: str, value: str) -> bool:
    """La valeur d'un attribut gardé a-t-elle la forme que le nettoyage lui donne (contrôle de structure) / does a
    kept attribute's value have the shape cleaning gives it (structure check)."""
    if _fixed_value(tag, name, value) != value:
        return False
    if name in _AFFIXES:
        return _affix(value) == value
    if name in _NUM_FORMATS:
        return _num_list_format(value) == value
    if name == STYLE_LEADER_TEXT:
        return _ALNUM_RE.search(value) is None
    if name == STYLE_CONDITION and tag == STYLE_MAP:
        return _CONDITION_RE.fullmatch(value) is not None
    if name in _IDS or name in _ID_REFS:
        return _ID_RE.fullmatch(value) is not None
    if name in (DRAW_CHAIN, DRAW_COPY_OF):
        return _GENERIC[(DRAW_FRAME, DRAW_NAME)].fullmatch(value) is not None
    generic = _GENERIC.get((tag, name))
    if generic is not None:
        return generic.fullmatch(value) is not None
    if name == _q("draw:fill"):
        return value != "bitmap"
    return not _local(name).startswith("fill-image")


def _clean_attributes(doc: _Doc, removed: Counter[str]) -> None:
    frames: dict[str, str] = {}  # ancien nom → nom générique, pour les renvois / old → generic, for references
    linked: list[etree._Element] = []
    ids: dict[str, str] = {}  # ancien identifiant → « idN » / old id → "idN"
    referring: list[etree._Element] = []
    maps: list[etree._Element] = []  # style:map à condition libre, retirés après le parcours / removed afterwards
    layers: dict[str, str] = {}  # ancien nom de calque → « CalqueN » / old layer name → "CalqueN"
    counters: Counter[str] = Counter()
    for _part, root in doc.roots():
        for el in root.iter():
            tag = el.tag
            if not isinstance(tag, str):
                continue
            for name in list(el.attrib):
                if not _attr_kept(tag, name):
                    if name == _q("table:formula"):
                        removed["formulas"] += 1
                    del el.attrib[name]
                    continue
                value = el.get(name) or ""
                fixed = _fixed_value(tag, name, value)
                if fixed == value:
                    continue
                if _WORD_RE.search(value) and re.search(r"[^\W\d_]{3,}", value):
                    removed["unread_text"] += 1
                if fixed is None:
                    del el.attrib[name]
                else:
                    el.set(name, fixed)
            if tag == STYLE_MAP and not _CONDITION_RE.fullmatch(el.get(STYLE_CONDITION) or ""):
                maps.append(el)
            if tag == DRAW_FRAME:
                counters["frame"] += 1
                new = f"Cadre{counters['frame']}"
                old = el.get(DRAW_NAME)
                if old:
                    frames.setdefault(old, new)
                el.set(DRAW_NAME, new)
            elif tag == DRAW_PAGE:
                counters["page"] += 1
                el.set(DRAW_NAME, f"page{counters['page']}")
            elif tag == DRAW_LAYER and el.get(DRAW_NAME) not in _STD_LAYERS and el.get(DRAW_NAME) is not None:
                el.set(DRAW_NAME, layers.setdefault(el.get(DRAW_NAME), f"Calque{len(layers) + 1}"))
            if el.get(DRAW_CHAIN) is not None or el.get(DRAW_COPY_OF) is not None:
                linked.append(el)
            if tag == TABLE_TABLE:
                counters["table"] += 1
                el.set(TABLE_NAME, f"Tableau{counters['table']}")
            if tag == TEXT_SECTION:
                counters["section"] += 1
                el.set(TEXT_NAME, f"Section{counters['section']}")
            for name in _AFFIXES:
                value = el.get(name)
                if value is not None:
                    el.set(name, _affix(value))
            for name in _NUM_FORMATS:
                value = el.get(name)
                if value is not None:
                    el.set(name, _num_list_format(value))
            leader = el.get(STYLE_LEADER_TEXT)
            if leader is not None:
                leader = _ALNUM_RE.sub("", leader)
                if leader:
                    el.set(STYLE_LEADER_TEXT, leader)
                else:
                    del el.attrib[STYLE_LEADER_TEXT]
            for name in _IDS:
                value = el.get(name)
                if value is not None:
                    el.set(name, ids.setdefault(value, f"id{len(ids) + 1}"))
            if any(el.get(name) is not None for name in _ID_REFS):
                referring.append(el)
            if tag == NUMBER_TEXT and el.text:  # littéral de format : ni lettre ni chiffre / format literal
                el.text = _ALNUM_RE.sub("", el.text) or None
            elif tag == NUMBER_CURRENCY and el.text and not _CURRENCY_RE.fullmatch(el.text.strip()):
                el.text = None
            if el.get(_q("draw:fill")) == "bitmap":
                el.set(_q("draw:fill"), "none")
            for name in [n for n in el.attrib if _local(n).startswith("fill-image")]:
                del el.attrib[name]
    for el in maps:
        _drop(el)
    defined = _defined(doc)
    for _part, root in doc.roots():  # calque renommé suivi ; calque ou modèle absent : le renvoi part / renamed layer
        for el in root.iter():  # followed; missing layer or table template: the reference goes
            if el.get(DRAW_LAYER) in layers:
                el.set(DRAW_LAYER, layers[el.get(DRAW_LAYER)])
            for name, names in defined.items():
                value = el.get(name)
                if value is not None and value not in names:
                    del el.attrib[name]
    for el in linked:  # cadres chaînés et copies : le renvoi suit le nouveau nom / chains and copies follow
        for name in (DRAW_CHAIN, DRAW_COPY_OF):
            value = el.get(name)
            if value is None:
                continue
            target = frames.get(value)
            if target:
                el.set(name, target)
            else:
                del el.attrib[name]
    for el in referring:  # listes continuées, connecteurs / continued lists, connectors
        for name in _ID_REFS:
            value = el.get(name)
            if value is None:
                continue
            target = ids.get(value)
            if target:
                el.set(name, target)
            else:
                del el.attrib[name]
    _drop_dangling(doc)
    for _part, root in doc.roots():  # déclarations d'espaces de noms inutilisées (URI étrangères) / unused ns decls
        etree.cleanup_namespaces(root)


def _defined(doc: _Doc) -> dict[str, set[str]]:
    """Noms définis de chaque renvoi de _DEF_REFS (calques, modèles de tableau) / defined names of each reference."""
    out: dict[str, set[str]] = {ref: set() for ref in _DEF_REFS}
    for _part, root in doc.roots():
        for ref, (tag, attr) in _DEF_REFS.items():
            out[ref].update(el.get(attr) or "" for el in root.iter(tag))
    return out


def _decode_name(value: str) -> str:
    """Nom ODF encodé (« Lettre_20_Dupont » → « Lettre Dupont ») / ODF-encoded name decoded."""
    if "_" not in value:
        return value

    def sub(match: re.Match[str]) -> str:
        try:
            return chr(int(match.group(1), 16))
        except (ValueError, OverflowError):
            return match.group(0)

    return _ENCODED_RE.sub(sub, value)


def _with_decoded(values: list[str]) -> list[str]:
    out = list(values)
    out.extend(d for d in (_decode_name(v) for v in values) if d not in values)
    return out


def _rename_styles(doc: _Doc, values: list[str], protected_md: str) -> None:
    """Un nom de style (ou de motif, de calque) qui contient une valeur masquée est renommé, et chaque renvoi avec lui
    / a style (pattern, layer) name holding a masked value is renamed, with every reference to it."""
    _rename_named(doc, _named(doc), lambda texts: bool(sweep.relative(values, protected_md, texts)))


def _named(doc: _Doc) -> list[tuple[etree._Element, str, str]]:
    """Définitions nommées par l'utilisateur : (élément, attribut du nom, attribut du nom affiché) / user-named
    definitions."""
    defs: list[tuple[etree._Element, str, str]] = []
    for _part, root in doc.roots():
        for el in root.iter():
            if not isinstance(el.tag, str) or el.tag == _q("style:font-face"):
                continue
            if el.get(STYLE_NAME) is not None:
                defs.append((el, STYLE_NAME, STYLE_DISPLAY_NAME))
            elif el.tag in _DRAW_DEFS and el.get(DRAW_NAME) is not None:
                defs.append((el, DRAW_NAME, _q("draw:display-name")))
            elif el.tag == TABLE_TEMPLATE and el.get(TABLE_NAME) is not None:
                defs.append((el, TABLE_NAME, ""))
            elif el.tag in (PRES_HEADER_DECL, PRES_FOOTER_DECL, PRES_DATE_DECL):
                defs.append((el, _q("presentation:name"), ""))
    return defs


def _rename_named(doc: _Doc, defs: list[tuple[etree._Element, str, str]],
                  shows: Callable[[list[str]], bool]) -> bool:
    """Renomme chaque définition dont le nom montre une valeur (`shows`), chaque renvoi avec elle ; rend vrai si un
    nom a changé / renames each definition whose name shows a value, with every reference; true when one changed."""
    texts = _with_decoded([el.get(a) or "" for el, n, d in defs for a in (n, d) if a and el.get(a)])
    if not texts or not shows(texts):
        return False
    taken = {el.get(n) for el, n, _d in defs}
    mapping: dict[str, str] = {}
    number = 0
    for el, name_attr, display_attr in defs:
        names = _with_decoded([el.get(a) for a in (name_attr, display_attr) if a and el.get(a)])
        if not shows(names):
            continue
        old = el.get(name_attr)
        new = mapping.get(old)
        if new is None:
            number += 1
            while f"Style{number}" in taken:
                number += 1
            new = mapping[old] = f"Style{number}"
            taken.add(new)
        el.set(name_attr, new)
        if display_attr and el.get(display_attr) is not None:
            el.set(display_attr, new)
    defining = {(el, n) for el, n, _d in defs}
    for _part, root in doc.roots():
        for el in root.iter():
            if not isinstance(el.tag, str):
                continue
            for name, value in list(el.attrib.items()):
                if (el, name) in defining:
                    continue
                if value in mapping:
                    el.set(name, mapping[value])
                elif _local(name).endswith("class-names"):
                    el.set(name, " ".join(mapping.get(token, token) for token in value.split()))
    return bool(mapping)


NEUTRAL_FONT = "Liberation Sans"  # police neutre / neutral font
_FONT_FACE = _q("style:font-face")
_FONT_REFS = _qs("style:font-name", "style:font-name-asian", "style:font-name-complex")
_FONT_FAMILIES = _qs("fo:font-family", "style:font-family-asian", "style:font-family-complex", "svg:font-family")


def _font_key(tag: str, key: str) -> bool:
    return key in _FONT_REFS or key in _FONT_FAMILIES or (tag == _FONT_FACE and key == STYLE_NAME)


def replace_fonts(roots: list[etree._Element], values: list[str], reference: str) -> int:
    """Décision du propriétaire : chaque nom de police (déclarations de polices, renvois, familles) est balayé contre
    les valeurs masquées ; un nom touché devient Liberation Sans partout dans le paquet, au lieu de faire refuser le
    fichier (« Marianne », police de l'État et prénom). Rend le nombre de noms remplacés. Owner's decision: every
    font name is swept against the masked values; a hit becomes Liberation Sans everywhere instead of refusing."""
    found = [(el, key) for root in roots for el in root.iter() if isinstance(el.tag, str)
             for key in el.attrib if _font_key(el.tag, key)]
    names = {el.get(key) for el, key in found}
    hit = sweep.masked_names([*names, *(n.strip("'\"") for n in names if n)], values, reference)
    if not hit:
        return 0
    replaced = {n for n in names if n and (n in hit or n.strip("'\"") in hit)}
    for el, key in found:
        if el.get(key) in replaced:
            el.set(key, f"'{NEUTRAL_FONT}'" if key in _FONT_FAMILIES else NEUTRAL_FONT)
    for root in roots:  # une seule déclaration de la police neutre / a single declaration of the neutral font
        seen = False
        for face in list(root.iter(_FONT_FACE)):
            if face.get(STYLE_NAME) != NEUTRAL_FONT:
                continue
            if seen:
                _drop(face)
                continue
            seen = True
            for child in list(face):
                face.remove(child)
            face.set(_q("svg:font-family"), f"'{NEUTRAL_FONT}'")
            face.set(_q("style:font-family-generic"), "swiss")
            face.set(_q("style:font-pitch"), "variable")
    return len({n.strip("'\"") for n in replaced})


def _clean(doc: _Doc, lang: str, removed: Counter[str]) -> None:
    _prune_top(doc, removed)
    _remove_hidden(doc, removed)
    _remove_unread(doc, removed, doc.names)
    _freeze_indexes(doc, removed)
    _replace_objects(doc, lang, removed)
    _clean_paragraphs(doc, removed)
    _image_bullets(doc, removed)
    _keep_elements(doc, removed)
    _clean_attributes(doc, removed)


# --- Texte hors des unités / text outside the units -----------------------------------------------------------------

def _neutral(el: etree._Element) -> bool:
    """Texte hors unité gardé : numéro d'appel de note, texte de remplacement, littéral de format sans lettre ni
    chiffre, symbole monétaire court / non-unit text kept: note citation number, placeholder, format literal without
    letters or digits, short currency symbol."""
    tag = el.tag
    text = el.text or ""
    if tag == TEXT_NOTE_CITATION:
        return text.strip().isdigit()
    if tag == TEXT_P:
        return _is_placeholder(el)
    if tag == NUMBER_TEXT:
        return _ALNUM_RE.search(text) is None
    if tag == NUMBER_CURRENCY:
        return _CURRENCY_RE.fullmatch(text.strip()) is not None
    return False


def _outside(doc: _Doc, inventory: tuple[list[UnitRow], SlotSet, SlotSet] | None = None
             ) -> Iterator[tuple[etree._Element, str, str]]:
    """(élément, "text" | "tail", texte) de chaque texte qui n'appartient à aucune unité ni à un morceau de
    ponctuation seule / every text node outside the units and outside punctuation-only pieces."""
    unit_slots, mark_slots = (inventory or _inventory(doc))[1:]
    for _part, root in doc.roots():
        for el in root.iter():
            if el.text and (el, "text") not in unit_slots and (el, "text") not in mark_slots:
                yield el, "text", el.text
            if el is not root and el.tail and (el, "tail") not in unit_slots and (el, "tail") not in mark_slots:
                yield el, "tail", el.tail


def _scrub(doc: _Doc, inventory: tuple[list[UnitRow], SlotSet, SlotSet]) -> None:
    """Vide tout texte qui n'est ni une unité ni neutre (texte jamais lu, pages maîtresses ODP, blancs) / empties
    every text that is neither a unit nor neutral."""
    for el, attr, _text in list(_outside(doc, inventory)):
        if attr == "text" and _neutral(el):
            continue
        if attr == "text":
            el.text = None
        else:
            el.tail = None


def _stray(doc: _Doc) -> int:
    return sum(1 for el, attr, text in _outside(doc) if text.strip() and not (attr == "text" and _neutral(el)))


def _plain(name: str, value: str) -> bool:
    """Valeur d'un attribut de la liste mesurée qui a la forme attendue : nombres, longueurs, couleurs, codes de deux
    lettres et mots énumérés, ou identifiant refait / a listed attribute's value with the expected shape."""
    if name in _IDS:
        return _ID_RE.fullmatch(value) is not None
    if name not in _PLAIN_ATTRS:
        return False
    tokens = value.split()
    if sum(1 for ch in value if ch.isdigit()) >= 3:
        # Trois chiffres ou plus dans toute la valeur, points et espaces compris (« 06.98 76.54 32 ») : balayée, un
        # numéro masqué y tiendrait ; une vraie longueur ne montre jamais une valeur masquée. Three digits or more in
        # the whole value, dots and spaces included: swept, a masked number would fit; a real length never shows one.
        return False
    return all(t in _ENUM_WORDS or _NUMBER_RE.fullmatch(t) or _COLOR_RE.fullmatch(t) or _CODE_RE.fullmatch(t)
               for t in tokens)


# --- Écriture / writing ----------------------------------------------------------------------------------------------

def _manifest(doc: _Doc, parts: list[str]) -> bytes:
    version = doc.content.get(OFFICE_VERSION)
    if version not in ("1.2", "1.3", "1.4"):
        version = None
    root = etree.Element(_q("manifest:manifest"), nsmap={"manifest": NS["manifest"]})
    if version:
        root.set(MF_VERSION, version)
    entry = etree.SubElement(root, MF_ENTRY)
    entry.set(MF_PATH, "/")
    if version:
        entry.set(MF_VERSION, version)
    entry.set(MF_TYPE, _OUT_MIME[doc.family])
    for part in parts:
        entry = etree.SubElement(root, MF_ENTRY)
        entry.set(MF_PATH, part)
        entry.set(MF_TYPE, "text/xml")
    return to_xml(root, standalone=None)


def _write(doc: _Doc, manifest: bytes | None = None) -> bytes:
    """mimetype d'abord et non compressé, puis content.xml, styles.xml et le manifeste / mimetype first and stored."""
    parts = [(name, to_xml(root, standalone=None)) for name, root in doc.roots()]
    manifest = manifest if manifest is not None else _manifest(doc, [name for name, _b in parts])
    entries = [("mimetype", _OUT_MIME[doc.family].encode("ascii"), True)]
    entries.extend((name, blob, False) for name, blob in parts)
    entries.append((MANIFEST, manifest, False))
    return write_zip(entries)


# --- Protocole de famille / family protocol --------------------------------------------------------------------------

def protect(data: bytes | None, job: ProtectJob) -> Written:
    """Fichier ODF protégé : nettoyage par liste de ce qui est gardé, balises du moteur reportées par alignement
    (align.Transfer, les quatre étapes du §2.4), une unité ancrée dans protected_md par morceau de paragraphe /
    protected ODF file: keep-list cleaning, the engine's tags moved by alignment, one anchored unit per paragraph
    piece. Lève SamefmtError / raises SamefmtError."""
    doc = _Doc(data, job.target)
    removed: Counter[str] = Counter()
    _clean(doc, job.lang, removed)
    _rename_styles(doc, list(job.values), job.protected_md)
    # Polices dont le nom montre une valeur masquée : Liberation Sans, comptées avec les propriétés / such fonts:
    # Liberation Sans, counted with the properties.
    removed["properties"] += replace_fonts([root for _p, root in doc.roots()], list(job.values), job.protected_md)
    transfer = align.Transfer(job.source_md, job.protected_md, job.spans)
    anchors: dict[tuple[etree._Element, int], tuple[tuple[int, int], ...]] = {}
    for holder in _md_order(doc):  # l'ordre du Markdown, que suit le curseur / Markdown order, followed by the cursor
        for index, piece in enumerate(_pieces(holder)):
            if not _is_unit(_piece_text(piece)):
                continue  # blanc ou ponctuation seule : gardé tel quel / blank or punctuation only: kept as is
            found = transfer.place(piece)
            if found is not None:
                anchors[(holder, index)] = found
    removed["unread_text"] += transfer.unread
    inventory = _inventory(doc)
    units: list[Unit] = []
    for part, key, holder, index, _piece, _text in inventory[0]:
        found = anchors.get((holder, index))
        if found is None:  # une unité que le report n'a pas ancrée : erreur du module, jamais une fuite
            raise SamefmtError("file_unchecked_text")
        units.append(Unit(part, key, found, "t", 0))
    _scrub(doc, inventory)
    out = _write(doc)
    counts = {k: int(v) for k, v in removed.items() if v}
    counts["properties"] = counts.get("properties", 0) + 1  # meta.xml et settings.xml jamais repris / never kept
    return Written(out, units, counts, {})


def read_units(data: bytes, target: Target, meta: dict) -> list[tuple[str, str, str]]:
    """(partie, clé, texte) de chaque unité non vide, dans l'ordre et avec les clés de protect() / of every non-empty
    unit, same order and keys as protect()."""
    _ = meta
    doc = _Doc(data, target)
    return [(part, key, text) for part, key, _h, _i, _p, text in _units(doc)]


def render_unit(text: str, unit: Unit) -> str:
    """Le texte d'une unité ODF paraît tel quel dans protected_md / an ODF unit's text appears as is."""
    _ = unit
    return text


def _before(piece: Piece, index: int) -> str:
    """Dernier caractère du morceau avant l'élément `index` (« » au début) / last char of the piece before `index`."""
    for slot, virtual in reversed(piece[:index]):
        text = slot.text if slot is not None else virtual
        if text:
            return text[-1]
    return ""


def _rewrite_piece(piece: Piece, repl: list[tuple[int, int, str]]) -> None:
    """align.rewrite_piece, sauf pour un champ vivant (numéro ou nombre de pages) : il ne reçoit jamais de balise et
    garde son texte, séparé par une espace de ce qui a remplacé le texte voisin ; une unité faite de champs vivants
    seulement ne change pas (un numéro de page ne porte aucune donnée personnelle) / align.rewrite_piece, except that a
    live field never receives a tag and keeps its text, set apart by a space from what replaced the text next to it;
    a unit made of live fields only does not change (a page number holds no personal data)."""
    locked = [(i, slot, slot.text, _before(piece, i)) for i, (slot, _v) in enumerate(piece)
              if slot is not None and slot.locked]
    if not locked:
        align.rewrite_piece(piece, repl)
        return
    if not any(slot is not None and not slot.locked for slot, _v in piece):
        return
    spans: dict[int, tuple[int, int]] = {}  # position de chaque champ dans le texte de l'unité / each field's range
    pos = 0
    for i, (slot, virtual) in enumerate(piece):
        size = len(slot.text if slot is not None else virtual)
        spans[i] = (pos, pos + size)
        pos += size
    align.rewrite_piece(piece, repl)
    for i, slot, text, _prev in locked:
        lo, hi = spans[i]
        covered = any(s < hi and lo < e for s, e, _t in repl)
        # Un champ recouvert ne garde son texte que s'il a la forme d'un numéro de page (des mots dans un champ
        # recouvert par « masquer le passage » partent) / a covered field keeps its text only when number-shaped.
        slot.text = text if not covered or page_shaped(text) else ""
    locked = [(i, slot, slot.text, prev) for i, slot, _t, prev in locked]
    for i, _slot, text, prev in locked:
        now = _before(piece, i)
        if text.strip() and now and now != prev and not now.isspace():
            owner = next((s for s, _v in reversed(piece[:i]) if s is not None and not s.locked), None)
            if owner is not None:
                owner.text = owner.text + " "


def rewrite(data: bytes, target: Target, meta: dict, edits: dict[str, Edit]) -> bytes:
    """Applique les modifications (unit_id → Edit) en gardant mise en forme et structure / applies the edits keeping
    formatting and structure. Une unité absente ou changée lève SamefmtError("file_unchecked_text")."""
    _ = meta
    doc = _Doc(data, target)
    pending = dict(edits)
    for part, key, _holder, _index, piece, text in _units(doc):
        edit = pending.pop(unit_id(part, key), None)
        if edit is None:
            continue
        if edit.base != text:
            raise SamefmtError("file_unchecked_text")
        _rewrite_piece(piece, [(int(s), int(e), str(t)) for s, e, t in edit.repl])
    if pending:
        raise SamefmtError("file_unchecked_text")
    return _write(doc, doc.manifest)


def rename_for_excerpts(data: bytes, target: Target, meta: dict, excerpts: list[str], final_md: str) -> bytes:
    """Version finale : un nom de style (motif, calque) qui montre un extrait décidé que final_md ne montre plus est
    renommé comme à l'import, chaque renvoi avec lui ; sinon le fichier serait refusé sans qu'aucun texte ne montre
    l'extrait / final version: a style name showing a decided excerpt is renamed as at import, with every reference."""
    _ = meta
    if not excerpts:
        return data
    doc = _Doc(data, target)
    if not _rename_named(doc, _named(doc), lambda texts: bool(sweep.strict(excerpts, final_md, texts))):
        return data
    return _write(doc, doc.manifest)


def free_texts(data: bytes, target: Target) -> list[str]:
    """Tout texte hors des unités et la valeur de chaque attribut des parties gardées (nom ODF encodé aussi décodé),
    sauf les identifiants refaits (`idN`) et les attributs énumérés ou numériques de la liste mesurée quand leur valeur
    a la forme attendue et moins de trois chiffres (_plain) / every text outside the units and every attribute value
    of the kept parts (ODF-encoded names also decoded), except rebuilt ids (`idN`) and the listed enumerated or
    numeric attributes whose value has the expected shape and fewer than three digits."""
    doc = _Doc(data, target)
    out = [text for _el, _attr, text in _outside(doc) if text.strip()]
    for _part, root in doc.roots():
        for el in root.iter():
            for name, value in el.attrib.items():
                if value and not _plain(name, value):
                    out.append(value)
                    decoded = _decode_name(value)
                    if decoded != value:
                        out.append(decoded)
    return out


def check_structure(data: bytes, target: Target) -> None:
    """Contrôles du fichier rendu (contrat §2.7) : paquet, manifeste, puis chaque élément, attribut et déclaration
    d'espace de noms dans les listes de ce qui est gardé, avec la forme que le nettoyage donne aux valeurs ; lève
    SamefmtError("file_structure") / output checks: package, manifest, then every element, attribute and namespace
    declaration within the keep-lists, values shaped as cleaning shapes them."""
    family = target.family
    if family not in FAMILIES:
        raise SamefmtError("file_structure")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            infos = zf.infolist()
            first = zf.read(infos[0]) if infos else b""
    except Exception:
        raise SamefmtError("file_structure") from None
    names = [info.filename for info in infos]
    if (not infos or names[0] != "mimetype" or infos[0].compress_type != zipfile.ZIP_STORED or infos[0].extra
            or first != _OUT_MIME[family].encode("ascii") or len(set(names)) != len(names)
            or not {"content.xml", MANIFEST} <= set(names)
            or set(names) - {"mimetype", MANIFEST, *PARTS}):
        raise SamefmtError("file_structure")
    try:
        doc = _Doc(data, target)
        manifest = parse_xml(doc.manifest)
    except SamefmtError:
        raise SamefmtError("file_structure") from None
    entries = {e.get(MF_PATH): e.get(MF_TYPE) for e in manifest.iter(MF_ENTRY)}
    if entries.pop("/", None) != _OUT_MIME[family] or set(entries) != set(names) - {"mimetype", MANIFEST}:
        raise SamefmtError("file_structure")
    slides = family == "odf_slides"
    defined = _defined(doc)
    styles = _style_names(doc)
    for _part, root in doc.roots():
        for _event, (_prefix, uri) in etree.iterwalk(root, events=("start-ns",)):
            if uri not in _OUT_NS:  # déclaration étrangère : son URI est du texte libre / foreign declaration
                raise SamefmtError("file_structure")
        for el in root.iter():
            tag = el.tag
            if not _element_kept(tag, slides, tag in _MASTER_ONLY and _ancestor(el, MASTERS)):
                raise SamefmtError("file_structure")
            for name, value in el.attrib.items():
                if not _attr_kept(tag, name) or not _attr_clean(tag, name, value):
                    raise SamefmtError("file_structure")
                if name in defined and value not in defined[name]:  # renvoi sans définition / dangling reference
                    raise SamefmtError("file_structure")
                if _style_ref(name) and value not in styles:  # style introuvable / style defined nowhere
                    raise SamefmtError("file_structure")
    if _stray(doc):
        raise SamefmtError("file_structure")
    _reconvert(data, family)


def _reconvert(data: bytes, family: str) -> None:
    """Le convertisseur relit le fichier rendu (dans ce processus isolé) / the converter reads the output back."""
    try:
        from gdprguardian.convert._dispatch import convert_document
        from gdprguardian.documents import DocumentOptions

        document = convert_document(data, _EXT[family], DocumentOptions())
    except Exception:
        raise SamefmtError("file_structure") from None
    if document.kind != _KIND[family]:
        raise SamefmtError("file_structure")


ENUM_WORDS = _ENUM_WORDS  # mots énumérés d'ODF, repris par les classeurs / ODF enumerated words, for workbooks

__all__ = ["ENUM_WORDS", "FAMILIES", "NEUTRAL_FONT", "NS", "NUMBERING_WORDS", "check_structure", "free_texts",
           "protect", "read_units", "render_unit", "replace_fonts", "rewrite"]
