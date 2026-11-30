"""Tableurs fictifs pour l'export dans le format du document / fictitious spreadsheets for the same-format export.

Tous les noms, numéros, adresses et chemins sont inventés (numéros de démonstration ou invalides).
Every name, number, address and path is invented (demonstration or invalid numbers).

`PLANTED_*` : mots uniques posés là où le lecteur du moteur ne lit jamais (commentaires, zones de texte, validations,
en-têtes et pieds de page, noms définis, formats de nombre, texte phonétique, chemin absolu, partage, propriétés,
noms de tableaux, valeur d'attribut ODS, réglages, annotations, plages nommées…). Aucun ne doit rester dans le
fichier protégé. `PLANTED_*`: unique words placed where the engine's reader never reads; none may remain.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import re
import zipfile
from collections.abc import Callable

# Marqueurs xlsx jamais lus par le moteur / xlsx markers the engine never reads.
PLANTED_XLSX = (
    "Vandermolen", "Brasseur", "Fennimore", "Lindqvist", "Tremontin", "Bezombes", "Pivoine", "Corvec", "Ravenel",
    "Kerjean", "Delacombe", "Ombredane", "Escoffier", "Tirlemont", "Peyrolles", "Satsuma", "Maraval", "vbalthazar",
    "Morvandiau", "Quintard", "Arnaville", "Gribouillis", "Macrovert",
)
# Marqueurs ods jamais lus / ods markers never read.
PLANTED_ODS = (
    "Loupiac", "Annotatrix", "Valeurattribut", "Imprimante Rocamadour", "Feuilleactive", "Metacreateur",
    "Entetecahors", "Zonenommee", "Validatrice", "Lienfantome", "Cachequintard", "Nombrelitteral", "Gribouillis",
)
# Valeurs lues et masquées par le moteur (doivent disparaître) / values read and masked by the engine.
MASKED_XLSX = ("Dupont", "jean.dupont@example.com", "marie.martin@example.org", "06 98 76 54 32", "0612345678",
               "612345678", "06 11 22 33 44", "Lefebvre", "0601020304", "Garcia", "l.garcia@example.com", "Robert",
               "Moreau", "4970 1012 3456 7899", "Thomas Girard", "31118", "1985-03-12", "Lilas")


def _rewrite_zip(data: bytes, edits: dict[str, Callable[[bytes], bytes]], extra: dict[str, bytes] | None = None
                 ) -> bytes:
    src = zipfile.ZipFile(io.BytesIO(data))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            raw = src.read(info.filename)
            if info.filename in edits:
                raw = edits[info.filename](raw)
            dst.writestr(info.filename, raw)
        for name, raw in (extra or {}).items():
            dst.writestr(name, raw)
    return buf.getvalue()


def build_xlsx() -> bytes:
    """Classeur « clients » : tableau, formulaire, feuille masquée, en-tête sur deux lignes, tableau Excel, et des
    marqueurs dans toutes les parties que le moteur ne lit pas / "clients" workbook with markers everywhere."""
    import xlsxwriter

    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True})
    wb.set_properties({"title": "Dossier Vandermolen", "author": "Ottilie Brasseur", "company": "Société Fennimore",
                       "manager": "Gaspard Lindqvist", "comments": "Préparé pour Gaspard Lindqvist"})
    wb.set_custom_property("Responsable", "Gaspard Lindqvist")
    bold = wb.add_format({"bold": True})
    datef = wb.add_format({"num_format": "dd/mm/yyyy"})
    phonef = wb.add_format({"num_format": "0#########"})
    lit = wb.add_format({"num_format": '"Dossier Peyrolles "0.00'})
    red = wb.add_format({"font_color": "red"})

    ws = wb.add_worksheet("Clients")
    ws.write_string(0, 0, "Liste des clients 2026", bold)
    headers = ["Nom", "Prénom", "Téléphone", "SIRET", "Carte bancaire", "Email", "Commentaire",
               "Date de naissance", "Montant"]
    for c, h in enumerate(headers):
        ws.write_string(2, c, h, bold)
    ws.write_string(3, 0, "Dupont")
    ws.write_string(3, 1, "Jean")
    ws.write_number(3, 2, 612345678, phonef)
    ws.write_number(3, 3, 73282932000074)
    ws.write_number(3, 4, 4970101234567800)
    ws.write_url(3, 5, "mailto:jean.dupont@example.com", string="jean.dupont@example.com",
                 tip="Écrire à Sidonie Arnaville")
    ws.write_rich_string(3, 6, "Client fidèle, voir ", red, "Marie Martin", " au 06 11 22 33 44")
    ws.write_datetime(3, 7, dt.datetime(1985, 3, 12), datef)
    ws.write_number(3, 8, 1200.5, lit)
    ws.write_string(4, 0, "Martin")
    ws.write_string(4, 1, "Marie")
    ws.write_string(4, 2, "06 98 76 54 32")
    ws.write_number(4, 3, 55210055400013)
    ws.write_string(4, 4, "4970 1012 3456 7899")
    ws.write_string(4, 5, "marie.martin@example.org")
    ws.write_formula(4, 6, '=CONCATENATE("Contact : ","Paul Durand")', None, "Contact : Paul Durand")
    ws.write_datetime(4, 7, dt.datetime(1990, 7, 1), datef)
    ws.write_number(4, 8, 99)
    ws.write_string(5, 0, "Durand")
    ws.write_string(5, 1, "Paul")
    ws.write_string(5, 2, "0700000001")
    ws.write_number(5, 3, 40483304800022)
    ws.write_string(5, 5, "paul.durand@example.net")
    ws.write_string(5, 6, "RAS")
    ws.write_datetime(5, 7, dt.datetime(1979, 1, 30), datef)
    ws.write_number(5, 8, 10)
    ws.set_row(5, None, None, {"hidden": True})
    ws.write_string(6, 0, "Total")
    ws.write_formula(6, 8, "=SUM(I4:I6)", None, 1309.5)
    ws.set_column(8, 8, 12, None, {"hidden": True})
    ws.write_comment(3, 0, "Appeler Isaure Tremontin", {"author": "Clotaire Bezombes"})
    ws.data_validation(3, 10, 5, 10, {"validate": "list", "source": ["Anatole Pivoine", "Berthilde Corvec"],
                                       "input_title": "Responsable", "input_message": "Choisir Léontine Ravenel"})
    ws.set_header("&LConfidentiel Mirabelle Kerjean&RPage &P")
    ws.set_footer("&CTél. Prosper Delacombe")
    ws.conditional_format(3, 0, 5, 0, {"type": "text", "criteria": "containing", "value": "Gribouillis",
                                        "format": red})
    ws.insert_textbox(10, 1, "Note : rappeler Fulbert Ombredane", {"width": 300, "height": 50})
    ws.autofilter(2, 0, 6, 8)
    ws.filter_column(0, "x == Gribouillis")

    ws2 = wb.add_worksheet("Jean Dupont")
    form = [("Nom :", "Lefebvre"), ("Prénom :", "Sophie"), ("Téléphone :", "0601020304"),
            ("Adresse :", "12 rue des Lilas, 75011 Paris"), ("Né le :", "14/02/1975")]
    for r, (label, value) in enumerate(form):
        ws2.write_string(r, 0, label, bold)
        ws2.write_string(r, 1, value)

    ws3 = wb.add_worksheet("Secret")
    ws3.write_string(0, 0, "Nom")
    ws3.write_string(0, 1, "Téléphone")
    ws3.write_string(1, 0, "Philomène Quintard")
    ws3.write_string(1, 1, "0699999999")
    ws3.hide()

    ws4 = wb.add_worksheet("Double")
    ws4.merge_range(0, 1, 0, 2, "Contact Robert", bold)
    ws4.write_string(0, 0, "Identité", bold)
    ws4.write_string(1, 0, "Nom", bold)
    ws4.write_string(1, 1, "Téléphone", bold)
    ws4.write_string(1, 2, "Email", bold)
    ws4.write_row(2, 0, ["Garcia", "0611111111", "l.garcia@example.com"])
    ws4.write_row(3, 0, ["Roux", "0622222222", "c.roux@example.com"])
    ws4.write_row(4, 0, ["Fournier", "0633333333", "a.fournier@example.com"])

    ws5 = wb.add_worksheet("Tableau")
    ws5.add_table(0, 0, 3, 2, {"name": "Clients_Morvandiau", "columns": [{"header": "Nom"}, {"header": "Ville"},
                                                                         {"header": "Téléphone"}],
                               "data": [["Moreau", "Lyon", "0644444444"], ["Laurent", "Nantes", "0655555555"],
                                        ["Simon", "Lille", "0666666666"]]})

    wb.define_name("Salaire_Escoffier", "=Clients!$I$4")
    wb.define_name("Responsable", '="Gonzague Tirlemont"')
    wb.close()
    data = buf.getvalue()

    def sst(raw: bytes) -> bytes:
        text = raw.decode()
        return text.replace("<si><t>Dupont</t></si>",
                            '<si><t>Dupont</t><rPh sb="0" eb="6"><t>Phonetique Hiroko Satsuma</t></rPh>'
                            '<phoneticPr fontId="1"/></si>', 1).encode()

    def workbook(raw: bytes) -> bytes:
        text = raw.decode()
        text = text.replace("<workbookPr", '<fileSharing userName="Eudoxie Maraval" readOnlyRecommended="1"/>'
                                           "<workbookPr", 1)
        text = text.replace("</workbook>", '<extLst><ext uri="{X}" xmlns:x15ac="http://schemas.microsoft.com/office/'
                                           'spreadsheetml/2010/11/ac"><x15ac:absPath url="C:\\Users\\vbalthazar\\'
                                           'Documents\\"/></ext></extLst></workbook>', 1)
        return text.encode()

    def sheet1(raw: bytes) -> bytes:
        text = raw.decode()
        return re.sub(r'(<row r="4"[^>]*>.*?)(</row>)',
                      lambda m: m.group(1) + '<c r="L4" t="inlineStr"><is><t>Inline Thomas Girard</t></is></c>'
                      + m.group(2), text, count=1, flags=re.S).encode()

    return _rewrite_zip(data, {"xl/sharedStrings.xml": sst, "xl/workbook.xml": workbook,
                               "xl/worksheets/sheet1.xml": sheet1})


def build_xlsm(xlsx: bytes) -> bytes:
    """Le même classeur avec un projet de macros (factice) / the same workbook with a (fake) macro project."""
    def types(raw: bytes) -> bytes:
        raw = raw.replace(b"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml",
                          b"application/vnd.ms-excel.sheet.macroEnabled.main+xml")
        return raw.replace(b'<Default Extension="xml"', b'<Default Extension="bin" ContentType='
                           b'"application/vnd.ms-office.vbaProject"/><Default Extension="xml"')

    def rels(raw: bytes) -> bytes:
        return raw.replace(b"</Relationships>", b'<Relationship Id="rIdV" Type="http://schemas.microsoft.com/office/'
                           b'2006/relationships/vbaProject" Target="vbaProject.bin"/></Relationships>')

    return _rewrite_zip(xlsx, {"[Content_Types].xml": types, "xl/_rels/workbook.xml.rels": rels},
                        {"xl/vbaProject.bin": b"\xd0\xcf\x11\xe0 fake VBA Attribute VB_Name = Module_Macrovert"})


def build_offset_xlsx() -> bytes:
    """Tableau qui commence en C5, et tableau de 22 colonnes (rendu en fiches) / table at C5, wide table."""
    import xlsxwriter

    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True})
    ws = wb.add_worksheet("Décalée")
    ws.write_row(4, 2, ["Nom", "Téléphone", "Ville"])
    ws.write_row(5, 2, ["Lemaire", "0688888888", "Rennes"])
    ws.write_row(6, 2, ["Perrin", "0699999990", "Brest"])
    ws2 = wb.add_worksheet("Large")
    headers = [f"Champ {i}" for i in range(1, 23)]
    headers[0], headers[1] = "Nom", "Email"
    ws2.write_row(0, 0, headers)
    ws2.write_row(1, 0, ["Collet", "m.collet@example.com"] + [f"v{i}" for i in range(20)])
    wb.close()
    return buf.getvalue()


_CT = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/'
       'package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.'
       'relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook'
       '.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override '
       'PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml'
       '.worksheet+xml"/><Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-'
       'officedocument.spreadsheetml.sharedStrings+xml"/></Types>')
_RELS = ('<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
         'relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
         'relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
_WB = ('<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/'
       'main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="F" '
       'sheetId="1" r:id="rId1"/></sheets></workbook>')
_WBRELS = ('<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/'
           '2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
           'relationships/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="http://schemas.'
           'openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>'
           '</Relationships>')


def handmade_xlsx(sheet_data: str, sst: list[str]) -> bytes:
    """Classeur écrit à la main (une feuille « F ») pour les cas limites du lecteur / hand-written workbook."""
    sst_xml = ('<?xml version="1.0" encoding="UTF-8"?><sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/'
               '2006/main">' + "".join(sst) + "</sst>")
    sheet = ('<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/'
             '2006/main"><sheetData>' + sheet_data + "</sheetData></worksheet>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, text in (("[Content_Types].xml", _CT), ("_rels/.rels", _RELS), ("xl/workbook.xml", _WB),
                           ("xl/_rels/workbook.xml.rels", _WBRELS), ("xl/sharedStrings.xml", sst_xml),
                           ("xl/worksheets/sheet1.xml", sheet)):
            z.writestr(name, text)
    return buf.getvalue()


def build_edges_xlsx() -> bytes:
    """Cas limites du lecteur : texte riche rogné, _xHHHH_, cellules sans « r », erreur connue, formules /
    reader edge cases: trimmed rich text, _xHHHH_, cells without "r", known error, formulas."""
    sst = ["<si><t>Nom</t></si>",
           "<si><r><rPr><b/></rPr><t>Mme </t></r><r><t>Claire</t></r><r><t xml:space=\"preserve\"> Vidal</t></r></si>",
           "<si><t>Note</t></si>",
           "<si><t>a_x000D_b</t></si>",
           "<si><t>Inutilisée Odile Gribouillis</t></si>"]
    rows = ('<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>2</v></c></row>'
            '<row r="2"><c r="A2" t="s"><v>1</v></c><c r="B2" t="e"><v>#N/A</v></c><c><v>42</v></c>'
            '<c t="inlineStr"><is><t>sans ref Lucie Brun</t></is></c></row>'
            '<row r="3"><c r="A3" t="str"><f>"Agnès "&amp;"Roy"</f><v>Agnès Roy</v></c>'
            '<c r="B3" t="s"><v>3</v></c><c r="C3"><f>1/0</f></c></row>')
    return handmade_xlsx(rows, sst)


def error_code_xlsx() -> bytes:
    """Une cellule d'erreur au code inconnu (le lecteur refuse la feuille) / an error cell with an unknown code."""
    rows = ('<row r="1"><c r="A1" t="s"><v>0</v></c></row>'
            '<row r="2"><c r="A2" t="e"><v>Jean Gribouillis</v></c></row>')
    return handmade_xlsx(rows, ["<si><t>Nom</t></si>"])


