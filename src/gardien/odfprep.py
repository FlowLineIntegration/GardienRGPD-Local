"""Copie d'un document OpenDocument préparée pour le convertisseur / OpenDocument copy prepared for the converter.

Le convertisseur du moteur (GDPRGuardian 1.0.2) ne reconnaît comme commentaire que `office:annotation`. LibreOffice
Impress et Draw enregistrent les commentaires des diapositives en `officeooo:annotation` (format ODF étendu, le
défaut) : le convertisseur les lisait alors comme du texte de la diapositive, qui partait dans la version protégée
et chaque export en texte, sans que rien ne dise que c'était un commentaire. Il lit aussi le contenu d'un champ masqué
(`text:hidden-text` avec `text:is-hidden="true"`), que LibreOffice n'affiche pas.
The engine's converter only knows `office:annotation` as a comment. LibreOffice Impress and Draw save slide comments
as `officeooo:annotation` (extended ODF, the default): the converter read them as slide text, which went into the
protected version and every text export. It also reads the content of a hidden field, which LibreOffice never shows.

Avant la conversion, le convertisseur reçoit donc une copie où chaque `officeooo:annotation` (et sa fin) devient
`office:annotation` : il ne la lit pas et la compte parmi les commentaires retirés, comme dans un texte Writer. Un champ
masqué y est retiré et compté (« hidden_text »). Rien d'autre ne change ; le fichier dans son format est toujours
construit depuis les octets d'origine. La lecture et l'écriture du paquet se font dans le processus isolé du moteur
(`prepare`, cible du bac à sable) ; au moindre doute, le document est refusé, jamais converti tel quel.
Before conversion, the converter gets a copy where each `officeooo:annotation` (and its end) becomes
`office:annotation`: it is not read and is counted among the removed comments, as in a Writer text. A hidden field is
removed and counted ("hidden_text"). Nothing else changes; the same-format file is still built from the original
bytes. The package is read and written in the engine's isolated process; when in doubt the document is refused,
never converted as is.
"""

from __future__ import annotations

import base64
import binascii
import logging
from typing import Any

log = logging.getLogger("gardien.odfprep")

TARGET = "gardien.odfprep:prepare"
# Documents texte, présentations et dessins OpenDocument, après l'aiguillage (un modèle .otg est lu en .odg) /
# OpenDocument texts, presentations and drawings, after routing.
ROUTES = frozenset({".odt", ".ott", ".fodt", ".odp", ".otp", ".fodp", ".odg"})
OFFICE_NS = "urn:oasis:names:tc:opendocument:xmlns:office:1.0"
TEXT_NS = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
OOO_NS = "http://openoffice.org/2009/office"
_PARTS = ("content.xml", "styles.xml")  # là où le convertisseur lit du texte / where the converter reads text
_MAX_REPLY = 96 << 20  # 50 Mo en base64 / 50 MB as base64


class PrepRefused(Exception):
    """La copie n'a pas pu être préparée (paquet illisible pour cette étape) / the copy could not be prepared."""


class PrepFailed(Exception):
    """Processus isolé en échec ou délai dépassé / isolated process failed or timed out."""


def _rewrite(root: Any) -> tuple[int, int]:
    """Renomme les commentaires étendus et retire les champs masqués, sur place ; rend leurs nombres / renames the
    extended comments and removes the hidden fields, in place; returns their counts."""
    comments = 0
    for el in list(root.iter(f"{{{OOO_NS}}}annotation", f"{{{OOO_NS}}}annotation-end")):
        local = el.tag.rsplit("}", 1)[-1]
        el.tag = f"{{{OFFICE_NS}}}{local}"
        if local == "annotation":
            comments += 1
    hidden = 0
    for el in list(root.iter(f"{{{TEXT_NS}}}hidden-text")):
        if (el.get(f"{{{TEXT_NS}}}is-hidden") or "").strip().lower() != "true":
            continue
        parent = el.getparent()
        if parent is None:
            continue
        tail = el.tail or ""
        if tail:  # le texte qui suit le champ reste à sa place / the text after the field stays in place
            prev = el.getprevious()
            if prev is not None:
                prev.tail = (prev.tail or "") + tail
            else:
                parent.text = (parent.text or "") + tail
        parent.remove(el)
        hidden += 1
    return comments, hidden


def _needs(blob: bytes) -> bool:
    """La partie peut contenir un commentaire étendu ou un champ masqué ; une partie qui n'est pas en UTF-8 (UTF-16,
    octets nuls) est toujours lue / the part may hold an extended comment or a hidden field; a part not in UTF-8 is
    always read."""
    if blob[:2] in (b"\xff\xfe", b"\xfe\xff") or b"\x00" in blob[:64]:
        return True
    return (OOO_NS.encode() in blob and b"annotation" in blob) or b"hidden-text" in blob


