"""Enveloppe du moteur GDPRGuardian (premier niveau) / GDPRGuardian engine wrapper (first level).

Le moteur déterministe masque les identifiants directs (`[PERSONNE_1]`, `[NIR_1]`…). Ce module :
- garde une instance `Anonymizer` par configuration (la première coûte ≈ 700 ms, les suivantes ≈ 3 ms) ;
- convertit les documents à partir d’OCTETS seulement (un `Path` serait masqué comme du texte !) dans le bac à sable
  du moteur (processus enfant) ; les tableurs passent par `anonymize_document` (identifiants déjà masqués, sans
  positions) ;
- relie chaque zone détectée à la balise produite, pour la vue « Original » ;
- donne une description en clair de chaque balise (`TAG_DESCRIPTIONS`).
The deterministic engine masks direct identifiers. This module keeps one `Anonymizer` per configuration, converts
documents from BYTES only inside the engine's sandbox (child process), routes spreadsheets through
`anonymize_document` (identifiers already masked, no offsets), links each detected span to the tag it produced (for the
"Original" view) and gives a plain-language description of each tag.

Aucune donnée du document n'est journalisée ; les messages d’erreur du moteur sont sûrs (ils ne citent rien).
No document data is logged; the engine's error messages are safe (they quote nothing).
"""

from __future__ import annotations

import bisect
import codecs
import logging
import platform
import re
import threading
import time
import unicodedata
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import PurePath, PureWindowsPath
from typing import TYPE_CHECKING, Any

from . import taxonomy
from .settings import Settings, load_settings

if TYPE_CHECKING:  # import paresseux : `gdprguardian` coûte ≈ 0,4 s / lazy import: costs ≈ 0.4 s
    from gdprguardian import Anonymizer

log = logging.getLogger("gardien.engine")

TAG_RE = re.compile(r"\[([A-Z][A-Z0-9_]*[A-Z0-9])_([1-9][0-9]{0,6})\]")
MAX_BYTES = 50 * 1024 * 1024
CONVERT_TIMEOUT_S = 300.0
SPREADSHEET_EXTENSIONS = frozenset({".xlsx", ".xlsm", ".xls", ".xlsb", ".ods", ".ots", ".csv", ".tsv"})
# .doc, .dot, .ppt, .pps, .pot : lus d'après leur contenu (RTF ou HTML enregistré sous ce nom) ; un vrai binaire
# Office 97-2003 est refusé (addendum A2). Read by content (RTF or HTML saved under that name); a real Office 97-2003
# binary is refused.
LEGACY_EXTENSIONS = frozenset({".doc", ".dot", ".ppt", ".pps", ".pot"})
DOCUMENT_EXTENSIONS = frozenset({
    ".pdf", ".docx", ".docm", ".dotx", ".dotm", ".pptx", ".pptm", ".ppsx", ".potx", ".odt", ".ott", ".fodt", ".odp",
    ".otp", ".fodp", ".odg", ".otg", ".rtf", ".html", ".htm", ".xhtml", ".eml", ".mht", ".mhtml", ".msg", ".txt",
    ".text", ".md", ".markdown", *LEGACY_EXTENSIONS,
})
SUPPORTED_EXTENSIONS = DOCUMENT_EXTENSIONS | SPREADSHEET_EXTENSIONS
XML_SPREADSHEET_EXTENSIONS = frozenset({".fods"})  # toujours refusés, avec un message clair / always refused, clearly

NNBSP = chr(0x202F)  # espace fine insécable (typographie française) / narrow no-break space (French typography)
TABULAR_WARNING = (
    f"Tableur{NNBSP}: identifiants masqués cellule par cellule{NNBSP}; la vue «{NNBSP}Original{NNBSP}» n’existe pas "
    "pour ce format / Spreadsheet: identifiers masked cell by cell; the \"Original\" view does not exist for this "
    "format")
SPANS_WARNING = (
    f"Positions des identifiants incomplètes{NNBSP}: la vue «{NNBSP}Original{NNBSP}» ne relie pas toutes les "
    "balises / Identifier positions incomplete: the \"Original\" view does not link every tag")


# --- Notes de lecture du moteur, en clair / the engine's reading notes, in plain words ---------------------------
# Le moteur écrit ses notes pour des développeurs (« include_hidden=True pour les inclure », « valeurs en cache
# seulement ») ; l'écran Document et le rapport les montrent à tout le monde. Chaque note connue de GDPRGuardian 1.0.2
# est réécrite ici en une phrase claire « fr / en » ; une note inconnue passe telle quelle. Des comptes seulement,
# jamais de contenu du document, comme en amont. Les motifs reconnaissent le début de la note du moteur, jamais une
# phrase de cette table : la réécriture est idempotente.
# The engine writes its notes for developers; each known GDPRGuardian 1.0.2 note is rewritten here as a plain
# "fr / en" sentence, an unknown note passes through unchanged. Counts only, never document content. The patterns
# match the start of an engine note, never a sentence of this table, so rewriting is idempotent.
_NOT_IN_VERSION = "elles ne figurent pas dans la version protégée"
_EN_FORMATS = {"texte": "plain-text"}  # noms de formats du moteur en anglais / engine format names in English


def _fr_int(digits: str) -> str:
    """« 9000 » → « 9 000 » (espace fine insécable) / digit grouping, French style."""
    return f"{int(digits):,}".replace(",", NNBSP)
_ESSENTIEL_FR = ("les codes et longues suites de chiffres sans libellé, les adresses e-mail de service, les "
                 f"pseudonymes «{NNBSP}@…{NNBSP}» sans indice et les fins de numéros de téléphone")
_ESSENTIEL_EN = ("codes and long runs of digits without a label, shared e-mail addresses, '@' nicknames without a cue "
                 "and ends of phone numbers")


def _mode_note(m: re.Match[str]) -> str:
    """Mode personnalisé : catégories visibles en clair, avec leurs libellés / custom mode: visible categories."""
    from .settings import DISABLE_LABELS

    names = re.findall(r"([a-z_]+) \(", m[1])
    labels = [DISABLE_LABELS.get(n, {"fr": n, "en": n}) for n in names]
    fr = ", ".join(lab["fr"][0].lower() + lab["fr"][1:] for lab in labels)
    en = ", ".join(lab["en"][0].lower() + lab["en"][1:] for lab in labels)
    note_fr = f"Mode personnalisé{NNBSP}: restent visibles {fr}"
    note_en = f"Custom mode: still visible: {en}"
    if "personnes" in names:
        note_fr += f"{NNBSP}; attention, les noms de personnes ne sont pas masqués"
        note_en += "; warning: people's names are not masked"
    return f"{note_fr} / {note_en}"


