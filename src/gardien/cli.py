"""Point d'entrée `gardien` : gui (défaut) | mcp | serve | analyze | selftest | eval / `gardien` entry point.

Chaque sous-commande installe d'abord la garde réseau (dans ce processus et, par `multiprocessing`, dans ses
processus enfants, dont ceux de conversion), puis le journal (fichier tournant
`data_dir()/logs/gardien.log`, 1 Mo × 3) : des événements, des durées, des comptes et des codes, jamais un contenu,
un extrait, un nom de fichier ni une valeur. Les messages des bibliothèques tierces sont réduits à leur niveau et au
type d'exception ; une trace d'erreur ne garde que fichier, ligne et fonction.
Every sub-command first installs the network guard (here and, through `multiprocessing`, in its child processes,
conversion workers included), then the log (rotating file): events, durations, counts and
codes, never content, excerpts, file names or values. Third-party library messages are reduced to their level and
exception type; a traceback keeps only file, line and function.

Avant le journal, chaque sous-commande vérifie que ce compte Windows peut ouvrir le dossier des données (contrat C12) :
sinon, message bilingue (boîte de message pour la fenêtre, sortie d'erreur sinon) et code de sortie 2.
Before the log, every sub-command checks that this Windows account can open the data folder (C12): otherwise, a
bilingual message (message box for the window, stderr otherwise) and exit code 2.

Aucun effet de bord à l'import (le bac à sable de conversion relance l'exécutable) : tout se passe dans `main()`.
No import-time side effect (the conversion sandbox relaunches the executable): everything happens in `main()`.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import logging
import os
import sys
import threading
import time
import traceback
import zipfile
from pathlib import Path
from typing import Any

from . import APP_NAME, __version__, config, netguard

LOG_MAX_BYTES = 1_000_000
LOG_BACKUPS = 3
NNBSP = chr(0x202F)
# Exemple fictif de l'amont (README de GDPRGuardian) / fictitious example from upstream.
SAMPLE_TEXT = "Contactez Jean Dupont au 06 12 34 56 78."
SAMPLE_VALUES = ("Jean Dupont", "06 12 34 56 78")
SAMPLE_SECTION = (f"[PERSONNE_1] est en arrêt maladie depuis le 2 septembre{NNBSP}; il reprendra après sa "
                  "chimiothérapie.")


# --- Journal / logging ----------------------------------------------------------------------------------------------

class _SafeFormatter(logging.Formatter):
    """Messages des modules tiers réduits ; traces sans message d'exception / third-party messages reduced;
    tracebacks without the exception message (it may quote data)."""

    def format(self, record: logging.LogRecord) -> str:
        ours = record.name == "gardien" or record.name.startswith("gardien.")
        if not ours:
            record = logging.makeLogRecord({**record.__dict__, "msg": "(message de bibliothèque masqué / library "
                                            "message hidden)", "args": None})
        exc_info, record.exc_info, record.exc_text = record.exc_info, None, None
        text = super().format(record)
        if exc_info and exc_info[0] is not None:
            frames = traceback.extract_tb(exc_info[2])[-6:]
            where = " <- ".join(f"{Path(f.filename).name}:{f.lineno} {f.name}" for f in reversed(frames))
            text += f" [{exc_info[0].__name__} at {where}]"
        return text


class _SharedFileHandler(logging.Handler):
    """Fichier ouvert à chaque écriture, tournant à 1 Mo : l'interface et un ou plusieurs serveurs MCP peuvent écrire
    dans le même journal sans se bloquer (Windows refuse de renommer un fichier ouvert ailleurs).
    File opened per write, rotated at 1 MB: the UI and one or more MCP servers can share the same log without
    blocking each other (Windows refuses to rename a file open elsewhere)."""

    def __init__(self, path: Path, max_bytes: int = LOG_MAX_BYTES, backups: int = LOG_BACKUPS) -> None:
        super().__init__()
        self.path, self.max_bytes, self.backups = path, max_bytes, backups
        self._lock = threading.Lock()

    def _rotate(self) -> None:
        try:
            if self.path.stat().st_size < self.max_bytes:
                return
        except OSError:
            return
        with contextlib.suppress(OSError):  # un autre processus écrit peut-être : on réessaiera / retried later
            for i in range(self.backups - 1, 0, -1):
                src = self.path.with_name(f"{self.path.name}.{i}")
                if src.exists():
                    os.replace(src, self.path.with_name(f"{self.path.name}.{i + 1}"))
            os.replace(self.path, self.path.with_name(f"{self.path.name}.1"))

    def emit(self, record: logging.LogRecord) -> None:
        try:
            line = self.format(record).replace("\r", " ").replace("\n", " ") + "\n"
            with self._lock:
                self._rotate()
                with open(self.path, "a", encoding="utf-8", errors="replace") as fh:
                    fh.write(line)
        except Exception:  # un journal ne fait jamais tomber l'application / logging never breaks the app
            pass


_logging_done = False


def setup_logging(kind: str, *, stderr_level: int | None = None) -> None:
    """Journal du processus (idempotent) / process log (idempotent).

    `kind` : gui, mcp, serve, analyze, selftest, eval (écrit dans chaque ligne). `stderr_level` : copie sur la sortie
    d'erreur à partir de ce niveau (MCP : avertissements seulement ; la sortie standard reste au protocole).
    `kind` is written in each line. `stderr_level`: copy to stderr from that level (MCP: warnings only; stdout stays
    for the protocol).
    """
    global _logging_done
    if _logging_done:
        return
    _logging_done = True
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    fmt = _SafeFormatter(f"%(asctime)s {kind} %(process)d %(levelname)s %(name)s %(message)s")
    try:
        logs = config.data_dir() / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        handler: logging.Handler = _SharedFileHandler(logs / "gardien.log")
    except OSError:
        handler = logging.NullHandler()
    handler.setFormatter(fmt)
    root.addHandler(handler)
    if stderr_level is not None and sys.stderr is not None:
        err = logging.StreamHandler(sys.stderr)
        err.setLevel(stderr_level)
        err.setFormatter(fmt)
        root.addHandler(err)
    for noisy in ("httpx", "httpcore", "mcp", "uvicorn.access", "multipart", "python_multipart", "pywebview",
                  "asyncio"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    logging.getLogger("gardien").info("démarrage / start: %s %s pid=%d frozen=%s portable=%s", APP_NAME, __version__,
                                      os.getpid(), config.is_frozen(), config.is_portable())


def _safe_streams() -> None:
    """Console non UTF-8 ou exécutable fenêtré : jamais d'exception à l'écriture, espaces fines écrites comme des
    espaces (C21, `gardien.console`) / never crash on output, narrow spaces written as spaces."""
    from . import console

    console.safe_streams()


def _print_json(data: Any) -> None:
    """JSON en ASCII (\\u202f, \\u00e9…) : sans perte et valide sur toute console, même cp1252, où le gestionnaire C21
    remplacerait une espace fine par une espace / ASCII JSON: lossless and valid on any console, even cp1252."""
    sys.stdout.write(json.dumps(data, ensure_ascii=True, indent=2) + "\n")
    sys.stdout.flush()


# --- serve ------------------------------------------------------------------------------------------------------

def cmd_serve(args: argparse.Namespace) -> int:
    """API + interface dans le navigateur (développement, captures) / API + UI in the browser (dev, screenshots)."""
    import secrets
    import webbrowser

    from .engine import ENGINE
    from .server.app import bind_socket, create_app, make_server

    try:
        sock = bind_socket(args.port)
    except OSError:
        sys.stderr.write(f"Port {args.port} occupé / port in use\n")
        return 1
    port = int(sock.getsockname()[1])
    key = secrets.token_urlsafe(32)
    app = create_app(key, port, dev=args.dev)
    url = f"http://127.0.0.1:{port}/?k={key}"
    ENGINE.prewarm()
    if args.dev or args.no_browser:
        sys.stderr.write(f"{APP_NAME} {__version__}{NNBSP}: {url}\n")
        sys.stderr.write(f"Ouvrez cette adresse une fois (elle pose le cookie de session){NNBSP}; Ctrl+C pour "
                         "arrêter.\nOpen this address once (it sets the session cookie); Ctrl+C to stop.\n")
        sys.stderr.flush()
    else:
        webbrowser.open(url)
    logging.getLogger("gardien.cli").info("serve port=%d dev=%s", port, args.dev)
    server = make_server(app)
    try:
        server.run(sockets=[sock])  # fil principal : Ctrl+C arrête proprement / main thread: Ctrl+C stops cleanly
    finally:
        _shutdown_services()
    return 0


def _shutdown_services() -> None:
    """Arrête la chaîne, notre llama-server et le bac à sable / stops the pipeline, our llama-server, the sandbox."""
    with contextlib.suppress(Exception):
        from . import pipeline as _pipeline

        if _pipeline._pipeline is not None:
            _pipeline._pipeline.shutdown(timeout=3.0)
    with contextlib.suppress(Exception):
        from .llm import runtime as _runtime

        if _runtime._runtime is not None:
            _runtime._runtime.stop()
    with contextlib.suppress(Exception):
        if "gdprguardian.convert" in sys.modules:
            from gdprguardian.convert import shutdown_sandbox

            shutdown_sandbox()


# --- analyze ----------------------------------------------------------------------------------------------------

class _NoAnalyzer:
    """Analyseur absent (`--no-llm`) : indices lexicaux seulement / no analyser: lexical cues only."""

    parallelism = 1

    def available(self) -> bool:
        return False

    def analyze_section(self, section_id: str, text: str, *, cues: list) -> Any:  # pragma: no cover - jamais appelé
        raise RuntimeError("analyseur désactivé / analyser disabled")

    def info(self) -> dict:
        return {}


def summarize(detail: dict, durations: dict) -> dict:
    """Résumé sans valeur d'origine ni extrait : des comptes / summary without original values or excerpts."""
    sections = detail.get("sections") or []
    levels: dict[str, int] = {}
    categories: dict[str, int] = {}
    recommended: dict[str, int] = {}
    for s in sections:
        if s.get("level"):
            levels[s["level"]] = levels.get(s["level"], 0) + 1
        for f in s.get("findings") or []:
            categories[f["category"]] = categories.get(f["category"], 0) + 1
        if s.get("recommended"):
            recommended[s["recommended"]] = recommended.get(s["recommended"], 0) + 1
    analysis = detail.get("analysis") or {}
    return {
        "title": detail.get("title"), "kind": detail.get("kind"), "status": detail.get("status"),
        "pages": detail.get("pages"), "chars": detail.get("chars"), "risk": detail.get("risk"),
        "identifiers_masked": detail.get("identifiers_masked"),
        "identifiers": {e["label"]: e["count"] for e in detail.get("entities") or []},
        "sections": len(sections), "levels": levels, "categories": categories, "recommended": recommended,
        "warnings": len(detail.get("warnings") or []), "error": detail.get("error"),
        "analysis": {k: analysis.get(k) for k in ("state", "done", "total", "duration_ms", "model",
                                                   "prompt_version")},
        "durations_ms": durations,
        "notice": {"fr": f"Première barrière, pas une certification{NNBSP}; évaluation indicative par un modèle "
                         "local. Vous restez responsable.",
                   "en": "A first barrier, not a certification; indicative assessment by a local model. You remain "
                         "responsible."},
    }


