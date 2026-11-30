"""Outils de test du lot « core » : documents fictifs, faux analyseur / core test helpers: fictitious documents.

Toutes les données sont fictives (noms, numéros de test invalides ou de démonstration).
All data is fictitious (names, invalid or demonstration numbers).
"""

from __future__ import annotations

import io
import threading
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from gardien import taxonomy

# Lettre fictive : personne inventée, NIR et IBAN de démonstration / fictitious letter, demonstration numbers.
LETTER = (
    "# Demande de remboursement\n\n"
    "Je soussignée Mme Camille Dubreuil-Martin, née le 12/05/1985, NIR 1 85 05 78 006 084 91.\n"
    "Vous pouvez me joindre au 06 12 34 56 78 ou à camille.dubreuil@exemple.fr.\n\n"
    "## Situation\n\n"
    "Depuis mars, je suis suivie pour un diabète de type 1 et mon traitement n'est pas remboursé. "
    "Mon diabète m'empêche de travailler à temps plein.\n\n"
    "Je suis par ailleurs adhérente du syndicat de mon entreprise.\n\n"
    "## Coordonnées bancaires\n\n"
    "Merci de verser le remboursement sur le compte FR76 3000 6000 0112 3456 7890 189.\n\n"
    "Cordialement,\n\nCamille Dubreuil-Martin\n"
)
SECRET_WORDS = ("Dubreuil", "Camille", "camille.dubreuil@exemple.fr", "06 12 34 56 78", "1 85 05 78 006 084 91")


