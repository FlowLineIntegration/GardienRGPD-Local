"""Famille « sheet », classeur xlsx : refait d'après une liste blanche, jamais nettoyé en place / family "sheet",
xlsx workbook: rebuilt from a keep-list, never scrubbed in place (contract §2.7 XLSX, D3).

Seules ces parties sont écrites : [Content_Types].xml et _rels/.rels régénérés, le classeur (workbookPr date1904,
géométrie des fenêtres, feuilles refaites), ses relations, les styles neutralisés (noms de styles renommés, textes
littéraux des formats de nombre retirés), le thème sans noms, un sharedStrings neuf, les feuilles émises par le moteur
et leurs tableaux refaits (« TableauN », noms de colonnes = en-têtes masqués). Chaque partie suit sa liste blanche
d'éléments et d'attributs (`keep`) : tout le reste (commentaires, dessins, images, graphiques, tableaux croisés,
liens, validations, mise en forme conditionnelle, noms définis, macros, propriétés, en-têtes et pieds de page,
feuilles masquées, extensions…) n'est jamais copié, et `check_structure` refuse tout écart. Les cellules changées
deviennent du texte (style gardé), les formules leur valeur en cache ; le fichier écrit est relu par le lecteur du
moteur, 0 écart permis. Toujours un .xlsx (un .xlsm perd ses macros).
Only these parts are written; each follows its element and attribute keep-list, everything else is never copied and
`check_structure` refuses any deviation. Changed cells become text (style kept), formulas their cached value; the
written file is read back by the engine's reader, zero mismatch allowed. Always an .xlsx.

S'exécute dans le processus isolé seulement / runs in the isolated process only.
"""

from __future__ import annotations

import datetime as dt
import re
from collections import Counter
from typing import Any

from lxml import etree

from .. import sweep
from ..errors import SamefmtError
from ..package import (
    CT_NS,
    PR_NS,
    Package,
    content_types_xml,
    local_name,
    open_package,
    read_rels,
    rels_name,
    rels_xml,
    to_xml,
    write_zip,
)
from ..types import ProtectJob, Target, Written
from . import (
    SheetJob,
    build_units,
    check_text,
    edits_by_cell,
    keep,
    load_payload,
    ox_decode,
    ox_escape,
    reread,
    sheet_name,
    sheet_names,
    units_from_read,
    verify,
)
from .sheetmap import column_index, column_letter
from .sheetmap import render_unit as _render_unit

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
XML_NS = "http://www.w3.org/XML/1998/namespace"
RT = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
M = f"{{{NS}}}"
R_ID = f"{{{R_NS}}}id"
SPACE = f"{{{XML_NS}}}space"
_V, _IS, _F = M + "v", M + "is", M + "f"

MAIN_CT = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"
SOURCE_CTS = frozenset({
    MAIN_CT, "application/vnd.ms-excel.sheet.macroEnabled.main+xml",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.template.main+xml",
    "application/vnd.ms-excel.template.macroEnabled.main+xml"})
SHEET_CT = "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"
STYLES_CT = "application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"
SST_CT = "application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"
THEME_CT = "application/vnd.openxmlformats-officedocument.theme+xml"
TABLE_CT = "application/vnd.openxmlformats-officedocument.spreadsheetml.table+xml"

WORKBOOK = "xl/workbook.xml"
STYLES = "xl/styles.xml"
THEME = "xl/theme/theme1.xml"
SST = "xl/sharedStrings.xml"

# Enfants d'une feuille gardés (ordre du schéma) ; le reste est retiré / worksheet children kept (schema order).
_SHEET_KEEP = ("sheetPr", "dimension", "sheetViews", "sheetFormatPr", "cols", "sheetData", "autoFilter",
               "mergeCells", "printOptions", "pageMargins", "pageSetup", "rowBreaks", "colBreaks", "ignoredErrors",
               "tableParts")
_ROW_ATTRS = ("s", "customFormat", "ht", "hidden", "customHeight", "outlineLevel", "collapsed", "thickTop",
              "thickBot")
_COL_ATTRS = ("min", "max", "width", "style", "hidden", "bestFit", "customWidth", "outlineLevel", "collapsed")
_ROW_VALUE = re.compile(r"^(?:[0-9]{1,6}(?:\.[0-9]{1,17})?|true|false)$")
_REF = re.compile(r"^([A-Z]{1,3})([1-9][0-9]{0,6})$")
_RANGE = re.compile(r"^([A-Z]{1,3})([1-9][0-9]{0,6}):([A-Z]{1,3})([1-9][0-9]{0,6})$")
_ERRORS = frozenset({"#NULL!", "#DIV/0!", "#VALUE!", "#REF!", "#NAME?", "#NUM!", "#N/A", "#GETTING_DATA",
                     "#SPILL!", "#CALC!", "#FIELD!", "#BLOCKED!", "#UNKNOWN!", "#CONNECT!", "#BUSY!"})
_NUMERIC = re.compile(r"^[-+]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][-+]?[0-9]+)?$")
_ISO = re.compile(r"^[0-9]{1,4}-[0-9]{2}-[0-9]{2}(?:[T ][0-9:.]*(?:Z|[+-][0-9:]+)?)?$"
                  r"|^[0-9]{2}:[0-9]{2}(?::[0-9.]+)?$")
_UNIT_OK = re.compile(r"^[\s\-/.,:;%()€$£¥+]*(?:[^\W\d_]{1,3})?[\s\-/.,:;%()€$£¥+]*$")
_MAX_FORMAT_LETTERS = 4  # lettres littérales permises dans une section de format / literal letters per section
_BUILTIN_STYLE = re.compile(r"^(?:Table|Pivot)Style(?:Light|Medium|Dark)[0-9]{1,2}$")
_SHAPE = re.compile(rb"<(?:[A-Za-z_][\w.\-]{0,31}:)?sp[\s>/]")
_NUMBER = re.compile(r"^[0-9.,+\- ]+$")

# --- Listes blanches / keep-lists ------------------------------------------------------------------------------------

_PREFIXES = {"r": R_NS, "a": A_NS, "ct": CT_NS, "pr": PR_NS}
_COLOR = "rgb theme tint indexed auto"
_RUN_PROPS = {"b": "val", "i": "val", "strike": "val", "condense": "val", "extend": "val", "outline": "val",
              "shadow": "val", "u": "val", "vertAlign": "val", "sz": "val", "color": _COLOR, "name": "val",
              "rFont": "val", "family": "val", "charset": "val", "scheme": "val"}
NEUTRAL_FONT = "Calibri"  # police neutre d'une police dont le nom montre une valeur masquée / neutral font
# Mots énumérés de SpreadsheetML et du DrawingML du thème (norme ECMA-376) ; une valeur d'attribut énuméré ou
# numérique faite d'autre chose (texte libre) fait partir l'attribut. Enumerated words of SpreadsheetML and of the
# theme's DrawingML; an enumerated or numeric attribute value made of anything else (free text) removes the attribute.
_XLSX_WORDS = keep.words(
    "true false general left center right fill justify centerContinuous distributed top bottom none solid mediumGray "
    "darkGray lightGray darkHorizontal darkVertical darkDown darkUp darkGrid darkTrellis lightHorizontal "
    "lightVertical lightDown lightUp lightGrid lightTrellis gray125 gray0625 thin medium dashed dotted thick double "
    "hair mediumDashed dashDot mediumDashDot dashDotDot mediumDashDotDot slantDashDot single singleAccounting "
    "doubleAccounting superscript subscript baseline major minor linear path normal pageBreakPreview pageLayout "
    "bottomRight topRight bottomLeft topLeft split frozen frozenSplit default portrait landscape downThenOver "
    "overThenDown asDisplayed atEnd displayed blank dash NA s n b e str inlineStr d wholeTable headerRow totalRow "
    "firstColumn lastColumn firstRowStripe secondRowStripe firstColumnStripe secondColumnStripe firstHeaderCell "
    "lastHeaderCell firstTotalCell lastTotalCell firstSubtotalColumn secondSubtotalColumn thirdSubtotalColumn "
    "firstSubtotalRow secondSubtotalRow thirdSubtotalRow blankRow firstColumnSubheading secondColumnSubheading "
    "thirdColumnSubheading firstRowSubheading secondRowSubheading thirdRowSubheading pageFieldLabels "
    "pageFieldValues preserve dot lgDash lgDashDot lgDashDotDot sysDash sysDot sysDashDot sysDashDotDot rnd sq flat "
    "sng dbl thickThin thinThick tri ctr in circle rect shape x y xy t l r tl tr bl br sm med lg triangle stealth "
    "diamond oval arrow windowText window phClr bg1 bg2 tx1 tx2 dk1 dk2 lt1 lt2 accent1 accent2 accent3 accent4 "
    "accent5 accent6 hlink folHlink orthographicFront perspectiveFront threePt balanced soft harsh flood contrasting "
    "morning sunrise sunset chilly freezing twoPt glow brightRoom legacyFlat1 matte warmMatte plastic metal dkEdge "
    "softEdge powder translucentPowder clear softmetal relaxedInset angle coolSlant cross hardEdge riblet slope "
    "artDeco convex divot softRound pct5 pct10 pct20 pct25 pct30 pct40 pct50 pct60 pct70 pct75 pct80 pct90 horz "
    "vert ltHorz ltVert dkHorz dkVert narHorz narVert dashHorz dashVert smGrid lgGrid "
    "Arab Armn Beng Bopo Bugi Cans Cher Copt Cyrl Deva Ethi Geor Grek Gujr Guru Hang Hani Hans Hant Hebr Hira Java "
    "Jpan Kana Khmr Knda Kore Laoo Latn Lisu Mlym Mong Mymr Nkoo Olck Orya Osma Phag Sinh Sora Syrc Syre Syrj Syrn "
    "Tale Talu Taml Telu Tfng Thaa Thai Tibt Uigh Viet Yiii")