_PLAIN_NOTES: tuple[tuple[re.Pattern[str], Any], ...] = (
    # Tableurs / spreadsheets
    (re.compile(r"(\d+) feuille\(s\) masquée\(s\) exclue\(s\)"),
     lambda m: f"Feuilles cachées non lues{NNBSP}: {m[1]}{NNBSP}; {_NOT_IN_VERSION} / Hidden sheets not read: {m[1]}; "
               "they are not in the protected version"),
    (re.compile(r"Feuilles masquées incluses"),
     lambda m: "Feuilles cachées lues et protégées comme les autres / Hidden sheets read and protected like the "
               "others"),
    (re.compile(r"Feuille\(s\) trop étendue\(s\) ignorée\(s\)"),
     lambda m: f"Feuilles trop grandes non lues{NNBSP}: {_NOT_IN_VERSION} / Sheets too large were not read: they are "
               "not in the protected version"),
    (re.compile(r"Feuille\(s\) illisible\(s\) ignorée\(s\)"),
     lambda m: f"Feuilles illisibles non lues{NNBSP}: {_NOT_IN_VERSION} / Unreadable sheets were not read: they are "
               "not in the protected version"),
    (re.compile(r"Ligne\(s\) de plus de 16"),
     lambda m: f"Lignes très longues coupées après 16{NNBSP}384 cellules{NNBSP}; la suite ne figure pas dans la "
               "version protégée / Very long rows cut after 16,384 cells; the rest is not in the protected version"),
    (re.compile(r"Limite de cellules atteinte"),
     lambda m: f"Tableur très grand{NNBSP}: une partie seulement des cellules a été lue{NNBSP}; le reste ne figure pas "
               "dans la version protégée / Very large spreadsheet: only part of the cells was read; the rest is not "
               "in the protected version"),
    (re.compile(r"Feuille n°(\d+) tronquée\s:\s(\d+) lignes sur (\d+)"),
     lambda m: f"Feuille {m[1]} lue en partie{NNBSP}: {_fr_int(m[2])} lignes sur {_fr_int(m[3])}{NNBSP}; les autres "
               f"ne figurent pas dans la version protégée / Sheet {m[1]} read in part: {int(m[2]):,} of "
               f"{int(m[3]):,} rows; the others are not in the protected version"),
    (re.compile(r"(\d+) numéro\(s\) de carte tronqué\(s\) par Excel"),
     lambda m: f"Numéros de carte bancaire tronqués par Excel (15 chiffres au plus){NNBSP}: {m[1]}, masqués d’après "
               f"le titre de leur colonne / Card numbers cut by Excel (15 digits at most): {m[1]}, masked from their "
               "column title"),
    (re.compile(r"Formules non évaluées"),
     lambda m: f"Formules{NNBSP}: la version protégée montre la dernière valeur enregistrée dans le fichier / "
               "Formulas: the protected version shows the last value saved in the file"),
    (re.compile(r"Auteur présent dans les propriétés du document"),
     lambda m: f"Nom de l’auteur enregistré dans le fichier{NNBSP}: il n’est pas repris / Author's name saved in the "
               "file: it is not carried over"),
    (re.compile(r"Système de dates 1904 détecté"),
     lambda m: "Dates du fichier comptées depuis 1904 (ancien réglage d’Excel pour Mac), prises en compte / File dates "
               "counted from 1904 (old Excel for Mac setting), taken into account"),
    # Documents
    (re.compile(r"Aucun texte extrait"),
     lambda m: "Aucun texte trouvé dans ce document (c’est peut-être une image ou un scan) / No text found in this "
               "document (it may be an image or a scan)"),
    (re.compile(r"Extension trompeuse\s:\sle contenu est au format (.+?) / "),
     lambda m: f"Le nom du fichier ne correspond pas à son contenu{NNBSP}: c’est un fichier {m[1]}, lu d’après son "
               f"contenu / The file name does not match its content: it is in {_EN_FORMATS.get(m[1], m[1])} "
               "format, read according to its content"),
    (re.compile(r"Courriel tronqué"),
     lambda m: f"Courriel avec trop de parties (pièces jointes){NNBSP}: la suite n’a pas été lue et ne figure pas dans "
               "la version protégée / E-mail with too many parts (attachments): the rest was not read and is not in "
               "the protected version"),
    (re.compile(r"Page PDF illisible ignorée"),
     lambda m: f"Pages du PDF illisibles{NNBSP}: {_NOT_IN_VERSION} / Unreadable PDF pages: they are not in the "
               "protected version"),
    (re.compile(r"(\d+) page\(s\) numérisée\(s\) sans couche texte"),
     lambda m: f"Pages scannées non lues{NNBSP}: {m[1]}. Leur texte est une image, que l’application ne lit "
               f"pas{NNBSP}; {_NOT_IN_VERSION} / Scanned pages not read: {m[1]}. Their text is an image, which the "
               "app does not read; they are not in the protected version"),
    (re.compile(r"Formulaire XFA"),
     lambda m: f"Formulaire PDF dynamique{NNBSP}: les valeurs saisies n’ont pas été lues et ne figurent pas dans la "
               "version protégée / Dynamic PDF form: the values typed in were not read and are not in the protected "
               "version"),
    (re.compile(r"Champs de formulaire illisibles"),
     lambda m: f"Certains champs du formulaire sont illisibles{NNBSP}: ils n’ont pas été lus et ne figurent pas dans "
               "la version protégée / Some form fields are unreadable: they were not read and are not in the protected "
               "version"),
    (re.compile(r"Tableau tronqué à (\d+) lignes"),
     lambda m: f"Tableau coupé après {_fr_int(m[1])} lignes{NNBSP}; la suite ne figure pas dans la version protégée / "
               f"Table cut after {int(m[1]):,} rows; the rest is not in the protected version"),
    (re.compile(r"Texte de mauvaise qualité \(OCR probable\)"),
     lambda m: f"Texte de mauvaise qualité (scan probable){NNBSP}: la détection est moins fiable, relisez le "
               "résultat / Low-quality text (probably a scan): detection is less reliable, check the result"),
    # Réglages du moteur / engine settings
    (re.compile(r"Mode essentiel\s:\srestent en clair"),
     lambda m: f"Mode essentiel{NNBSP}: restent visibles {_ESSENTIEL_FR} / Essential mode: still visible: "
               f"{_ESSENTIEL_EN}"),
    (re.compile(r"Mode personnalisé\s:\scatégories laissées en clair / categories left in clear: (.+)", re.S),
     _mode_note),
    (re.compile(r"Noms et adresses\s:\sdétectés par les lexiques français seulement"),
     lambda m: f"Noms et adresses{NNBSP}: sans la France parmi les pays choisis (Réglages), ils ne sont pas masqués / "
               "Names and addresses: without France among the chosen countries (Settings), they are not masked"),
)


def plain_note(note: Any) -> str:
    """Note de lecture du moteur en clair, « fr / en » (une note inconnue est rendue telle quelle) / an engine
    reading note in plain words, "fr / en" (an unknown note is returned unchanged)."""
    text = str(note).strip()
    for pattern, render in _PLAIN_NOTES:
        match = pattern.match(text)
        if match:
            return str(render(match))
    return text


class EngineError(Exception):
    """Erreur sûre à afficher (aucune donnée du document) / safe-to-display error (no document data)."""

    http_status = 422

    def __init__(self, code: str, message_fr: str, message_en: str) -> None:
        super().__init__(f"{message_fr} / {message_en}")
        self.code = code
        self.fr = message_fr
        self.en = message_en

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "fr": self.fr, "en": self.en}


def _split_bilingual(message: str, fallback_fr: str, fallback_en: str) -> tuple[str, str]:
    fr, sep, en = str(message).partition(" / ")
    fr, en = fr.strip(), en.strip()
    if not sep:
        return (fr or fallback_fr, fr or fallback_en)
    return (fr or fallback_fr, en or fallback_en)


def xml_spreadsheet_error() -> EngineError:
    """Classeur XML (Excel 2003, OpenDocument « plat ») : refusé avec la marche à suivre (addendum A2) / XML workbook
    refused with what to do."""
    return EngineError(
        "xml_spreadsheet",
        f"Classeur enregistré au format XML (Excel 2003 ou OpenDocument «{NNBSP}plat{NNBSP}»){NNBSP}: ouvrez-le dans "
        "Excel ou LibreOffice, enregistrez-le en .xlsx ou .ods, puis importez cette copie.",
        "Workbook saved as XML (Excel 2003 or flat OpenDocument): open it in Excel or LibreOffice, save it as .xlsx "
        "or .ods, then import that copy.")


def legacy_office_error(ext: str) -> EngineError:
    """Ancien binaire Word ou PowerPoint 97-2003 : refusé avec la marche à suivre (addendum A2) / old Word or
    PowerPoint 97-2003 binary refused with what to do."""
    if ext in (".ppt", ".pps", ".pot"):
        return EngineError(
            "legacy_office",
            f"Ancien format PowerPoint 97-2003 (.ppt){NNBSP}: ouvrez-le dans PowerPoint ou LibreOffice, enregistrez-le "
            "en .pptx ou .odp, puis importez cette copie.",
            "Old PowerPoint 97-2003 format (.ppt): open it in PowerPoint or LibreOffice, save it as .pptx or .odp, "
            "then import that copy.")
    return EngineError(
        "legacy_office",
        f"Ancien format Word 97-2003 (.doc){NNBSP}: ouvrez-le dans Word ou LibreOffice, enregistrez-le en .docx ou "
        ".odt, puis importez cette copie.",
        "Old Word 97-2003 format (.doc): open it in Word or LibreOffice, save it as .docx or .odt, then import that "
        "copy.")


# --- Aiguillage d'après le contenu (addendum A2) / routing by content -------------------------------------------
# Une page web ou un classeur Excel 2003 XML enregistré en .xls (export courant des logiciels métier), ou un ODS
# « plat » renommé .ods, passaient par le tableur comme du CSV : la version protégée montrait le balisage, le code
# <script> et les propriétés (auteur). Les premiers octets décident désormais, avant tout convertisseur.
# A web page or an Excel 2003 XML workbook saved as .xls, or a flat ODS renamed .ods, went through the spreadsheet
# route as CSV: the protected version showed the markup, <script> code and properties (author). The first bytes now
# decide, before any converter.
_OLE_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_ZIP_SIGNATURE = b"PK\x03\x04"
_ZIP_ONLY = frozenset({".xlsx", ".xlsm", ".xlsb", ".ods", ".ots"})
_MARKUP_CHECKED = frozenset({".xls", ".csv", ".tsv"}) | _ZIP_ONLY
_TEMPLATES = {".ots": ".ods", ".otg": ".odg"}  # modèles OpenDocument lus comme leur format / ODF templates
_SNIFF_BYTES = 64 * 1024
# Premier élément d'une page web, y compris les exports « vers Excel » des logiciels métier qui commencent par un bloc
# <style> (mso-number-format) ou une ligne de tableau. First element of a web page, including the business software
# "export to Excel" pages that start with a <style> block or a bare table row.
_HTML_START_RE = re.compile(r"<(?:!doctype\s+html|html|head|body|table|thead|tbody|tr|td|th|meta|title|style|link|"
                            r"script|div|span|p|br|font|b|i|u|center|h[1-6])\b")
_PROLOG_RE = re.compile(r"\s*(?:<\?.*?\?>|<!--.*?-->)", re.S)
# Archive web « page web à fichier unique » (MHTML) : en-têtes MIME, puis la page / single-file web page (MHTML).
_MHTML_RE = re.compile(r"(?:[a-z][a-z0-9-]*[ \t]*:[^\r\n]*\r?\n(?:[ \t][^\r\n]*\r?\n)*){0,30}"
                       r"mime-version[ \t]*:[ \t]*1\.0\b", re.I)
_FORMAT_LABELS = {".html": "HTML", ".rtf": "RTF", ".docx": "DOCX", ".pptx": "PPTX", ".ppsx": "PPSX",
                  ".potx": "POTX", ".mht": "MHTML"}
# Encodages qui demandent une copie en UTF-8 avant le convertisseur HTML (il lit l'UTF-32 comme du texte brut, balises
# comprises) / encodings copied to UTF-8 before the HTML converter (it reads UTF-32 as plain text, markup included).
_HTML_TRANSCODE = frozenset({"utf-32-le", "utf-32-be", "utf-16-le-nobom", "utf-16-be-nobom"})


_SLIDESHOW_EXTENSIONS = frozenset({".ppsx", ".potx"})