def forged_table_xlsx() -> bytes:
    """Tableau Excel dont les noms de colonnes ne sont pas les cellules d'en-tête / forged table column names."""
    import xlsxwriter

    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True})
    ws = wb.add_worksheet("Liste")
    ws.add_table(0, 0, 2, 1, {"name": "Personnes", "columns": [{"header": "Nom"}, {"header": "Ville"}],
                              "data": [["Moreau", "Lyon"], ["Laurent", "Nantes"]]})
    wb.close()

    def table(raw: bytes) -> bytes:
        return raw.replace(b'name="Nom"', b'name="Gaspard Lindqvist"', 1)

    return _rewrite_zip(buf.getvalue(), {"xl/tables/table1.xml": table})


def big_xlsx(rows: int) -> bytes:
    import xlsxwriter

    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True})
    ws = wb.add_worksheet("Liste")
    ws.write_row(0, 0, ["Nom", "Ville", "Téléphone"])
    for r in range(1, rows + 1):
        ws.write_row(r, 0, [f"Client{r}", "Lyon", f"06{r:08d}"])
    wb.close()
    return buf.getvalue()


# --- CSV ----------------------------------------------------------------------------------------------------------

CSV_ROWS = [["Nom", "Prénom", "Téléphone", "Email", "Commentaire"],
            ["Dupont", "Jean", "0612345678", "jean.dupont@example.com", 'Dit "urgent"; rappeler Marie Martin'],
            ["Martin", "Marie", "06 98 76 54 32", "marie.martin@example.org", "Ligne\nsur deux"],
            ["Durand", "Paul", "0700000001", "paul.durand@example.net", "1 234,50"]]


