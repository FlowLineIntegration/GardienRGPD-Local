"""La maquette de l'interface (frontend/mock/plugin.ts) recopie des textes du serveur : ils sont comparés ici
caractère par caractère (U+202F compris), pour qu'une capture d'écran ne montre jamais un texte périmé.
The UI mock copies some server texts; they are compared here character by character (U+202F included), so that a
screenshot never shows an outdated text.

Textes suivis / texts followed: config.NO_ACL_WARNING (C11, avertissement du support FAT ou exFAT) et
engine.TABULAR_WARNING (C15, remarque de lecture d'un tableur). Formes suivies / shapes followed: les clés de
DocumentDetail (C20, `tabular` compris) dans frontend/src/api/types.ts, et le tableur de la maquette.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from gardien import config, engine

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "frontend" / "mock" / "plugin.ts"
TYPES = ROOT / "frontend" / "src" / "api" / "types.ts"
MOCK_AND_UI = (ROOT / "frontend" / "mock", ROOT / "frontend" / "src")
NNBSP = chr(0x202F)  # espace fine insécable / narrow no-break space
BACKSLASH = chr(0x5C)
_SIMPLE_ESCAPES = {"n": "\n", "t": "\t", BACKSLASH: BACKSLASH, '"': '"', "'": "'", "`": "`"}


def _ts_literal(src: str, i: int) -> tuple[str, int]:
    """Littéral TypeScript commençant en `i` ("…", '…' ou `…`), échappements décodés ; dans un modèle, seul
    ${NNBSP} est permis (U+202F). Rend le texte et la position qui suit. / TypeScript literal at `i`, escapes decoded;
    in a template only ${NNBSP} is allowed. Returns the text and the next position."""
    quote = src[i]
    out: list[str] = []
    j = i + 1
    while j < len(src):
        c = src[j]
        if c == BACKSLASH:
            nxt = src[j + 1]
            if nxt == "u" and src[j + 2] == "{":
                end = src.index("}", j)
                out.append(chr(int(src[j + 3:end], 16)))
                j = end + 1
            elif nxt == "u":
                out.append(chr(int(src[j + 2:j + 6], 16)))
                j += 6
            else:
                assert nxt in _SIMPLE_ESCAPES, f"échappement inattendu / unexpected escape: {src[j:j + 2]!r}"
                out.append(_SIMPLE_ESCAPES[nxt])
                j += 2
            continue
        if c == quote:
            return "".join(out), j + 1
        if quote == "`" and src.startswith("${", j):
            end = src.index("}", j)
            assert src[j + 2:end] == "NNBSP", f"seul ${{NNBSP}} est lu / only ${{NNBSP}} is read: {src[j:end + 1]!r}"
            out.append(NNBSP)
            j = end + 1
            continue
        assert c != "\n" or quote == "`", f"littéral non fermé / unclosed literal at {i}"
        out.append(c)
        j += 1
    raise AssertionError(f"littéral non fermé / unclosed literal at {i}")


def _ts_concat(src: str, i: int) -> str:
    """Littéraux joints par « + » à partir de `i`, jusqu'au premier autre signe (« , » « ; » « } »).
    Literals joined by "+" from `i`, up to the first other sign."""
    parts: list[str] = []
    want_literal = True
    while True:
        while src[i].isspace():
            i += 1
        if want_literal:
            assert src[i] in "\"'`", f"littéral attendu / literal expected: {src[i:i + 40]!r}"
            text, i = _ts_literal(src, i)
            parts.append(text)
            want_literal = False
        elif src[i] == "+":
            i += 1
            want_literal = True
        else:
            return "".join(parts)


def _plugin() -> str:
    return PLUGIN.read_text(encoding="utf-8")


def _const_start(src: str, name: str) -> int:
    m = re.search(rf"^const {name} =", src, re.M)
    assert m, f"const {name} introuvable dans / not found in {PLUGIN}"
    return m.end()


def _mock_object(src: str, name: str) -> dict[str, str]:
    """Objet `const NAME = { clé: littéraux… }` de plugin.ts / object of string literals."""
    start = _const_start(src, name)
    end = src.index("\n};", start)
    block = src[start:end]
    out: dict[str, str] = {}
    for m in re.finditer(r"^\s{2}(\w+):", block, re.M):
        out[m.group(1)] = _ts_concat(block, m.end())
    return out


def test_mock_writes_nnbsp_by_its_code() -> None:
    """${NNBSP} n'est lu comme U+202F que si plugin.ts le définit ainsi / ${NNBSP} means U+202F only if so defined."""
    assert re.search(r"^const NNBSP = String\.fromCodePoint\(0x202f\);$", _plugin(), re.M)


