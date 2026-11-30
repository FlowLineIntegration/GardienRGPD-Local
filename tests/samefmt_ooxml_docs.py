"""Documents Word et PowerPoint fictifs pour l'export dans le format du document / fictitious Word and PowerPoint files.

« Évier de cuisine » : un marqueur unique par cachette possible du texte (Kdx… dans le .docx, Kpp… dans le .pptx), pour
vérifier qu'aucun texte que le convertisseur n'a pas lu ne reste dans le fichier protégé. Lettre réaliste : noms coupés
entre des courses de mise en forme, tableau, note, zone de texte, champs, révisions, commentaire, lien. Toutes les
valeurs sont inventées. Kitchen sinks: one unique marker per place where text can hide; a realistic letter; all
values are invented.
"""

from __future__ import annotations

import io
import re
import struct
import zipfile
import zlib

HDR = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
CT = "application/vnd.openxmlformats-officedocument."
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
      'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture" '
      'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
      'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape" '
      'xmlns:wpg="http://schemas.microsoft.com/office/word/2010/wordprocessingGroup" '
      'xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office" '
      'xmlns:w10="urn:schemas-microsoft-com:office:word" '
      'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math" '
      'xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml" '
      'xmlns:w15="http://schemas.microsoft.com/office/word/2012/wordml" '
      'xmlns:dgm="http://schemas.openxmlformats.org/drawingml/2006/diagram" '
      'xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
      'mc:Ignorable="w14 w15"')
DOCX_MARKER = re.compile(r"Kdx[0-9]+[a-z]*")
PPTX_MARKER = re.compile(r"Kpp[0-9]+[a-z]*")


# --- Petits fichiers / small files -------------------------------------------------------------------------------

def engine_job(data: bytes, ext: str, lang: str = "fr") -> tuple[object, object, object]:
    """Conversion et masquage par le vrai moteur (comme Pipeline._process), puis le travail du processus isolé /
    conversion and masking by the real engine, then the sandbox job. Rend (converted, anonymized, ProtectJob)."""
    from gardien.engine import ENGINE
    from gardien.samefmt.errors import SamefmtError
    from gardien.samefmt.types import FAMILY, ProtectJob
    from gardien.settings import Settings

    converted = ENGINE.convert(data, "document" + ext)
    anonymized = ENGINE.anonymize(converted.markdown, Settings())
    spans = []
    for s in anonymized.spans:
        if not s["tag"]:
            raise SamefmtError("file_positions")
        spans.append((int(s["start"]), int(s["end"]), str(s["tag"])))
    values = [converted.markdown[s:e] for s, e, _t in spans]
    job = ProtectJob(FAMILY[ext], ext, lang, converted.markdown, anonymized.text, spans, values, None)
    return converted, anonymized, job


def run_worker_protect(data: bytes, job: object) -> tuple[bytes, dict]:
    """La cible du processus isolé, appelée ici (contrôles génériques compris) ; lève SamefmtError sur un refus /
    the sandbox target, called in process (generic checks included); raises SamefmtError on a refusal."""
    import base64

    from gardien.samefmt import worker
    from gardien.samefmt.errors import SamefmtError
    from gardien.samefmt.types import dump_protect_job

    reply = worker.protect(data, dump_protect_job(job))
    if reply.meta.get("ok") is not True:
        raise SamefmtError(reply.meta.get("code", "file_internal"))
    return base64.b64decode(reply.text), reply.meta


def run_worker_finalize(data: bytes, units: list, meta: dict, protected_md: str, final_md: str, ops: list,
                        excerpts: list[str], target: object) -> bytes:
    import base64

    from gardien.samefmt import worker
    from gardien.samefmt.errors import SamefmtError
    from gardien.samefmt.types import FinalJob, dump_final_job

    job = FinalJob(target, units, meta, protected_md, final_md, ops, excerpts)
    reply = worker.finalize(data, dump_final_job(job))
    if reply.meta.get("ok") is not True:
        raise SamefmtError(reply.meta.get("code", "file_internal"))
    return base64.b64decode(reply.text)


def all_texts(data: bytes) -> list[str]:
    """Chaque nœud de texte et chaque valeur d'attribut de chaque partie XML, et les octets des autres parties (en
    latin-1) / every text node and attribute value of every XML part, and the bytes of the other parts."""
    from lxml import etree

    out: list[str] = []
    for name, blob in read_zip(data).items():
        out.append(name)
        if blob[:4] == b"PK\x03\x04":  # paquet incorporé (classeur d'un graphique…) / embedded package
            out.extend(all_texts(blob))
            continue
        try:
            root = etree.fromstring(blob, etree.XMLParser(resolve_entities=False, no_network=True))
        except etree.XMLSyntaxError:
            out.append(blob.decode("latin-1"))
            continue
        for el in root.iter():
            if isinstance(el.tag, str):
                out.extend(el.attrib.values())
            out.extend(x for x in (el.text, el.tail) if x)
    return out


def png(text: str = "") -> bytes:
    """PNG 1×1 valide ; `text` dans un bloc tEXt (retrouvé si l'image restait) / valid 1x1 PNG, text in a tEXt chunk."""
    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00\xff\xff\xff")
    extra = chunk(b"tEXt", b"Comment\x00" + text.encode("latin-1")) if text else b""
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + extra + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def jpeg(text: str = "") -> bytes:
    """Faux JPEG (début, commentaire, fin) : jamais décodé ici / fake JPEG (SOI, comment, EOI): never decoded here."""
    body = text.encode("latin-1")
    return b"\xff\xd8\xff\xfe" + struct.pack(">H", len(body) + 2) + body + b"\xff\xd9"


def write_zip(parts: dict[str, bytes | str], first: str | None = "[Content_Types].xml") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        order = ([first] if first and first in parts else []) + [n for n in parts if n != first]
        for name in order:
            data = parts[name]
            z.writestr(zipfile.ZipInfo(name, (2020, 1, 1, 0, 0, 0)),
                       data.encode("utf-8") if isinstance(data, str) else data, compress_type=zipfile.ZIP_DEFLATED)
    return buf.getvalue()