def _csv(delim: str, quote_all: bool = False, eol: str = "\r\n") -> str:
    out = io.StringIO()
    writer = csv.writer(out, delimiter=delim, lineterminator=eol,
                        quoting=csv.QUOTE_ALL if quote_all else csv.QUOTE_MINIMAL)
    writer.writerows(CSV_ROWS)
    return out.getvalue()


def build_csvs() -> dict[str, bytes]:
    """Les cinq variantes de l'étude : cp1252 « ; », UTF-8 avec BOM tout entre guillemets, TSV, UTF-16, « | » /
    the study's five variants."""
    return {
        "semicolon_cp1252.csv": _csv(";").encode("cp1252"),
        "comma_utf8bom.csv": b"\xef\xbb\xbf" + _csv(",", quote_all=True, eol="\n").encode("utf-8"),
        "tab.tsv": _csv("\t").encode("utf-8"),
        "utf16.csv": _csv(";").encode("utf-16"),
        "pipe.csv": _csv("|").encode("utf-8"),
    }


# --- ODS ----------------------------------------------------------------------------------------------------------

ODS_CONTENT = """<?xml version="1.0" encoding="UTF-8"?>
<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
 xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0"
 xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"
 xmlns:dc="http://purl.org/dc/elements/1.1/"
 xmlns:xlink="http://www.w3.org/1999/xlink"
 xmlns:of="urn:oasis:names:tc:opendocument:xmlns:of:1.2"
 xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0"
 xmlns:number="urn:oasis:names:tc:opendocument:xmlns:datastyle:1.0"
 xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0"
 xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0"
 xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0"
 office:version="1.2">
<office:automatic-styles>
<number:number-style style:name="N1"><number:text>Nombrelitteral </number:text><number:number number:decimal-places="0"/><number:text> €</number:text></number:number-style>
<style:style style:name="ce1" style:family="table-cell" style:data-style-name="N1"/>
<style:style style:name="ta1" style:family="table"><style:table-properties table:display="true"/></style:style>
<style:style style:name="ta2" style:family="table"><style:table-properties table:display="false"/></style:style>
</office:automatic-styles>
<office:body><office:spreadsheet>
<table:content-validations><table:content-validation table:name="val1" table:condition="of:cell-content-is-in-list(&quot;Validatrice Lambert&quot;;&quot;Nadia Benali&quot;)"/></table:content-validations>
<table:table table:name="Jean Dupont" table:style-name="ta1">
<table:table-column table:number-columns-repeated="4"/>
<table:table-row>
<table:table-cell office:value-type="string"><text:p>Nom</text:p></table:table-cell>
<table:table-cell office:value-type="string"><text:p>Prénom</text:p></table:table-cell>
<table:table-cell office:value-type="string"><text:p>Téléphone</text:p></table:table-cell>
<table:table-cell office:value-type="string"><text:p>Commentaire</text:p></table:table-cell>
</table:table-row>
<table:table-row>
<table:table-cell office:value-type="string"><text:p>Dupont</text:p>
<office:annotation><dc:creator>Annotatrix Loupiac</dc:creator><text:p>Note Loupiac</text:p></office:annotation>
</table:table-cell>
<table:table-cell office:value-type="string"><text:p>Jean</text:p></table:table-cell>
<table:table-cell office:value-type="float" office:value="612345678" table:style-name="ce1"><text:p>0612345678</text:p></table:table-cell>
<table:table-cell office:value-type="string"><text:p>Voir <text:span>Marie</text:span><text:s/>Martin</text:p><text:p>second <text:a xlink:href="mailto:lienfantome@example.com">lien</text:a></text:p></table:table-cell>
</table:table-row>
<table:table-row table:number-rows-repeated="2">
<table:table-cell office:value-type="string"><text:p>Martin</text:p></table:table-cell>
<table:table-cell office:value-type="string"><text:p>Marie</text:p></table:table-cell>
<table:table-cell office:value-type="string" table:formula="of:=CONCATENATE(&quot;06 98&quot;;&quot; 76 54 32&quot;)"><text:p>06 98 76 54 32</text:p></table:table-cell>
<table:table-cell table:number-columns-repeated="1"/>
</table:table-row>
<table:table-row table:visibility="collapse">
<table:table-cell office:value-type="string"><text:p>Leroy</text:p></table:table-cell>
<table:table-cell office:value-type="string" office:string-value="Yannick Noel"><text:p>Valeurattribut Chantal</text:p></table:table-cell>
<table:table-cell office:value-type="string"><text:p>0677777777</text:p></table:table-cell>
<table:table-cell office:value-type="string" table:number-columns-spanned="1"><text:p>tab<text:tab/>et<text:line-break/>saut</text:p></table:table-cell>
</table:table-row>
<table:table-row>
<table:table-cell office:value-type="string"><text:p>Bonnet</text:p></table:table-cell>
<table:table-cell office:value-type="string" table:number-columns-spanned="2"><text:p>Eric</text:p></table:table-cell>
<table:covered-table-cell office:value-type="string"><text:p>Cache Couvert Ginette</text:p></table:covered-table-cell>
<table:table-cell><draw:frame draw:name="Cadre Gribouillis" svg:width="2cm" svg:height="1cm"><draw:text-box><text:p>Boite Gribouillis</text:p></draw:text-box></draw:frame></table:table-cell>
</table:table-row>
</table:table>
<table:table table:name="Cache" table:style-name="ta2">
<table:table-row><table:table-cell office:value-type="string"><text:p>Cachequintard Hubert</text:p></table:table-cell></table:table-row>
</table:table>
<table:named-expressions><table:named-range table:name="Zonenommee" table:base-cell-address="$'Jean Dupont'.$A$1" table:cell-range-address="$'Jean Dupont'.$A$1:.$D$4"/></table:named-expressions>
</office:spreadsheet></office:body></office:document-content>
"""  # noqa: E501 - XML de l'exemple sur des lignes entières / the sample's XML on whole lines