def _as_presentation(data: bytes) -> bytes:
    """Diaporama (.ppsx) ou modèle (.potx) : python-pptx, qui sert au convertisseur, refuse leur type principal. Le
    paquet est remis au type « présentation » dans le processus isolé (aucune lecture zip ici), le contenu est
    inchangé. Slideshow or template: python-pptx, used by the converter, refuses their main type. The package gets the
    presentation type in the isolated process (no zip read here); the content is unchanged."""
    from .samefmt import SamefmtError
    from .samefmt import sandbox as samefmt_sandbox

    try:
        return samefmt_sandbox.run_as_presentation(data, CONVERT_TIMEOUT_S)
    except SamefmtError as exc:
        log.info("diaporama illisible / unreadable slideshow: code=%s", exc.code)
        raise EngineError("document_error", "Document PPTX illisible ou endommagé",
                          "Unreadable or damaged PPTX document") from None


_ODF_PREPARED = frozenset({".odt", ".ott", ".fodt", ".odp", ".otp", ".fodp", ".odg"})  # = odfprep.ROUTES


def _odf_for_converter(data: bytes, neutral_name: str, options: Any) -> tuple[bytes, dict[str, int]]:
    """Copie OpenDocument pour le convertisseur (`odfprep`) : commentaires d'Impress et de Draw lus comme des
    commentaires (jamais comme du texte de la diapositive), champs masqués retirés. Si la copie ne peut pas être
    préparée, le document est refusé : avec l'erreur du convertisseur s'il ne le lit pas non plus, sinon avec un
    refus général (jamais converti sans cette étape). OpenDocument copy for the converter: Impress and Draw comments
    read as comments, hidden fields removed. If the copy cannot be prepared, the document is refused (with the
    converter's own error when it cannot read it either), never converted without this step."""
    from . import odfprep

    try:
        data, extra = odfprep.for_converter(data, CONVERT_TIMEOUT_S)
    except odfprep.PrepRefused:
        from gdprguardian.convert import to_markdown

        to_markdown(data, neutral_name, options)  # lève l'erreur du convertisseur s'il ne le lit pas / its own error
        raise EngineError("document_error", "Le document n’a pas pu être lu",
                          "The document could not be read") from None
    except odfprep.PrepFailed:
        raise EngineError("document_error", "Le document n’a pas pu être lu",
                          "The document could not be read") from None
    return data, {k: v for k, v in extra.items() if k == "hidden_text"}  # « comments » : compté par le convertisseur


def _text_encoding(head: bytes) -> tuple[str, int]:
    """(encodage, longueur du BOM) d'un contenu texte d'après ses premiers octets : BOM UTF-32 avant UTF-16 (FF FE 00 00
    commence comme le BOM UTF-16 LE), puis UTF-16 ou UTF-32 sans BOM reconnus à leurs octets nuls. « utf-8 » sinon.
    (encoding, BOM length) of text content from its first bytes: UTF-32 BOMs before UTF-16, then BOM-less UTF-16 or
    UTF-32 recognised by their zero bytes; "utf-8" otherwise."""
    for bom, codec in ((codecs.BOM_UTF32_LE, "utf-32-le"), (codecs.BOM_UTF32_BE, "utf-32-be"),
                       (codecs.BOM_UTF8, "utf-8"), (codecs.BOM_UTF16_LE, "utf-16-le"),
                       (codecs.BOM_UTF16_BE, "utf-16-be")):
        if head.startswith(bom):
            return codec, len(bom)
    sample = head[:64]
    sample = sample[:len(sample) - len(sample) % 4]
    if len(sample) < 4 or b"\x00" not in sample:
        return "utf-8", 0
    zero = [all(b == 0 for b in sample[i::4]) for i in range(4)]
    if zero[1] and zero[2] and zero[3] and not zero[0]:
        return "utf-32-le", 0
    if zero[0] and zero[1] and zero[2] and not zero[3]:
        return "utf-32-be", 0
    if zero[1] and zero[3] and not (zero[0] and zero[2]):
        return "utf-16-le-nobom", 0
    if zero[0] and zero[2] and not (zero[1] and zero[3]):
        return "utf-16-be-nobom", 0
    return "utf-8", 0


def _decode_as(data: bytes, encoding: str, bom: int, errors: str = "replace") -> str:
    codec = encoding.removesuffix("-nobom")
    body = data[bom:]
    if codec.startswith("utf-32"):
        body = body[:len(body) - len(body) % 4]
    elif codec.startswith("utf-16"):
        body = body[:len(body) - len(body) % 2]
    return body.decode(codec, errors)


def _strip_lead(text: str) -> str:
    """Espaces, BOM supplémentaires (U+FEFF) et caractères invisibles de format (chasses nulles…) de tête retirés /
    leading spaces, extra BOMs (U+FEFF) and invisible format characters (zero widths…) removed."""
    pos = 0
    size = len(text)
    while pos < size and (text[pos].isspace() or unicodedata.category(text[pos]) == "Cf"):
        pos += 1
    return text[pos:]


def _head_text(data: bytes) -> str:
    """Début du contenu en texte (BOM UTF-8, UTF-16 ou UTF-32 retiré, UTF-16 ou UTF-32 sans BOM reconnus, espaces,
    BOM supplémentaires et caractères invisibles de tête retirés) / start of the content as text (BOM removed,
    BOM-less UTF-16/32 recognised, leading spaces, extra BOMs and invisible characters removed)."""
    head = data[:_SNIFF_BYTES]
    encoding, bom = _text_encoding(head)
    return _strip_lead(_decode_as(head, encoding, bom))


# Balisage de document au début d'une des premières lignes, après du texte (« Export du 03/03/2026 » puis la page) :
# seuls les éléments d'un document entier comptent, jamais une balise de cellule (<b>, <p>…). Pour un contenu nommé
# comme un tableur (.csv, .tsv, .xls…), une ligne dans un champ entre guillemets n'est pas un début de document, lue
# comme le lecteur délimité du moteur la lit (un guillemet au milieu d'un champ est un simple caractère) ; en .csv et
# .tsv, une ligne d'enregistrement dont la première colonne tient un document entier (un corps de message HTML, une
# charge XML) n'en est pas un non plus. Document markup at the start of one of the first lines, after text: only
# whole-document elements count, never a cell tag. For content named like a spreadsheet, a line inside a quoted field
# is no document start, read the way the engine's delimited reader reads it (a quote inside a field is a plain
# character); in .csv and .tsv, a record whose first column holds a whole document is no document start either.
_LEAD_MARKUP_RE = re.compile(r"<(?:!doctype\s+html|html|head|body|table|meta|title|style|script|\?xml|"
                             r"\?mso-application|workbook|ss:workbook|office:document)\b", re.I)
# Chasses nulles et marques de direction (U+200B à U+200F), U+2060 à U+2064, BOM (U+FEFF), nommés jamais écrits /
# zero widths and direction marks, U+2060 to U+2064, BOM, named, never written literally.
_INVISIBLE_LEAD = "".join(map(chr, (*range(0x200B, 0x2010), *range(0x2060, 0x2065), 0xFEFF)))
_LEAD_LINE_RE = re.compile(r"\n[\s" + _INVISIBLE_LEAD + r"]*(?=<)")
_LEAD_SCAN = 8192  # caractères de tête où la page peut commencer / leading characters where the page may start
_LEAD_WINDOW = 12000  # caractères lus pour en décider, les mêmes à l'aiguillage et à la lecture / characters read to
#                       decide, the same at routing and at reading time
_DELIMITED_ROUTES = frozenset({".csv", ".tsv"})
_ROW_CHECK = 20  # enregistrements comparés à partir d'une ligne de balisage / records compared from a markup line


def _delimiter_for(text: str, ext: str) -> str:
    """Séparateur que le lecteur délimité du moteur prendrait / delimiter the engine's delimited reader would take."""
    if ext == ".tsv":
        return "\t"
    try:
        from gdprguardian.tabular._reader import sniff_delimiter

        return sniff_delimiter(text)
    except Exception:  # lecteur introuvable : le séparateur le plus courant / reader missing: the commonest one
        return ","


def _records(text: str, delimiter: str) -> tuple[list[tuple[int, list[str]]], int | None]:
    """Enregistrements de `text` tels que le lecteur `csv` du moteur les coupe (guillemet ouvrant en tête de champ
    seulement, « "" » dans un champ entre guillemets, mode non strict) : [(position, champs)], et la position de
    l'enregistrement dont un champ entre guillemets ne se ferme pas avant la fin du texte (None sinon). Records of
    `text` as the engine's `csv` reader cuts them: [(offset, fields)], and the offset of the record whose quoted field
    does not close before the end of the text (None otherwise)."""
    special = re.compile("[\"\r\n" + re.escape(delimiter) + "]")
    records: list[tuple[int, list[str]]] = []
    size = len(text)
    pos = 0
    while pos < size:
        start, fields, field_start, quoted = pos, [], pos, False
        while True:
            if quoted:
                close = text.find('"', pos)
                if close < 0:
                    fields.append(text[field_start:])
                    records.append((start, fields))
                    return records, start
                if text.startswith('""', close):
                    pos = close + 2
                    continue
                quoted, pos = False, close + 1  # la suite du champ est lue telle quelle / the rest is read as is
                continue
            m = special.search(text, pos)
            if m is None:
                fields.append(text[field_start:])
                pos = size
                break
            ch = m.group()
            if ch == '"':
                if m.start() == field_start:
                    quoted = True  # guillemet en tête de champ : champ entre guillemets / opening quote
                pos = m.end()  # sinon un simple caractère / else a plain character
                continue
            if ch == delimiter:
                fields.append(text[field_start:m.start()])
                field_start = pos = m.end()
                continue
            if m.start() > start or fields:  # ligne vide : aucun champ / empty line: no field
                fields.append(text[field_start:m.start()])
            pos = m.end() + (1 if ch == "\r" and text.startswith("\n", m.end()) else 0)
            break
        records.append((start, fields))
    return records, None