def read_zip(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {n: z.read(n) for n in z.namelist()}


def mini_xlsx(cells: list[str]) -> bytes:
    """Classeur minimal (chaînes en ligne) pour les objets incorporés / minimal workbook for embedded objects."""
    rows = "".join(f'<row r="{i}"><c r="A{i}" t="inlineStr"><is><t>{v}</t></is></c></row>'
                   for i, v in enumerate(cells, 1))
    sml = "application/vnd.openxmlformats-officedocument.spreadsheetml."
    return write_zip({
        "[Content_Types].xml": (
            f'{HDR}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            f'<Override PartName="/xl/workbook.xml" ContentType="{sml}sheet.main+xml"/>'
            f'<Override PartName="/xl/worksheets/sheet1.xml" ContentType="{sml}worksheet+xml"/></Types>'),
        "_rels/.rels": (f'{HDR}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                        f'<Relationship Id="rId1" Type="{R}/officeDocument" Target="xl/workbook.xml"/>'
                        '</Relationships>'),
        "xl/workbook.xml": (f'{HDR}<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                            f'xmlns:r="{R}"><sheets><sheet name="Feuil1" sheetId="1" r:id="rId1"/></sheets>'
                            '</workbook>'),
        "xl/_rels/workbook.xml.rels": (
            f'{HDR}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Id="rId1" Type="{R}/worksheet" Target="worksheets/sheet1.xml"/></Relationships>'),
        "xl/worksheets/sheet1.xml": (f'{HDR}<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/'
                                     f'main"><sheetData>{rows}</sheetData></worksheet>'),
    })


def rels(items: list[tuple[str, str, str, bool]]) -> str:
    out = [f'{HDR}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">']
    for rid, typ, target, external in items:
        mode = ' TargetMode="External"' if external else ""
        out.append(f'<Relationship Id="{rid}" Type="{typ}" Target="{target}"{mode}/>')
    out.append("</Relationships>")
    return "".join(out)


def _p(text: str, extra: str = "") -> str:
    return f'<w:p>{extra}<w:r><w:t xml:space="preserve">{text}</w:t></w:r></w:p>'


def _inline_drawing(docpr: str, uri: str, graphic: str) -> str:
    return (f'<w:r><w:drawing><wp:inline><wp:extent cx="914400" cy="457200"/>{docpr}'
            f'<a:graphic><a:graphicData uri="{uri}">{graphic}</a:graphicData></a:graphic>'
            '</wp:inline></w:drawing></w:r>')


# --- Évier de cuisine Word / Word kitchen sink -------------------------------------------------------------------

def kitchen_docx() -> tuple[bytes, dict[str, str]]:
    """Un .docx avec 84 cachettes de texte, chacune marquée d'un mot unique « Kdx… » / a .docx with 84 hiding places.
    Rend (octets, {marqueur: cachette}) / returns (bytes, {marker: surface})."""
    surfaces: dict[str, str] = {}

    def mark(key: str, where: str) -> str:
        surfaces[key] = where
        return key

    body: list[str] = []
    body.append(_p(f"Contrat de {mark('Kdx01', 'body paragraph')} pour Lucien Marchetti, "
                   "lucien.marchetti@exemple.fr"))
    body.append('<w:tbl><w:tblPr><w:tblW w:w="0" w:type="auto"/>'
                f'<w:tblCaption w:val="{mark("Kdx58", "table caption (w:tblCaption)")}"/>'
                f'<w:tblDescription w:val="{mark("Kdx58d", "table description (w:tblDescription)")}"/></w:tblPr>'
                '<w:tblGrid><w:gridCol/><w:gridCol/></w:tblGrid>'
                f'<w:tr><w:tc>{_p("Nom")}</w:tc><w:tc>{_p(mark("Kdx02", "table cell"))}</w:tc></w:tr></w:tbl>')
    body.append('<w:p><w:r><w:t>Renvoi</w:t></w:r><w:r><w:footnoteReference w:id="1"/></w:r>'
                '<w:r><w:endnoteReference w:id="1"/></w:r></w:p>')
    body.append('<w:p><w:commentRangeStart w:id="0"/><w:r><w:t>Commenté</w:t></w:r><w:commentRangeEnd w:id="0"/>'
                '<w:r><w:commentReference w:id="0"/></w:r></w:p>')
    body.append(f'<w:p><w:ins w:id="10" w:author="{mark("Kdx08a", "w:ins author attribute")}" '
                'w:date="2024-01-01T00:00:00Z">'
                f'<w:r><w:t>{mark("Kdx08", "tracked insertion text")}</w:t></w:r></w:ins>'
                f'<w:del w:id="11" w:author="{mark("Kdx09a", "w:del author attribute")}" '
                f'w:date="2024-01-01T00:00:00Z"><w:r><w:delText>{mark("Kdx09", "tracked deletion w:delText")}'
                '</w:delText></w:r></w:del></w:p>')
    body.append(f'<w:p><w:moveFrom w:id="12" w:author="X"><w:r><w:t>{mark("Kdx10", "moveFrom (moved-away) text")}'
                f'</w:t></w:r></w:moveFrom><w:moveTo w:id="13" w:author="X"><w:r><w:t>'
                f'{mark("Kdx10b", "moveTo text")}</w:t></w:r></w:moveTo></w:p>')
    body.append('<w:p><w:r><w:rPr><w:b/><w:rPrChange w:id="14" '
                f'w:author="{mark("Kdx36", "w:rPrChange author attribute")}" w:date="2024-01-01T00:00:00Z">'
                '<w:rPr/></w:rPrChange></w:rPr><w:t>Gras</w:t></w:r></w:p>')
    body.append('<w:p><w:r><w:t xml:space="preserve">Visible </w:t></w:r><w:r><w:rPr><w:vanish/></w:rPr>'
                f'<w:t>{mark("Kdx11", "hidden run w:vanish (direct)")}</w:t></w:r></w:p>')
    body.append('<w:p><w:r><w:rPr><w:rStyle w:val="Cache"/></w:rPr>'
                f'<w:t>{mark("Kdx11b", "hidden run through a character style")}</w:t></w:r></w:p>')
    body.append('<w:p><w:pPr><w:rPr><w:vanish/></w:rPr></w:pPr><w:r><w:rPr><w:vanish/><w:webHidden/></w:rPr>'
                f'<w:t>{mark("Kdx11c", "hidden paragraph (mark + run vanish)")}</w:t></w:r></w:p>')
    body.append('<w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r>'
                '<w:r><w:instrText xml:space="preserve"> HYPERLINK "mailto:'
                f'{mark("Kdx12", "complex field code w:instrText (HYPERLINK mailto)")}@exemple.fr" </w:instrText>'
                '</w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r>'
                f'<w:r><w:t>{mark("Kdx12b", "complex field result text")}</w:t></w:r>'
                '<w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>')
    body.append(f'<w:p><w:fldSimple w:instr=" AUTHOR {mark("Kdx13", "w:fldSimple instr attribute")} "><w:r><w:t>'
                f'{mark("Kdx13b", "w:fldSimple result text")}</w:t></w:r></w:fldSimple></w:p>')
    body.append(f'<w:p><w:hyperlink r:id="rIdLink" w:tooltip="{mark("Kdx14b", "w:hyperlink tooltip attribute")}" '
                f'w:history="1"><w:r><w:t>{mark("Kdx14c", "hyperlink display text")}</w:t></w:r></w:hyperlink>'
                '</w:p>')
    surfaces["Kdx14"] = "hyperlink target (document.xml.rels, external mailto)"
    choice = ('<wp:anchor distT="0" distB="0" distL="0" distR="0" simplePos="0" relativeHeight="1" behindDoc="0" '
              'locked="0" layoutInCell="1" allowOverlap="1"><wp:simplePos x="0" y="0"/>'
              '<wp:positionH relativeFrom="column"><wp:posOffset>0</wp:posOffset></wp:positionH>'
              '<wp:positionV relativeFrom="paragraph"><wp:posOffset>0</wp:posOffset></wp:positionV>'
              '<wp:extent cx="914400" cy="457200"/><wp:wrapNone/>'
              f'<wp:docPr id="5" name="{mark("Kdx15n", "text box shape name (wp:docPr name)")}"/>'
              '<a:graphic><a:graphicData uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape">'
              '<wps:wsp><wps:cNvSpPr txBox="1"/><wps:spPr/><wps:txbx><w:txbxContent>'
              f'{_p(mark("Kdx15", "text box (DrawingML, mc:Choice)"))}</w:txbxContent></wps:txbx><wps:bodyPr/>'
              '</wps:wsp></a:graphicData></a:graphic></wp:anchor>')
    fallback = ('<w:pict><v:shape id="tb1" type="#_x0000_t202" style="width:72pt;height:36pt"><v:textbox>'
                f'<w:txbxContent>{_p(mark("Kdx15v", "text box VML fallback (mc:Fallback)"))}</w:txbxContent>'
                '</v:textbox></v:shape></w:pict>')
    body.append(f'<w:p><w:r><mc:AlternateContent><mc:Choice Requires="wps"><w:drawing>{choice}</w:drawing>'
                f'</mc:Choice><mc:Fallback>{fallback}</mc:Fallback></mc:AlternateContent></w:r></w:p>')
    body.append('<w:p><w:r><w:pict><v:shape id="tb2" type="#_x0000_t202" style="width:72pt;height:36pt"'
                f' alt="{mark("Kdx52a", "VML text box alt attribute")}"><v:textbox><w:txbxContent>'
                f'{_p(mark("Kdx52", "legacy VML text box (w:pict, no mc)"))}</w:txbxContent></v:textbox></v:shape>'
                '</w:pict></w:r></w:p>')
    body.append('<w:p><w:r><w:pict><v:shape id="wm1" type="#_x0000_t136" style="width:200pt;height:50pt">'
                '<v:textpath style="font-family:Calibri" '
                f'string="{mark("Kdx41", "VML v:textpath string attribute (WordArt/watermark)")}"/></v:shape>'
                '</w:pict></w:r></w:p>')
    pic_xml = ('<pic:pic><pic:nvPicPr><pic:cNvPr id="0" name="photo.png" descr="x"/><pic:cNvPicPr/></pic:nvPicPr>'
               '<pic:blipFill><a:blip r:embed="rIdImg"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
               '<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="914400" cy="457200"/></a:xfrm>'
               '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic>')
    pic_uri = "http://schemas.openxmlformats.org/drawingml/2006/picture"
    body.append('<w:p>' + _inline_drawing(
        f'<wp:docPr id="6" name="{mark("Kdx16c", "picture name wp:docPr name")}" '
        f'descr="{mark("Kdx16", "picture alt text wp:docPr descr")}" '
        f'title="{mark("Kdx16b", "picture alt title wp:docPr title")}"/>', pic_uri, pic_xml) + '</w:p>')
    body.append('<w:p>' + _inline_drawing('<wp:docPr id="7" name="lien"/>', pic_uri,
                                          pic_xml.replace('r:embed="rIdImg"', 'r:link="rIdExtImg"')) + '</w:p>')
    surfaces["Kdx46"] = "external linked image target (r:link, file path with user name)"
    body.append('<w:p>' + _inline_drawing(
        '<wp:docPr id="8" name="SmartArt"/>', "http://schemas.openxmlformats.org/drawingml/2006/diagram",
        '<dgm:relIds r:dm="rIdDgmData" r:lo="rIdDgmLayout" r:qs="rIdDgmStyle" r:cs="rIdDgmColors"/>') + '</w:p>')
    surfaces["Kdx24"] = "SmartArt data model text (diagrams/data1.xml)"
    surfaces["Kdx24d"] = "SmartArt cached drawing text (diagrams/drawing1.xml)"
    body.append('<w:p>' + _inline_drawing('<wp:docPr id="9" name="Graphique"/>',
                                          "http://schemas.openxmlformats.org/drawingml/2006/chart",
                                          '<c:chart r:id="rIdChart"/>') + '</w:p>')
    surfaces.update({"Kdx25": "chart cached category label (c:strCache)", "Kdx25s": "chart series name",
                     "Kdx25t": "chart title (c:title rich text)",
                     "Kdx25x": "chart embedded workbook cell (embeddings/*.xlsx)"})
    body.append('<w:p><w:r><w:object w:dxaOrig="1000" w:dyaOrig="500"><v:shape id="ole1" '
                'style="width:50pt;height:25pt" o:ole=""><v:imagedata r:id="rIdOleImg" o:title=""/></v:shape>'
                '<o:OLEObject Type="Embed" ProgID="Excel.Sheet.12" ShapeID="ole1" DrawAspect="Content" '
                'ObjectID="_1" r:id="rIdOle"/></w:object></w:r></w:p>')
    surfaces["Kdx26"] = "OLE embedded workbook cell (embeddings/Microsoft_Excel_Worksheet.xlsx)"
    surfaces["Kdx26i"] = "OLE preview image (rendering of the object)"
    body.append(f'<w:p><w:bookmarkStart w:id="20" w:name="{mark("Kdx27", "bookmark name attribute")}"/>'
                '<w:r><w:t>Signet</w:t></w:r><w:bookmarkEnd w:id="20"/></w:p>')
    body.append(f'<w:sdt><w:sdtPr><w:alias w:val="{mark("Kdx28a", "content control alias (w:sdtPr/w:alias)")}"/>'
                f'<w:tag w:val="{mark("Kdx28t", "content control tag (w:sdtPr/w:tag)")}"/>'
                '<w:dataBinding w:xpath="/ns0:root[1]/ns0:client[1]" '
                'w:storeItemID="{11111111-2222-3333-4444-555555555555}" w:prefixMappings="xmlns:ns0=\'urn:probe\'"/>'
                '<w:placeholder><w:docPart w:val="DefaultPlaceholder"/></w:placeholder></w:sdtPr><w:sdtContent>'
                f'{_p(mark("Kdx28", "content control shown value (w:sdtContent)"))}</w:sdtContent></w:sdt>')
    surfaces["Kdx29"] = "customXml data item (customXml/item1.xml), bound to the content control"
    body.append('<w:altChunk r:id="rIdChunk"/>')
    surfaces["Kdx31"] = "altChunk imported HTML (word/afchunk.htm)"
    body.append(f'<w:p><m:oMathPara><m:oMath><m:r><m:t>{mark("Kdx32", "math m:t text (OMML)")}</m:t></m:r>'
                '</m:oMath></m:oMathPara></w:p>')
    body.append('<w:p><w:r><w:ruby><w:rubyPr><w:rubyAlign w:val="center"/><w:hps w:val="10"/>'
                '<w:hpsRaise w:val="18"/><w:hpsBaseText w:val="20"/><w:lid w:val="ja-JP"/></w:rubyPr>'
                f'<w:rt><w:r><w:t>{mark("Kdx33", "ruby guide text w:rt")}</w:t></w:r></w:rt>'
                '<w:rubyBase><w:r><w:t>Base</w:t></w:r></w:rubyBase></w:ruby></w:r></w:p>')
    body.append('<w:p><w:r><w:fldChar w:fldCharType="begin"><w:ffData>'
                f'<w:name w:val="{mark("Kdx34n", "legacy form field name (w:ffData/w:name)")}"/><w:enabled/>'
                f'<w:helpText w:type="text" w:val="{mark("Kdx34h", "legacy form field help text attribute")}"/>'
                f'<w:statusText w:type="text" w:val="{mark("Kdx34s", "legacy form field status text")}"/>'
                f'<w:textInput><w:default w:val="{mark("Kdx34d", "legacy form field default value")}"/>'
                '</w:textInput></w:ffData></w:fldChar></w:r>'
                '<w:r><w:instrText xml:space="preserve"> FORMTEXT </w:instrText></w:r>'
                '<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
                f'<w:r><w:t>{mark("Kdx34", "legacy form field typed value (field result)")}</w:t></w:r>'
                '<w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>')
    body.append('<w:p><w:smartTag w:uri="urn:schemas-microsoft-com:office:smarttags" w:element="PersonName">'
                '<w:smartTagPr><w:attr w:name="ProductID" '
                f'w:val="{mark("Kdx56", "smart tag attribute value (w:smartTagPr/w:attr)")}"/></w:smartTagPr>'
                f'<w:r><w:t>{mark("Kdx56t", "smart tag text")}</w:t></w:r></w:smartTag></w:p>')
    body.append(f'<w:p><w:permStart w:id="30" w:ed="{mark("Kdx57", "range permission editor (w:permStart w:ed)")}'
                '@exemple.fr"/><w:r><w:t>Zone</w:t></w:r><w:permEnd w:id="30"/></w:p>')
    body.append('<w:p><w:customXml w:uri="urn:probe" w:element="client"><w:customXmlPr><w:attr w:name="id" '
                f'w:val="{mark("Kdx55a", "w:customXml attribute value")}"/></w:customXmlPr>'
                f'<w:r><w:t>{mark("Kdx55", "inline w:customXml element text")}</w:t></w:r></w:customXml></w:p>')
    body.append('<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr>'
                '<w:r><w:t>Élément de liste</w:t></w:r></w:p>')
    surfaces["Kdx39"] = "numbering level text (numbering.xml w:lvlText)"
    surfaces["Kdx39n"] = "numbering list name (w:abstractNum/w:name)"
    sect = ('<w:sectPr><w:headerReference w:type="default" r:id="rIdHdr"/>'
            '<w:headerReference w:type="first" r:id="rIdHdr2"/><w:footerReference w:type="default" r:id="rIdFtr"/>'
            '<w:titlePg/><w:pgSz w:w="11906" w:h="16838"/></w:sectPr>')
    document = (f'{HDR}<w:document {NS}><w:background w:color="FFFFFF"/><w:body>{"".join(body)}{sect}</w:body>'
                '</w:document>')
    header = (f'{HDR}<w:hdr {NS}>{_p(mark("Kdx03", "default header"))}<w:p><w:r><w:pict><v:shape id="wm2" '
              'type="#_x0000_t136" style="position:absolute;width:300pt;height:80pt">'
              f'<v:textpath string="{mark("Kdx41h", "watermark text in header (v:textpath string)")}"/></v:shape>'
              '</w:pict></w:r></w:p></w:hdr>')
    header2 = f'{HDR}<w:hdr {NS}>{_p(mark("Kdx03b", "first-page header"))}</w:hdr>'
    footer = f'{HDR}<w:ftr {NS}>{_p(mark("Kdx04", "default footer"))}</w:ftr>'
    header3 = f'{HDR}<w:hdr {NS}>{_p(mark("Kdx03u", "header part no section calls (never shown)"))}</w:hdr>'
    footnotes = (f'{HDR}<w:footnotes {NS}><w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r>'
                 '</w:p></w:footnote><w:footnote w:type="continuationSeparator" w:id="0"><w:p><w:r>'
                 '<w:continuationSeparator/></w:r></w:p></w:footnote>'
                 f'<w:footnote w:id="1">{_p(mark("Kdx05", "footnote text"))}</w:footnote></w:footnotes>')
    endnotes = (f'{HDR}<w:endnotes {NS}><w:endnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r>'
                '</w:p></w:endnote><w:endnote w:type="continuationSeparator" w:id="0"><w:p><w:r>'
                '<w:continuationSeparator/></w:r></w:p></w:endnote>'
                f'<w:endnote w:id="1">{_p(mark("Kdx06", "endnote text"))}</w:endnote></w:endnotes>')
    comments = (f'{HDR}<w:comments {NS}><w:comment w:id="0" w:author="{mark("Kdx07a", "comment author attribute")}"'
                ' w:initials="KX" w:date="2024-01-01T00:00:00Z">'
                f'{_p(mark("Kdx07", "comment text"))}</w:comment></w:comments>')
    # Le nom du style tient une valeur masquée (Lucien Marchetti) : il doit être renommé / the style name holds a
    # masked value: it must be renamed.
    styles = (f'{HDR}<w:styles {NS}><w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
              '<w:name w:val="Normal"/></w:style><w:style w:type="character" w:customStyle="1" w:styleId="Cache">'
              f'<w:name w:val="{mark("Kdx40", "style display name")} Lucien Marchetti"/>'
              f'<w:aliases w:val="{mark("Kdx40a", "style alias")}"/><w:rPr><w:vanish/></w:rPr></w:style>'
              '</w:styles>')
    numbering = (f'{HDR}<w:numbering {NS}><w:abstractNum w:abstractNumId="0">'
                 f'<w:name w:val="{mark("Kdx39n", "numbering list name")}"/><w:lvl w:ilvl="0"><w:start w:val="1"/>'
                 f'<w:numFmt w:val="decimal"/><w:lvlText w:val="{mark("Kdx39", "numbering level text")} %1."/>'
                 '</w:lvl></w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>')
    settings = (f'{HDR}<w:settings {NS}><w:zoom w:percent="100"/><w:attachedTemplate r:id="rIdTpl"/>'
                '<w:mailMerge><w:mainDocumentType w:val="formLetters"/><w:dataType w:val="native"/>'
                '<w:connectString w:val="Provider=Microsoft.ACE.OLEDB.12.0;Data Source=C:\\Users\\'
                f'{mark("Kdx38", "mail merge connectString (data source path)")}\\clients.xlsx"/>'
                f'<w:query w:val="SELECT * FROM `{mark("Kdx38q", "mail merge SQL query")}`"/></w:mailMerge>'
                f'<w:docVars><w:docVar w:name="client" w:val="{mark("Kdx23", "document variable value")}"/>'
                '</w:docVars><w:rsids><w:rsidRoot w:val="00A1B2C3"/></w:rsids>'
                '<w14:docId w14:val="1A2B3C4D"/><w15:docId w15:val="{AAAABBBB-CCCC-DDDD-EEEE-FFFF00001111}"/>'
                '</w:settings>')
    surfaces["Kdx22"] = "attachedTemplate target path (settings.xml.rels, user name in path)"
    people = (f'{HDR}<w15:people {NS}><w15:person w15:author="{mark("Kdx17", "people.xml author")}">'
              '<w15:presenceInfo w15:providerId="AD" '
              f'w15:userId="S::{mark("Kdx17u", "people.xml presence user id (e-mail)")}@exemple.fr::0000"/>'
              '</w15:person></w15:people>')
    glossary = (f'{HDR}<w:glossaryDocument {NS}><w:docParts><w:docPart><w:docPartPr><w:name '
                'w:val="DefaultPlaceholder"/></w:docPartPr><w:docPartBody>'
                f'{_p(mark("Kdx30", "glossary building block text (word/glossary/document.xml)"))}</w:docPartBody>'
                '</w:docPart></w:docParts></w:glossaryDocument>')
    afchunk = f'<html><body><p>{mark("Kdx31", "altChunk imported HTML")}</p></body></html>'
    custom_item = (f'<?xml version="1.0"?><root xmlns="urn:probe"><client>{mark("Kdx29", "customXml data item")}'
                   f'</client><hiddenNote>{mark("Kdx29h", "customXml data item, unbound element")}</hiddenNote>'
                   '</root>')
    item_props = ('<?xml version="1.0"?><ds:datastoreItem ds:itemID="{11111111-2222-3333-4444-555555555555}" '
                  'xmlns:ds="http://schemas.openxmlformats.org/officeDocument/2006/customXml"><ds:schemaRefs/>'
                  '</ds:datastoreItem>')
    core = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><cp:coreProperties '
            'xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
            'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            f'<dc:title>{mark("Kdx19t", "core title")}</dc:title><dc:subject>{mark("Kdx19s", "core subject")}'
            f'</dc:subject><dc:creator>{mark("Kdx19", "core creator")}</dc:creator>'
            f'<cp:keywords>{mark("Kdx19k", "core keywords")}</cp:keywords>'
            f'<dc:description>{mark("Kdx19d", "core description")}</dc:description>'
            f'<cp:lastModifiedBy>{mark("Kdx19m", "core lastModifiedBy")}</cp:lastModifiedBy>'
            '<cp:revision>3</cp:revision><dcterms:created xsi:type="dcterms:W3CDTF">2024-01-01T00:00:00Z'
            '</dcterms:created></cp:coreProperties>')
    app = (f'{HDR}<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" '
           'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
           f'<Template>Normal.dotm</Template><Company>{mark("Kdx20", "app Company")}</Company>'
           f'<Manager>{mark("Kdx20m", "app Manager")}</Manager>'
           f'<HyperlinkBase>{mark("Kdx20h", "app HyperlinkBase")}</HyperlinkBase>'
           '<TitlesOfParts><vt:vector size="1" baseType="lpstr">'
           f'<vt:lpstr>{mark("Kdx20p", "app TitlesOfParts")}</vt:lpstr></vt:vector></TitlesOfParts></Properties>')
    custom = (f'{HDR}<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/custom-properties" '
              'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
              '<property fmtid="{D5CDD505-2E9C-101B-9397-08002B2CF9AE}" pid="2" name="Client">'
              f'<vt:lpwstr>{mark("Kdx18", "custom property value")}</vt:lpwstr></property></Properties>')
    chart = (f'{HDR}<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
             'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
             f'xmlns:r="{R}"><c:chart><c:title><c:tx><c:rich><a:bodyPr/><a:p><a:r><a:t>Kdx25t</a:t></a:r></a:p>'
             '</c:rich></c:tx></c:title><c:plotArea><c:barChart><c:barDir val="col"/><c:grouping val="clustered"/>'
             '<c:ser><c:idx val="0"/><c:order val="0"/><c:tx><c:strRef><c:f>Feuil1!$B$1</c:f><c:strCache>'
             '<c:ptCount val="1"/><c:pt idx="0"><c:v>Kdx25s</c:v></c:pt></c:strCache></c:strRef></c:tx>'
             '<c:cat><c:strRef><c:f>Feuil1!$A$2</c:f><c:strCache><c:ptCount val="1"/><c:pt idx="0">'
             '<c:v>Kdx25</c:v></c:pt></c:strCache></c:strRef></c:cat><c:val><c:numRef><c:f>Feuil1!$B$2</c:f>'
             '<c:numCache><c:ptCount val="1"/><c:pt idx="0"><c:v>3</c:v></c:pt></c:numCache></c:numRef></c:val>'
             '</c:ser><c:axId val="1"/><c:axId val="2"/></c:barChart></c:plotArea></c:chart>'
             '<c:externalData r:id="rId1"/></c:chartSpace>')
    dgm_data = (f'{HDR}<dgm:dataModel xmlns:dgm="http://schemas.openxmlformats.org/drawingml/2006/diagram" '
                'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><dgm:ptLst>'
                '<dgm:pt modelId="{1}" type="doc"><dgm:prSet/><dgm:spPr/><dgm:t><a:bodyPr/><a:p><a:endParaRPr/>'
                '</a:p></dgm:t></dgm:pt><dgm:pt modelId="{2}"><dgm:prSet/><dgm:spPr/><dgm:t><a:bodyPr/><a:p><a:r>'
                '<a:t>Kdx24</a:t></a:r></a:p></dgm:t></dgm:pt></dgm:ptLst></dgm:dataModel>')
    dgm_drawing = ('<?xml version="1.0"?><dsp:drawing xmlns:dsp="http://schemas.microsoft.com/office/drawing/2008/'
                   'diagram" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><dsp:spTree>'
                   '<dsp:nvGrpSpPr><dsp:cNvPr id="0" name=""/><dsp:cNvGrpSpPr/></dsp:nvGrpSpPr><dsp:grpSpPr/>'
                   '<dsp:sp modelId="{2}"><dsp:nvSpPr><dsp:cNvPr id="0" name=""/><dsp:cNvSpPr/></dsp:nvSpPr>'
                   '<dsp:spPr/><dsp:txBody><a:bodyPr/><a:p><a:r><a:t>Kdx24d</a:t></a:r></a:p></dsp:txBody>'
                   '</dsp:sp></dsp:spTree></dsp:drawing>')
    dgm_min = '<?xml version="1.0"?><dgm:layoutDef xmlns:dgm="http://schemas.openxmlformats.org/drawingml/2006/diagram"/>'
    doc_rels = rels([
        ("rIdStyles", f"{R}/styles", "styles.xml", False),
        ("rIdSettings", f"{R}/settings", "settings.xml", False),
        ("rIdNum", f"{R}/numbering", "numbering.xml", False),
        ("rIdHdr", f"{R}/header", "header1.xml", False),
        ("rIdHdr2", f"{R}/header", "header2.xml", False),
        ("rIdHdr3", f"{R}/header", "header3.xml", False),
        ("rIdFtr", f"{R}/footer", "footer1.xml", False),
        ("rIdFn", f"{R}/footnotes", "footnotes.xml", False),
        ("rIdEn", f"{R}/endnotes", "endnotes.xml", False),
        ("rIdCm", f"{R}/comments", "comments.xml", False),
        ("rIdPeople", "http://schemas.microsoft.com/office/2011/relationships/people", "people.xml", False),
        ("rIdGloss", f"{R}/glossaryDocument", "glossary/document.xml", False),
        ("rIdLink", f"{R}/hyperlink", "mailto:Kdx14@exemple.fr", True),
        ("rIdImg", f"{R}/image", "media/image1.png", False),
        ("rIdExtImg", f"{R}/image", "file:///C:/Users/Kdx46/Pictures/photo.jpg", True),
        ("rIdDgmData", f"{R}/diagramData", "diagrams/data1.xml", False),
        ("rIdDgmLayout", f"{R}/diagramLayout", "diagrams/layout1.xml", False),
        ("rIdDgmStyle", f"{R}/diagramQuickStyle", "diagrams/quickStyle1.xml", False),
        ("rIdDgmColors", f"{R}/diagramColors", "diagrams/colors1.xml", False),
        ("rIdDgmDrawing", "http://schemas.microsoft.com/office/2007/relationships/diagramDrawing",
         "diagrams/drawing1.xml", False),
        ("rIdChart", f"{R}/chart", "charts/chart1.xml", False),
        ("rIdOle", f"{R}/package", "embeddings/Microsoft_Excel_Worksheet.xlsx", False),
        ("rIdOleImg", f"{R}/image", "media/image2.png", False),
        ("rIdChunk", f"{R}/aFChunk", "afchunk.htm", False),
        ("rIdCx", f"{R}/customXml", "../customXml/item1.xml", False),
    ])
    content_types = (
        f'{HDR}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'
        '<Default Extension="jpeg" ContentType="image/jpeg"/><Default Extension="htm" ContentType="text/html"/>'
        f'<Default Extension="xlsx" ContentType="{CT}spreadsheetml.sheet"/>'
        f'<Override PartName="/word/document.xml" ContentType="{CT}wordprocessingml.document.main+xml"/>'
        f'<Override PartName="/word/styles.xml" ContentType="{CT}wordprocessingml.styles+xml"/>'
        f'<Override PartName="/word/settings.xml" ContentType="{CT}wordprocessingml.settings+xml"/>'
        f'<Override PartName="/word/numbering.xml" ContentType="{CT}wordprocessingml.numbering+xml"/>'
        f'<Override PartName="/word/header1.xml" ContentType="{CT}wordprocessingml.header+xml"/>'
        f'<Override PartName="/word/header2.xml" ContentType="{CT}wordprocessingml.header+xml"/>'
        f'<Override PartName="/word/header3.xml" ContentType="{CT}wordprocessingml.header+xml"/>'
        f'<Override PartName="/word/footer1.xml" ContentType="{CT}wordprocessingml.footer+xml"/>'
        f'<Override PartName="/word/footnotes.xml" ContentType="{CT}wordprocessingml.footnotes+xml"/>'
        f'<Override PartName="/word/endnotes.xml" ContentType="{CT}wordprocessingml.endnotes+xml"/>'
        f'<Override PartName="/word/comments.xml" ContentType="{CT}wordprocessingml.comments+xml"/>'
        f'<Override PartName="/word/people.xml" ContentType="{CT}wordprocessingml.people+xml"/>'
        f'<Override PartName="/word/glossary/document.xml" ContentType="{CT}wordprocessingml.document.glossary+xml"/>'
        f'<Override PartName="/word/charts/chart1.xml" ContentType="{CT}drawingml.chart+xml"/>'
        f'<Override PartName="/word/diagrams/data1.xml" ContentType="{CT}drawingml.diagramData+xml"/>'
        f'<Override PartName="/word/diagrams/layout1.xml" ContentType="{CT}drawingml.diagramLayout+xml"/>'
        f'<Override PartName="/word/diagrams/quickStyle1.xml" ContentType="{CT}drawingml.diagramStyle+xml"/>'
        f'<Override PartName="/word/diagrams/colors1.xml" ContentType="{CT}drawingml.diagramColors+xml"/>'
        '<Override PartName="/word/diagrams/drawing1.xml" '
        'ContentType="application/vnd.ms-office.drawingml.diagramDrawing+xml"/>'
        f'<Override PartName="/customXml/itemProps1.xml" ContentType="{CT}customXmlProperties+xml"/>'
        '<Override PartName="/docProps/core.xml" '
        'ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
        f'<Override PartName="/docProps/app.xml" ContentType="{CT}extended-properties+xml"/>'
        f'<Override PartName="/docProps/custom.xml" ContentType="{CT}custom-properties+xml"/></Types>')
    pkg_rels = rels([
        ("rId1", f"{R}/officeDocument", "word/document.xml", False),
        ("rId2", "http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties",
         "docProps/core.xml", False),
        ("rId3", f"{R}/extended-properties", "docProps/app.xml", False),
        ("rId4", f"{R}/custom-properties", "docProps/custom.xml", False),
        ("rId5", "http://schemas.openxmlformats.org/package/2006/relationships/metadata/thumbnail",
         "docProps/thumbnail.jpeg", False),
    ])
    surfaces["Kdx21"] = "thumbnail image (docProps/thumbnail.jpeg, rendering of page 1)"
    parts: dict[str, bytes | str] = {
        "[Content_Types].xml": content_types, "_rels/.rels": pkg_rels,
        "docProps/core.xml": core, "docProps/app.xml": app, "docProps/custom.xml": custom,
        "docProps/thumbnail.jpeg": jpeg("Kdx21"),
        "word/document.xml": document, "word/_rels/document.xml.rels": doc_rels,
        "word/styles.xml": styles, "word/settings.xml": settings,
        "word/_rels/settings.xml.rels": rels([("rIdTpl", f"{R}/attachedTemplate",
                                               "file:///C:/Users/Kdx22/AppData/Roaming/Microsoft/Templates/Normal.dotm",
                                               True)]),
        "word/numbering.xml": numbering,
        "word/header1.xml": header, "word/header2.xml": header2, "word/header3.xml": header3,
        "word/footer1.xml": footer, "word/footnotes.xml": footnotes, "word/endnotes.xml": endnotes,
        "word/comments.xml": comments, "word/people.xml": people, "word/glossary/document.xml": glossary,
        "word/media/image1.png": png("Kdx16 photo"), "word/media/image2.png": png("Kdx26i"),
        "word/charts/chart1.xml": chart,
        "word/charts/_rels/chart1.xml.rels": rels([("rId1", f"{R}/package",
                                                    "../embeddings/Microsoft_Excel_Sheet1.xlsx", False)]),
        "word/embeddings/Microsoft_Excel_Sheet1.xlsx": mini_xlsx(["Kdx25x"]),
        "word/embeddings/Microsoft_Excel_Worksheet.xlsx": mini_xlsx(["Kdx26"]),
        "word/diagrams/data1.xml": dgm_data, "word/diagrams/drawing1.xml": dgm_drawing,
        "word/diagrams/layout1.xml": dgm_min,
        "word/diagrams/quickStyle1.xml": dgm_min.replace("layoutDef", "styleDef"),
        "word/diagrams/colors1.xml": dgm_min.replace("layoutDef", "colorsDef"),
        "word/afchunk.htm": afchunk,
        "customXml/item1.xml": custom_item, "customXml/itemProps1.xml": item_props,
        "customXml/_rels/item1.xml.rels": rels([("rId1", f"{R}/customXmlProps", "itemProps1.xml", False)]),
    }
    return write_zip(parts), surfaces