def _print_summary(s: dict) -> None:
    out = sys.stdout.write
    out(f"Document{NNBSP}: {s['title']} ({s['kind']}, {s['pages'] or '?'} page(s), {s['chars']} caractères)\n")
    out(f"État / status{NNBSP}: {s['status']}\n")
    ids = ", ".join(f"{k} ×{v}" for k, v in s["identifiers"].items()) or "aucun / none"
    out(f"Identifiants masqués / identifiers masked{NNBSP}: {s['identifiers_masked']} ({ids})\n")
    a = s["analysis"]
    out(f"Analyse du sens / meaning analysis{NNBSP}: {a.get('state')} ({a.get('done')}/{a.get('total')}"
        f"{', ' + str(a.get('model')) if a.get('model') else ''})\n")
    levels = ", ".join(f"{k} ×{v}" for k, v in s["levels"].items()) or "aucun signalement / no flag"
    out(f"Passages{NNBSP}: {s['sections']}{NNBSP}; niveaux / levels{NNBSP}: {levels}\n")
    if s["categories"]:
        categories = ", ".join(f"{k} ×{v}" for k, v in s["categories"].items())
        out(f"Catégories / categories{NNBSP}: {categories}\n")
    out(f"Risque du document / document risk{NNBSP}: {s['risk'] or 'non évalué / not assessed'}\n")
    if s["error"]:
        out(f"Erreur / error{NNBSP}: {s['error'].get('code')} — {s['error'].get('fr')}\n")
    out(f"{s['notice']['fr']}\n")