def _delimited_row(records: list[tuple[int, list[str]]], index: int) -> bool:
    """L'enregistrement `index`, qui commence par du balisage, a la forme des lignes du fichier délimité : au moins
    deux champs, un premier champ qui se termine par son balisage, autant de champs qu'un enregistrement avant lui et
    que presque tous ceux qui le suivent. The record, which starts with markup, has the shape of the delimited file's
    rows: two fields or more, a first field ending with its markup, as many fields as a record before it and as
    nearly all the ones after it."""
    fields = records[index][1]
    count = len(fields)
    if count < 2 or not fields[0].rstrip().endswith(">"):
        return False
    if not any(len(f) == count for _start, f in records[:index]):
        return False
    after = [len(f) for _start, f in records[index:index + _ROW_CHECK] if f]
    return sum(1 for c in after if c == count) * 5 >= len(after) * 4


def _markup_after_text(text: str, ext: str = "") -> int | None:
    """Position du balisage d'un document qui suit du texte de tête, ou None. `ext` : l'extension du fichier ; pour un
    nom de tableur, les règles du lecteur délimité s'appliquent (voir plus haut). Offset of document markup following
    leading text, or None; for a spreadsheet name, the delimited reader's rules apply (see above)."""
    window = text[:_LEAD_WINDOW]
    starts = [m.end() for m in _LEAD_LINE_RE.finditer(window, 0, _LEAD_SCAN) if _LEAD_MARKUP_RE.match(window, m.end())]
    if not starts or ext not in _MARKUP_CHECKED:
        return starts[0] if starts else None
    records, unclosed = _records(window, _delimiter_for(window, ext))
    index = {start: i for i, (start, _fields) in enumerate(records)}
    for start in starts:
        line = max(window.rfind("\n", 0, start), window.rfind("\r", 0, start)) + 1
        i = index.get(line)
        if i is None:
            # Dans un champ entre guillemets. S'il ne se ferme pas avant la fin du texte lu (guillemet isolé en tête
            # de champ ?), un nom .csv ou .tsv garde la lecture délimitée, un autre nom de tableur la page (A2).
            # Inside a quoted field; when it never closes, .csv/.tsv keep the delimited route, other names the page.
            if unclosed is not None and line > unclosed and ext not in _DELIMITED_ROUTES:
                return start
            continue
        if ext in _DELIMITED_ROUTES and _delimited_row(records, i):
            continue  # une ligne du tableau dont la première colonne est un document / a row holding a document
        return start
    return None


# Les mêmes, sur les octets d'une page en UTF-8 ou dans un encodage compatible ASCII (windows-1252…) / the same, on
# the bytes of a page in UTF-8 or an ASCII-compatible encoding.
_BLANK_BYTES = rb"(?:[ \t\r\n\x0b\x0c]|\xef\xbb\xbf|\xe2\x80[\x8b-\x8f]|\xe2\x81[\xa0-\xa4])*"
_LEAD_BLANK_BYTES_RE = re.compile(_BLANK_BYTES)
_LEAD_MARKUP_BYTES_RE = re.compile(_LEAD_MARKUP_RE.pattern.encode("ascii"), re.I)
_CONVERTER_BLANKS = chr(0xFEFF) + " \t\r\n"  # ce que le convertisseur saute avant « < » / what it skips before "<"


def _page_after_text(data: bytes, ext: str = "") -> tuple[bytes, bytes] | None:
    """(texte de tête, page) d'une page web précédée de lignes de texte ou de caractères invisibles, ou None si elle
    commence par son balisage. Le convertisseur lit une page qui ne commence pas par « < » (espaces et BOM sautés)
    comme du texte brut, balisage compris (<meta>, <script>) : il reçoit la page seule, et le texte de tête est lu à
    part comme du texte. Une page en UTF-16 ou UTF-32 est d'abord recopiée en UTF-8 avec BOM. `ext` : l'extension du
    fichier, la même que pour l'aiguillage ; la page commence à la ligne que `_markup_after_text` a choisie, retrouvée
    dans les octets à son numéro de ligne. Lève EngineError si la page ne s'y retrouve pas.
    (leading text, page) of a web page preceded by text lines or invisible characters, or None when it starts with its
    markup. The converter reads a page that does not start with "<" as plain text, markup included: it gets the page
    alone, and the leading text is read apart as text. `ext`: the file's extension, as for routing; the page starts at
    the line `_markup_after_text` chose, found in the bytes by its line number. Raises EngineError when the page
    cannot be found there."""
    head = data[:_SNIFF_BYTES]
    encoding, bom = _text_encoding(head)
    decoded = _decode_as(head, encoding, bom)
    text = _strip_lead(decoded)
    start: int | None = None
    if text.startswith("<"):
        if decoded.lstrip(_CONVERTER_BLANKS).startswith("<"):
            return None  # le convertisseur la lit déjà comme une page / the converter already reads it as a page
    else:
        start = _markup_after_text(text, ext)
        if start is None:
            return None
    prefix = codecs.BOM_UTF8 if encoding != "utf-8" or bom else b""
    if encoding != "utf-8":
        try:
            data = _decode_as(data, encoding, bom, "strict").encode("utf-8")
        except UnicodeError:
            raise EngineError("document_error", "Le document n’a pas pu être lu",
                              "The document could not be read") from None
    elif bom:
        data = data[bom:]
    if start is None:
        blank = _LEAD_BLANK_BYTES_RE.match(data)
        if blank is not None and data.startswith(b"<", blank.end()):
            return b"", prefix + data[blank.end():]  # seulement des caractères invisibles / invisible characters only
        raise EngineError("document_error", "Le document n’a pas pu être lu", "The document could not be read")
    # Ligne choisie, retrouvée à son numéro : une fin de ligne « \n » reste un octet 0x0A en UTF-8 comme dans un
    # encodage compatible ASCII / the chosen line, found by its number: "\n" stays byte 0x0A.
    pos = 0
    for _ in range(decoded.count("\n", 0, len(decoded) - len(text) + start)):
        pos = data.find(b"\n", pos) + 1
        if pos <= 0:
            break
    blank = _LEAD_BLANK_BYTES_RE.match(data, pos) if pos > 0 else None
    if blank is None or not _LEAD_MARKUP_BYTES_RE.match(data, blank.end()):
        raise EngineError("document_error", "Le document n’a pas pu être lu", "The document could not be read")
    return data[:blank.end()], prefix + data[blank.end():]


def _markup_kind(text: str) -> str:
    """« html » ou « xml » pour un contenu qui commence par « < », d'après son premier élément / for content starting
    with "<", from its first element."""
    low = text.lower()
    pos = 0
    for _ in range(64):  # déclaration XML, instructions et commentaires de tête / prolog
        m = _PROLOG_RE.match(low, pos)
        if m is None:
            break
        pos = m.end()
    rest = low[pos:].lstrip()
    if (rest.startswith(("<workbook", "<ss:workbook", "<office:document"))
            or re.search(r"<\?mso-application[^>]*excel\.sheet", low[:pos])):
        return "xml"  # classeur Excel 2003 XML ou OpenDocument plat / Excel 2003 XML or flat OpenDocument
    if _HTML_START_RE.match(rest):
        return "html"  # même s'il déclare l'espace de noms du tableur / even when it declares the spreadsheet ns
    if "urn:schemas-microsoft-com:office:spreadsheet" in low:
        return "xml"
    # Page « exportée vers Excel » qui ne commence pas par un élément connu : son format de nombres Excel, ou un
    # tableau, sans déclaration XML. An "export to Excel" page that does not start with a known element.
    if not low.startswith("<?xml") and ("mso-number-format" in low or "<table" in low):
        return "html"
    return "xml"


def _html_utf8(data: bytes) -> bytes:
    """Page web en UTF-32 ou en UTF-16 sans BOM recopiée en UTF-8 avec BOM (le convertisseur lirait sinon les balises
    comme du texte) ; autres encodages inchangés / web page in UTF-32 or BOM-less UTF-16 copied to UTF-8 with a BOM;
    other encodings unchanged."""
    encoding, bom = _text_encoding(data[:_SNIFF_BYTES])
    if encoding not in _HTML_TRANSCODE:
        return data
    try:
        return codecs.BOM_UTF8 + _decode_as(data, encoding, bom, "strict").encode("utf-8")
    except UnicodeError:
        raise EngineError("document_error", "Le document n’a pas pu être lu",
                          "The document could not be read") from None