# --- Lettre réaliste / realistic letter --------------------------------------------------------------------------

def letter_docx() -> bytes:
    """Contrat fictif (python-docx, puis XML brut) : noms coupés entre des courses de mise en forme (« M. Lu » en gras
    + « cien Marchetti » en italique), tableau, en-tête de première page identique, pied de page avec PAGE, note,
    lien mailto, image avec texte de remplacement, zone de texte (Choice et Fallback), commentaire, révisions, champ
    AUTHOR, styles personnalisés, identifiants de révision / fictitious contract with every common feature."""
    from docx import Document
    from docx.enum.style import WD_STYLE_TYPE
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls
    from docx.shared import Inches, Pt, RGBColor

    doc = Document()
    doc.core_properties.author = "Lucien Marchetti"
    doc.core_properties.last_modified_by = "Odile Ferrand"
    doc.core_properties.title = "Contrat Marchetti"
    marked = doc.styles.add_style("Courrier Marchetti", WD_STYLE_TYPE.PARAGRAPH)
    marked.base_style = doc.styles["Normal"]
    doc.styles.add_style("Citation soignée", WD_STYLE_TYPE.PARAGRAPH)
    doc.add_heading("Contrat de prestation", level=1)
    p = doc.add_paragraph("Entre la société Ateliers Verdier et ", style="Courrier Marchetti")
    r = p.add_run("M. Lu")
    r.bold = True
    r2 = p.add_run("cien Marchetti")
    r2.italic = True
    r2.font.color.rgb = RGBColor(0x1F, 0x4E, 0x79)
    p.add_run(", né le 12/03/1981, demeurant 14 rue des Lilas, 69003 Lyon.")
    p2 = doc.add_paragraph("Courriel : ")
    p2.add_run("Téléphone : 06 12 34 56 78. ").font.size = Pt(11)
    doc.add_paragraph("IBAN : FR76 3000 6000 0112 3456 7890 189", style="Citation soignée")
    t = doc.add_table(rows=3, cols=2)
    t.style = "Table Grid"
    t.cell(0, 0).text, t.cell(0, 1).text = "Nom", "Prénom"
    t.cell(1, 0).text, t.cell(1, 1).text = "Marchetti", "Lucien"
    t.cell(2, 0).text, t.cell(2, 1).text = "Ferrand", "Odile"
    doc.add_paragraph("Mme Odile Ferrand représente la société. Voir la note")
    doc.add_picture(io.BytesIO(png("photo L. Marchetti")), width=Inches(1.2))
    doc.paragraphs[-1]._p.xpath(".//wp:docPr")[0].set("descr", "Photo de Lucien Marchetti")
    cp = doc.add_paragraph("Clause commentée sur le dossier de Lucien Marchetti.")
    doc.add_comment(cp.runs, text="Vérifier avec Odile Ferrand", author="Odile Ferrand", initials="OF")
    doc.add_paragraph("Fait à Lyon.")
    sec = doc.sections[0]
    sec.different_first_page_header_footer = True
    sec.header.paragraphs[0].text = "Dossier Marchetti - confidentiel"
    sec.header.add_paragraph().add_run().add_picture(io.BytesIO(png("logo Marchetti")), width=Inches(0.4))
    sec.first_page_header.paragraphs[0].text = "Dossier Marchetti - confidentiel"
    fp = sec.footer.paragraphs[0]
    fp.text = "Page "
    for xml in ('<w:r {ns}><w:fldChar w:fldCharType="begin"/></w:r>',
                '<w:r {ns}><w:instrText xml:space="preserve"> PAGE </w:instrText></w:r>',
                '<w:r {ns}><w:fldChar w:fldCharType="separate"/></w:r>', '<w:r {ns}><w:t>1</w:t></w:r>',
                '<w:r {ns}><w:fldChar w:fldCharType="end"/></w:r>'):
        fp._p.append(parse_xml(xml.format(ns=nsdecls("w"))))
    buf = io.BytesIO()
    doc.save(buf)
    parts = read_zip(buf.getvalue())
    x = parts["word/document.xml"].decode("utf-8")
    x = x.replace('<w:t xml:space="preserve">Courriel : </w:t></w:r>',
                  '<w:t xml:space="preserve">Courriel : </w:t></w:r>'
                  '<w:hyperlink r:id="rIdMail" w:tooltip="Écrire à Lucien Marchetti"><w:r><w:rPr>'
                  '<w:rStyle w:val="Hyperlink"/></w:rPr><w:t>lucien.marchetti@exemple.fr</w:t></w:r></w:hyperlink>'
                  '<w:r><w:t xml:space="preserve">. </w:t></w:r>', 1)
    x = x.replace("<w:t>Fait à Lyon.</w:t>",
                  '<w:t xml:space="preserve">Fait à Lyon </w:t></w:r>'
                  '<w:ins w:id="901" w:author="Odile Ferrand" w:date="2024-05-02T10:00:00Z"><w:r>'
                  '<w:t xml:space="preserve">le 2 mai 2024</w:t></w:r></w:ins>'
                  '<w:del w:id="902" w:author="Odile Ferrand" w:date="2024-05-02T10:00:00Z"><w:r>'
                  '<w:delText xml:space="preserve"> en présence de Bertrand Lescure</w:delText></w:r></w:del>'
                  '<w:r><w:t xml:space="preserve">. Rédigé par </w:t></w:r>'
                  '<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve"> AUTHOR '
                  '\\* MERGEFORMAT </w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r>'
                  '<w:r><w:t>Lucien Marchetti</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r>'
                  '<w:r><w:t>.</w:t>', 1)
    x = x.replace("<w:t>Mme Odile Ferrand représente la société. Voir la note</w:t></w:r>",
                  "<w:t>Mme Odile Ferrand représente la société. Voir la note</w:t></w:r><w:r><w:rPr>"
                  '<w:rStyle w:val="FootnoteReference"/></w:rPr><w:footnoteReference w:id="1"/></w:r>', 1)
    textbox = (
        '<w:p w:rsidR="00AB12CD" w14:paraId="1A2B3C4D"><w:r><mc:AlternateContent '
        'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
        '<mc:Choice Requires="wps" xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape">'
        '<w:drawing><wp:anchor xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
        'distT="0" distB="0" distL="114300" distR="114300" simplePos="0" relativeHeight="251659264" behindDoc="0" '
        'locked="0" layoutInCell="1" allowOverlap="1"><wp:simplePos x="0" y="0"/><wp:positionH '
        'relativeFrom="column"><wp:posOffset>3200400</wp:posOffset></wp:positionH><wp:positionV '
        'relativeFrom="paragraph"><wp:posOffset>0</wp:posOffset></wp:positionV><wp:extent cx="2000000" '
        'cy="600000"/><wp:effectExtent l="0" t="0" r="0" b="0"/><wp:wrapSquare wrapText="bothSides"/>'
        '<wp:docPr id="50" name="Zone de texte Marchetti" descr="Contact de Odile Ferrand"/><wp:cNvGraphicFramePr/>'
        '<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:graphicData '
        'uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"><wps:wsp><wps:cNvSpPr txBox="1"/>'
        '<wps:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="2000000" cy="600000"/></a:xfrm><a:prstGeom prst="rect">'
        '<a:avLst/></a:prstGeom><a:solidFill><a:srgbClr val="FFF2CC"/></a:solidFill><a:ln w="6350"><a:solidFill>'
        '<a:srgbClr val="000000"/></a:solidFill></a:ln></wps:spPr><wps:txbx><w:txbxContent><w:p><w:r><w:rPr><w:b/>'
        '</w:rPr><w:t xml:space="preserve">Contact urgent : </w:t></w:r><w:r><w:t>Odile Ferrand 07 98 76 54 32'
        '</w:t></w:r></w:p></w:txbxContent></wps:txbx><wps:bodyPr rot="0" vert="horz" wrap="square" lIns="91440" '
        'tIns="45720" rIns="91440" bIns="45720" anchor="t" anchorCtr="0"><a:noAutofit/></wps:bodyPr></wps:wsp>'
        '</a:graphicData></a:graphic></wp:anchor></w:drawing></mc:Choice><mc:Fallback><w:pict><v:shapetype '
        'xmlns:v="urn:schemas-microsoft-com:vml" id="_x0000_t202" coordsize="21600,21600" o:spt="202" '
        'path="m,l,21600r21600,l21600,xe" xmlns:o="urn:schemas-microsoft-com:office:office"><v:stroke '
        'joinstyle="miter"/><v:path gradientshapeok="t" o:connecttype="rect"/></v:shapetype><v:shape '
        'xmlns:v="urn:schemas-microsoft-com:vml" id="Zone1" type="#_x0000_t202" style="position:absolute;'
        'margin-left:252pt;width:157.5pt;height:47.25pt;z-index:251659264" fillcolor="#fff2cc" strokeweight=".5pt">'
        '<v:textbox><w:txbxContent><w:p><w:r><w:rPr><w:b/></w:rPr><w:t xml:space="preserve">Contact urgent : '
        '</w:t></w:r><w:r><w:t>Odile Ferrand 07 98 76 54 32</w:t></w:r></w:p></w:txbxContent></v:textbox>'
        '</v:shape></w:pict></mc:Fallback></mc:AlternateContent></w:r><w:r w:rsidRPr="00FF0011"><w:t>Annexe : '
        'coordonnées.</w:t></w:r></w:p>')
    x = x.replace("<w:sectPr", textbox + "<w:sectPr", 1)
    if 'xmlns:v=' not in x:
        x = x.replace("<w:document ", '<w:document xmlns:v="urn:schemas-microsoft-com:vml" '
                      'xmlns:o="urn:schemas-microsoft-com:office:office" ', 1)
    if 'xmlns:w14=' not in x:
        x = x.replace("<w:document ", '<w:document xmlns:w14="http://schemas.microsoft.com/office/word/2010/'
                      'wordml" ', 1)
    parts["word/document.xml"] = x.encode("utf-8")
    rels_x = parts["word/_rels/document.xml.rels"].decode("utf-8")
    parts["word/_rels/document.xml.rels"] = rels_x.replace(
        "</Relationships>",
        f'<Relationship Id="rIdMail" Type="{R}/hyperlink" Target="mailto:lucien.marchetti@exemple.fr" '
        f'TargetMode="External"/><Relationship Id="rIdFn" Type="{R}/footnotes" Target="footnotes.xml"/>'
        '</Relationships>').encode()
    parts["word/footnotes.xml"] = (
        f'{HDR}<w:footnotes xmlns:w="{W_NS}"><w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/>'
        '</w:r></w:p></w:footnote><w:footnote w:type="continuationSeparator" w:id="0"><w:p><w:r>'
        '<w:continuationSeparator/></w:r></w:p></w:footnote><w:footnote w:id="1"><w:p><w:r><w:rPr><w:rStyle '
        'w:val="FootnoteReference"/></w:rPr><w:footnoteRef/></w:r><w:r><w:t xml:space="preserve"> Mandat signé par '
        'Odile Ferrand, odile.ferrand@exemple.fr.</w:t></w:r></w:p></w:footnote></w:footnotes>').encode()
    parts["[Content_Types].xml"] = parts["[Content_Types].xml"].decode("utf-8").replace(
        "</Types>", '<Override PartName="/word/footnotes.xml" '
        f'ContentType="{CT}wordprocessingml.footnotes+xml"/></Types>').encode("utf-8")
    settings = parts["word/settings.xml"].decode("utf-8")
    if "<w:rsids>" not in settings:
        settings = settings.replace("</w:settings>", '<w:rsids><w:rsidRoot w:val="00AB12CD"/></w:rsids>'
                                    '</w:settings>')
    parts["word/settings.xml"] = settings.encode("utf-8")
    return write_zip(parts)


