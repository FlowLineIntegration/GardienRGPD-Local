"""Word (.docx) en texte seul depuis le Markdown de Gardien / text-only Word file from Gardien's Markdown.

Toutes les données sont fictives. All data is fictitious.
"""

from __future__ import annotations

import io
import re
import time
import zipfile
from collections import Counter

import docx
import pytest
from lxml import etree

from _core_support import SECRET_WORDS
from gardien import wordexport
from gardien.wordexport import ListBlock, Para, Quote, Run, Table, WordExportError, inline_runs, parse

NNBSP = chr(0x202F)  # espace fine insécable / narrow no-break space
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
TAG_RE = re.compile(r"\[[A-Z][A-Z0-9_]*[A-Z0-9]_[1-9][0-9]{0,6}\]")

MD = (
    "<!-- page 1 -->\n\n"
    "# Courrier à [PERSONNE_1]\n\n"
    f"Objet{NNBSP}: demande n° [IDENTIFIANT_1], **urgent** et *important* — `code` \\*pas en italique\\*.\n"
    "Suite de la même ligne, [EMAIL_1].\n\n"
    "## Pièces\n\n"
    "- Justificatif de [PERSONNE_2]\n"
    "- Avis **2025**\n"
    "  - page 1 seulement\n\n"
    "3. Troisième relance de [PERSONNE_3]\n"
    "4. Quatrième relance\n\n"
    "> Citation de [PERSONNE_3].\n\n"
    "| Nom | Rôle | Courriel |\n"
    "| --- | :---: | ---: |\n"
    "| [PERSONNE_1] | Demandeur | [EMAIL_1] |\n"
    "| [PERSONNE_2] \\| bis | Conjoint | [EMAIL_2] |\n\n"
    "<!-- page 2 -->\n\n"
    "---\n\n"
    "Lien [site](https://exemple.fr/page) et image ![logo](x.png). Fin<br>ligne.\n\n"
    "<!-- page 3 -->\n\n"
    "```\nbloc de code\n  indenté\n```\n"
)
ALLOWED_PARTS = ["[Content_Types].xml", "_rels/.rels", "word/document.xml", "word/_rels/document.xml.rels",
                 "word/styles.xml", "word/numbering.xml", "word/settings.xml", "word/fontTable.xml",
                 "word/theme/theme1.xml"]


def _parts(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {name: z.read(name) for name in z.namelist()}


def _xml(data: bytes) -> etree._Element:
    return etree.fromstring(data, etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False))


def _texts(document: bytes) -> list[str]:
    """Texte de chaque paragraphe du corps (tableaux compris) / text of every body paragraph (tables included)."""
    root = _xml(document)
    return ["".join(t.text or "" for t in p.iter(f"{W}t")) for p in root.iter(f"{W}p")]


def test_headings_lists_tables_page_breaks_and_tags_are_kept() -> None:
    data = wordexport.build(MD, lang="fr")
    d = docx.Document(io.BytesIO(data))  # rouvert par python-docx / reopens with python-docx
    styles = [(p.style.name, p.text) for p in d.paragraphs if p.text]
    assert styles[0] == ("Heading 1", "Courrier à [PERSONNE_1]")
    assert ("Heading 2", "Pièces") in styles
    body = {text: style for style, text in styles}
    assert body[f"Objet{NNBSP}: demande n° [IDENTIFIANT_1], urgent et important — code *pas en italique*. Suite de "
                "la même ligne, [EMAIL_1]."] == "Normal"  # échappements retirés, lignes jointes / escapes removed
    assert body["Citation de [PERSONNE_3]."] == "Quote"
    assert body["Lien site (https://exemple.fr/page) et image [logo]. Fin\nligne."] == "Normal"
    assert body["bloc de code\n  indenté"] == "Normal"
    # Gras, italique, code / bold, italic, code.
    objet = next(p for p in d.paragraphs if p.text.startswith("Objet"))
    runs = {r.text: r for r in objet.runs}
    assert runs["urgent"].bold and runs["important"].italic and runs["code"].font.name == "Consolas"
    # Listes : vraie numérotation de Word, la liste numérotée commence à 3 / real Word numbering, starting at 3.
    root = _xml(_parts(data)["word/document.xml"])
    numbered = [p for p in root.iter(f"{W}p") if p.find(f"{W}pPr/{W}numPr") is not None]
    assert ["".join(t.text for t in p.iter(f"{W}t")) for p in numbered] == [
        "Justificatif de [PERSONNE_2]", "Avis 2025", "page 1 seulement", "Troisième relance de [PERSONNE_3]",
        "Quatrième relance"]
    levels = [p.find(f"{W}pPr/{W}numPr/{W}ilvl").get(f"{W}val") for p in numbered]
    assert levels == ["0", "0", "1", "0", "0"]
    numbering = _xml(_parts(data)["word/numbering.xml"])
    ordered_id = numbered[3].find(f"{W}pPr/{W}numPr/{W}numId").get(f"{W}val")
    num = next(n for n in numbering.iter(f"{W}num") if n.get(f"{W}numId") == ordered_id)
    assert num.find(f"{W}lvlOverride/{W}startOverride").get(f"{W}val") == "3"
    # Tableau : en-tête en gras et répété, alignements, barre échappée / table: bold repeated header, alignment.
    table = d.tables[0]
    assert [[c.text for c in row.cells] for row in table.rows] == [
        ["Nom", "Rôle", "Courriel"], ["[PERSONNE_1]", "Demandeur", "[EMAIL_1]"],
        ["[PERSONNE_2] | bis", "Conjoint", "[EMAIL_2]"]]
    assert all(r.bold for c in table.rows[0].cells for r in c.paragraphs[0].runs)
    tbl = root.find(f"{W}body/{W}tbl")
    assert tbl.find(f"{W}tr/{W}trPr/{W}tblHeader") is not None
    assert [p.get(f"{W}val") for p in tbl.iter(f"{W}jc")][:2] == ["center", "right"]
    assert all(tc[-1].tag == f"{W}p" for tc in tbl.iter(f"{W}tc"))  # chaque cellule finit par un paragraphe
    # Sauts de page : un par marque, sauf la première (pas de page blanche) / one per marker but the first.
    assert len([br for br in root.iter(f"{W}br") if br.get(f"{W}type") == "page"]) == 2
    # Balises intactes, chacune dans un seul nœud de texte / tags intact, each in a single text node.
    text = "\n".join(_texts(_parts(data)["word/document.xml"]))
    assert Counter(TAG_RE.findall(text)) == Counter(TAG_RE.findall(MD))
    assert all(TAG_RE.fullmatch(m) for t in root.iter(f"{W}t") for m in re.findall(r"\[[A-Z_0-9]+\]", t.text or ""))
    # Ni lien cliquable, ni image / no clickable link, no image.
    xml = _parts(data)["word/document.xml"]
    assert b"<w:hyperlink" not in xml and b"<w:drawing" not in xml and b"r:id=" not in xml


