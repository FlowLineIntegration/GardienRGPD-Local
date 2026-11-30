"""Export dans le format du document, côté processus principal / same-format export, main-process side.

Un .docx ressort en .docx, un .xlsx en .xlsx… avec la même mise en page (contrat « same-format export », §2.2). Le
fichier protégé est construit juste après l'import, par le fil des fichiers de la chaîne, une fois le document
« ready » (`protect`, qui ne lève jamais : un échec rend l'état « unavailable » et son code, les exports en texte
restent possibles), stocké chiffré avec sa carte d'ancrage (positions seulement), puis la version finale est refaite
à l'export (`finalize`). Toute lecture ou écriture du fichier se fait dans le processus isolé du moteur (`sandbox`,
`worker`) ; ce module n'analyse aucun fichier.
A .docx comes out as a .docx, an .xlsx as an .xlsx… with the same layout. The protected file is built right after
the import, by the pipeline's file worker once the document is "ready" (`protect`, which never raises: a failure
gives the "unavailable" state and its code, the text exports stay), stored encrypted with its anchor map (offsets
only), and the final version is rebuilt at export (`finalize`). Every read or write of the file happens in the
engine's isolated process; this module parses no file.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from functools import cache
from typing import Any

from .errors import REASONS, SamefmtError
from .errors import reason as _reason
from .types import (
    ENABLED_FAMILIES,
    FAMILY,
    MIME,
    PINNED_ENGINE,
    TEXT_DOCX_EXTS,
    VALUES_FALLBACK_CODES,
    VALUES_TARGET,
    FinalJob,
    ProtectedFile,
    ProtectJob,
    Target,
    map_from_json,
)

log = logging.getLogger("gardien.samefmt")

TEXT_FAMILIES = frozenset({"word", "slides", "odf_text", "odf_slides"})
SHEET_FAMILIES = frozenset({"sheet", "delimited", "values"})


def _ext(src_ext: str) -> str:
    ext = str(src_ext or "").strip().lower()
    return ext if not ext or ext.startswith(".") else "." + ext


def target_for(src_ext: str) -> Target | None:
    """Cible du fichier dans son format pour cette extension source, ou None / same-format target, or None."""
    return FAMILY.get(_ext(src_ext))


def text_docx_offered(src_ext: str) -> bool:
    """« Word (.docx), texte seul » proposé : formats sans mise en page reprise (PDF, RTF, HTML, courriels…), ou
    famille désactivée / text-only Word offered: formats without a layout rebuild, or a disabled family."""
    ext = _ext(src_ext)
    if ext in TEXT_DOCX_EXTS:
        return True
    target = FAMILY.get(ext)
    return target is not None and target.family not in ENABLED_FAMILIES


@cache
def engine_supported() -> bool:
    """Moteur à la version épinglée, API privées présentes (_sandbox.run, Body, SafeArchive, _Job) / engine at the
    pinned version, private APIs present."""
    try:
        import gdprguardian
        from gdprguardian.convert import _archive, _sandbox
        from gdprguardian.tabular import _pipeline

        if getattr(gdprguardian, "__version__", None) != PINNED_ENGINE:
            return False
        try:
            from importlib.metadata import PackageNotFoundError, version

            core = version("gdprguardian-core")
        except PackageNotFoundError:
            core = PINNED_ENGINE  # noyau natif absent (hors Windows x64) : repli Python du moteur / no native core
        if core != PINNED_ENGINE:
            return False
        return (callable(getattr(_sandbox, "run", None)) and isinstance(getattr(_sandbox, "Body", None), type)
                and isinstance(getattr(_archive, "SafeArchive", None), type)
                and isinstance(getattr(_pipeline, "_Job", None), type))
    except Exception:
        return False


@dataclass
class Outcome:
    state: str  # "ready" | "unavailable" | "none"
    file: ProtectedFile | None
    code: str | None
    ms: int


def reason(code: str) -> dict:
    """{"code", "fr", "en"} d'un code de refus / of a refusal code."""
    return _reason(code)


def _text_job(target: Target, src_ext: str, converted: Any, anonymized: Any, protected_md: str,
              lang: str) -> ProtectJob:
    if anonymized is None:
        raise SamefmtError("file_positions")
    source_md = str(getattr(converted, "markdown", "") or "")
    spans: list[tuple[int, int, str]] = []
    values: list[str] = []
    for span in getattr(anonymized, "spans", None) or []:
        start, end, tag = int(span["start"]), int(span["end"]), span.get("tag")
        if not tag:  # positions incomplètes (SPANS_WARNING) / incomplete positions
            raise SamefmtError("file_positions")
        if not 0 <= start < end <= len(source_md):
            raise SamefmtError("file_positions")
        spans.append((start, end, str(tag)))
        values.append(source_md[start:end])
    return ProtectJob(target, src_ext, lang, source_md, protected_md, spans, values, None)


