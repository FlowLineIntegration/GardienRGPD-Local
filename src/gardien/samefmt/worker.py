"""Cibles du processus isolé : protect et finalize / sandbox targets: protect and finalize (contract §2.2).

S'exécute dans un travailleur du bac à sable du moteur (`gdprguardian.convert._sandbox`), jamais dans le processus
principal. Chaque cible choisit le module de la famille, l'appelle, puis fait les contrôles génériques : unités
relues identiques, égalité d'ancrage de chaque unité, balayage des valeurs, structure, taille. La réponse est un
`Body(meta, base64)` ; un refus est `Body({"ok": false, "code": …}, "")`, jamais une exception (le bac à sable
remplacerait son message). Rien du document n'est jamais renvoyé hors du fichier lui-même : des codes et des comptes.
Runs in a worker of the engine's sandbox, never in the main process. Each target picks the family module, calls it,
then runs the generic checks: units read back identical, anchor equality of every unit, value sweep, structure, size.
The reply is a `Body(meta, base64)`; a refusal is `Body({"ok": false, "code": …}, "")`, never an exception. Nothing
from the document is returned except the file itself: codes and counts.
"""

from __future__ import annotations

import base64
import importlib
import re
from types import ModuleType
from typing import Any

from .. import masking
from . import plan, sweep
from .errors import SamefmtError
from .text import PAGE_SHAPE, same_text
from .types import (
    ENABLED_FAMILIES,
    MAX_ALT_ANCHORS,
    MAX_FILE_BYTES,
    Target,
    Unit,
    Written,
    load_final_job,
    load_protect_job,
    unit_id,
    unit_to_json,
)

_WORD_RE = re.compile(r"[^\W_]+")
_SHEET_TAG_RE = re.compile(r"\([A-Z][A-Z0-9_]*[A-Z0-9]_[1-9][0-9]{0,6}\)")

# Module de chaque famille (contrat §2.2) / module of each family.
_MODULES: dict[str, str] = {
    "word": "gardien.samefmt.docx",
    "slides": "gardien.samefmt.pptx",
    "odf_text": "gardien.samefmt.odf",
    "odf_slides": "gardien.samefmt.odf",
    "delimited": "gardien.samefmt.sheets.delimited",
    "values": "gardien.samefmt.sheets.values",
}
_SHEET_MODULES: dict[str, str] = {"xlsx": "gardien.samefmt.sheets.xlsx", "ods": "gardien.samefmt.sheets.ods"}


def module_name(target: Target) -> str:
    """Nom du module de la famille de `target` ; lève SamefmtError("file_disabled") / family module name."""
    if target.family not in ENABLED_FAMILIES:
        raise SamefmtError("file_disabled")
    name = _SHEET_MODULES.get(target.ext) if target.family == "sheet" else _MODULES.get(target.family)
    if name is None:
        raise SamefmtError("file_not_supported")
    return name


def family_module(target: Target) -> ModuleType:
    """Module de la famille, importé ; une famille pas encore livrée vaut « file_disabled » / the family module; a
    family not shipped yet counts as "file_disabled"."""
    name = module_name(target)
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as exc:
        if exc.name == name:
            raise SamefmtError("file_disabled") from None
        raise


def _refusal(code: str, error: str | None = None) -> Any:
    from gdprguardian.convert._sandbox import Body

    meta: dict[str, Any] = {"ok": False, "code": code}
    if error:
        meta["error"] = error  # nom de type seulement, jamais un message / type name only, never a message
    return Body(meta, "")


def _guard(run: Any, *args: Any) -> Any:
    """Exécute `run` ; tout échec devient un refus avec son code / runs `run`; every failure becomes a refusal."""
    try:
        return run(*args)
    except SamefmtError as exc:
        return _refusal(exc.code)
    except MemoryError:
        return _refusal("file_too_large")
    except RecursionError:
        return _refusal("file_unreadable")
    except Exception as exc:
        from gdprguardian.documents import DocumentError

        if isinstance(exc, DocumentError):  # garde du convertisseur (zip, XML) / converter guard
            return _refusal("file_unreadable")
        return _refusal("file_internal", type(exc).__name__)