ODS_STYLES = ('<?xml version="1.0" encoding="UTF-8"?><office:document-styles '
              'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
              'xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" '
              'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
              'xmlns:number="urn:oasis:names:tc:opendocument:xmlns:datastyle:1.0" office:version="1.2">'
              '<office:styles><style:style style:name="Perso" style:display-name="Style Gribouillis" '
              'style:family="table-cell"/></office:styles>'
              '<office:master-styles><style:master-page style:name="Default"><style:header><text:p>'
              'Entetecahors Jean</text:p></style:header><style:footer><text:p>Pied Entetecahors</text:p>'
              '</style:footer></style:master-page></office:master-styles></office:document-styles>')


def build_ods(template: bool = False) -> bytes:
    """Classeur OpenDocument (une ligne XML, comme LibreOffice : calamine refuse les blancs entre éléments) /
    OpenDocument workbook, one XML line as LibreOffice writes it."""
    mimetype = "application/vnd.oasis.opendocument.spreadsheet" + ("-template" if template else "")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), mimetype)
        z.writestr("content.xml", ODS_CONTENT.replace(">\n<", "><"), zipfile.ZIP_DEFLATED)
        z.writestr("meta.xml", '<?xml version="1.0" encoding="UTF-8"?><office:document-meta '
                   'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
                   'xmlns:dc="http://purl.org/dc/elements/1.1/"><office:meta><dc:creator>Metacreateur Jean'
                   '</dc:creator></office:meta></office:document-meta>')
        z.writestr("styles.xml", ODS_STYLES)
        z.writestr("settings.xml", '<?xml version="1.0" encoding="UTF-8"?><office:document-settings '
                   'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
                   'xmlns:config="urn:oasis:names:tc:opendocument:xmlns:config:1.0" office:version="1.2">'
                   '<office:settings><config:config-item-set config:name="ooo:view-settings">'
                   '<config:config-item config:name="ActiveTable" config:type="string">Feuilleactive Jean'
                   '</config:config-item></config:config-item-set><config:config-item-set '
                   'config:name="ooo:configuration-settings"><config:config-item config:name="PrinterName" '
                   'config:type="string">Imprimante Rocamadour</config:config-item></config:config-item-set>'
                   '</office:settings></office:document-settings>')
        z.writestr("Thumbnails/thumbnail.png", b"\x89PNG fake Gribouillis")
        z.writestr("META-INF/manifest.xml", '<?xml version="1.0" encoding="UTF-8"?><manifest:manifest '
                   'xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.2">'
                   '<manifest:file-entry manifest:full-path="/" manifest:media-type="' + mimetype + '"/>'
                   '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>'
                   '<manifest:file-entry manifest:full-path="styles.xml" manifest:media-type="text/xml"/>'
                   '<manifest:file-entry manifest:full-path="meta.xml" manifest:media-type="text/xml"/>'
                   '<manifest:file-entry manifest:full-path="settings.xml" manifest:media-type="text/xml"/>'
                   '</manifest:manifest>')
    return buf.getvalue()