def use_tmp_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """GARDIEN_HOME = dossier temporaire : rien ne touche le vrai dossier / nothing touches the real data dir."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("GARDIEN_HOME", str(home))
    return home


def make_docx(title: str, paragraphs: list[str], rows: list[tuple[str, str]] | None = None) -> bytes:
    import docx

    d = docx.Document()
    d.core_properties.author = "Auteur Fictif"
    d.add_heading(title, level=1)
    for p in paragraphs:
        d.add_paragraph(p)
    if rows:
        table = d.add_table(rows=len(rows), cols=2)
        for i, (a, b) in enumerate(rows):
            table.rows[i].cells[0].text = a
            table.rows[i].cells[1].text = b
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _pdf_text(s: str) -> bytes:
    raw = s.encode("cp1252")
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def make_pdf(pages: list[list[str]]) -> bytes:
    """PDF minimal écrit à la main (Helvetica, une ligne par entrée) / minimal hand-written PDF."""
    objects: list[bytes] = []
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages)))
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    for i, lines in enumerate(pages):
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >>"
                       f" /Contents {5 + 2 * i} 0 R >>".encode())
        ops = [b"BT /F1 10 Tf 40 800 Td 13 TL"]
        ops += [b"(" + _pdf_text(line) + b") Tj T*" for line in lines]
        ops.append(b"ET")
        stream = b"\n".join(ops)
        objects.append(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for num, obj in enumerate(objects, 1):
        offsets.append(out.tell())
        out.write(f"{num} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        out.write(f"{off:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return out.getvalue()


def make_xlsx(rows: list[list[str]]) -> bytes:
    import xlsxwriter

    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True})
    ws = wb.add_worksheet("Liste")
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            ws.write_string(r, c, value)
    wb.close()
    return buf.getvalue()


def _cfb(streams: dict[str, bytes]) -> bytes:
    """Fichier composé (CFB v3, secteurs de 512 octets) dont la racine ne porte que des flux de moins de 4 096 octets,
    rangés dans le mini-flux. Assez pour un .msg minimal / compound file (CFB v3) whose root holds only small streams,
    stored in the mini stream. Enough for a minimal .msg."""
    import struct

    free, end, fatsect, nostream = 0xFFFFFFFF, 0xFFFFFFFE, 0xFFFFFFFD, 0xFFFFFFFF
    assert all(len(v) < 4096 for v in streams.values())
    # Ordre CFB des frères : longueur du nom, puis nom en majuscules / CFB sibling order: name length, then upper.
    names = sorted(streams, key=lambda n: (len(n), n.upper()))
    mini = bytearray()
    minifat: list[int] = []
    starts: dict[str, int] = {}
    for name in names:
        data = streams[name]
        count = max(1, -(-len(data) // 64))
        starts[name] = len(minifat)
        minifat += [len(minifat) + i + 1 for i in range(count - 1)] + [end]
        mini += data + bytes(count * 64 - len(data))
    entries = 1 + len(names)
    dir_sectors = -(-entries // 4)
    minifat_sectors = max(1, -(-len(minifat) // 128))
    mini_sectors = max(1, -(-len(mini) // 512))
    first_dir, first_minifat = 1, 1 + dir_sectors
    first_mini = first_minifat + minifat_sectors
    total = first_mini + mini_sectors
    assert total <= 128  # une seule page de FAT / a single FAT sector
    fat = [fatsect]
    for first, count in ((first_dir, dir_sectors), (first_minifat, minifat_sectors), (first_mini, mini_sectors)):
        fat += [first + i + 1 for i in range(count - 1)] + [end]
    fat += [free] * (128 - len(fat))

    def entry(name: str, kind: int, right: int, child: int, start: int, size: int) -> bytes:
        raw = name.encode("utf-16-le")
        return (raw + bytes(64 - len(raw)) + struct.pack("<HBB", len(raw) + 2 if name else 0, kind, 1)
                + struct.pack("<III", nostream, right, child) + bytes(16 + 4 + 16)
                + struct.pack("<II", start, size) + bytes(4))

    directory = entry("Root Entry", 5, nostream, 1 if names else nostream, first_mini, len(mini))
    for i, name in enumerate(names):
        right = i + 2 if i + 1 < len(names) else nostream  # chaîne vers la droite, triée / sorted right chain
        directory += entry(name, 2, right, nostream, starts[name], len(streams[name]))
    for _ in range(dir_sectors * 4 - entries):
        directory += entry("", 0, nostream, nostream, 0, 0)
    header = (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(16) + struct.pack("<HHHHH", 0x3E, 3, 0xFFFE, 9, 6)
              + bytes(6) + struct.pack("<IIIIIIIII", 0, 1, first_dir, 0, 4096, first_minifat, minifat_sectors, end,
                                       0)
              + struct.pack("<I", 0) + struct.pack("<I", free) * 108)
    minifat += [free] * (minifat_sectors * 128 - len(minifat))
    body = (struct.pack("<128I", *fat) + bytes(directory)
            + struct.pack(f"<{len(minifat)}I", *minifat) + bytes(mini) + bytes(mini_sectors * 512 - len(mini)))
    assert len(header) == 512 and len(body) == total * 512
    return header + body


def make_msg(subject: str, body: str) -> bytes:
    """Courriel Outlook (.msg) minimal : classe IPM.Note, objet et corps en UTF-16 / minimal Outlook message."""
    import struct

    strings = {0x001A: "IPM.Note", 0x0037: subject, 0x1000: body}
    streams = {f"__substg1.0_{pid:04X}001F": text.encode("utf-16-le") for pid, text in strings.items()}
    props = bytes(8) + struct.pack("<IIII", 0, 0, 0, 0) + bytes(8)  # en-tête du message / message header (32)
    for pid, text in strings.items():
        props += struct.pack("<HHI", 0x001F, pid, 6) + struct.pack("<II", len(text.encode("utf-16-le")) + 2, 0)
    streams["__properties_version1.0"] = props
    return _cfb(streams)


@dataclass
class FakeFinding:
    category: str
    level: str
    excerpt: str | None
    verified: bool
    reason: str
    source: str = "modele"


@dataclass
class FakeSectionAnalysis:
    section_id: str
    level: str
    findings: list[FakeFinding] = field(default_factory=list)
    ok: bool = True
    error: str | None = None
    duration_ms: int = 1


class FakeAnalyzer:
    """Analyseur de test : signale des mots connus, sans modèle / test analyser: flags known words, no model.

    `gate` permet de bloquer l'analyse (tests d'annulation) / `gate` can block the analysis (cancel tests).
    `rules` : (mot déclencheur, catégorie, extrait cité ou None pour le mot lui-même) / (trigger, category, quoted
    excerpt or None for the trigger itself). `fail_on` : lève une exception (texte) ; `soft_fail_on` : rend un résultat
    `ok=False` comme le vrai analyseur ; `fail_ids` : passages en échec (modifiable entre deux analyses).
    """

    RULES = (("diabète", "SANTE", None), ("syndicat", "SYNDICAT", None), ("dettes", "FINANCES", None))

    def __init__(self, *, available: bool = True, parallelism: int = 2, fail_on: str | None = None,
                 soft_fail_on: str | None = None, rules: tuple | None = None) -> None:
        self._available = available
        self._parallelism = parallelism
        self.fail_on = fail_on
        self.soft_fail_on = soft_fail_on
        self.fail_ids: set[str] = set()
        self.fail_all = False
        self.rules = tuple(rules) if rules is not None else self.RULES
        self.calls: list[str] = []
        self.gate = threading.Event()
        self.gate.set()
        self.started = threading.Event()  # au moins un passage commencé / at least one passage started
        self._lock = threading.Lock()

    def available(self) -> bool:
        return self._available

    @property
    def parallelism(self) -> int:
        return self._parallelism

    def analyze_section(self, section_id: str, text: str, *, cues: list[taxonomy.Cue]) -> FakeSectionAnalysis:
        with self._lock:
            self.calls.append(section_id)
        self.started.set()
        self.gate.wait(10)
        if self.fail_all or (self.fail_on and self.fail_on in text) or section_id in self.fail_ids:
            raise RuntimeError("panne simulée / simulated failure")
        if self.soft_fail_on and self.soft_fail_on in text:
            net = [FakeFinding(c.code, "faible", c.text, True, "Indice lexical", "indice") for c in cues]
            return FakeSectionAnalysis(section_id, "faible" if net else "aucun", net, ok=False, error="timeout")
        findings = []
        folded = taxonomy.fold(text)
        for word, code, quoted in self.rules:
            pos = folded.find(taxonomy.fold(word))
            if pos < 0:
                continue
            excerpt = text[pos:pos + len(word)] if quoted is None else quoted
            findings.append(FakeFinding(code, taxonomy.BY_CODE[code].level.code, excerpt, True,
                                        f"Le passage évoque la catégorie {code}."))
        level = taxonomy.policy_level([f.category for f in findings]).code
        return FakeSectionAnalysis(section_id, level, findings)

    def info(self) -> dict:
        return {"model": "olala-mini-q5",
                "model_sha256": "ed353d2632c406be9ca2022b35e4c13049d6f8f7390b1c1bb61d6a7d6b971860",
                "prompt_version": "risque-1.0", "taxonomy_version": taxonomy.TAXONOMY_VERSION,
                "fork_commit": "55c22dca0c987f247c21b427c3b3a09e1a28187f"}


# Clés exactes des interfaces TypeScript du §6 / exact keys of the §6 TypeScript interfaces.
SUMMARY_KEYS = {"id", "title", "kind", "source", "created_at", "updated_at", "size_bytes", "pages", "chars", "status",
                "risk", "identifiers_masked", "sensitive_sections", "pending_decisions", "original_available",
                "original_expires_at", "error", "progress", "analysis_state"}
DETAIL_KEYS = SUMMARY_KEYS | {"settings", "entities", "explain", "warnings", "dropped", "protected_markdown",
                              "final_markdown", "final_counts", "sections", "analysis",
                              "tabular",  # tabular : contrat C20 (tableur, sans vue « Original »)
                              "file_export", "export_title"}  # export dans le format du document (contrat §3)
FILE_EXPORT_KEYS = {"state", "ext", "layout", "removed", "reason", "text_docx", "text_pdf"}  # §3 et addendum A1
SECTION_KEYS = {"id", "index", "start", "end", "text", "heading", "page", "level", "analyzed", "ok", "findings",
                "decision", "recommended", "note", "decision_extended"}  # decision_extended : contrat C2b
FINDING_KEYS = {"category", "level", "excerpt", "verified", "reason", "source"}
ENTITY_KEYS = {"label", "count", "fr", "en"}
ANALYSIS_KEYS = {"state", "done", "total", "started_at", "finished_at", "duration_ms", "model", "prompt_version",
                 "failed", "missing", "cancelled", "error"}  # error : contrat C8 ({code, fr, en} ou None)
ANALYSIS_STATES = {"none", "queued", "running", "done", "partial", "error", "unavailable"}