def test_parser_reads_escapes_and_nnbsp() -> None:
    sample = ('"a' + BACKSLASH + 'u202fb" +\n  `c${NNBSP}d` + \'e' + BACKSLASH + "'" + '\'' + ' + "' + BACKSLASH
              + 'u{202F}",')
    assert _ts_concat(sample, 0) == f"a{NNBSP}bc{NNBSP}de'{NNBSP}"
    with pytest.raises(AssertionError):
        _ts_concat("`x${other}`;", 0)


def test_mock_storage_warning_is_the_servers_text() -> None:
    """C11 : texte de config.NO_ACL_WARNING, au caractère près / exact text of the server's warning."""
    mock = _mock_object(_plugin(), "NO_ACL_WARNING")
    assert mock == config.NO_ACL_WARNING
    assert f"Windows{NNBSP}:" in mock["fr"]


def test_mock_spreadsheet_warning_is_the_servers_text() -> None:
    """C15 : texte de engine.TABULAR_WARNING, au caractère près, joint au tableur de la maquette.
    Exact text of the server's spreadsheet warning, given to the mock's spreadsheet."""
    src = _plugin()
    assert _ts_concat(src, _const_start(src, "TABULAR_WARNING")) == engine.TABULAR_WARNING
    assert "}).warnings = [TABULAR_WARNING];" in src


def _ts_fields(name: str) -> set[str]:
    """Champs d'une interface de types.ts, avec ceux de l'interface qu'elle étend / fields of an interface of
    types.ts, inherited ones included."""
    types = TYPES.read_text(encoding="utf-8")
    match = re.search(r"export interface " + name + r"(?: extends (\w+))? \{\n(.*?)\n\}", types, re.S)
    assert match, f"interface {name} introuvable / not found"
    fields = set(re.findall(r"^ {2}(\w+)\??:", match.group(2), re.M))
    return fields | (_ts_fields(match.group(1)) if match.group(1) else set())


# Clés ajoutées au détail par l'export dans le format du document (contrat §3) ; l'union avec DETAIL_KEYS ne change
# rien une fois que tests/_core_support.py les porte. / Detail keys added by the same-format export; the union with
# DETAIL_KEYS is a no-op once tests/_core_support.py carries them.
SAMEFMT_DETAIL_KEYS = {"file_export", "export_title"}
FILE_EXPORT_KEYS = {"state", "ext", "layout", "removed", "reason", "text_docx", "text_pdf"}


def test_detail_type_declares_the_servers_keys_c20() -> None:
    """C20 : DocumentDetail (types.ts) déclare exactement les clés de Pipeline.detail(), `tabular` compris, comme un
    booléen toujours présent ; DocumentSummary celles de la liste, sans `tabular`. Les mêmes ensembles sont comparés au
    vrai détail par tests/test_pipeline.py. / DocumentDetail declares exactly the keys of Pipeline.detail(), tabular
    included, as a boolean always present; DocumentSummary those of the list, without it."""
    from _core_support import DETAIL_KEYS, SUMMARY_KEYS

    assert _ts_fields("DocumentDetail") == DETAIL_KEYS | SAMEFMT_DETAIL_KEYS
    assert _ts_fields("DocumentSummary") == SUMMARY_KEYS
    assert "tabular" in DETAIL_KEYS and "tabular" not in SUMMARY_KEYS
    types = TYPES.read_text(encoding="utf-8")
    detail = types[types.index("export interface DocumentDetail"):]
    assert re.search(r"^ {2}tabular: boolean;$", detail[:detail.index("\n}")], re.M)