def _sheet_job(target: Target, src_ext: str, converted: Any, protected_md: str, lang: str) -> ProtectJob:
    capture = getattr(converted, "capture", None)
    if capture is None:
        raise SamefmtError(getattr(converted, "capture_code", None) or "file_incomplete_read")
    from .sheets import sheetmap

    payload = sheetmap.job_payload(capture, protected_md, lang)
    values = [str(v) for v in (payload.get("values") or [])] if isinstance(payload, dict) else []
    return ProtectJob(target, src_ext, lang, "", protected_md, [], values, payload)


def _known(code: Any) -> str:
    return code if isinstance(code, str) and code in REASONS else "file_internal"


def protect(data: bytes, src_ext: str, *, converted: Any, anonymized: Any, protected_md: str,
            lang: str) -> Outcome:
    """Fichier protégé dans le format du document. Ne lève JAMAIS : un échec rend « unavailable » et son code /
    protected same-format file. NEVER raises: a failure gives "unavailable" and its code."""
    t0 = time.perf_counter()

    def done(state: str, file: ProtectedFile | None = None, code: str | None = None) -> Outcome:
        ms = int((time.perf_counter() - t0) * 1000)
        log.info("fichier dans son format / same-format file: état=%s code=%s en %d ms", state, code, ms)
        return Outcome(state, file, code, ms)

    try:
        ext = _ext(src_ext)
        target = target_for(ext)
        if target is None:
            return done("none")
        if target.family not in ENABLED_FAMILIES:
            return done("unavailable", code="file_disabled")
        if not engine_supported():
            return done("unavailable", code="file_engine_version")
        lang = "en" if lang == "en" else "fr"
        from . import sandbox

        if target.family in TEXT_FAMILIES:
            job = _text_job(target, ext, converted, anonymized, protected_md, lang)
            result = sandbox.run_protect(data, job)
        else:
            job = _sheet_job(target, ext, converted, protected_md, lang)
            try:
                result = sandbox.run_protect(None if target.family == "values" else data, job)
            except SamefmtError as exc:
                # Mise en page impossible : classeur de valeurs (contrat D1) / layout impossible: values workbook.
                if target.family != "sheet" or exc.code not in VALUES_FALLBACK_CODES \
                        or VALUES_TARGET.family not in ENABLED_FAMILIES:
                    raise
                log.info("mise en page refusée (%s), classeur de valeurs / layout refused: values workbook",
                         exc.code)
                job.target = VALUES_TARGET
                result = sandbox.run_protect(None, job)
        result.removed.setdefault("properties", 1)  # propriétés du fichier jamais reprises / never carried over
        return done("ready", result)
    except SamefmtError as exc:
        return done("unavailable", code=_known(exc.code))
    except Exception as exc:  # jamais un échec d'import à cause du fichier / never fails the import
        log.warning("fichier dans son format en échec / same-format file failed: %s", type(exc).__name__)
        return done("unavailable", code="file_internal")


def finalize(file_data: bytes, file_map: dict, *, protected_md: str, final_md: str,
             ops: list[tuple[int, int, str, str]], excerpts: list[str]) -> bytes:
    """Version finale du fichier protégé stocké (décisions de l'utilisateur appliquées par la carte d'ancrage) ;
    lève SamefmtError / final version of the stored protected file; raises SamefmtError."""
    try:
        target, units, meta, md_len = map_from_json(file_map)
    except (KeyError, TypeError, ValueError):
        raise SamefmtError("file_unchecked_text") from None
    if md_len != len(protected_md or ""):
        raise SamefmtError("file_unchecked_text")
    if target.family not in ENABLED_FAMILIES:
        raise SamefmtError("file_disabled")
    if not engine_supported():
        raise SamefmtError("file_engine_version")
    from . import sandbox

    job = FinalJob(target, units, meta, protected_md or "", final_md or "",
                   [(int(s), int(e), str(t), str(k)) for s, e, t, k in ops], [str(x) for x in excerpts])
    return sandbox.run_finalize(file_data, job)


__all__ = ["MIME", "Outcome", "SamefmtError", "engine_supported", "finalize", "protect", "reason", "target_for",
           "text_docx_offered"]