# Valeur exigée par la norme quand celle du fichier n'a pas la forme attendue / required value when the file's one is
# off shape.
_A = f"{{{A_NS}}}"
_DEFAULTS = {(_A + "camera", "prst"): "orthographicFront", (_A + "lightRig", "rig"): "threePt",
             (_A + "lightRig", "dir"): "t", (_A + "prstDash", "val"): "solid", (_A + "srgbClr", "val"): "000000",
             (_A + "sysClr", "val"): "windowText", (_A + "schemeClr", "val"): "phClr",
             (_A + "pattFill", "prst"): "pct5", (_A + "prstClr", "val"): "black"}


_COLOUR_KEYS = frozenset({"rgb", "lastClr"})
_COLOUR_VALS = frozenset({"srgbClr"})


def value_ok(tag: str, key: str, value: str) -> bool:
    """Valeur d'un attribut énuméré ou numérique (`_NOT_FREE`) avec la forme de son type ; les autres (noms de police,
    formats, noms) sont balayés et toujours gardés ici. Une couleur faite de chiffres n'est permise que dans un
    attribut de couleur / an enumerated or numeric attribute's value has its type's shape; the others (font names,
    formats, names) are swept and always kept here. An all-digit colour is allowed only in a colour attribute."""
    attr = local_name(key)
    if attr not in _NOT_FREE or (attr == "val" and local_name(tag) in _FREE_VAL):
        return True
    if key == f"{{{R_NS}}}id":  # renvoi de relation, refait par ce module / relationship id, rebuilt here
        return re.fullmatch(r"rId[A-Za-z0-9]{1,12}", value) is not None
    if attr == "panose":
        return re.fullmatch(r"[0-9A-Fa-f]{1,40}", value) is not None
    colour = attr in _COLOUR_KEYS or (attr == "val" and local_name(tag) in _COLOUR_VALS)
    return keep.structured(value, _XLSX_WORDS, colour=colour)


# Attributs exigés par la norme (SpreadsheetML) et leur valeur par défaut quand il en existe une ; un élément privé
# d'un attribut exigé sans défaut part (Excel refuse le fichier sinon). Required attributes and their default when
# one exists; an element missing a required attribute without default goes (Excel refuses the file otherwise).
_REQUIRED_STYLES = {"sz": "val", "vertAlign": "val", "name": "val", "rFont": "val", "family": "val",
                    "charset": "val", "scheme": "val", "stop": "position", "cellStyle": "xfId",
                    "tableStyle": "name", "tableStyleElement": "type"}
_REQUIRED_SHEET = {**{k: v for k, v in _REQUIRED_STYLES.items() if k in _RUN_PROPS}, "dimension": "ref",
                   "sheetView": "workbookViewId", "sheetFormatPr": "defaultRowHeight", "col": "min max",
                   "mergeCell": "ref", "ignoredError": "sqref", "tablePart": "r:id",
                   "pageMargins": "left right top bottom header footer"}
_DEFAULTS_STYLES = {(M + "cellStyle", "xfId"): "0", (M + "stop", "position"): "0"}
_DEFAULTS_SHEET = {(M + "sheetView", "workbookViewId"): "0", (M + "sheetFormatPr", "defaultRowHeight"): "15",
                   (M + "pageMargins", "left"): "0.7", (M + "pageMargins", "right"): "0.7",
                   (M + "pageMargins", "top"): "0.75", (M + "pageMargins", "bottom"): "0.75",
                   (M + "pageMargins", "header"): "0.3", (M + "pageMargins", "footer"): "0.3"}
_NONEMPTY_SHEET = ("cols", "mergeCells", "ignoredErrors", "tableParts")


_RUN_PARENTS = {name: "rPr" for name in _RUN_PROPS}
STYLES_SCHEMA = keep.schema(_PREFIXES, {
    "styleSheet": "", "numFmts": "count", "numFmt": "numFmtId formatCode", "fonts": "count", "font": "",
    **_RUN_PROPS, "fills": "count", "fill": "", "patternFill": "patternType", "fgColor": _COLOR, "bgColor": _COLOR,
    "gradientFill": "type degree left right top bottom", "stop": "position", "borders": "count",
    "border": "diagonalUp diagonalDown outline", "left": "style", "right": "style", "top": "style",
    "bottom": "style", "diagonal": "style", "vertical": "style", "horizontal": "style", "start": "style",
    "end": "style", "cellStyleXfs": "count", "cellXfs": "count",
    "xf": "numFmtId fontId fillId borderId xfId quotePrefix pivotButton applyNumberFormat applyFont applyFill "
          "applyBorder applyAlignment applyProtection",
    "alignment": "horizontal vertical textRotation wrapText indent relativeIndent justifyLastLine shrinkToFit "
                 "readingOrder",
    "protection": "locked hidden", "cellStyles": "count", "cellStyle": "name xfId builtinId iLevel hidden "
                                                                      "customBuiltin",
    "dxfs": "count", "dxf": "", "tableStyles": "count defaultTableStyle defaultPivotStyle",
    "tableStyle": "name pivot table count", "tableStyleElement": "type size dxfId", "colors": "",
    "indexedColors": "", "rgbColor": "rgb", "mruColors": "",
}, element_ns=NS, namespaces=(NS,), values=value_ok, defaults=_DEFAULTS_STYLES, required=_REQUIRED_STYLES)
SHEET_SCHEMA = keep.schema(_PREFIXES, {
    "worksheet": "",
    "sheetPr": "syncHorizontal syncVertical syncRef transitionEvaluation transitionEntry published "
               "enableFormatConditionsCalculation",
    "tabColor": _COLOR, "outlinePr": "applyStyles summaryBelow summaryRight showOutlineSymbols",
    "pageSetUpPr": "autoPageBreaks fitToPage", "dimension": "ref", "sheetViews": "",
    "sheetView": "windowProtection showFormulas showGridLines showRowColHeaders showZeros rightToLeft showRuler "
                 "showOutlineSymbols defaultGridColor showWhiteSpace view topLeftCell colorId zoomScale "
                 "zoomScaleNormal zoomScaleSheetLayoutView zoomScalePageLayoutView workbookViewId",
    "pane": "xSplit ySplit topLeftCell activePane state", "selection": "pane activeCell activeCellId sqref",
    "sheetFormatPr": "baseColWidth defaultColWidth defaultRowHeight customHeight zeroHeight thickTop thickBottom "
                     "outlineLevelRow outlineLevelCol",
    "cols": "", "col": " ".join(_COL_ATTRS), "sheetData": "", "row": "r " + " ".join(_ROW_ATTRS), "c": "r s t",
    "v": "", "is": "", "t": "xml:space", "r": "", "rPr": "", **_RUN_PROPS, "autoFilter": "ref",
    "mergeCells": "count", "mergeCell": "ref",
    "printOptions": "horizontalCentered verticalCentered headings gridLines gridLinesSet",
    "pageMargins": "left right top bottom header footer",
    "pageSetup": "paperSize paperHeight paperWidth scale firstPageNumber fitToWidth fitToHeight pageOrder "
                 "orientation usePrinterDefaults blackAndWhite draft cellComments useFirstPageNumber errors "
                 "horizontalDpi verticalDpi copies",
    "rowBreaks": "count manualBreakCount", "colBreaks": "count manualBreakCount", "brk": "id min max man pt",
    "ignoredErrors": "",
    "ignoredError": "sqref evalError twoDigitTextYear numberStoredAsText formula formulaRange unlockedFormula "
                    "emptyCellReference listDataValidation calculatedColumn",
    "tableParts": "count", "tablePart": "r:id",
}, element_ns=NS, texts=("v", "t"), namespaces=(NS, R_NS), values=value_ok,
    # Texte seulement dans les cellules : t, r, is et v hors de leurs parents (dans les vues, les marges…) partent /
    # text only inside cells: t, r, is and v off their parents (in views, margins…) go.
    parents={"row": "sheetData", "c": "row", "v": "c", "is": "c", "t": "is r", "r": "is", "rPr": "r",
             **_RUN_PARENTS}, defaults=_DEFAULTS_SHEET, required=_REQUIRED_SHEET, nonempty=_NONEMPTY_SHEET)
SST_SCHEMA = keep.schema(_PREFIXES, {"sst": "count uniqueCount", "si": "", "t": "xml:space", "r": "", "rPr": "",
                                     **_RUN_PROPS}, element_ns=NS, texts=("t",), namespaces=(NS,), values=value_ok,
                         parents={"si": "sst", "t": "si r", "r": "si", "rPr": "r", **_RUN_PARENTS},
                         required={k: v for k, v in _REQUIRED_STYLES.items() if k in _RUN_PROPS})
WORKBOOK_SCHEMA = keep.schema(_PREFIXES, {
    "workbook": "", "workbookPr": "date1904", "bookViews": "",
    "workbookView": "xWindow yWindow windowWidth windowHeight tabRatio", "sheets": "",
    "sheet": "name sheetId r:id"}, element_ns=NS, namespaces=(NS, R_NS))
TABLE_SCHEMA = keep.schema(_PREFIXES, {
    "table": "id name displayName ref headerRowCount totalsRowCount", "autoFilter": "ref",
    "tableColumns": "count", "tableColumn": "id name",
    "tableStyleInfo": "name showFirstColumn showLastColumn showRowStripes showColumnStripes"},
    element_ns=NS, namespaces=(NS,))
_CLR_MOD = keep.words("tint shade comp inv gray alpha alphaOff alphaMod hue hueOff hueMod sat satOff satMod lum "
                      "lumOff lumMod red redOff redMod green greenOff greenMod blue blueOff blueMod gamma invGamma")