def test_mock_spreadsheet_is_tabular_c20() -> None:
    """C20 : le tableur de la maquette est `tabular`, sans original, avec la remarque C15 ; un tableur importé dans la
    maquette le devient une fois prêt (comme sur le serveur), et la liste ne porte pas le champ. / The mock's
    spreadsheet is tabular, with no original and the C15 note; an imported spreadsheet becomes so once ready."""
    src = _plugin()
    block = src[src.index('id: "d_demo4"'):src.index("}).warnings = [TABULAR_WARNING];")]
    assert 'kind: "xlsx"' in block and "original: false," in block and "tabular: true," in block
    assert "tabular: init.tabular ?? false," in src
    imported = src[src.index("importDoc(title: string"):]
    imported = imported[:imported.index("\n  }\n")]
    assert "const sheet = SPREADSHEET.test(kind);" in imported and "original: !sheet" in imported
    assert "d.tabular = true;" in imported and "d.warnings = [TABULAR_WARNING];" in imported
    # Extensions d'un tableur : celles du moteur, et .ots lu comme .ods (addendum A2 ; l'union ne change rien quand le
    # moteur la porte) / spreadsheet extensions: the engine's, and .ots read as .ods (a no-op once the engine has it).
    m = re.search(r"^const SPREADSHEET = /\^\(([a-z|]+)\)\$/i;$", src, re.M)
    assert m and set(m.group(1).split("|")) == {e.lstrip(".") for e in engine.SPREADSHEET_EXTENSIONS | {".ots"}}
    assert "tabular: _t," in src  # summary() : la liste ne porte pas `tabular` / the list does not carry it


def test_mock_custom_mode_categories_are_the_servers() -> None:
    """Mode personnalisé : la maquette sert la même liste que GET /api/taxonomy (`disableable`), dans le même ordre,
    et l'écran Réglages coche ces noms (« personnes »), jamais les balises (« PERSONNE »), que le serveur refuse.
    The mock serves the same custom-mode list as the server, and Settings ticks these names, never the tags."""
    from gardien.settings import DISABLE_LABELS, DISABLEABLE, Settings

    data = (ROOT / "frontend" / "mock" / "data.ts").read_text(encoding="utf-8")
    block = data[data.index("export const DISABLEABLE"):]
    block = block[:block.index("\n];")]
    rows = re.findall(r'\{ name: "([a-z_]+)", fr: "([^"]+)", en: "([^"]+)" \}', block)
    assert rows == [(n, DISABLE_LABELS[n]["fr"], DISABLE_LABELS[n]["en"]) for n in DISABLEABLE]
    settings_ui = (ROOT / "frontend" / "src" / "screens" / "Settings.tsx").read_text(encoding="utf-8")
    assert "disableable.map((c)" in settings_ui and "s.disable.includes(c.name)" in settings_ui
    assert "s.disable.includes(e.label)" not in settings_ui
    for name in DISABLEABLE:  # chaque case cochée est acceptée par le serveur / every ticked box is accepted
        assert Settings.model_validate({"mode": "personnalise", "disable": [name]}).disable == [name]