def cmd_analyze(args: argparse.Namespace) -> int:
    """Chaîne complète sans fenêtre, dans une bibliothèque temporaire / full pipeline, headless, temporary library."""
    import tempfile

    from .engine import ENGINE
    from .events import EventBus
    from .pipeline import Pipeline, PipelineError
    from .settings import load_settings
    from .store import Library

    path = Path(args.file)
    settings = load_settings().model_copy(update={"auto_analyze": False})
    analyzer: Any = _NoAnalyzer()
    if not args.no_llm:
        from .risk import ANALYZER

        analyzer = ANALYZER
    durations: dict[str, int] = {}
    tmp = tempfile.TemporaryDirectory(prefix="gardien-analyze-", ignore_cleanup_errors=True)
    library = Library(Path(tmp.name)) if not args.keep else None
    pipe = Pipeline(library, ENGINE, analyzer, EventBus(), settings_loader=lambda: settings, maintenance=False)
    try:
        t0 = time.perf_counter()
        try:
            doc_id = pipe.import_path(path, source="app")
        except PipelineError as exc:
            sys.stderr.write(f"{exc.code}{NNBSP}: {exc.fr} / {exc.en}\n")
            return 1
        summary = pipe.wait(doc_id, until="ready", timeout=args.timeout)
        durations["anonymize"] = round((time.perf_counter() - t0) * 1000)
        if summary["status"] == "ready" and not args.no_llm:
            if analyzer.available():
                t1 = time.perf_counter()
                pipe.analyze(doc_id, source="app")
                deadline = time.monotonic() + args.timeout
                last = None
                while time.monotonic() < deadline:
                    summary = pipe.wait(doc_id, until="analyzed", timeout=2.0)
                    progress = summary.get("progress") or {}
                    if progress and progress != last and not args.json:
                        sys.stderr.write(f"\ranalyse / analysis {progress.get('done')}/{progress.get('total')}")
                        sys.stderr.flush()
                        last = progress
                    if summary["status"] in ("analyzed", "error", "ready"):
                        break
                if last and not args.json:
                    sys.stderr.write("\n")
                durations["analyze"] = round((time.perf_counter() - t1) * 1000)
            elif not args.json:
                sys.stderr.write(f"IA locale non installée{NNBSP}: indices lexicaux seulement / local AI not "
                                 "installed: lexical cues only\n")
        detail = pipe.detail(doc_id) or {}
        result = summarize(detail, durations)
        if args.json:
            _print_json(result)
        else:
            _print_summary(result)
        return 0 if detail.get("status") not in (None, "error") else 1
    finally:
        pipe.shutdown(timeout=3.0)
        if library is not None:
            with contextlib.suppress(Exception):
                library.purge_all()  # fichiers réécrits avec des zéros / files overwritten with zeros
            library.close()
        tmp.cleanup()