THEME_SCHEMA = keep.schema(_PREFIXES, {
    "theme": "name", "themeElements": "", "clrScheme": "name",
    **dict.fromkeys(keep.words("dk1 lt1 dk2 lt2 accent1 accent2 accent3 accent4 accent5 accent6 hlink folHlink"), ""),
    "srgbClr": "val", "sysClr": "val lastClr", "schemeClr": "val", "prstClr": "val", "scrgbClr": "r g b",
    "hslClr": "hue sat lum", **dict.fromkeys(_CLR_MOD, "val"),
    "fontScheme": "name", "majorFont": "", "minorFont": "", "latin": "typeface panose pitchFamily charset",
    "ea": "typeface panose pitchFamily charset", "cs": "typeface panose pitchFamily charset",
    "font": "script typeface", "fmtScheme": "name", "fillStyleLst": "", "lnStyleLst": "", "effectStyleLst": "",
    "bgFillStyleLst": "", "noFill": "", "solidFill": "", "gradFill": "flip rotWithShape", "gsLst": "", "gs": "pos",
    "lin": "ang scaled", "path": "path", "fillToRect": "l t r b", "tileRect": "l t r b", "pattFill": "prst",
    "fgClr": "", "bgClr": "", "grpFill": "", "ln": "w cap cmpd algn", "prstDash": "val", "custDash": "",
    "ds": "d sp", "round": "", "bevel": "", "miter": "lim", "headEnd": "type w len", "tailEnd": "type w len",
    "effectStyle": "", "effectLst": "",
    "outerShdw": "blurRad dist dir sx sy kx ky algn rotWithShape", "innerShdw": "blurRad dist dir",
    "prstShdw": "prst dist dir", "glow": "rad",
    "reflection": "blurRad stA stPos endA endPos dist dir fadeDir sx sy kx ky algn rotWithShape",
    "softEdge": "rad", "blur": "rad grow", "scene3d": "", "camera": "prst fov zoom", "rot": "lat lon rev",
    "lightRig": "rig dir", "backdrop": "", "anchor": "x y z", "norm": "dx dy dz", "up": "dx dy dz",
    "sp3d": "z extrusionH contourW prstMaterial", "bevelT": "w h prst", "bevelB": "w h prst",
    "extrusionClr": "", "contourClr": "",
}, element_ns=A_NS, namespaces=(A_NS,), values=value_ok, defaults=_DEFAULTS)
CT_SCHEMA = keep.schema(_PREFIXES, {"Types": "", "Default": "Extension ContentType",
                                    "Override": "PartName ContentType"}, element_ns=CT_NS, namespaces=(CT_NS,))
RELS_SCHEMA = keep.schema(_PREFIXES, {"Relationships": "", "Relationship": "Id Type Target TargetMode"},
                          element_ns=PR_NS, namespaces=(PR_NS,))
_PART_SCHEMAS = ((re.compile(r"^\[Content_Types\]\.xml$"), CT_SCHEMA), (re.compile(r"(^|/)_rels/[^/]*\.rels$"),
                                                                      RELS_SCHEMA),
                 (re.compile(r"^xl/workbook\.xml$"), WORKBOOK_SCHEMA), (re.compile(r"^xl/styles\.xml$"),
                                                                       STYLES_SCHEMA),
                 (re.compile(r"^xl/theme/theme1\.xml$"), THEME_SCHEMA), (re.compile(r"^xl/sharedStrings\.xml$"),
                                                                        SST_SCHEMA),
                 (re.compile(r"^xl/worksheets/sheet[1-9][0-9]*\.xml$"), SHEET_SCHEMA),
                 (re.compile(r"^xl/tables/table[1-9][0-9]*\.xml$"), TABLE_SCHEMA))

# Attributs énumérés, numériques ou identifiants : jamais rendus comme texte libre (liste mesurée) ; toute autre
# valeur d'attribut l'est, pour que le balayage relatif la voie / enumerated, numeric or id-like attributes, never
# returned as free text (measured list); every other attribute value is, so that the relative sweep sees it.
_NOT_FREE = keep.words(
    "count uniqueCount numFmtId fontId fillId borderId xfId dxfId builtinId iLevel id sheetId Id r s t ref sqref "
    "spans activeCell activeCellId topLeftCell workbookViewId colorId min max width ht style outlineLevel "
    "outlineLevelRow outlineLevelCol baseColWidth defaultColWidth defaultRowHeight xSplit ySplit xWindow yWindow "
    "windowWidth windowHeight tabRatio zoomScale zoomScaleNormal zoomScaleSheetLayoutView zoomScalePageLayoutView "
    "left right top bottom header footer paperSize paperHeight paperWidth scale firstPageNumber fitToWidth "
    "fitToHeight horizontalDpi verticalDpi copies pt man size degree position textRotation indent relativeIndent "
    "readingOrder hidden bestFit customWidth customHeight customFormat collapsed thickTop thickBot thickBottom "
    "zeroHeight date1904 patternType type state activePane pane view orientation pageOrder cellComments errors "
    "horizontal vertical wrapText shrinkToFit justifyLastLine locked applyNumberFormat applyFont applyFill "
    "applyBorder applyAlignment applyProtection quotePrefix pivotButton diagonalUp diagonalDown outline "
    "headerRowCount totalsRowCount showFirstColumn showLastColumn showRowStripes showColumnStripes pivot table "
    "customBuiltin rgb theme tint indexed auto lastClr Type Target TargetMode ContentType PartName Extension val "
    "pos ang scaled rotWithShape w h cap cmpd algn lim blurRad dist dir sx sy kx ky prst rig lat lon rev path "
    "panose pitchFamily charset script rad stA stPos endA endPos fadeDir fov zoom z extrusionH contourW "
    "prstMaterial flip g b hue sat lum l len d sp grow x y dx dy dz windowProtection showFormulas showGridLines "
    "showRowColHeaders showZeros rightToLeft showRuler showOutlineSymbols defaultGridColor showWhiteSpace "
    "usePrinterDefaults blackAndWhite draft useFirstPageNumber horizontalCentered verticalCentered headings "
    "gridLines gridLinesSet syncHorizontal syncVertical syncRef transitionEvaluation transitionEntry published "
    "enableFormatConditionsCalculation applyStyles summaryBelow summaryRight autoPageBreaks fitToPage "
    "manualBreakCount evalError twoDigitTextYear numberStoredAsText formula formulaRange unlockedFormula "
    "emptyCellReference listDataValidation calculatedColumn space")
_FREE_VAL = frozenset({"name", "rFont"})  # « val » d'un nom de police : texte libre / a font name's val is free text


def _unread(reason: str = "file_structure") -> SamefmtError:
    return SamefmtError(reason)


def _parts(index: int) -> str:
    return f"xl/worksheets/sheet{index + 1}.xml"


def _cell_part(index: int) -> str:
    return _parts(index)


def _name_part(_index: int) -> str:
    return WORKBOOK


def _part_of(sheet: int, is_name: bool) -> str:
    return WORKBOOK if is_name else _parts(sheet)


def ref_of(row: int, col: int) -> str:
    return f"{column_letter(col)}{row + 1}"


def _new(tag: str, parent: Any = None, **attrs: str) -> Any:
    el = etree.Element(M + tag) if parent is None else etree.SubElement(parent, M + tag)
    for key, value in attrs.items():
        el.set(key, value)
    return el


def _esc(text: str) -> str:
    """Texte XML échappé comme lxml l'écrit (« \\r » en référence, que l'analyseur ne réduit pas) / XML text escaped
    as lxml writes it."""
    if "&" in text:
        text = text.replace("&", "&amp;")
    if "<" in text:
        text = text.replace("<", "&lt;")
    if ">" in text:
        text = text.replace(">", "&gt;")
    if "\r" in text:
        text = text.replace("\r", "&#13;")
    return text


def _attr(text: str) -> str:
    return _esc(text).replace('"', "&quot;").replace("\t", "&#9;").replace("\n", "&#10;")


def _plain_xml(text: str) -> str:
    """<si> d'une chaîne simple, blancs gardés tels quels pour le lecteur du moteur / plain string <si>."""
    return f'<t xml:space="preserve">{_esc(ox_escape(check_text(text)))}</t>'


def plain_si(text: str, tag: str = "si") -> Any:
    """Chaîne simple, blancs gardés tels quels pour le lecteur du moteur / plain string, whitespace preserved."""
    el = _new(tag)
    t = _new("t", el)
    t.text = ox_escape(check_text(text))
    t.set(SPACE, "preserve")
    return el


def _runs(rst: Any) -> list[tuple[str, bool]]:
    """Textes d'une chaîne riche ou simple, comme les lit calamine : t et r/t, jamais rPh / texts of a string."""
    out: list[tuple[str, bool]] = []
    for child in rst:
        if child.tag == M + "t":
            out.append((child.text or "", child.get(SPACE) == "preserve"))
        elif child.tag == M + "r":
            for t in child.findall(M + "t"):
                out.append((t.text or "", t.get(SPACE) == "preserve"))
    return out


def excel_text(rst: Any) -> str:
    """Texte qu'Excel affiche / the text Excel shows."""
    return "".join(ox_decode(text) for text, _keep in _runs(rst))


def calamine_text(rst: Any) -> str:
    """Texte que lit calamine (blancs de bord retirés sans xml:space="preserve") / the text calamine reads."""
    return "".join(ox_decode(text if keep_ws else text.strip(" \t\r\n")) for text, keep_ws in _runs(rst))


def _run_props_xml(rpr: Any, fonts: frozenset[str] = frozenset()) -> str:
    """Propriétés d'un morceau de texte riche, d'après la liste blanche, chaque valeur avec la forme de son type
    (value_ok) ; une police dont le nom montre une valeur masquée (`fonts`) devient Calibri / rich-run properties,
    from the keep-list, each value with its type's shape; a font whose name shows a masked value becomes Calibri."""
    out = []
    for prop in rpr:
        if not isinstance(prop.tag, str) or not prop.tag.startswith(M):
            continue
        name = prop.tag[len(M):]
        allowed = _RUN_PROPS.get(name)
        if allowed is None:
            continue
        attrs = []
        for k, v in prop.attrib.items():
            if k not in allowed.split() or not value_ok(prop.tag, k, v):
                continue
            if name in _FREE_VAL and v in fonts:
                v = NEUTRAL_FONT
            attrs.append(f' {k}="{_attr(v)}"')
        out.append(f"<{name}{''.join(attrs)}/>")
    return "<rPr>" + "".join(out) + "</rPr>"


