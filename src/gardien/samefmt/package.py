"""Lecture sûre des paquets zip/XML et écriture déterministe / safe zip/XML reading and deterministic writing.

Ne s'exécute que dans le processus isolé (contrat §2.1). Les gardes sont celles du convertisseur : `SafeArchive` et
ses limites (`ZipLimits`), aucune DTD dans aucune entrée (`check_xml_prologs`), puis un analyseur lxml sans entités,
sans réseau, sans DTD, profondeur 256 au plus. Tout refus devient `SamefmtError("file_unreadable")`.
Runs in the isolated process only (contract §2.1). The guards are the converter's own: `SafeArchive` and its limits,
no DTD in any member, then an lxml parser without entities, network or DTD, depth 256 at most. Every refusal becomes
`SamefmtError("file_unreadable")`.
"""

from __future__ import annotations

import io
import posixpath
import zipfile
from collections.abc import Callable
from typing import Any

from lxml import etree

from .errors import SamefmtError

MAX_DEPTH = 256
CFB_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # paquet chiffré (OLE) / encrypted package (OLE container)
ZIP_SIGNATURE = b"PK\x03\x04"
FIXED_TIME = (1980, 1, 1, 0, 0, 0)

PR_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
RELS_CT = "application/vnd.openxmlformats-package.relationships+xml"

_PARSER_OPTIONS: dict[str, Any] = {
    "resolve_entities": False, "no_network": True, "load_dtd": False, "huge_tree": False,
    "remove_blank_text": False, "dtd_validation": False, "remove_comments": True, "remove_pis": True,
    "collect_ids": False}


def xml_parser() -> etree.XMLParser:
    """Analyseur lxml sûr (un par appel : un analyseur lxml n'est pas partagé entre fils) / safe lxml parser."""
    return etree.XMLParser(**_PARSER_OPTIONS)


def parse_xml(blob: bytes) -> etree._Element:
    """XML sûr : DOCTYPE refusé, profondeur bornée ; lève SamefmtError("file_unreadable") / safe XML."""
    try:
        root = etree.fromstring(blob, xml_parser())
    except (etree.XMLSyntaxError, ValueError, TypeError):
        raise SamefmtError("file_unreadable") from None
    if root is None:
        raise SamefmtError("file_unreadable")
    info = root.getroottree().docinfo
    if info.doctype or info.internalDTD is not None or info.externalDTD is not None:
        raise SamefmtError("file_unreadable")
    depth = 0
    for event, _el in etree.iterwalk(root, events=("start", "end")):
        depth += 1 if event == "start" else -1
        if depth > MAX_DEPTH:
            raise SamefmtError("file_unreadable")
    return root


def to_xml(root: etree._Element, *, standalone: bool | None = True) -> bytes:
    """Sérialisation sans mise en forme (jamais de « pretty print ») / serialisation, never pretty-printed."""
    if standalone is None:
        return etree.tostring(root, xml_declaration=True, encoding="UTF-8")
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=standalone)


class Package:
    """Paquet zip vérifié par les gardes du convertisseur, lectures bornées / zip package checked by the converter's
    guards, bounded reads."""

    def __init__(self, archive: Any) -> None:
        self._archive = archive

    @property
    def names(self) -> list[str]:
        return list(self._archive.names)

    def has(self, name: str) -> bool:
        return bool(self._archive.has(name))

    def info(self, name: str) -> zipfile.ZipInfo | None:
        return self._archive.info(name)

    def read(self, name: str) -> bytes | None:
        """Octets de l'entrée (nom insensible à la casse), ou None / member bytes (case-insensitive), or None."""
        try:
            return self._archive.read(name)
        except SamefmtError:
            raise
        except Exception:
            raise SamefmtError("file_unreadable") from None

    def xml(self, name: str) -> etree._Element | None:
        """Entrée XML analysée sûrement, ou None si absente / member parsed safely, or None when absent."""
        blob = self.read(name)
        return None if blob is None else parse_xml(blob)

    def content_type(self) -> Callable[[str], str | None]:
        """Type de contenu de chaque partie d'après [Content_Types].xml / content type of each part."""
        root = self.xml("[Content_Types].xml")
        defaults: dict[str, str] = {}
        overrides: dict[str, str] = {}
        if root is not None:
            for el in root.iter(f"{{{CT_NS}}}Default"):
                defaults[(el.get("Extension") or "").lower()] = el.get("ContentType") or ""
            for el in root.iter(f"{{{CT_NS}}}Override"):
                overrides[(el.get("PartName") or "").lstrip("/").lower()] = el.get("ContentType") or ""

        def ctype(part: str) -> str | None:
            name = part.lstrip("/").lower()
            return overrides.get(name) or defaults.get(name.rsplit(".", 1)[-1] if "." in name else "") or None

        return ctype