def route_extension(data: bytes, ext: str) -> str:
    """Extension sous laquelle le document est lu, d'après ses premiers octets (addendum A2) ; lève EngineError pour
    un classeur XML ou un ancien binaire Office / extension the document is read as, from its first bytes; raises
    EngineError for an XML workbook or an old Office binary."""
    if ext in XML_SPREADSHEET_EXTENSIONS:
        raise xml_spreadsheet_error()
    if ext in LEGACY_EXTENSIONS:
        if data.startswith(_OLE_SIGNATURE):
            raise legacy_office_error(ext)
        if data.startswith(_ZIP_SIGNATURE):
            # Un .docx ou .pptx renommé ; un diaporama (.pps) ou un modèle (.pot) enregistré au format récent passe
            # par la remise au type « présentation » (.ppsx/.potx), sans effet sur une présentation ordinaire.
            # A renamed .docx or .pptx; a modern slideshow (.pps) or template (.pot) goes through the presentation
            # type fix (.ppsx/.potx), which leaves an ordinary presentation unchanged.
            return {".ppt": ".pptx", ".pps": ".ppsx", ".pot": ".potx"}.get(ext, ".docx")
        text = _head_text(data)
        if text.startswith("{\\rtf"):
            return ".rtf"
        if _MHTML_RE.match(text):
            return ".mht"
        if text.startswith("<") and _markup_kind(text) == "html":
            return ".html"
        raise legacy_office_error(ext)
    if ext in _MARKUP_CHECKED:
        signed = data.startswith(_ZIP_SIGNATURE) or (ext == ".xls" and data.startswith(_OLE_SIGNATURE))
        if not signed:
            text = _head_text(data)
            if _MHTML_RE.match(text):  # page web à fichier unique enregistrée en .xls / MHTML saved as .xls
                return ".mht"
            # Le balisage au début, ou après une ligne de texte (A2) : page web, sinon classeur XML refusé / markup
            # at the start, or after a text line: web page, else a refused XML workbook.
            start = 0 if text.startswith("<") else _markup_after_text(text, ext)
            if start is not None:
                if _markup_kind(text[start:]) == "html":
                    return ".html"
                raise xml_spreadsheet_error()
    return _TEMPLATES.get(ext, ext)


@dataclass
class Converted:
    """Document converti en Markdown / document converted to Markdown."""

    markdown: str
    kind: str
    pages: int | None
    warnings: list[str] = field(default_factory=list)
    dropped: dict = field(default_factory=dict)
    tabular: bool = False
    report: dict | None = None  # tableurs seulement : déjà masqués / spreadsheets only: already masked
    # Extension sous laquelle le document a été lu (après l'aiguillage d'après le contenu) : elle choisit le fichier
    # dans son format. Extension the document was read as (after content routing): it picks the same-format file.
    route_ext: str = ""
    # Tableurs : sorties du moteur cellule par cellule (samefmt.sheets.capture), valeurs d'origine comprises : en
    # mémoire le temps de l'import seulement, jamais stockées ni affichées. Spreadsheets: the engine's per-cell
    # outputs, original values included: in memory during the import only, never stored nor shown.
    capture: Any = field(default=None, repr=False, compare=False)
    capture_code: str | None = None  # pourquoi la capture manque / why the capture is missing


@dataclass
class Anonymized:
    """Texte protégé ; `spans` indexent le texte D'ENTRÉE / protected text; `spans` index the INPUT text."""

    text: str
    report: dict
    spans: list[dict]  # {start, end, label, tag | None, reason}


@dataclass
class TitleRun:
    """Passage du moteur sur un nom de fichier (`Engine.title_run`) / engine run over a file name."""

    stem: str = field(repr=False)  # nom réel, en mémoire le temps de l'import seulement / real name, import only
    ext: str
    spans: list[dict] | None = field(repr=False)  # None : passage en échec / None: the run failed
    title: str = field(repr=False)  # titre masqué par ce seul passage / title masked by this run alone


# --- Descriptions en clair des balises / plain-language tag descriptions -----------------------------------------
# Clés : texte affiché dans la balise (libellés français du moteur, puis alias anglais), et les 15 catégories du
# second niveau. Keys: the text displayed in the tag (engine French labels, then English aliases), and the 15
# second-level categories.

def _d(fr: str, en: str) -> dict[str, str]:
    return {"fr": fr, "en": en}


TAG_DESCRIPTIONS: dict[str, dict[str, str]] = {
    # Personnes et coordonnées / people and contact details
    "PERSONNE": _d("Nom d’une personne", "A person's name"),
    "ORG": _d("Nom d’une entreprise ou d’un organisme", "Name of a company or organisation"),
    "ADRESSE": _d("Adresse postale (rue, code postal, ville)", "Postal address (street, postcode, town)"),
    "LIEU": _d("Lieu précis lié à une personne", "A precise place linked to a person"),
    "CODE_POSTAL": _d("Code postal", "Postcode"),
    "EMAIL": _d("Adresse e-mail", "E-mail address"),
    "TEL": _d("Numéro de téléphone", "Phone number"),
    "URL": _d("Adresse de site web personnelle", "Personal web address"),
    "PSEUDO": _d("Pseudonyme ou identifiant de connexion", "Nickname or login name"),
    "DATE_NAISSANCE": _d("Date de naissance", "Date of birth"),
    "DATE": _d("Date liée à une personne", "A date linked to a person"),
    # Argent / money
    "IBAN": _d("Numéro de compte bancaire (IBAN)", "Bank account number (IBAN)"),
    "RIB": _d("Coordonnées bancaires (RIB)", "Bank account details"),
    "CARTE": _d("Numéro de carte bancaire", "Payment card number"),
    "CRYPTO": _d("Adresse de portefeuille de cryptomonnaie", "Cryptocurrency wallet address"),
    # Appareils et secrets / devices and secrets
    "IP": _d("Adresse IP (repère un ordinateur sur Internet)", "IP address (identifies a computer on the Internet)"),
    "MAC": _d("Adresse MAC (numéro d’un appareil réseau)", "MAC address (number of a network device)"),
    "IMEI": _d("Numéro d’identification d’un téléphone portable (IMEI)", "Mobile phone identification number (IMEI)"),
    "SECRET": _d("Mot de passe, clé ou code secret", "Password, key or secret code"),
    "IDENTIFIANT": _d("Numéro de dossier, de client ou autre identifiant", "File, customer or other identifier number"),
    # Papiers d’identité / identity papers
    "ID_NATIONAL": _d("Numéro d’identité national", "National identity number"),
    "PIECE_IDENTITE": _d("Numéro de pièce d’identité", "Identity document number"),
    "CNI": _d("Numéro de carte d’identité", "Identity card number"),
    "PASSEPORT": _d("Numéro de passeport", "Passport number"),
    "PERMIS": _d("Numéro de permis de conduire", "Driving licence number"),
    "TITRE_SEJOUR": _d("Numéro de titre de séjour", "Residence permit number"),
    "MRZ": _d("Lignes codées d’une pièce d’identité (bas du passeport)",
              "Machine-readable lines of an identity document"),
    "PLAQUE": _d("Plaque d’immatriculation ou numéro de série d’un véhicule",
                 "Number plate or vehicle identification number"),
    # Numéros administratifs (France) / administrative numbers (France)
    "NIR": _d("Numéro de sécurité sociale", "Social security number"),
    "NUM_FISCAL": _d("Numéro fiscal (impôts)", "Tax number"),
    "ID_SANTE": _d("Numéro d’un professionnel, d’un établissement ou d’un patient de santé",
                   "Health professional, facility or patient number"),
    "RPPS": _d("Numéro d’un professionnel de santé (RPPS)", "Health professional number (RPPS)"),
    "ADELI": _d("Numéro d’un professionnel de santé (ADELI)", "Health professional number (ADELI)"),
    "FINESS": _d("Numéro d’un établissement de santé (FINESS)", "Health facility number (FINESS)"),
    "ID_SOCIAL": _d("Numéro d’aide sociale ou d’allocataire", "Social benefit number"),
    "NUM_ALLOCATAIRE": _d("Numéro d’allocataire (CAF)", "Benefit claimant number (CAF)"),
    "ID_FRANCE_TRAVAIL": _d("Identifiant de demandeur d’emploi (France Travail)",
                            "Jobseeker identifier (France Travail)"),
    "ID_ETUDIANT": _d("Numéro d’élève ou d’étudiant", "Pupil or student number"),
    "INE": _d("Numéro d’élève ou d’étudiant (INE)", "Pupil or student number (INE)"),
    "NUMEN": _d("Numéro d’un agent de l’Éducation nationale (NUMEN)", "French education staff number (NUMEN)"),
    # Entreprises d’une personne / a person's business numbers
    "ID_ENTREPRISE": _d("Numéro d’entreprise d’une personne (entrepreneur individuel)",
                        "Business number of a person (sole trader)"),
    "TVA": _d("Numéro de TVA", "VAT number"),
    "SIREN": _d("Numéro d’entreprise SIREN (d’une personne)", "SIREN business number (of a person)"),
    "SIRET": _d("Numéro d’établissement SIRET (d’une personne)", "SIRET business number (of a person)"),
    "RCS": _d("Numéro d’inscription au registre du commerce", "Trade register number"),
    "RNA": _d("Numéro d’association (RNA)", "Association number (RNA)"),
    "EORI": _d("Numéro de douane EORI", "EORI customs number"),
    # Autres pays / other countries
    "NISS": _d("Numéro de sécurité sociale (Belgique ou Portugal)", "Social security number (Belgium or Portugal)"),
    "BCE": _d("Numéro d’entreprise belge (BCE)", "Belgian company number (CBE)"),
    "AVS": _d("Numéro AVS (sécurité sociale suisse)", "Swiss social security number (AHV)"),
    "IDE": _d("Numéro d’entreprise suisse (IDE)", "Swiss company number (UID)"),
    "STEUER_ID": _d("Numéro fiscal allemand", "German tax identification number"),
    "STEUERNUMMER": _d("Numéro fiscal allemand (Steuernummer)", "German tax number (Steuernummer)"),
    "SV_NUMMER": _d("Numéro de sécurité sociale allemand", "German social security number"),
    "KVNR": _d("Numéro d’assurance maladie allemand", "German health insurance number"),
    "DNI": _d("Numéro de carte d’identité espagnole (DNI)", "Spanish identity card number (DNI)"),
    "NIE": _d("Numéro d’identité d’étranger en Espagne (NIE)", "Spanish foreigner identity number (NIE)"),
    "CIF": _d("Numéro fiscal d’entreprise espagnol (CIF)", "Spanish company tax number (CIF)"),
    "NSS": _d("Numéro de sécurité sociale espagnol", "Spanish social security number"),
    "CODICE_FISCALE": _d("Code fiscal italien", "Italian tax code"),
    "PARTITA_IVA": _d("Numéro de TVA italien", "Italian VAT number"),
    "MATRICULE_LU": _d("Numéro d’identité luxembourgeois (matricule)", "Luxembourg national identity number"),
    "RCI": _d("Numéro d’entreprise monégasque (RCI)", "Monaco company number (RCI)"),
    "BSN": _d("Numéro de citoyen néerlandais (BSN)", "Dutch citizen service number (BSN)"),
    "KVK": _d("Numéro d’entreprise néerlandais (KVK)", "Dutch company number (KVK)"),
    "NIF": _d("Numéro fiscal portugais (NIF)", "Portuguese tax number (NIF)"),
    "NIPC": _d("Numéro fiscal d’entreprise portugais (NIPC)", "Portuguese company tax number (NIPC)"),
    "NIC": _d("Numéro de carte d’identité portugaise", "Portuguese identity card number"),
    "UTENTE_SNS": _d("Numéro de patient du service de santé portugais", "Portuguese health service user number"),
    # Second niveau : sens / second level: meaning
    "SANTE": _d("Santé d’une personne (maladie, soins, handicap…)", "A person's health (illness, care, disability…)"),
    "GENETIQUE": _d("Données génétiques (ADN, test génétique)", "Genetic data (DNA, genetic test)"),
    "BIOMETRIE": _d("Données biométriques (empreintes, visage, voix)", "Biometric data (fingerprints, face, voice)"),
    "ORIGINE": _d("Origine raciale ou ethnique", "Racial or ethnic origin"),
    "OPINION_POLITIQUE": _d("Opinions politiques", "Political opinions"),
    "RELIGION": _d("Religion ou convictions", "Religion or beliefs"),
    "SYNDICAT": _d("Appartenance à un syndicat", "Trade union membership"),
    "VIE_SEXUELLE": _d("Vie ou orientation sexuelle", "Sex life or sexual orientation"),
    "INFRACTION": _d("Infractions, plaintes ou condamnations", "Offences, complaints or convictions"),
    "FINANCES": _d("Difficultés d’argent ou revenus d’une personne", "A person's money troubles or income"),
    "SOCIAL": _d("Aides sociales ou situation de précarité", "Welfare benefits or hardship"),
    "MINEUR": _d("Informations sur un enfant", "Information about a child"),
    "EVALUATION_RH": _d("Évaluation ou sanction au travail", "Work assessment or sanction"),
    "LOCALISATION": _d("Déplacements ou habitudes d’une personne", "A person's movements or habits"),
    "RECOUPEMENT": _d("Détails qui, ensemble, permettent de reconnaître quelqu’un",
                      "Details that, together, could identify someone"),
    "PASSAGE": _d("Passage entier masqué à votre demande", "Whole passage masked at your request"),
}
# Alias anglais (balises en anglais) / English aliases (English tags).
for _en, _fr in {
    "PERSON": "PERSONNE", "ADDRESS": "ADRESSE", "LOCATION": "LIEU", "POSTAL_CODE": "CODE_POSTAL", "PHONE": "TEL",
    "HANDLE": "PSEUDO", "BIRTH_DATE": "DATE_NAISSANCE", "BANK_ACCOUNT": "RIB", "CARD": "CARTE",
    "IDENTIFIER": "IDENTIFIANT", "NATIONAL_ID": "ID_NATIONAL", "ID_DOCUMENT": "PIECE_IDENTITE", "ID_CARD": "CNI",
    "PASSPORT": "PASSEPORT", "DRIVER_LICENSE": "PERMIS", "RESIDENCE_PERMIT": "TITRE_SEJOUR", "PLATE": "PLAQUE",
    "TAX_ID": "NUM_FISCAL", "HEALTH_ID": "ID_SANTE", "SOCIAL_ID": "ID_SOCIAL", "BENEFIT_ID": "NUM_ALLOCATAIRE",
    "JOBSEEKER_ID": "ID_FRANCE_TRAVAIL", "STUDENT_ID": "ID_ETUDIANT", "COMPANY_ID": "ID_ENTREPRISE", "VAT": "TVA",
    "CBE": "BCE", "AHV": "AVS", "UID": "IDE", "LU_NATIONAL_ID": "MATRICULE_LU",
}.items():
    TAG_DESCRIPTIONS.setdefault(_en, TAG_DESCRIPTIONS[_fr])