LETTER_SECRETS = ("Marchetti", "Lucien", "Odile", "Ferrand", "lucien.marchetti@exemple.fr", "06 12 34 56 78",
                  "07 98 76 54 32", "odile.ferrand@exemple.fr", "FR76 3000 6000 0112 3456 7890 189")


# --- Variantes de format / format variants -----------------------------------------------------------------------

_WORD_TYPES = {
    ".docm": "application/vnd.ms-word.document.macroEnabled.main+xml",
    ".dotx": f"{CT}wordprocessingml.template.main+xml",
    ".dotm": "application/vnd.ms-word.template.macroEnabledTemplate.main+xml",
}
_SLIDE_TYPES = {
    ".pptm": "application/vnd.ms-powerpoint.presentation.macroEnabled.main+xml",
    ".ppsx": f"{CT}presentationml.slideshow.main+xml",
    ".potx": f"{CT}presentationml.template.main+xml",
}


def as_variant(data: bytes, ext: str) -> bytes:
    """Même paquet avec le type de contenu principal de `ext` ; .docm/.dotm/.pptm reçoivent un projet VBA / the same
    package with the main content type of `ext`; macro formats get a VBA project."""
    parts = read_zip(data)
    ct = parts["[Content_Types].xml"].decode("utf-8")
    if ext in _WORD_TYPES:
        main, vba, rels_part = "word/document.xml", "word/vbaProject.bin", "word/_rels/document.xml.rels"
        new = _WORD_TYPES[ext]
    else:
        main, vba, rels_part = "ppt/presentation.xml", "ppt/vbaProject.bin", "ppt/_rels/presentation.xml.rels"
        new = _SLIDE_TYPES[ext]
    ct = re.sub(r'(<Override PartName="/' + re.escape(main) + r'" ContentType=")[^"]+(")', r"\g<1>" + new + r"\2",
                ct)
    if ext in (".docm", ".dotm", ".pptm"):
        ct = ct.replace("</Types>", f'<Override PartName="/{vba}" ContentType="application/vnd.ms-office.vbaProject"/>'
                        '</Types>')
        parts[vba] = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"MacroSecretKdx99 Attribute VB_Name" + b"\x00" * 64
        r_x = parts[rels_part].decode("utf-8")
        parts[rels_part] = r_x.replace(
            "</Relationships>", '<Relationship Id="rIdVba" Type="http://schemas.microsoft.com/office/2006/'
            'relationships/vbaProject" Target="vbaProject.bin"/></Relationships>').encode("utf-8")
    parts["[Content_Types].xml"] = ct.encode("utf-8")
    return write_zip(parts)