_ODS_NS = ('xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
           'xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" '
           'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
           'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
           'xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" '
           'xmlns:number="urn:oasis:names:tc:opendocument:xmlns:datastyle:1.0" '
           'xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0" '
           'xmlns:calcext="urn:org:documentfoundation:names:experimental:calc:xmlns:calcext:1.0" '
           'xmlns:loext="urn:org:documentfoundation:names:experimental:office:xmlns:loext:1.0" '
           'xmlns:zz="urn:example:zz"')


def odf_name(name: str) -> str:
    """Nom de style ODF tel que LibreOffice l'encode (« _ » → « _5f_ », espace → « _20_ ») / ODF-encoded name."""
    return "".join(ch if ch.isalnum() else f"_{ord(ch):02x}_" for ch in name)


def _ods_cell(text: str) -> str:
    return (f'<table:table-cell office:value-type="string" calcext:value-type="string"><text:p>{text}</text:p>'
            "</table:table-cell>")


def _ods_float(value: str, style: str) -> str:
    return (f'<table:table-cell table:style-name="{style}" office:value-type="float" office:value="{value}" '
            f'calcext:value-type="float"><text:p>{value}</text:p></table:table-cell>')


def build_libreoffice_ods(sheet: str = "Laurent Exemple") -> bytes:
    """Classeur comme LibreOffice l'écrit après l'ouverture d'un classeur Excel : un style de page par feuille, nommé
    d'après elle (« PageStyle_<feuille> »), un style de cellule nommé d'après une personne, un format de nombre avec
    texte intercalé et titre, une image de fond intégrée, un attribut étranger ; marqueurs « Zk… » partout où le
    moteur ne lit jamais / workbook as LibreOffice writes it after opening an Excel workbook, with markers where the
    engine never reads. Valeurs fictives / fictitious values."""
    page = "PageStyle_" + odf_name(sheet)
    auto = ('<office:automatic-styles>'
            '<number:number-style style:name="N100" number:title="Zknumtitle"><number:number '
            'number:decimal-places="0" number:min-integer-digits="3"><number:embedded-text number:position="2">'
            'Zkembedded</number:embedded-text></number:number><number:text> Zk</number:text>'
            '<number:text>numtext</number:text></number:number-style>'
            '<number:number-style style:name="N101"><number:number number:min-integer-digits="1"/>'
            '<number:text> km</number:text></number:number-style>'
            '<style:style style:name="co1" style:family="table-column"><style:table-column-properties '
            'fo:break-before="auto" style:column-width="2.258cm"/></style:style>'
            '<style:style style:name="ro1" style:family="table-row"><style:table-row-properties '
            'style:row-height="0.452cm" fo:break-before="auto" style:use-optimal-row-height="true"/></style:style>'
            f'<style:style style:name="ta1" style:family="table" style:master-page-name="{page}">'
            '<style:table-properties table:display="true" style:writing-mode="lr-tb" '
            'zz:contact="Zkforeignattr"/></style:style>'
            '<style:style style:name="ce1" style:family="table-cell" style:parent-style-name="Camille_20_Fictive" '
            'style:data-style-name="N100"/>'
            '<style:style style:name="ce2" style:family="table-cell" style:parent-style-name="Default" '
            'style:data-style-name="N101"><style:table-cell-properties fo:background-color="#ffff00"/></style:style>'
            '</office:automatic-styles>')
    body = (f'<table:table table:name="{sheet}" table:style-name="ta1"><table:table-column table:style-name="co1" '
            'table:number-columns-repeated="3" table:default-cell-style-name="Default"/>'
            '<table:table-row table:style-name="ro1">' + _ods_cell("Nom") + _ods_cell("Courriel")
            + _ods_cell("Montant") + '</table:table-row><table:table-row table:style-name="ro1">'
            + _ods_cell("Laurent Exemple") + _ods_cell("laurent.exemple@exemple.fr") + _ods_float("42", "ce1")
            + '</table:table-row><table:table-row table:style-name="ro1">' + _ods_cell("Camille Fictive")
            + _ods_cell("camille.fictive@exemple.fr") + _ods_float("7", "ce2") + "</table:table-row></table:table>")
    content = ('<?xml version="1.0" encoding="UTF-8"?>'
               f'<office:document-content {_ODS_NS} office:version="1.3">{auto}<office:body><office:spreadsheet>'
               f'{body}</office:spreadsheet></office:body></office:document-content>')
    styles = ('<?xml version="1.0" encoding="UTF-8"?>'
              f'<office:document-styles {_ODS_NS} office:version="1.3"><office:styles>'
              '<style:default-style style:family="table-cell"><style:paragraph-properties '
              'style:tab-stop-distance="1.25cm"/></style:default-style>'
              '<style:style style:name="Default" style:family="table-cell"/>'
              '<style:style style:name="Camille_20_Fictive" style:display-name="Camille Fictive" '
              'style:family="table-cell" style:parent-style-name="Default"><style:table-cell-properties>'
              '<style:background-image><office:binary-data>WmtiaW5hcnlpbWFnZQ==</office:binary-data>'
              '</style:background-image></style:table-cell-properties></style:style>'
              '<style:style style:name="Zkcellstylename" style:family="table-cell" '
              'style:parent-style-name="Default"/></office:styles>'
              '<office:automatic-styles><style:page-layout style:name="pm1"><style:page-layout-properties '
              'style:writing-mode="lr-tb"/><style:header-style/></style:page-layout></office:automatic-styles>'
              '<office:master-styles><style:master-page style:name="Default" style:page-layout-name="pm1">'
              '<style:header><text:p>Zkheader</text:p></style:header></style:master-page>'
              f'<style:master-page style:name="{page}" style:display-name="PageStyle_{sheet}" '
              'style:page-layout-name="pm1"><style:header><style:region-left><text:p>Zkregion</text:p>'
              '</style:region-left></style:header></style:master-page></office:master-styles>'
              '</office:document-styles>')
    manifest = ('<?xml version="1.0" encoding="UTF-8"?><manifest:manifest '
                'xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.3">'
                '<manifest:file-entry manifest:full-path="/" manifest:version="1.3" '
                'manifest:media-type="application/vnd.oasis.opendocument.spreadsheet"/>'
                '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>'
                '<manifest:file-entry manifest:full-path="styles.xml" manifest:media-type="text/xml"/>'
                '</manifest:manifest>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/vnd.oasis.opendocument.spreadsheet")
        for name, text in (("content.xml", content), ("styles.xml", styles), ("META-INF/manifest.xml", manifest)):
            z.writestr(name, text, zipfile.ZIP_DEFLATED)
    return buf.getvalue()


_STYLED_CT = _CT.replace("</Types>", '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-'
                         'officedocument.spreadsheetml.styles+xml"/></Types>')
_STYLED_WBRELS = _WBRELS.replace("</Relationships>", '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/'
                                 'officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
NUMFMT_STYLES = (
    '<?xml version="1.0" encoding="UTF-8"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/'
    'main" xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
    'xmlns:x14ac="http://schemas.microsoft.com/office/spreadsheetml/2009/9/ac" mc:Ignorable="x14ac">'
    '<numFmts count="3"><numFmt numFmtId="164" formatCode="0\\ \\C\\a\\m\\i\\l\\l\\e\\ \\F\\i\\c\\t\\i\\v\\e"/>'
    '<numFmt numFmtId="165" formatCode="#,##0;[Red]\\-#,##0;\\Z\\k\\z\\e\\r\\o"/>'
    '<numFmt numFmtId="166" formatCode="0\\ &quot;km&quot;"/></numFmts>'
    '<fonts count="1" x14ac:knownFonts="1"><font><sz val="11"/><name val="Calibri"/></font></fonts>'
    '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
    '</fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
    '<cellXfs count="4"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
    '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
    '<xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
    '<xf numFmtId="166" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs>'
    '<cellStyles count="2"><cellStyle name="Zkbuiltinname" xfId="0" builtinId="0"/>'
    '<cellStyle name="Camille Fictive" xfId="0"/></cellStyles>'
    '<dxfs count="1"><dxf><numFmt numFmtId="170" formatCode="0\\ \\Z\\k\\d\\x\\f"/></dxf></dxfs>'
    '<tableStyles count="0"/><extLst><ext uri="{X}" xmlns:x14="http://schemas.microsoft.com/office/spreadsheetml/'
    '2009/9/main"><x14:slicerStyles defaultSlicerStyle="Zkslicerstyle"/></ext></extLst></styleSheet>')


def styled_xlsx(sheet_data: str, sst: list[str], styles: str = NUMFMT_STYLES) -> bytes:
    """Classeur écrit à la main avec ses styles (une feuille « F ») / hand-written workbook with its styles."""
    sst_xml = ('<?xml version="1.0" encoding="UTF-8"?><sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/'
               '2006/main">' + "".join(sst) + "</sst>")
    sheet = ('<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/'
             '2006/main"><sheetData>' + sheet_data + "</sheetData></worksheet>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, text in (("[Content_Types].xml", _STYLED_CT), ("_rels/.rels", _RELS), ("xl/workbook.xml", _WB),
                           ("xl/_rels/workbook.xml.rels", _STYLED_WBRELS), ("xl/sharedStrings.xml", sst_xml),
                           ("xl/styles.xml", styles), ("xl/worksheets/sheet1.xml", sheet)):
            z.writestr(name, text)
    return buf.getvalue()


def build_numfmt_xlsx() -> bytes:
    """Nombres affichés avec des formats dont les lettres sont échappées une à une (« \\C\\a\\m… »), un format de
    mise en forme conditionnelle (dxf), un style intégré au nom étrange, un style personnel nommé d'après une personne
    / numbers shown with backslash-escaped formats, a dxf format, odd built-in and personal style names."""
    rows = ('<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
            '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2" s="1"><v>7</v></c></row>'
            '<row r="3"><c r="A3" t="s"><v>3</v></c><c r="B3" s="2"><v>0</v></c></row>'
            '<row r="4"><c r="A4" t="s"><v>4</v></c><c r="B4" s="3"><v>12</v></c></row>')
    sst = ["<si><t>Nom</t></si>", "<si><t>Valeur</t></si>", "<si><t>Camille Fictive</t></si>",
           "<si><t>Laurent Exemple</t></si>", "<si><t>Distance</t></si>"]
    return styled_xlsx(rows, sst)


def build_rich_spaces_xlsx() -> bytes:
    """Cellule en partie en gras, espaces au bord des morceaux (Excel écrit xml:space="preserve") / partly bold cell
    with spaces at the run edges."""
    import xlsxwriter

    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True})
    bold = wb.add_format({"bold": True})
    ws = wb.add_worksheet("Suivi")
    ws.write_string(0, 0, "Nom")
    ws.write_string(0, 1, "Note")
    ws.write_string(1, 0, "Camille Fictive")
    ws.write_rich_string(1, 1, "Elle a des ", bold, "dettes importantes", " envers sa banque.")
    wb.close()
    return buf.getvalue()