del _en, _fr

_CUSTOM_DESCRIPTION = _d(f"Élément masqué selon vos règles (liste «{NNBSP}Toujours masquer{NNBSP}»)",
                         "Item masked by your rules (\"Always mask\" list)")


def describe_tag(label: str) -> dict[str, str]:
    """Description en clair d’une balise ; une balise de vos listes a une description générique / plain description;
    a tag from your own lists gets a generic one."""
    return dict(TAG_DESCRIPTIONS.get(label, _CUSTOM_DESCRIPTION))


# --- Relier zones et balises / linking spans to tags -----------------------------------------------------------

def _advance(out: str, pos: int, gap: str, sanitize: Any) -> int:
    """Position après `gap` dans la sortie (brut, puis nettoyé comme le moteur) ou -1 / position after `gap`."""
    if out.startswith(gap, pos):
        return pos + len(gap)
    if sanitize is not None:
        cleaned = sanitize(gap)
        if out.startswith(cleaned, pos):
            return pos + len(cleaned)
    return -1


def map_spans_to_tags(source: str, output: str, spans: list[tuple[int, int]], sanitize: Any = None,
                      ) -> list[str | None]:
    """Balise produite pour chaque zone personnelle (dans l’ordre) / tag produced for each personal span (in order).

    Marche alignée : entre deux zones, la sortie recopie l’entrée (au nettoyage près), puis vient la balise. Si la
    marche échoue, repli : k-ième zone ↔ k-ième balise quand l’entrée ne contient aucune balise et que les nombres
    concordent ; sinon None (jamais une balise devinée). Aligned walk: between two spans the output copies the input
    (up to sanitising), then comes the tag. If the walk fails: k-th span ↔ k-th tag when the input holds no tag and
    the counts match; otherwise None (never a guessed tag).
    """
    tags: list[str | None] = []
    pos = 0
    prev = 0
    walk_ok = True
    for start, end in spans:
        if start < prev or end < start:
            walk_ok = False
            break
        pos = _advance(output, pos, source[prev:start], sanitize)
        m = TAG_RE.match(output, pos) if pos >= 0 else None
        if m is None:
            walk_ok = False
            break
        tags.append(m.group(0))
        pos = m.end()
        prev = end
    if walk_ok:
        return tags
    out_tags = [m.group(0) for m in TAG_RE.finditer(output)]
    if not TAG_RE.search(source) and len(out_tags) == len(spans):
        return list(out_tags)
    return [None] * len(spans)


# Marques d'emphase Markdown collées à un mot d'un seul côté (« **PETIT** », « _Fictive_ ») ; jamais un « _ » ou un
# « * » entre deux lettres (« camille_fictive@… », balise « [PERSONNE_1] »), qui collerait deux mots. Markdown
# emphasis marks glued to a word on one side only; never a "_" or "*" between two letters.
_EMPHASIS_RE = re.compile(r"(?<=\w)\*{1,3}(?!\w)|(?<!\w)\*{1,3}(?=\w)"
                          r"|(?<![^\W_])_{1,3}(?=[^\W_])|(?<=[^\W_])_{1,3}(?![^\W_])")


class _Origin:
    """Position d'origine d'un caractère du texte sans emphase, d'après les marques retirées (recherche dichotomique,
    sans table par caractère) / origin offset of a character of the emphasis-free text, from the removed marks."""

    def __init__(self, runs: list[tuple[int, int]]) -> None:
        self.runs = runs  # marques retirées, positions d'origine / removed marks, origin offsets
        self.starts = [s for s, _e in runs]
        self.at: list[int] = []  # position de chaque marque dans le texte sans emphase / in the emphasis-free text
        self.shift: list[int] = []  # longueur retirée jusqu'à elle comprise / removed length up to it, included
        total = 0
        for s, e in runs:
            self.at.append(s - total)
            total += e - s
            self.shift.append(total)

    def __call__(self, pos: int) -> int:
        k = bisect.bisect_right(self.at, pos)
        return pos + (self.shift[k - 1] if k else 0)

    def inside(self, a: int, b: int) -> list[tuple[int, int]]:
        """Marques retirées entre a et b (positions d'origine) / removed marks between a and b."""
        return self.runs[bisect.bisect_right(self.starts, a):bisect.bisect_left(self.starts, b)]


def _unemphasized(text: str) -> tuple[str, _Origin | None]:
    """Texte sans marques d'emphase et sa correspondance avec le texte d'origine (None : aucune marque) / text without
    emphasis marks and its mapping to the original (None: no mark)."""
    if "*" not in text and "_" not in text:
        return text, None
    runs = [(m.start(), m.end()) for m in _EMPHASIS_RE.finditer(text)]
    if not runs:
        return text, None
    parts: list[str] = []
    last = 0
    for s, e in runs:
        parts.append(text[last:s])
        last = e
    parts.append(text[last:])
    return "".join(parts), _Origin(runs)