def open_package(data: bytes) -> Package:
    """Ouvre un paquet zip avec les gardes du convertisseur (limites, chemins, chiffrement, DTD) ; un conteneur OLE
    (paquet Office chiffré) est refusé. Lève SamefmtError("file_unreadable").
    Opens a zip package with the converter's guards; an OLE container (encrypted Office package) is refused."""
    if not isinstance(data, bytes | bytearray | memoryview):
        raise SamefmtError("file_unreadable")
    data = bytes(data)
    if data[:8] == CFB_SIGNATURE or data[:4] != ZIP_SIGNATURE:
        raise SamefmtError("file_unreadable")
    try:
        from gdprguardian.convert._archive import DEFAULT_LIMITS, SafeArchive

        archive = SafeArchive(data, DEFAULT_LIMITS)
        archive.check_xml_prologs()
    except SamefmtError:
        raise
    except Exception:  # DocumentError du convertisseur (corrompu, chiffré, malveillant) / converter refusals
        raise SamefmtError("file_unreadable") from None
    return Package(archive)


# --- OPC : relations et types de contenu / OPC: relationships and content types ----------------------------------

def rels_name(part: str) -> str:
    """« word/document.xml » → « word/_rels/document.xml.rels » ; « » → « _rels/.rels »."""
    if not part:
        return "_rels/.rels"
    directory, name = posixpath.split(part)
    return posixpath.join(directory, "_rels", name + ".rels")


def read_rels(pkg: Package, part: str) -> list[dict]:
    """Relations d'une partie (« » : le paquet) : {id, type, short, target, raw, external} ; cible résolue sans « / »
    initial / relationships of a part ("" for the package), target resolved without a leading slash."""
    root = pkg.xml(rels_name(part))
    out: list[dict] = []
    if root is None:
        return out
    base = posixpath.dirname(part)
    for el in root.iter(f"{{{PR_NS}}}Relationship"):
        external = el.get("TargetMode") == "External"
        raw = el.get("Target", "") or ""
        target = raw
        if not external:
            start = "/" if raw.startswith("/") else "/" + base
            target = posixpath.normpath(posixpath.join(start, raw)).lstrip("/")
        rtype = el.get("Type", "") or ""
        out.append({"id": el.get("Id") or "", "type": rtype, "short": rtype.rsplit("/", 1)[-1], "target": target,
                    "raw": raw, "external": external})
    return out


def rels_xml(part: str, rels: list[dict]) -> bytes:
    """Partie de relations régénérée (internes seulement, cibles relatives) / regenerated relationships part
    (internal ones only, relative targets). Une relation externe lève SamefmtError("file_structure")."""
    root = etree.Element(f"{{{PR_NS}}}Relationships", nsmap={None: PR_NS})
    base = posixpath.dirname(part)
    for rel in rels:
        if rel.get("external"):
            raise SamefmtError("file_structure")
        target = posixpath.relpath("/" + rel["target"], "/" + base) if part else rel["target"]
        etree.SubElement(root, f"{{{PR_NS}}}Relationship", Id=rel["id"], Type=rel["type"], Target=target)
    return to_xml(root)


def content_types_xml(parts: dict[str, str], defaults: dict[str, str] | None = None) -> bytes:
    """[Content_Types].xml régénéré : Default rels et xml (plus `defaults`), une Override par partie ; un type
    inconnu lève SamefmtError("file_structure") / regenerated content types, one Override per part."""
    root = etree.Element(f"{{{CT_NS}}}Types", nsmap={None: CT_NS})
    base = {"rels": RELS_CT, "xml": "application/xml", **(defaults or {})}
    for ext, ctype in sorted(base.items()):
        etree.SubElement(root, f"{{{CT_NS}}}Default", Extension=ext, ContentType=ctype)
    for part, ctype in sorted(parts.items()):
        if not ctype:
            raise SamefmtError("file_structure")
        etree.SubElement(root, f"{{{CT_NS}}}Override", PartName="/" + part.lstrip("/"), ContentType=ctype)
    return to_xml(root)


# --- Écriture / writing ------------------------------------------------------------------------------------------

def write_zip(entries: list[tuple[str, bytes, bool]]) -> bytes:
    """Zip déterministe : ordre donné (le « mimetype » ODF d'abord et stocké), date fixe 1980-01-01, deflate sauf
    `stored`. `entries` : (nom, octets, stored). Deterministic zip: given order, fixed 1980-01-01 time."""
    buf = io.BytesIO()
    seen: set[str] = set()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, blob, stored in entries:
            key = name.lower()
            if not name or key in seen or name.startswith("/") or "\\" in name or ".." in name.split("/"):
                raise SamefmtError("file_structure")
            seen.add(key)
            info = zipfile.ZipInfo(name, FIXED_TIME)
            info.create_system = 0
            info.external_attr = 0
            info.compress_type = zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED
            z.writestr(info, bytes(blob), compress_type=info.compress_type, compresslevel=None if stored else 6)
    return buf.getvalue()


def local_name(tag: Any) -> str:
    """Nom local d'une balise lxml (« » pour un commentaire) / local name of an lxml tag."""
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


__all__ = ["CFB_SIGNATURE", "CT_NS", "MAX_DEPTH", "PR_NS", "ZIP_SIGNATURE", "Package", "content_types_xml",
           "local_name", "open_package", "parse_xml", "read_rels", "rels_name", "rels_xml", "to_xml", "write_zip",
           "xml_parser"]