def _t_xml(t: Any) -> str:
    keep_ws = t.get(SPACE) == "preserve"
    return f'<t xml:space="preserve">{_esc(t.text or "")}</t>' if keep_ws else f"<t>{_esc(t.text or '')}</t>"


def _rich_xml(rst: Any, fonts: frozenset[str] = frozenset()) -> str:
    """Contenu d'une chaîne (riche) gardée : t, r (rPr, t) ; texte phonétique et extensions retirés ; xml:space
    gardé (le lecteur du moteur rogne sans lui) / content of a kept (rich) string; phonetic runs removed, xml:space
    kept."""
    out = []
    for child in rst:
        if child.tag == M + "t":
            out.append(_t_xml(child))
        elif child.tag == M + "r":
            parts = []
            for sub in child:
                if sub.tag == M + "rPr":
                    parts.append(_run_props_xml(sub, fonts))
                elif sub.tag == M + "t":
                    parts.append(_t_xml(sub))
            out.append("<r>" + "".join(parts) + "</r>")
    return "".join(out)


def _nows(text: str) -> str:
    return "".join(text.split())


def _serial(value: Any, date1904: bool) -> float | None:
    epoch = dt.datetime(1904, 1, 1) if date1904 else dt.datetime(1899, 12, 30)
    kind = type(value)
    if kind is dt.datetime:
        return (value - epoch).total_seconds() / 86400
    if kind is dt.date:
        return float((dt.datetime(value.year, value.month, value.day) - epoch).days)
    if kind is dt.time:
        return (value.hour * 3600 + value.minute * 60 + value.second + value.microsecond / 1e6) / 86400
    if kind is dt.timedelta:
        return value.total_seconds() / 86400
    return None


def _same_cell(raw: Any, kind: str, text: str, date1904: bool) -> bool:
    """La cellule du fichier est celle que le moteur a lue (contrôle des coordonnées) / the file cell is the one the
    engine read (coordinate check)."""
    try:
        if type(raw) is str:
            return kind in ("s", "inline", "str") and (text == raw or _nows(text) == _nows(raw))
        if type(raw) is bool:
            return kind == "b" and text.strip() in ("0", "1") and (text.strip() == "1") == raw
        if type(raw) in (int, float):
            return kind == "n" and float(text) == float(raw)
        serial = _serial(raw, date1904)
        if serial is None:
            return False
        if kind == "d":
            return bool(text.strip())
        if kind != "n":
            return False
        value = float(text)
        return abs(value - serial) < (1e-6 if serial >= 61 else 1.000001)
    except (TypeError, ValueError, OverflowError):
        return False


# --- Formats de nombre / number formats ------------------------------------------------------------------------------

_FMT_TOKEN = re.compile(
    r'"(?P<q>[^"]*)"?'  # texte entre guillemets (non fermé : jusqu'à la fin) / quoted literal
    r'|\\(?P<e>.)'  # caractère échappé / escaped character
    r'|\[(?P<b>[^\]]*)\]?'  # crochets : couleur, condition, monnaie, durée / bracket
    r'|(?P<pad>_.)'  # espace de la largeur du caractère suivant, rien d'affiché / padding, nothing shown
    r'|\*(?P<fill>.)'  # caractère de remplissage, affiché / fill character, shown
    r'|(?P<g>General)|(?P<ap>AM/PM|A/P)|(?P<sci>E[+-])'
    r'|(?P<frac>/[0-9]+)'  # dénominateur d'une fraction / fraction denominator
    r'|(?P<tok>[0#?.,%@dmyhs])'
    r'|(?P<sep>;)'
    r'|(?P<lit>.)',  # tout le reste s'affiche tel quel / anything else is shown as itself
    re.S | re.IGNORECASE)
_MEANINGFUL = frozenset("0#?@dmyhsDMYHS")
_ELAPSED = re.compile(r"^(?:h+|m+|s+)$", re.IGNORECASE)
_CUR = re.compile(r"^\$([^\-]*)(-(?:[0-9A-Fa-f]{1,8}|x-sys(?:date|time|decimal)))?$")
_HIDDEN_BRACKET = re.compile(r"^(?:Black|Blue|Cyan|Green|Magenta|Red|White|Yellow|Color\s?[0-9]{1,2}"
                             r"|[<>=]{1,2}\s?-?[0-9.]+(?:[eE][-+]?[0-9]+)?|(?:DBNum|NatNum)[0-9])$", re.IGNORECASE)


def _format_items(code: str) -> list[list[list[str]]]:
    """Sections d'un format, chacune une liste d'éléments [sorte, brut, affiché] ; sortes : lit (texte affiché), cur
    (symbole monétaire affiché), hide (crochet sans affichage), tok (jeton de format) ; un crochet inconnu est retiré
    / a format's sections, each a list of [kind, raw, shown] items; an unknown bracket is removed."""
    sections: list[list[list[str]]] = [[]]
    for m in _FMT_TOKEN.finditer(code or ""):
        raw, items = m.group(0), sections[-1]
        if m.group("sep") is not None:
            sections.append([])
        elif m.group("q") is not None:
            items.append(["lit", raw, m.group("q")])
        elif m.group("e") is not None:
            items.append(["lit", raw, m.group("e")])
        elif m.group("fill") is not None:
            items.append(["lit", raw, m.group("fill")])
        elif m.group("lit") is not None:
            items.append(["lit", raw, m.group("lit")])
        elif m.group("b") is not None:
            inner = m.group("b")
            cur = _CUR.match(inner) if raw.endswith("]") else None
            if cur is not None:
                items.append(["cur" if cur.group(1) else "hide", raw, cur.group(1)])
            elif raw.endswith("]") and _ELAPSED.match(inner):
                items.append(["tok", raw, ""])
            elif raw.endswith("]") and _HIDDEN_BRACKET.match(inner):
                items.append(["hide", raw, ""])
        elif m.group("pad") is not None:
            items.append(["hide", raw, ""])
        else:
            items.append(["tok", raw, ""])
    return sections


def _letters(text: str) -> int:
    """Lettres d'un littéral hors des mots d'unité courants / letters of a literal outside common unit words."""
    return sum(len(w) for w in _LETTERS_RE.findall(text) if _fold(w) not in UNIT_WORDS)


# Mots d'unité courants des formats de nombre (« 15 jours », « N° 1234 », « 12 personnes ») : ils ne portent aucune
# donnée personnelle, ils restent / common unit words of number formats: they hold no personal data, they stay.
UNIT_WORDS = keep.words(
    "jour jours j mois an ans annee annees heure heures h min minute minutes seconde secondes semaine semaines sem "
    "personne personnes pers n no fois km kg g m cm mm l ml pts point points euro euros eur ht ttc page pages "
    "day days month months year years hour hours week weeks people persons times")
_LETTERS_RE = re.compile(r"[^\W\d_]+")
_UNIT_PUNCT = re.compile(r"[\s\-/.,:;%()€$£¥+°º]*")


def _fold(word: str) -> str:
    from ... import taxonomy

    return taxonomy.fold(word).lower()


def unit_ok(text: str) -> bool:
    """Littéral gardé : une courte unité (trois lettres au plus) ou des mots d'unité courants, avec ponctuation /
    kept literal: a short unit or common unit words, with punctuation."""
    if _UNIT_OK.match(text):
        return True
    rest = _LETTERS_RE.sub(lambda m: "" if _fold(m.group()) in UNIT_WORDS else "\x00", text)
    return "\x00" not in rest and _UNIT_PUNCT.fullmatch(rest) is not None


def _literal_runs(items: list[list[str]]) -> list[list[int]]:
    """Indices des éléments de chaque suite de textes affichés côte à côte (les crochets sans affichage ne coupent
    pas une suite) / indices of each run of adjacent shown literals (hidden brackets do not break a run)."""
    runs: list[list[int]] = []
    current: list[int] = []
    for i, (kind, _raw, _shown) in enumerate(items):
        if kind in ("lit", "cur"):
            current.append(i)
        elif kind == "tok":
            if current:
                runs.append(current)
            current = []
    if current:
        runs.append(current)
    return runs


def format_literals(code: str) -> list[str]:
    """Textes littéraux qu'un format affiche, chaque section réunie (pour le balayage) / the literal texts a format
    shows, each section joined (for the sweep)."""
    out = []
    for items in _format_items(code):
        runs = ["".join(items[i][2] for i in run) for run in _literal_runs(items)]
        if any(r.strip() for r in runs):
            out.append("".join(runs))
            out.append(" ".join(runs))
    return out


def neutral_numfmt(code: str) -> str:
    """Format de nombre sans texte littéral autre qu'une courte unité (« € », « km ») : chaque suite de littéraux
    affichés côte à côte (guillemets, caractères échappés, symbole monétaire) est jugée en entier, et une section
    n'en garde pas plus de quatre lettres ; le reste est retiré ; sans jeton de format, « General » / number format
    without literal text other than a short unit: each run of adjacent shown literals is judged whole, a section
    keeps at most four literal letters, the rest is removed; without a format token, "General"."""
    sections = _format_items(code)
    out: list[str] = []
    meaningful = False
    for number, items in enumerate(sections):
        runs = _literal_runs(items)
        texts = ["".join(items[i][2] for i in run) for run in runs]
        ok = [unit_ok(text) for text in texts]
        if sum(_letters(t) for t, good in zip(texts, ok, strict=True) if good) > _MAX_FORMAT_LETTERS:
            ok = [good and _letters(t) == 0 for t, good in zip(texts, ok, strict=True)]
        dropped = {i for run, good in zip(runs, ok, strict=True) if not good for i in run}
        parts = []
        for i, (kind, raw, _shown) in enumerate(items):
            if i in dropped:
                if kind == "cur":
                    lcid = _CUR.match(raw[1:-1]).group(2)
                    parts.append(f"[${lcid}]" if lcid else "")
                continue
            if kind == "tok" and (raw[0] in _MEANINGFUL or raw.lower() in ("general", "am/pm", "a/p")
                                  or raw.startswith("[")):
                meaningful = True
            parts.append(raw)
        text = "".join(parts)
        if items and not text:  # section vidée : valeur montrée telle quelle / emptied section: value as is
            text = "@" if number == 3 else "General"
            meaningful = True
        out.append(text)
    new = ";".join(out)
    return new if meaningful else "General"