def _with_emphasis(text: str, origin: _Origin, output: str, spans: list[tuple[int, int]],
                   tags: list[str | None], sanitize: Any) -> str | None:
    """Texte protégé reconstruit depuis `text` (le texte d'origine, emphase comprise) d'après les zones trouvées sur
    sa copie sans emphase et leurs balises : chaque zone devient sa balise ; les marques prises dans la zone se
    compensent par caractère (« ** » qui ferme le prénom, puis « ** » qui ouvre le nom : aucune), et le reste passe
    avant la balise (il ouvrait) ou après (il fermait) : « **Camille** **Vauquelinard** » → « **[PERSONNE_1]** ».
    Vérifié : mêmes balises dans le même ordre, et même texte que la sortie du moteur une fois « * » et « _ » retirés
    des deux ; sinon None. Protected text rebuilt from the original from the spans found on its emphasis-free copy;
    the marks inside a span cancel out per character, and what is left goes before the tag (opening) or after it
    (closing). Checked against the engine's output; None on any gap."""
    if any(t is None for t in tags):
        return None
    pieces: list[str] = []
    pos = 0
    for (start, end), tag in zip(spans, tags, strict=True):
        if end <= start:
            return None
        a, b = origin(start), origin(end - 1) + 1
        if a < pos or b <= a:
            return None
        pieces.append(text[pos:a])
        net: dict[str, int] = {}  # marques ouvertes moins fermées, par caractère / opened minus closed, per character
        for i, j in origin.inside(a, b):
            following = text[j] if j < len(text) else ""
            opening = bool(following) and (following.isalnum() or following == "_")
            for ch in text[i:j]:
                net[ch] = net.get(ch, 0) + (1 if opening else -1)
        openers = "".join(ch * n for ch, n in net.items() if n > 0)
        closers = "".join(ch * -n for ch, n in net.items() if n < 0)
        pieces.append(openers + str(tag) + closers)
        pos = b
    pieces.append(text[pos:])
    built = "".join(pieces)
    if sanitize is not None:
        built = sanitize(built)
    if [m.group(0) for m in TAG_RE.finditer(built)] != [m.group(0) for m in TAG_RE.finditer(output)]:
        return None
    if built.replace("*", "").replace("_", "") != output.replace("*", "").replace("_", ""):
        return None
    return built


def _title_parts(filename: str) -> tuple[str, str]:
    name = PureWindowsPath(PurePath(str(filename)).name).name.strip()
    stem, dot, ext = name.rpartition(".")
    if dot and stem and re.fullmatch(r"[A-Za-z0-9]{1,10}", ext):
        return stem, "." + ext
    return name, ""