# --- selftest ---------------------------------------------------------------------------------------------------

def _asyncio_connect_refused() -> bool:
    """Connexion asyncio vers une adresse de documentation (RFC 5737) : refusée par la garde avant tout envoi.
    asyncio connection to a documentation address: refused by the guard before anything is sent."""
    import asyncio

    async def attempt() -> bool:
        try:
            _, writer = await asyncio.wait_for(asyncio.open_connection("192.0.2.1", 443), 2)
        except netguard.NetworkBlocked:
            return True
        except (OSError, TimeoutError):
            return False
        writer.close()
        return False

    return asyncio.run(attempt())


def _check(results: list[dict], name: str, required: bool, fn: Any) -> Any:
    t0 = time.perf_counter()
    try:
        ok, detail, value = fn()
    except Exception as exc:
        ok, detail, value = False, {"error": type(exc).__name__}, None
    results.append({"name": name, "ok": bool(ok), "required": required, "detail": detail,
                    "ms": round((time.perf_counter() - t0) * 1000)})
    return value


# --- selftest : fichiers dans leur format et PDF / same-format files and PDF -------------------------------------
# Paquets minimaux écrits à la main (aucune bibliothèque de test dans l'application empaquetée), données fictives.
# Minimal hand-written packages (no test library in the frozen app), fictitious data.
_SS_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_OD_TYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_XLSX_CT = "application/vnd.openxmlformats-officedocument.spreadsheetml"
_XLSX_PARTS = (
    ("[Content_Types].xml",
     '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
     '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
     '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
     '<Default Extension="xml" ContentType="application/xml"/>'
     f'<Override PartName="/xl/workbook.xml" ContentType="{_XLSX_CT}.sheet.main+xml"/>'
     f'<Override PartName="/xl/worksheets/sheet1.xml" ContentType="{_XLSX_CT}.worksheet+xml"/>'
     f'<Override PartName="/xl/sharedStrings.xml" ContentType="{_XLSX_CT}.sharedStrings+xml"/>'
     f'<Override PartName="/xl/styles.xml" ContentType="{_XLSX_CT}.styles+xml"/></Types>'),
    ("_rels/.rels",
     f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="{_REL_NS}">'
     f'<Relationship Id="rId1" Type="{_OD_TYPE}/officeDocument" Target="xl/workbook.xml"/></Relationships>'),
    ("xl/workbook.xml",
     f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="{_SS_NS}" xmlns:r="{_OD_TYPE}">'
     '<sheets><sheet name="Liste" sheetId="1" r:id="rId1"/></sheets></workbook>'),
    ("xl/_rels/workbook.xml.rels",
     f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="{_REL_NS}">'
     f'<Relationship Id="rId1" Type="{_OD_TYPE}/worksheet" Target="worksheets/sheet1.xml"/>'
     f'<Relationship Id="rId2" Type="{_OD_TYPE}/sharedStrings" Target="sharedStrings.xml"/>'
     f'<Relationship Id="rId3" Type="{_OD_TYPE}/styles" Target="styles.xml"/></Relationships>'),
    ("xl/worksheets/sheet1.xml",
     f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="{_SS_NS}"><sheetData>'
     '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
     '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2" t="s"><v>3</v></c></row></sheetData></worksheet>'),
    ("xl/sharedStrings.xml",
     f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><sst xmlns="{_SS_NS}" count="4" uniqueCount="4">'
     f"<si><t>Nom</t></si><si><t>Téléphone</t></si><si><t>{SAMPLE_VALUES[0]}</t></si>"
     f"<si><t>{SAMPLE_VALUES[1]}</t></si></sst>"),
    ("xl/styles.xml",
     f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="{_SS_NS}">'
     '<fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts>'
     '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/>'
     '</fill></fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
     '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
     '<cellXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/></cellXfs>'
     '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>'),
)
_ODF_OFFICE = "urn:oasis:names:tc:opendocument:xmlns:office:1.0"
_ODT_PARTS = (
    ("mimetype", "application/vnd.oasis.opendocument.text"),
    ("META-INF/manifest.xml",
     '<?xml version="1.0" encoding="UTF-8"?><manifest:manifest '
     'xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.2">'
     '<manifest:file-entry manifest:full-path="/" manifest:media-type="application/vnd.oasis.opendocument.text"/>'
     '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>'
     '<manifest:file-entry manifest:full-path="styles.xml" manifest:media-type="text/xml"/></manifest:manifest>'),
    ("content.xml",
     f'<?xml version="1.0" encoding="UTF-8"?><office:document-content xmlns:office="{_ODF_OFFICE}" '
     'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" office:version="1.2"><office:body><office:text>'
     f'<text:h text:outline-level="1">Essai</text:h><text:p>{SAMPLE_TEXT}</text:p>'
     "</office:text></office:body></office:document-content>"),
    ("styles.xml",
     f'<?xml version="1.0" encoding="UTF-8"?><office:document-styles xmlns:office="{_ODF_OFFICE}" '
     'office:version="1.2"><office:styles/></office:document-styles>'),
)