def _check_anchors(units: list[Unit], md_len: int) -> None:
    for u in units:
        if not 1 <= len(u.anchors) <= 1 + MAX_ALT_ANCHORS or u.mode not in ("t", "w", "m"):
            raise SamefmtError("file_unchecked_text")
        for s, e in u.anchors:
            if not 0 <= s < e <= md_len:
                raise SamefmtError("file_unchecked_text")


def read_checked(fam: ModuleType, data: bytes, target: Target, meta: dict, units: list[Unit],
                 protected_md: str) -> list[str]:
    """Relit les unités du fichier : mêmes clés, dans le même ordre, et égalité d'ancrage de chacune ; rend leurs
    textes. Lève SamefmtError("file_unchecked_text"). Reads the file's units back: same keys, same order, anchor
    equality for each; returns their texts."""
    _check_anchors(units, len(protected_md))
    found = fam.read_units(data, target, meta)
    if [(p, k) for p, k, _t in found] != [(u.part, u.key) for u in units]:
        raise SamefmtError("file_unchecked_text")
    texts = [t for _p, _k, t in found]
    for u, text in zip(units, texts, strict=True):
        if u.mode in ("t", "w"):
            a0s, a0e = u.anchors[0]
            if not same_text(fam.render_unit(text, u), protected_md[a0s:a0e]):
                raise SamefmtError("file_unchecked_text")
    return texts


def _size(out: bytes) -> None:
    if len(out) > MAX_FILE_BYTES:
        raise SamefmtError("file_too_large")


def _protect(data: bytes | None, job_json: str) -> Any:
    from gdprguardian.convert._sandbox import Body

    job = load_protect_job(job_json)
    fam = family_module(job.target)
    written: Written = fam.protect(data if data else None, job)
    out = bytes(written.data)
    _size(out)
    units = list(written.units)
    texts = read_checked(fam, out, job.target, written.meta, units, job.protected_md)
    hay = [*texts, "\n".join(texts), *fam.free_texts(out, job.target)]
    if sweep.relative(job.values, job.protected_md, hay):
        raise SamefmtError("file_residual")
    fam.check_structure(out, job.target)
    removed = {str(k): int(v) for k, v in (written.removed or {}).items() if int(v) > 0}
    checks = {"units": len(units), "ambiguous": sum(1 for u in units if len(u.anchors) > 1),
              "unread": int(removed.get("unread_text", 0)), "swept": sweep.eligible(job.values)}
    meta = {"ok": True, "units": [unit_to_json(u) for u in units], "removed": removed,
            "meta": written.meta or {}, "checks": checks}
    return Body(meta, base64.b64encode(out).decode("ascii"))


def _finalize(data: bytes, job_json: str) -> Any:
    from gdprguardian.convert._sandbox import Body

    job = load_final_job(job_json)
    fam = family_module(job.target)
    texts = read_checked(fam, data, job.target, job.meta, job.units, job.protected_md)  # garde de dérive / drift
    by_id = {u.uid: t for u, t in zip(job.units, texts, strict=True)}
    edits = plan.apply(job.units, by_id, job.ops, job.protected_md, fam.render_unit, job.final_md)
    out = bytes(fam.rewrite(data, job.target, job.meta, edits)) if edits else bytes(data)
    # Noms de styles qui montrent un extrait décidé : renommés comme à l'import (familles qui le savent faire) /
    # style names showing a decided excerpt: renamed as at import (families that can).
    rename = getattr(fam, "rename_for_excerpts", None)
    if rename is not None and job.excerpts:
        out = bytes(rename(out, job.target, job.meta, job.excerpts, job.final_md))
    _size(out)
    found = fam.read_units(out, job.target, job.meta)
    again = [t for _p, _k, t in found]
    # Balayage des extraits : sans l'aiguillage canonique du paquet que la famille écrit elle-même (jamais un texte
    # du document) quand elle le sait / excerpt sweep: without the canonical package plumbing the family writes itself.
    texts = getattr(fam, "final_texts", fam.free_texts)
    hay = [*again, "\n".join(again), *texts(out, job.target)]
    if sweep.strict(job.excerpts, job.final_md, hay):
        raise SamefmtError("file_residual")
    # Une unité devenue entièrement une balise ne garde que des balises et des numéros de page (jamais les mots d'un
    # champ vivant) / a unit turned entirely into a tag keeps only tags and page numbers (never a live field's words).
    whole = {uid for uid, edit in edits.items() if any(s <= 0 and e >= len(edit.base) and tag
                                                       for s, e, tag in edit.repl)}
    by_uid = {u.uid: u for u in job.units}
    for part, key, text in found:
        uid = unit_id(part, key)
        if uid not in whole:
            continue
        shown = fam.render_unit(text, by_uid[uid]) if uid in by_uid else text  # forme de protected_md / md form
        rest = _SHEET_TAG_RE.sub(" ", masking.TAG_RE.sub(" ", shown))  # « (SANTE_1) » : nom de feuille / sheet name
        if any(not PAGE_SHAPE.fullmatch(w) for w in _WORD_RE.findall(rest)):
            raise SamefmtError("file_residual")
    allowed = {m.group(0) for m in masking.TAG_RE.finditer(job.final_md)}
    allowed |= {m.group(0) for m in masking.TAG_RE.finditer(job.protected_md)}
    if any(m.group(0) not in allowed for t in again for m in masking.TAG_RE.finditer(t)):
        raise SamefmtError("file_residual")
    fam.check_structure(out, job.target)
    return Body({"ok": True, "size": len(out), "edited": len(edits)}, base64.b64encode(out).decode("ascii"))


