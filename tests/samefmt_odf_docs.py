"""Documents OpenDocument fictifs en XML brut pour l'export dans le format du document / fictitious ODF documents.

Toutes les valeurs sont inventées. Les « plans de travail » (kitchen sinks) cachent un marqueur unique (« Kod01 »,
« Kop05 »…) dans chaque recoin d'un fichier ODT ou ODP ; `surfaces` dit où, et si le convertisseur le lit (True) ou
non (False). Un marqueur non lu doit disparaître du fichier protégé ; un marqueur lu doit y être masqué ou montré
exactement comme dans protected_md. All values are invented. The kitchen sinks hide one unique marker in every corner
of an ODT or ODP file; `surfaces` says where, and whether the converter reads it.
"""

from __future__ import annotations

import io
import zipfile

NS = ('xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
      'xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" '
      'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
      'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
      'xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" '
      'xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" '
      'xmlns:xlink="http://www.w3.org/1999/xlink" xmlns:dc="http://purl.org/dc/elements/1.1/" '
      'xmlns:meta="urn:oasis:names:tc:opendocument:xmlns:meta:1.0" '
      'xmlns:number="urn:oasis:names:tc:opendocument:xmlns:datastyle:1.0" '
      'xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0" '
      'xmlns:form="urn:oasis:names:tc:opendocument:xmlns:form:1.0" '
      'xmlns:presentation="urn:oasis:names:tc:opendocument:xmlns:presentation:1.0" '
      'xmlns:config="urn:oasis:names:tc:opendocument:xmlns:config:1.0" '
      'xmlns:script="urn:oasis:names:tc:opendocument:xmlns:script:1.0" '
      'xmlns:anim="urn:oasis:names:tc:opendocument:xmlns:animation:1.0" '
      'xmlns:smil="urn:oasis:names:tc:opendocument:xmlns:smil-compatible:1.0" '
      'xmlns:chart="urn:oasis:names:tc:opendocument:xmlns:chart:1.0" '
      'xmlns:xhtml="http://www.w3.org/1999/xhtml" xmlns:ooo="http://openoffice.org/2004/office" '
      'xmlns:officeooo="http://openoffice.org/2009/office" '
      'xmlns:loext="urn:org:documentfoundation:names:experimental:office:xmlns:loext:1.0" office:version="1.3"')
HDR = '<?xml version="1.0" encoding="UTF-8"?>'
OD = "application/vnd.oasis.opendocument."
ODT_MIME = OD + "text"
ODP_MIME = OD + "presentation"


