"""Famille « slides » : un .pptx (.pptm, .ppsx, .potx) ressort en .pptx protégé, mêmes diapositives / family "slides".

Contrat §2.7. Le paquet est reconstruit d'après une liste de parties gardées (présentation, diapositives montrées et
leurs notes, dispositions, masques, masque des notes, thèmes, propriétés de présentation et d'affichage, styles de
tableau) ; tout le reste est laissé de côté (commentaires et leurs auteurs, journaux de coédition, propriétés du
fichier, vignette, balises, macros, images, graphiques, objets). Les diapositives et les formes masquées sont retirées
(le convertisseur ne les lit pas) ; images, graphiques, SmartArt, objets OLE, médias et contenus alternatifs deviennent
une zone de texte « [image retirée]… » à la même place (même identifiant de forme) ; noms, descriptions, liens,
balises, sections, diaporamas personnalisés et animations sont retirés ; le texte des dispositions, des masques et du
masque des notes, que le convertisseur ne lit jamais, est vidé (un numéro de diapositive ou une date y garde un texte
neutre que PowerPoint recalcule). Liste de garde (keep_list, contrat D3) : seuls PresentationML et DrawingML restent
(un contenu alternatif hors paragraphe devient sa branche de repli), le signet d'une course (bmk) et tout attribut
mc: partent, les éléments de texte DrawingML ne gardent que les attributs de la norme (_TEXT_ATTRS), une puce est un
caractère, un style de tableau un GUID, seuls a:t et a:tableStyleId portent du texte, la présentation et ses
propriétés gardent les enfants de leurs listes (sans les listes de césure), les noms du thème deviennent « Office » et
chaque partie n'a que les déclarations canoniques (CANON_NS). Commentaires, sections, diaporamas personnalisés et
texte ajouté aux modèles sont comptés. Le texte des diapositives et de leurs notes reçoit les masques du moteur par
alignement (align.Transfer) ; une police dont le nom montre une valeur masquée devient Calibri ; un fond en image
devient la couleur de fond du thème (le remplissage du fond est exigé) ; free_texts balaie chaque valeur d'attribut
(nombres et langues compris) sauf les mots que la norme écrit elle-même, et final_texts laisse de côté l'aiguillage
du paquet ; check_structure refuse tout ce qui sort des listes.
The package is rebuilt from a keep-list of parts. Hidden slides and shapes are removed; pictures, charts, SmartArt,
OLE, media and alternate content become a placeholder text box at the same place (same shape id); names,
descriptions, links, tags, sections, custom shows and animations are removed; layout, master and notes-master text,
never read by the converter, is emptied (slide-number and date fields keep a neutral text). Keep-list: PresentationML
and DrawingML only (alternate content outside a paragraph becomes its fallback), no run bookmark, text only in a:t
and a:tableStyleId, listed children only in the presentation and its properties. Comments, sections, custom shows and
text added to templates are counted. Slide and notes text gets the engine's masks by alignment. A picture background
becomes the theme's background colour; free_texts sweeps every attribute value (numbers and languages included) but
the standard's own words.
"""

from __future__ import annotations

import copy
import re
from collections import Counter
from collections.abc import Iterator

from lxml import etree