def _prepare(data: bytes) -> Any:
    import zipfile

    from gdprguardian.convert._sandbox import Body

    from .samefmt import package

    comments = hidden = 0
    if data[:4] != package.ZIP_SIGNATURE:  # XML plat (.fodt, .fodp), toujours lu / flat XML, always read
        root = package.parse_xml(data)
        comments, hidden = _rewrite(root)
        if not (comments or hidden):
            return Body({"ok": True, "changed": False}, "")
        out = package.to_xml(root, standalone=None)
        return Body({"ok": True, "changed": True, "comments": comments, "hidden_text": hidden},
                    base64.b64encode(out).decode("ascii"))
    pkg = package.open_package(data)
    rewritten: dict[str, bytes] = {}
    for part in _PARTS:
        name = next((n for n in pkg.names if n.lower() == part), None)
        blob = pkg.read(name) if name else None
        if not blob or not _needs(blob):
            continue
        root = package.parse_xml(blob)
        c, h = _rewrite(root)
        if c or h:
            rewritten[name] = package.to_xml(root, standalone=None)
            comments, hidden = comments + c, hidden + h
    if not rewritten:
        return Body({"ok": True, "changed": False}, "")
    entries: list[tuple[str, bytes, bool]] = []
    names = pkg.names
    names.sort(key=lambda n: n != "mimetype")  # le « mimetype » d'abord / the "mimetype" first
    for name in names:
        if name.endswith("/"):
            continue  # dossier / directory entry
        info = pkg.info(name)
        blob = rewritten.get(name) or pkg.read(name)
        if blob is None:
            raise ValueError("member")
        entries.append((name, blob, info is not None and info.compress_type == zipfile.ZIP_STORED))
    out = package.write_zip(entries)
    return Body({"ok": True, "changed": True, "comments": comments, "hidden_text": hidden},
                base64.b64encode(out).decode("ascii"))


def prepare(data: bytes, _job_json: str = "") -> Any:
    """Cible « gardien.odfprep:prepare » du bac à sable : la copie pour le convertisseur, ou « changed: false » /
    sandbox target: the copy for the converter, or "changed: false"."""
    from gdprguardian.convert._sandbox import Body

    try:
        return _prepare(bytes(data or b""))
    except MemoryError:
        return Body({"ok": False, "code": "too_large"}, "")
    except Exception as exc:  # paquet illisible pour cette étape / unreadable package for this step
        return Body({"ok": False, "code": "unreadable", "error": type(exc).__name__}, "")


def for_converter(data: bytes, timeout_s: float) -> tuple[bytes, dict[str, int]]:
    """(octets à convertir, comptes retirés) ; les octets d'origine si rien n'est à changer. Lève PrepRefused si le
    paquet n'a pas pu être lu par cette étape, PrepFailed si le processus isolé a échoué / (bytes to convert, removed
    counts); the original bytes when nothing changes. Raises PrepRefused or PrepFailed."""
    try:
        from gdprguardian.convert import _sandbox
        from gdprguardian.documents import ConversionTimeoutError, DocumentError
    except Exception:
        raise PrepFailed from None
    try:
        reply = _sandbox.run(TARGET, data, ("",), timeout_s, max_reply=_MAX_REPLY)
    except ConversionTimeoutError:
        log.info("copie pour le convertisseur, délai dépassé / converter copy: timeout")
        raise PrepFailed from None
    except DocumentError:  # WorkerStartError en hérite / WorkerStartError derives from it
        log.info("copie pour le convertisseur, processus isolé en échec / converter copy: sandbox failure")
        raise PrepFailed from None
    meta = getattr(reply, "meta", None)
    if not isinstance(meta, dict):
        raise PrepFailed
    if meta.get("ok") is not True:
        error = meta.get("error")
        log.info("copie pour le convertisseur refusée / converter copy refused: %s%s", meta.get("code"),
                 f" type={error}" if isinstance(error, str) and error.isidentifier() else "")
        raise PrepRefused
    if meta.get("changed") is not True:
        return data, {}
    text = getattr(reply, "text", None)
    if not isinstance(text, str) or len(text) > _MAX_REPLY:
        raise PrepFailed
    try:
        out = base64.b64decode(text.encode("ascii"), validate=True)
    except (binascii.Error, ValueError, UnicodeError):
        raise PrepFailed from None
    if not out:
        raise PrepFailed
    counts = {k: int(v) for k in ("comments", "hidden_text")
              if type(v := meta.get(k)) is int and v > 0}
    return out, counts


__all__ = ["ROUTES", "TARGET", "PrepFailed", "PrepRefused", "for_converter", "prepare"]
