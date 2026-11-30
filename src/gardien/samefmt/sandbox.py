"""Adaptateur du bac à sable du moteur pour l'export dans le format du document / engine sandbox adapter.

Chaque lecture ou écriture d'un fichier zip/XML du document s'exécute dans un travailleur isolé
(`gdprguardian.convert._sandbox.run`, version épinglée 1.0.2), qui ne peut répondre que du JSON borné et un texte :
le fichier voyage en base64 dans `Body.text`. Aucun repli dans le processus principal : un échec du bac à sable
donne `file_sandbox`, un dépassement de délai `file_timeout` (délai : 120 s, plus 30 s par million de caractères du
texte, au plus 600 s). Seul le code est journalisé.
Every zip/XML read or write of a document file runs in an isolated worker (pinned 1.0.2), which can only answer
bounded JSON plus one text: the file travels as base64 in `Body.text`. No fallback in the main process: a sandbox
failure gives `file_sandbox`, a timeout `file_timeout` (delay: 120 s plus 30 s per million text characters, at most
600 s). Only the code is logged.
"""

from __future__ import annotations

import base64
import binascii
import logging
from typing import Any

from .errors import SamefmtError
from .types import (
    FILE_TIMEOUT_S,
    MAX_FILE_BYTES,
    FinalJob,
    ProtectedFile,
    ProtectJob,
    dump_final_job,
    dump_protect_job,
    file_timeout_s,
    map_to_json,
    unit_from_json,
)

log = logging.getLogger("gardien.samefmt")

PROTECT_TARGET = "gardien.samefmt.worker:protect"
FINALIZE_TARGET = "gardien.samefmt.worker:finalize"
PROBE_TARGET = "gardien.samefmt.worker:probe"
AS_PRESENTATION_TARGET = "gardien.samefmt.worker:as_presentation"
MAX_REPLY = 96 << 20  # 50 Mo en base64 et la carte / 50 MB as base64 plus the map


def _call(target: str, data: bytes | None, job_json: str, timeout_s: float) -> Any:
    """Appel du travailleur ; erreurs du moteur → SamefmtError / worker call; engine errors → SamefmtError."""
    try:
        from gdprguardian.convert import _sandbox
        from gdprguardian.documents import ConversionTimeoutError, DocumentError
    except Exception:
        raise SamefmtError("file_engine_version") from None
    try:
        reply = _sandbox.run(target, data if data is not None else b"", (job_json,), timeout_s, max_reply=MAX_REPLY)
    except ConversionTimeoutError:
        log.info("délai dépassé pour le fichier / file: timeout")
        raise SamefmtError("file_timeout") from None
    except DocumentError:  # WorkerStartError en hérite / WorkerStartError derives from it
        log.info("processus isolé du fichier en échec / file: sandbox failure")
        raise SamefmtError("file_sandbox") from None
    if not isinstance(reply, _sandbox.Body) or not isinstance(reply.meta, dict):
        raise SamefmtError("file_sandbox")
    meta = reply.meta
    if meta.get("ok") is not True:
        code = meta.get("code")
        code = code if isinstance(code, str) and code.startswith(("file_", "older_")) else "file_internal"
        error = meta.get("error")
        log.info("fichier refusé / file refused: code=%s%s", code,
                 f" type={error}" if isinstance(error, str) and error.isidentifier() else "")
        raise SamefmtError(code)
    return reply


def _decode(text: Any) -> bytes:
    if not isinstance(text, str) or len(text) > MAX_REPLY:
        raise SamefmtError("file_sandbox")
    try:
        data = base64.b64decode(text.encode("ascii"), validate=True)
    except (binascii.Error, ValueError, UnicodeError):
        raise SamefmtError("file_sandbox") from None
    if not data:
        raise SamefmtError("file_sandbox")
    if len(data) > MAX_FILE_BYTES:
        raise SamefmtError("file_too_large")
    return data


def _counts(raw: Any) -> dict[str, int]:
    if not isinstance(raw, dict):
        raise SamefmtError("file_sandbox")
    out: dict[str, int] = {}
    for key, value in raw.items():
        if not isinstance(key, str) or type(value) is not int or value < 0:
            raise SamefmtError("file_sandbox")
        out[key] = value
    return out


def run_protect(data: bytes | None, job: ProtectJob, timeout_s: float | None = None) -> ProtectedFile:
    """Fichier protégé construit dans le processus isolé ; délai selon la longueur du texte (`file_timeout_s`) ;
    lève SamefmtError / protected file built in the sandbox, delay by the text's length."""
    if timeout_s is None:
        timeout_s = file_timeout_s(max(len(job.protected_md), len(job.source_md)))
    reply = _call(PROTECT_TARGET, data, dump_protect_job(job), timeout_s)
    meta = reply.meta
    try:
        units = [unit_from_json(u) for u in meta["units"]]
    except (KeyError, TypeError, ValueError):
        raise SamefmtError("file_sandbox") from None
    family_meta = meta.get("meta") or {}
    if not isinstance(family_meta, dict):
        raise SamefmtError("file_sandbox")
    removed = _counts(meta.get("removed") or {})
    checks = _counts(meta.get("checks") or {})
    out = _decode(reply.text)
    return ProtectedFile(out, job.target, map_to_json(job.target, units, family_meta, len(job.protected_md)),
                         removed, checks)


def run_finalize(data: bytes, job: FinalJob, timeout_s: float | None = None) -> bytes:
    """Version finale du fichier, construite dans le processus isolé ; délai selon la longueur du texte ; lève
    SamefmtError / final file, sandboxed, delay by the text's length."""
    if timeout_s is None:
        timeout_s = file_timeout_s(max(len(job.protected_md), len(job.final_md)))
    reply = _call(FINALIZE_TARGET, data, dump_final_job(job), timeout_s)
    return _decode(reply.text)


def run_as_presentation(data: bytes, timeout_s: float = FILE_TIMEOUT_S) -> bytes:
    """Diaporama (.ppsx) ou modèle (.potx) remis au type « présentation » dans le processus isolé, pour le
    convertisseur ; lève SamefmtError / slideshow or template given the presentation type, sandboxed."""
    reply = _call(AS_PRESENTATION_TARGET, data, "", timeout_s)
    return _decode(reply.text)


def probe(timeout_s: float = 60.0) -> bool:
    """Le module de l'export se charge dans le processus isolé / the export module loads in the sandbox."""
    from gdprguardian.convert import _sandbox

    result = _sandbox.run(PROBE_TARGET, None, (), timeout_s)
    return isinstance(result, dict) and result.get("ok") is True


__all__ = ["AS_PRESENTATION_TARGET", "FINALIZE_TARGET", "PROTECT_TARGET", "probe", "run_as_presentation",
           "run_finalize", "run_protect"]