def _zip_parts(parts: tuple[tuple[str, str], ...]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, text in parts:
            kind = zipfile.ZIP_STORED if name == "mimetype" else zipfile.ZIP_DEFLATED
            z.writestr(zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0)), text.encode("utf-8"), compress_type=kind)
    return buf.getvalue()


def _zip_text(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return "\n".join(z.read(n).decode("utf-8", "replace") for n in z.namelist())


def _selftest_word(engine: Any, settings: Any) -> tuple[bool, dict]:
    """.docx : protect puis finalize, sans valeur ni propriété / .docx: protect then finalize."""
    from . import samefmt

    if "word" not in samefmt.types.ENABLED_FAMILIES:
        return True, {"skipped": "word_disabled"}
    import docx as _docx

    document = _docx.Document()
    document.add_heading("Essai", level=1)
    document.add_paragraph(SAMPLE_TEXT)
    buf = io.BytesIO()
    document.save(buf)
    data = buf.getvalue()
    converted = engine.convert(data, "essai.docx")
    anon = engine.anonymize(converted.markdown, settings)
    outcome = samefmt.protect(data, ".docx", converted=converted, anonymized=anon, protected_md=anon.text, lang="fr")
    detail: dict[str, Any] = {"state": outcome.state, "code": outcome.code, "ms": outcome.ms}
    if outcome.file is None:
        return False, detail
    final = samefmt.finalize(outcome.file.data, outcome.file.map, protected_md=anon.text, final_md=anon.text,
                             ops=[], excerpts=[])
    with zipfile.ZipFile(io.BytesIO(outcome.file.data)) as z:
        body = z.read("word/document.xml").decode("utf-8", "replace")
        names = z.namelist()
    leaked = sum(1 for v in SAMPLE_VALUES if v in body)
    detail.update({"units": outcome.file.checks.get("units"), "values_left": leaked,
                   "properties": any(n.startswith("docProps/") for n in names),
                   "final_same": final == outcome.file.data})
    return leaked == 0 and "[PERSONNE_1]" in body and not detail["properties"] and detail["final_same"], detail


def _selftest_sheet(engine: Any, settings: Any) -> tuple[bool, dict]:
    """.xlsx : capture du moteur (processus parent), famille tableur dans le processus isolé, relecture par calamine /
    .xlsx: engine capture, sheet family in the sandbox, re-read."""
    from . import samefmt

    if "sheet" not in samefmt.types.ENABLED_FAMILIES:
        return True, {"skipped": "sheet_disabled"}
    data = _zip_parts(_XLSX_PARTS)
    converted = engine.convert(data, "essai.xlsx", settings=settings, capture=True)
    detail: dict[str, Any] = {"captured": converted.capture is not None, "code": converted.capture_code}
    outcome = samefmt.protect(data, ".xlsx", converted=converted, anonymized=None,
                              protected_md=converted.markdown, lang="fr")
    converted.capture = None
    detail.update({"state": outcome.state, "code": outcome.code or detail["code"], "ms": outcome.ms})
    if outcome.file is None:
        return False, detail
    again = engine.convert(outcome.file.data, "relu.xlsx", settings=settings)
    raw = _zip_text(outcome.file.data)
    leaked = sum(1 for v in SAMPLE_VALUES if v in raw or v in again.markdown)
    detail.update({"layout": outcome.file.target.layout, "reread": again.tabular, "values_left": leaked})
    ok = (outcome.file.target.family == "sheet" and outcome.file.target.layout and again.tabular and leaked == 0
          and "[PERSONNE_1]" in again.markdown)
    return ok, detail


def _selftest_odf(engine: Any, settings: Any) -> tuple[bool, dict]:
    """.odt : lecture et reconstruction dans le processus isolé / .odt: read and rebuilt in the sandbox."""
    from . import samefmt

    if "odf_text" not in samefmt.types.ENABLED_FAMILIES:
        return True, {"skipped": "odf_disabled"}
    data = _zip_parts(_ODT_PARTS)
    converted = engine.convert(data, "essai.odt", settings=settings)
    anon = engine.anonymize(converted.markdown, settings)
    outcome = samefmt.protect(data, ".odt", converted=converted, anonymized=anon, protected_md=anon.text, lang="fr")
    detail: dict[str, Any] = {"state": outcome.state, "code": outcome.code, "ms": outcome.ms}
    if outcome.file is None:
        return False, detail
    raw = _zip_text(outcome.file.data)
    leaked = sum(1 for v in SAMPLE_VALUES if v in raw)
    detail.update({"values_left": leaked, "ext": outcome.file.target.ext})
    return leaked == 0 and "[PERSONNE_1]" in raw and outcome.file.target.ext == "odt", detail


def _selftest_pdf(engine: Any, settings: Any) -> tuple[bool, dict]:
    """PDF en texte seul : police de Windows trouvée et embarquée, aucune valeur / text-only PDF: Windows font found
    and embedded, no value."""
    from . import pdfexport

    anon = engine.anonymize(f"# Essai\n\n{SAMPLE_TEXT}\n", settings)
    t0 = time.perf_counter()
    data = pdfexport.build(anon.text, title="Essai", lang="fr", final=False)
    detail = {"size": len(data), "ms": round((time.perf_counter() - t0) * 1000),
              "font": b"/FontFile2" in data, "values_left": sum(1 for v in SAMPLE_VALUES if v.encode() in data)}
    ok = data.startswith(b"%PDF-") and data.rstrip().endswith(b"%%EOF") and detail["font"] and not detail["values_left"]
    return ok, detail


def cmd_selftest(args: argparse.Namespace) -> int:
    """Vérifications rapides, sortie JSON, code 0/1 / quick checks, JSON output, exit code 0/1."""
    from . import crypto
    from .engine import ENGINE
    from .settings import Settings

    results: list[dict] = []

    def engine_check() -> tuple[bool, dict, Any]:
        anon = ENGINE.anonymize(SAMPLE_TEXT, Settings())
        tags = sorted({s["tag"] for s in anon.spans if s.get("tag")})
        leaked = sum(1 for v in SAMPLE_VALUES if v in anon.text)
        versions = ENGINE.versions()
        return (leaked == 0 and "[PERSONNE_1]" in anon.text and "[TEL_1]" in anon.text,
                {"tags": tags, "values_left": leaked, "native": versions.get("native"),
                 "gdprguardian": versions.get("gdprguardian")}, None)

    def sandbox_check() -> tuple[bool, dict, Any]:
        html = "<html><body><h1>Essai</h1><p>Contactez Jean Dupont au 06 12 34 56 78.</p></body></html>"
        converted = ENGINE.convert(html.encode("utf-8"), "essai.html")  # bac à sable (processus enfant) / sandbox
        anon = ENGINE.anonymize(converted.markdown, Settings())
        leaked = sum(1 for v in SAMPLE_VALUES if v in anon.text)
        return leaked == 0 and "[PERSONNE_1]" in anon.text, {"kind": converted.kind, "values_left": leaked}, None

    def netguard_check() -> tuple[bool, dict, Any]:
        # TCP, UDP et deux résolutions, refusés avant toute émission ; puis une connexion asyncio (boucle « proactor »
        # sous Windows, chargée après la garde comme dans l'application). TCP, UDP and two lookups, refused before
        # sending; then an asyncio connection (Windows proactor loop, loaded after the guard as in the app).
        probe = netguard.probe()
        probe["asyncio_blocked"] = _asyncio_connect_refused() if probe["installed"] else False
        probe["coverage"] = netguard.coverage()
        return bool(probe["installed"] and probe.get("ok") and probe["asyncio_blocked"]), probe, None

    def netguard_sandbox_check() -> tuple[bool, dict, Any]:
        # La même sonde dans un processus de conversion de GDPRGuardian, celui qui lit les documents.
        # The same probe in a GDPRGuardian conversion process, the one that reads the documents.
        from gdprguardian.convert import _sandbox

        probe = _sandbox.run("gardien.netguard:probe", None, (), 60.0)
        if not isinstance(probe, dict):
            return False, {"error": "unexpected_reply"}, None
        return bool(probe.get("installed") and probe.get("ok")), probe, None

    def samefmt_sandbox_check() -> tuple[bool, dict, Any]:
        # Fichiers fictifs construits en mémoire, protégés par le vrai processus isolé : un .docx (protect puis
        # finalize), un .xlsx (capture du moteur, famille tableur, relecture), un .odt ; puis un PDF en texte seul
        # (police de Windows). Prouve aussi l'application empaquetée (modules gardien.samefmt, lxml, modèle
        # python-docx, calamine). Fictitious in-memory files protected through the real isolated process: a .docx
        # (protect then finalize), an .xlsx (engine capture, sheet family, re-read), an .odt; then a text-only PDF
        # (Windows font). Also proves the frozen build.
        ok, detail = _selftest_word(ENGINE, Settings())
        for name, part in (("sheet", _selftest_sheet), ("odf", _selftest_odf), ("pdf", _selftest_pdf)):
            try:
                part_ok, part_detail = part(ENGINE, Settings())
            except Exception as exc:
                part_ok, part_detail = False, {"error": type(exc).__name__}
            detail[name] = part_detail
            ok = ok and part_ok
        return ok, detail, None

    def dpapi_check() -> tuple[bool, dict, Any]:
        secret = "Données fictives / fictitious data".encode()
        blob = crypto.protect(secret)
        ok = crypto.unprotect(blob) == secret and blob[4:] != secret
        return ok, {"dpapi": crypto.available(), "header": blob[:4].decode("ascii", "replace")}, None

    def llama_check() -> tuple[bool, dict, Any]:
        from .llm import runtime as _runtime

        rt = _runtime.RUNTIME
        present = rt.binary_present()
        return present, {"binary": present, "folder_exists": config.llama_dir().is_dir()}, rt

    def model_check() -> tuple[bool, dict, Any]:
        from .llm import models as _models

        mgr = _models.MODELS_MANAGER
        key = mgr.selected()
        path = mgr.installed_path(key)
        verified = None
        cached = getattr(mgr, "_cached", None)  # empreinte déjà connue, sans relire 6 Go / cached verdict only
        if path is not None and callable(cached):
            verified = cached(path, mgr.model(key))
        return path is not None, {"key": key, "installed": path is not None, "verified": verified}, path

    def ui_check() -> tuple[bool, dict, Any]:
        present = (config.web_dir() / "index.html").is_file()
        return present, {"index_html": present}, None

    _check(results, "engine", True, engine_check)
    _check(results, "sandbox", True, sandbox_check)
    _check(results, "netguard", True, netguard_check)
    _check(results, "netguard_sandbox", True, netguard_sandbox_check)
    _check(results, "samefmt_sandbox", True, samefmt_sandbox_check)
    _check(results, "dpapi", True, dpapi_check)
    rt = _check(results, "llama_binary", True, llama_check)
    model_path = _check(results, "model", bool(args.llm), model_check)
    _check(results, "web_ui", False, ui_check)

    if args.llm:
        def llm_check() -> tuple[bool, dict, Any]:
            from .risk import RiskAnalyzer

            if rt is None or model_path is None:
                return False, {"skipped": "model_or_binary_missing"}, None
            t0 = time.perf_counter()
            rt.ensure_started(timeout=args.timeout)
            started_ms = round((time.perf_counter() - t0) * 1000)
            status = rt.status()
            analysis = RiskAnalyzer(runtime=rt).analyze_section("s0001", SAMPLE_SECTION, cues=None)
            categories = sorted({f.category for f in analysis.findings if f.source == "modele"})
            detail = {"start_ms": started_ms, "owned": status.get("owned"), "threads": status.get("threads"),
                      "parallel": status.get("parallel"), "low_memory": status.get("low_memory"),
                      "self_test": (status.get("self_test") or {}).get("ok"), "ok": analysis.ok,
                      "error": analysis.error, "level": analysis.level, "categories": categories,
                      "duration_ms": analysis.duration_ms}
            return analysis.ok and "SANTE" in categories, detail, None

        _check(results, "llm_analysis", True, llm_check)

    ok = all(r["ok"] for r in results if r["required"])
    report = {"ok": ok, "app": APP_NAME, "version": __version__, "frozen": config.is_frozen(),
              "portable": config.is_portable(), "python": sys.version.split()[0], "checks": results}
    text = json.dumps(report, ensure_ascii=False, indent=2)
    try:
        if args.out:
            Path(args.out).write_text(text + "\n", encoding="utf-8")
        # Exécutable fenêtré lancé avec une redirection inutilisable : l'écriture échoue sans bloquer l'arrêt des
        # services (sinon le processus et son bac à sable ne se terminent jamais), et la sortie est remplacée par le
        # périphérique nul, sinon le vidage final de l'interpréteur échouerait encore et le code de sortie deviendrait
        # 120 au lieu de 0 ou 1. Windowed exe with an unusable redirect: the write fails without blocking the services'
        # shutdown, and stdout is replaced by the null device, else the interpreter's final flush fails again (120).
        try:
            sys.stdout.write(text + "\n")
            sys.stdout.flush()
        except (OSError, ValueError):
            sys.stdout = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
        logging.getLogger("gardien.cli").info("selftest ok=%s %s", ok,
                                              " ".join(f"{r['name']}={'ok' if r['ok'] else 'ko'}" for r in results))
    finally:
        _shutdown_services()
    return 0 if ok else 1


# --- gui, mcp, eval ---------------------------------------------------------------------------------------------

def cmd_gui(args: argparse.Namespace) -> int:
    from . import desktop

    return desktop.run(debug=args.debug)


def cmd_mcp(_args: argparse.Namespace) -> int:
    from . import mcp_server

    return mcp_server.run()


def cmd_eval(args: argparse.Namespace) -> int:
    from . import evaluate

    return int(evaluate.main(list(args.rest)) or 0)


# --- Analyse des arguments / argument parsing -------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gardien", description=f"{APP_NAME} {__version__} — masquer les identifiants (pseudonymisation) et "
        "évaluer le risque RGPD, sur cet ordinateur, sans Internet / mask identifiers (pseudonymisation) and assess "
        "GDPR risk, on this computer, without the Internet")
    sub = parser.add_subparsers(dest="command")
    p = sub.add_parser("gui", help="fenêtre de l’application (défaut) / application window (default)")
    p.add_argument("--debug", action="store_true", help="outils de développement de WebView2 / WebView2 devtools")
    sub.add_parser("mcp", help="serveur MCP sur stdio, pour Claude / MCP server over stdio, for Claude")
    p = sub.add_parser("serve", help="API et interface dans le navigateur / API and UI in the browser")
    p.add_argument("--port", type=int, default=8765, help=f"port local (0{NNBSP}: libre) / local port (0: any free)")
    p.add_argument("--dev", action="store_true", help="affiche l’adresse avec la clé sur stderr / print the URL")
    p.add_argument("--no-browser", action="store_true", help="n’ouvre pas le navigateur / do not open the browser")
    p = sub.add_parser("analyze", help="analyse un fichier sans fenêtre / analyse a file headless")
    p.add_argument("file")
    p.add_argument("--json", action="store_true", help="résumé en JSON / JSON summary")
    p.add_argument("--no-llm", action="store_true", help="sans IA locale (indices lexicaux) / without local AI")
    p.add_argument("--keep", action="store_true",
                   help="garde le document dans la bibliothèque / keep the document in the library")
    p.add_argument("--timeout", type=float, default=1800.0, help="secondes / seconds")
    p = sub.add_parser("selftest", help="vérifications rapides, JSON / quick checks, JSON")
    p.add_argument("--llm", action="store_true", help="démarre l’IA locale et analyse un passage fictif / start the "
                   "local AI and analyse a fictitious passage")
    p.add_argument("--out", default=None, help="écrit aussi le JSON dans ce fichier / also write the JSON there")
    p.add_argument("--timeout", type=float, default=300.0, help="démarrage de l’IA, secondes / AI start, seconds")
    sub.add_parser("eval", help=f"évaluation du second niveau (options de gardien.evaluate{NNBSP}: --corpus, --limit, "
                   "--net-only…) / second-level evaluation (gardien.evaluate options)", add_help=False)
    return parser