def with_member(data: bytes, name: str, blob: bytes | str) -> bytes:
    parts = read_zip(data)
    parts[name] = blob.encode("utf-8") if isinstance(blob, str) else blob
    return write_zip(parts)


def simple_docx(paragraphs: list[str], *, body_xml: str | None = None) -> bytes:
    """Petit .docx écrit à la main (pas de modèle python-docx) / small hand-written .docx."""
    body = body_xml if body_xml is not None else "".join(_p(t) for t in paragraphs)
    return write_zip({
        "[Content_Types].xml": (
            f'{HDR}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            f'<Override PartName="/word/document.xml" ContentType="{CT}wordprocessingml.document.main+xml"/>'
            '</Types>'),
        "_rels/.rels": rels([("rId1", f"{R}/officeDocument", "word/document.xml", False)]),
        "word/document.xml": f'{HDR}<w:document {NS}><w:body>{body}<w:sectPr/></w:body></w:document>',
    })


def word_package(body_xml: str, *, footer_xml: str | None = None, header_xml: str | None = None,
                 footnotes_xml: str | None = None, settings_xml: str | None = None) -> bytes:
    """.docx écrit à la main avec, au choix, pied de page, en-tête, notes de bas de page et réglages (contenu des
    racines w:ftr, w:hdr, w:footnotes, w:settings) / hand-written .docx with an optional footer, header, footnotes and
    settings (content of the w:ftr, w:hdr, w:footnotes, w:settings roots)."""
    parts: dict[str, bytes | str] = {}
    items: list[tuple[str, str, str, bool]] = []
    overrides = [("word/document.xml", "document.main+xml")]
    refs = ""
    for name, short, root, inner in (("footer1.xml", "footer", "ftr", footer_xml),
                                     ("header1.xml", "header", "hdr", header_xml),
                                     ("footnotes.xml", "footnotes", "footnotes", footnotes_xml),
                                     ("settings.xml", "settings", "settings", settings_xml)):
        if inner is None:
            continue
        rid = f"rId{len(items) + 1}"
        items.append((rid, f"{R}/{short}", name, False))
        overrides.append((f"word/{name}", f"{short}+xml"))
        parts[f"word/{name}"] = f"{HDR}<w:{root} {NS}>{inner}</w:{root}>"
        if short in ("footer", "header"):
            refs += f'<w:{short}Reference w:type="default" r:id="{rid}"/>'
    parts["[Content_Types].xml"] = (
        f'{HDR}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        + "".join(f'<Override PartName="/{n}" ContentType="{CT}wordprocessingml.{t}"/>' for n, t in overrides)
        + "</Types>")
    parts["_rels/.rels"] = rels([("rId1", f"{R}/officeDocument", "word/document.xml", False)])
    parts["word/_rels/document.xml.rels"] = rels(items)
    parts["word/document.xml"] = (f'{HDR}<w:document {NS}><w:body>{body_xml}<w:sectPr>{refs}'
                                  '<w:pgSz w:w="11906" w:h="16838"/></w:sectPr></w:body></w:document>')
    return write_zip(parts)