# --- Noms des styles intégrés / built-in style names ----------------------------------------------------------------

_ACCENTS = {29 + 4 * k + j: (f"Accent{k + 1}" if j == 0 else f"{20 * j}% - Accent{k + 1}")
            for k in range(6) for j in range(4)}
_BUILTIN_NAMES: dict[int, str] = {
    0: "Normal", 3: "Comma", 4: "Currency", 5: "Percent", 6: "Comma [0]", 7: "Currency [0]", 8: "Hyperlink",
    9: "Followed Hyperlink", 10: "Note", 11: "Warning Text", 15: "Title", 16: "Heading 1", 17: "Heading 2",
    18: "Heading 3", 19: "Heading 4", 20: "Input", 21: "Output", 22: "Calculation", 23: "Check Cell",
    24: "Linked Cell", 25: "Total", 26: "Good", 27: "Bad", 28: "Neutral", **_ACCENTS, 53: "Explanatory Text"}
# Noms localisés écrits par Excel (mesurés) / localised names Excel writes (measured).
_BUILTIN_LOCAL: dict[int, frozenset[str]] = {0: frozenset({"Normal"}), 8: frozenset({"Lien hypertexte"})}


def _builtin_name(style: Any) -> str | None:
    """Nom d'un style intégré, jamais celui du fichier sauf s'il est connu ; None : identifiant inconnu /
    a built-in style's name, never the file's own unless known; None: unknown id."""
    try:
        builtin = int(style.get("builtinId", ""))
    except ValueError:
        return None
    if builtin in (1, 2):
        try:
            level = int(style.get("iLevel", "0"))
        except ValueError:
            return None
        return f"{'RowLevel' if builtin == 1 else 'ColLevel'}_{level + 1}" if 0 <= level < 7 else None
    name = style.get("name") or ""
    return name if name in _BUILTIN_LOCAL.get(builtin, ()) else _BUILTIN_NAMES.get(builtin)


# --- Paquet source / source package --------------------------------------------------------------------------------

class _Source:
    """Classeur source : relations, chaînes partagées, styles, thème ; refuse un contenu qui n'est pas un classeur
    xlsx / source workbook; refuses content that is not an xlsx workbook."""

    def __init__(self, pkg: Package) -> None:
        self.pkg = pkg
        ctype = pkg.content_type()
        office = [r for r in read_rels(pkg, "") if r["short"] == "officeDocument" and not r["external"]]
        if len(office) != 1 or ctype(office[0]["target"]) not in SOURCE_CTS:
            raise SamefmtError("file_kind_mismatch")
        self.part = office[0]["target"]
        workbook = pkg.xml(self.part)
        if workbook is None or workbook.tag != M + "workbook":
            raise SamefmtError("file_kind_mismatch")  # OOXML strict ou autre racine / strict OOXML or other root
        self.workbook = workbook
        self.rels = {r["id"]: r for r in read_rels(pkg, self.part)}
        self.sst: list[Any] = []
        sst = [r for r in self.rels.values() if r["short"] == "sharedStrings" and not r["external"]]
        if len(sst) > 1:
            raise _unread()
        if sst:
            root = pkg.xml(sst[0]["target"])
            if root is None or root.tag != M + "sst":
                raise _unread()
            self.sst = [si for si in root if si.tag == M + "si"]
        self.texts: dict[int, tuple[str, str]] = {}  # index → (texte lu, texte affiché) / (read text, shown text)
        self.styles = self._single("styles")
        self.theme = self._single("theme")
        pr = workbook.find(M + "workbookPr")
        self.date1904 = pr is not None and (pr.get("date1904") or "").lower() in ("1", "true")

    def _single(self, short: str) -> str | None:
        found = [r["target"] for r in self.rels.values() if r["short"] == short and not r["external"]]
        if len(found) > 1:
            raise _unread()
        return found[0] if found and self.pkg.has(found[0]) else None

    def string(self, index: int) -> tuple[str, str]:
        found = self.texts.get(index)
        if found is None:
            si = self.sst[index]
            first = si[0] if len(si) == 1 else None
            text = first.text or "" if first is not None and first.tag == M + "t" else None
            if text is not None and "_x" not in text:  # chaîne simple, sans échappement / plain, no escape
                found = (text if first.get(SPACE) == "preserve" else text.strip(" \t\r\n"), text)
            else:
                found = (calamine_text(si), excel_text(si))
            self.texts[index] = found
        return found


def _inventory(pkg: Package, removed: Counter) -> None:
    """Comptes des contenus retirés (le message dit ce que le fichier ne reprend pas) / counts of removed content."""
    legacy = threaded = 0
    for name in pkg.names:
        low = name.lower()
        if low.startswith("xl/media/"):
            removed["images"] += 1
        elif re.match(r"^xl/charts/chart[^/]*\.xml$", low):
            removed["charts"] += 1
        elif low.startswith(("xl/embeddings/", "xl/activex/", "xl/ctrlprops/")):
            removed["objects"] += 1
        elif re.match(r"^xl/comments[^/]*\.xml$", low):
            legacy += (pkg.read(name) or b"").count(b"<comment ")
        elif low.startswith("xl/threadedcomments/"):
            threaded += (pkg.read(name) or b"").count(b"<threadedComment ")
        elif low.startswith("xl/pivottables/"):
            removed["pivots"] += 1
        elif low.endswith("vbaproject.bin"):
            removed["macros"] = 1
        elif low.startswith("xl/revisions/"):
            removed["revisions"] = 1
        elif low.startswith("xl/externallinks/externallink"):
            removed["links"] += 1
        elif re.match(r"^xl/drawings/drawing[^/]*\.xml$", low):
            removed["objects"] += len(_SHAPE.findall(pkg.read(name) or b""))
    if legacy or threaded:
        removed["comments"] += max(legacy, threaded)


# --- Écriture / writing ----------------------------------------------------------------------------------------------

class _Strings:
    """Nouvelle table de chaînes partagées (dédoublonnée), écrite en texte XML / new shared-string table
    (deduplicated), written as XML text."""

    def __init__(self, fonts: frozenset[str] = frozenset()) -> None:
        self.items: list[str] = []
        self.index: dict[tuple[str, Any], int] = {}
        self.fonts = fonts  # polices remplacées / replaced fonts

    def _add(self, key: tuple[str, Any], content: Any) -> int:
        found = self.index.get(key)
        if found is None:
            found = self.index[key] = len(self.items)
            self.items.append(content() if callable(content) else content)
        return found

    def plain(self, text: str) -> int:
        return self._add(("p", text), lambda: _plain_xml(text))

    def rich(self, content: str) -> int:
        return self._add(("r", content), content)

    def add(self, si: Any) -> int:
        """Chaîne déjà construite en élément (rétrocompatibilité) / a string given as an element."""
        return self.rich(_rich_xml(si))

    def xml(self) -> bytes:
        count = len(self.items)
        head = (f"<?xml version='1.0' encoding='UTF-8' standalone='yes'?>\n<sst xmlns=\"{NS}\" count=\"{count}\" "
                f"uniqueCount=\"{count}\">")
        return (head + "".join(f"<si>{item}</si>" for item in self.items) + "</sst>").encode("utf-8")


def _source_value(c: Any, src: _Source, removed: Counter | None = None) -> tuple[str, str, Any]:
    """(sorte, texte lu par calamine, chaîne source) d'une cellule d'origine ; sortes s/inline/str/n/b/e/d/empty /
    (kind, text calamine reads, source string) of an original cell. Pour « s », la chaîne source est son index ;
    une formule est comptée dans `removed` / for "s" the source string is its index; a formula is counted."""
    t = c.get("t", "n")
    v = rst = None
    for child in c:  # un seul passage sur les enfants / one pass over the children
        tag = child.tag
        if tag == _V:
            v = child
        elif tag == _IS:
            rst = child
        elif tag == _F and removed is not None:
            removed["formulas"] += 1
    vtext = v.text if v is not None and v.text is not None else None
    if t == "s":
        if vtext is None or not vtext.strip().isdigit():
            return "empty", "", None
        index = int(vtext.strip())
        if index >= len(src.sst):
            raise _unread()
        return "s", src.string(index)[0], index
    if t == "inlineStr":
        return ("inline", calamine_text(rst), rst) if rst is not None else ("empty", "", None)
    if vtext is None:
        return "empty", "", None
    if t == "str":
        return "str", ox_decode(vtext), None
    if t in ("b", "e", "d", "n"):
        return t, vtext, None
    raise _unread()


def _reads_text(kind: str, text: str) -> bool:
    """Le lecteur du moteur verrait-il un texte dans cette cellule / would the engine's reader see text here."""
    if kind in ("s", "inline", "str"):
        return bool(text) and not text.isspace()
    return kind in ("n", "b", "d")


def _row_open(row: Any, row_index: int) -> str:
    attrs = [f'<row r="{row_index + 1}"']
    for attr in _ROW_ATTRS:
        value = row.get(attr)
        if value is not None and _ROW_VALUE.match(value):
            attrs.append(f' {attr}="{value}"')
    return "".join(attrs) + ">"