def test_file_export_type_declares_the_detail_keys() -> None:
    """Contrat §3 et addendum A1 : FileExport (types.ts) déclare les clés de `detail.file_export`, `text_pdf` compris,
    et DocumentDetail porte `file_export` et `export_title` toujours présents (pas facultatifs). / FileExport declares
    the keys of detail.file_export, text_pdf included; DocumentDetail carries both new keys, always present."""
    import _core_support

    assert _ts_fields("FileExport") == FILE_EXPORT_KEYS
    assert set(getattr(_core_support, "FILE_EXPORT_KEYS", FILE_EXPORT_KEYS)) == FILE_EXPORT_KEYS
    types = TYPES.read_text(encoding="utf-8")
    detail = types[types.index("export interface DocumentDetail"):]
    detail = detail[:detail.index("\n}")]
    assert re.search(r"^ {2}file_export: FileExport;$", detail, re.M)
    assert re.search(r"^ {2}export_title: string;$", detail, re.M)
    # Contrat « preparing » : le fichier se construit après « ready » / the file is built after "ready".
    assert re.search(r'^ {2}state: "ready" \| "unavailable" \| "none" \| "preparing";$', types, re.M)
    assert re.search(r'^export type ExportFormat = "md" \| "txt" \| "html" \| "json" \| "file" \| "docx" \| "pdf";$',
                     types, re.M)


def test_mock_older_document_reason_is_the_servers_text() -> None:
    """La raison « older_document » de la maquette est celle du serveur, au caractère près (U+202F compris).
    The mock's older_document reason is the server's, character by character."""
    samefmt = pytest.importorskip("gardien.samefmt.errors")
    mock = _mock_object(_plugin(), "OLDER_DOCUMENT")
    assert mock == samefmt.reason("older_document")
    assert f"Gardien{NNBSP}:" in mock["fr"]


@pytest.mark.parametrize("const, code", [("FILE_PREPARING", "file_preparing"),
                                         ("FILE_INTERRUPTED", "file_interrupted")])
def test_mock_preparing_reasons_are_the_servers_text(const: str, code: str) -> None:
    """Contrat « preparing » : les raisons file_preparing et file_interrupted de la maquette sont celles du serveur, au
    caractère près, dès que samefmt/errors.py les porte. / The mock's preparing reasons are the server's, character by
    character, once samefmt/errors.py has them."""
    samefmt = pytest.importorskip("gardien.samefmt.errors")
    mock = _mock_object(_plugin(), const)
    assert mock["code"] == code
    if code not in samefmt.REASONS:
        pytest.skip(f"{code} pas encore dans samefmt/errors.py / not in the server yet")
    assert mock == samefmt.reason(code)


def test_mock_same_format_table_is_the_servers() -> None:
    """La maquette déduit `file_export` d'un document ajouté comme le serveur : même table extension → fichier
    (samefmt.types.FAMILY, `layout` faux pour les valeurs seules), aucun Word en texte seul pour le texte brut
    (PLAIN_EXTS et le texte collé), le Word en texte seul pour les autres (TEXT_DOCX_EXTS). / The mock derives
    file_export like the server: same extension table, no text-only Word for plain text, one for the others."""
    types = pytest.importorskip("gardien.samefmt.types")
    src = _plugin()
    start = re.search(r"^const SAME_FORMAT: [^=]+=", src, re.M)
    assert start
    block = src[start.end():]
    block = block[:block.index("\n};")]
    table = {f".{k}": (ext, flag == "true") for k, ext, flag in re.findall(r'(\w+): \["(\w+)", (true|false)\]', block)}
    assert table == {k: (t.ext, t.layout) for k, t in types.FAMILY.items()}
    m = re.search(r"^const PLAIN_KINDS = /\^\(([a-z|]+)\)\$/i;$", src, re.M)
    assert m and set(m.group(1).split("|")) == {e.lstrip(".") for e in types.PLAIN_EXTS} | {"paste"}
    assert not set(types.TEXT_DOCX_EXTS) & (set(types.FAMILY) | set(types.PLAIN_EXTS))