def page_field(instr: str = " PAGE ", result: str = "1") -> str:
    """Champ complexe de numéro de page (comme Insertion > Numéro de page) / complex page-number field."""
    return ('<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
            f'<w:r><w:instrText xml:space="preserve">{instr}</w:instrText></w:r>'
            '<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
            f'<w:r><w:t>{result}</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r>')


def para(text: str, style: str | None = None) -> str:
    """Paragraphe d'une course (style de titre facultatif) / one-run paragraph (optional heading style)."""
    ppr = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    return f'<w:p>{ppr}<w:r><w:t xml:space="preserve">{text}</w:t></w:r></w:p>'


def text_box_xml(doc_pr_id: int, text: str) -> str:
    """Paragraphe tenant une zone de texte moderne (sans repli VML) / paragraph holding a modern text box."""
    return ('<w:p><w:r><w:drawing><wp:anchor distT="0" distB="0" distL="0" distR="0" simplePos="0" '
            'relativeHeight="1" behindDoc="0" locked="0" layoutInCell="1" allowOverlap="1"><wp:simplePos x="0" y="0"/>'
            '<wp:positionH relativeFrom="column"><wp:posOffset>0</wp:posOffset></wp:positionH><wp:positionV '
            'relativeFrom="paragraph"><wp:posOffset>0</wp:posOffset></wp:positionV><wp:extent cx="914400" '
            f'cy="457200"/><wp:wrapNone/><wp:docPr id="{doc_pr_id}" name="Zone {doc_pr_id}"/><a:graphic>'
            '<a:graphicData uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"><wps:wsp>'
            f'<wps:cNvSpPr txBox="1"/><wps:spPr/><wps:txbx><w:txbxContent>{_p(text)}</w:txbxContent></wps:txbx>'
            '<wps:bodyPr/></wps:wsp></a:graphicData></a:graphic></wp:anchor></w:drawing></w:r></w:p>')


def _field(instr: str, result: str) -> str:
    return (f'<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve"> {instr} '
            '</w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r>'
            f'<w:r><w:t xml:space="preserve">{result}</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r>')


def features_docx() -> bytes:
    """Particularités courantes des vrais fichiers Word : case à cocher, table des matières, tabulations et sauts,
    caractères spéciaux, traits d'union conditionnel et insécable, champs SEQ/PAGEREF/DATE, tableau imbriqué et
    cellules fusionnées, lettrine, paragraphes répétés, liste / common features of real Word files."""
    body = "".join([
        '<w:p><w:sdt><w:sdtPr><w:alias w:val="Accord"/><w14:checkbox><w14:checked w14:val="0"/></w14:checkbox>'
        '</w:sdtPr><w:sdtContent><w:r><w:rPr><w:rFonts w:ascii="MS Gothic" w:hAnsi="MS Gothic"/></w:rPr>'
        '<w:t>☐</w:t></w:r></w:sdtContent></w:sdt><w:r><w:t xml:space="preserve"> J’accepte les conditions de '
        'Mme Camille Fictif-Exemple.</w:t></w:r></w:p>',
        '<w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve"> TOC \\o "1-3" \\h '
        '</w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r><w:hyperlink w:anchor="_Toc1"><w:r>'
        '<w:t>Introduction</w:t></w:r><w:r><w:tab/></w:r><w:r><w:t>3</w:t></w:r></w:hyperlink></w:p>'
        '<w:p><w:hyperlink w:anchor="_Toc2"><w:r><w:t>Conclusion</w:t></w:r><w:r><w:tab/></w:r><w:r><w:t>7</w:t>'
        '</w:r></w:hyperlink><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>',
        '<w:p><w:r><w:t>Nom :</w:t></w:r><w:r><w:tab/><w:t>Fictif-Exemple</w:t></w:r><w:r><w:br/>'
        '<w:t>Prénom :</w:t><w:tab/><w:t>Camille</w:t></w:r></w:p>',
        _p("Si x &lt; 3 &amp; y &gt; 2 alors * le prix* « augmente » de 5 %."),
        _p("# Ceci n’est pas un titre"),
        _p("&gt; ni une citation"),
        '<w:p><w:r><w:t>Saut de page avant</w:t></w:r><w:r><w:br w:type="page"/></w:r><w:r><w:t>et après.</w:t>'
        '</w:r></w:p>',
        '<w:p><w:r><w:t>anti</w:t></w:r><w:r><w:softHyphen/></w:r><w:r><w:t>constitutionnellement et Jean</w:t>'
        '</w:r><w:r><w:noBreakHyphen/></w:r><w:r><w:t>Pierre Fictif.</w:t></w:r></w:p>',
        '<w:p><w:r><w:t xml:space="preserve">Voir la figure </w:t></w:r>' + _field("SEQ Figure \\* ARABIC", "2")
        + '<w:r><w:t xml:space="preserve">, page </w:t></w:r>' + _field("PAGEREF _Ref1 \\h", "4")
        + '<w:r><w:t xml:space="preserve"> du </w:t></w:r>' + _field('DATE \\@ "dd/MM/yyyy"', "29/11/2026")
        + '</w:p>',
        '<w:tbl><w:tblPr/><w:tblGrid><w:gridCol/><w:gridCol/></w:tblGrid><w:tr><w:tc><w:tcPr>'
        '<w:gridSpan w:val="2"/></w:tcPr>' + _p("Titre fusionné") + '</w:tc></w:tr><w:tr><w:tc>' + _p("Gauche")
        + '</w:tc><w:tc><w:tbl><w:tblPr/><w:tblGrid><w:gridCol/></w:tblGrid><w:tr><w:tc>'
        + _p("Interne Camille Fictif-Exemple") + '</w:tc></w:tr></w:tbl>' + _p("") + '</w:tc></w:tr></w:tbl>',
        '<w:p><w:pPr><w:framePr w:dropCap="drop" w:lines="3" w:wrap="around" w:vAnchor="text" '
        'w:hAnchor="text"/></w:pPr><w:r><w:t>D</w:t></w:r></w:p>'
        + _p("ans la ville de Lyon, le comité s’est réuni."),
        _p("Signature :"), _p("Signature :"),
    ])
    return simple_docx([], body_xml=body)


def big_docx(paragraphs: int) -> bytes:
    """Long document fictif (une personne et un téléphone tous les dix paragraphes) / long fictitious document."""
    out: list[str] = []
    for i in range(paragraphs):
        if i % 10 == 0:
            out.append(_p(f"Le dossier {i} est suivi par Mme Camille Fictif-Exemple, joignable au 06 12 34 56 78."))
        else:
            out.append(_p(f"Paragraphe {i} : le comité a examiné la demande et rendu un avis favorable sur le "
                          f"point {i % 7}."))
    return simple_docx([], body_xml="".join(out))