def repack(data: bytes, edits: dict[str, Callable[[bytes], bytes]]) -> bytes:
    """Le même paquet, quelques parties modifiées ; « mimetype » ODF gardé en tête et stocké / the same package with
    a few parts edited; an ODF mimetype stays first and stored."""
    src = zipfile.ZipFile(io.BytesIO(data))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as dst:
        for info in src.infolist():
            raw = src.read(info.filename)
            if info.filename in edits:
                raw = edits[info.filename](raw)
            dst.writestr(info.filename, raw, zipfile.ZIP_STORED if info.filename == "mimetype"
                         else zipfile.ZIP_DEFLATED)
    return buf.getvalue()


# --- Aides des tests (processus courant, sans bac à sable) / test helpers (in-process, no sandbox) ----------------

def engine_options(**changes: object) -> object:
    from gdprguardian.documents import DocumentOptions

    from gardien.engine import CONVERT_TIMEOUT_S, MAX_BYTES

    return DocumentOptions(timeout_s=CONVERT_TIMEOUT_S, max_bytes=MAX_BYTES, **changes)


def anonymizer() -> object:
    from gardien.engine import ENGINE
    from gardien.settings import Settings

    return ENGINE.anonymizer(Settings())


def capture_doc(data: bytes, ext: str, **changes: object) -> tuple:
    """(résultat du moteur, capture, code) / (engine result, capture, code)."""
    from gardien.samefmt.sheets import capture

    return capture.run(data, "document" + ext, anonymizer(), engine_options(**changes))