def test_mock_documents_show_every_file_export_state() -> None:
    """Contrat §4 : la maquette montre un Word prêt (images, commentaire et propriétés retirés), un Excel prêt, un
    ancien .xls rendu en valeurs seulement, un PDF sans fichier dans son format mais avec Word en texte seul, un Word
    ajouté avant cette version (older_document) et un texte collé sans Word ; un document en cours de lecture n'a rien.
    The mock shows each file_export state; a document still being read has none."""
    src = _plugin()

    def block(doc_id: str) -> str:
        start = src.index(f'id: "{doc_id}"')
        return src[start:src.index("this.add(", start) if "this.add(" in src[start:] else len(src)]

    assert ('fileExport: { state: "ready", ext: "docx", layout: true, removed: { images: 2, comments: 1, '
            'properties: 1 }') in block("d_demo1")
    assert 'kind: "xlsx"' in block("d_demo4") and 'fileExport: { state: "ready", ext: "xlsx", layout: true,' in \
        block("d_demo4")
    assert 'kind: "xls"' in block("d_demo11") and 'fileExport: { state: "ready", ext: "xlsx", layout: false,' in \
        block("d_demo11")
    assert ('fileExport: { state: "unavailable", ext: null, layout: false, removed: {}, '
            'reason: { ...OLDER_DOCUMENT }, text_docx: true, text_pdf: true }') in block("d_demo10")
    # Sans fichier déclaré, la table : PDF → Word en texte seul ; texte collé → aucun / from the table otherwise.
    assert 'kind: "pdf"' in block("d_demo2") and "fileExport" not in block("d_demo2")
    assert 'kind: "paste"' in block("d_demo3") and "fileExport" not in block("d_demo3")
    assert "file_export:\n        init.fileExport ??" in src
    assert ('init.status === "converting" || init.status === "anonymizing" || init.status === "error" ? '
            "{ ...NO_FILE } : fileExportFor(init.kind, md)") in src
    # La liste ne porte pas ces clés / the list does not carry them.
    assert "file_export: _fe, export_title: _et," in src
    # Contrat « preparing » : un grand classeur dont le fichier se prépare encore, et un fichier dont la préparation a
    # été interrompue (Gardien fermé) / a large workbook whose file is still being prepared, and an interrupted one.
    assert ('fileExport: { state: "preparing", ext: "xlsx", layout: true, removed: {}, reason: null, text_docx: false, '
            'text_pdf: true }') in block("d_demo12")
    assert ('fileExport: { state: "unavailable", ext: null, layout: false, removed: {}, '
            'reason: { ...FILE_INTERRUPTED }, text_docx: true, text_pdf: true }') in block("d_demo13")
    # Un document ajouté dans la maquette est prêt avant son fichier, qui se prépare ensuite (aucun événement : l'écran
    # relit le détail) / an imported one is ready before its file, which is prepared afterwards (the screen polls).
    imported = src[src.index("importDoc(title: string"):]
    imported = imported[:imported.index("\n  }\n")]
    assert "const preparing = preparingFor(kind, md);" in imported
    assert "d.file_export = preparing ?? fileExportFor(kind, md);" in imported
    assert "d.file_export = fileExportFor(kind, md);" in imported