def odt_bytes() -> bytes:
    """Paquet OpenDocument texte minimal (pour un .docx dont le contenu n'est pas du Word) / minimal ODT package."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/vnd.oasis.opendocument.text",
                   compress_type=zipfile.ZIP_STORED)
        z.writestr("content.xml", '<?xml version="1.0"?><office:document-content xmlns:office="urn:oasis:names:'
                   'tc:opendocument:xmlns:office:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">'
                   '<office:body><office:text><text:p>Bonjour Lucien Marchetti</text:p></office:text></office:body>'
                   '</office:document-content>')
        z.writestr("META-INF/manifest.xml", '<?xml version="1.0"?><manifest:manifest xmlns:manifest="urn:oasis:'
                   'names:tc:opendocument:xmlns:manifest:1.0"><manifest:file-entry manifest:full-path="/" '
                   'manifest:media-type="application/vnd.oasis.opendocument.text"/></manifest:manifest>')
    return buf.getvalue()


# --- Évier de cuisine PowerPoint / PowerPoint kitchen sink -------------------------------------------------------

def kitchen_pptx() -> tuple[bytes, dict[str, str]]:
    """Un .pptx avec 48 cachettes de texte (« Kpp… ») ; python-pptx pour la base, XML brut pour le reste / a .pptx
    with 48 hiding places. Rend (octets, {marqueur: cachette})."""
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches

    surfaces: dict[str, str] = {}

    def m(key: str, where: str) -> str:
        surfaces[key] = where
        return key

    prs = Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[1])
    s1.shapes.title.text = m("Kpp01", "slide title placeholder")
    s1.placeholders[1].text_frame.text = m("Kpp02", "body placeholder text") + " pour Lucien Marchetti"
    s1._element.cSld.set("name", m("Kpp27", "slide name (p:cSld name attribute)"))
    tbl = s1.shapes.add_table(2, 2, Inches(0.5), Inches(4), Inches(4), Inches(1)).table
    tbl.cell(0, 0).text = "Nom"
    tbl.cell(1, 1).text = m("Kpp03", "table cell")
    s1.notes_slide.notes_text_frame.text = m("Kpp04", "speaker notes")
    tb = s1.shapes.add_textbox(Inches(5), Inches(4), Inches(3), Inches(1))
    tb.name = m("Kpp25", "shape name (p:cNvPr name)")
    tb.text_frame.text = "Lien "
    run = tb.text_frame.paragraphs[0].add_run()
    run.text = m("Kpp10c", "hyperlink display text")
    run.hyperlink.address = "mailto:" + m("Kpp10", "hyperlink target (slide rels, mailto)") + "@exemple.fr"
    a_ns = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    run._r.find(f"{a_ns}rPr").find(f"{a_ns}hlinkClick").set("tooltip", m("Kpp10b", "hyperlink tooltip attribute"))
    tb._element.nvSpPr.cNvPr.set("descr", m("Kpp25d", "text box alt text (cNvPr descr)"))
    hidden = s1.shapes.add_textbox(Inches(5), Inches(5), Inches(3), Inches(1))
    hidden.text_frame.text = m("Kpp08", "hidden shape text (cNvPr hidden=1)")
    hidden._element.nvSpPr.cNvPr.set("hidden", "1")
    grp = s1.shapes.add_group_shape()
    grp.shapes.add_textbox(Inches(0.5), Inches(6), Inches(2), Inches(0.5)).text_frame.text = m(
        "Kpp06", "group shape text")
    pic = s1.shapes.add_picture(io.BytesIO(png("Kpp07 photo")), Inches(7), Inches(1), Inches(1), Inches(0.5))
    pic._element.nvPicPr.cNvPr.set("descr", m("Kpp07", "picture alt text descr"))
    pic._element.nvPicPr.cNvPr.set("title", m("Kpp07b", "picture alt title"))
    pic.name = m("Kpp07c", "picture shape name")
    s2 = prs.slides.add_slide(prs.slide_layouts[5])
    s2.shapes.title.text = m("Kpp09", "hidden slide title (sld show=0)")
    s2._element.set("show", "0")
    s3 = prs.slides.add_slide(prs.slide_layouts[5])
    s3.shapes.title.text = "Graphique"
    data = CategoryChartData()
    data.categories = [m("Kpp05", "chart category (strCache + embedded xlsx)")]
    data.add_series(m("Kpp05s", "chart series name"), (3,))
    chart = s3.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(1.5), Inches(6), Inches(4),
                                data).chart
    chart.has_title = True
    chart.chart_title.text_frame.text = m("Kpp05t", "chart title")
    chart.value_axis.has_title = True
    chart.value_axis.axis_title.text_frame.text = m("Kpp05a", "chart axis title")
    prs.core_properties.author = m("Kpp18", "core creator")
    prs.core_properties.last_modified_by = m("Kpp18m", "core lastModifiedBy")
    prs.core_properties.title = m("Kpp18t", "core title")
    prs.core_properties.comments = m("Kpp18d", "core description")
    buf = io.BytesIO()
    prs.save(buf)
    parts: dict[str, bytes | str] = dict(read_zip(buf.getvalue()))

    def text(name: str) -> str:
        v = parts[name]
        return v.decode("utf-8") if isinstance(v, bytes) else v

    def add_rel(rels_name: str, rid: str, typ: str, target: str, external: bool = False) -> None:
        mode = ' TargetMode="External"' if external else ""
        if rels_name not in parts:
            parts[rels_name] = (f'{HDR}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
                                'relationships"></Relationships>')
        parts[rels_name] = text(rels_name).replace(
            "</Relationships>", f'<Relationship Id="{rid}" Type="{typ}" Target="{target}"{mode}/></Relationships>')

    def add_ct(part: str, ctype: str) -> None:
        parts["[Content_Types].xml"] = text("[Content_Types].xml").replace(
            "</Types>", f'<Override PartName="/{part}" ContentType="{ctype}"/></Types>')

    def add_default(ext: str, ctype: str) -> None:
        ct = text("[Content_Types].xml")
        if f'Extension="{ext}"' not in ct:
            parts["[Content_Types].xml"] = ct.replace("<Default ", f'<Default Extension="{ext}" '
                                                      f'ContentType="{ctype}"/><Default ', 1)

    nsdecl = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
              f'xmlns:r="{R}" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')

    def sp(id_: int, txt: str, name: str = "Zone") -> str:
        return (f'<p:sp><p:nvSpPr><p:cNvPr id="{id_}" name="{name}"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>'
                '<p:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="914400" cy="300000"/></a:xfrm>'
                '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr><p:txBody><a:bodyPr/><a:lstStyle/>'
                f'<a:p><a:r><a:rPr lang="fr-FR"/><a:t>{txt}</a:t></a:r></a:p></p:txBody></p:sp>')

    slide1, s1rels = "ppt/slides/slide1.xml", "ppt/slides/_rels/slide1.xml.rels"
    x = text(slide1)
    extra: list[str] = []
    extra.append('<p:sp><p:nvSpPr><p:cNvPr id="900" name="Champ"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>'
                 '<p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:fld id="{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}"'
                 f' type="datetime1"><a:rPr lang="fr-FR"/><a:t>{m("Kpp26", "a:fld field text")}</a:t></a:fld></a:p>'
                 '</p:txBody></p:sp>')
    extra.append('<p:sp><p:nvSpPr><p:cNvPr id="901" name="Action"><a:hlinkClick r:id="rIdAct" '
                 'action="ppaction://program"/></p:cNvPr><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr/>'
                 '<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:t>Lancer</a:t></a:r></a:p></p:txBody></p:sp>')
    surfaces["Kpp29"] = "click action ppaction://program target path (slide rels)"
    add_rel(s1rels, "rIdAct", f"{R}/hyperlink", "file:///C:/Users/Kpp29/outil.exe", True)
    extra.append('<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
                 '<mc:Choice xmlns:p14="http://schemas.microsoft.com/office/powerpoint/2010/main" Requires="p14">'
                 + sp(902, m("Kpp21", "shape inside mc:AlternateContent/mc:Choice (spTree level)"))
                 + '</mc:Choice><mc:Fallback>' + sp(903, m("Kpp21f", "shape inside mc:Fallback (spTree level)"))
                 + '</mc:Fallback></mc:AlternateContent>')
    extra.append('<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="904" name="Diagramme"/><p:cNvGraphicFramePr/>'
                 '<p:nvPr/></p:nvGraphicFramePr><p:xfrm><a:off x="0" y="0"/><a:ext cx="914400" cy="914400"/>'
                 '</p:xfrm><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/diagram">'
                 '<dgm:relIds xmlns:dgm="http://schemas.openxmlformats.org/drawingml/2006/diagram" r:dm="rIdDm" '
                 'r:lo="rIdLo" r:qs="rIdQs" r:cs="rIdCs"/></a:graphicData></a:graphic></p:graphicFrame>')
    surfaces["Kpp20"] = "SmartArt data model text (ppt/diagrams/data1.xml)"
    surfaces["Kpp20d"] = "SmartArt cached drawing (ppt/diagrams/drawing1.xml)"
    dm = ('<?xml version="1.0"?><dgm:dataModel xmlns:dgm="http://schemas.openxmlformats.org/drawingml/2006/diagram" '
          'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><dgm:ptLst><dgm:pt modelId="{1}" '
          'type="doc"><dgm:prSet/><dgm:spPr/><dgm:t><a:bodyPr/><a:p><a:endParaRPr/></a:p></dgm:t></dgm:pt>'
          '<dgm:pt modelId="{2}"><dgm:prSet/><dgm:spPr/><dgm:t><a:bodyPr/><a:p><a:r><a:t>Kpp20</a:t></a:r></a:p>'
          '</dgm:t></dgm:pt></dgm:ptLst></dgm:dataModel>')
    dd = ('<?xml version="1.0"?><dsp:drawing xmlns:dsp="http://schemas.microsoft.com/office/drawing/2008/diagram" '
          'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><dsp:spTree><dsp:nvGrpSpPr><dsp:cNvPr '
          'id="0" name=""/><dsp:cNvGrpSpPr/></dsp:nvGrpSpPr><dsp:grpSpPr/><dsp:sp modelId="{2}"><dsp:nvSpPr>'
          '<dsp:cNvPr id="0" name=""/><dsp:cNvSpPr/></dsp:nvSpPr><dsp:spPr/><dsp:txBody><a:bodyPr/><a:p><a:r>'
          '<a:t>Kpp20d</a:t></a:r></a:p></dsp:txBody></dsp:sp></dsp:spTree></dsp:drawing>')
    dmin = '<?xml version="1.0"?><dgm:layoutDef xmlns:dgm="http://schemas.openxmlformats.org/drawingml/2006/diagram"/>'
    for name, body, rid, typ, ctype in (
            ("data1.xml", dm, "rIdDm", f"{R}/diagramData", f"{CT}drawingml.diagramData+xml"),
            ("layout1.xml", dmin, "rIdLo", f"{R}/diagramLayout", f"{CT}drawingml.diagramLayout+xml"),
            ("quickStyle1.xml", dmin.replace("layoutDef", "styleDef"), "rIdQs", f"{R}/diagramQuickStyle",
             f"{CT}drawingml.diagramStyle+xml"),
            ("colors1.xml", dmin.replace("layoutDef", "colorsDef"), "rIdCs", f"{R}/diagramColors",
             f"{CT}drawingml.diagramColors+xml"),
            ("drawing1.xml", dd, "rIdDd", "http://schemas.microsoft.com/office/2007/relationships/diagramDrawing",
             "application/vnd.ms-office.drawingml.diagramDrawing+xml")):
        parts[f"ppt/diagrams/{name}"] = body
        add_rel(s1rels, rid, typ, f"../diagrams/{name}")
        add_ct(f"ppt/diagrams/{name}", ctype)
    extra.append('<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="905" name="Objet"/><p:cNvGraphicFramePr/>'
                 '<p:nvPr/></p:nvGraphicFramePr><p:xfrm><a:off x="0" y="0"/><a:ext cx="914400" cy="914400"/>'
                 '</p:xfrm><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/presentationml/2006/ole">'
                 f'<p:oleObj name="{m("Kpp22n", "OLE object name attribute")}" progId="Excel.Sheet.12" r:id="rIdOle">'
                 '<p:embed/><p:pic><p:nvPicPr><p:cNvPr id="0" name=""/><p:cNvPicPr/><p:nvPr/></p:nvPicPr>'
                 '<p:blipFill><a:blip r:embed="rIdOleImg"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
                 '<p:spPr/></p:pic></p:oleObj></a:graphicData></a:graphic></p:graphicFrame>')
    surfaces["Kpp22"] = "OLE embedded workbook cell (ppt/embeddings/*.xlsx)"
    parts["ppt/embeddings/Microsoft_Excel_Worksheet.xlsx"] = mini_xlsx(["Kpp22"])
    parts["ppt/media/ole_preview.png"] = png("Kpp22")
    add_default("xlsx", f"{CT}spreadsheetml.sheet")
    add_rel(s1rels, "rIdOle", f"{R}/package", "../embeddings/Microsoft_Excel_Worksheet.xlsx")
    add_rel(s1rels, "rIdOleImg", f"{R}/image", "../media/ole_preview.png")
    x = x.replace("</p:spTree>", "".join(extra) + "</p:spTree><p:custDataLst><p:tags r:id=\"rIdTag\"/>"
                  "</p:custDataLst>", 1)
    parts[slide1] = x
    parts["ppt/tags/tag1.xml"] = (f'<?xml version="1.0"?><p:tagLst {nsdecl}><p:tag name="CLIENT" '
                                  f'val="{m("Kpp13", "tag value (ppt/tags/tag1.xml)")}"/></p:tagLst>')
    add_rel(s1rels, "rIdTag", f"{R}/tags", "../tags/tag1.xml")
    add_ct("ppt/tags/tag1.xml", f"{CT}presentationml.tags+xml")
    parts["ppt/commentAuthors.xml"] = (f'<?xml version="1.0"?><p:cmAuthorLst {nsdecl}><p:cmAuthor id="0" '
                                       f'name="{m("Kpp11b", "legacy comment author name (commentAuthors.xml)")}" '
                                       'initials="KP" lastIdx="1" clrIdx="0"/></p:cmAuthorLst>')
    parts["ppt/comments/comment1.xml"] = (f'<?xml version="1.0"?><p:cmLst {nsdecl}><p:cm authorId="0" '
                                          'dt="2024-01-01T00:00:00.000" idx="1"><p:pos x="10" y="10"/>'
                                          f'<p:text>{m("Kpp11", "legacy comment text")}</p:text></p:cm></p:cmLst>')
    add_rel("ppt/_rels/presentation.xml.rels", "rIdCmA", f"{R}/commentAuthors", "commentAuthors.xml")
    add_rel(s1rels, "rIdCm", f"{R}/comments", "../comments/comment1.xml")
    add_ct("ppt/commentAuthors.xml", f"{CT}presentationml.commentAuthors+xml")
    add_ct("ppt/comments/comment1.xml", f"{CT}presentationml.comments+xml")
    p188 = "http://schemas.microsoft.com/office/powerpoint/2018/8/main"
    parts["ppt/authors.xml"] = (f'<?xml version="1.0"?><p188:authorLst xmlns:p188="{p188}">'
                                '<p188:author id="{AAAA0000-0000-0000-0000-000000000001}" '
                                f'name="{m("Kpp12b", "modern comment author (authors.xml)")}" initials="KP" '
                                f'userId="S::{m("Kpp12u", "modern comment author userId (e-mail)")}@exemple.fr::0" '
                                'providerId="AD"/></p188:authorLst>')
    parts["ppt/comments/modernComment_100_0.xml"] = (
        f'<?xml version="1.0"?><p188:cmLst xmlns:p188="{p188}" xmlns:a="http://schemas.openxmlformats.org/drawingml/'
        '2006/main"><p188:cm id="{BBBB0000-0000-0000-0000-000000000001}" '
        'authorId="{AAAA0000-0000-0000-0000-000000000001}" created="2024-01-01T00:00:00.000"><p188:txBody>'
        f'<a:bodyPr/><a:p><a:r><a:t>{m("Kpp12", "modern comment text")}</a:t></a:r></a:p></p188:txBody></p188:cm>'
        '</p188:cmLst>')
    add_rel("ppt/_rels/presentation.xml.rels", "rIdAuth",
            "http://schemas.microsoft.com/office/2018/10/relationships/authors", "authors.xml")
    add_rel(s1rels, "rIdMcm", "http://schemas.microsoft.com/office/2018/10/relationships/comments",
            "../comments/modernComment_100_0.xml")
    add_ct("ppt/authors.xml", "application/vnd.ms-powerpoint.authors+xml")
    add_ct("ppt/comments/modernComment_100_0.xml", "application/vnd.ms-powerpoint.comments+xml")
    parts["ppt/changesInfos/changesInfo1.xml"] = (
        '<?xml version="1.0"?><pc:chgInfo xmlns:pc="http://schemas.microsoft.com/office/powerpoint/2013/main/command">'
        f'<pc:docChgLst><pc:chgData name="{m("Kpp24", "co-authoring change author (changesInfo)")}" '
        f'userId="{m("Kpp24u", "co-authoring change userId")}" providerId="AD"/><pc:docChg chg="modSld"/>'
        '</pc:docChgLst></pc:chgInfo>')
    add_rel("ppt/_rels/presentation.xml.rels", "rIdChg",
            "http://schemas.microsoft.com/office/2016/11/relationships/changesInfo", "changesInfos/changesInfo1.xml")
    add_ct("ppt/changesInfos/changesInfo1.xml", "application/vnd.ms-powerpoint.changesinfo+xml")
    pres = text("ppt/presentation.xml")
    rels_pres = text("ppt/_rels/presentation.xml.rels")
    sld = (re.search(r'Id="(rId\d+)"[^>]*Target="slides/slide1.xml"', rels_pres)
           or re.search(r'Target="slides/slide1.xml"[^>]*Id="(rId\d+)"', rels_pres))
    assert sld is not None
    pres = pres.replace(
        "</p:presentation>",
        f'<p:custShowLst><p:custShow name="{m("Kpp15", "custom show name")}" id="0"><p:sldLst><p:sld '
        f'r:id="{sld.group(1)}"/></p:sldLst></p:custShow></p:custShowLst><p:extLst><p:ext '
        'uri="{521415D9-36F7-43E2-AB2F-B90AF26B5E84}"><p14:sectionLst xmlns:p14="http://schemas.microsoft.com/office/'
        f'powerpoint/2010/main"><p14:section name="{m("Kpp14", "section name (p14:sectionLst)")}" '
        'id="{CCCC0000-0000-0000-0000-000000000001}"><p14:sldIdLst><p14:sldId id="256"/></p14:sldIdLst>'
        '</p14:section></p14:sectionLst></p:ext></p:extLst></p:presentation>')
    parts["ppt/presentation.xml"] = pres
    lay = "ppt/slideLayouts/slideLayout2.xml"
    parts[lay] = text(lay).replace("</p:spTree>", sp(950, m("Kpp16", "free text on a slide layout"))
                                   + "</p:spTree>", 1)
    mst = "ppt/slideMasters/slideMaster1.xml"
    parts[mst] = text(mst).replace("</p:spTree>", sp(951, m("Kpp17", "free text on the slide master"))
                                   + "</p:spTree>", 1)
    nm = next(n for n in parts if n.startswith("ppt/notesMasters/notesMaster"))
    parts[nm] = text(nm).replace("</p:spTree>", sp(952, m("Kpp23", "free text on the notes master"))
                                 + "</p:spTree>", 1)
    parts["docProps/app.xml"] = text("docProps/app.xml").replace(
        "</Properties>", f"<Company>{m('Kpp18c', 'app Company')}</Company></Properties>")
    parts["docProps/custom.xml"] = (
        '<?xml version="1.0"?><Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/'
        'custom-properties" xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
        '<property fmtid="{D5CDD505-2E9C-101B-9397-08002B2CF9AE}" pid="2" name="Client">'
        f'<vt:lpwstr>{m("Kpp18p", "custom property value")}</vt:lpwstr></property></Properties>')
    add_rel("_rels/.rels", "rIdCustom", f"{R}/custom-properties", "docProps/custom.xml")
    add_ct("docProps/custom.xml", f"{CT}custom-properties+xml")
    parts["docProps/thumbnail.jpeg"] = jpeg("Kpp19")
    surfaces["Kpp19"] = "thumbnail (rendering of slide 1)"
    add_rel("_rels/.rels", "rIdThumb", "http://schemas.openxmlformats.org/package/2006/relationships/metadata/"
            "thumbnail", "docProps/thumbnail.jpeg")
    add_default("jpeg", "image/jpeg")
    return write_zip(parts), surfaces


def deck_pptx() -> bytes:
    """Présentation réaliste fictive : titre, puces, tableau, notes, une image, une diapositive masquée / realistic
    fictitious deck."""
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[1])
    s1.shapes.title.text = "Suivi du dossier de Lucien Marchetti"
    body = s1.placeholders[1].text_frame
    body.text = "Contact : lucien.marchetti@exemple.fr"
    para = body.add_paragraph()
    r1 = para.add_run()
    r1.text = "Référente : Mme Odile "
    r2 = para.add_run()
    r2.text = "Ferrand"
    r2.font.bold = True
    body.add_paragraph().text = "Téléphone : 06 12 34 56 78"
    s1.notes_slide.notes_text_frame.text = "Rappeler Odile Ferrand au 07 98 76 54 32 avant la réunion."
    tbl = s1.shapes.add_table(3, 2, Inches(0.5), Inches(4.5), Inches(5), Inches(1.2)).table
    tbl.cell(0, 0).text, tbl.cell(0, 1).text = "Nom", "Rôle"
    tbl.cell(1, 0).text, tbl.cell(1, 1).text = "Lucien Marchetti", "Demandeur"
    tbl.cell(2, 0).text, tbl.cell(2, 1).text = "Odile Ferrand", "Référente"
    s1.shapes.add_picture(io.BytesIO(png("photo")), Inches(7), Inches(1), Inches(1), Inches(1))
    s2 = prs.slides.add_slide(prs.slide_layouts[5])
    s2.shapes.title.text = "Diapositive cachée sur Bertrand Lescure"
    s2._element.set("show", "0")
    s3 = prs.slides.add_slide(prs.slide_layouts[1])
    s3.shapes.title.text = "Décision"
    s3.placeholders[1].text_frame.text = "Le dossier de Lucien Marchetti est accepté."
    prs.core_properties.author = "Odile Ferrand"
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


DECK_SECRETS = ("Marchetti", "Lucien", "Odile", "Ferrand", "lucien.marchetti@exemple.fr", "06 12 34 56 78",
                "07 98 76 54 32", "Bertrand", "Lescure")