COMMANDS = {"gui": cmd_gui, "mcp": cmd_mcp, "serve": cmd_serve, "analyze": cmd_analyze, "selftest": cmd_selftest,
            "eval": cmd_eval}


def report_data_dir_denied(command: str, exc: config.DataDirDenied) -> int:
    """Contrat C12 : le dossier des données appartient à un autre compte Windows. La fenêtre le dit dans une boîte de
    message ; les autres commandes (serveur MCP compris) l'écrivent sur la sortie d'erreur. Code de sortie 2, jamais
    de trace d'erreur. C12: the data folder belongs to another Windows account. The window says so in a message box;
    the other commands (MCP server included) write it to stderr. Exit code 2, never a traceback."""
    if command == "gui":
        from . import desktop

        return desktop.data_dir_denied(exc)
    with contextlib.suppress(Exception):
        sys.stderr.write(exc.console_text())
        sys.stderr.flush()
    return 2


def main(argv: list[str] | None = None) -> int:
    """`gardien [gui|mcp|serve|analyze|selftest|eval] …` ; rend le code de sortie / returns the exit code."""
    netguard.install()  # toujours en premier / always first
    _safe_streams()
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv and argv[0] == "eval":  # options de gardien.evaluate transmises telles quelles / passed through as is
        args = argparse.Namespace(command="eval", rest=argv[1:])
    else:
        args = build_parser().parse_args(argv)
    command = args.command or "gui"
    if args.command is None:
        args.debug = False
    try:
        config.check_data_dir_access()  # contrat C12, avant le journal rangé dans ce dossier / C12, before the log
    except config.DataDirDenied as exc:
        return report_data_dir_denied(command, exc)
    setup_logging(command, stderr_level=logging.WARNING if command in ("mcp", "serve") else None)
    log = logging.getLogger("gardien.cli")
    t0 = time.perf_counter()
    try:
        code = int(COMMANDS[command](args) or 0)
    except KeyboardInterrupt:
        code = 130
    except config.DataDirDenied as exc:  # refusé en cours de route / denied along the way
        code = report_data_dir_denied(command, exc)
    except Exception as exc:
        log.exception("échec de la commande / command failed: %s", command)
        sys.stderr.write(f"{APP_NAME}{NNBSP}: erreur interne / internal error ({type(exc).__name__})\n")
        code = 1
    log.info("fin / end: %s code=%d en %.0f ms", command, code, (time.perf_counter() - t0) * 1000)
    return code