def test_mock_export_route_follows_the_server() -> None:
    """La route d'export de la maquette suit SPEC §6 : formats de report.EXPORT_FORMATS (sinon 400), « file » refusé en
    409 `file_unavailable` sans fichier prêt, extension ajoutée au chemin, registre `export {format, final}` et
    `{format: "file", ext, final}`. / The mock's export route follows the spec."""
    from gardien import report

    src = _plugin()
    m = re.search(r"^const EXPORT_FORMATS = \[([^\]]+)\];$", src, re.M)
    assert m
    formats = re.findall(r'"([a-z]+)"', m.group(1))
    served = getattr(report, "EXPORT_FORMATS", None)
    assert formats == ["md", "txt", "html", "json", "file", "docx", "pdf"]
    if served is not None:
        assert tuple(formats) == tuple(served)
    route = src[src.index('if (sub === "export" && method === "POST")'):]
    route = route[:route.index("\n    }\n  }\n")]
    assert 'fail(res, 400, "invalid_format"' in route and 'res,\n          409,\n          "file_unavailable",' in route
    assert 'w.log("export", d.id, fmt === "file" ? { format: fmt, ext, final } : { format: fmt, final });' in route
    assert "body.path.toLowerCase().endsWith(`.${ext}`) ? body.path : `${body.path}.${ext}`" in route
    # Contrat « preparing » : « file » refusé en 409 file_preparing tant que le fichier se prépare ; une version
    # finale impossible à recréer donne file_final_failed (le message ne nomme que des exports du menu).
    # "file" refused with 409 file_preparing while being prepared; an unbuildable final version gives file_final_failed.
    assert ('if (fmt === "file" && fe.state === "preparing") return fail(res, 409, FILE_PREPARING.code, '
            'FILE_PREPARING.fr, FILE_PREPARING.en);') in route
    assert "return fail(res, 409, FILE_FINAL_FAILED.code, FILE_FINAL_FAILED.fr, FILE_FINAL_FAILED.en);" in route
    final_failed = _mock_object(src, "FILE_FINAL_FAILED")
    assert final_failed["code"] == "file_final_failed"
    assert "(Word ou PDF)" in final_failed["fr"] and "(Word or PDF)" in final_failed["en"]
    # Au caractère près, le texte du serveur pour la raison file_positions / the server's text, character by character.
    from gardien import pipeline

    server = pipeline._file_final_failed("file_positions")
    assert (final_failed["fr"].replace("${NNBSP}", NNBSP), final_failed["en"]) == (server.fr, server.en)
    assert ".md" not in final_failed["fr"] + final_failed["en"]
    # 409 file_unavailable : même fin de phrase que le serveur, qui cite aussi le Word et le PDF en texte seul (revue
    # core-ux, pipeline.py:158) / same sentence end as the server, which also names the text-only Word and PDF.
    unavailable = pipeline._file_unavailable("file_interrupted")
    for server_text in (unavailable.fr, unavailable.en):
        tail = server_text[server_text.rindex(".", 0, len(server_text) - 1) + 2:]
        assert "Word" in tail and tail in route, tail


def test_accept_lists_follow_the_engine_and_addendum_a2() -> None:
    """Addendum A2 : la boîte de choix du navigateur (FilePicker.tsx) et l'import de la maquette acceptent les
    extensions du moteur, plus .doc, .dot, .ppt, .pps, .pot (lus par leur contenu), .ots et .otg. / The browser picker
    and the mock import accept the engine's extensions plus the A2 ones."""
    from gardien import engine

    picker = (ROOT / "frontend" / "src" / "components" / "FilePicker.tsx").read_text(encoding="utf-8")
    m = re.search(r'export const ACCEPT =\s*"([^"]+)";', picker)
    assert m
    accept = m.group(1).split(",")
    assert len(accept) == len(set(accept))
    a2 = {".doc", ".dot", ".ppt", ".pps", ".pot", ".ots", ".otg"}
    assert set(accept) == set(engine.SUPPORTED_EXTENSIONS) | a2
    mock =re.search(r"^const SUPPORTED = /\\\.\(([a-z|?]+)\)\$/i;$", _plugin(), re.M)
    assert mock
    names = set(mock.group(1).replace("html?", "html|htm").split("|"))
    assert names == {e.lstrip(".") for e in accept}


@pytest.mark.parametrize("folder", MOCK_AND_UI, ids=["mock", "src"])
def test_no_old_spreadsheet_warning_left(folder: Path) -> None:
    """W2 : l'ancien texte « anonymisé cellule par cellule » ne reste nulle part / the old W2 text is gone."""
    old = re.compile(r"(?i)anonymi[sz]\w*\s+cell")
    hits = [str(p) for p in folder.rglob("*.ts*") if old.search(p.read_text(encoding="utf-8"))]
    assert hits == []