def _sheet_data(data_el: Any, sheet: SheetJob, src: _Source, strings: _Strings, removed: Counter,
                shown: dict[tuple[int, int], str]) -> str:
    """<sheetData> refait en texte XML : valeurs du moteur, styles gardés, formules → valeur en cache / rebuilt
    sheetData, as XML text."""
    out: list[str] = ["<sheetData>"]
    cells_of = sheet.cells
    rich_of: dict[int, int] = {}  # index source → index écrit / source index → written index
    seen = 0
    row_pos = -1
    c_tag = M + "c"
    for row in data_el:
        if not isinstance(row.tag, str):
            continue
        if row.tag != M + "row":
            raise _unread()
        r_attr = row.get("r")
        row_index = int(r_attr) - 1 if r_attr and r_attr.isdigit() and int(r_attr) > 0 else row_pos + 1
        if (r_attr and not (r_attr.isdigit() and int(r_attr) > 0)) or row_index <= row_pos:
            raise _unread()
        row_pos = row_index
        out.append(_row_open(row, row_index))
        col_pos = -1
        row_label = str(row_index + 1)
        for c in row:
            tag = c.tag
            if tag != c_tag:
                if not isinstance(tag, str) or local_name(tag) == "extLst":
                    continue
                raise _unread()
            ref = c.get("r")
            if ref:
                m = _REF.match(ref)
                if m is None or m.group(2) != row_label:
                    raise _unread()
                col = column_index(m.group(1))
            else:
                col = col_pos + 1  # placée comme calamine la place / placed as calamine places it
            if col <= col_pos or col > 16_383:
                raise _unread()
            col_pos = col
            key = (row_index, col)
            kind, text, source = _source_value(c, src, removed)
            style = c.get("s")
            head = f'<c r="{column_letter(col)}{row_label}"' + (f' s="{style}"' if style and style.isdigit() else "")
            cell = cells_of.get(key)
            if cell is None:
                if _reads_text(kind, text):  # texte que le moteur n'a pas lu / text the engine did not read
                    raise SamefmtError("file_positions")
                if kind == "e" and text.strip() in _ERRORS:
                    out.append(f'{head} t="e"><v>{_esc(text.strip())}</v></c>')
                else:
                    out.append(head + "/>")
                continue
            seen += 1
            if not _same_cell(cell.raw, kind, text, src.date1904):
                raise _unread()  # coordonnées décalées : jamais deviné / coordinates differ: never guessed
            if cell.changed:
                out.append(f'{head} t="s"><v>{strings.plain(cell.output)}</v></c>')
                shown[key] = cell.output
            elif kind in ("s", "inline", "str"):
                raw = str(cell.raw)
                # Mise en forme dans la cellule gardée si Excel montre ce que le moteur a lu ; sinon le texte lu,
                # jamais plus / in-cell formatting kept when Excel shows what the engine read; else the read text.
                if kind == "s":
                    if src.string(source)[1] == raw:
                        index = rich_of.get(source)
                        if index is None:
                            index = rich_of[source] = strings.rich(_rich_xml(src.sst[source], strings.fonts))
                    else:
                        index = strings.plain(raw)
                elif source is not None and excel_text(source) == raw:
                    index = strings.rich(_rich_xml(source, strings.fonts))
                else:
                    index = strings.plain(raw)
                out.append(f'{head} t="s"><v>{index}</v></c>')
                shown[key] = raw
            elif kind in ("n", "b", "d"):
                value = text.strip()
                valid = _NUMERIC.match(value) if kind == "n" else value in ("0", "1") if kind == "b" \
                    else _ISO.match(value)
                if not valid:
                    raise _unread()  # valeur que le lecteur n'a pas pu lire ainsi / a value not read this way
                t_attr = "" if kind == "n" else f' t="{kind}"'
                out.append(f"{head}{t_attr}><v>{value}</v></c>")
                shown[key] = cell.output
            else:
                raise _unread()
        out.append("</row>")
    if seen != len(cells_of):
        raise _unread()  # une cellule lue par le moteur introuvable / an engine cell not found
    out.append("</sheetData>")
    return "".join(out)


def _table(table: Any, number: int, shown: dict[tuple[int, int], str]) -> bytes | None:
    """Tableau refait (« TableauN », noms de colonnes = en-têtes écrits), ou None quand ce n'est pas possible
    (noms en double…) : le tableau est alors retiré, les cellules restent / rebuilt table, or None (then dropped)."""
    if table is None or table.tag != M + "table":
        return None
    ref = table.get("ref", "")
    m = _RANGE.match(ref)
    if m is None:
        return None
    left, top = column_index(m.group(1)), int(m.group(2)) - 1
    right, bottom = column_index(m.group(3)), int(m.group(4)) - 1
    if right < left or bottom < top:
        return None
    try:
        header_rows = int(table.get("headerRowCount", "1"))
        totals = int(table.get("totalsRowCount", "0"))
    except ValueError:
        return None
    new = etree.Element(M + "table", nsmap={None: NS})
    for key, value in (("id", str(number)), ("name", f"Tableau{number}"), ("displayName", f"Tableau{number}"),
                       ("ref", ref)):
        new.set(key, value)
    if header_rows == 0:
        new.set("headerRowCount", "0")
    if totals > 0:
        new.set("totalsRowCount", "1")
    last = bottom - (1 if totals > 0 else 0)
    if header_rows and last >= top:
        _new("autoFilter", new, ref=f"{column_letter(left)}{top + 1}:{column_letter(right)}{last + 1}")
    columns = _new("tableColumns", new, count=str(right - left + 1))
    used: set[str] = set()
    for i, col in enumerate(range(left, right + 1), 1):
        name = shown.get((top, col)) or "" if header_rows else ""
        name = name if name.strip() else f"Colonne{i}"
        if name.casefold() in used or "\n" in name or "\r" in name or len(name) > 255:
            return None
        used.add(name.casefold())
        _new("tableColumn", columns, id=str(i), name=ox_escape(name))
    info = table.find(M + "tableStyleInfo")
    if info is not None:
        kept = _new("tableStyleInfo", new)
        if _BUILTIN_STYLE.match(info.get("name") or ""):
            kept.set("name", info.get("name"))
        for attr in ("showFirstColumn", "showLastColumn", "showRowStripes", "showColumnStripes"):
            if info.get(attr) in ("0", "1", "true", "false"):
                kept.set(attr, info.get(attr))
    return to_xml(new)


def _kept_child(child: Any, removed: Counter) -> Any:
    """Copie d'un enfant gardé de la feuille, d'après la liste blanche / copy of a kept worksheet child."""
    el = etree.fromstring(etree.tostring(child))
    holder = etree.Element(M + "worksheet", nsmap={None: NS})
    holder.append(el)
    removed["unread_text"] += keep.clean(holder, SHEET_SCHEMA)
    return holder[0] if len(holder) else None


def _worksheet(src: _Source, part: str, sheet: SheetJob, strings: _Strings, removed: Counter,
               tables: list[tuple[int, bytes]]) -> tuple[bytes, list[str]]:
    """Feuille refaite d'après la liste blanche ; rend la partie et les numéros de ses tableaux / rebuilt sheet."""
    ws = src.pkg.xml(part)
    if ws is None or ws.tag != M + "worksheet":
        raise _unread()
    rels = {r["id"]: r for r in read_rels(src.pkg, part)}
    new = etree.Element(M + "worksheet", nsmap={None: NS, "r": R_NS})
    shown: dict[tuple[int, int], str] = {}
    table_refs: list[Any] = []
    data_el = None
    for child in ws:
        name = local_name(child.tag) if isinstance(child.tag, str) and child.tag.startswith(M) else ""
        if name == "sheetData":
            data_el = child
    if data_el is None:
        raise _unread()
    rebuilt_data = _sheet_data(data_el, sheet, src, strings, removed, shown)
    for child in ws:
        name = local_name(child.tag) if isinstance(child.tag, str) and child.tag.startswith(M) else ""
        if name not in _SHEET_KEEP:
            if name == "hyperlinks":
                removed["links"] += len(child)  # le texte reste, l'adresse part / the text stays, the target goes
            elif name in ("dataValidations", "conditionalFormatting"):
                removed["rules"] += max(1, len(child))
            elif name in ("headerFooter",) and "".join(child.itertext()).strip():
                removed["unread_text"] += 1
            continue
        if name == "sheetData":
            _new("sheetData", new)  # remplacé par le texte refait à l'écriture / replaced by the rebuilt text
        elif name == "autoFilter":
            if child.get("ref") and _RANGE.match(child.get("ref")):
                _new("autoFilter", new, ref=child.get("ref"))
            if len(child):
                removed["rules"] += 1  # critères de filtre (valeurs) / filter criteria (values)
        elif name == "tableParts":
            table_refs = [tp.get(R_ID) for tp in child if tp.tag == M + "tablePart"]
        else:
            el = _kept_child(child, removed)  # « tabSelected », « codeName », filtres… : hors liste / off the list
            if el is not None:
                new.append(el)
    numbers: list[str] = []
    for rid in table_refs:
        rel = rels.get(rid or "")
        if rel is None or rel["short"] != "table" or rel["external"]:
            continue
        number = len(tables) + 1
        table = _table(src.pkg.xml(rel["target"]), number, shown)
        if table is None:
            continue  # tableau retiré, cellules gardées / table dropped, cells kept
        tables.append((number, table))
        numbers.append(f"rIdT{number}")
    if numbers:
        parts = _new("tableParts", new, count=str(len(numbers)))
        for rid in numbers:
            _new("tablePart", parts).set(R_ID, rid)
    xml = to_xml(new)
    if xml.count(b"<sheetData/>") != 1:
        raise _unread()
    return xml.replace(b"<sheetData/>", rebuilt_data.encode("utf-8"), 1), numbers


def _font_names(src: _Source) -> set[str]:
    """Noms de police du classeur source : styles, thème, morceaux de texte riche / the source's font names."""
    names: set[str] = set()
    for part, tags in ((src.styles, ("name", "rFont")), (src.theme, ())):
        root = src.pkg.xml(part) if part else None
        if root is None:
            continue
        for el in root.iter():
            if not isinstance(el.tag, str):
                continue
            if tags and el.tag in (M + "name", M + "rFont"):
                names.add(el.get("val") or "")
            elif not tags and el.get("typeface") is not None:
                names.add(el.get("typeface") or "")
    for si in src.sst:
        for el in si.iter(M + "rFont", M + "name"):
            names.add(el.get("val") or "")
    return names