class Engine:
    """Moteur partagé du processus (thread-safe) / process-wide engine (thread-safe)."""

    _CACHE_SIZE = 16

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cache: OrderedDict[tuple, Anonymizer] = OrderedDict()
        self._prewarm_started = False
        self._sanitize: Any = None

    # --- Instances `Anonymizer` du moteur / engine `Anonymizer` instances -----------------------------------------

    @staticmethod
    def _key(settings: Settings, extra_deny: dict | None) -> tuple:
        deny: dict[str, list[str]] = {}
        for label, terms in (*settings.deny_list().items(), *(extra_deny or {}).items()):
            deny.setdefault(str(label), []).extend(str(t) for t in terms)
        deny_key = tuple(sorted((label, tuple(sorted(set(terms)))) for label, terms in deny.items() if terms))
        return (settings.mode, tuple(settings.effective_disable()), tuple(settings.countries), deny_key,
                tuple(sorted(set(settings.never_mask))))

    def anonymizer(self, settings: Settings, *, extra_deny: dict | None = None) -> Anonymizer:
        """Instance longue durée pour cette configuration (cache LRU) / long-lived instance (LRU cache)."""
        key = self._key(settings, extra_deny)
        with self._lock:
            found = self._cache.get(key)
            if found is not None:
                self._cache.move_to_end(key)
                return found
        from gdprguardian import Anonymizer

        mode, disable, countries, deny_key, allow = key
        kwargs: dict[str, Any] = {"mode": mode, "countries": countries, "explain": True, "label_language": "fr"}
        if disable:
            kwargs["disable"] = list(disable)
        if deny_key:
            kwargs["deny_list"] = {label: list(terms) for label, terms in deny_key}
        if allow:
            kwargs["allow_list"] = list(allow)
        t0 = time.perf_counter()
        try:
            anon = Anonymizer(**kwargs)
        except ValueError as exc:
            fr, en = _split_bilingual(str(exc), "Réglages de protection refusés par le moteur",
                                      "Protection settings refused by the engine")
            raise EngineError("invalid_settings", fr, en) from None
        log.info("moteur de masquage prêt / masking engine ready: mode=%s pays=%d listes=%d en %.0f ms native=%s",
                 mode, len(countries), len(deny_key), (time.perf_counter() - t0) * 1000,
                 getattr(anon, "native", None))
        with self._lock:
            self._cache[key] = anon
            self._cache.move_to_end(key)
            while len(self._cache) > self._CACHE_SIZE:
                self._cache.popitem(last=False)
        return anon

    # --- Conversion ------------------------------------------------------------------------------------------

    def convert(self, data: bytes, filename: str, *, settings: Settings | None = None,
                capture: bool = False) -> Converted:
        """Document (octets) → Markdown. Les tableurs sont convertis ET masqués ici (`report` rempli), avec
        `settings` (par défaut les réglages courants). Le contenu choisit le convertisseur avant l'extension quand
        ils divergent (addendum A2, `route_extension`). `capture=True` : pour un tableur, les sorties du moteur
        cellule par cellule sont gardées (`Converted.capture`, ou `capture_code`), même Markdown. Lève `EngineError`.
        Document (bytes) → Markdown; spreadsheets are converted AND masked here. The content picks the converter
        when it disagrees with the extension. `capture=True`: for a spreadsheet, the engine's per-cell outputs are
        kept, same Markdown. Raises `EngineError`."""
        if not isinstance(data, bytes | bytearray | memoryview):
            # Piège connu : un chemin serait masqué comme un texte / known trap: a path would be masked as text.
            raise TypeError("convert() attend des octets / convert() expects bytes")
        data = bytes(data)
        _stem, ext = _title_parts(filename)
        ext = ext.lower()
        if ext in XML_SPREADSHEET_EXTENSIONS:
            raise xml_spreadsheet_error()
        if ext not in SUPPORTED_EXTENSIONS:
            raise EngineError("unsupported_format", "Format de fichier non pris en charge",
                              "Unsupported file format")
        if len(data) > MAX_BYTES:
            raise EngineError("document_too_large", "Fichier trop volumineux (50 Mo au plus)",
                              "File too large (50 MB at most)")
        route = route_extension(data, ext)
        if route != _TEMPLATES.get(ext, ext):
            log.info("lu d’après le contenu / read by content: ext=%s route=%s", ext, route)
        from gdprguardian.documents import DocumentError, DocumentOptions

        options = DocumentOptions(timeout_s=CONVERT_TIMEOUT_S, max_bytes=MAX_BYTES)
        neutral_name = "document" + route  # le nom réel ne sert à rien au moteur / the real name is useless to it
        t0 = time.perf_counter()
        try:
            if route in SPREADSHEET_EXTENSIONS:
                anon = self.anonymizer(settings or load_settings())
                result, cells, code = self._spreadsheet(data, neutral_name, anon, options, capture)
                converted = Converted(result.markdown, result.kind, result.pages,
                                      [*result.warnings, TABULAR_WARNING], dict(result.dropped), True,
                                      dict(result.report), route, cells, code)
            else:
                from gdprguardian.convert import to_markdown

                extra: dict[str, int] = {}
                lead = b""
                if route in _SLIDESHOW_EXTENSIONS:
                    data = _as_presentation(data)
                elif route in (".html", ".htm"):
                    data = _html_utf8(data)
                    split = _page_after_text(data, ext)
                    if split is not None:  # texte avant la page : lu à part / text before the page: read apart
                        lead, data = split
                elif route in _ODF_PREPARED:
                    data, extra = _odf_for_converter(data, neutral_name, options)
                doc = to_markdown(data, neutral_name, options)
                markdown = doc.markdown
                if _strip_lead(lead.decode("utf-8", "replace")).strip():
                    before = to_markdown(lead, "document.txt", options).markdown.strip()
                    markdown = f"{before}\n\n{markdown}" if before else markdown
                dropped = dict(doc.dropped)
                for key, count in extra.items():
                    dropped[key] = int(dropped.get(key) or 0) + count
                converted = Converted(markdown, doc.kind, doc.pages, list(doc.warnings), dropped,
                                      route_ext=route)
                if doc.kind == "pdf" and self._low_quality(doc.markdown):
                    from gdprguardian.server.quality import LOW_QUALITY_WARNING

                    converted.warnings.append(LOW_QUALITY_WARNING)
            if (route in _FORMAT_LABELS and route != ext
                    and not any(str(w).startswith("Extension trompeuse") for w in converted.warnings)):
                name = _FORMAT_LABELS[route]  # même forme que la note du moteur, rendue en clair par plain_note
                converted.warnings.append(f"Extension trompeuse{NNBSP}: le contenu est au format {name} / "
                                          f"misleading extension: content is {name}")
        except EngineError:
            raise
        except DocumentError as exc:
            code = getattr(exc, "code", "document_error") or "document_error"
            fr, en = _split_bilingual(str(exc), "Document illisible", "Unreadable document")
            log.info("conversion refusée / refused: code=%s ext=%s", code, ext)
            raise EngineError(code, fr, en) from None
        except Exception as exc:  # sûreté : jamais le message brut d’une bibliothèque / never a raw library message
            log.warning("conversion en échec / failed: %s ext=%s", type(exc).__name__, ext)
            raise EngineError("document_error", "Le document n’a pas pu être lu",
                              "The document could not be read") from None
        log.info("converti / converted: kind=%s pages=%s chars=%d en %.0f ms", converted.kind, converted.pages,
                 len(converted.markdown), (time.perf_counter() - t0) * 1000)
        return converted

    @staticmethod
    def _spreadsheet(data: bytes, neutral_name: str, anon: Any, options: Any, capture: bool
                     ) -> tuple[Any, Any, str | None]:
        """Tableur masqué par le moteur : (résultat d'anonymize_document, capture ou None, code). Avec `capture`, le
        travail du moteur garde ses sorties cellule par cellule (même résultat) ; un problème de capture ne fait
        jamais échouer la lecture. Spreadsheet masked by the engine: (anonymize_document result, capture or None,
        code). With `capture`, the engine job keeps its per-cell outputs (same result); a capture problem never
        fails the reading."""
        from gdprguardian.documents import DocumentError, anonymize_document

        if not capture:
            return anonymize_document(data, neutral_name, anon, options), None, None
        try:
            from .samefmt.sheets import capture as sheet_capture
            from .samefmt.types import ENABLED_FAMILIES
        except ImportError:  # capture pas encore livrée / capture not shipped yet
            return anonymize_document(data, neutral_name, anon, options), None, "file_disabled"
        if not ENABLED_FAMILIES & {"sheet", "delimited", "values"}:
            return anonymize_document(data, neutral_name, anon, options), None, "file_disabled"
        try:
            result, cells, code = sheet_capture.run(data, neutral_name, anon, options)
        except DocumentError:
            raise  # même erreur qu'anonymize_document / same error as anonymize_document
        except Exception as exc:  # jamais un import en échec à cause de la capture / never fails the import
            log.warning("capture tableur en échec / spreadsheet capture failed: %s", type(exc).__name__)
            return anonymize_document(data, neutral_name, anon, options), None, "file_internal"
        if cells is None and not code:
            code = "file_internal"
        return result, cells, code

    @staticmethod
    def _low_quality(markdown: str) -> bool:
        """Texte d’OCR dégradé (PDF seulement, français ou anglais) / degraded OCR text (PDF only, fr or en)."""
        try:
            from gdprguardian.locale import detect_language
            from gdprguardian.server.quality import low_quality

            return bool(low_quality(markdown, detect_language(taxonomy.fold(markdown))))
        except Exception as exc:  # contrôle de confort, jamais bloquant / comfort check, never blocking
            log.warning("contrôle de qualité indisponible / quality check unavailable: %s", type(exc).__name__)
            return False

    # --- Masquage des identifiants / identifier masking ---------------------------------------------------------

    def _sanitizer(self) -> Any:
        if self._sanitize is None:
            try:
                from gdprguardian.sanitize import sanitize_output

                self._sanitize = sanitize_output
            except ImportError:
                self._sanitize = False
        return self._sanitize or None

    def _detect(self, anon: Any, text: str) -> tuple[Any, list[Any], list[str | None]]:
        try:
            result = anon.anonymize(text)
        except ValueError as exc:
            fr, en = _split_bilingual(str(exc), "Texte refusé par le moteur", "Text refused by the engine")
            raise EngineError("anonymize_error", fr, en) from None
        personal = [s for s in result.analysis.spans if getattr(s, "personal", True)]
        return result, personal, map_spans_to_tags(text, result.text, [(s.start, s.end) for s in personal],
                                                   self._sanitizer())

    def anonymize(self, text: str, settings: Settings) -> Anonymized:
        """Masque les identifiants directs ; `spans` indexent `text` / masks direct identifiers; spans index `text`.

        Les marques d'emphase Markdown collées à un mot (« Mme Camille **PETIT** », nom de famille en gras dans Word)
        coupaient un nom pour les règles du moteur : le prénom seul était masqué. La détection se fait donc sur une
        copie sans ces marques ; le texte protégé est reconstruit depuis le texte d'origine (emphase gardée, une marque
        prise dans un nom passe autour de sa balise), puis vérifié contre la sortie du moteur ; au moindre écart, la
        détection sur le texte tel quel. Emphasis marks glued to a word split a name for the engine's rules: detection
        runs on a copy without them; the protected text is rebuilt from the original (emphasis kept, a mark inside a
        name goes around its tag), then checked against the engine's output; on any gap, detection on the text as
        is."""
        anon = self.anonymizer(settings)
        plain, origin = _unemphasized(text)
        if origin is not None:
            result, personal, tags = self._detect(anon, plain)
            rebuilt = _with_emphasis(text, origin, result.text, [(s.start, s.end) for s in personal], tags,
                                     self._sanitizer())
            if rebuilt is not None:
                positions = [(origin(s.start), origin(s.end - 1) + 1) for s in personal]
                return self._anonymized(rebuilt, result, personal, tags, positions)
            log.info("détection sans emphase écartée / emphasis-free detection discarded")
        result, personal, tags = self._detect(anon, text)
        return self._anonymized(result.text, result, personal, tags, [(s.start, s.end) for s in personal])

    def _anonymized(self, output: str, result: Any, personal: list[Any], tags: list[str | None],
                    positions: list[tuple[int, int]]) -> Anonymized:
        from gdprguardian.labels import LABELS

        report = dict(result.report)
        reasons: dict[str, str] = {}
        for item in report.get("explain") or []:
            tag = item.get("tag") if isinstance(item, dict) else None
            if tag and tag not in reasons:
                reasons[tag] = str(item.get("reason") or "")
        spans: list[dict] = []
        for span, tag, (start, end) in zip(personal, tags, positions, strict=True):
            m = TAG_RE.fullmatch(tag) if tag else None
            label = m.group(1) if m else LABELS.display(span.label, "fr", False)
            spans.append({"start": int(start), "end": int(end), "label": label, "tag": tag,
                          "reason": (reasons.get(tag) if tag else None) or getattr(span, "reason", None)})
        if personal and any(t is None for t in tags):
            warnings = list(report.get("warnings") or [])
            warnings.append(SPANS_WARNING)
            report["warnings"] = warnings
        return Anonymized(output, report, spans)

    def anonymize_title(self, filename: str, settings: Settings) -> str:
        """« Bulletin_Jean_Dupont.pdf » → « Bulletin_[PERSONNE_1].pdf » : extension gardée, nom masqué (les « _ »
        et « - » deviennent des espaces le temps de la détection). En cas d’échec, « document.pdf » : le vrai nom
        n'est jamais gardé. Extension kept, stem masked; on failure "document.pdf": the real name is never kept.
        """
        return self.title_run(filename, settings).title

    def title_run(self, filename: str, settings: Settings) -> TitleRun:
        """Passage du moteur sur le nom du fichier : le nom (200 caractères au plus), son extension, les zones
        personnelles trouvées (positions dans ce nom) et le titre masqué. `spans` vaut None si le passage a échoué
        (titre « document » + extension). Le pipeline repart du nom et de ces zones pour vérifier le titre contre les
        valeurs masquées du texte (`pipeline.protect_title`). Engine run over the file name: the stem (200 characters
        at most), its extension, the personal spans found (offsets in that stem) and the masked title; `spans` is None
        when the run failed."""
        stem, ext = _title_parts(filename)
        stem = stem[:200]
        if not stem:
            return TitleRun(stem, ext, [], "document" + ext)
        probe = re.sub(r"[_\-]", " ", stem)  # même longueur : positions identiques / same length: same offsets
        try:
            result = self.anonymize(probe, settings)
        except Exception as exc:
            log.warning("titre non masqué / title not masked: %s", type(exc).__name__)
            return TitleRun(stem, ext, None, "document" + ext)
        spans = [dict(s) for s in result.spans]
        if not spans:
            return TitleRun(stem, ext, spans, stem + ext)
        if all(s["tag"] for s in spans):
            parts: list[str] = []
            pos = 0
            for s in spans:
                parts.append(stem[pos:s["start"]])
                parts.append(s["tag"])
                pos = s["end"]
            parts.append(stem[pos:])
            return TitleRun(stem, ext, spans, "".join(parts) + ext)
        return TitleRun(stem, ext, spans, result.text + ext)

    # --- Divers / misc ---------------------------------------------------------------------------------------

    def prewarm(self) -> None:
        """En arrière-plan : un travailleur de conversion et l’instance `Anonymizer` courante / in the background: one
        conversion worker and the current `Anonymizer` instance."""
        with self._lock:
            if self._prewarm_started:
                return
            self._prewarm_started = True

        def run() -> None:
            t0 = time.perf_counter()
            try:
                self.anonymizer(load_settings())
                from gdprguardian.convert import prewarm

                prewarm(1)
                from gdprguardian.server.quality import prepare

                prepare()
            except Exception as exc:
                log.warning("préchauffage incomplet / prewarm incomplete: %s", type(exc).__name__)
            else:
                log.info("moteur préchauffé / engine prewarmed en %.0f ms", (time.perf_counter() - t0) * 1000)

        threading.Thread(target=run, name="gardien-prewarm", daemon=True).start()

    def versions(self) -> dict[str, Any]:
        out: dict[str, Any] = {"gdprguardian": None, "gdprguardian_core": None, "native": False,
                               "python": platform.python_version()}
        try:
            import gdprguardian

            out["gdprguardian"] = getattr(gdprguardian, "__version__", None)
            from gdprguardian import _native

            out["native"] = bool(_native.available())
        except Exception:
            pass
        try:
            from importlib.metadata import version

            out["gdprguardian_core"] = version("gdprguardian-core")
        except Exception:
            pass
        return out


ENGINE = Engine()  # construction légère, moteur chargé au premier usage / light, engine loaded on first use