def protect(data: bytes | None, job_json: str) -> Any:
    """Cible « gardien.samefmt.worker:protect » : fichier protégé et ses unités / protected file and its units."""
    return _guard(_protect, data, job_json)


def finalize(data: bytes, job_json: str) -> Any:
    """Cible « gardien.samefmt.worker:finalize » : version finale du fichier protégé / final version of the file."""
    return _guard(_finalize, data, job_json)


# Diaporama (.ppsx) et modèle (.potx) : python-pptx, qui sert au convertisseur, n'accepte que le type principal
# « présentation ». Slideshow and template: python-pptx, used by the converter, accepts only the presentation type.
PRESENTATION_MAIN = "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"
_SLIDESHOW_TYPES = frozenset({
    "application/vnd.openxmlformats-officedocument.presentationml.slideshow.main+xml",
    "application/vnd.openxmlformats-officedocument.presentationml.template.main+xml",
    "application/vnd.ms-powerpoint.slideshow.macroenabled.main+xml",
    "application/vnd.ms-powerpoint.template.macroenabled.main+xml",
})


def _as_presentation(data: bytes, _job_json: str = "") -> Any:
    import zipfile

    from gdprguardian.convert._sandbox import Body

    from . import package

    pkg = package.open_package(data)
    types_name = next((n for n in pkg.names if n.lower() == "[content_types].xml"), None)
    root = pkg.xml(types_name) if types_name else None
    if root is None:
        raise SamefmtError("file_unreadable")
    changed = 0
    for el in root.iter(f"{{{package.CT_NS}}}Override"):
        if (el.get("ContentType") or "").lower() in _SLIDESHOW_TYPES:
            el.set("ContentType", PRESENTATION_MAIN)
            changed += 1
    entries: list[tuple[str, bytes, bool]] = []
    for name in pkg.names:
        if name.endswith("/"):
            continue  # dossier / directory entry
        info = pkg.info(name)
        blob = package.to_xml(root) if name == types_name else pkg.read(name)
        if blob is None:
            raise SamefmtError("file_unreadable")
        entries.append((name, blob, info is not None and info.compress_type == zipfile.ZIP_STORED))
    out = package.write_zip(entries)
    _size(out)
    return Body({"ok": True, "changed": changed}, base64.b64encode(out).decode("ascii"))


def as_presentation(data: bytes, job_json: str = "") -> Any:
    """Cible « gardien.samefmt.worker:as_presentation » : le même paquet, type principal « présentation », pour que
    le convertisseur lise un .ppsx ou un .potx / the same package with the presentation main type, so that the
    converter reads a .ppsx or .potx."""
    return _guard(_as_presentation, data, job_json)


def probe(_data: bytes | None = None) -> dict:
    """Le module et ses dépendances se chargent dans le processus isolé (selftest) / the module and its
    dependencies load in the isolated process (selftest)."""
    import lxml.etree  # noqa: F401

    from . import package, text  # noqa: F401

    return {"ok": True}


__all__ = ["as_presentation", "family_module", "finalize", "module_name", "probe", "protect", "read_checked"]