def _replace_fonts(root: Any, fonts: frozenset[str]) -> None:
    """Police dont le nom montre une valeur masquée : Calibri (décision du propriétaire) / such a font: Calibri."""
    if not fonts:
        return
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        if el.tag in (M + "name", M + "rFont") and el.get("val") in fonts:
            el.set("val", NEUTRAL_FONT)
        elif el.get("typeface") in fonts:
            el.set("typeface", NEUTRAL_FONT)


def _styles(src: _Source, removed: Counter, fonts: frozenset[str] = frozenset()) -> bytes | None:
    if src.styles is None:
        return None
    root = src.pkg.xml(src.styles)
    if root is None or root.tag != M + "styleSheet":
        raise _unread()
    removed["unread_text"] += keep.clean(root, STYLES_SCHEMA)
    _replace_fonts(root, fonts)
    for fmt in root.iter(M + "numFmt"):  # cellXfs et dxf / cell formats and differential formats
        code = fmt.get("formatCode", "")
        new = neutral_numfmt(code)
        if new != code:
            fmt.set("formatCode", new)
            removed["unread_text"] += 1
    custom = 0
    for style in root.iter(M + "cellStyle"):
        builtin = _builtin_name(style) if style.get("builtinId") is not None else None
        if builtin is None:
            custom += 1
            style.attrib.pop("builtinId", None)
            style.attrib.pop("iLevel", None)
            style.set("name", f"Style {custom}")
        else:
            style.set("name", builtin)
    for table_styles in root.findall(M + "tableStyles"):
        for style in list(table_styles):
            if not _BUILTIN_STYLE.match(style.get("name") or ""):
                table_styles.remove(style)
        table_styles.set("count", str(len(table_styles)))
        for attr in ("defaultTableStyle", "defaultPivotStyle"):
            if table_styles.get(attr) is not None and not _BUILTIN_STYLE.match(table_styles.get(attr)):
                del table_styles.attrib[attr]
    return to_xml(root)


def _theme(src: _Source, fonts: frozenset[str] = frozenset()) -> bytes | None:
    """Thème sans noms ni extensions, gardé seulement sans relations / theme without names, only without rels."""
    if src.theme is None or read_rels(src.pkg, src.theme):
        return None
    root = src.pkg.xml(src.theme)
    if root is None or root.tag != f"{{{A_NS}}}theme":
        return None
    for child in list(root):
        if child.tag != f"{{{A_NS}}}themeElements":
            root.remove(child)
    keep.clean(root, THEME_SCHEMA)
    _replace_fonts(root, fonts)
    for el in root.iter():
        if el.get("name") is not None:
            el.set("name", "Office")
    return to_xml(root)


def assemble(sheets: list[tuple[str, bytes, list[str]]], tables: list[tuple[int, bytes]], strings: _Strings | None,
             styles: bytes | None, theme: bytes | None, *, date1904: bool, views: Any = None) -> bytes:
    """Paquet xlsx complet et déterministe : (nom, xml de la feuille, relations des tableaux) par feuille /
    complete deterministic xlsx package."""
    wb = etree.Element(M + "workbook", nsmap={None: NS, "r": R_NS})
    pr = _new("workbookPr", wb)
    if date1904:
        pr.set("date1904", "1")
    book_views = _new("bookViews", wb)
    view = _new("workbookView", book_views)
    if views is not None:
        for attr in ("xWindow", "yWindow", "windowWidth", "windowHeight", "tabRatio"):
            value = views.get(attr)
            if value is not None and value.lstrip("-").isdigit():
                view.set(attr, value)
    sheets_el = _new("sheets", wb)
    wb_rels: list[dict] = []
    ctypes: dict[str, str] = {WORKBOOK: MAIN_CT}
    entries: list[tuple[str, bytes]] = []
    for i, (name, xml, table_ids) in enumerate(sheets):
        part = _parts(i)
        el = _new("sheet", sheets_el, name=name, sheetId=str(i + 1))
        el.set(R_ID, f"rIdS{i + 1}")
        wb_rels.append({"id": f"rIdS{i + 1}", "type": RT + "worksheet", "target": part})
        ctypes[part] = SHEET_CT
        entries.append((part, xml))
        if table_ids:
            rels = [{"id": rid, "type": RT + "table", "target": f"xl/tables/table{rid[4:]}.xml"} for rid in table_ids]
            entries.append((f"xl/worksheets/_rels/sheet{i + 1}.xml.rels", rels_xml(part, rels)))
    for number, xml in tables:
        part = f"xl/tables/table{number}.xml"
        ctypes[part] = TABLE_CT
        entries.append((part, xml))
    head: list[tuple[str, bytes]] = []
    if styles is not None:
        wb_rels.append({"id": "rIdSt", "type": RT + "styles", "target": STYLES})
        ctypes[STYLES] = STYLES_CT
        head.append((STYLES, styles))
    if theme is not None:
        wb_rels.append({"id": "rIdTh", "type": RT + "theme", "target": THEME})
        ctypes[THEME] = THEME_CT
        head.append((THEME, theme))
    if strings is not None:
        wb_rels.append({"id": "rIdSs", "type": RT + "sharedStrings", "target": SST})
        ctypes[SST] = SST_CT
        head.append((SST, strings.xml()))
    root_rels = [{"id": "rId1", "type": RT + "officeDocument", "target": WORKBOOK}]
    out = [("[Content_Types].xml", content_types_xml(ctypes)), ("_rels/.rels", rels_xml("", root_rels)),
           (WORKBOOK, to_xml(wb)), ("xl/_rels/workbook.xml.rels", rels_xml(WORKBOOK, wb_rels)), *head, *entries]
    return write_zip([(name, blob, False) for name, blob in out])


# --- Protocole de la famille / family protocol -----------------------------------------------------------------------

def protect(data: bytes | None, job: ProtectJob) -> Written:
    """xlsx/xlsm protégé, même mise en page ; lève SamefmtError / protected xlsx, same layout."""
    if not data:
        raise SamefmtError("file_unreadable")
    payload = load_payload(job)
    if payload.kind not in ("xlsx", "xlsm"):
        raise SamefmtError("file_kind_mismatch")
    src = _Source(open_package(data))
    removed: Counter = Counter()
    _inventory(src.pkg, removed)
    captured = {s.source: s for s in payload.sheets}
    order: list[tuple[SheetJob, str]] = []
    sheets_el = src.workbook.find(M + "sheets")
    for el in (sheets_el if sheets_el is not None else []):
        if el.tag != M + "sheet":
            continue
        name = el.get("name", "")
        ids = {value for key, value in el.attrib.items() if local_name(key).lower() == "id"}
        rel = src.rels.get(el.get(R_ID) or "")
        sheet = captured.pop(name, None)
        if sheet is None:
            if el.get("state") in ("hidden", "veryHidden"):
                removed["hidden"] += 1
            elif rel is not None and rel["short"] == "chartsheet":
                pass  # graphiques comptés par leurs parties / charts counted by their parts
            elif rel is None or rel["short"] != "worksheet":
                removed["macros" if rel is not None and "macro" in rel["short"].lower() else "objects"] += 1
            else:
                raise SamefmtError("file_incomplete_read")  # feuille visible non lue / visible sheet not read
            continue
        if len(ids) != 1 or rel is None or rel["short"] != "worksheet" or rel["external"] \
                or not src.pkg.has(rel["target"]) or el.get("state") in ("hidden", "veryHidden"):
            raise _unread()
        order.append((sheet, rel["target"]))
    if captured or [s.index for s, _p in order] != list(range(len(payload.sheets))) or not order:
        raise _unread()
    defined = src.workbook.find(M + "definedNames")
    if defined is not None:
        removed["rules"] += len(defined)
    names = sheet_names([s.name for s in payload.sheets])
    # Décision du propriétaire : une police dont le nom montre une valeur masquée (« Marianne », « Shruti » du thème)
    # devient Calibri au lieu de faire refuser le fichier / owner's decision: such a font becomes Calibri.
    fonts = frozenset(sweep.masked_names(_font_names(src), list(job.values), job.protected_md))
    strings = _Strings(fonts)
    tables: list[tuple[int, bytes]] = []
    written = []
    for (sheet, part), name in zip(order, names, strict=True):
        xml, ids = _worksheet(src, part, sheet, strings, removed, tables)
        written.append((name, xml, ids))
    book_views = src.workbook.find(M + "bookViews")
    first_view = book_views.find(M + "workbookView") if book_views is not None else None
    out = assemble(written, tables, strings, _styles(src, removed, fonts), _theme(src, fonts), date1904=src.date1904,
                   views=first_view)
    verify(reread(out, "xlsx", payload.booleans), payload.sheets, names)
    units, meta = build_units(payload.sheets, _cell_part, _name_part)
    meta["booleans"] = list(payload.booleans)
    meta["sheets"] = len(payload.sheets)
    removed["properties"] = 1 + len(fonts)
    return Written(out, units, {k: int(v) for k, v in removed.items() if v}, meta)


def read_units(data: bytes, target: Target, meta: dict) -> list[tuple[str, str, str]]:
    """(partie, clé, texte) de chaque unité : noms de feuilles puis cellules non vides, relus par le lecteur du
    moteur / units: sheet names then non-empty cells, read back by the engine's reader."""
    booleans = meta.get("booleans") or ["VRAI", "FAUX"]
    if not (isinstance(booleans, list) and len(booleans) == 2):
        raise SamefmtError("file_unchecked_text")
    return units_from_read(reread(data, "xlsx", (str(booleans[0]), str(booleans[1]))), meta, _cell_part,
                           _name_part)


def render_unit(text: str, unit: Any) -> str:
    return _render_unit(text, unit)