def protect_job(data_ext: str, result: object, cap: object, target: object = None) -> object:
    from gardien.samefmt.sheets import sheetmap
    from gardien.samefmt.types import FAMILY, ProtectJob

    payload = sheetmap.job_payload(cap, result.markdown, "fr")
    return ProtectJob(target or FAMILY[data_ext], data_ext, "fr", "", result.markdown, [], payload["values"],
                      payload)


def run_protect(data: bytes | None, job: object) -> tuple[dict, bytes | None]:
    """La cible du processus isolé, appelée ici : (méta de la réponse, fichier) / the isolated target, called here."""
    import base64

    from gardien.samefmt import worker
    from gardien.samefmt.types import dump_protect_job

    body = worker.protect(data, dump_protect_job(job))
    return body.meta, (base64.b64decode(body.text) if body.meta.get("ok") else None)


def run_finalize(data: bytes, job: object, meta: dict, final_md: str, ops: list, excerpts: list[str],
                 units: list | None = None) -> tuple[dict, bytes | None]:
    import base64

    from gardien.samefmt import worker
    from gardien.samefmt.types import FinalJob, dump_final_job, unit_from_json

    if units is None:
        units = [unit_from_json(u) for u in meta["units"]]
    final_job = FinalJob(job.target, units, meta["meta"], job.protected_md, final_md, ops, excerpts)
    body = worker.finalize(data, dump_final_job(final_job))
    return body.meta, (base64.b64decode(body.text) if body.meta.get("ok") else None)