def test_package_keeps_only_the_listed_parts_and_is_deterministic() -> None:
    data = wordexport.build(MD, lang="fr")
    assert data == wordexport.build(MD, lang="fr")  # mêmes octets / same bytes
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        infos = z.infolist()
        assert [i.filename for i in infos] == ALLOWED_PARTS
        assert all(i.date_time == (1980, 1, 1, 0, 0, 0) for i in infos)
        assert z.testzip() is None
    parts = _parts(data)
    everything = b"".join(parts.values())
    for word in (b"python-docx", b"docProps", b"customXml", b"thumbnail", b"TargetMode", b"External",
                 b"rsid", b"docId", b"attachedTemplate", b"webSettings", b"stylesWithEffects", b"proofState"):
        assert word not in everything, word
    rels = _xml(parts["word/_rels/document.xml.rels"])
    targets = sorted(r.get("Target") for r in rels)
    assert targets == ["fontTable.xml", "numbering.xml", "settings.xml", "styles.xml", "theme/theme1.xml"]
    root_rels = _xml(parts["_rels/.rels"])
    assert [r.get("Target") for r in root_rels] == ["word/document.xml"]
    types = _xml(parts["[Content_Types].xml"])
    overridden = {o.get("PartName").lstrip("/") for o in types if o.get("PartName")}
    assert overridden == {p for p in ALLOWED_PARTS if p.startswith("word/") and not p.endswith(".rels")}
    settings = _xml(parts["word/settings.xml"])
    names = [etree.QName(c).localname for c in settings]
    assert names[:3] == ["zoom", "removePersonalInformation", "removeDateAndTime"]  # ordre du schéma / schema order


def test_language_and_a4_page() -> None:
    for lang, code in (("fr", "fr-FR"), ("en", "en-GB")):
        parts = _parts(wordexport.build("Texte de [PERSONNE_1].", lang=lang))
        styles = _xml(parts["word/styles.xml"])
        assert {el.get(f"{W}val") for el in styles.iter(f"{W}lang")} == {code}
        assert _xml(parts["word/settings.xml"]).find(f"{W}themeFontLang").get(f"{W}val") == code
        size = _xml(parts["word/document.xml"]).find(f"{W}body/{W}sectPr/{W}pgSz")
        assert (size.get(f"{W}w"), size.get(f"{W}h")) == ("11906", "16838")
    empty = docx.Document(io.BytesIO(wordexport.build("", lang="fr")))
    assert [p.text for p in empty.paragraphs] == [""]  # document vide valide / valid empty document


