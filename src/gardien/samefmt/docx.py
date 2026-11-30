"""Famille « word » : un .docx (.docm, .dotx, .dotm) ressort en .docx protégé, même mise en page / family "word".

Contrat §2.7. Le paquet est reconstruit d'après une liste de parties gardées (document, en-têtes et pieds de page,
notes, styles, numérotation, réglages, polices sans police incorporée, thème sans relation) ; tout le reste est laissé
de côté (propriétés du fichier, commentaires, personnes, glossaire, images, graphiques, objets, macros, vignette,
customXml, relations externes). Dans chaque texte, dans cet ordre : passages masqués en mise en forme directe retirés
(comme le convertisseur), contenus alternatifs (la zone de texte moderne gardée, sinon un texte de remplacement),
révisions acceptées, champs figés en leur texte affiché (sauf PAGE, NUMPAGES, SECTIONPAGES, SECTION), objets remplacés
par « [image retirée] »…, contrôles de contenu, liens, balises actives et XML personnalisé déballés, commentaires,
signets, permissions, identifiants de révision et marques de conflit de coédition retirés ; un groupe de zones de
texte garde ses zones (ses images partent). Puis la liste de garde (keep_list, contrat D3) : seuls les espaces de
noms de KEPT_NS restent (tout autre élément part avec son contenu, avant le calcul des unités), seuls les attributs
w: de _W_ATTRS (jamais auteur, initiales, date ; aucun attribut sans espace de noms sur un élément w:), le VML garde
seulement les éléments et attributs de ses listes avec la forme attendue de leur valeur, couleurs et langues gardent
la leur, seuls les éléments de TEXT_ELEMENTS portent du texte (et seulement dans les textes lus), les réglages sont
reconstruits d'après _SETTINGS_KEEP, un numéro de page gardé reçoit son instruction canonique et chaque partie est
écrite avec les seules déclarations d'espaces de noms canoniques (CANON_NS). Les masques du moteur sont ensuite
reportés sur les morceaux de texte (align.Transfer), lus comme le convertisseur de chaque texte les lit (symboles,
champs simples du corps listés à part ; la ponctuation seule n'est jamais une unité) : la mise en forme de chaque
morceau est gardée. Une police dont le nom montre une valeur masquée devient Calibri (décision du propriétaire), les
noms du thème deviennent « Office ». free_texts balaie chaque valeur d'attribut (nombres, langues, couleurs
hexadécimales compris) sauf les mots que la norme écrit elle-même (couleur nommée, mot énuméré) ; un renvoi vers un
style absent part, un symbole (w:sym) que le convertisseur ne lit pas aussi ; check_structure refuse tout ce qui sort
des listes. À la version finale, un style dont le nom montre un extrait décidé est renommé (rename_for_excerpts) et
l'aiguillage du paquet écrit par Gardien n'est pas balayé (final_texts). Seul python-docx sert, dans les tests, à
rouvrir le fichier ; l'écriture se fait ici, en lxml.
The package is rebuilt from a keep-list of parts; everything else is left out. In each story, in order: directly
hidden runs removed (as the converter does), alternate content (the modern text box or shape group kept, else a
placeholder), revisions and co-authoring conflict marks removed, fields frozen to their shown text (except PAGE-like
ones), objects replaced by a placeholder, content controls, links, smart tags and custom XML unwrapped, comments,
bookmarks, permissions and revision ids removed. Then the keep-list: namespaces, w: attribute names, VML elements,
attributes and value shapes, colour and language shapes, text-bearing elements (in the read stories only) and
settings children off their lists are dropped; a kept page number gets its canonical instruction; every part is
written with the canonical namespace declarations only. The engine's masks are then moved onto the text slots
(punctuation alone is never a unit). A font whose name shows a masked value becomes Calibri; theme names become
"Office". free_texts sweeps every attribute value (numbers, languages, hex colours included) but the standard's own
words; a reference to a missing style goes, so does a w:sym the converter does not read; check_structure refuses
anything off the lists. At the final version, a style whose name shows a decided excerpt is renamed and the package
plumbing written by Gardien is not swept.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Iterator
from typing import Any

from lxml import etree

from . import align, sweep
from .errors import SamefmtError
from .package import (
    CT_NS,
    PR_NS,
    RELS_CT,
    Package,
    content_types_xml,
    local_name,
    open_package,
    parse_xml,
    read_rels,
    rels_name,
    rels_xml,
    to_xml,
    write_zip,
)
from .text import PAGE_SHAPE
from .types import Edit, ProtectJob, Target, Unit, Written, unit_id

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W = f"{{{W_NS}}}"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
R = f"{{{R_NS}}}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
WPS = "{http://schemas.microsoft.com/office/word/2010/wordprocessingShape}"
V = "{urn:schemas-microsoft-com:vml}"
VO = "{urn:schemas-microsoft-com:office:office}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
W14 = "{http://schemas.microsoft.com/office/word/2010/wordml}"
W15 = "{http://schemas.microsoft.com/office/word/2012/wordml}"
WP14 = "{http://schemas.microsoft.com/office/word/2010/wordprocessingDrawing}"
PIC = "{http://schemas.openxmlformats.org/drawingml/2006/picture}"
W10 = "{urn:schemas-microsoft-com:office:word}"
WPG = "{http://schemas.microsoft.com/office/word/2010/wordprocessingGroup}"
WPC = "{http://schemas.microsoft.com/office/word/2010/wordprocessingCanvas}"
XML_NS = "http://www.w3.org/XML/1998/namespace"
XML_SPACE = f"{{{XML_NS}}}space"
NEUTRAL_FONT = "Calibri"  # police neutre d'une police dont le nom montre une valeur masquée / neutral font

_OFFICE_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
_CT = "application/vnd.openxmlformats-officedocument.wordprocessingml."
MAIN_TYPES = frozenset({
    _CT + "document.main+xml",
    "application/vnd.ms-word.document.macroEnabled.main+xml",
    _CT + "template.main+xml",
    "application/vnd.ms-word.template.macroEnabledTemplate.main+xml",
})
OUT_MAIN = "word/document.xml"
OUT_MAIN_TYPE = _CT + "document.main+xml"

# Parties gardées : relation courte → (nom canonique, type de relation, type de contenu, racine attendue).
# Kept parts: short relationship type → (canonical name, relationship type, content type, expected root).
_KEPT: dict[str, tuple[str, str, str, str]] = {
    "styles": ("word/styles.xml", _OFFICE_REL + "styles", _CT + "styles+xml", W + "styles"),
    "stylesWithEffects": ("word/stylesWithEffects.xml",
                          "http://schemas.microsoft.com/office/2007/relationships/stylesWithEffects",
                          "application/vnd.ms-word.stylesWithEffects+xml", W + "styles"),
    "numbering": ("word/numbering.xml", _OFFICE_REL + "numbering", _CT + "numbering+xml", W + "numbering"),
    "settings": ("word/settings.xml", _OFFICE_REL + "settings", _CT + "settings+xml", W + "settings"),
    "fontTable": ("word/fontTable.xml", _OFFICE_REL + "fontTable", _CT + "fontTable+xml", W + "fonts"),
    "theme": ("word/theme/theme1.xml", _OFFICE_REL + "theme", "application/vnd.openxmlformats-officedocument.theme+xml",
              A + "theme"),
    "footnotes": ("word/footnotes.xml", _OFFICE_REL + "footnotes", _CT + "footnotes+xml", W + "footnotes"),
    "endnotes": ("word/endnotes.xml", _OFFICE_REL + "endnotes", _CT + "endnotes+xml", W + "endnotes"),
}
_STORY_ROOT = {"header": W + "hdr", "footer": W + "ftr"}
_STORY_CT = {"header": _CT + "header+xml", "footer": _CT + "footer+xml"}

# --- Nettoyage / cleaning ----------------------------------------------------------------------------------------

# Champs vivants gardés : numéros de page seulement, avec les seuls formats de nombre connus ; leur instruction est
# réécrite sous sa forme canonique (canonical_field). Live fields kept: page numbers only, with known number formats
# only; their instruction is rewritten to its canonical form.
_FIELD_FORMATS = ("Arabic", "ArabicDash", "alphabetic", "roman", "Hex", "Ordinal", "OrdText", "CardText", "DollarText",
                  "Caps", "FirstCap", "Lower", "Upper", "MERGEFORMAT", "CHARFORMAT", "SBCHAR", "DBCHAR")
FIELD_KEEP_RE = re.compile(r'^\s*(PAGE|NUMPAGES|SECTIONPAGES|SECTION)((?:\s+\\\*\s*(?:' + "|".join(_FIELD_FORMATS)
                           + r')|\s+\\#\s*(?:"[0#.,\s-]*"|[0#.,-]+))*)\s*$', re.I)
_SWITCH_RE = re.compile(r'\\([*#])\s*("[^"]*"|[^\s\\]+)')


def canonical_field(instr: str) -> str | None:
    """Instruction canonique d'un champ de numéro de page gardé (« PAGE \\* roman »), None pour tout autre champ /
    canonical instruction of a kept page-number field, None for any other field."""
    m = FIELD_KEEP_RE.match(instr or "")
    if m is None:
        return None
    words = [m.group(1).upper(), *(f"\\{kind} {value}" for kind, value in _SWITCH_RE.findall(m.group(2)))]
    return " " + " ".join(words) + " "



_REVISION_REMOVE = {W + n for n in (
    "del", "moveFrom", "cellIns", "cellDel", "cellMerge", "numberingChange", "moveFromRangeStart", "moveFromRangeEnd",
    "moveToRangeStart", "moveToRangeEnd", "customXmlInsRangeStart", "customXmlInsRangeEnd", "customXmlDelRangeStart",
    "customXmlDelRangeEnd", "customXmlMoveFromRangeStart", "customXmlMoveFromRangeEnd",
    "customXmlMoveToRangeStart", "customXmlMoveToRangeEnd", "delText", "delInstrText")}
_REMOVE = {W + n for n in (
    "commentRangeStart", "commentRangeEnd", "commentReference", "annotationRef", "bookmarkStart", "bookmarkEnd",
    "permStart", "permEnd", "proofErr", "subDoc", "control", "tblCaption", "tblDescription", "smartTagPr",
    "customXmlPr", "printerSettings", "background", "fldData", "ffData")}
_NOTE_REFS = {W + "footnoteReference", W + "endnoteReference"}
_UNWRAP = {W + n for n in ("ins", "moveTo", "hyperlink", "smartTag", "customXml")}
_VANISH = {W + "vanish", W + "specVanish"}
_FALSE = {"0", "false", "off"}
_INLINE_PARENTS = {W + n for n in ("p", "hyperlink", "ins", "del", "moveTo", "moveFrom", "fldSimple", "dir", "bdo")}
_AMBIGUOUS_PARENTS = {W + "sdtContent", W + "customXml", W + "smartTag"}
_ID_ATTRS = {W14 + "paraId", W14 + "textId", WP14 + "anchorId", WP14 + "editId"}
_VML_SHAPES = {V + n for n in ("shape", "rect", "roundrect", "oval", "line", "polyline", "arc", "curve", "group",
                               "image")}
_DRAWING_KIND = {"http://schemas.openxmlformats.org/drawingml/2006/picture": "image",
                 "http://schemas.openxmlformats.org/drawingml/2006/chart": "chart",
                 "http://schemas.microsoft.com/office/drawing/2014/chartex": "chart",
                 "http://schemas.openxmlformats.org/drawingml/2006/diagram": "diagram"}
_WPS_URI = "http://schemas.microsoft.com/office/word/2010/wordprocessingShape"
_WPG_URI = "http://schemas.microsoft.com/office/word/2010/wordprocessingGroup"
_WPC_URI = "http://schemas.microsoft.com/office/word/2010/wordprocessingCanvas"
# Marques de conflit de coédition (Word 2010+) : ni le convertisseur ni Word ne les montrent comme texte ; parties
# avec leur contenu, comptées comme révisions. Co-authoring conflict marks: removed with their content, counted.
_CONFLICTS = (W14 + "conflictIns", W14 + "conflictDel")
# Mots de numérotation gardés dans un texte de niveau (jamais lu par le convertisseur, donc rien d'autre ne passe).
# Numbering words kept in a level text (never read by the converter, so nothing else may pass).
NUMBERING_WORDS = frozenset({
    "article", "chapitre", "section", "annexe", "partie", "titre", "etape", "point", "clause", "livre", "paragraphe",
    "chapter", "part", "step", "appendix", "annex", "item", "art", "chap", "sect", "title", "paragraph"})
_STYLE_REFS = {W + n for n in ("pStyle", "rStyle", "tblStyle", "basedOn", "next", "link", "numStyleLink",
                               "styleLink", "defaultTableStyle", "clickAndTypeStyle")}
# Réglages gardés (mise en page, compatibilité, typographie) ; tout le reste part : modèle attaché, publipostage,
# variables, identifiants de révision, protections, schémas, balises actives, légendes, suivi des modifications.
# Settings kept (layout, compatibility, typography); everything else goes.
_SETTINGS_KEEP = frozenset({W + n for n in (
    "view", "zoom", "doNotDisplayPageBoundaries", "displayBackgroundShape", "printPostScriptOverText",
    "printFractionalCharacterWidth", "printFormsData", "embedTrueTypeFonts", "embedSystemFonts", "saveSubsetFonts",
    "saveFormsData", "mirrorMargins", "alignBordersAndEdges", "bordersDoNotSurroundHeader",
    "bordersDoNotSurroundFooter", "gutterAtTop", "hideSpellingErrors", "hideGrammaticalErrors", "proofState",
    "formsDesign", "stylePaneFormatFilter", "stylePaneSortMethod", "documentType", "doNotTrackMoves",
    "doNotTrackFormatting", "autoFormatOverride", "styleLockTheme", "styleLockQFSet", "defaultTabStop",
    "autoHyphenation", "consecutiveHyphenLimit", "hyphenationZone", "doNotHyphenateCaps", "showEnvelope",
    "summaryLength", "clickAndTypeStyle", "defaultTableStyle", "evenAndOddHeaders", "bookFoldRevPrinting",
    "bookFoldPrinting", "bookFoldPrintingSheets", "drawingGridHorizontalSpacing", "drawingGridVerticalSpacing",
    "displayHorizontalDrawingGridEvery", "displayVerticalDrawingGridEvery", "doNotUseMarginsForDrawingGridOrigin",
    "drawingGridHorizontalOrigin", "drawingGridVerticalOrigin", "doNotShadeFormData", "noPunctuationKerning",
    "characterSpacingControl", "printTwoOnOne", "strictFirstAndLastChars", "noLineBreaksAfter", "noLineBreaksBefore",
    "savePreviewPicture", "doNotValidateAgainstSchema", "saveInvalidXml", "ignoreMixedContent",
    "alwaysShowPlaceholderText", "doNotDemarcateInvalidXml", "saveXmlDataOnly", "useXSLTWhenSaving", "showXMLTags",
    "alwaysMergeEmptyNamespace", "hdrShapeDefaults", "footnotePr", "endnotePr", "compat", "themeFontLang",
    "clrSchemeMapping", "doNotIncludeSubdocsInStats", "doNotAutoCompressPictures", "forceUpgrade",
    "readModeInkLockDown", "shapeDefaults", "doNotEmbedSmartTags", "decimalSymbol", "listSeparator")}
    | {M + "mathPr", W14 + "defaultImageDpi", W15 + "chartTrackingRefBased"})
_SETTINGS_ADDED = (W + "removePersonalInformation", W + "removeDateAndTime")
_SETTINGS_BEFORE = (W + "view", W + "zoom")
_STYLE_NAMES = {"fr": ("Style perso", "Perso"), "en": ("Custom style", "Custom")}
_SHAPE_NAMES = {"fr": "Zone de texte", "en": "Text box"}


def ns_of(tag: str) -> str:
    """Espace de noms d'une balise ou d'un attribut lxml (« » sans espace) / namespace of an lxml tag or attribute."""
    return tag[1:].split("}", 1)[0] if tag.startswith("{") else ""


def words(text: str) -> frozenset[str]:
    """Liste écrite en une chaîne (« a b c ») → ensemble / a list written as one string → a set."""
    return frozenset(text.split())


# --- Listes de garde (contrat D3) / keep-lists (contract D3) -----------------------------------------------------
# Espaces de noms gardés dans les parties gardées : WordprocessingML, DrawingML des zones de texte, VML des zones de
# texte anciennes, maths (réglages), marques Word 2010/2013 sans texte. Tout élément d'un autre espace part avec son
# contenu, avant le calcul des unités ; tout attribut d'un autre espace part. Namespaces kept in the kept parts;
# any element of another namespace goes with its content, before units are computed; any attribute of another
# namespace goes.
KEPT_NS = frozenset(ns_of(x) for x in (W, WP, WP14, A, PIC, WPS, WPG, WPC, MC, V, VO, W10, M, W14, W15))
KEPT_ATTR_NS = KEPT_NS | {"", R_NS, XML_NS}
_VML_NS = frozenset(ns_of(x) for x in (V, VO, W10))
# Déclarations d'espaces de noms du fichier rendu : ces préfixes seulement, déclarés sur la racine de chaque partie ;
# toute autre déclaration (URI ou préfixe étranger, du texte libre) part. mc:Ignorable ne cite que les espaces de
# Word 2010/2013 gardés. Namespace declarations of the output: these prefixes only, on each part's root; any other
# declaration (a foreign URI or prefix is free text) goes. mc:Ignorable only lists the kept Word 2010/2013 namespaces.
CANON_NS: dict[str, str] = {
    "w": ns_of(W), "r": R_NS, "wp": ns_of(WP), "wp14": ns_of(WP14), "a": ns_of(A), "pic": ns_of(PIC),
    "wps": ns_of(WPS), "wpg": ns_of(WPG), "wpc": ns_of(WPC), "mc": ns_of(MC), "v": ns_of(V), "o": ns_of(VO),
    "w10": ns_of(W10),
    "m": ns_of(M), "w14": ns_of(W14), "w15": ns_of(W15)}
_IGNORABLE = frozenset(ns_of(x) for x in (W14, W15, WP14))
_W_FAMILY = frozenset(ns_of(x) for x in (W, W14, W15))
# Attributs WordprocessingML (w:) gardés, par nom (norme ECMA-376 et fichiers Word mesurés) ; un autre nom part. Les
# éléments w:, w14: et w15: n'ont aucun attribut sans espace de noms : un tel attribut part. Auteur, initiales et
# date (marques de révision) partent toujours. WordprocessingML attributes kept by name (ECMA-376 and measured Word
# files); any other name goes. w:, w14: and w15: elements have no unqualified attribute: such an attribute goes.
# Author, initials and date (revision marks) always go.
_W_ATTRS = words(
    "abstractNumId accent1 accent2 accent3 accent4 accent5 accent6 after afterAutospacing afterLines alignment "
    "allStyles alternateStyleNames anchorLock ascii asciiTheme before beforeAutospacing beforeLines bg1 bg2 bidi "
    "bottom bottomFromText chapSep chapStyle char charSpace characterSet clear clearFormatting code color combine "
    "combineBrackets conformance count countBy cs csb0 csb1 cstheme customMarkFollows customStyle customStyles "
    "default defLockedState defQFormat defSemiHidden defUIPriority defUnhideWhenUsed directFormattingOnNumbering "
    "directFormattingOnParagraphs directFormattingOnRuns directFormattingOnTables dirty display distance dropCap "
    "dxaOrig dyaOrig eastAsia eastAsiaTheme end endChars equalWidth evenHBand evenVBand fill first firstColumn "
    "firstLine firstLineChars firstRow firstRowFirstColumn firstRowLastColumn fldCharType fldLock fmt "
    "followedHyperlink font footer format frame fullDate gutter h hAnchor hAnsi hAnsiTheme hRule hSpace hanging "
    "hangingChars header headingStyles hint horzAnchor hyperlink id ilvl instr lastColumn lastRow "
    "lastRowFirstColumn lastRowLastColumn latentStyles leader left leftChars leftFromText legacy legacyIndent "
    "legacySpace line linePitch lineRule lines locked name noHBand noVBand num numId numPicBulletId "
    "numberingStyles oddHBand oddVBand offsetFrom orient other percent pos qFormat relativeTo restart right "
    "rightChars rightFromText semiHidden sep shadow space spelling "
    "grammar start startChars styleId stylesInUse sz t1 t2 tableStyles tblpX tblpXSpec tblpY tblpYSpec tentative "
    "themeColor themeFill themeFillShade themeFillTint themeShade themeTint top top3HeadingStyles topFromText tplc "
    "type uiPriority unhideWhenUsed uri usb0 usb1 usb2 usb3 vAnchor vSpace val vert vertAnchor vertCompress "
    "visibleStyles w wrap x xAlign y yAlign zOrder lang")
_DROPPED_W_ATTRS = frozenset({W + "author", W + "initials", W + "date"})
# VML : seuls la forme, sa géométrie, son trait, son remplissage sans image et sa zone de texte restent ; la ligne de
# signature, le texte WordArt (textpath), la copie DrawingML (o:gfxdata), l'encre et les données d'objet partent.
# VML: only the shape, its geometry, stroke, fill without picture and text box stay.
VML_ELEMENTS = frozenset(
    {V + n for n in ("shape", "shapetype", "rect", "roundrect", "oval", "line", "polyline", "arc", "curve",
                     "textbox", "stroke", "path", "formulas", "f", "fill", "shadow", "handles", "h")}
    | {VO + n for n in ("lock", "shapedefaults", "shapelayout", "idmap", "rules", "r", "proxy", "colormru",
                        "colormenu")}
    | {W10 + n for n in ("wrap", "anchorlock", "bordertop", "borderleft", "borderright", "borderbottom")})
_VML_ATTRS: dict[str, frozenset[str]] = {
    "": frozenset({
        "id", "type", "style", "coordsize", "coordorigin", "path", "filled", "fillcolor", "stroked", "strokecolor",
        "strokeweight", "wrapcoords", "adj", "opacity", "inset", "insetpen", "spidmax", "data", "eqn", "joinstyle",
        "dashstyle", "endcap", "weight", "color", "color2", "on", "linestyle", "startarrow", "endarrow",
        "startarrowwidth", "startarrowlength", "endarrowwidth", "endarrowlength", "miterlimit", "filltype",
        "gradientshapeok", "fillok", "strokeok", "shadowok", "arrowok", "textpathok", "insetpenok", "limo",
        "textboxrect", "v", "angle", "focus", "focusposition", "focussize", "method", "colors", "aspect", "size",
        "origin", "position", "alignshape", "rotate", "offset", "offset2", "matrix", "obscured", "polar", "map", "invx",
        "invy", "switch", "xrange", "yrange", "radiusrange", "side", "anchorx", "anchory", "width", "shadow", "idref",
        "how", "start", "end", "connectloc", "aspectratio", "text", "rotation", "cropping", "ungrouping", "grouping",
        "verticies", "adjusthandles", "selection", "shapetype", "points", "from", "to", "control1", "control2",
        "startangle", "endangle", "arcsize", "fillcolor2", "extrusioncolor", "shadowcolor"}),
    ns_of(VO): frozenset({
        "spt", "preferrelative", "connecttype", "connectlocs", "connectangles", "extrusionok", "allowincell",
        "allowoverlap", "bwmode", "bwpure", "bwnormal", "forcedash", "insetmode", "singleclick", "detectmouseclick",
        "opacity2", "hr", "hrstd", "hrnoshade", "hrpct", "hralign", "userdrawn", "cliptowrap", "clip",
        "connectortype"}),
    ns_of(V): frozenset({"ext"}),
}
# Seuls ces éléments portent du texte : texte des courses, instruction canonique d'un numéro de page, positions des
# dessins. Only these elements carry text: run text, canonical page-number instruction, drawing positions.
TEXT_ELEMENTS = frozenset({W + "t", W + "instrText", WP + "posOffset", WP + "align", WP14 + "pctWidth",
                           WP14 + "pctHeight"})


def vml_attr_ok(key: str) -> bool:
    return key.rsplit("}", 1)[-1] in _VML_ATTRS.get(ns_of(key), frozenset())


# Valeurs VML gardées seulement avec leur forme attendue (nombres, couleurs, formules, chemins) ; une autre valeur
# (texte libre) fait partir l'attribut. VML values kept only with their expected shape; any other value (free text)
# removes the attribute.
_VML_NUM = r"[-+]?\d*\.?\d+(?:pt|px|in|cm|mm|em|f|fd|%)?"
_VML_CSS = frozenset({
    "position", "margin-left", "margin-top", "margin-right", "margin-bottom", "left", "top", "width", "height",
    "z-index", "rotation", "flip", "visibility", "mso-position-horizontal", "mso-position-horizontal-relative",
    "mso-position-vertical", "mso-position-vertical-relative", "mso-wrap-style", "mso-wrap-distance-left",
    "mso-wrap-distance-top", "mso-wrap-distance-right", "mso-wrap-distance-bottom", "mso-width-percent",
    "mso-height-percent", "mso-width-relative", "mso-height-relative", "mso-fit-shape-to-text",
    "mso-layout-flow-alt", "v-text-anchor", "layout-flow", "mso-wrap-edited", "mso-left-percent",
    "mso-top-percent", "v-rotate-letters", "v-text-reverse", "mso-direction-alt", "direction", "font-size"})
_VML_VALUES: dict[str, re.Pattern[str]] = {
    "coordsize": re.compile(rf"{_VML_NUM}(?:\s*,\s*{_VML_NUM})*"),
    "coordorigin": re.compile(rf"{_VML_NUM}(?:\s*,\s*{_VML_NUM})*"),
    "path": re.compile(r"(?:[0-9@#,.\s\-]|[a-z]{1,2}(?![a-z]))*"),
    "textboxrect": re.compile(r"[0-9@#,.\s:;\-]*"),
    "adj": re.compile(rf"(?:{_VML_NUM})?(?:\s*,\s*(?:{_VML_NUM})?)*"),
    "type": re.compile(r"#_x0000_t\d{1,5}|gradient|gradientRadial|gradientCenter|gradientUnscaled|solid|tile|"
                       r"pattern|frame|tight|square|through|topAndBottom|none|single|thinThin|thinThick|thickThin|"
                       r"thickBetweenThin|perspective|double|emboss|shaperelative|connector|callout|arc|align"),
    "idref": re.compile(r"#?_x0000_s\d{1,6}"),
}
_VML_TOKEN = re.compile(r"[-+]?\d*\.?\d+(?:pt|px|in|cm|mm|em|f|fd|emu|%)?|[#@]-?\d+|#?_x0000_[ts]\d{1,6}")
_VML_ID = re.compile(r"_x0000_[ts]\d{1,6}")
_EQN_WORDS = words(
    "val sum prod mid abs min max if mod atan2 sin cos cosatan2 sinatan2 sqrt sumangle ellipse tan pixelLineWidth "
    "pixelWidth pixelHeight emuWidth emuHeight emuWidth2 emuHeight2 width height xcenter ycenter xlimo ylimo "
    "hasstroke hasfill lineDrawn lineWidth")
_VML_WORDS = words(
    "t f true false on off edit view backwardCompatible rect custom segments none miter round bevel flat square "
    "butt solid auto white black gray grayScale grayOutline hide undrawn blackTextAndLines highContrast "
    "lightGrayscale inverseGray topLeft topRight bottomLeft bottomRight center top bottom left right middle "
    "tile frame pattern gradient gradientRadial sigma linear any short long medium narrow wide block classic oval "
    "diamond open dash dot dashDot longDash longDashDot longDashDotDot shortDash shortDot shortDashDot "
    "shortDashDotDot thin thick single double thinThin thinThick thickThin thickBetweenThin sum ignore minimum "
    "sz relative shape")


def _vml_colour(value: str) -> bool:
    m = re.fullmatch(r"(#[0-9A-Fa-f]{3,8}|[A-Za-z]{3,20})(?:\s*\[\d{1,5}\])?", value.strip())
    return m is not None and (m.group(1).startswith("#") or m.group(1) in _COLOUR_WORDS
                              or m.group(1).lower() in _COLOUR_WORDS)


def _vml_ok(key: str, value: str) -> bool:
    """Forme d'une valeur VML sans espace de noms (ou o:) : selon son attribut, sinon nombres, ponctuation, mots-clés
    VML / shape of a VML value: by its attribute, else numbers, punctuation, VML keywords."""
    v = value.strip()
    pattern = _VML_VALUES.get(key)
    if pattern is not None:
        return pattern.fullmatch(v) is not None
    if key in ("fillcolor", "strokecolor", "color", "color2", "shadowcolor", "extrusioncolor", "fillcolor2"):
        return _vml_colour(v)
    if key == "colors":
        stops = [s.split() for s in v.split(";")]
        return all(len(s) == 2 and re.fullmatch(_VML_NUM, s[0]) and _vml_colour(s[1]) for s in stops)
    if key == "eqn":
        return all(t in _EQN_WORDS or re.fullmatch(r"[#@]?-?\d+", t) for t in v.split())
    return all(not t or t in _VML_WORDS or _VML_TOKEN.fullmatch(t) for t in re.split(r"[,;\s]+", v))


def _vml_style(value: str) -> str:
    """Style VML réduit aux propriétés de mise en page connues, chaque valeur courte et sans renvoi (le renvoi
    « mso-next-textbox » vers une autre zone part) / VML style reduced to known layout properties."""
    kept = []
    for item in value.split(";"):
        name, sep, val = item.partition(":")
        name, val = name.strip().lower(), val.strip()
        if sep and name in _VML_CSS and re.fullmatch(r"[A-Za-z0-9.\-+% ]{1,40}", val):
            kept.append(f"{name}:{val}")
    return ";".join(kept)


def _clean_vml_values(root: etree._Element, counts: Counter | None) -> None:
    """Valeurs VML d'une partie : identifiants refaits (« _x0000_tN » d'après o:spt, « _x0000_sN ») et renvois
    « #… » suivis, style réduit, couleurs et formules d'après leur forme ; un attribut sans la forme attendue part
    (compté comme texte non lu s'il portait des mots) / VML values of a part: ids rebuilt and « #… » references
    followed, style reduced, colours and formulas by shape; an attribute without the expected shape goes."""
    types: dict[str, str] = {}
    shapes = 0
    for el in root.iter(V + "shapetype"):
        old = el.get("id")
        if old is None:
            continue
        spt = el.get(VO + "spt") or ""
        new = f"_x0000_t{spt}" if spt.isdigit() else f"_x0000_t{1000 + len(types)}"
        types[f"#{old}"] = f"#{new}"
        el.set("id", new)
    for el in root.iter():
        if not isinstance(el.tag, str) or ns_of(el.tag) not in _VML_NS:
            continue
        for key in list(el.attrib):
            if ns_of(key) not in ("", ns_of(VO)):
                continue
            local = key.rsplit("}", 1)[-1]
            value = el.get(key) or ""
            if key == "id" and el.tag != V + "shapetype" and not _VML_ID.fullmatch(value):
                shapes += 1
                el.set("id", f"_x0000_s{4096 + shapes}")
                continue
            if key == "type" and value in types:
                el.set(key, types[value])
                continue
            if key == "style":
                style = _vml_style(value)
                if style:
                    el.set(key, style)
                else:
                    del el.attrib[key]
                continue
            if key != "id" and not _vml_ok(local, value):
                if counts is not None and re.search(r"[^\W\d_]{3,}", value):
                    counts["unread_text"] += 1
                del el.attrib[key]


def vml_value_ok(key: str, value: str) -> bool:
    """Contrôle de structure d'une valeur VML gardée / structure check of a kept VML value."""
    if ns_of(key) not in ("", ns_of(VO)):
        return True
    if key == "id":
        return _VML_ID.fullmatch(value) is not None
    if key == "style":
        return _vml_style(value) == value
    return _vml_ok(key.rsplit("}", 1)[-1], value)


# --- Balayage des attributs / attribute sweep ---------------------------------------------------------------------
# Chaque valeur d'attribut gardée est balayée (free_texts), noms de polices, langues, nombres, GUID et couleurs
# hexadécimales compris (une police dont le nom montre une valeur masquée est remplacée avant, voir replace_fonts) :
# un numéro de téléphone masqué tient dans un nombre (w:pStyle="0698765432"), un nom dans une étiquette de langue
# (« fr-Camille-Fictive »), alors qu'une vraie valeur de ces types ne montre jamais une valeur masquée. Seuls restent
# hors du balayage les mots que la norme écrit elle-même, à leur place : couleur nommée, code d'écriture, mot
# énuméré, nom réservé de Word. La forme des couleurs et des langues est aussi contrôlée (fix_typed_values).
# Every kept attribute value is swept, font names, languages, numbers, GUIDs and hex colours included (a masked phone
# fits in a number, a name in a language tag, while a real value of these types never shows a masked value). Only
# the standard's own words, in their place, stay out of the sweep: a colour name, a script code, an enumerated word,
# a Word-reserved name. Colours and languages are also shape-checked (fix_typed_values).
_COLOUR_RE = re.compile(r"#?(?:[0-9A-Fa-f]{8}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{2,3})(?:\s*\[\d{1,5}\])?")
_COLOUR_WORDS = words(
    "auto none black white red green blue yellow cyan magenta darkBlue darkCyan darkGreen darkMagenta darkRed "
    "darkYellow darkGray lightGray aqua fuchsia gray grey lime maroon navy olive purple silver teal dark1 light1 "
    "dark2 light2 accent1 accent2 accent3 accent4 accent5 accent6 hyperlink followedHyperlink background1 text1 "
    "background2 text2 bg1 bg2 tx1 tx2 dk1 dk2 lt1 lt2 phClr hlink folHlink window windowText buttonFace "
    "buttonText buttonShadow buttonHighlight windowFrame menu menuText highlight highlightText grayText "
    "infoBackground infoText scrollBar background captionText activeCaption inactiveCaption activeBorder "
    "inactiveBorder appWorkspace btnFace btnShadow btnText btnHighlight inactiveCaptionText 3dDkShadow 3dLight "
    "infoBk hotLight gradientActiveCaption gradientInactiveCaption menuHighlight menuBar")
# Couleurs prédéfinies de DrawingML : la liste de la norme (ST_PresetColorVal, ECMA-376 et ISO/IEC 29500), formes
# « dk », « lt » et « med » comprises (« ltGray », « dkBlue »). DrawingML preset colours: the standard's list,
# including the "dk", "lt" and "med" forms.
_PRESET_COLOURS = words(
    "aliceBlue antiqueWhite aqua aquamarine azure beige bisque black blanchedAlmond blue blueViolet brown burlyWood "
    "cadetBlue chartreuse chocolate coral cornflowerBlue cornsilk crimson cyan darkBlue darkCyan darkGoldenrod "
    "darkGray darkGrey darkGreen darkKhaki darkMagenta darkOliveGreen darkOrange darkOrchid darkRed darkSalmon "
    "darkSeaGreen darkSlateBlue darkSlateGray darkSlateGrey darkTurquoise darkViolet deepPink deepSkyBlue dimGray "
    "dimGrey dodgerBlue firebrick floralWhite forestGreen fuchsia gainsboro ghostWhite gold goldenrod gray grey green "
    "greenYellow honeydew hotPink indianRed indigo ivory khaki lavender lavenderBlush lawnGreen lemonChiffon "
    "lightBlue lightCoral lightCyan lightGoldenrodYellow lightGray lightGrey lightGreen lightPink lightSalmon "
    "lightSeaGreen lightSkyBlue lightSlateGray lightSlateGrey lightSteelBlue lightYellow lime limeGreen linen "
    "magenta maroon mediumAquamarine mediumBlue mediumOrchid mediumPurple mediumSeaGreen mediumSlateBlue "
    "mediumSpringGreen mediumTurquoise mediumVioletRed midnightBlue mintCream mistyRose moccasin navajoWhite navy "
    "oldLace olive oliveDrab orange orangeRed orchid paleGoldenrod paleGreen paleTurquoise paleVioletRed papayaWhip "
    "peachPuff peru pink plum powderBlue purple red rosyBrown royalBlue saddleBrown salmon sandyBrown seaGreen "
    "seaShell sienna silver skyBlue slateBlue slateGray slateGrey snow springGreen steelBlue tan teal thistle tomato "
    "turquoise violet wheat white whiteSmoke yellow yellowGreen "
    "dkBlue dkCyan dkGoldenrod dkGray dkGrey dkGreen dkKhaki dkMagenta dkOliveGreen dkOrange dkOrchid dkRed "
    "dkSalmon dkSeaGreen dkSlateBlue dkSlateGray dkSlateGrey dkTurquoise dkViolet ltBlue ltCoral ltCyan "
    "ltGoldenrodYellow ltGray ltGrey ltGreen ltPink ltSalmon ltSeaGreen ltSkyBlue ltSlateGray ltSlateGrey "
    "ltSteelBlue ltYellow medAquamarine medBlue medOrchid medPurple medSeaGreen medSlateBlue medSpringGreen "
    "medTurquoise medVioletRed")
# Étiquette de langue (BCP 47) : langue, écriture, région, puis UNE variante au plus (5 à 8 minuscules ou chiffres,
# ou un chiffre et 3) ; « es-ES_tradnl » de Windows en est une ; un identifiant Windows hexadécimal. Une valeur de
# cette forme est quand même balayée. Language tag: language, script, region, then at most ONE variant; a Windows hex
# id. A value of this shape is swept all the same.
_LANG_RE = re.compile(r"[a-z]{2,3}(?:-[A-Z][a-z]{3})?(?:-(?:[A-Z]{2}|\d{3}))?(?:[-_](?:[a-z0-9]{5,8}|\d[a-z0-9]{3}))?"
                      r"|x-none|[0-9A-Fa-f]{4}")
_SCRIPTS = words(
    "Arab Armn Beng Bopo Bugi Cans Cher Copt Cyrl Deva Ethi Geor Grek Gujr Guru Hang Hani Hans Hant Hebr Hira Java "
    "Jpan Kana Khmr Knda Kore Laoo Latn Lisu Mlym Mong Mymr Nkoo Olck Orya Osma Phag Sinh Sora Syrc Syre Syrj Syrn "
    "Tale Talu Taml Telu Tfng Thaa Thai Tibt Uigh Viet Yiii Zmth Zsym")
# Mots énumérés de la norme (mesurés sur des fichiers Word et PowerPoint, plus les valeurs courantes) : un tel mot,
# écrit comme la norme l'écrit, dans un attribut de type énuméré n'est jamais un texte libre (« page » d'un saut de
# page n'est pas Mme Page). Enumerated words of the standard, as the standard writes them, in an enumerated attribute
# are never free text.
_ENUM_WORDS = words(
    "accent1 accent2 accent3 accent4 accent5 accent6 all around auto background1 background2 band1Horz band1Vert "
    "band2Horz band2Vert before begin bg1 bg2 black blank body both bothSides bottom bottomMargin center "
    "centerGroup character circle clean column continuationSeparator continuous ctr ctrTitle custom dark1 dark2 "
    "dash dashed decimal default dirty dist dot dotted double drop dt dxa eaVert eastAsia edit end even exact "
    "first firstCol firstRow fixed flat folHlink followedHyperlink ftr hdr hlink horz hyperlink inside "
    "insideMargin just l largest lastCol lastRow left leftMargin light1 light2 line lt1 lt2 majorBidi "
    "majorEastAsia majorHAnsi margin middleDot minor minorBidi minorEastAsia minorHAnsi miter neCell next none "
    "nil norm normal numbering nwCell obj objTx odd off on outside outsideMargin overflow page paragraph pct "
    "phClr pic picTx r rect right rightMargin roman modern swiss script decorative sect seCell separate "
    "separator single sldNum solid sp square subTitle swCell t table text text1 text2 textWrapping thick tight "
    "title titleOnly top topAndBottom topMargin tx tx1 tx2 underscore vert window windowText wrapNone hyphen "
    "heavy notBeside through atLeast lowerRoman upperRoman lowerLetter upperLetter bullet ordinal cardinalText "
    "ordinalText landscape portrait sng dbl thinThick thickThin tri b l t r tl tr bl br inset outset groove ridge "
    "wave threeDEmboss threeDEngrave triple dotDash dotDotDash dashSmallGap words letter cm in mm pt")
_FONT_KEYS = frozenset({
    (W + "rFonts", W + "ascii"), (W + "rFonts", W + "hAnsi"), (W + "rFonts", W + "eastAsia"),
    (W + "rFonts", W + "cs"), (W + "font", W + "name"), (W + "altName", W + "val"), (W + "sym", W + "font"),
    (W14 + "checkedState", W14 + "font"), (W14 + "uncheckedState", W14 + "font"), (A + "latin", "typeface"),
    (A + "ea", "typeface"), (A + "cs", "typeface"), (A + "sym", "typeface"), (A + "font", "typeface"),
    (A + "buFont", "typeface")})
_COLOUR_ATTRS = frozenset({
    "color", "fill", "themeColor", "themeFill", "themeShade", "themeTint", "themeFillShade", "themeFillTint",
    "lastClr", "fillcolor", "strokecolor", "color2", "shadowcolor", "extrusioncolor", "fillcolor2"})
_COLOUR_VALS = frozenset({W + "color", W + "highlight", A + "srgbClr", A + "sysClr", A + "schemeClr", A + "prstClr"})
_LANG_ATTRS = frozenset({"lang", "altLang"})
_LANG_VALS = frozenset({W + "lang", W + "themeFontLang"})
_ENUM_ATTRS = frozenset({
    "type", "val", "relativeFrom", "hAnchor", "vAnchor", "horzAnchor", "vertAnchor", "xAlign", "yAlign", "hRule",
    "lineRule", "wrap", "wrapText", "dropCap", "fldCharType", "hint", "asciiTheme", "hAnsiTheme", "eastAsiaTheme",
    "cstheme", "leader", "orient", "algn", "anchor", "vert", "cap", "cmpd", "prst", "rig", "dir", "clear",
    "spelling", "grammar", "horzOverflow", "vertOverflow", "fontAlgn", "u", "strike", "bwMode", "relativeTo",
    "alignment", "tblpXSpec", "tblpYSpec", "chapSep", "fmt", "format", "display", "offsetFrom", "zOrder", "sz",
    "ext", "joinstyle", "connecttype", "endcap", "dashstyle", "linestyle", "on", "filled", "stroked", "method"})
_COMPAT_NAMES = frozenset({
    "compatibilityMode", "overrideTableStyleFontSizeAndJustification", "enableOpenTypeFeatures",
    "doNotFlipMirrorIndents", "differentiateMultirowTableHeaders", "useWord2013TrackBottomHyphenation",
    "allowHyphenationAtTrackBottom", "allowTextAfterFloatingTableBreak"})
_COMPAT_URI = "http://schemas.microsoft.com/office/word"
# Noms des styles latents de Word (styles intégrés) : chaque mot de la liste, ou un nombre / Word's latent (built-in)
# style names: every word from this list, or a number.
_LATENT_WORDS = words(
    "heading toc index normal title subtitle quote intense strong emphasis subtle reference book list paragraph "
    "bullet number continue caption table grid light medium dark colorful shading accent plain contemporary elegant "
    "professional simple classic web theme footnote endnote text header footer annotation comment subject figures "
    "of envelope address return line page macro authorities signature default font body first indent closing "
    "salutation date note block hyperlink followed html acronym cite code definition keyboard preformatted sample "
    "typewriter variable top bottom form outline balloon placeholder no spacing revision bibliography mention "
    "hashtag unresolved smart link cross columns subtle 3d effects document map e-mail emphasis lined tableau "
    "car char message toa followedhyperlink cell")


def _latent_name(value: str) -> bool:
    found = re.findall(r"[\w-]+", value.lower())
    return bool(found) and all(w in _LATENT_WORDS or w.isdigit() for w in found)


def _reserved_problem(el: etree._Element) -> bool:
    """Style latent hors des noms de Word, réglage de compatibilité inconnu : du texte libre là où Word n'écrit que
    ses propres noms ; l'élément part (keep_list) ou fait refuser (contrôle) / a latent style off Word's names or an
    unknown compatibility setting: free text where Word writes only its own names."""
    if el.tag == W + "lsdException":
        return not _latent_name(el.get(W + "name") or "")
    if el.tag == W + "compatSetting":
        return el.get(W + "name") not in _COMPAT_NAMES or el.get(W + "uri") != _COMPAT_URI
    return False


def font_key(tag: str, key: str) -> bool:
    """(élément, attribut) d'un nom de police / (element, attribute) of a font name."""
    return (tag, key) in _FONT_KEYS


def swept_attribute(tag: str, key: str, value: str) -> bool:
    """Valeur d'attribut à balayer : toute valeur non vide (nombres, GUID, langues, couleurs hexadécimales, polices
    compris), sauf un mot que la norme écrit elle-même à cette place : couleur nommée, code d'écriture, mot énuméré,
    nom réservé de Word (styles latents, réglages de compatibilité) / attribute value to sweep: every non-empty value
    (numbers, GUIDs, languages, hex colours and fonts included), except a word the standard itself writes there."""
    v = value.strip() if value else ""
    if not v:
        return False
    attr = key.rsplit("}", 1)[-1]
    el = local_name(tag)
    if (tag, key) in _FONT_KEYS:
        return True
    if attr in _COLOUR_ATTRS or (attr == "val" and tag in _COLOUR_VALS):
        return v not in _COLOUR_WORDS and v not in _PRESET_COLOURS
    if attr in _LANG_ATTRS or (attr in ("val", "eastAsia", "bidi") and tag in _LANG_VALS):
        return True  # forme contrôlée (fix_typed_values), valeur balayée / shape checked, value swept
    if attr == "script" and el == "font":
        return v not in _SCRIPTS
    if el == "compatSetting":
        return not ((attr == "name" and v in _COMPAT_NAMES) or (attr == "uri" and v == _COMPAT_URI))
    if el == "lsdException" and attr == "name":
        return not _latent_name(v)
    if attr in _ENUM_ATTRS:
        return v not in _ENUM_WORDS
    return True


# Valeurs typées hors forme : une couleur ou une langue qui n'en a pas la forme est du texte libre ; l'attribut part
# (ou prend sa valeur par défaut quand la norme l'exige). Typed values off shape: a colour or a language without its
# shape is free text; the attribute goes (or takes its default when the standard requires it).
_COLOUR_DEFAULTS = {(W + "color", W + "val"): "auto", (W + "highlight", W + "val"): "none",
                    (A + "srgbClr", "val"): "000000", (A + "sysClr", "val"): "windowText",
                    (A + "schemeClr", "val"): "tx1", (A + "prstClr", "val"): "black"}


def _typed_kind(tag: str, key: str) -> str | None:
    if (tag, key) in _FONT_KEYS or ns_of(tag) in _VML_NS:
        return None
    attr = key.rsplit("}", 1)[-1]
    if attr == "val" and tag == A + "prstClr":
        return "preset"
    if attr in _COLOUR_ATTRS or (attr == "val" and tag in _COLOUR_VALS):
        return "colour"
    if attr in _LANG_ATTRS or (attr in ("val", "eastAsia", "bidi") and tag in _LANG_VALS):
        return "lang"
    return None


def _typed_ok(kind: str, value: str) -> bool:
    v = value.strip()
    if not v:
        return True
    if kind == "colour":
        return v in _COLOUR_WORDS or _COLOUR_RE.fullmatch(v) is not None
    if kind == "preset":
        return v in _PRESET_COLOURS
    return _LANG_RE.fullmatch(v) is not None


def fix_typed_values(el: etree._Element) -> int:
    """Couleurs et langues de l'élément sans leur forme : retirées (ou valeur par défaut) ; rend le nombre de
    valeurs retirées qui portaient des mots / colours and languages off shape removed (or defaulted); returns how
    many removed values held words."""
    removed = 0
    for key in list(el.attrib):
        kind = _typed_kind(el.tag, key)
        value = el.attrib[key]
        if kind is None or _typed_ok(kind, value):
            continue
        if re.search(r"[^\W\d_]{3,}", value):
            removed += 1
        default = _COLOUR_DEFAULTS.get((el.tag, key))
        if default is not None:
            el.set(key, default)
        else:
            del el.attrib[key]
    return removed


def typed_value_problem(el: etree._Element) -> bool:
    """Une couleur ou une langue sans sa forme (contrôle de structure) / a colour or language off shape."""
    return any((kind := _typed_kind(el.tag, key)) is not None and not _typed_ok(kind, value)
               for key, value in el.attrib.items())


def _attached(el: etree._Element, root: etree._Element) -> bool:
    top = el
    while top.getparent() is not None:
        top = top.getparent()
    return top is root


def _unwrap(el: etree._Element) -> None:
    parent = el.getparent()
    if parent is None:
        return
    idx = parent.index(el)
    tail = el.tail
    children = list(el)
    for i, child in enumerate(children):
        parent.insert(idx + i, child)
    if tail and tail.strip():
        last = children[-1] if children else None
        if last is not None:
            last.tail = (last.tail or "") + tail
    parent.remove(el)


def _remove(el: etree._Element) -> None:
    parent = el.getparent()
    if parent is not None:
        parent.remove(el)


def _context(parent: etree._Element) -> str:
    """« run », « inline » ou « block » : où un texte de remplacement peut aller / where a placeholder can go."""
    if parent.tag == W + "r":
        return "run"
    if parent.tag in _INLINE_PARENTS:
        return "inline"
    if parent.tag in _AMBIGUOUS_PARENTS:
        up = parent.getparent()
        while up is not None:
            if up.tag == W + "p":
                return "inline"
            if up.tag in (W + "body", W + "tc", W + "hdr", W + "ftr", W + "footnote", W + "endnote",
                          W + "txbxContent"):
                return "block"
            up = up.getparent()
        return "block"
    return "block"


class _Cleaner:
    """Nettoyage d'un texte (corps, en-tête, note…) d'après les règles du §2.7 / cleaning of one story."""

    def __init__(self, counts: Counter, lang: str) -> None:
        self.counts = counts
        self.lang = lang
        self.vml_shapes = 0  # numérotation des formes VML, unique dans le document / VML shape ids, unique
        self.zones: list[etree._Element] = []  # champs simples lus à part par le convertisseur / read apart

    def placeholder(self, el: etree._Element, kind: str) -> None:
        self.counts[align.PLACEHOLDER_COUNT.get(kind, "objects")] += 1
        parent = el.getparent()
        if parent is None:
            return
        t = etree.Element(W + "t")
        t.text = align.placeholder_text(kind, self.lang)
        where = _context(parent)
        node: etree._Element = t
        if where != "run":
            node = etree.Element(W + "r")
            node.append(t)
            if where == "block":
                p = etree.Element(W + "p")
                p.append(node)
                node = p
        node.tail = el.tail
        parent.replace(el, node)

    def clean(self, root: etree._Element) -> None:
        self.zones = []
        self.hidden_runs(root)
        self.alternate_content(root)
        self.revisions(root)
        self.fields(root)
        self.objects(root)
        self.unwrap(root)
        self.remove(root)
        self.repair_tables(root)
        self.make_zones(root)
        keep_list(root, self.counts)

    # 1. passages masqués en mise en forme directe (comme le convertisseur) / directly hidden runs
    def hidden_runs(self, root: etree._Element) -> None:
        for r in list(root.iter(W + "r")):
            rpr = r.find(W + "rPr")
            if rpr is not None and any(f.tag in _VANISH and f.get(W + "val") not in _FALSE for f in rpr):
                _remove(r)
                self.counts["hidden"] += 1

    # 2. contenus alternatifs / alternate content
    def alternate_content(self, root: etree._Element) -> None:
        for ac in list(root.iter(MC + "AlternateContent")):
            if ac.getparent() is None or not _attached(ac, root):
                continue
            choice = ac.find(MC + "Choice")
            fallback = ac.find(MC + "Fallback")
            graphic = [] if choice is None else [
                e for e in choice.iter() if e.tag in (W + "drawing", W + "pict", W + "object")
                or local_name(e.tag) == "contentPart"]
            if not graphic:  # rien de graphique : la branche de repli, celle que lit le convertisseur / fallback
                if fallback is not None:
                    _unwrap(fallback)
                    if choice is not None:
                        _remove(choice)
                    _unwrap(ac)
                else:
                    _remove(ac)
                continue
            # Zone de texte, groupe, zone de dessin ou forme simple (trait, cadre, sans texte ni image) : la branche
            # moderne reste, la branche VML de repli part / text box, group, canvas or plain shape: the modern branch
            # stays, the VML fallback goes.
            if all(e.tag == W + "drawing" and (_is_textbox(e) or _is_group(e) or _is_plain_shape(e))
                   for e in graphic):
                for fb in ac.findall(MC + "Fallback"):
                    _remove(fb)
                for other in ac.findall(MC + "Choice")[1:]:
                    _remove(other)
                _unwrap(choice)
                _unwrap(ac)
            else:
                kinds = {_drawing_kind(e) for e in graphic if e.tag == W + "drawing"}
                self.placeholder(ac, kinds.pop() if len(kinds) == 1 and len(graphic) == 1 else "object")

    # 3. révisions acceptées / revisions accepted
    def revisions(self, root: etree._Element) -> None:
        for el in list(root.iter(*_CONFLICTS)):  # marques de conflit, jamais lues / conflict marks, never read
            if el.getparent() is not None and _attached(el, root):
                _remove(el)
                self.counts["revisions"] += 1
        for tr in list(root.iter(W + "tr")):
            if tr.find(f"{W}trPr/{W}del") is not None:
                _remove(tr)
                self.counts["revisions"] += 1
        for el in list(root.iter()):
            if not isinstance(el.tag, str) or el.getparent() is None:
                continue
            name = local_name(el.tag)
            if el.tag.startswith(W) and name.endswith("PrChange"):
                _remove(el)
                self.counts["revisions"] += 1
        for el in list(root.iter(W + "ins", W + "moveTo", W + "del", W + "moveFrom")):
            parent = el.getparent()
            if parent is not None and parent.tag in (W + "rPr", W + "trPr", W + "tcPr", W + "pPr"):
                _remove(el)
        for el in list(root.iter(*_REVISION_REMOVE)):
            if el.getparent() is not None:
                if el.tag in (W + "del", W + "moveFrom"):
                    self.counts["revisions"] += 1
                _remove(el)
        for el in list(root.iter(W + "ins", W + "moveTo")):
            self.counts["revisions"] += 1
            _unwrap(el)

    # 4. champs figés en leur texte affiché / fields frozen to their shown text
    def fields(self, root: etree._Element) -> None:
        stack: list[dict[str, Any]] = []
        for r in list(root.iter(W + "r")):
            for child in list(r):
                if child.tag == W + "fldChar":
                    kind = child.get(W + "fldCharType")
                    if kind == "begin":
                        stack.append({"instr": [], "codes": [], "drop": [child], "phase": "instr", "result": [],
                                      "nested": False})
                    elif kind == "separate" and stack:
                        stack[-1]["phase"] = "result"
                        stack[-1]["drop"].append(child)
                    elif kind == "end" and stack:
                        f = stack.pop()
                        f["drop"].append(child)
                        if stack:
                            stack[-1]["nested"] = True
                        instr = "".join(f["instr"])
                        canon = canonical_field(instr)
                        if canon is not None and not f["nested"]:
                            if stack and stack[-1]["phase"] == "instr":
                                stack[-1]["drop"].extend(f["drop"] + f["result"])
                            else:  # numéro de page vivant, instruction canonique / live page number, canonical
                                f["codes"][0].text = canon
                                f["codes"][0].set(XML_SPACE, "preserve")
                                for extra in f["codes"][1:]:
                                    _remove(extra)
                            continue
                        self.counts["links" if instr.strip().upper().startswith("HYPERLINK") else "fields"] += 1
                        for el in f["drop"]:
                            _remove(el)
                        if stack and stack[-1]["phase"] == "instr":
                            stack[-1]["drop"].extend(f["result"])
                    else:  # séparation ou fin sans début : retirée / separate or end without a begin: removed
                        _remove(child)
                elif child.tag in (W + "instrText", W + "delInstrText"):
                    if stack:
                        stack[-1]["instr"].append(child.text or "")
                        stack[-1]["drop"].append(child)
                        stack[-1]["codes"].append(child)
                    else:
                        _remove(child)
                elif child.tag in _NOTE_REFS:
                    continue  # appel de note, lu par le convertisseur même dans un code de champ / read anyway
                elif child.tag != W + "rPr" and stack:
                    outer = next((f for f in stack if f["phase"] == "instr"), None)
                    if outer is not None:
                        outer["drop"].append(child)  # contenu d'une instruction / content of an instruction
                    else:
                        stack[-1]["result"].append(child)
        for f in stack:  # champ jamais fermé : son code part, son résultat reste du texte / field never closed
            self.counts["fields"] += 1
            for el in f["drop"]:
                _remove(el)
        # Champs simples : le convertisseur des en-têtes et pieds de page les lit dans leur paragraphe, celui du corps
        # et des notes (mammoth) les saute et liste leur texte à part (« Zones de texte ») ; ils y deviennent une zone
        # à part (make_zones). Simple fields: the header/footer reader reads them inline, the body and notes reader
        # (mammoth) skips them and lists their text apart; there they become a zone of their own (make_zones).
        apart = root.tag not in (W + "hdr", W + "ftr")
        for fs in list(root.iter(W + "fldSimple")):
            if fs.getparent() is None or not _attached(fs, root):
                continue
            instr = fs.get(W + "instr", "") or ""
            canon = canonical_field(instr)
            if canon is not None:
                fs.set(W + "instr", canon)
                continue
            self.counts["links" if instr.strip().upper().startswith("HYPERLINK") else "fields"] += 1
            if apart and not any(up.tag == W + "fldSimple" for up in fs.iterancestors()) \
                    and any((t.text or "").strip() for t in fs.iter(W + "t")):
                for k in list(fs.attrib):
                    del fs.attrib[k]
                self.zones.append(fs)
            else:
                _unwrap(fs)
        for r in list(root.iter(W + "r")):  # courses vidées par les champs / runs emptied by fields
            if r.getparent() is not None and all(c.tag == W + "rPr" for c in r):
                _remove(r)

    def make_zones(self, root: etree._Element) -> None:
        """Texte d'un champ simple du corps (lu à part par le convertisseur) : dans un contrôle de contenu sans nom,
        qui le garde à sa place et le sépare du paragraphe ; le champ part / the shown text of a body simple field
        (read apart by the converter) goes into an unnamed content control, which keeps it in place and apart from
        its paragraph; the field itself goes."""
        for fs in self.zones:
            parent = fs.getparent()
            if parent is None or not _attached(fs, root):
                continue
            sdt = etree.Element(W + "sdt")
            etree.SubElement(sdt, W + "sdtPr")
            content = etree.SubElement(sdt, W + "sdtContent")
            for child in list(fs):
                content.append(child)
            sdt.tail = fs.tail
            parent.replace(fs, sdt)
        self.zones = []

    # 5. objets / objects
    def objects(self, root: etree._Element) -> None:
        for d in list(root.iter(W + "drawing")):
            if not _attached(d, root):
                continue
            if _is_group(d):  # groupe de formes : zones de texte gardées, images retirées / shape group
                self.strip_group(d)
            if _is_textbox(d) or _is_plain_shape(d) or _is_group(d):
                self.strip_textbox(d)
            else:
                self.placeholder(d, _drawing_kind(d))
        for pict in list(root.iter(W + "pict")):
            if not _attached(pict, root):
                continue
            has_box = pict.find(f".//{V}textbox") is not None
            has_image = pict.find(f".//{V}imagedata") is not None or pict.find(f".//{VO}OLEObject") is not None
            has_path = pict.find(f".//{V}textpath") is not None
            if has_path and not has_box:  # filigrane / WordArt : jamais lu, retiré / watermark: never read, removed
                _remove(pict)
                self.counts["objects"] += 1
            elif has_image:
                self.placeholder(pict, "image" if pict.find(f".//{VO}OLEObject") is None else "object")
            elif pict.find(f".//{VO}signatureline") is not None or pict.find(f".//{V}group") is not None:
                self.placeholder(pict, "object")  # ligne de signature sans aperçu, groupe / signature line, group
            else:
                self.strip_vml(pict)
        for obj in list(root.iter(W + "object")):
            if _attached(obj, root):
                self.placeholder(obj, "object")
        for math in list(root.iter(M + "oMathPara", M + "oMath")):
            if math.getparent() is not None and _attached(math, root) and math.getparent().tag != M + "oMathPara":
                self.placeholder(math, "math")
        for ruby in list(root.iter(W + "ruby")):
            if not _attached(ruby, root):
                continue
            base = ruby.find(W + "rubyBase")
            parent = ruby.getparent()
            idx = parent.index(ruby)
            texts = list(base.iter(W + "t")) if base is not None else []
            for i, t in enumerate(texts):
                parent.insert(idx + i, t)
            parent.remove(ruby)
        for chunk in list(root.iter(W + "altChunk")):
            if _attached(chunk, root):
                self.placeholder(chunk, "object")

    def strip_textbox(self, drawing: etree._Element) -> None:
        """Zone de texte gardée : noms, descriptions, liens et remplissages d'image retirés / kept text box: names,
        descriptions, links and picture fills removed."""
        for docpr in drawing.iter(WP + "docPr"):
            for k in ("descr", "title"):
                docpr.attrib.pop(k, None)
            docpr.set("name", f"{_SHAPE_NAMES['en' if self.lang == 'en' else 'fr']} {docpr.get('id', '')}".strip())
            for child in list(docpr):
                docpr.remove(child)
        for el in list(drawing.iter()):
            if not isinstance(el.tag, str) or el.getparent() is None:
                continue
            name = local_name(el.tag)
            if name == "cNvPr" and el.tag != WP + "docPr":
                for k in ("descr", "title"):
                    el.attrib.pop(k, None)
                if "name" in el.attrib:
                    el.set("name", "")
                for child in list(el):
                    el.remove(child)
            elif name in ("hlinkClick", "hlinkHover", "blipFill") or el.tag == A + "extLst":
                if name in ("hlinkClick", "hlinkHover"):
                    self.counts["links"] += 1
                _remove(el)

    def strip_group(self, drawing: etree._Element) -> None:
        """Groupe de formes ou zone de dessin (Word 2010+) : ses images et ses objets (graphique, SmartArt…) partent,
        comptés ; ses zones de texte et formes restent (le convertisseur a lu leur texte dans la branche de repli) /
        shape group or drawing canvas: its pictures and objects go, counted; its text boxes and shapes stay."""
        for member in list(drawing.iter(PIC + "pic", WPG + "graphicFrame", WPC + "graphicFrame", W14 + "contentPart")):
            if member.getparent() is None:
                continue
            kind = "image" if member.tag == PIC + "pic" else "object"
            self.counts[align.PLACEHOLDER_COUNT[kind]] += 1
            _remove(member)

    def strip_vml(self, pict: etree._Element) -> None:
        """Zone de texte VML gardée, d'après la liste de garde VML : éléments hors liste (ligne de signature, texte
        WordArt, encre…) retirés, attributs hors liste (texte de remplacement, titre, lien, o:gfxdata, o:spid…)
        retirés, identifiant renuméroté / kept VML text box, by the VML keep-list."""
        for el in list(pict.iter()):
            if not isinstance(el.tag, str) or el.getparent() is None:
                continue
            if ns_of(el.tag) in _VML_NS and el.tag not in VML_ELEMENTS:
                _remove(el)
                continue
            if any(k.startswith(R) for k in el.attrib):
                _remove(el)  # remplissage ou trait d'image / picture fill or stroke
                continue
            if ns_of(el.tag) in _VML_NS:
                for k in list(el.attrib):
                    if not vml_attr_ok(k):
                        if k.rsplit("}", 1)[-1] == "href":
                            self.counts["links"] += 1
                        del el.attrib[k]
            if el.tag in _VML_SHAPES and "id" in el.attrib:  # l'identifiant peut porter un nom / the id may hold a name
                self.vml_shapes += 1
                el.set("id", f"_x0000_s{2048 + self.vml_shapes}")

    # 6. déballés / unwrapped
    def unwrap(self, root: etree._Element) -> None:
        for sdt in list(root.iter(W + "sdt")):
            if sdt.getparent() is None:
                continue
            if _is_checkbox(sdt):  # case à cocher gardée, sans nom ni étiquette / checkbox kept, no name nor tag
                props = sdt.find(W + "sdtPr")
                for el in list(props if props is not None else []):
                    if el.tag != W14 + "checkbox" and el.tag != W + "rPr":
                        props.remove(el)
                continue
            content = sdt.find(W + "sdtContent")
            parent = sdt.getparent()
            idx = parent.index(sdt)
            for i, child in enumerate(list(content) if content is not None else []):
                parent.insert(idx + i, child)
            parent.remove(sdt)
        for el in list(root.iter(*_UNWRAP)):
            if el.tag == W + "hyperlink":
                self.counts["links"] += 1
            _unwrap(el)

    # 7. retirés / removed
    def remove(self, root: etree._Element) -> None:
        for el in list(root.iter(*_REMOVE)):
            _remove(el)
        for el in list(root.iter(A + "hlinkClick", A + "hlinkHover")):
            self.counts["links"] += 1
            _remove(el)
        for r in list(root.iter(W + "r")):
            if r.getparent() is not None and all(c.tag == W + "rPr" for c in r):
                _remove(r)
        for el in root.iter():
            if not isinstance(el.tag, str):
                continue
            for k in [k for k in el.attrib if k.startswith(W + "rsid") or k in _ID_ATTRS]:
                del el.attrib[k]

    @staticmethod
    def repair_tables(root: etree._Element) -> None:
        for tbl in list(root.iter(W + "tbl")):
            if tbl.find(W + "tr") is None:
                _remove(tbl)
        for tc in root.iter(W + "tc"):
            last = None
            for child in reversed(tc):
                if isinstance(child.tag, str) and child.tag != W + "tcPr":
                    last = child
                    break
            if last is None or last.tag != W + "p":
                tc.append(etree.Element(W + "p"))


def _is_checkbox(sdt: etree._Element) -> bool:
    """Contrôle de contenu « case à cocher » : le convertisseur n'en lit pas le symbole / checkbox content control:
    the converter does not read its glyph."""
    props = sdt.find(W + "sdtPr")
    return props is not None and props.find(W14 + "checkbox") is not None


def _in_checkbox(el: etree._Element) -> bool:
    up = el.getparent()
    while up is not None:
        if up.tag == W + "sdt" and _is_checkbox(up):
            return True
        up = up.getparent()
    return False


def _in_live_field(el: etree._Element) -> bool:
    """Texte affiché d'un numéro de page simple (w:fldSimple gardé), que mammoth ne lit pas : Word le recalcule ; balayé
    comme texte libre / shown text of a kept simple page-number field, which mammoth does not read."""
    return any(up.tag == W + "fldSimple" for up in el.iterancestors())


def _is_textbox(drawing: etree._Element) -> bool:
    gd = drawing.find(f".//{A}graphicData")
    return (gd is not None and gd.get("uri") == _WPS_URI and gd.find(f".//{WPS}txbx") is not None
            and gd.find(f".//{A}blip") is None)


def _is_group(drawing: etree._Element) -> bool:
    """Groupe de formes ou zone de dessin Word 2010+ dont il reste au moins une forme (zone de texte ou forme simple,
    sans image) / Word 2010+ shape group or drawing canvas holding at least one shape."""
    gd = drawing.find(f".//{A}graphicData")
    if gd is None or gd.get("uri") not in (_WPG_URI, _WPC_URI):
        return False
    return any(wsp.find(f".//{A}blip") is None for wsp in gd.iter(WPS + "wsp"))


def _is_plain_shape(drawing: etree._Element) -> bool:
    """Forme sans texte ni image (trait, cadre) : gardée / shape without text nor picture: kept."""
    gd = drawing.find(f".//{A}graphicData")
    return (gd is not None and gd.get("uri") == _WPS_URI and gd.find(f".//{A}blip") is None
            and gd.find(f".//{W}t") is None and gd.find(f".//{WPS}txbx") is None)


def _drawing_kind(drawing: etree._Element) -> str:
    gd = drawing.find(f".//{A}graphicData")
    return _DRAWING_KIND.get(gd.get("uri", "") if gd is not None else "", "object")


def _clean_settings(root: etree._Element) -> None:
    """Réglages reconstruits d'après _SETTINGS_KEEP, plus « retirer les informations personnelles » et « retirer date
    et heure » à leur place dans l'ordre du schéma / settings rebuilt from the keep-list, plus the two privacy flags."""
    for el in list(root):
        if el.tag not in _SETTINGS_KEEP:
            root.remove(el)
    at = 0
    for i, child in enumerate(root):
        if child.tag in _SETTINGS_BEFORE:
            at = i + 1
    for i, tag in enumerate(_SETTINGS_ADDED):
        root.insert(at + i, etree.Element(tag))


THEME_NAMED = (A + "theme", A + "clrScheme", A + "fontScheme", A + "fmtScheme")


def clean_theme_names(root: etree._Element) -> None:
    """Noms du thème et de ses jeux de couleurs, de polices et d'effets : « Office », comme les noms de styles sont
    renommés (jamais lus, souvent la marque de l'organisme) / theme and scheme names become "Office"."""
    for el in root.iter(*THEME_NAMED):
        if el.get("name") is not None:
            el.set("name", "Office")


def _clean_theme(root: etree._Element) -> None:
    """Thème : extensions retirées (famille de thème nommée…), noms neutres / theme: extensions removed, neutral
    names."""
    for el in list(root.iter(A + "extLst")):
        _remove(el)
    clean_theme_names(root)


_STORY_TAGS = frozenset({W + "document", W + "hdr", W + "ftr", W + "footnotes", W + "endnotes"})
# Courses et textes : seulement dans les textes lus ; ailleurs (w:r dans un style) Word refuse le fichier / runs and
# texts only in the read stories; elsewhere (a w:r in a style) Word refuses the file.
_RUN_TAGS = frozenset({W + "r", W + "t", W + "instrText", W + "delText", W + "delInstrText"})


def attr_kept(tag: str, key: str) -> bool:
    """Liste de garde des attributs : espace de noms gardé ; liste VML ; aucun attribut sans espace de noms sur un
    élément w:, w14: ou w15: ; attributs w: de la liste _W_ATTRS seulement (jamais auteur, initiales, date) ; de
    l'espace mc:, seul mc:Ignorable / attribute keep-list."""
    kns = ns_of(key)
    ns = ns_of(tag)
    if kns not in KEPT_ATTR_NS or (ns in _VML_NS and not vml_attr_ok(key)):
        return False
    if kns == "":
        return ns not in _W_FAMILY
    if kns == W_NS:
        return key not in _DROPPED_W_ATTRS and key[len(W):] in _W_ATTRS
    if kns == ns_of(MC):
        return key == MC + "Ignorable"
    return True


def keep_list(root: etree._Element, counts: Counter) -> None:
    """Liste de garde d'une partie gardée : éléments d'un espace de noms hors KEPT_NS (avec leur contenu) et éléments
    VML hors VML_ELEMENTS retirés, attributs hors liste (attr_kept) retirés, valeurs VML d'après leur forme, texte
    retiré de tout élément hors TEXT_ELEMENTS (et de tout w:t hors des textes lus : document, en-têtes, pieds de
    page, notes) ; un texte retiré est compté (unread_text). Keep-list of a kept part: elements of another namespace
    (with their content), VML elements off the list, attributes off the list, VML values without their shape, and
    the text of every element outside TEXT_ELEMENTS (and of every w:t outside the read stories) are removed; removed
    text is counted."""
    story = root.tag in _STORY_TAGS
    for el in list(root.iter()):
        if not isinstance(el.tag, str):
            if el.getparent() is not None:
                _remove(el)
            continue
        if el is not root and not _attached(el, root):
            continue
        ns = ns_of(el.tag)
        if el is not root and (ns not in KEPT_NS or (ns in _VML_NS and el.tag not in VML_ELEMENTS)):
            if any(align.has_key(t) for t in el.itertext()) or align.has_key(el.tail or ""):
                counts["unread_text"] += 1
            _remove(el)  # sa queue part avec lui / its tail goes with it
            continue
        if _reserved_problem(el):
            counts["unread_text"] += 1
            _remove(el)
            continue
        if not story and el.tag in _RUN_TAGS:  # course hors des textes lus : jamais à sa place / run off the stories
            if align.has_key("".join(el.itertext())):
                counts["unread_text"] += 1
            _remove(el)
            continue
        for k in list(el.attrib):
            if not attr_kept(el.tag, k):
                if ns_of(k) in ("", W_NS) and re.search(r"[^\W\d_]{3,}", el.attrib[k]) \
                        and k not in _DROPPED_W_ATTRS and not k.startswith(W + "rsid"):
                    counts["unread_text"] += 1
                del el.attrib[k]
        counts["unread_text"] += fix_typed_values(el)
        if el.text and el.text.strip() and (el.tag not in TEXT_ELEMENTS or not story):
            if align.has_key(el.text):
                counts["unread_text"] += 1
            el.text = None
        if el.tail and el.tail.strip():
            if align.has_key(el.tail):
                counts["unread_text"] += 1
            el.tail = None
    _clean_vml_values(root, counts)
    _clean_ignorable(root)


def _clean_ignorable(root: etree._Element) -> None:
    """mc:Ignorable ne garde que les préfixes canoniques des espaces de Word 2010/2013 gardés qu'il citait (la
    racine les déclare tous, canonical_xml) / mc:Ignorable keeps only the canonical prefixes of the kept Word
    2010/2013 namespaces it listed."""
    for el in root.iter():
        value = el.get(MC + "Ignorable") if isinstance(el.tag, str) else None
        if value is None:
            continue
        nsmap = el.nsmap
        uris = {nsmap.get(p) for p in value.split()}
        kept = [p for p, uri in CANON_NS.items() if uri in _IGNORABLE and uri in uris]
        if kept:
            el.set(MC + "Ignorable", " ".join(kept))
        else:
            del el.attrib[MC + "Ignorable"]


def canonical_xml(root: etree._Element, canon: dict[str, str] | None = None) -> bytes:
    """Partie sérialisée avec les seules déclarations canoniques (`canon`, CANON_NS par défaut) sur sa racine :
    toute autre déclaration part ; un préfixe non canonique d'un espace gardé est réécrit (arbre refait) / part
    serialised with the canonical declarations only, on its root; any other declaration goes; a non-canonical prefix
    of a kept namespace is rewritten (tree rebuilt)."""
    canon = CANON_NS if canon is None else canon
    pairs = set(canon.items())
    etree.cleanup_namespaces(root, top_nsmap=canon, keep_ns_prefixes=list(canon))
    if any(pair not in pairs for _e, pair in etree.iterwalk(root, events=("start-ns",))):
        root = _rebuilt(root, canon)
    return to_xml(root)


def _rebuilt(root: etree._Element, canon: dict[str, str]) -> etree._Element:
    """Copie de l'arbre sous une racine qui déclare `canon` : chaque élément et attribut prend le préfixe canonique de
    son espace de noms / copy of the tree under a root declaring `canon`."""
    new = etree.Element(root.tag, attrib=dict(root.attrib), nsmap=canon)
    new.text = root.text
    stack = [(root, new)]
    while stack:
        src, dst = stack.pop()
        for child in src:
            if not isinstance(child.tag, str):
                continue
            copy = etree.SubElement(dst, child.tag, attrib=dict(child.attrib))
            copy.text, copy.tail = child.text, child.tail
            stack.append((child, copy))
    return new


def ns_problem(root: etree._Element, canon: dict[str, str] | None = None) -> bool:
    """Une déclaration d'espace de noms hors de la table canonique / a namespace declaration off the canonical
    table."""
    pairs = set((CANON_NS if canon is None else canon).items())
    return any(pair not in pairs for _e, pair in etree.iterwalk(root, events=("start-ns",)))


def keep_list_problem(root: etree._Element) -> bool:
    """Vrai si la partie sort de la liste de garde (contrôle de structure) / true when the part breaks the keep-list."""
    story = root.tag in _STORY_TAGS
    if ns_problem(root):
        return True
    for el in root.iter():
        if not isinstance(el.tag, str):
            return True
        ns = ns_of(el.tag)
        if ns not in KEPT_NS or (ns in _VML_NS and el.tag not in VML_ELEMENTS):
            return True
        for k, v in el.attrib.items():
            if not attr_kept(el.tag, k) or k.startswith(W + "rsid") or k in _ID_ATTRS \
                    or (ns in _VML_NS and not vml_value_ok(k, v)):
                return True
        if typed_value_problem(el):
            return True
        if (el.text and el.text.strip() and (el.tag not in TEXT_ELEMENTS or not story)) \
                or (el.tail and el.tail.strip()):
            return True
        if el.tag in _CONFLICTS or _reserved_problem(el) or (not story and el.tag in _RUN_TAGS):
            return True
        if el.tag == W + "instrText" and canonical_field(el.text or "") != (el.text or ""):
            return True
        if el.tag == W + "fldSimple" and canonical_field(el.get(W + "instr") or "") != el.get(W + "instr"):
            return True
        if el.tag in (VO + "signatureline", V + "textpath", V + "imagedata"):
            return True
    return False


def _clean_fonts(root: etree._Element) -> None:
    for el in list(root.iter(W + "embedRegular", W + "embedBold", W + "embedItalic", W + "embedBoldItalic")):
        _remove(el)


def replace_fonts(roots: list[etree._Element], values: list[str], reference: str,
                  neutral: str = NEUTRAL_FONT) -> int:
    """Décision du propriétaire : chaque nom de police (w:rFonts, table des polices, symboles, cases à cocher,
    a:latin/ea/cs/sym/font/buFont du thème et des formes) est balayé contre les valeurs masquées ; un nom touché est
    remplacé partout dans le paquet par une police neutre (Calibri) au lieu de faire refuser le fichier. Rend le
    nombre de noms remplacés. Owner's decision: every font name is swept against the masked values; a hit is replaced
    everywhere in the package by a neutral font instead of refusing the file. Returns the number of names replaced."""
    found = [(el, key) for root in roots for el in root.iter() if isinstance(el.tag, str)
             for key in el.attrib if (el.tag, key) in _FONT_KEYS]
    hit = sweep.masked_names((el.get(key) for el, key in found), values, reference)
    if not hit:
        return 0
    for el, key in found:
        if el.get(key) in hit:
            el.set(key, neutral)
    for root in roots:  # table des polices : une entrée neutre, sans les signatures de l'ancienne / font table
        if root.tag != W + "fonts":
            continue
        seen: set[str] = set()
        for font in list(root.iter(W + "font")):
            name = font.get(W + "name") or ""
            if name in seen:
                _remove(font)
                continue
            seen.add(name)
            if name == neutral:
                for child in list(font):
                    font.remove(child)
    return len(hit)


BULLET = "•"  # puce neutre / neutral bullet


def lvl_text_ok(value: str, bullet: bool) -> bool:
    """Texte de niveau gardé tel quel : la puce d'une liste à puces (un ou deux caractères, un glyphe et non un mot,
    « o » de Courier New ou « § » de Wingdings), ou des mots de numérotation courants seulement / a level text kept
    as is: a bulleted list's glyph (one or two characters), or common numbering words only."""
    from .. import taxonomy

    if bullet and len(value) <= 2:
        return True
    if re.search(r"\d{4,}", re.sub(r"%\d{1,2}", "", value)):
        return False  # une suite de chiffres (numéro, téléphone) n'est pas une numérotation / digits run
    return all(taxonomy.fold(w) in NUMBERING_WORDS for w in re.findall(r"[^\W\d_]+", value))


def _clean_numbering(root: etree._Element, counts: Counter) -> None:
    """Puces image retirées ; un texte de niveau ne garde ses mots que s'ils sont des mots de numérotation courants
    (jamais lu par le convertisseur), la puce d'une liste à puces reste (sinon « • ») ; un mot retiré est compté ;
    noms de listes retirés / picture bullets removed; a level text keeps its words only when they are common numbering
    words, a bulleted list keeps its glyph (else "•"); a removed word is counted; list names removed."""
    for el in list(root.iter(W + "numPicBullet", W + "lvlPicBulletId")):
        _remove(el)
    for el in list(root.iter(W + "abstractNum")):
        for name in el.findall(W + "name"):
            el.remove(name)
    for lvl in root.iter(W + "lvl"):
        text = lvl.find(W + "lvlText")
        if text is None:
            continue
        fmt = lvl.find(W + "numFmt")
        bullet = fmt is not None and fmt.get(W + "val") == "bullet"
        value = text.get(W + "val", "") or ""
        if lvl_text_ok(value, bullet):
            continue
        if align.has_key(value):
            counts["unread_text"] += 1
        if bullet:
            text.set(W + "val", BULLET)
        else:
            ilvl = lvl.get(W + "ilvl") or "0"
            fallback = f"%{int(ilvl) + 1}." if ilvl.isdigit() and int(ilvl) < 9 else "%1."
            kept = re.sub(r"(?<!%)(?<!\d)\d{4,}", "", re.sub(r"[^\W\d_]+", "", value))
            text.set(W + "val", " ".join(kept.split()) or fallback)


def style_ids(styles: list[etree._Element]) -> set[str]:
    """Identifiants des styles définis / ids of the defined styles."""
    return {st.get(W + "styleId") or "" for root in styles for st in root.iter(W + "style")} - {""}


def _rename_styles(styles: list[etree._Element], others: list[etree._Element],
                   shows: Callable[[list[str]], bool], lang: str) -> int:
    """Styles dont le nom ou l'alias montre une valeur masquée (`shows`) : renommés « Style perso n » / « PersoN »,
    chaque référence réécrite / styles whose name or alias shows a masked value (`shows`): renamed, every reference
    rewritten."""
    if not styles:
        return 0
    label, prefix = _STYLE_NAMES["en" if lang == "en" else "fr"]
    used = {st.get(W + "styleId") for root in styles for st in root.iter(W + "style")}
    mapping: dict[str, str] = {}
    n = 0
    for root in styles:
        for st in root.iter(W + "style"):
            texts = [el.get(W + "val", "") or "" for el in st if el.tag in (W + "name", W + "aliases")]
            old = st.get(W + "styleId") or ""
            if not any(texts) or not shows([*texts, old]):
                continue
            if old in mapping:
                new = mapping[old]
            else:
                n += 1
                new = f"{prefix}{n}"
                while new in used:
                    n += 1
                    new = f"{prefix}{n}"
                used.add(new)
                mapping[old] = new
            st.set(W + "styleId", new)
            for el in list(st):
                if el.tag == W + "aliases":
                    st.remove(el)
                elif el.tag == W + "name":
                    el.set(W + "val", f"{label} {new[len(prefix):]}")
    if mapping:
        for root in [*styles, *others]:
            for el in root.iter(*_STYLE_REFS):
                if el.get(W + "val") in mapping:
                    el.set(W + "val", mapping[el.get(W + "val")])
    return len(mapping)


# --- Morceaux de texte / text pieces -----------------------------------------------------------------------------

_BREAKERS = {W + "drawing", W + "pict", W + "object", W + "footnoteReference", W + "endnoteReference",
             MC + "AlternateContent", W + "txbxContent", W + "altChunk"}
# Caractères spéciaux comme les lit chaque convertisseur / special characters as each converter reads them:
# - corps, notes (mammoth) : tabulation et saut de ligne (pas de page ni de colonne) valent un espace, trait d'union
#   insécable ou conditionnel et symbole (w:sym, table de mammoth) un caractère, w:cr et w:ptab rien ; w:dir, w:bdo et
#   w:fldSimple ne sont pas lus dans le paragraphe ;
# - en-têtes et pieds de page (lecteur du convertisseur) : tabulation, tout saut et w:cr valent un espace, le reste
#   rien ; tout est lu dans le paragraphe.
# Body and notes (mammoth): tab and line break are a space, hyphens and w:sym a character, w:cr and w:ptab nothing;
# w:dir, w:bdo and w:fldSimple are not read in the paragraph. Headers/footers: tab, every break and w:cr a space.
_CHARS = {W + "noBreakHyphen": "‑", W + "softHyphen": "­"}
_UNREAD_IN_BODY = {W + "dir", W + "bdo"}
_SKIP = {W + "rPr", W + "pPr", W + "instrText", W + "delText", W + "delInstrText", W + "sectPr"}


def symbol_char(el: etree._Element) -> str:
    """Caractère que mammoth donne à un w:sym (sa table des polices de symboles), « » s'il n'en donne aucun /
    character mammoth gives a w:sym (its symbol-font table), "" when it gives none."""
    try:
        from mammoth.docx.dingbats import dingbats
    except ImportError:  # pragma: no cover - mammoth vient avec le moteur / mammoth ships with the engine
        return ""
    font = el.get(W + "font")
    char = el.get(W + "char") or ""
    try:
        code = dingbats.get((font, int(char, 16)))
        if code is None and re.match("^F0..", char):
            code = dingbats.get((font, int(char[2:], 16)))
        return chr(code) if code is not None else ""
    except (ValueError, TypeError, OverflowError):
        return ""


def _sym_unread(sym: etree._Element, story: str) -> bool:
    """Un w:sym que le convertisseur ne lit pas : hors du corps et des notes, police hors de la table de mammoth, ou
    dans un w:dir / w:bdo du corps (contrôle de structure) / a w:sym the converter does not read."""
    if story not in (W + "document", W + "footnotes", W + "endnotes") or not symbol_char(sym):
        return True
    if _in_checkbox(sym):
        return False
    # w:dir, w:bdo, champ simple et sa zone (w:sdt) : jamais lus dans le paragraphe / never read in the paragraph
    hidden = _UNREAD_IN_BODY | _SKIP | {W + "fldSimple", W + "sdt"}
    return any(up.tag in hidden for up in sym.iterancestors())


class _FieldSlot:
    """Texte affiché d'un champ vivant (PAGE…) : peut être vidé, jamais reçoit de balise ; une plage du moteur qui le
    touche refuse (file_positions) / shown text of a live field: may be emptied, never holds a tag."""

    __slots__ = ("el",)
    accepts_tag = False
    locked = True

    def __init__(self, el: etree._Element) -> None:
        self.el = el

    @property
    def text(self) -> str:
        return self.el.text or ""

    @text.setter
    def text(self, value: str) -> None:
        self.el.text = value
        self.el.set(XML_SPACE, "preserve")


class _CharSlot:
    """Trait d'union insécable ou conditionnel (un caractère, un élément) : retiré si recouvert / non-breaking or soft
    hyphen (one char, one element): removed when covered."""

    __slots__ = ("char", "el")
    accepts_tag = False
    locked = False

    def __init__(self, el: etree._Element, char: str) -> None:
        self.el = el
        self.char = char

    @property
    def text(self) -> str:
        return self.char if self.el.getparent() is not None else ""

    @text.setter
    def text(self, value: str) -> None:
        if value != self.char:
            _remove(self.el)


class _Pieces:
    """Morceaux d'un paragraphe, lus comme le convertisseur de ce texte les lit (`body` : mammoth, sinon le lecteur
    des en-têtes et pieds de page) ; le texte d'un champ simple du corps, lu à part, va dans `zones` / pieces of one
    paragraph, read as this story's converter reads it; a body simple field's text, read apart, goes to `zones`."""

    def __init__(self, body: bool, zones: list[align.Piece]) -> None:
        self.body = body
        self.zones = zones
        self.out: list[align.Piece] = []
        self.cur: align.Piece = []
        self.fields: list[str] = []  # phases des champs ouverts / phases of open fields

    def flush(self) -> None:
        if self.cur:
            self.out.append(self.cur)
        self.cur = []

    def add(self, slot: Any, text: str) -> None:
        self.cur.append((slot, text))

    def walk(self, el: etree._Element, in_field: bool) -> None:
        body = self.body
        for child in el:
            tag = child.tag
            if not isinstance(tag, str) or tag in _SKIP or tag == W + "p":
                continue
            if tag in _BREAKERS or (tag == W + "sdt" and _is_checkbox(child)):
                self.flush()
            elif tag == W + "sdt":  # zone d'un champ simple du corps (make_zones) / a body simple field's zone
                if body:
                    zone = _Pieces(False, self.zones)
                    zone.walk(child, False)
                    zone.flush()
                    self.zones.extend(zone.out)
                else:
                    self.walk(child, in_field)
            elif tag == W + "fldSimple":  # numéro de page vivant / live page number
                if not body:
                    self.walk(child, True)
            elif tag in _UNREAD_IN_BODY and body:
                continue
            elif tag == W + "t":
                if (child.text or "") in align.PLACEHOLDER_TEXTS or _in_checkbox(child):
                    self.flush()
                    continue
                locked = in_field or bool(self.fields)
                self.add(_FieldSlot(child) if locked else child, child.text or "")
            elif tag == W + "fldChar":
                kind = child.get(W + "fldCharType")
                if kind == "begin":
                    self.fields.append("instr")
                elif kind == "separate" and self.fields:
                    self.fields[-1] = "result"
                elif kind == "end" and self.fields:
                    self.fields.pop()
            elif tag == W + "tab":
                self.add(None, " ")
            elif tag == W + "br":
                if not body or child.get(W + "type") not in ("page", "column"):
                    self.add(None, " ")
            elif tag == W + "cr":
                if not body:
                    self.add(None, " ")
            elif tag in _CHARS:
                if body:
                    self.add(_CharSlot(child, _CHARS[tag]), _CHARS[tag])
            elif tag == W + "sym":
                char = symbol_char(child) if body else ""
                if char:
                    self.add(_CharSlot(child, char), char)
            else:
                self.walk(child, in_field)


def _paragraph_pieces(p: etree._Element, body: bool, zones: list[align.Piece]) -> list[align.Piece]:
    reader = _Pieces(body, zones)
    reader.walk(p, False)
    reader.flush()
    return reader.out


def story_pieces(root: etree._Element) -> Iterator[align.Piece]:
    """Morceaux de texte d'un texte Word dans l'ordre du document : les w:t d'un paragraphe entre deux coupures
    (zone de texte imbriquée, appel de note, objet, texte de remplacement), puis, pour le corps et les notes, le texte
    des champs simples, que le convertisseur liste à part / text pieces of a story, in order, then (body and notes)
    the simple fields' text, which the converter lists apart."""
    body = root.tag not in (W + "hdr", W + "ftr")
    zones: list[align.Piece] = []
    for p in root.iter(W + "p"):
        yield from _paragraph_pieces(p, body, zones)
    yield from zones


def _slot_element(slot: Any) -> etree._Element | None:
    if slot is None:
        return None
    return slot.el if isinstance(slot, _FieldSlot | _CharSlot) else slot


# --- Paquet / package --------------------------------------------------------------------------------------------

class _Doc:
    """Paquet Word lu, nettoyé, puis réécrit d'après la liste des parties gardées / Word package read, cleaned, then
    rewritten from the keep-list."""

    def __init__(self, pkg: Package) -> None:
        self.pkg = pkg
        self.counts: Counter = Counter()
        rels = read_rels(pkg, "")
        main = next((r for r in rels if r["short"] == "officeDocument" and not r["external"]
                     and r["type"].startswith(_OFFICE_REL)), None)
        if main is None or not pkg.has(main["target"]):
            raise SamefmtError("file_kind_mismatch")
        ctype = pkg.content_type()
        if ctype(main["target"]) not in MAIN_TYPES:
            raise SamefmtError("file_kind_mismatch")
        self.main_src = main["target"]
        self.document = pkg.xml(self.main_src)
        if self.document is None or self.document.tag != W + "document":
            raise SamefmtError("file_kind_mismatch")
        if any(n.lower().endswith("vbaproject.bin") or n.lower().endswith("vbadata.xml") for n in pkg.names):
            self.counts["macros"] += 1
        self.kept: dict[str, etree._Element] = {}  # short → racine / root
        self.stories: list[tuple[str, str, str, etree._Element]] = []  # (short, ancien id, nom, racine)
        # En-têtes et pieds de page affichés : ceux qu'une section appelle / headers and footers a section calls.
        shown = {el.get(R + "id") for el in self.document.iter(W + "headerReference", W + "footerReference")}
        n_header = n_footer = 0
        for rel in read_rels(pkg, self.main_src):
            short = rel["short"]
            if rel["external"]:
                continue
            if short in _STORY_ROOT and rel["id"] not in shown:
                continue  # jamais affiché : laissé de côté / never shown: left out
            if short in _KEPT and short not in self.kept and pkg.has(rel["target"]):
                root = pkg.xml(rel["target"])
                if root is None or root.tag != _KEPT[short][3]:
                    continue
                if short == "theme" and read_rels(pkg, rel["target"]):
                    continue  # thème avec images : laissé de côté (Word en rétablit un) / theme with pictures: dropped
                self.kept[short] = root
            elif short in _STORY_ROOT and pkg.has(rel["target"]):
                root = pkg.xml(rel["target"])
                if root is None or root.tag != _STORY_ROOT[short]:
                    continue
                if short == "header":
                    n_header += 1
                    name = f"word/header{n_header}.xml"
                else:
                    n_footer += 1
                    name = f"word/footer{n_footer}.xml"
                self.stories.append((short, rel["id"], name, root))
            elif short == "comments" and pkg.has(rel["target"]):
                root = pkg.xml(rel["target"])
                if root is not None:
                    self.counts["comments"] += sum(1 for _c in root.iter(W + "comment"))

    def story_roots(self) -> list[tuple[str, etree._Element]]:
        """(nom canonique, racine) des textes, dans l'ordre du Markdown du convertisseur : corps, notes, en-têtes et
        pieds de page / stories in the converter's Markdown order."""
        out = [(OUT_MAIN, self.document)]
        for short in ("footnotes", "endnotes"):
            if short in self.kept:
                out.append((_KEPT[short][0], self.kept[short]))
        out.extend((name, root) for _s, _id, name, root in self.stories)
        return out

    def clean(self, lang: str) -> None:
        cleaner = _Cleaner(self.counts, lang)
        for _name, root in self.story_roots():
            cleaner.clean(root)
        if "settings" in self.kept:
            _clean_settings(self.kept["settings"])
        if "fontTable" in self.kept:
            _clean_fonts(self.kept["fontTable"])
        if "numbering" in self.kept:
            _clean_numbering(self.kept["numbering"], self.counts)
        if "theme" in self.kept:
            _clean_theme(self.kept["theme"])
        for root in self.kept.values():  # identifiants de révision partout / revision ids everywhere
            for el in root.iter():
                if isinstance(el.tag, str):
                    for k in [k for k in el.attrib if k.startswith(W + "rsid") or k in _ID_ATTRS]:
                        del el.attrib[k]
            keep_list(root, self.counts)
        self.drop_dangling_styles()
        self.unique_drawing_ids()

    def drop_dangling_styles(self) -> None:
        """Renvoi de style vers un style qui n'existe pas (w:pStyle="0698765432" sans style de cet identifiant) : du
        texte libre, jamais un style ; l'élément part (Word prendrait le style par défaut) / a style reference to no
        style is free text, never a style; the element goes (Word would use the default style)."""
        ids = style_ids([self.kept[s] for s in ("styles", "stylesWithEffects") if s in self.kept])
        for root in [root for _n, root in self.story_roots()] + list(self.kept.values()):
            for el in list(root.iter(*_STYLE_REFS)):
                if el.get(W + "val") not in ids:
                    _remove(el)

    def unique_drawing_ids(self) -> None:
        """Identifiants wp:docPr uniques dans tout le document (des fichiers réels en répètent, Word les répare) /
        unique wp:docPr ids across the document (real files repeat some, Word repairs them)."""
        doc_prs = [el for _n, root in self.story_roots() for el in root.iter(WP + "docPr")]
        numbers = [int(v) for el in doc_prs if (v := el.get("id") or "").isdigit()]
        top = max(numbers, default=0)
        seen: set[str] = set()
        for el in doc_prs:
            value = el.get("id") or ""
            if value in seen or not value.isdigit():
                top += 1
                value = str(top)
                el.set("id", value)
            seen.add(value)

    def rename_styles(self, values: list[str], lang: str) -> None:
        if not values:
            return
        styles = [self.kept[s] for s in ("styles", "stylesWithEffects") if s in self.kept]
        others = [root for _n, root in self.story_roots()]
        others += [self.kept[s] for s in ("numbering", "settings") if s in self.kept]
        _rename_styles(styles, others, lambda texts: bool(sweep.relative(values, "", texts)), lang)

    def replace_fonts(self, values: list[str], reference: str) -> int:
        roots = [root for _n, root in self.story_roots()] + list(self.kept.values())
        return replace_fonts(roots, values, reference)

    def sweep_orphans(self, units: set[etree._Element], read: set[etree._Element]) -> None:
        """Tout w:t hors d'un morceau gardé (contenu mal placé) est vidé / every w:t outside a kept piece is emptied.
        `units` garde les éléments eux-mêmes (un id() de mandataire lxml peut être réutilisé) / holds the elements.
        Le texte affiché d'un numéro de page simple qui n'est pas une unité (corps, notes : le convertisseur ne le lit
        pas là) prend un texte neutre que Word recalcule, s'il n'a pas déjà la forme d'un numéro / the shown text of
        a simple page field that is not a unit gets a neutral text Word recomputes, unless it is number-shaped. Un
        morceau de ponctuation seule n'est gardé que là où le convertisseur lit (`read` : les éléments de tous les
        morceaux, unités ou non) ; ailleurs (w:dir d'une note…) il est vidé, comme tout symbole / a punctuation-only
        piece is kept only where the converter reads (`read`: the elements of every piece); elsewhere it is emptied,
        like any symbol."""
        for _name, root in self.story_roots():
            for t in root.iter(W + "t"):
                text = t.text or ""
                if t in units or text in align.PLACEHOLDER_TEXTS or _in_checkbox(t):
                    continue
                if _in_live_field(t):
                    if text.strip() and not PAGE_SHAPE.fullmatch(text.strip()):
                        if align.has_key(text):
                            self.counts["unread_text"] += 1
                        t.text = "1"
                    continue
                if not text.strip() or (t in read and not align.is_unit_text(text)):
                    continue
                t.text = ""
                self.counts["unread_text"] += 1
            # Symbole (w:sym) : gardé seulement s'il est un caractère d'un morceau lu (police de symboles que la table
            # de mammoth connaît, corps ou notes) ; ailleurs (en-tête, pied de page, police ordinaire qui écrit des
            # lettres, w:dir) Word le montre mais le convertisseur ne le lit pas : il part. A w:sym is kept only when
            # it is a character of a read piece; elsewhere Word shows it but the converter never reads it: it goes.
            emptied: set[etree._Element] = set()  # un passage compté par paragraphe / one count per paragraph
            for sym in list(root.iter(W + "sym")):
                if sym in read or sym in units or (_in_checkbox(sym) and symbol_char(sym)):
                    continue
                emptied.add(next(sym.iterancestors(W + "p"), root))
                _remove(sym)
            self.counts["unread_text"] += len(emptied)

    def write(self) -> bytes:
        """Paquet de sortie : noms canoniques, relations renumérotées, types de contenu régénérés / output package."""
        main_rels: list[dict] = []
        ids: dict[str, str] = {}
        parts: dict[str, bytes] = {}
        types: dict[str, str] = {OUT_MAIN: OUT_MAIN_TYPE}
        for short in _KEPT:
            if short in self.kept:
                name, rtype, ctype, _root = _KEPT[short]
                main_rels.append({"id": f"rId{len(main_rels) + 1}", "type": rtype,
                                  "target": name, "external": False})
                types[name] = ctype
                parts[name] = canonical_xml(self.kept[short])
        for short, old_id, name, _root in self.stories:
            new_id = f"rId{len(main_rels) + 1}"
            ids[old_id] = new_id
            main_rels.append({"id": new_id, "type": _OFFICE_REL + short, "target": name, "external": False})
            types[name] = _STORY_CT[short]
        for el in list(self.document.iter()):
            if not isinstance(el.tag, str):
                continue
            for k in [k for k in el.attrib if k.startswith(R)]:
                if el.attrib[k] in ids:
                    el.set(k, ids[el.attrib[k]])
                elif el.tag in (W + "headerReference", W + "footerReference"):
                    _remove(el)  # en-tête absent du paquet / header missing from the package
                    break
                else:
                    raise SamefmtError("file_structure")
        for _short, _old_id, name, root in self.stories:
            _no_references(root)
            parts[name] = canonical_xml(root)
        for short in ("footnotes", "endnotes", "settings", "styles", "stylesWithEffects", "numbering", "fontTable",
                      "theme"):
            if short in self.kept:
                _no_references(self.kept[short])
        parts[OUT_MAIN] = canonical_xml(self.document)
        entries: list[tuple[str, bytes, bool]] = [
            ("[Content_Types].xml", content_types_xml(types), False),
            ("_rels/.rels", rels_xml("", [{"id": "rId1", "type": _OFFICE_REL + "officeDocument",
                                           "target": OUT_MAIN, "external": False}]), False),
            (OUT_MAIN, parts.pop(OUT_MAIN), False),
            (rels_name(OUT_MAIN), rels_xml(OUT_MAIN, main_rels), False),
        ]
        entries.extend((name, parts[name], False) for name in sorted(parts))
        return write_zip(entries)


def _remove_field(t: etree._Element) -> None:
    """Retire le champ vivant qui tient ce w:t : le w:fldSimple, ou les courses de « begin » à « end » / removes the
    live field holding this w:t: the w:fldSimple, or the runs from "begin" to "end"."""
    if t.getparent() is None:
        return
    simple = next((up for up in t.iterancestors(W + "fldSimple")), None)
    if simple is not None:
        _remove(simple)
        return
    run = t.getparent()
    container = run.getparent() if run is not None else None
    if run is None or run.tag != W + "r" or container is None:
        return
    siblings = list(container)
    at = siblings.index(run)

    def kind(el: etree._Element) -> str | None:
        fc = el.find(W + "fldChar") if el.tag == W + "r" else None
        return fc.get(W + "fldCharType") if fc is not None else None

    start = end = None
    depth = 0
    for i in range(at, -1, -1):
        k = kind(siblings[i])
        if k == "end" and i != at:
            depth += 1
        elif k == "begin":
            if depth == 0:
                start = i
                break
            depth -= 1
    depth = 0
    for i in range(at, len(siblings)):
        k = kind(siblings[i])
        if k == "begin" and i != at:
            depth += 1
        elif k == "end":
            if depth == 0:
                end = i
                break
            depth -= 1
    if start is None or end is None:
        return
    for el in siblings[start:end + 1]:
        _remove(el)


def _no_references(root: etree._Element) -> None:
    """Une partie sans relations ne garde aucune référence r:* / a part without relationships keeps no r:* ref."""
    for el in root.iter():
        if isinstance(el.tag, str) and any(k.startswith(R) for k in el.attrib):
            raise SamefmtError("file_structure")


# --- Protocole de famille / family protocol ----------------------------------------------------------------------

def protect(data: bytes | None, job: ProtectJob) -> Written:
    """Fichier Word protégé : nettoyé d'après la liste des parties gardées, masques du moteur reportés par
    alignement, unités ancrées dans protected_md / protected Word file."""
    if not data:
        raise SamefmtError("file_unreadable")
    doc = _Doc(open_package(data))
    doc.clean(job.lang)
    transfer = align.Transfer(job.source_md, job.protected_md, job.spans)
    units: list[Unit] = []
    kept_slots: set[etree._Element] = set()
    read_slots: set[etree._Element] = set()  # éléments de tous les morceaux lus / elements of every read piece
    for name, root in doc.story_roots():
        n = 0
        for piece in list(story_pieces(root)):
            read_slots.update(el for slot, _c in piece if (el := _slot_element(slot)) is not None)
            anchors = transfer.place(piece)
            if anchors is None:
                continue
            units.append(Unit(name, f"p{n}", anchors))
            n += 1
            kept_slots.update(el for slot, _c in piece if (el := _slot_element(slot)) is not None)
    doc.counts["unread_text"] += transfer.unread
    doc.sweep_orphans(kept_slots, read_slots)
    doc.rename_styles(list(job.values), job.lang)
    # Polices dont le nom montre une valeur masquée : remplacées, comptées avec les propriétés du fichier / fonts
    # whose name shows a masked value: replaced, counted with the file properties.
    doc.counts["properties"] += doc.replace_fonts(list(job.values), job.protected_md)
    out = doc.write()
    removed = {k: int(v) for k, v in doc.counts.items() if v}
    removed["properties"] = removed.get("properties", 0) + 1
    # « lang » : langue des noms de styles renommés à la version finale / language of the styles renamed later.
    return Written(out, units, removed, {"stories": [name for name, _root in doc.story_roots()],
                                         "lang": "en" if job.lang == "en" else "fr"})


def _stories(pkg: Package, meta: dict) -> list[str]:
    names = meta.get("stories") if isinstance(meta, dict) else None
    if isinstance(names, list) and all(isinstance(n, str) for n in names):
        return [n for n in names if pkg.has(n)]
    found = [OUT_MAIN]
    found += [n for n in ("word/footnotes.xml", "word/endnotes.xml") if pkg.has(n)]
    found += sorted((n for n in pkg.names if re.fullmatch(r"word/(header|footer)\d+\.xml", n)),
                    key=lambda n: (n[5:11], int(re.sub(r"\D", "", n))))
    return found


def _units(pkg: Package, meta: dict) -> Iterator[tuple[str, str, align.Piece, etree._Element]]:
    for name in _stories(pkg, meta):
        root = pkg.xml(name)
        if root is None:
            continue
        n = 0
        for piece in list(story_pieces(root)):
            if not align.is_unit_text(align.piece_text(piece)):
                continue
            yield name, f"p{n}", piece, root
            n += 1


def read_units(data: bytes, target: Target, meta: dict) -> list[tuple[str, str, str]]:
    """(partie, clé, texte) de chaque unité non vide, dans l'ordre et avec les clés de protect() / every non-empty
    unit, in protect()'s order and keys."""
    pkg = open_package(data)
    return [(name, key, align.piece_text(piece)) for name, key, piece, _root in _units(pkg, meta)]


def render_unit(text: str, unit: Unit) -> str:
    """Texte de l'unité tel que protected_md le montre : identité / the unit's text as protected_md shows it."""
    return text


def rewrite(data: bytes, target: Target, meta: dict, edits: dict[str, Edit]) -> bytes:
    """Écrit les modifications (unit_id → Edit) en gardant la mise en forme de chaque morceau / writes the edits,
    keeping each slot's formatting."""
    pkg = open_package(data)
    changed: dict[str, etree._Element] = {}
    for name, key, piece, root in _units(pkg, meta):
        edit = edits.get(unit_id(name, key))
        if edit is None:
            continue
        if align.piece_text(piece) != edit.base:
            raise SamefmtError("file_unchecked_text")
        align.rewrite_piece(piece, list(edit.repl))
        whole = any(s <= 0 and e >= len(edit.base) and tag for s, e, tag in edit.repl)
        if whole and any(isinstance(slot, _FieldSlot) for slot, _c in piece) \
                and any(slot is not None and not isinstance(slot, _FieldSlot) for slot, _c in piece):
            # Unité entière devenue une balise : ses numéros de page partent, au lieu de rester vivants et collés à
            # la balise / a whole unit turned into a tag: its page fields go instead of staying live next to it.
            for slot, _c in piece:
                if isinstance(slot, _FieldSlot):
                    _remove_field(slot.el)
        changed[name] = root
    entries: list[tuple[str, bytes, bool]] = []
    for name in pkg.names:
        if name.endswith("/"):
            continue
        blob = to_xml(changed[name]) if name in changed else pkg.read(name)
        if blob is None:
            raise SamefmtError("file_structure")
        entries.append((name, blob, False))
    return write_zip(entries)


def rename_for_excerpts(data: bytes, target: Target, meta: dict, excerpts: list[str], final_md: str) -> bytes:
    """Version finale : un style dont le nom ou l'alias montre un extrait décidé que final_md ne montre plus
    (« Adresse de l'expéditeur » quand « adresse » est masqué) est renommé comme à l'import, chaque renvoi avec lui ;
    sinon le fichier serait refusé sans qu'aucun texte ne montre l'extrait / final version: a style whose name shows a
    decided excerpt is renamed as at import, with every reference; otherwise the file would be refused although no
    text shows the excerpt."""
    if not excerpts:
        return data
    pkg = open_package(data)
    names = [n for n in ("word/styles.xml", "word/stylesWithEffects.xml") if pkg.has(n)]
    if not names:
        return data
    others = [n for n in [*_stories(pkg, meta), "word/numbering.xml", "word/settings.xml"] if pkg.has(n)]
    roots = {n: pkg.xml(n) for n in [*names, *others]}
    if any(root is None for root in roots.values()):
        raise SamefmtError("file_structure")
    lang = meta.get("lang") if isinstance(meta, dict) else None
    renamed = _rename_styles([roots[n] for n in names], [roots[n] for n in others],
                             lambda texts: bool(sweep.strict(excerpts, final_md, texts)), lang or "fr")
    if not renamed:
        return data
    entries: list[tuple[str, bytes, bool]] = []
    for name in pkg.names:
        if name.endswith("/"):
            continue
        blob = to_xml(roots[name]) if name in roots else pkg.read(name)
        if blob is None:
            raise SamefmtError("file_structure")
        entries.append((name, blob, False))
    return write_zip(entries)


def free_texts(data: bytes, target: Target) -> list[str]:
    """Textes hors unités de chaque partie gardée : chaque nœud de texte hors unité et chaque valeur d'attribut, sauf
    les mots que la norme écrit elle-même (swept_attribute) / non-unit texts of every kept part: every text node
    outside the units and every attribute value except the standard's own words."""
    return ooxml_texts(data, story_pieces, _STORY_TAGS, None)


# Aiguillage du paquet que Gardien écrit lui-même (types de contenu, relations, déclarations canoniques, URI de
# graphique) : jamais un texte du document. À la version finale, il n'est pas balayé contre les extraits décidés
# (« document » d'un extrait n'est pas « /word/document.xml ») ; une valeur hors de ces tables l'est toujours.
# Package plumbing Gardien writes itself: never document text. At the final version it is not swept against the
# decided excerpts; a value off these tables always is.
_PLUMB_NAMES = re.compile(r"/?(?:\.\./)?(?:word/)?(?:(?:theme/)?theme1|document|styles|stylesWithEffects|numbering|"
                          r"settings|fontTable|footnotes|endnotes|header\d{1,4}|footer\d{1,4})\.xml")
_PLUMB_TYPES = frozenset({c for _n, _r, c, _t in _KEPT.values()} | set(_STORY_CT.values())
                         | {OUT_MAIN_TYPE, RELS_CT, "application/xml"})
_PLUMB_RELS = frozenset({r for _n, r, _c, _t in _KEPT.values()}
                        | {_OFFICE_REL + s for s in ("officeDocument", "header", "footer")})


class Plumbing:
    """Tables de l'aiguillage d'une famille OOXML / plumbing tables of an OOXML family."""

    __slots__ = ("names", "ns", "rels", "types", "uris")

    def __init__(self, names: re.Pattern[str], types: frozenset[str], rels: frozenset[str], ns: dict[str, str],
                 uris: frozenset[str]) -> None:
        self.names, self.types, self.rels, self.uris = names, types, rels, uris
        self.ns = set(ns.items()) | {("", CT_NS), ("", PR_NS)}

    def value(self, tag: str, key: str, value: str) -> bool:
        if tag == f"{{{CT_NS}}}Default":
            return (key == "Extension" and value in ("rels", "xml")) or (key == "ContentType" and value in self.types)
        if tag == f"{{{CT_NS}}}Override":
            return ((key == "PartName" and self.names.fullmatch(value) is not None)
                    or (key == "ContentType" and value in self.types))
        if tag == f"{{{PR_NS}}}Relationship":
            return ((key == "Id" and re.fullmatch(r"rId\d{1,5}", value) is not None)
                    or (key == "Type" and value in self.rels)
                    or (key == "Target" and self.names.fullmatch(value) is not None))
        if key == MC + "Ignorable":
            return set(value.split()) <= {p for p, _u in self.ns}
        return local_name(tag) == "graphicData" and key == "uri" and value in self.uris


_GRAPHIC_URIS = frozenset({*_DRAWING_KIND, _WPS_URI, _WPG_URI, _WPC_URI})
WORD_PLUMBING = Plumbing(_PLUMB_NAMES, _PLUMB_TYPES, _PLUMB_RELS, CANON_NS, _GRAPHIC_URIS)


def final_texts(data: bytes, target: Target) -> list[str]:
    """free_texts sans l'aiguillage canonique du paquet (balayage des extraits de la version finale) / free_texts
    without the canonical package plumbing (sweep of the final version's excerpts)."""
    return ooxml_texts(data, story_pieces, _STORY_TAGS, WORD_PLUMBING)


def ooxml_texts(data: bytes, pieces: Callable[[etree._Element], Iterator[align.Piece]], stories: frozenset[str],
                plumbing: Plumbing | None, story_filter: Callable[[etree._Element, align.Piece], bool] | None = None
                ) -> list[str]:
    """Textes hors unités d'un paquet OOXML (Word, PowerPoint) : nœuds de texte hors des unités des textes
    `stories`, valeurs d'attribut balayables (swept_attribute), déclarations d'espaces de noms ; sans l'aiguillage
    canonique quand `plumbing` est donné / non-unit texts of an OOXML package; without the canonical plumbing when
    `plumbing` is given."""
    pkg = open_package(data)
    unit_slots: set[etree._Element] = set()  # les éléments eux-mêmes, jamais id() / the elements, never id()
    roots: list[etree._Element] = []
    for name in pkg.names:
        if not name.endswith((".xml", ".rels")):
            continue
        blob = pkg.read(name)
        if blob is None:
            continue
        root = parse_xml(blob)
        roots.append(root)
        if root.tag in stories:
            for piece in pieces(root):
                if align.is_unit_text(align.piece_text(piece)) and (story_filter is None or story_filter(root, piece)):
                    unit_slots.update(el for slot, _c in piece if (el := _slot_element(slot)) is not None)
    out: list[str] = []
    for root in roots:
        # Déclarations d'espaces de noms : préfixe et URI balayés aussi (un retardataire refuse le fichier) / namespace
        # declarations: prefix and URI swept too (a straggler refuses the file).
        for _e, (prefix, uri) in etree.iterwalk(root, events=("start-ns",)):
            if plumbing is None or (prefix or "", uri) not in plumbing.ns:
                out.extend(x for x in (prefix, uri) if x)
        for el in root.iter():
            if not isinstance(el.tag, str):
                continue
            if el.text and el.text.strip() and el not in unit_slots:
                out.append(el.text)
            if el.tail and el.tail.strip():
                out.append(el.tail)
            out.extend(v for k, v in el.attrib.items() if swept_attribute(el.tag, k, v)
                       and (plumbing is None or not plumbing.value(el.tag, k, v)))
    return out


def check_structure(data: bytes, target: Target) -> None:
    """Contrôles du §2.7 ; lève SamefmtError("file_structure") / structure checks."""
    try:
        _check(open_package(data))
    except SamefmtError as exc:
        if exc.code == "file_structure":
            raise
        raise SamefmtError("file_structure") from None


def check_opc(pkg: Package, main_type: str) -> list[str]:
    """Contrôles OPC communs (Word, PowerPoint) : chaque partie a un type de contenu, chaque Override une partie,
    chaque cible de relation existe et n'est pas externe, aucune partie orpheline, chaque référence r:* d'une partie
    a sa relation, le type de la partie principale est `main_type`. Rend les noms des parties. Lève
    SamefmtError("file_structure"). Common OPC checks; returns the part names."""
    names = [n for n in pkg.names if not n.endswith("/")]
    if "[Content_Types].xml" not in names:
        raise SamefmtError("file_structure")
    ctype = pkg.content_type()
    for n in names:
        if n != "[Content_Types].xml" and not ctype(n):
            raise SamefmtError("file_structure")
    ct_root = pkg.xml("[Content_Types].xml")
    for el in ct_root.iter("{http://schemas.openxmlformats.org/package/2006/content-types}Override"):
        if not pkg.has((el.get("PartName") or "").lstrip("/")):
            raise SamefmtError("file_structure")
    reachable = {"[Content_Types].xml"}
    todo = [""]
    seen_parts: set[str] = set()
    while todo:
        part = todo.pop()
        if part in seen_parts:
            continue
        seen_parts.add(part)
        rname = rels_name(part)
        if not pkg.has(rname):
            rels: list[dict] = []
        else:
            reachable.add(rname)
            rels = read_rels(pkg, part)
        ids = set()
        for rel in rels:
            if rel["external"] or not pkg.has(rel["target"]):
                raise SamefmtError("file_structure")
            ids.add(rel["id"])
            reachable.add(rel["target"])
            todo.append(rel["target"])
        if part and part.endswith(".xml"):
            root = pkg.xml(part)
            for el in root.iter():
                if isinstance(el.tag, str):
                    for k, v in el.attrib.items():
                        if k.startswith(R) and v not in ids:
                            raise SamefmtError("file_structure")
    if set(names) - reachable:
        raise SamefmtError("file_structure")
    main = next((r for r in read_rels(pkg, "") if r["short"] == "officeDocument"), None)
    if main is None or ctype(main["target"]) != main_type:
        raise SamefmtError("file_structure")
    return names


def _check(pkg: Package) -> None:
    names = check_opc(pkg, OUT_MAIN_TYPE)
    doc_pr: set[str] = set()
    defined = style_ids([root for n in ("word/styles.xml", "word/stylesWithEffects.xml")
                         if pkg.has(n) and (root := pkg.xml(n)) is not None])
    for n in names:
        if not (n.startswith("word/") and n.endswith(".xml")):
            continue
        root = pkg.xml(n)
        if root is None or keep_list_problem(root):  # élément, attribut ou texte hors liste / off the keep-list
            raise SamefmtError("file_structure")
        if any(el.get(W + "val") not in defined for el in root.iter(*_STYLE_REFS)):
            raise SamefmtError("file_structure")  # renvoi vers un style absent / reference to no style
        if any(_sym_unread(sym, root.tag) for sym in root.iter(W + "sym")):
            raise SamefmtError("file_structure")  # symbole que le convertisseur ne lit pas / symbol never read
        if root.tag == W + "settings" and any(el.tag not in _SETTINGS_KEEP and el.tag not in _SETTINGS_ADDED
                                              for el in root):
            raise SamefmtError("file_structure")
        for el in root.iter(WP + "docPr"):
            value = el.get("id") or ""
            if value in doc_pr:
                raise SamefmtError("file_structure")
            doc_pr.add(value)
        for tc in root.iter(W + "tc"):
            last = None
            for child in reversed(tc):
                if isinstance(child.tag, str) and child.tag != W + "tcPr":
                    last = child
                    break
            if last is None or last.tag != W + "p":
                raise SamefmtError("file_structure")
        for tbl in root.iter(W + "tbl"):
            if tbl.find(W + "tr") is None:
                raise SamefmtError("file_structure")
        if root.tag in (W + "document", W + "footnotes", W + "endnotes"):  # numéro de page simple non lu / unread
            for t in root.iter(W + "t"):
                if _in_live_field(t) and (t.text or "").strip() and not PAGE_SHAPE.fullmatch(t.text.strip()):
                    raise SamefmtError("file_structure")
        if any(el.get("name") not in (None, "Office") for el in root.iter(*THEME_NAMED)):
            raise SamefmtError("file_structure")  # nom de thème non neutre / theme name not neutral
        for lvl in root.iter(W + "lvl"):
            text, fmt = lvl.find(W + "lvlText"), lvl.find(W + "numFmt")
            value = text.get(W + "val", "") if text is not None else ""
            if text is not None and value != BULLET and not lvl_text_ok(
                    value, fmt is not None and fmt.get(W + "val") == "bullet"):
                raise SamefmtError("file_structure")  # texte de niveau hors liste / level text off the list


__all__ = ["BULLET", "CANON_NS", "KEPT_NS", "MAIN_TYPES", "NEUTRAL_FONT", "OUT_MAIN_TYPE", "PAGE_SHAPE",
           "TEXT_ELEMENTS", "VML_ELEMENTS", "XML_NS", "attr_kept", "canonical_field", "canonical_xml", "check_opc",
           "check_structure", "clean_theme_names", "fix_typed_values", "font_key", "free_texts", "keep_list",
           "lvl_text_ok", "ns_of", "ns_problem", "protect", "read_units", "render_unit", "replace_fonts", "rewrite",
           "story_pieces", "swept_attribute", "symbol_char", "typed_value_problem"]