def rewrite(data: bytes, target: Target, meta: dict, edits: dict) -> bytes:
    """Version finale : cellules et noms modifiés écrits en texte, chaînes partagées refaites, noms de colonnes
    des tableaux suivis ; relu ensuite, 0 écart / final version: edited cells and names written as text."""
    cells, names = edits_by_cell(edits, _part_of)
    booleans = meta.get("booleans") or ["VRAI", "FAUX"]
    booleans = (str(booleans[0]), str(booleans[1]))
    before = reread(data, "xlsx", booleans)
    pkg = open_package(data)
    wb = pkg.xml(WORKBOOK)
    if wb is None or wb.tag != M + "workbook":
        raise _unread()
    sheet_els = [el for el in wb.iter(M + "sheet")]
    if len(sheet_els) != len(before):
        raise _unread()
    current = [el.get("name", "") for el in sheet_els]
    used: set[str] = set()
    new_names = [sheet_name(names.get(i, current[i]), used) for i in range(len(current))]
    sst_root = pkg.xml(SST) if pkg.has(SST) else None
    old_sst = [si for si in sst_root if si.tag == M + "si"] if sst_root is not None else []
    strings = _Strings() if sst_root is not None else None
    sheets: list[tuple[str, bytes, list[str]]] = []
    tables: list[tuple[int, bytes]] = []
    for i, name in enumerate(new_names):
        part = _parts(i)
        ws = pkg.xml(part)
        if ws is None or ws.tag != M + "worksheet":
            raise _unread()
        shown = _apply_cells(ws, cells.get(i, {}), old_sst, strings)
        table_ids: list[str] = []
        parts_el = ws.find(M + "tableParts")
        if parts_el is not None:
            rels = {r["id"]: r for r in read_rels(pkg, part)}
            for tp in list(parts_el):
                rel = rels.get(tp.get(R_ID) or "")
                number = len(tables) + 1
                table = _table(pkg.xml(rel["target"]) if rel else None, number, shown)
                if table is None:
                    parts_el.remove(tp)
                    continue
                tables.append((number, table))
                tp.set(R_ID, f"rIdT{number}")
                table_ids.append(f"rIdT{number}")
            if len(parts_el):
                parts_el.set("count", str(len(parts_el)))
            else:
                ws.remove(parts_el)
        sheets.append((name, to_xml(ws), table_ids))
    styles = pkg.read(STYLES) if pkg.has(STYLES) else None
    theme = pkg.read(THEME) if pkg.has(THEME) else None
    pr = wb.find(M + "workbookPr")
    date1904 = pr is not None and pr.get("date1904") == "1"
    view = wb.find(f"{M}bookViews/{M}workbookView")
    out = assemble(sheets, tables, strings, styles, theme, date1904=date1904, views=view)
    check_rewrite(before, cells, new_names, reread(out, "xlsx", booleans))
    return out


def check_rewrite(before: list, cells: dict, names: list[str], got: list) -> None:
    """Relecture de la version finale == relecture d'avant + modifications (0 écart) ; lève « file_structure » /
    final read-back equals the previous read-back plus the edits (zero mismatch)."""
    want = []
    for i, (_name, cells_before) in enumerate(before):
        after = dict(cells_before)
        for key, text in cells.get(i, {}).items():
            if key not in after:
                raise SamefmtError("file_unchecked_text")
            if text and not text.isspace():
                after[key] = text
            else:
                del after[key]
        want.append((names[i] if names else "", after))
    if got != want:
        raise SamefmtError("file_structure")


def _apply_cells(ws: Any, edits: dict[tuple[int, int], str], old_sst: list[Any],
                 strings: _Strings | None) -> dict[tuple[int, int], str]:
    """Écrit les cellules modifiées en texte et refait les index de chaînes (seules les chaînes encore citées sont
    gardées) ; rend le texte affiché des cellules texte / writes edited cells as text, reindexes strings (only the
    strings still referenced are kept); returns the shown text of string cells."""
    shown: dict[tuple[int, int], str] = {}
    data_el = ws.find(M + "sheetData")
    if data_el is None:
        raise _unread()
    done: set[tuple[int, int]] = set()
    moved: dict[int, tuple[int, str]] = {}
    v_tag = M + "v"
    for c in data_el.iter(M + "c"):
        m = _REF.match(c.get("r") or "")
        if m is None:
            raise _unread()
        key = (int(m.group(2)) - 1, column_index(m.group(1)))
        if key in edits:
            done.add(key)
            text = edits[key]
            for child in list(c):
                c.remove(child)
            if not text or text.isspace():
                c.attrib.pop("t", None)
                continue
            if strings is not None:
                c.set("t", "s")
                etree.SubElement(c, v_tag).text = str(strings.plain(text))
            else:
                c.set("t", "inlineStr")
                c.append(plain_si(text, "is"))
            shown[key] = text
            continue
        t = c.get("t")
        if t == "s":
            v = c.find(v_tag)
            if v is None or not (v.text or "").strip().isdigit() or int(v.text) >= len(old_sst) or strings is None:
                raise _unread()
            old = int(v.text)
            found = moved.get(old)
            if found is None:
                si = old_sst[old]
                found = moved[old] = (strings.rich(_rich_xml(si)), excel_text(si))
            v.text = str(found[0])
            shown[key] = found[1]
        elif t == "inlineStr":
            rst = c.find(M + "is")
            shown[key] = excel_text(rst) if rst is not None else ""
        elif t is None or t in ("n", "b", "d"):
            v = c.find(v_tag)
            if v is not None and v.text:
                shown[key] = v.text
    if set(edits) - done:
        raise SamefmtError("file_unchecked_text")
    return shown


def _schema_of(name: str) -> keep.Schema | None:
    for pattern, sch in _PART_SCHEMAS:
        if pattern.search(name):
            return sch
    return None


def free_texts(data: bytes, target: Target) -> list[str]:
    """Chaque nœud de texte et chaque valeur d'attribut des contenus qui ne sont pas des unités (les cellules, leurs
    chaînes partagées et les noms de feuilles sont des unités, balayées à part), sauf les attributs énumérés ou
    numériques (`_NOT_FREE`) de moins de six chiffres ; les formats de nombre donnent aussi leurs textes affichés, les
    noms « _xHHHH_ » leur forme décodée / every text node and attribute value of the non-unit content, except
    enumerated or numeric attributes of fewer than six digits; number formats also give their shown literals,
    "_xHHHH_" names their decoded form."""
    pkg = open_package(data)
    out: list[str] = []
    skip = {M + "sheetData", M + "sheets"}
    for name in pkg.names:
        if name.endswith("/"):
            continue
        root = pkg.xml(name)
        if root is None:
            continue
        if name.lower() == SST.lower():  # textes : des unités ; propriétés des morceaux balayées / run properties
            out.extend(v for rpr in root.iter(M + "rPr") for prop in rpr for k, v in prop.attrib.items()
                       if v and (local_name(k) not in _NOT_FREE or local_name(prop.tag) in _FREE_VAL
                                 or keep.long_number(v)))
            continue
        stack = [root]
        while stack:
            el = stack.pop()
            if not isinstance(el.tag, str) or el.tag in skip:
                continue
            if el.text and el.text.strip():
                out.append(el.text)
            for child in el:
                if child.tail and child.tail.strip():
                    out.append(child.tail)
            for key, value in el.attrib.items():
                if not value:
                    continue
                attr = local_name(key)
                if attr == "formatCode":
                    out.append(value)
                    out.extend(format_literals(value))
                    continue
                # Un attribut énuméré ou numérique, un nombre seul : pas du texte libre, sauf une valeur d'au moins six
                # chiffres (un numéro y tiendrait) / an enumerated or numeric attribute, a bare number: not free text,
                # except a value of six digits or more (a phone number would fit there).
                if ((attr in _NOT_FREE and not (attr == "val" and local_name(el.tag) in _FREE_VAL))
                        or _NUMBER.match(value)) and not keep.long_number(value):
                    continue
                out.append(value)
                if "_x" in value:
                    out.append(ox_decode(value))
            stack.extend(el)
    return out


def check_structure(data: bytes, target: Target) -> None:
    """Paquet cohérent : relations vers des parties existantes, aucun lien externe, aucune partie orpheline, un
    type de contenu par partie, le classeur principal xlsx ; chaque partie suit sa liste blanche (éléments,
    attributs, texte, espaces de noms) ; relu par le lecteur du moteur. Lève « file_structure » / consistent package,
    every part follows its keep-list, read back by the engine's reader."""
    try:
        pkg = open_package(data)
        ctype = pkg.content_type()
        root_rels = read_rels(pkg, "")
        if [r["target"] for r in root_rels if r["short"] == "officeDocument"] != [WORKBOOK] \
                or ctype(WORKBOOK) != MAIN_CT:
            raise _unread()
        reached = {"[content_types].xml", "_rels/.rels"}
        roots: dict[str, Any] = {}
        todo = [WORKBOOK]
        while todo:
            part = todo.pop()
            if part.lower() in reached:
                continue
            reached.add(part.lower())
            if not pkg.has(part) or not ctype(part):
                raise _unread()
            rels = read_rels(pkg, part)
            if pkg.has(rels_name(part)):
                reached.add(rels_name(part).lower())
            for rel in rels:
                if rel["external"]:
                    raise _unread()
                todo.append(rel["target"])
            root = roots[part.lower()] = pkg.xml(part)
            if root is None:
                raise _unread()
            ids = {r["id"] for r in rels}
            for el in root.iter(M + "tablePart", M + "sheet"):
                if el.get(R_ID) is not None and el.get(R_ID) not in ids:
                    raise _unread()
        names = [n for n in pkg.names if not n.endswith("/")]
        if {n.lower() for n in names} != reached:
            raise _unread()  # partie orpheline / orphan part
        for name in names:
            sch = _schema_of(name)
            raw = pkg.read(name)
            root = roots.get(name.lower())
            root = root if root is not None else pkg.xml(name)
            if sch is None or raw is None or root is None:
                raise _unread()  # partie hors de la liste / part outside the list
            keep.check_namespaces(raw, sch)
            keep.check(root, sch)
        reread(data, "xlsx", ("VRAI", "FAUX"))
    except SamefmtError as exc:
        if exc.code == "file_timeout":
            raise
        raise SamefmtError("file_structure") from None


__all__ = ["assemble", "check_structure", "format_literals", "free_texts", "neutral_numfmt", "plain_si", "protect",
           "read_units", "render_unit", "rewrite"]