def sections_of(markdown: str) -> list[dict]:
    from gardien.sections import split_sections

    sections = [s.to_dict() for s in split_sections(markdown)]
    for s in sections:
        s["findings"] = []
    return sections


def final_ops(markdown: str, decisions_by_heading: dict[str, dict]) -> tuple[str, list, list[str]]:
    """(final_md, opérations, extraits) pour des décisions données par titre de passage (fin du titre) / for
    decisions keyed by the end of a section heading."""
    from gardien import masking

    sections = sections_of(markdown)
    decisions: dict[str, dict] = {}
    for s in sections:
        for suffix, decision in decisions_by_heading.items():
            if (s["heading"] or "").endswith(suffix):
                decisions[s["id"]] = decision
    plan = masking.final_plan(markdown, sections, decisions)
    final_md, _counts = masking.build_final(markdown, sections, decisions)
    assert plan.text == final_md
    excerpts = [e["text"] for d in decisions.values() for e in d.get("excerpts", [])]
    return final_md, [(o.start, o.end, o.tag, o.kind) for o in plan.ops], excerpts


def excerpt(category: str, text: str) -> dict:
    return {"category": category, "text": text, "start": None, "end": None}


def reread_cells(data: bytes, ext: str) -> list[tuple[str, dict[tuple[int, int], str]]]:
    """Relecture par le lecteur du moteur : [(nom, {(ligne, colonne): texte})] / read back by the engine's reader."""
    from gardien.samefmt.sheets import reread

    return reread(data, ext, ("VRAI", "FAUX"))


def expected_cells(job: object) -> list[dict[tuple[int, int], str]]:
    """Cellules non vides attendues de chaque feuille (sorties du moteur) / expected non-empty cells per sheet."""
    out = []
    for sheet in job.cells["sheets"]:
        cells = {}
        for row, col, output, _raw, _changed, pad, *_rest in sheet["cells"]:
            if output and not output.isspace():
                cells[(row, col)] = (output, pad)
        out.append(cells)
    return out


def mismatches(data: bytes, ext: str, job: object) -> int:
    """Écarts entre la relecture et les sorties du moteur (0 attendu) / mismatches between read-back and outputs."""
    bad = 0
    got = reread_cells(data, ext)
    want = expected_cells(job)
    if len(got) != len(want):
        return 1 + abs(len(got) - len(want))
    for (_name, cells), expected in zip(got, want, strict=True):
        for key in set(cells) | set(expected):
            text = cells.get(key)
            output, pad = expected.get(key, (None, 0))
            if pad and text is not None:
                text = text.zfill(pad)
            bad += text != output
    return bad


def all_text(data: bytes) -> str:
    """Tout le texte d'un paquet zip, ou d'un fichier texte : octets bruts décodés, nœuds de texte et valeurs
    d'attributs de chaque partie XML / all the text of a zip package or text file."""
    if not data.startswith(b"PK"):
        for codec in ("utf-8-sig", "utf-16", "cp1252"):
            try:
                return data.decode(codec)
            except UnicodeDecodeError:
                continue
        return data.decode("latin-1")
    from lxml import etree

    pieces: list[str] = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for info in z.infolist():
            raw = z.read(info.filename)
            pieces.append(info.filename)
            pieces.append(raw.decode("utf-8", errors="replace"))
            try:
                root = etree.fromstring(raw, etree.XMLParser(resolve_entities=False, no_network=True))
            except etree.XMLSyntaxError:
                continue
            for el in root.iter():
                if el.text:
                    pieces.append(el.text)
                if el.tail:
                    pieces.append(el.tail)
                if isinstance(el.tag, str):
                    pieces.extend(el.attrib.values())
            pieces.append("".join(root.itertext()))
    return "\n".join(pieces)


__all__ = ["CSV_ROWS", "MASKED_XLSX", "NUMFMT_STYLES", "PLANTED_ODS", "PLANTED_XLSX", "all_text", "anonymizer",
           "big_xlsx", "build_csvs", "build_edges_xlsx", "build_libreoffice_ods", "build_numfmt_xlsx", "build_ods",
           "build_offset_xlsx", "build_rich_spaces_xlsx", "build_xlsm", "build_xlsx", "capture_doc",
           "engine_options", "error_code_xlsx", "excerpt", "expected_cells", "final_ops", "forged_table_xlsx",
           "handmade_xlsx", "mismatches", "odf_name", "protect_job", "repack", "reread_cells", "run_finalize",
           "run_protect", "sections_of", "styled_xlsx"]