def test_reader_follows_the_window_rules() -> None:
    def shown(text: str) -> list[tuple[str, bool, bool, bool]]:
        return [(r.text if not r.br else "\n", r.bold, r.italic, r.code) for r in inline_runs(text)]

    assert shown("snake_case_name et 2 * 3 * 4") == [("snake_case_name et 2 * 3 * 4", False, False, False)]
    assert shown("2*3*4") == [("2", False, False, False), ("3", False, True, False), ("4", False, False, False)]
    assert shown("***tout*** fin") == [("tout", True, True, False), (" fin", False, False, False)]
    assert shown("**[PERSONNE_1]** né") == [("[PERSONNE_1]", True, False, False), (" né", False, False, False)]
    assert shown("a \\[PERSONNE_1\\] b") == [("a [PERSONNE_1] b", False, False, False)]
    assert shown("`[EMAIL_1]` x") == [("[EMAIL_1]", False, False, True), (" x", False, False, False)]
    assert shown("ligne\\\nsuite") == [("ligne", False, False, False), ("\n", False, False, False),
                                       ("suite", False, False, False)]
    assert shown("* pas une emphase *") == [("* pas une emphase *", False, False, False)]
    assert shown("&lt;img src=x>") == [("&lt;img src=x>", False, False, False)]  # montré tel quel / shown as is
    blocks = parse("1) un\n2) deux\n\n- a\n\n  suite de a\n- b\n\n> > imbriquée\n\n| a |\n| - |\n| 1 |")
    assert isinstance(blocks[0], ListBlock) and blocks[0].ordered and blocks[0].delim == ")"
    bullets = blocks[1]
    assert isinstance(bullets, ListBlock) and len(bullets.items) == 2 and len(bullets.items[0]) == 2
    assert isinstance(blocks[2], Quote) and isinstance(blocks[2].blocks[0], Quote)
    assert isinstance(blocks[3], Table) and blocks[3].rows == ((((Run("1"),),)),)
    assert isinstance(parse("#hashtag")[0], Para)


def test_hostile_markdown_stays_fast_and_valid() -> None:
    deep = ">" * 3000 + " fond\n\n" + "\n".join(" " * (2 * k) + "- niveau" for k in range(200))
    stars = "*a " * 60_000 + "fin"
    brackets = "[" * 50_000 + "](x" * 10_000
    ticks = "`a " * 40_000
    controls = "a\x00b\x0bc\x1fd\ud800e [PERSONNE_1]"
    started = time.perf_counter()
    for md in (deep, stars, brackets, ticks, controls, "|" * 5000 + "\n|-|\n|x|"):
        data = wordexport.build(md, lang="fr")
        docx.Document(io.BytesIO(data))
    assert time.perf_counter() - started < 30
    text = "".join(_texts(_parts(wordexport.build(controls, lang="fr"))["word/document.xml"]))
    assert text == f"a b c d{chr(0xFFFD)}e [PERSONNE_1]"  # contrôles en espace, demi-codet remplacé / replaced


def test_wide_tables_are_split_into_column_groups_word_accepts() -> None:
    header = "| " + " | ".join(f"C{k}" for k in range(70)) + " |"
    row = "| " + " | ".join(f"[PERSONNE_{k + 1}]" for k in range(70)) + " |"
    d = docx.Document(io.BytesIO(wordexport.build(f"{header}\n|{' --- |' * 70}\n{row}\n", lang="fr")))
    assert [len(t.columns) for t in d.tables] == [63, 7]  # Word : 63 colonnes au plus / at most 63 columns
    assert [c.text for t in d.tables for c in t.rows[1].cells] == [f"[PERSONNE_{k + 1}]" for k in range(70)]


def test_errors_are_bilingual_and_never_echo_the_text(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(wordexport, "MAX_CHARS", 10)
    with pytest.raises(WordExportError) as too_long:
        wordexport.build("Texte bien trop long de Camille Dubreuil", lang="fr")
    err = too_long.value
    assert err.code == "docx_export_failed" and err.http_status == 409
    assert err.fr == wordexport.TOO_LONG_FR and f"Word en texte seul{NNBSP}:" in err.fr and "Camille" not in str(err)
    monkeypatch.setattr(wordexport, "MAX_CHARS", 20_000_000)

    def broken(*_a, **_k):
        raise RuntimeError("Camille Dubreuil")  # un message d'erreur ne passe jamais / never passed on

    monkeypatch.setattr(docx, "Document", broken)
    with pytest.raises(WordExportError) as failed:
        wordexport.build("Texte", lang="fr")
    assert failed.value.fr == wordexport.FAILED_FR and failed.value.en == wordexport.FAILED_EN
    assert "Camille" not in str(failed.value) and failed.value.__cause__ is None
    assert "’" in wordexport.FAILED_FR and "'" not in wordexport.FAILED_FR


def test_word_file_holds_only_the_given_text() -> None:
    protected = ("# Demande de remboursement\n\nJe soussignée Mme [PERSONNE_1], née le [DATE_NAISSANCE_1], NIR "
                 "[NIR_1].\nVous pouvez me joindre au [TELEPHONE_1] ou à [EMAIL_1].\n")
    parts = _parts(wordexport.build(protected, lang="fr"))
    raw = b"".join(parts.values()).decode("utf-8", "replace")
    for word in SECRET_WORDS:
        assert word not in raw
    text = "\n".join(_texts(parts["word/document.xml"]))
    assert Counter(TAG_RE.findall(text)) == Counter(TAG_RE.findall(protected))
    assert "Je soussignée Mme [PERSONNE_1], née le [DATE_NAISSANCE_1], NIR [NIR_1]. Vous pouvez" in text