def package(mimetype: str, content: str, styles: str | None = None, *, extra: dict[str, bytes | str] | None = None,
            media: dict[str, str] | None = None, manifest: str | None = None, stored: bool = True) -> bytes:
    """Paquet ODF : mimetype d'abord (non compressé sauf `stored=False`), puis les parties, puis le manifeste /
    ODF package: mimetype first, then the parts, then the manifest."""
    files: dict[str, bytes] = {"content.xml": content.encode("utf-8")}
    if styles is not None:
        files["styles.xml"] = styles.encode("utf-8")
    for name, blob in (extra or {}).items():
        files[name] = blob.encode("utf-8") if isinstance(blob, str) else blob
    if manifest is None:
        kinds = {"content.xml": "text/xml", "styles.xml": "text/xml", **(media or {})}
        entries = "".join(f'<manifest:file-entry manifest:full-path="{n}" manifest:media-type="{kinds.get(n, "")}"/>'
                          for n in [*files, *(k for k in (media or {}) if k.endswith("/"))])
        manifest = (f'{HDR}<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" '
                    f'manifest:version="1.3"><manifest:file-entry manifest:full-path="/" manifest:version="1.3" '
                    f'manifest:media-type="{mimetype}"/>{entries}</manifest:manifest>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        if mimetype:
            z.writestr(zipfile.ZipInfo("mimetype", (2024, 1, 1, 0, 0, 0)), mimetype,
                       compress_type=zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED)
        for name, blob in files.items():
            z.writestr(zipfile.ZipInfo(name, (2024, 1, 1, 0, 0, 0)), blob, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr(zipfile.ZipInfo("META-INF/manifest.xml", (2024, 1, 1, 0, 0, 0)), manifest,
                   compress_type=zipfile.ZIP_DEFLATED)
    return buf.getvalue()


def content_xml(body: str, *, kind: str = "text", auto: str = "", top: str = "", root_attr: str = "") -> str:
    return (f'{HDR}<office:document-content {NS}{root_attr}>{top}<office:font-face-decls><style:font-face '
            'style:name="Liberation Serif" svg:font-family="&apos;Liberation Serif&apos;"/></office:font-face-decls>'
            f'<office:automatic-styles>{auto}</office:automatic-styles><office:body><office:{kind}>{body}'
            f'</office:{kind}></office:body></office:document-content>')


def styles_xml(styles: str = "", master: str = "", *, auto: str = "", fonts: str = "", root_attr: str = "") -> str:
    return (f'{HDR}<office:document-styles {NS}{root_attr}><office:font-face-decls>{fonts}</office:font-face-decls>'
            f'<office:styles>{styles}</office:styles><office:automatic-styles>{auto}</office:automatic-styles>'
            f'<office:master-styles>{master}</office:master-styles></office:document-styles>')


def _meta(prefix: str, m) -> str:
    return (f'{HDR}<office:document-meta {NS}><office:meta><meta:generator>Probe</meta:generator>'
            f'<meta:initial-creator>{m(prefix + "18", "meta initial-creator")}</meta:initial-creator>'
            f'<dc:creator>{m(prefix + "18c", "meta dc:creator")}</dc:creator>'
            f'<meta:printed-by>{m(prefix + "18p", "meta printed-by")}</meta:printed-by>'
            f'<dc:title>{m(prefix + "18t", "meta dc:title")}</dc:title>'
            f'<dc:description>{m(prefix + "18d", "meta dc:description")}</dc:description>'
            f'<meta:user-defined meta:name="Client">{m(prefix + "18u", "meta user-defined")}</meta:user-defined>'
            f'<meta:template xlink:type="simple" xlink:href="file:///C:/Users/{m(prefix + "18h", "meta template path")}'
            '/Modeles/modele.ott" xlink:title="modele"/></office:meta></office:document-meta>')


def _settings(prefix: str, m) -> str:
    return (f'{HDR}<office:document-settings {NS}><office:settings>'
            '<config:config-item-set config:name="ooo:configuration-settings">'
            '<config:config-item config:name="PrinterName" config:type="string">'
            f'{m(prefix + "19", "settings PrinterName")}</config:config-item>'
            '<config:config-item config:name="CurrentDatabaseDataSource" config:type="string">'
            f'{m(prefix + "19b", "settings database source")}</config:config-item></config:config-item-set>'
            '</office:settings></office:document-settings>')


def _package_extras(prefix: str, m) -> dict[str, bytes | str]:
    return {
        "meta.xml": _meta(prefix, m), "settings.xml": _settings(prefix, m),
        "Thumbnails/thumbnail.png": b"\x89PNG fictive " + m(prefix + "20", "thumbnail").encode(),
        "manifest.rdf": (f'{HDR}<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description '
                         f'rdf:about="{m(prefix + "60", "manifest.rdf")}"/></rdf:RDF>'),
        "Configurations2/accelerator/current.xml": f'{HDR}<a>{m(prefix + "61", "Configurations2")}</a>',
        "layout-cache": m(prefix + "66", "layout-cache").encode(),
        "Basic/Standard/Module1.xml": (f'{HDR}<script:module xmlns:script="http://openoffice.org/2000/script" '
                                       f'script:name="Module1" script:language="StarBasic">Sub Main\n  MsgBox '
                                       f'"{m(prefix + "22", "Basic macro source")}"\nEnd Sub</script:module>'),
    }


class Surfaces(dict):
    """marqueur → (où, lu par le convertisseur) / marker → (where, read by the converter)."""

    def mark(self, key: str, where: str, read: bool = False) -> str:
        assert key not in self, key
        self[key] = (where, read)
        return key


# --- ODT ------------------------------------------------------------------------------------------------------------

def kitchen_odt() -> tuple[bytes, Surfaces]:
    S = Surfaces()

    def m(key: str, where: str, read: bool = False) -> str:
        return S.mark(key, where, read)

    auto = ('<style:style style:name="Hid" style:family="text"><style:text-properties text:display="none"/>'
            '</style:style><style:style style:name="HidP" style:family="paragraph"><style:text-properties '
            'text:display="none"/></style:style><style:style style:name="T1" style:family="text">'
            '<style:text-properties fo:font-weight="bold" officeooo:rsid="0012ab"/></style:style>'
            '<style:style style:name="Sect" style:family="section"/><style:style style:name="fr1" '
            'style:family="graphic"><style:graphic-properties draw:fill="bitmap" draw:fill-image-name="Motif"/>'
            '</style:style>')
    scripts = ('<office:scripts><office:script script:language="ooo:Basic"><ooo:libraries><ooo:library-embedded '
               'ooo:name="Standard"><ooo:module ooo:name="Module1"><ooo:source-code>REM '
               f'{m("Kod32", "office:scripts source in content.xml")}</ooo:source-code></ooo:module>'
               '</ooo:library-embedded></ooo:libraries></office:script></office:scripts>')
    body = [
        '<office:forms><form:form form:name="F"><form:text form:name="nom" form:control-implementation='
        '"ooo:com.sun.star.form.component.TextField" form:id="c1" '
        f'form:current-value="{m("Kod17", "form current-value")}" form:value="{m("Kod17v", "form value")}"/>'
        '</form:form></office:forms>',
        '<text:variable-decls><text:variable-decl office:value-type="string" '
        f'text:name="{m("Kod24", "variable-decl name")}"/></text:variable-decls>',
        '<text:sequence-decls><text:sequence-decl text:display-outline-level="0" '
        f'text:name="{m("Kod62", "sequence-decl name")}"/></text:sequence-decls>',
        f'<table:content-validations><table:content-validation table:name="{m("Kod72n", "validation name")}" '
        f'table:condition="of:cell-content()=&quot;{m("Kod72c", "validation condition")}&quot;">'
        f'<table:help-message table:title="{m("Kod72t", "validation help title")}"><text:p>'
        f'{m("Kod72", "validation help text", True)}</text:p></table:help-message></table:content-validation>'
        '</table:content-validations>',
        '<text:user-field-decls><text:user-field-decl office:value-type="string" '
        f'office:string-value="{m("Kod12", "user-field-decl string-value")}" text:name="client"/>'
        '</text:user-field-decls>',
        '<text:tracked-changes text:track-changes="true"><text:changed-region text:id="ct1"><text:deletion>'
        f'<office:change-info><dc:creator>{m("Kod08b", "deletion author")}</dc:creator><dc:date>2024-01-01T00:00:00'
        f'</dc:date></office:change-info><text:p>{m("Kod08", "tracked deletion text")}</text:p></text:deletion>'
        '</text:changed-region><text:changed-region text:id="ct2"><text:insertion><office:change-info><dc:creator>'
        f'{m("Kod08i", "insertion author")}</dc:creator><dc:date>2024-01-01T00:00:00</dc:date></office:change-info>'
        '</text:insertion></text:changed-region></text:tracked-changes>',
        f'<text:h text:outline-level="1">{m("Kod02", "heading", True)}</text:h>',
        f'<text:p text:style-name="Courrier_20_Lucien_20_Marchetti">{m("Kod01", "body paragraph", True)} pour '
        'Lucien Marchetti, lucien.marchetti@exemple.fr, 06 12 34 56 78.</text:p>',
        f'<table:table table:name="{m("Kod03n", "table name")}"><table:title>{m("Kod37", "table:title")}</table:title>'
        f'<table:desc>{m("Kod37d", "table:desc")}</table:desc><table:table-column/><table:table-row>'
        f'<table:table-cell office:value-type="string" office:string-value="{m("Kod03v", "cell string-value")}" '
        f'table:formula="of:=&quot;{m("Kod03f", "cell formula")}&quot;"><text:p>{m("Kod03", "table cell", True)}'
        '</text:p></table:table-cell></table:table-row></table:table>',
        '<text:p>Renvoi<text:note text:id="n1" text:note-class="footnote"><text:note-citation '
        f'text:label="{m("Kod06c", "note citation label")}">Kod06c</text:note-citation><text:note-body><text:p>'
        f'{m("Kod06", "footnote", True)}</text:p></text:note-body></text:note> suite</text:p>',
        '<text:p>Commenté<office:annotation office:name="c1"><dc:creator>'
        f'{m("Kod07b", "annotation author")}</dc:creator><dc:date>2024-01-01T00:00:00</dc:date><text:p>'
        f'{m("Kod07", "annotation text")}</text:p></office:annotation>'
        'ici<office:annotation-end office:name="c1"/> fin</text:p>',
        '<text:p>Avant<text:change text:change-id="ct1"/> <text:change-start text:change-id="ct2"/>'
        f'{m("Kod80", "tracked insertion text", True)}<text:change-end text:change-id="ct2"/></text:p>',
        f'<text:p>Visible <text:span text:style-name="Hid">{m("Kod09", "hidden span")}</text:span></text:p>',
        f'<text:p text:style-name="HidP">{m("Kod09p", "hidden paragraph (style)")}</text:p>',
        '<text:p>Caché<text:hidden-text text:condition="ooow:1" '
        f'text:string-value="{m("Kod09h", "hidden-text string-value")}" text:is-hidden="true"/></text:p>',
        '<text:p><text:hidden-paragraph text:condition="ooow:1" text:is-hidden="true"/>'
        f'{m("Kod09m", "hidden paragraph (field)")}</text:p>',
        f'<text:section text:name="{m("Kod16", "hidden section name")}" text:display="none" text:style-name="Sect">'
        f'<text:p>{m("Kod09s", "hidden section text")}</text:p></text:section>',
        '<text:section text:name="Cond" text:display="condition" '
        f'text:condition="ooow:{m("Kod13c", "section condition")} == 1"><text:p>{m("Kod81", "condition section", True)}'
        '</text:p></text:section>',
        f'<text:p><text:a xlink:type="simple" xlink:href="mailto:{m("Kod10", "link target")}@exemple.fr" '
        f'office:title="{m("Kod10b", "link office:title")}">{m("Kod82", "link text", True)}<office:event-listeners>'
        '<script:event-listener script:language="ooo:script" script:event-name="dom:click" '
        f'xlink:href="vnd.sun.star.script:{m("Kod40", "event listener")}"/></office:event-listeners></text:a></text:p>',
        f'<text:p>Photo <draw:frame draw:name="{m("Kod11n", "frame name")}" draw:style-name="fr1" svg:width="2cm" '
        'svg:height="1cm" text:anchor-type="as-char"><draw:image xlink:href="Pictures/photo.png" xlink:type="simple"/>'
        f'<svg:title>{m("Kod11t", "image svg:title", True)}</svg:title><svg:desc>{m("Kod11", "image svg:desc", True)}'
        '</svg:desc></draw:frame> après</text:p>',
        f'<text:p><text:user-field-get text:name="client">{m("Kod84", "user-field-get shown", True)}'
        '</text:user-field-get></text:p>',
        '<text:p><text:conditional-text text:condition="ooow:0" '
        f'text:string-value-if-true="{m("Kod13t", "conditional if-true")}" '
        f'text:string-value-if-false="{m("Kod13", "conditional if-false")}" text:current-value="false">'
        f'{m("Kod85", "conditional shown", True)}</text:conditional-text></text:p>',
        f'<text:p>Index<text:alphabetical-index-mark text:string-value="{m("Kod14", "index mark")}"/> et '
        f'<text:toc-mark text:string-value="{m("Kod14t", "toc mark")}"/></text:p>',
        f'<text:p><text:bookmark text:name="{m("Kod15", "bookmark name")}"/>Signet '
        f'<text:reference-mark text:name="{m("Kod15r", "reference mark name")}"/></text:p>',
        f'<text:p><text:author-name text:fixed="true">{m("Kod23", "author-name field", True)}</text:author-name> '
        f'<text:sender-email text:fixed="true">{m("Kod86", "sender-email field", True)}</text:sender-email> '
        f'<text:file-name text:display="full" text:fixed="true">C:\\Users\\{m("Kod87", "file-name field", True)}'
        '\\doc.odt</text:file-name></text:p>',
        '<text:p><text:variable-set text:name="v" office:value-type="string" '
        f'office:string-value="{m("Kod24v", "variable-set value")}" text:display="none"/>Variable</text:p>',
        '<text:p>Figure <text:sequence text:name="Illustration" '
        f'text:formula="ooow:{m("Kod62f", "sequence formula")}+1" style:num-format="1">1</text:sequence></text:p>',
        '<text:p><draw:frame draw:name="Cadre" svg:width="4cm" svg:height="2cm" text:anchor-type="paragraph">'
        f'<draw:text-box><text:p>{m("Kod25", "text box", True)}</text:p></draw:text-box></draw:frame></text:p>',
        f'<text:p><draw:custom-shape draw:name="{m("Kod26n", "shape name")}" svg:width="2cm" svg:height="1cm" '
        f'text:anchor-type="paragraph"><svg:title>{m("Kod26t", "shape svg:title")}</svg:title><text:p>'
        f'{m("Kod26", "custom shape text", True)}</text:p><draw:enhanced-geometry draw:type="rectangle"/>'
        '</draw:custom-shape></text:p>',
        '<text:p>Biblio<text:bibliography-mark text:identifier="B1" text:bibliography-type="book" '
        f'text:author="{m("Kod27", "bibliography author")}" text:title="T">{m("Kod88", "bibliography shown", True)}'
        '</text:bibliography-mark></text:p>',
        f'<text:p><text:ruby><text:ruby-base>Base</text:ruby-base><text:ruby-text>{m("Kod28", "ruby text", True)}'
        '</text:ruby-text></text:ruby></text:p>',
        '<text:p><text:database-display text:table-name="clients" '
        f'text:database-name="{m("Kod31", "database-name")}" text:column-name="nom">'
        f'{m("Kod89", "database-display shown", True)}</text:database-display></text:p>',
        '<text:p><draw:frame draw:name="Objet" svg:width="4cm" svg:height="2cm" text:anchor-type="paragraph">'
        '<draw:object xlink:href="./Object 1" xlink:type="simple"/><draw:image '
        'xlink:href="./ObjectReplacements/Object 1"/></draw:frame></text:p>',
        f'<text:p><text:drop-down text:name="liste"><text:label text:value="{m("Kod33", "drop-down other item")}"/>'
        '<text:label text:value="Kod90" text:current-selected="true"/>'
        f'{m("Kod90", "drop-down shown", True)}</text:drop-down></text:p>',
        '<text:p><text:placeholder text:placeholder-type="text" '
        f'text:description="{m("Kod34", "placeholder description")}">{m("Kod91", "placeholder shown", True)}'
        '</text:placeholder></text:p>',
        f'<text:p xhtml:about="urn:x" xhtml:property="dc:title" xhtml:content="{m("Kod35", "RDFa content")}">'
        f'{m("Kod92", "RDFa paragraph", True)}</text:p>',
        f'<text:p><text:meta xml:id="m1" xhtml:content="{m("Kod36", "text:meta content")}">'
        f'{m("Kod93", "text:meta shown", True)}</text:meta></text:p>',
        f'<text:table-of-content text:name="{m("Kod63", "toc name")}"><text:table-of-content-source '
        f'text:outline-level="2"><text:index-title-template>{m("Kod39t", "toc title template")}'
        f'</text:index-title-template></text:table-of-content-source><text:index-body><text:index-title '
        f'text:name="{m("Kod63b", "toc title name")}"><text:p>Sommaire</text:p></text:index-title><text:p>'
        f'<text:a xlink:href="#__RefHeading__1">{m("Kod39", "toc entry", True)} 1</text:a></text:p></text:index-body>'
        '</text:table-of-content>',
        f'<text:p><text:execute-macro text:name="{m("Kod41", "execute-macro name")}">'
        f'{m("Kod94", "execute-macro shown", True)}</text:execute-macro></text:p>',
        f'<text:p><text:script script:language="JavaScript">{m("Kod42", "text:script source", True)}</text:script>'
        '</text:p>',
        '<text:section text:name="Lien"><text:section-source xlink:href="file:///C:/Users/'
        f'{m("Kod43", "linked section path")}/autre.odt" text:section-name="S"/><text:p>'
        f'{m("Kod95", "linked section cached text", True)}</text:p></text:section>',
        f'<text:p><loext:content-control loext:alias="{m("Kod44", "content control alias")}" '
        f'loext:tag="{m("Kod44g", "content control tag")}" loext:dropdown="true"><loext:list-item '
        f'loext:display-text="{m("Kod44l", "content control list item")}" loext:value="v1"/>'
        f'{m("Kod96", "content control shown", True)}</loext:content-control></text:p>',
        f'<text:p><text:user-defined text:name="{m("Kod69", "user-defined field name")}">'
        f'{m("Kod97", "user-defined field shown", True)}</text:user-defined></text:p>',
        f'<text:p text:style-name="Fond">{m("Kod70", "paragraph with background image", True)}</text:p>',
        '<text:list text:style-name="L1"><text:list-item><text:number>Kod71n.</text:number><text:p>'
        f'{m("Kod71", "list item", True)}</text:p></text:list-item></text:list>',
    ]
    S.mark("Kod71n", "cached list number")
    styles = styles_xml(
        styles=('<style:style style:name="Courrier_20_Lucien_20_Marchetti" style:display-name="Courrier Lucien '
                'Marchetti" style:family="paragraph"/><draw:fill-image draw:name="Motif" '
                f'xlink:href="Pictures/{m("Kod52b", "fill image path")}.png" xlink:type="simple"/>'
                '<style:style style:name="Fond" style:family="paragraph"><style:paragraph-properties>'
                f'<style:background-image xlink:href="Pictures/{m("Kod52", "background image path")}.png" '
                'xlink:type="simple"/></style:paragraph-properties></style:style>'
                '<text:list-style style:name="L1"><text:list-level-style-image text:level="1" '
                f'xlink:href="Pictures/{m("Kod53", "list image bullet path")}.png" xlink:type="simple">'
                '<style:list-level-properties/></text:list-level-style-image><text:list-level-style-number '
                f'text:level="2" style:num-prefix="{m("Kod47", "list number prefix")} " style:num-suffix=")" '
                'style:num-format="1"/></text:list-style>'
                '<text:notes-configuration text:note-class="footnote" style:num-format="1" text:start-value="0" '
                'text:footnotes-position="page" text:start-numbering-at="document">'
                f'<text:note-continuation-notice-forward>{m("Kod46", "note continuation notice")}'
                '</text:note-continuation-notice-forward></text:notes-configuration>'
                f'<number:date-style style:name="N1"><number:day/><number:text>{m("Kod48", "number style literal")}'
                '</number:text><number:month/></number:date-style>'
                '<text:linenumbering-configuration text:number-lines="false" text:offset="0.5cm" '
                f'style:num-format="1"><text:linenumbering-separator>{m("Kod45", "line numbering separator")}'
                '</text:linenumbering-separator></text:linenumbering-configuration>'),
        master=('<style:master-page style:name="Standard"><style:header><text:p>'
                f'{m("Kod54", "master header", True)} Dossier suivi par Lucien Marchetti</text:p></style:header>'
                f'<style:header-first><text:p>{m("Kod98", "first-page header", True)}</text:p></style:header-first>'
                f'<style:footer><text:p>{m("Kod55", "master footer", True)} Page <text:page-number '
                'text:select-page="current">1</text:page-number> / <text:page-count>1</text:page-count></text:p>'
                f'</style:footer><loext:header-first><text:p>{m("Kod56", "loext header-first")}</text:p>'
                '</loext:header-first></style:master-page>'),
        fonts=('<style:font-face style:name="Liberation Serif" svg:font-family="&apos;Liberation Serif&apos;">'
               '<svg:font-face-src><svg:font-face-uri xlink:href="Fonts/'
               f'{m("Kod51", "embedded font path")}.ttf" xlink:type="simple"><svg:font-face-format '
               'svg:string="truetype"/></svg:font-face-uri></svg:font-face-src></style:font-face>'))
    obj = (f'{HDR}<office:document-content {NS}><office:body><office:chart><chart:chart><text:p>'
           f'{m("Kod38", "embedded chart content")}</text:p></chart:chart></office:chart></office:body>'
           '</office:document-content>')
    extra = {
        **_package_extras("Kod", m),
        "Pictures/photo.png": b"\x89PNG fictive " + m("Kod11p", "picture bytes").encode(),
        "Pictures/Kod52.png": b"\x89PNG fictive", "Pictures/Kod53.png": b"\x89PNG fictive",
        "Pictures/Kod52b.png": b"\x89PNG fictive", "Fonts/Kod51.ttf": b"\x00\x01\x00\x00 fictive",
        "Object 1/content.xml": obj,
        "Object 1/meta.xml": (f'{HDR}<office:document-meta {NS}><office:meta><dc:creator>'
                              f'{m("Kod38m", "embedded object meta")}</dc:creator></office:meta>'
                              '</office:document-meta>'),
        "ObjectReplacements/Object 1": b"\x89PNG fictive " + m("Kod38r", "object replacement").encode(),
    }
    data = package(ODT_MIME, content_xml("".join(body), auto=auto, top=scripts), styles, extra=extra,
                   media={"Object 1/": OD + "chart"})
    return data, S


def letter_odt() -> bytes:
    """Courrier d'une mairie (fictif) : coordonnées, numéro de sécurité sociale, IBAN, tableau, note, en-tête et pied
    de page, nom coupé par la mise en forme, champ, commentaire, modification suivie / fictitious town-hall letter."""
    auto = ('<style:style style:name="T1" style:family="text"><style:text-properties fo:font-weight="bold"/>'
            '</style:style><style:style style:name="T2" style:family="text"><style:text-properties '
            'fo:font-style="italic" fo:color="#1f3a93"/></style:style><style:style style:name="P1" '
            'style:family="paragraph" style:parent-style-name="Standard"><style:paragraph-properties '
            'fo:text-align="end"/></style:style>')
    body = (
        '<text:tracked-changes><text:changed-region text:id="ct1"><text:deletion><office:change-info><dc:creator>'
        'Paul Rivière</dc:creator><dc:date>2026-03-10T09:00:00</dc:date></office:change-info><text:p>ancienne '
        'adresse 3 impasse des Lilas</text:p></text:deletion></text:changed-region></text:tracked-changes>'
        '<text:p text:style-name="P1">Valbonne-sur-Lys, le <text:date text:date-value="2026-03-12" text:fixed="true">'
        '12 mars 2026</text:date></text:p>'
        '<text:p>M. <text:span text:style-name="T1">Lu</text:span><text:span text:style-name="T2">cien Marchetti'
        '</text:span><text:line-break/>14 rue des Tilleuls<text:change text:change-id="ct1"/><text:line-break/>'
        '69998 Valbonne-sur-Lys</text:p>'
        '<text:h text:outline-level="1">Objet : votre demande d’aide sociale</text:h>'
        '<text:p>Monsieur,</text:p>'
        '<text:p>Votre dossier <text:span text:style-name="T1">porte sur une</text:span> demande d’allocation '
        'logement.</text:p>'
        '<text:p>Nous avons bien reçu votre dossier. Votre numéro de sécurité sociale 1 85 05 78 006 084 36 et votre '
        'courriel lucien.marchetti@exemple.fr figurent au dossier<text:note text:id="ftn1" '
        'text:note-class="footnote"><text:note-citation>1</text:note-citation><text:note-body><text:p>Article '
        'L. 262-2 du code de l’action sociale et des familles, dossier de Lucien Marchetti.</text:p>'
        '</text:note-body></text:note>.<office:annotation><dc:creator>Paul Rivière</dc:creator><dc:date>'
        '2026-03-11T10:00:00</dc:date><text:p>Vérifier l’IBAN de M. Marchetti</text:p></office:annotation></text:p>'
        '<table:table table:name="Foyer"><table:table-column table:number-columns-repeated="3"/>'
        '<table:table-header-rows><table:table-row><table:table-cell office:value-type="string"><text:p>Nom</text:p>'
        '</table:table-cell><table:table-cell office:value-type="string"><text:p>Date de naissance</text:p>'
        '</table:table-cell><table:table-cell office:value-type="string"><text:p>Téléphone</text:p>'
        '</table:table-cell></table:table-row></table:table-header-rows><table:table-row><table:table-cell '
        'office:value-type="string"><text:p>Lucien Marchetti</text:p></table:table-cell><table:table-cell '
        'office:value-type="date" office:date-value="1979-05-03"><text:p>03/05/1979</text:p></table:table-cell>'
        '<table:table-cell office:value-type="string"><text:p>06 12 34 56 78</text:p></table:table-cell>'
        '</table:table-row><table:table-row><table:table-cell office:value-type="string"><text:p>Camille Marchetti'
        '</text:p></table:table-cell><table:table-cell office:value-type="string"><text:p>21/11/2010</text:p>'
        '</table:table-cell><table:table-cell office:value-type="string"><text:p>—</text:p></table:table-cell>'
        '</table:table-row></table:table>'
        '<text:p>Pièces à fournir :</text:p>'
        '<text:list text:style-name="L1"><text:list-item><text:p>votre dernier avis d’imposition ;</text:p>'
        '</text:list-item><text:list-item><text:p>un relevé d’identité bancaire (IBAN FR76 3000 6000 0112 3456 7890 '
        '189).</text:p></text:list-item></text:list>'
        '<text:p>Pour toute question, écrivez à <text:a xlink:type="simple" '
        'xlink:href="mailto:helene.garnier@valbonne.example.fr">Mme Hélène Garnier</text:a> ou appelez le '
        '04 65 71 33 90.<draw:frame draw:name="Signature Hélène Garnier" svg:width="3cm" svg:height="1cm" '
        'text:anchor-type="as-char"><draw:image xlink:href="Pictures/signature.png" xlink:type="simple"/>'
        '<svg:desc>Signature de Hélène Garnier</svg:desc></draw:frame></text:p>'
        '<text:p>Veuillez agréer, Monsieur, nos salutations distinguées.</text:p>'
        '<text:p text:style-name="P1">Hélène Garnier</text:p>'
        '<text:p text:style-name="P1">Pour le maire, <text:author-name text:fixed="true">Hélène Garnier'
        '</text:author-name></text:p>'
        '<text:p text:style-name="P1">Hélène Garnier</text:p>')
    styles = styles_xml(
        styles=('<style:style style:name="Standard" style:family="paragraph" style:class="text"/>'
                '<text:list-style style:name="L1"><text:list-level-style-bullet text:level="1" text:bullet-char="•">'
                '<style:list-level-properties/></text:list-level-style-bullet></text:list-style>'),
        master=('<style:master-page style:name="Standard"><style:header><text:p>Mairie de Valbonne-sur-Lys — '
                'Direction des solidarités</text:p><text:p>Affaire suivie par Mme Hélène Garnier — 04 65 71 33 90'
                '</text:p></style:header><style:footer><text:p>Hôtel de ville, 2 place de la République, 69999 '
                'Valbonne-sur-Lys — page <text:page-number text:select-page="current">1</text:page-number> sur '
                '<text:page-count>1</text:page-count></text:p></style:footer></style:master-page>'))
    extra = {"meta.xml": (f'{HDR}<office:document-meta {NS}><office:meta><dc:creator>Paul Rivière</dc:creator>'
                          '<meta:initial-creator>Hélène Garnier</meta:initial-creator></office:meta>'
                          '</office:document-meta>'),
             "Pictures/signature.png": b"\x89PNG fictive"}
    return package(ODT_MIME, content_xml(body, auto=auto), styles, extra=extra)


def big_odt(paragraphs: int) -> bytes:
    """Rapport long (perf) : un nom et un téléphone tous les dix paragraphes / long report for timing."""
    parts = []
    for i in range(paragraphs):
        if i % 10 == 0:
            parts.append(f'<text:p>Entretien {i} avec Mme Odile Ferrand-{i % 7}, joignable au 06 1{i % 10} 22 33 44.'
                         '</text:p>')
        else:
            parts.append(f'<text:p>Paragraphe {i} sans donnée personnelle, avec du <text:span '
                         'text:style-name="T1">texte</text:span> mis en forme.</text:p>')
    auto = ('<style:style style:name="T1" style:family="text"><style:text-properties fo:font-weight="bold"/>'
            '</style:style>')
    return package(ODT_MIME, content_xml("".join(parts), auto=auto), styles_xml())


# --- ODP ------------------------------------------------------------------------------------------------------------

def _frame(cls: str, text: str, name: str = "F", y: str = "1cm") -> str:
    return (f'<draw:frame presentation:class="{cls}" draw:name="{name}" svg:width="10cm" svg:height="2cm" svg:x="1cm" '
            f'svg:y="{y}"><draw:text-box><text:p>{text}</text:p></draw:text-box></draw:frame>')


def kitchen_odp() -> tuple[bytes, Surfaces]:
    S = Surfaces()

    def m(key: str, where: str, read: bool = False) -> str:
        return S.mark(key, where, read)

    auto = ('<style:style style:name="dpHidden" style:family="drawing-page"><style:drawing-page-properties '
            'presentation:visibility="hidden"/></style:style><style:style style:name="dp1" '
            'style:family="drawing-page"><style:drawing-page-properties presentation:transition-type="automatic">'
            f'<presentation:sound xlink:href="file:///C:/Users/{m("Kop15", "transition sound path")}.wav" '
            'xlink:type="simple"/></style:drawing-page-properties></style:style>')
    p1 = (f'<draw:page draw:name="{m("Kop05", "page name")}" draw:style-name="dp1" draw:master-page-name="Default" '
          'presentation:use-footer-name="ftr1" presentation:use-header-name="hdr1">'
          + _frame("title", m("Kop01", "title frame", True))
          + _frame("outline", m("Kop02", "outline frame", True) + " pour Lucien Marchetti, 06 12 34 56 78",
                   m("Kop02n", "frame name"), "3cm")
          + f'<draw:custom-shape draw:name="{m("Kop08n", "shape name")}" svg:width="2cm" svg:height="1cm" svg:x="1cm" '
            f'svg:y="5cm"><svg:title>{m("Kop27", "shape svg:title")}</svg:title><text:p>'
            f'{m("Kop08", "custom shape text", True)}</text:p><draw:enhanced-geometry draw:type="rectangle"/>'
            '<office:event-listeners><presentation:event-listener script:event-name="dom:click" '
            f'presentation:action="show" xlink:href="https://exemple.fr/{m("Kop14", "click action target")}"/>'
            '</office:event-listeners></draw:custom-shape>'
          + '<draw:frame draw:name="T" svg:width="5cm" svg:height="2cm" svg:x="1cm" svg:y="7cm"><table:table>'
            f'<table:table-column/><table:table-row><table:table-cell><text:p>{m("Kop09", "table cell", True)}'
            '</text:p></table:table-cell></table:table-row></table:table></draw:frame>'
          + '<draw:frame draw:name="I" svg:width="2cm" svg:height="1cm" svg:x="8cm" svg:y="7cm"><draw:image '
            f'xlink:href="Pictures/p.png"/><svg:title>{m("Kop10t", "image svg:title", True)}</svg:title><svg:desc>'
            f'{m("Kop10", "image svg:desc", True)}</svg:desc></draw:frame>'
          + '<draw:frame draw:name="C" svg:width="6cm" svg:height="4cm" svg:x="12cm" svg:y="7cm" '
            'presentation:class="chart"><draw:object xlink:href="./Object 1" xlink:type="simple"/></draw:frame>'
          + f'<office:annotation svg:x="1cm" svg:y="1cm"><dc:creator>{m("Kop06b", "annotation creator")}</dc:creator>'
            f'<text:p>{m("Kop06", "annotation text")}</text:p></office:annotation>'
          + '<draw:g><draw:custom-shape draw:name="G" svg:width="2cm" svg:height="1cm" svg:x="12cm" svg:y="5cm">'
            f'<text:p>{m("Kop13", "grouped shape text", True)}</text:p></draw:custom-shape></draw:g>'
          + '<draw:frame draw:name="L" svg:width="6cm" svg:height="1cm" svg:x="1cm" svg:y="10cm"><draw:text-box>'
            f'<text:p>Voir <text:a xlink:href="https://exemple.fr/{m("Kop23h", "link target")}">'
            f'{m("Kop23", "link text", True)}</text:a></text:p></draw:text-box></draw:frame>'
          + '<office:forms><form:form form:name="F"><form:text form:name="n" '
            f'form:current-value="{m("Kop25", "form value")}"/></form:form></office:forms>'
          + '<anim:par presentation:node-type="timing-root"><anim:seq><anim:par><anim:audio '
            f'xlink:href="file:///C:/Users/{m("Kop16", "animation audio path")}.wav"/></anim:par></anim:seq>'
            '</anim:par>'
          + '<presentation:notes><draw:page-thumbnail draw:page-number="1"/>'
          + _frame("notes", m("Kop03", "speaker notes", True) + " : appeler Mme Hélène Garnier")
          + '</presentation:notes>'
          + '</draw:page>')
    p2 = (f'<draw:page draw:name="P2" draw:style-name="dpHidden" draw:master-page-name="Default">'
          f'{_frame("title", m("Kop04", "hidden page title"))}</draw:page>')
    decls = (f'<presentation:header-decl presentation:name="hdr1">{m("Kop70", "header-decl", True)}'
             '</presentation:header-decl><presentation:footer-decl presentation:name="ftr1">'
             f'{m("Kop07", "footer-decl", True)} CCAS de Valbonne-sur-Lys</presentation:footer-decl>'
             '<presentation:date-time-decl presentation:name="dtd1" presentation:source="fixed">'
             f'{m("Kop07d", "fixed date-time decl")}</presentation:date-time-decl>')
    shows = (f'<presentation:settings><presentation:show presentation:name="{m("Kop11", "custom show name")}" '
             'presentation:pages="P2"/></presentation:settings>')
    styles = styles_xml(
        master=('<draw:layer-set><draw:layer draw:name="layout"/><draw:layer draw:name="background"><svg:title>'
                f'{m("Kop24", "layer svg:title")}</svg:title></draw:layer></draw:layer-set>'
                '<style:master-page style:name="Default" style:page-layout-name="PM1">'
                + _frame("title", m("Kop12t", "master title placeholder"))
                + '<draw:frame draw:name="M" svg:width="5cm" svg:height="1cm" svg:x="1cm" svg:y="18cm">'
                  f'<draw:text-box><text:p>{m("Kop12", "master free text")} Document interne de Hélène Garnier '
                  '</text:p></draw:text-box></draw:frame>'
                + '<draw:frame presentation:class="page-number" draw:name="N" svg:width="2cm" svg:height="1cm" '
                  'svg:x="20cm" svg:y="18cm"><draw:text-box><text:p><text:page-number>&lt;number&gt;</text:page-number>'
                  '</text:p></draw:text-box></draw:frame>'
                + '<draw:frame presentation:class="date-time" draw:name="D" svg:width="2cm" svg:height="1cm" '
                  'svg:x="22cm" svg:y="18cm"><draw:text-box><text:p><presentation:date-time/></text:p>'
                  '</draw:text-box></draw:frame>'
                + '<draw:frame draw:name="Logo" svg:width="2cm" svg:height="2cm" svg:x="24cm" svg:y="1cm"><draw:image '
                  'xlink:href="Pictures/logo.png"/></draw:frame>'
                + '<presentation:notes>'
                + _frame("notes", m("Kop21", "notes master text")) + '</presentation:notes></style:master-page>'
                + '<style:handout-master style:page-layout-name="PM2"><draw:frame draw:name="H" svg:width="5cm" '
                  'svg:height="1cm" svg:x="1cm" svg:y="1cm"><draw:text-box><text:p>'
                  f'{m("Kop28", "handout master text")}</text:p></draw:text-box></draw:frame></style:handout-master>'))
    obj = (f'{HDR}<office:document-content {NS}><office:body><office:chart><chart:chart><text:p>'
           f'{m("Kop17", "embedded chart content")}</text:p></chart:chart></office:chart></office:body>'
           '</office:document-content>')
    extra = {**_package_extras("Kop", m),
             "Pictures/p.png": b"\x89PNG fictive " + m("Kop10p", "picture bytes").encode(),
             "Pictures/logo.png": b"\x89PNG fictive", "Object 1/content.xml": obj}
    content = content_xml(decls + p1 + p2 + shows, kind="presentation", auto=auto)
    return package(ODP_MIME, content, styles, extra=extra, media={"Object 1/": OD + "chart"}), S


def deck_odp() -> bytes:
    """Présentation d'un conseil d'administration (fictive) / fictitious board meeting deck."""
    auto = ('<style:style style:name="dpHidden" style:family="drawing-page"><style:drawing-page-properties '
            'presentation:visibility="hidden"/></style:style>')
    pages = (
        '<presentation:footer-decl presentation:name="ftr1">CCAS de Valbonne-sur-Lys — réunion du 12 mars 2026'
        '</presentation:footer-decl>'
        '<draw:page draw:name="Accueil" draw:master-page-name="Default" presentation:use-footer-name="ftr1">'
        + _frame("title", "Conseil d’administration du CCAS")
        + _frame("subtitle", "Présenté par Mme Hélène Garnier", "S", "4cm")
        + '<presentation:notes>' + _frame("notes", "Accueillir M. Lucien Marchetti, nouveau membre.")
        + '</presentation:notes></draw:page>'
        '<draw:page draw:name="Dossiers" draw:master-page-name="Default" presentation:use-footer-name="ftr1">'
        + _frame("title", "Dossiers examinés")
        + '<draw:frame presentation:class="outline" draw:name="O" svg:width="20cm" svg:height="8cm" svg:x="1cm" '
          'svg:y="3cm"><draw:text-box><text:list><text:list-item><text:p>Aide au logement de M. Lucien Marchetti'
          '</text:p></text:list-item><text:list-item><text:p>Contact : lucien.marchetti@exemple.fr, 06 12 34 56 78'
          '</text:p></text:list-item></text:list></draw:text-box></draw:frame>'
        + '<draw:frame draw:name="Tab" svg:width="12cm" svg:height="3cm" svg:x="1cm" svg:y="12cm"><table:table>'
          '<table:table-column table:number-columns-repeated="2"/><table:table-row><table:table-cell><text:p>Nom'
          '</text:p></table:table-cell><table:table-cell><text:p>Montant</text:p></table:table-cell></table:table-row>'
          '<table:table-row><table:table-cell><text:p>Camille Marchetti</text:p></table:table-cell>'
          '<table:table-cell><text:p>450 €</text:p></table:table-cell></table:table-row></table:table></draw:frame>'
        + '<draw:frame draw:name="Photo" svg:width="3cm" svg:height="3cm" svg:x="15cm" svg:y="12cm"><draw:image '
          'xlink:href="Pictures/photo.png"/><svg:desc>Photo de Lucien Marchetti</svg:desc></draw:frame>'
        + '<presentation:notes>' + _frame("notes", "Rappeler Mme Garnier au 04 65 71 33 90.")
        + '</presentation:notes></draw:page>'
        '<draw:page draw:name="Caché" draw:style-name="dpHidden" draw:master-page-name="Default">'
        + _frame("title", "Notes internes sur Paul Rivière") + '</draw:page>')
    styles = styles_xml(master=(
        '<style:master-page style:name="Default"><draw:frame draw:name="M" svg:width="8cm" svg:height="1cm" '
        'svg:x="1cm" svg:y="18cm"><draw:text-box><text:p>Document interne — Hélène Garnier</text:p></draw:text-box>'
        '</draw:frame><draw:frame presentation:class="page-number" draw:name="N" svg:width="2cm" svg:height="1cm" '
        'svg:x="20cm" svg:y="18cm"><draw:text-box><text:p><text:page-number>&lt;number&gt;</text:page-number>'
        '</text:p></draw:text-box></draw:frame><draw:frame presentation:class="footer" draw:name="Fo" '
        'svg:width="8cm" svg:height="1cm" svg:x="10cm" svg:y="18cm"><draw:text-box><text:p><presentation:footer/>'
        '</text:p></draw:text-box></draw:frame></style:master-page>'))
    return package(ODP_MIME, content_xml(pages, kind="presentation", auto=auto), styles,
                   extra={"Pictures/photo.png": b"\x89PNG fictive",
                          "meta.xml": f'{HDR}<office:document-meta {NS}><office:meta><dc:creator>Hélène Garnier'
                                      '</dc:creator></office:meta></office:document-meta>'})


# --- Listes de ce qui est gardé : surfaces des constats de vérification / keep-lists: verifier finding surfaces ------

# Paragraphes lus (le moteur masque le nom, le courriel et le téléphone) / read paragraphs (engine masks them).
KEEP_BODY = ('<text:h text:outline-level="1">Suivi du dossier</text:h>'
             '<text:p>Entretien avec M. Lucien Marchetti, lucien.marchetti@exemple.fr, 06 12 34 56 78.</text:p>'
             '<text:p>Le dossier reste ouvert jusqu’à la prochaine commission.</text:p>')


def _numbered(prefix: str, attr: str, level: int = 1, extra: str = "") -> str:
    return (f'<text:list-level-style-number text:level="{level}" style:num-prefix="{prefix} " style:num-suffix="." '
            f'style:num-format="1" {attr}="{prefix} %1%."{extra}><style:list-level-properties '
            'text:list-level-position-and-space-mode="label-alignment"/></text:list-level-style-number>')


def numbering_odt(mimetype: str = ODT_MIME) -> bytes:
    """Préfixes et formats de numérotation (loext:num-list-format, style:num-list-format) qui portent un nom masqué et
    des marqueurs jamais lus (« Kon50 »…), en liste et en numérotation des titres / numbering prefixes and formats
    holding a masked name and unread markers, in lists and in heading outline numbering."""
    auto = ('<text:list-style style:name="L9">' + _numbered("Dossier Lucien Marchetti", "loext:num-list-format")
            + _numbered("Pièce Kon50", "style:num-list-format", 2, ' text:display-levels="2"')
            + '<text:list-level-style-number text:level="3" style:num-format="1" '
              'loext:num-list-format="Article %1%.%2%.%3%"/></text:list-style>')
    body = (KEEP_BODY + '<text:list text:style-name="L9"><text:list-item><text:p>Premier point du dossier.</text:p>'
            '</text:list-item><text:list-item><text:p>Second point du dossier.</text:p></text:list-item></text:list>')
    styles = ('<text:outline-style style:name="Outline"><text:outline-level-style text:level="1" '
              'style:num-prefix="Chapitre Kon52 " style:num-format="1" loext:num-list-format="Chapitre Kon52 %1%"/>'
              '<text:outline-level-style text:level="2" style:num-format="1" text:display-levels="2" '
              'loext:num-list-format="Lucien Marchetti %1%.%2%"/></text:outline-style>')
    return package(mimetype, content_xml(body, auto=auto), styles_xml(styles=styles))


def numbering_odp(mimetype: str = ODP_MIME) -> bytes:
    """Même chose en présentation (liste d'une zone de texte) / the same in a presentation (text box list)."""
    auto = ('<text:list-style style:name="L9">' + _numbered("Dossier Lucien Marchetti", "loext:num-list-format")
            + '</text:list-style>')
    page = ('<draw:page draw:name="p1" draw:master-page-name="Default">'
            + _frame("title", "Suivi de M. Lucien Marchetti")
            + '<draw:frame presentation:class="outline" draw:name="O" svg:width="20cm" svg:height="8cm" svg:x="1cm" '
              'svg:y="3cm"><draw:text-box><text:list text:style-name="L9"><text:list-item><text:p>Contact : '
              'lucien.marchetti@exemple.fr, 06 12 34 56 78</text:p></text:list-item></text:list></draw:text-box>'
              '</draw:frame></draw:page>')
    return package(mimetype, content_xml(page, kind="presentation", auto=auto),
                   styles_xml(master='<style:master-page style:name="Default"/>'))


FOREIGN_NS = ' xmlns:zz="urn:fictif:zz:Kon61"'


def foreign_odt() -> bytes:
    """Attributs, éléments et espaces de noms étrangers ou hors liste : un courriel masqué et des marqueurs jamais
    lus (« Kon53 »…) ; un bloc étranger porte un paragraphe que le convertisseur lit / foreign or unlisted
    attributes, elements and namespaces; a foreign block holds a paragraph the converter reads."""
    auto = ('<style:style style:name="P7" style:family="paragraph" zz:note="Kon58"><style:text-properties '
            'fo:font-weight="bold" officeooo:rsid="00ab12" loext:opacity="80%" loext:char-color-theme-index="3"/>'
            '</style:style><style:style style:name="T1" style:family="text"><style:text-properties '
            'fo:font-style="italic"/></style:style>')
    body = (KEEP_BODY
            + '<text:p text:style-name="P7" zz:contact="lucien.marchetti@exemple.fr" xml:id="Kon67" '
              'xhtml:about="urn:Kon68" xhtml:property="dc:creator" xhtml:content="Kon69">Paragraphe <text:span '
              'text:style-name="T1" zz:tag="Kon56">marqué</text:span> du dossier.</text:p>'
            + '<zz:info zz:owner="Kon53">Kon54<text:p>Paragraphe joint au dossier.</text:p>Kon55</zz:info>'
            + '<text:p>Avant <draw:custom-shape svg:width="2cm" svg:height="1cm" text:anchor-type="as-char"><zz:geo>'
              'Kon57</zz:geo><draw:enhanced-geometry draw:type="rectangle"/></draw:custom-shape>après.</text:p>')
    styles = ('<style:style style:name="Standard" style:family="paragraph" style:class="text"/>'
              '<zz:cfg zz:user="Kon59">Kon60</zz:cfg>')
    return package(ODT_MIME, content_xml(body, auto=auto, root_attr=FOREIGN_NS + ' zz:origin="Kon62"'),
                   styles_xml(styles=styles, root_attr=FOREIGN_NS))


def references_odt() -> bytes:
    """Renvois et attributs de dessin des constats : copie de cadre, cadre chaîné, plage d'impression, liste
    continuée, équations d'une forme, données de forme, ligne de signature sans image, tabulation de remplissage,
    condition de style / references and drawing attributes from the findings."""
    styles = ('<style:style style:name="Standard" style:family="paragraph" style:class="text"/>'
              '<style:style style:name="Tab" style:family="paragraph"><style:paragraph-properties><style:tab-stops>'
              '<style:tab-stop style:position="5cm" style:leader-text="Kon70."/></style:tab-stops>'
              '</style:paragraph-properties><style:map style:condition="outline-level()=1" '
              'style:apply-style-name="Standard"/><style:map style:condition="Kon71 Lucien Marchetti" '
              'style:apply-style-name="Standard"/></style:style>'
              '<text:list-style style:name="L1"><text:list-level-style-bullet text:level="1" text:bullet-char="•">'
              '<style:list-level-properties/></text:list-level-style-bullet></text:list-style>')
    body = (KEEP_BODY
            + '<text:p><draw:frame draw:name="Photo Lucien Marchetti" svg:width="4cm" svg:height="1cm" '
              'text:anchor-type="paragraph"><draw:text-box draw:chain-next-name="Suite Kon72"><text:p>Encadré du '
              'dossier.</text:p></draw:text-box></draw:frame><draw:frame draw:name="Suite Kon72" svg:width="4cm" '
              'svg:height="1cm" text:anchor-type="paragraph"><draw:text-box/></draw:frame><draw:frame '
              'draw:copy-of="Photo Lucien Marchetti" svg:width="4cm" svg:height="1cm" text:anchor-type="paragraph">'
              '<draw:text-box><text:p>Encadré copié.</text:p></draw:text-box></draw:frame><draw:frame '
              'draw:copy-of="Absent Kon73" svg:width="4cm" svg:height="1cm" text:anchor-type="paragraph">'
              '<draw:text-box><text:p>Encadré seul.</text:p></draw:text-box></draw:frame>Suite.</text:p>'
            + '<table:table table:name="Lucien Marchetti" table:print-ranges="&apos;Kon74&apos;.A1:B2 '
              '&apos;Lucien Marchetti&apos;.A1:B2"><table:table-column/><table:table-row><table:table-cell>'
              '<text:p>Ligne du tableau.</text:p></table:table-cell></table:table-row></table:table>'
            + '<text:list xml:id="list5555" text:style-name="L1"><text:list-item><text:p>Premier point.</text:p>'
              '</text:list-item></text:list><text:p>Entre les listes.</text:p><text:list xml:id="list6666" '
              'text:continue-list="list5555" text:style-name="L1"><text:list-item><text:p>Point suivant.</text:p>'
              '</text:list-item></text:list><text:list text:continue-list="Kon75" text:style-name="L1">'
              '<text:list-item><text:p>Point isolé.</text:p></text:list-item></text:list>'
            + '<text:p><draw:custom-shape draw:name="Flèche Kon76" svg:width="3cm" svg:height="1cm" '
              'text:anchor-type="paragraph" draw:engine="Kon77" draw:data="lucien.marchetti@exemple.fr"><text:p>'
              'Flèche du dossier.</text:p><draw:enhanced-geometry svg:viewBox="0 0 21600 21600" '
              'draw:type="right-arrow" draw:modifiers="16200 5400" draw:enhanced-path="M 0 ?f0 L ?f1 ?f0 ?f1 0 21600 '
              '10800 ?f1 21600 ?f1 ?f2 0 ?f2 Z N"><draw:equation draw:name="f0" draw:formula="$1 "/><draw:equation '
              'draw:name="f1" draw:formula="$0 "/><draw:equation draw:name="f2" draw:formula="21600-$1 "/>'
              '<draw:handle draw:handle-position="$0 $1"/></draw:enhanced-geometry></draw:custom-shape>Suite.</text:p>'
            + '<text:p><draw:frame draw:name="Signature" svg:width="4cm" svg:height="2cm" text:anchor-type="as-char">'
              '<loext:signatureline loext:id="{0}" loext:suggested-signer-name="Lucien Marchetti" '
              'loext:suggested-signer-email="lucien.marchetti@exemple.fr" loext:signing-instructions="Kon78"/>'
              '</draw:frame> signature.</text:p>'
            + '<text:p text:style-name="Tab">Avec tabulation<text:tab/>fin.</text:p>')
    return package(ODT_MIME, content_xml(body), styles_xml(styles=styles))


def table_frame_odp() -> bytes:
    """Tableau de présentation comme PowerPoint et LibreOffice l'écrivent : un draw:frame qui porte le table:table,
    une image de remplacement et un texte de remplacement / presentation table as PowerPoint and LibreOffice write
    it: a frame holding the table, a replacement image and alt text."""
    page = ('<draw:page draw:name="p1" draw:master-page-name="Default">'
            + _frame("title", "Contacts du dossier").replace('draw:name="F"', 'draw:name="F" draw:layer="Kon85"')
            + '<draw:frame draw:name="Tableau Kon80" draw:layer="Calque de Lucien Marchetti" svg:width="12cm" '
              'svg:height="3cm" svg:x="1cm" svg:y="5cm">'
              '<table:table table:template-name="Kon81"><table:table-column table:number-columns-repeated="2"/>'
              '<table:table-row><table:table-cell><text:p>Nom</text:p></table:table-cell><table:table-cell><text:p>'
              'Téléphone</text:p></table:table-cell></table:table-row><table:table-row><table:table-cell><text:p>'
              'Lucien Marchetti</text:p></table:table-cell><table:table-cell><text:p>06 12 34 56 78</text:p>'
              '</table:table-cell></table:table-row></table:table><draw:image xlink:href="media/image1.png" '
              'xlink:type="simple" xlink:show="embed" xlink:actuate="onLoad"/><svg:title>Kon82</svg:title>'
              '<svg:desc>Kon83</svg:desc></draw:frame></draw:page>')
    layers = ('<draw:layer-set><draw:layer draw:name="layout"/><draw:layer draw:name="Calque de Lucien Marchetti">'
              '<svg:title>Kon84</svg:title></draw:layer></draw:layer-set>')
    return package(ODP_MIME, content_xml(page, kind="presentation"),
                   styles_xml(master=layers + '<style:master-page style:name="Default"/>'),
                   extra={"media/image1.png": b"\x89PNG fictive"})


def pagenum_odt(footer: str = '<text:page-number text:select-page="current">1</text:page-number>') -> bytes:
    """Pied de page fait d'un seul numéro de page (Insertion > Numéro de page) et passages qui contiennent « 1 »
    (« article 1 ») : l'union d'un passage masqué peut atteindre ce pied de page / a footer made of a page number
    only and passages holding "1": a masked passage's union may reach that footer."""
    body = ('<text:h text:outline-level="1">Compte rendu</text:h>'
            '<text:p>Réunion avec M. Lucien Marchetti, article 1 du règlement.</text:p>'
            '<text:h text:outline-level="2">Santé</text:h>'
            '<text:p>Il est suivi pour un diabète depuis 2019, voir article 1.</text:p>'
            '<text:h text:outline-level="2">Engagements</text:h>'
            '<text:p>Il est adhérent du syndicat Solidaires, article 1 du règlement intérieur.</text:p>')
    master = f'<style:master-page style:name="Standard"><style:footer><text:p>{footer}</text:p></style:footer>' \
             '</style:master-page>'
    return package(ODT_MIME, content_xml(body), styles_xml(master=master))


def encoded_style_odt() -> bytes:
    """Nom de style encodé ODF (« Lettre_20_Lucien_20_Marchetti »), sans nom affiché / ODF-encoded style name."""
    styles = '<style:style style:name="Lettre_20_Lucien_20_Marchetti" style:family="paragraph"/>'
    body = KEEP_BODY + '<text:p text:style-name="Lettre_20_Lucien_20_Marchetti">Paragraphe stylé.</text:p>'
    return package(ODT_MIME, content_xml(body), styles_xml(styles=styles))


# --- Modèles et paquets hostiles / templates and hostile packages ------------------------------------------------

def template_ott() -> bytes:
    body = '<text:p>Modèle de courrier pour Mme Hélène Garnier, 04 65 71 33 90.</text:p>'
    return package(ODT_MIME + "-template", content_xml(body), styles_xml())


def template_otp() -> bytes:
    pages = ('<draw:page draw:name="p1" draw:master-page-name="Default">'
             + _frame("title", "Modèle de présentation de M. Lucien Marchetti") + '</draw:page>')
    return package(ODP_MIME + "-template", content_xml(pages, kind="presentation"), styles_xml(
        master='<style:master-page style:name="Default"/>'))


def simple_odt(body: str = '<text:p>Courrier pour Mme Hélène Garnier.</text:p>', *, mimetype: str = ODT_MIME,
               content: str | None = None, extra: dict[str, bytes | str] | None = None,
               manifest: str | None = None, stored: bool = True) -> bytes:
    return package(mimetype, content if content is not None else content_xml(body), styles_xml(), extra=extra,
                   manifest=manifest, stored=stored)


def xxe_odt() -> bytes:
    content = ('<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x SYSTEM "file:///C:/Windows/win.ini">]>'
               f'<office:document-content {NS}><office:body><office:text><text:p>&x;</text:p></office:text>'
               '</office:body></office:document-content>')
    return simple_odt(content=content)


def bomb_odt() -> bytes:
    content = ('<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">]>'
               f'<office:document-content {NS}><office:body><office:text><text:p>&b;</text:p></office:text>'
               '</office:body></office:document-content>')
    return simple_odt(content=content)


def deep_odt(depth: int = 300) -> bytes:
    nested = "<text:span>" * depth + "Garnier" + "</text:span>" * depth
    return simple_odt(f"<text:p>{nested}</text:p>")


def encrypted_odt() -> bytes:
    manifest = (f'{HDR}<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" '
                'manifest:version="1.3"><manifest:file-entry manifest:full-path="/" manifest:media-type='
                f'"{ODT_MIME}"/><manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml">'
                '<manifest:encryption-data manifest:checksum-type="SHA1/1K" manifest:checksum="AAAA">'
                '<manifest:algorithm manifest:algorithm-name="Blowfish CFB" manifest:initialisation-vector="AAAA"/>'
                '</manifest:encryption-data></manifest:file-entry></manifest:manifest>')
    return simple_odt(manifest=manifest)


def presentation_as_odt() -> bytes:
    pages = '<draw:page draw:name="p1" draw:master-page-name="Default">' + _frame("title", "Garnier") + '</draw:page>'
    return package(ODT_MIME, content_xml(pages, kind="presentation"), styles_xml())


def spreadsheet_as_odt() -> bytes:
    body = '<table:table table:name="T"><table:table-row><table:table-cell/></table:table-row></table:table>'
    return package(OD + "spreadsheet", content_xml(body, kind="spreadsheet"), styles_xml())


def docx_bytes() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/'
                   'package/2006/content-types"><Override PartName="/word/document.xml" ContentType="application/'
                   'vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/'
                   '2006/main"><w:body><w:p><w:r><w:t>Garnier</w:t></w:r></w:p></w:body></w:document>')
    return buf.getvalue()


CFB = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 504