from . import align
from .docx import (
    BULLET,
    XML_NS,
    Plumbing,
    canonical_xml,
    check_opc,
    clean_theme_names,
    fix_typed_values,
    ns_of,
    ns_problem,
    ooxml_texts,
    replace_fonts,
    typed_value_problem,
    words,
)
from .errors import SamefmtError
from .package import (
    RELS_CT,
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
from .types import Edit, ProtectJob, Target, Unit, Written, unit_id

P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
P = f"{{{P_NS}}}"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
A = f"{{{A_NS}}}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"

_OFFICE_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
_CT = "application/vnd.openxmlformats-officedocument.presentationml."
MAIN_TYPES = frozenset({
    _CT + "presentation.main+xml",
    "application/vnd.ms-powerpoint.presentation.macroEnabled.main+xml",
    _CT + "slideshow.main+xml",
    "application/vnd.ms-powerpoint.slideshow.macroEnabled.main+xml",
    _CT + "template.main+xml",
    "application/vnd.ms-powerpoint.template.macroEnabled.main+xml",
})
OUT_MAIN = "ppt/presentation.xml"
OUT_MAIN_TYPE = _CT + "presentation.main+xml"

# Sorte de partie → (nom canonique, type de contenu, racine attendue) / part kind → (canonical name, type, root).
_KINDS: dict[str, tuple[str, str, str]] = {
    "slide": ("ppt/slides/slide{n}.xml", _CT + "slide+xml", P + "sld"),
    "slideLayout": ("ppt/slideLayouts/slideLayout{n}.xml", _CT + "slideLayout+xml", P + "sldLayout"),
    "slideMaster": ("ppt/slideMasters/slideMaster{n}.xml", _CT + "slideMaster+xml", P + "sldMaster"),
    "notesSlide": ("ppt/notesSlides/notesSlide{n}.xml", _CT + "notesSlide+xml", P + "notes"),
    "notesMaster": ("ppt/notesMasters/notesMaster{n}.xml", _CT + "notesMaster+xml", P + "notesMaster"),
    "theme": ("ppt/theme/theme{n}.xml", "application/vnd.openxmlformats-officedocument.theme+xml", A + "theme"),
    "presProps": ("ppt/presProps.xml", _CT + "presProps+xml", P + "presentationPr"),
    "viewProps": ("ppt/viewProps.xml", _CT + "viewProps+xml", P + "viewPr"),
    "tableStyles": ("ppt/tableStyles.xml", _CT + "tableStyles+xml", A + "tblStyleLst"),
}
# Relations suivies depuis chaque sorte de partie / relationships followed from each kind of part.
_FOLLOW: dict[str, frozenset[str]] = {
    "presentation": frozenset({"slideMaster", "slide", "notesMaster", "theme", "presProps", "viewProps",
                               "tableStyles"}),
    "slide": frozenset({"slideLayout", "notesSlide"}),
    "slideLayout": frozenset({"slideMaster"}),
    "slideMaster": frozenset({"slideLayout", "theme"}),
    "notesSlide": frozenset({"notesMaster", "slide"}),
    "notesMaster": frozenset({"theme"}),
}
_MASTERS = frozenset({"slideLayout", "slideMaster", "notesMaster"})
_SHAPES = {P + "sp", P + "pic", P + "graphicFrame", P + "grpSp", P + "cxnSp", P + "contentPart",
           MC + "AlternateContent"}
_PRES_REMOVE = {P + n for n in ("custShowLst", "extLst", "embeddedFontLst", "handoutMasterIdLst", "custDataLst",
                                "photoAlbum", "smartTags", "modifyVerifier")}
_SLIDE_REMOVE = {P + n for n in ("timing", "custDataLst", "extLst", "controls", "sndAc")} | {A + "extLst"}
_LINKS = {A + "hlinkClick", A + "hlinkHover", A + "hlinkMouseOver"}
_MEDIA = {A + n for n in ("wavAudioFile", "audioFile", "videoFile", "quickTimeFile", "audioCd")}
_KEPT_FIELDS = ("slidenum", "datetime")
_SHAPE_NAMES = {"fr": "Forme", "en": "Shape"}

# --- Listes de garde (contrat D3) / keep-lists (contract D3) -----------------------------------------------------
# Éléments gardés : PresentationML et DrawingML seulement (les extensions, les branches de contenu alternatif et tout
# autre espace de noms partent avec leur contenu, avant le calcul des unités) ; attributs : sans espace de noms,
# relations, xml:, mc:Ignorable. Seuls a:t et a:tableStyleId portent du texte. Elements kept: PresentationML and
# DrawingML only; attributes: no namespace, relationships, xml:, mc:Ignorable. Only a:t and a:tableStyleId carry text.
KEPT_NS = frozenset({P_NS, A_NS})
# mc: ne sert plus (seuls PresentationML et DrawingML restent) : mc:Ignorable et les autres attributs mc: partent.
# mc: is no longer needed (only PresentationML and DrawingML stay): mc:Ignorable and the other mc: attributes go.
KEPT_ATTR_NS = frozenset({"", ns_of(R + "x"), XML_NS})
CANON_NS: dict[str, str] = {"a": A_NS, "p": P_NS, "r": ns_of(R + "x")}
TEXT_ELEMENTS = frozenset({A + "t", A + "tableStyleId"})
_DROPPED_ATTRS = frozenset({"bmk"})  # nom de signet d'une course (texte libre) / run bookmark name (free text)
_GUID_RE = re.compile(r"\{[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}\}")
# Attributs permis des éléments de texte DrawingML (norme ECMA-376) ; un autre attribut part. smtId (identifiant de
# balise active, balises retirées) part aussi : un nombre libre. Allowed attributes of the DrawingML text elements;
# any other attribute goes. smtId (smart-tag id, smart tags removed) goes too: a free number.
_RUN_PR = words("kumimoji lang altLang sz b i u strike kern cap spc normalizeH baseline noProof dirty err smtClean")
_PARA_PR = words("marL marR lvl indent algn defTabSz rtl eaLnBrk fontAlgn latinLnBrk hangingPunct")
_FONT_PR = words("typeface panose pitchFamily charset")
_TEXT_ATTRS: dict[str, frozenset[str]] = {
    **{A + n: frozenset() for n in ("p", "r", "t", "br", "tableStyleId", "lstStyle", "txBody")},
    A + "fld": frozenset({"id", "type"}), A + "buChar": frozenset({"char"}),
    A + "buAutoNum": frozenset({"type", "startAt"}),
    **{A + n: _RUN_PR for n in ("rPr", "endParaRPr", "defRPr")},
    **{A + n: _PARA_PR for n in ("pPr", "defPPr", *(f"lvl{i}pPr" for i in range(1, 10)))},
    **{A + n: _FONT_PR for n in ("latin", "ea", "cs", "sym", "buFont")},
    A + "bodyPr": words("rot spcFirstLastPara vertOverflow horzOverflow vert wrap lIns tIns rIns bIns numCol spcCol "
                        "rtlCol fromWordArt anchor anchorCtr forceAA upright compatLnSpc"),
}
# Enfants gardés de la présentation et de ses propriétés (les listes de césure d'Asie de l'Est, du texte libre,
# partent) / kept children of the presentation and its properties (East Asian line-break lists, free text, go).
_PRES_KEEP = frozenset({P + n for n in ("sldMasterIdLst", "notesMasterIdLst", "sldIdLst", "sldSz", "notesSz",
                                        "defaultTextStyle")})
_PROPS_KEEP = {
    P + "presentationPr": frozenset({P + n for n in ("prnPr", "showPr", "clrMru")}),
    P + "viewPr": frozenset({P + n for n in ("normalViewPr", "slideViewPr", "notesTextViewPr", "sorterViewPr",
                                             "notesViewPr", "gridSpacing")}),
}
# Texte neutre d'un champ gardé hors des unités (dispositions, masques, notes) : PowerPoint le recalcule.
# Neutral text of a kept field outside the units (layouts, masters, notes): PowerPoint recomputes it.
_NEUTRAL_FIELD = {"slidenum": chr(0x2039) + "#" + chr(0x203A), "datetime": ""}
_DEFAULT_XFRM = f'<a:xfrm xmlns:a="{A_NS}"><a:off x="0" y="0"/><a:ext cx="2743200" cy="457200"/></a:xfrm>'


def _remove(el: etree._Element) -> None:
    parent = el.getparent()
    if parent is not None:
        parent.remove(el)


def _cnvpr(shape: etree._Element) -> etree._Element | None:
    return shape.find(f"./*/{P}cNvPr")


def _graphic_kind(frame: etree._Element) -> str | None:
    """Sorte d'un cadre graphique, None pour un tableau (gardé) / kind of a graphic frame, None for a table (kept)."""
    gd = frame.find(f".//{A}graphicData")
    uri = gd.get("uri", "") if gd is not None else ""
    if uri.endswith("/table"):
        return None
    if uri.endswith("/chart") or uri.endswith("/chartex"):
        return "chart"
    if uri.endswith("/diagram"):
        return "diagram"
    return "object"


def _xfrm(shape: etree._Element) -> etree._Element | None:
    found = shape.find(f"{P}spPr/{A}xfrm")
    if found is None and shape.find(f"{P}xfrm") is not None:
        found = copy.deepcopy(shape.find(f"{P}xfrm"))
        found.tag = A + "xfrm"
        return found
    if found is None:
        found = shape.find(f".//{A}xfrm")
    return copy.deepcopy(found) if found is not None else None


class _Cleaner:
    """Nettoyage d'une diapositive, d'une disposition, d'un masque ou de notes / cleaning of one slide-like part."""

    def __init__(self, counts: Counter, lang: str) -> None:
        self.counts = counts
        self.lang = "en" if lang == "en" else "fr"

    def text_box(self, old: etree._Element, kind: str) -> etree._Element:
        """Zone de texte de remplacement à la place d'une forme retirée, même identifiant / placeholder text box."""
        nv = old.find(f".//{P}cNvPr")
        shape_id = nv.get("id", "0") if nv is not None else "0"
        sp = etree.fromstring(
            f'<p:sp xmlns:p="{P_NS}" xmlns:a="{A_NS}"><p:nvSpPr><p:cNvPr id="{shape_id}" '
            f'name="{_SHAPE_NAMES[self.lang]} {shape_id}"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr><p:spPr>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:solidFill><a:srgbClr val="EEEEEE"/></a:solidFill>'
            '</p:spPr><p:txBody><a:bodyPr anchor="ctr" wrap="square"/><a:lstStyle/><a:p><a:pPr algn="ctr"/><a:r>'
            f'<a:rPr lang="{"en-GB" if self.lang == "en" else "fr-FR"}" dirty="0"/><a:t></a:t></a:r></a:p>'
            '</p:txBody></p:sp>')
        sp.find(f".//{A}t").text = align.placeholder_text(kind, self.lang)
        ph = old.find(f"./*/{P}nvPr/{P}ph")
        if ph is not None:  # garde la place du gabarit / keeps the layout slot
            sp.find(f"{P}nvSpPr/{P}nvPr").append(copy.deepcopy(ph))
        xfrm = _xfrm(old)
        if xfrm is None and ph is None:
            xfrm = etree.fromstring(_DEFAULT_XFRM)
        if xfrm is not None:
            sp.find(f"{P}spPr").insert(0, xfrm)
        sp.tail = old.tail
        return sp

    def clean(self, root: etree._Element, *, master: bool) -> None:
        self.inline_alternates(root)
        for tree in list(root.iter(P + "spTree")):
            for shape in list(tree.iter(*_SHAPES)):
                if shape.getparent() is None or shape.getparent().tag not in (P + "spTree", P + "grpSp"):
                    continue
                nv = _cnvpr(shape)
                if nv is not None and nv.get("hidden") in ("1", "true"):
                    _remove(shape)
                    self.counts["hidden"] += 1
                    continue
                kind: str | None = None
                if shape.tag == P + "pic":
                    kind = "image"
                elif shape.tag in (MC + "AlternateContent", P + "contentPart"):
                    kind = "object"
                elif shape.tag == P + "graphicFrame":
                    kind = _graphic_kind(shape)
                if kind is None:
                    continue
                self.counts[align.PLACEHOLDER_COUNT.get(kind, "objects")] += 1
                if master:  # aucun texte sur un masque : la forme part seulement / no text on a master: removed
                    _remove(shape)
                else:
                    shape.getparent().replace(shape, self.text_box(shape, kind))
        shapes = list(root.iter(P + "cNvPr"))
        top = max((int(v) for nv in shapes if (v := nv.get("id") or "").isdigit()), default=0)
        seen: set[str] = set()
        for nv in shapes:  # identifiants uniques (des fichiers réels en répètent) / unique ids (real files repeat some)
            value = nv.get("id") or ""
            if value in seen or not value.isdigit():
                top += 1
                value = str(top)
                nv.set("id", value)
            seen.add(value)
            for k in ("descr", "title"):
                nv.attrib.pop(k, None)
            nv.set("name", f"{_SHAPE_NAMES[self.lang]} {value}")
        for el in list(root.iter(*_LINKS)):
            self.counts["links"] += 1
            _remove(el)
        for el in list(root.iter(*_SLIDE_REMOVE, *_MEDIA)):
            _remove(el)
        # Fond en image d'une diapositive, d'une disposition ou d'un masque : le remplissage du fond est exigé par la
        # norme (sans lui PowerPoint refuse le fichier), l'image devient la couleur de fond du thème. Picture
        # background: the standard requires a fill there (PowerPoint refuses the file without one), the picture
        # becomes the theme's background colour.
        for fill in list(root.iter(A + "blipFill")):
            parent = fill.getparent()
            if parent is not None and parent.tag == P + "bgPr":
                solid = etree.Element(A + "solidFill")
                etree.SubElement(solid, A + "schemeClr", val="bg1")
                solid.tail = fill.tail
                parent.replace(fill, solid)
                self.counts["images"] += 1
        for el in list(root.iter(A + "blipFill", A + "buBlip")):  # remplissage ou puce en image / picture fill
            if el.getparent() is not None:
                self.counts["images"] += 1
                _remove(el)
        csld = root.find(P + "cSld")
        if csld is not None:
            csld.attrib.pop("name", None)
            bg = csld.find(P + "bg")
            if bg is not None and any(k.startswith(R) for el in bg.iter() for k in el.attrib):
                csld.remove(bg)  # fond en image / picture background
        if root.tag in (P + "sldLayout",):
            root.attrib.pop("matchingName", None)
        if master:
            # Texte des dispositions et masques, jamais lu : vidé ; le texte d'une forme ajoutée (hors espace réservé,
            # dont le texte n'est qu'une invite du modèle) est compté. Layout and master text, never read: emptied;
            # the text of an added shape (not a placeholder, whose text is only a template prompt) is counted.
            for p in root.iter(A + "p"):
                emptied = False
                for t in p.iter(A + "t"):
                    if _kept_field(t):
                        t.text = _neutral(t)
                    elif t.text:
                        emptied = emptied or align.has_key(t.text)
                        t.text = ""
                if emptied and not _in_placeholder(p):
                    self.counts["unread_text"] += 1

    def inline_alternates(self, root: etree._Element) -> None:
        """Contenu alternatif hors de l'arbre des formes : dans un paragraphe (équation), un texte de remplacement ;
        ailleurs (transition), gardé s'il ne porte aucun texte, sinon retiré / alternate content outside the shape
        tree: inside a paragraph (equation) a placeholder run; elsewhere kept only when it holds no text."""
        for ac in list(root.iter(MC + "AlternateContent")):
            parent = ac.getparent()
            if parent is None or parent.tag in (P + "spTree", P + "grpSp"):
                continue
            if parent.tag == A + "p":
                kind = "math" if any(local_name(e.tag) in ("m", "oMath", "oMathPara") for e in ac.iter()
                                     if isinstance(e.tag, str)) else "object"
                self.counts[align.PLACEHOLDER_COUNT[kind]] += 1
                run = etree.Element(A + "r")
                etree.SubElement(run, A + "rPr", lang="en-GB" if self.lang == "en" else "fr-FR")
                etree.SubElement(run, A + "t").text = align.placeholder_text(kind, self.lang)
                run.tail = ac.tail
                parent.replace(ac, run)
                continue
            # Ailleurs (transition…) : la branche de repli, dans les espaces de noms de base, si elle ne porte aucun
            # texte ; sinon rien. Elsewhere (transition…): the fallback branch, in the base namespaces, when it holds
            # no text; otherwise nothing.
            fallback = ac.find(MC + "Fallback")
            if fallback is not None and not any(el.tag == A + "t" for el in fallback.iter()):
                idx = parent.index(ac)
                for i, child in enumerate(list(fallback)):
                    parent.insert(idx + i, child)
            _remove(ac)

    def notes(self, root: etree._Element) -> None:
        """Notes : seul le corps des notes est lu par le convertisseur ; le texte des autres formes est vidé (sauf
        numéro et date) / notes: only the notes body is read; other shapes' text is emptied (except fields)."""
        body = _notes_body(root)
        for t in root.iter(A + "t"):
            if body is not None and _inside(t, body):
                continue
            if _kept_field(t):
                t.text = _neutral(t)
            elif t.text:
                if align.has_key(t.text):
                    self.counts["unread_text"] += 1
                t.text = ""


def _kept_field(t: etree._Element) -> bool:
    parent = t.getparent()
    return (parent is not None and parent.tag == A + "fld"
            and (parent.get("type") or "").lower().startswith(_KEPT_FIELDS))


def _neutral(t: etree._Element) -> str:
    """Texte neutre d'un champ gardé : « ‹#› » pour un numéro de diapositive, vide pour une date / neutral text of a
    kept field."""
    kind = (t.getparent().get("type") or "").lower()
    return next((text for prefix, text in _NEUTRAL_FIELD.items() if kind.startswith(prefix)), "")


def _in_placeholder(el: etree._Element) -> bool:
    for up in el.iterancestors(P + "sp"):
        return up.find(f"{P}nvSpPr/{P}nvPr/{P}ph") is not None
    return False


def _attached(el: etree._Element, root: etree._Element) -> bool:
    top = el
    while top.getparent() is not None:
        top = top.getparent()
    return top is root


def keep_list(root: etree._Element, counts: Counter) -> None:
    """Liste de garde d'une partie : éléments hors PresentationML et DrawingML retirés avec leur contenu, attributs
    d'un autre espace de noms et nom de signet retirés, texte retiré de tout élément hors TEXT_ELEMENTS ; un texte
    retiré est compté (unread_text) / keep-list of one part; removed text is counted."""
    for el in list(root.iter()):
        if not isinstance(el.tag, str):
            if el.getparent() is not None:
                _remove(el)
            continue
        if el is not root and not _attached(el, root):
            continue
        if el is not root and ns_of(el.tag) not in KEPT_NS:
            if any(align.has_key(t) for t in el.itertext()) or align.has_key(el.tail or ""):
                counts["unread_text"] += 1
            _remove(el)  # sa queue part avec lui / its tail goes with it
            continue
        for k in list(el.attrib):
            if not _attr_kept(el.tag, k):
                if not ns_of(k) and k not in _DROPPED_ATTRS and re.search(r"[^\W\d_]{3,}", el.attrib[k]):
                    counts["unread_text"] += 1
                del el.attrib[k]
        counts["unread_text"] += fix_typed_values(el)
        if el.tag == A + "buChar" and len(el.get("char") or "") > 2:
            if re.search(r"[^\W\d_]{2,}", el.get("char") or ""):
                counts["unread_text"] += 1
            el.set("char", BULLET)  # une puce est un caractère / a bullet is one character
        if el.tag == A + "tableStyleId" and not _GUID_RE.fullmatch((el.text or "").strip()):
            if align.has_key(el.text or ""):
                counts["unread_text"] += 1
            _remove(el)  # style de tableau : un GUID, sinon le style par défaut / table style: a GUID, else default
            continue
        if el.text and el.text.strip() and el.tag not in TEXT_ELEMENTS:
            if align.has_key(el.text):
                counts["unread_text"] += 1
            el.text = None
        if el.tail and el.tail.strip():
            if align.has_key(el.tail):
                counts["unread_text"] += 1
            el.tail = None


def _attr_kept(tag: str, key: str) -> bool:
    """Attribut gardé : espace de noms gardé, jamais le nom de signet ; pour un élément de texte DrawingML, les seuls
    attributs de la norme / kept attribute: kept namespace, never the bookmark name; for a DrawingML text element,
    the standard's attributes only."""
    if ns_of(key) not in KEPT_ATTR_NS or key in _DROPPED_ATTRS:
        return False
    allowed = _TEXT_ATTRS.get(tag)
    return allowed is None or bool(ns_of(key)) or key in allowed


def keep_list_problem(root: etree._Element) -> bool:
    """Vrai si la partie sort de la liste de garde (contrôle de structure) / true when the part breaks the keep-list."""
    if ns_problem(root, CANON_NS):
        return True
    for el in root.iter():
        if not isinstance(el.tag, str) or ns_of(el.tag) not in KEPT_NS:
            return True
        if any(not _attr_kept(el.tag, k) for k in el.attrib) or typed_value_problem(el):
            return True
        if (el.text and el.text.strip() and el.tag not in TEXT_ELEMENTS) or (el.tail and el.tail.strip()):
            return True
        if el.tag in _LINKS or (el.tag == P + "cNvPr" and ("descr" in el.attrib or "title" in el.attrib)):
            return True
        if el.tag == A + "buChar" and len(el.get("char") or "") > 2:
            return True
        if el.tag == A + "tableStyleId" and not _GUID_RE.fullmatch((el.text or "").strip()):
            return True
        if el.tag in (A + "theme", A + "clrScheme", A + "fontScheme", A + "fmtScheme") \
                and el.get("name") not in (None, "Office"):
            return True
        if el.tag == P + "bgPr" and not any(child.tag in _FILLS for child in el):
            return True  # fond sans remplissage : PowerPoint refuse le fichier / background without fill: refused
    return False


_FILLS = frozenset(A + n for n in ("noFill", "solidFill", "gradFill", "blipFill", "pattFill", "grpFill"))


def _inside(el: etree._Element, ancestor: etree._Element) -> bool:
    up = el.getparent()
    while up is not None:
        if up is ancestor:
            return True
        up = up.getparent()
    return False


def _notes_body(root: etree._Element) -> etree._Element | None:
    """Forme du corps des notes (comme python-pptx : premier espace réservé de type « body ») / the notes body."""
    for sp in root.iter(P + "sp"):
        ph = sp.find(f"{P}nvSpPr/{P}nvPr/{P}ph")
        if ph is not None and ph.get("type") == "body":
            return sp
    return None


def _clean_presentation(root: etree._Element, hidden_ids: set[str], counts: Counter) -> None:
    """Présentation : enfants d'après _PRES_KEEP ; les noms de sections et de diaporamas personnalisés, jamais lus,
    partent et sont comptés (unread_text) / presentation: children by the keep-list; section and custom-show names,
    never read, go and are counted."""
    named = [el for el in root.iter() if isinstance(el.tag, str) and local_name(el.tag) in ("section", "custShow")
             and (el.get("name") or "").strip()]
    counts["unread_text"] += len(named)
    for el in list(root):
        if el.tag not in _PRES_KEEP:
            root.remove(el)
    for el in list(root.iter(*_PRES_REMOVE)):
        _remove(el)
    lst = root.find(P + "sldIdLst")
    for sid in list(lst if lst is not None else []):
        if sid.get(R + "id") in hidden_ids:
            lst.remove(sid)


def _clean_props(root: etree._Element) -> None:
    keep = _PROPS_KEEP.get(root.tag)
    for el in list(root):
        if keep is not None and el.tag not in keep:
            root.remove(el)
    for el in list(root.iter(P + "extLst", P + "custShow", P + "outlineViewPr", P + "custDataLst")):
        _remove(el)


def _clean_theme(root: etree._Element, had_rels: bool) -> None:
    for el in list(root.iter(A + "extLst")):
        _remove(el)
    clean_theme_names(root)  # noms du thème : « Office » / theme names: "Office"
    if had_rels:  # remplissages en image du thème → couleur unie / picture fills of the theme → solid colour
        for fill in list(root.iter(A + "blipFill")):
            solid = etree.Element(A + "solidFill")
            etree.SubElement(solid, A + "schemeClr", val="phClr")
            solid.tail = fill.tail
            fill.getparent().replace(fill, solid)


# --- Morceaux de texte / text pieces -----------------------------------------------------------------------------

def _paragraph_piece(p: etree._Element) -> list[align.Piece]:
    out: list[align.Piece] = []
    cur: align.Piece = []
    for el in p:
        if el.tag in (A + "r", A + "fld"):
            t = el.find(A + "t")
            if t is None:
                continue
            if (t.text or "") in align.PLACEHOLDER_TEXTS:
                if cur:
                    out.append(cur)
                cur = []
                continue
            cur.append((t, t.text or ""))
        elif el.tag == A + "br":
            cur.append((None, " "))
    if cur:
        out.append(cur)
    return out


def story_pieces(root: etree._Element) -> Iterator[align.Piece]:
    """Morceaux de texte d'une diapositive ou de notes, dans l'ordre : les a:t d'un a:p / text pieces of a slide."""
    for p in root.iter(A + "p"):
        yield from _paragraph_piece(p)


# --- Paquet / package --------------------------------------------------------------------------------------------

class _Deck:
    """Présentation lue, nettoyée et réécrite d'après la liste des parties gardées / deck read, cleaned, rewritten."""

    def __init__(self, pkg: Package) -> None:
        self.pkg = pkg
        self.counts: Counter = Counter()
        rels = read_rels(pkg, "")
        main = next((r for r in rels if r["short"] == "officeDocument" and not r["external"]
                     and r["type"].startswith(_OFFICE_REL)), None)
        if main is None or not pkg.has(main["target"]):
            raise SamefmtError("file_kind_mismatch")
        if pkg.content_type()(main["target"]) not in MAIN_TYPES:
            raise SamefmtError("file_kind_mismatch")
        self.main_src = main["target"]
        self.pres = pkg.xml(self.main_src)
        if self.pres is None or self.pres.tag != P + "presentation":
            raise SamefmtError("file_kind_mismatch")
        if any(n.lower().endswith("vbaproject.bin") for n in pkg.names):
            self.counts["macros"] += 1
        self.parts: dict[str, tuple[str, etree._Element]] = {}  # source → (sorte, racine) / source → (kind, root)
        self.names: dict[str, str] = {}  # source → nom canonique / source → canonical name
        self.rels: dict[str, list[dict]] = {}  # source → relations gardées / kept relationships
        self.theme_rels: set[str] = set()
        self.hidden_ids: set[str] = set()
        self._load()

    def _load(self) -> None:
        pkg = self.pkg
        pres_rels = [r for r in read_rels(pkg, self.main_src) if not r["external"]]
        by_id = {r["id"]: r for r in pres_rels}
        order: list[str] = []
        lst = self.pres.find(P + "sldIdLst")
        for sid in list(lst if lst is not None else []):
            rel = by_id.get(sid.get(R + "id") or "")
            if rel is None or rel["short"] != "slide" or not pkg.has(rel["target"]):
                raise SamefmtError("file_unreadable")
            root = pkg.xml(rel["target"])
            if root is None or root.tag != P + "sld":
                raise SamefmtError("file_unreadable")
            if root.get("show") in ("0", "false"):
                self.hidden_ids.add(rel["id"])
                self.counts["hidden"] += 1
                continue
            if rel["target"] not in order:
                order.append(rel["target"])
        counters: Counter = Counter()
        for target in order:
            counters["slide"] += 1
            self.names[target] = _KINDS["slide"][0].format(n=counters["slide"])
        todo: list[tuple[str, str]] = [(self.main_src, "presentation")]
        seen: set[str] = set()
        while todo:
            part, kind = todo.pop(0)
            if part in seen:
                continue
            seen.add(part)
            if part == self.main_src:
                root = self.pres
            else:
                root = pkg.xml(part)
                if root is None or root.tag != _KINDS[kind][2]:
                    raise SamefmtError("file_unreadable")
                self.parts[part] = (kind, root)
                if part not in self.names and kind != "notesSlide":  # notes : d'après leur diapositive / by slide
                    counters[kind] += 1
                    self.names[part] = _KINDS[kind][0].format(n=counters[kind])
            follow = _FOLLOW.get(kind, frozenset())
            sub = [r for r in read_rels(pkg, part) if not r["external"]]
            if kind == "theme":
                if sub:
                    self.theme_rels.add(part)
                self.rels[part] = []
                continue
            if kind == "slide":  # commentaires (anciens et modernes) laissés de côté : comptés / comments: counted
                for rel in sub:
                    if rel["short"] == "comments" and pkg.has(rel["target"]):
                        cm = pkg.xml(rel["target"])
                        self.counts["comments"] += sum(1 for c in (cm if cm is not None else [])
                                                       if local_name(c.tag) == "cm")
            kept: list[dict] = []
            for rel in sub:
                short = rel["short"]
                if short not in follow or not pkg.has(rel["target"]):
                    continue
                # Une diapositive retirée (masquée) n'a pas de nom ; jamais comparer l'identifiant d'une relation des
                # notes à ceux de la présentation / a removed slide has no name; never compare a notes relationship
                # id with the presentation's.
                if short == "slide" and rel["target"] not in self.names:
                    continue
                kept.append(rel)
                todo.append((rel["target"], short))
            self.rels[part] = kept
        # Notes : nommées d'après leur diapositive ; celles d'une diapositive retirée partent / notes named after
        # their slide; those of a removed slide go.
        for slide_src, slide_name in list(self.names.items()):
            if self.parts.get(slide_src, ("",))[0] != "slide":
                continue
            n = slide_name.rsplit("slide", 1)[-1].split(".")[0]
            for rel in self.rels.get(slide_src, []):
                if rel["short"] == "notesSlide":
                    self.names[rel["target"]] = _KINDS["notesSlide"][0].format(n=n)
        for part in [p for p, (kind, _r) in self.parts.items() if kind == "notesSlide" and p not in self.names]:
            del self.parts[part]
        for part, rels in self.rels.items():
            self.rels[part] = [r for r in rels if r["target"] in self.names]

    def slides(self) -> list[tuple[str, str, etree._Element]]:
        """(source, nom canonique, racine) des diapositives puis de leurs notes, dans l'ordre de la présentation /
        slides then their notes, in presentation order."""
        out: list[tuple[str, str, etree._Element]] = []
        slides = sorted(((s, self.names[s]) for s, (k, _r) in self.parts.items() if k == "slide"),
                        key=lambda x: int(x[1].rsplit("slide", 1)[-1].split(".")[0]))
        for src, name in slides:
            out.append((src, name, self.parts[src][1]))
            for rel in self.rels.get(src, []):
                if rel["short"] == "notesSlide" and rel["target"] in self.parts:
                    out.append((rel["target"], self.names[rel["target"]], self.parts[rel["target"]][1]))
        return out

    def clean(self, lang: str) -> None:
        cleaner = _Cleaner(self.counts, lang)
        _clean_presentation(self.pres, self.hidden_ids, self.counts)
        keep_list(self.pres, self.counts)
        for part, (kind, root) in self.parts.items():
            if kind in ("slide", "notesSlide"):
                cleaner.clean(root, master=False)
                if kind == "notesSlide":
                    cleaner.notes(root)
            elif kind in _MASTERS:
                cleaner.clean(root, master=True)
            elif kind in ("presProps", "viewProps"):
                _clean_props(root)
            elif kind == "theme":
                _clean_theme(root, part in self.theme_rels)
            keep_list(root, self.counts)

    def write(self) -> bytes:
        types: dict[str, str] = {OUT_MAIN: OUT_MAIN_TYPE}
        parts: dict[str, bytes] = {}
        rels_out: dict[str, bytes] = {}
        for src in [self.main_src, *self.parts]:
            root = self.pres if src == self.main_src else self.parts[src][1]
            name = OUT_MAIN if src == self.main_src else self.names[src]
            ids: dict[str, str] = {}
            rels: list[dict] = []
            for rel in self.rels.get(src, []):
                new_id = f"rId{len(rels) + 1}"
                ids[rel["id"]] = new_id
                rels.append({"id": new_id, "type": _OFFICE_REL + rel["short"], "target": self.names[rel["target"]],
                             "external": False})
            for el in root.iter():
                if not isinstance(el.tag, str):
                    continue
                for k in [k for k in el.attrib if k.startswith(R)]:
                    if el.attrib[k] not in ids:
                        raise SamefmtError("file_structure")
                    el.set(k, ids[el.attrib[k]])
            if src != self.main_src:
                types[name] = _KINDS[self.parts[src][0]][1]
            parts[name] = canonical_xml(root, CANON_NS)
            if rels:
                rels_out[rels_name(name)] = rels_xml(name, rels)
        entries: list[tuple[str, bytes, bool]] = [
            ("[Content_Types].xml", content_types_xml(types), False),
            ("_rels/.rels", rels_xml("", [{"id": "rId1", "type": _OFFICE_REL + "officeDocument",
                                           "target": OUT_MAIN, "external": False}]), False),
            (OUT_MAIN, parts.pop(OUT_MAIN), False),
        ]
        if rels_name(OUT_MAIN) in rels_out:
            entries.append((rels_name(OUT_MAIN), rels_out.pop(rels_name(OUT_MAIN)), False))
        merged = {**parts, **rels_out}
        entries.extend((name, merged[name], False) for name in sorted(merged))
        return write_zip(entries)


# --- Protocole de famille / family protocol ----------------------------------------------------------------------

def protect(data: bytes | None, job: ProtectJob) -> Written:
    """Présentation protégée : nettoyée d'après la liste des parties gardées, masques du moteur reportés par
    alignement sur les diapositives et les notes, unités ancrées dans protected_md / protected deck."""
    if not data:
        raise SamefmtError("file_unreadable")
    deck = _Deck(open_package(data))
    deck.clean(job.lang)
    transfer = align.Transfer(job.source_md, job.protected_md, job.spans)
    units: list[Unit] = []
    stories: list[str] = []
    kept: set[etree._Element] = set()  # les éléments eux-mêmes, jamais id() / the elements, never id()
    read: set[etree._Element] = set()  # éléments de tous les morceaux lus / elements of every read piece
    for _src, name, root in deck.slides():
        stories.append(name)
        n = 0
        body = _notes_body(root) if root.tag == P + "notes" else None
        for piece in list(story_pieces(root)):
            if root.tag == P + "notes" and not _in_body(piece, body):
                continue  # vidé par le nettoyage des notes / emptied by the notes cleaning
            read.update(slot for slot, _c in piece if slot is not None)
            anchors = transfer.place(piece)
            if anchors is None:
                continue
            units.append(Unit(name, f"p{n}", anchors))
            n += 1
            kept.update(slot for slot, _c in piece if slot is not None)
    deck.counts["unread_text"] += transfer.unread
    # Texte hors de tout morceau gardé : vidé, sauf la ponctuation seule d'un morceau lu (symboles compris : vidés) /
    # text outside kept pieces: emptied, except punctuation alone in a read piece (symbols included: emptied).
    for _src, _name, root in deck.slides():
        for t in root.iter(A + "t"):
            text = t.text or ""
            if t in kept or text in align.PLACEHOLDER_TEXTS or _kept_field(t) or not text.strip() \
                    or (t in read and not align.is_unit_text(text)):
                continue
            t.text = ""
            deck.counts["unread_text"] += 1
    # Polices dont le nom montre une valeur masquée : remplacées (Calibri), comptées avec les propriétés / fonts whose
    # name shows a masked value: replaced, counted with the properties.
    roots = [deck.pres, *(root for _kind, root in deck.parts.values())]
    deck.counts["properties"] += replace_fonts(roots, list(job.values), job.protected_md)
    out = deck.write()
    removed = {k: int(v) for k, v in deck.counts.items() if v}
    removed["properties"] = removed.get("properties", 0) + 1
    return Written(out, units, removed, {"stories": stories})


def _in_body(piece: align.Piece, body: etree._Element | None) -> bool:
    if body is None:
        return False
    return all(slot is None or _inside(slot, body) for slot, _c in piece)


def _units(pkg: Package, meta: dict) -> Iterator[tuple[str, str, align.Piece, etree._Element]]:
    names = meta.get("stories") if isinstance(meta, dict) else None
    if not (isinstance(names, list) and all(isinstance(n, str) for n in names)):
        raise SamefmtError("file_unchecked_text")
    for name in names:
        root = pkg.xml(name)
        if root is None:
            raise SamefmtError("file_unchecked_text")
        body = _notes_body(root) if root.tag == P + "notes" else None
        n = 0
        for piece in list(story_pieces(root)):
            if root.tag == P + "notes" and not _in_body(piece, body):
                continue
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
    """Identité : le texte d'une unité est celui que protected_md montre / identity."""
    return text


def rewrite(data: bytes, target: Target, meta: dict, edits: dict[str, Edit]) -> bytes:
    """Écrit les modifications (unit_id → Edit) en gardant la mise en forme de chaque course / writes the edits."""
    pkg = open_package(data)
    changed: dict[str, etree._Element] = {}
    for name, key, piece, root in _units(pkg, meta):
        edit = edits.get(unit_id(name, key))
        if edit is None:
            continue
        if align.piece_text(piece) != edit.base:
            raise SamefmtError("file_unchecked_text")
        align.rewrite_piece(piece, list(edit.repl))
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


def _story_unit(root: etree._Element, piece: align.Piece) -> bool:
    """Morceau lu : partout dans une diapositive, dans le corps seulement pour des notes / a read piece."""
    return root.tag != P + "notes" or _in_body(piece, _notes_body(root))


_PLUMBING = Plumbing(
    re.compile(r"/?(?:\.\./)?(?:ppt/)?(?:(?:slides|slideLayouts|slideMasters|notesSlides|notesMasters|theme)/)?"
               r"(?:presentation|presProps|viewProps|tableStyles|slide|slideLayout|slideMaster|notesSlide|notesMaster"
               r"|theme)\d{0,4}\.xml"),
    frozenset({c for _n, c, _r in _KINDS.values()} | {OUT_MAIN_TYPE, RELS_CT, "application/xml"}),
    frozenset({_OFFICE_REL + k for k in (*_KINDS, "officeDocument")}), CANON_NS,
    frozenset({"http://schemas.openxmlformats.org/drawingml/2006/table"}))


def free_texts(data: bytes, target: Target) -> list[str]:
    """Textes hors unités de chaque partie gardée : chaque nœud de texte hors unité et chaque valeur d'attribut, sauf
    les mots que la norme écrit elle-même (docx.swept_attribute) / non-unit texts: every text node outside the units
    and every attribute value except the standard's own words."""
    return ooxml_texts(data, story_pieces, frozenset({P + "sld", P + "notes"}), None, _story_unit)


def final_texts(data: bytes, target: Target) -> list[str]:
    """free_texts sans l'aiguillage canonique du paquet (balayage des extraits de la version finale) / free_texts
    without the canonical package plumbing (sweep of the final version's excerpts)."""
    return ooxml_texts(data, story_pieces, frozenset({P + "sld", P + "notes"}), _PLUMBING, _story_unit)


def check_structure(data: bytes, target: Target) -> None:
    """Contrôles OPC communs, identifiants de forme uniques par diapositive, chaque diapositive avec sa disposition,
    chaque disposition avec son masque ; lève SamefmtError("file_structure") / structure checks."""
    try:
        pkg = open_package(data)
        names = check_opc(pkg, OUT_MAIN_TYPE)
        for name in names:
            if not (name.startswith("ppt/") and name.endswith(".xml")) or "/_rels/" in name:
                continue
            root = pkg.xml(name)
            if root is None or keep_list_problem(root):  # élément, attribut ou texte hors liste / off the keep-list
                raise SamefmtError("file_structure")
            if root.tag == P + "presentation" and any(el.tag not in _PRES_KEEP for el in root):
                raise SamefmtError("file_structure")
            if root.tag in _PROPS_KEEP and any(el.tag not in _PROPS_KEEP[root.tag] for el in root):
                raise SamefmtError("file_structure")
            if root.tag in (P + "sldLayout", P + "sldMaster", P + "notesMaster") and any(
                    t.text and not (_kept_field(t) and t.text == _neutral(t)) for t in root.iter(A + "t")):
                raise SamefmtError("file_structure")  # texte de modèle resté / template text left
            if root.tag == P + "notes":
                body = _notes_body(root)
                if any(t.text and not (body is not None and _inside(t, body))
                       and not (_kept_field(t) and t.text == _neutral(t)) for t in root.iter(A + "t")):
                    raise SamefmtError("file_structure")  # texte des notes hors du corps / notes text off the body
            if root.tag in (P + "sld", P + "sldLayout", P + "sldMaster", P + "notes", P + "notesMaster"):
                ids = [el.get("id") for el in root.iter(P + "cNvPr")]
                if len(ids) != len(set(ids)):
                    raise SamefmtError("file_structure")
            needs = {P + "sld": "slideLayout", P + "sldLayout": "slideMaster", P + "notes": "notesMaster"}
            if root.tag in needs and not any(r["short"] == needs[root.tag] for r in read_rels(pkg, name)):
                raise SamefmtError("file_structure")
    except SamefmtError as exc:
        if exc.code == "file_structure":
            raise
        raise SamefmtError("file_structure") from None


__all__ = ["KEPT_NS", "MAIN_TYPES", "OUT_MAIN_TYPE", "TEXT_ELEMENTS", "check_structure", "free_texts", "keep_list",
           "protect", "read_units", "render_unit", "rewrite", "story_pieces"]
