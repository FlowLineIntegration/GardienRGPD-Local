"""Exports : texte (md, txt), Word et PDF en texte seul (docx, pdf), rapport imprimable (html) et données (json) /
exports: text, text-only Word and PDF, printable report, data. Le fichier dans le format du document (« file ») est
construit par `Pipeline.export` ; son nom vient de `file_name` / the same-format file ("file") is built by
`Pipeline.export`; its name comes from `file_name`. `EXPORT_FORMATS` est la seule liste des formats (pipeline, API).

Jamais l'original : le texte exporté est la version finale (ou protégée s'il n'y a aucune décision). Le rapport HTML
est autonome : CSS en ligne, polices GR Sans et GR Mono embarquées (licence OFL), aucun script, aucune ressource
externe, tout le contenu échappé. Le rapport n'en dit jamais plus que la version finale : un extrait ou un titre n'y
figure que s'il est encore en clair dans la version finale ; une raison, une note ou le titre du document qui répète
un texte masqué est retiré (ou remplacé par « document » pour le titre et les noms de fichier) ; pour un passage que
vous avez fait masquer, le titre, les raisons et les extraits écrits par le modèle sont retirés. Chaque retrait dit sa
vraie raison : un extrait n'est dit « masqué dans la version finale » que s'il n'y figure plus en clair ; un extrait
d'un passage masqué encore en clair est cité, avec cette mention.
Never the original: the exported text is the final version (or the protected one when there is no decision). The
HTML report is self-contained: inline CSS, embedded GR Sans / GR Mono fonts (OFL), no script, no external resource,
all content escaped. The report never says more than the final version: an excerpt or a heading appears only if it
is still in clear in the final version; a reason, a note or the document title repeating a masked text is withheld
(the title and file names become "document"); for a passage you had masked, its heading, reasons and model-written
excerpts are withheld. Every withholding states its true reason: an excerpt is called "masked in the final version"
only when it is no longer in clear there; an excerpt of a masked passage still in clear is quoted, and flagged.
"""

from __future__ import annotations

import base64
import functools
import html
import json
import re
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from . import APP_NAME, APP_NAME_EN, __version__, config, masking, pdfexport, taxonomy, wordexport

# Formats d'export, dans l'ordre : la seule liste (pipeline.py, server/app.py) / export formats, the single list.
EXPORT_FORMATS = ("md", "txt", "html", "json", "file", "docx", "pdf")
MIME = {"md": "text/markdown; charset=utf-8", "txt": "text/plain; charset=utf-8", "html": "text/html; charset=utf-8",
        "json": "application/json; charset=utf-8", "docx": wordexport.MIME, "pdf": pdfexport.MIME}
TAG_RE = re.compile(r"\[([A-Z][A-Z0-9_]*[A-Z0-9])_([1-9][0-9]{0,6})\]")
_PAGE_RE = re.compile(r"<!--\s*page\s+(\d{1,6})\s*-->", re.IGNORECASE)
_BAD_FILENAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
MASKED_DECISIONS = ("mask_excerpts", "mask_section")
NNBSP = chr(0x202F)  # espace fine insécable / narrow no-break space
NBSP = chr(0x00A0)  # espace insécable / no-break space

T: dict[str, dict[str, str]] = {
    "report": {"fr": "Rapport RGPD", "en": "GDPR report"},
    "subtitle": {"fr": "Évaluation réalisée sur cet ordinateur, sans connexion", "en": "Assessment made on this "
                 "computer, offline"},
    "document": {"fr": "Document", "en": "Document"},
    "kind": {"fr": "Format", "en": "Format"},
    "pages": {"fr": "Pages", "en": "Pages"},
    "chars": {"fr": "Caractères", "en": "Characters"},
    "added": {"fr": "Ajouté le", "en": "Added on"},
    "generated": {"fr": "Rapport établi le", "en": "Report made on"},
    "risk": {"fr": "Risque de sens", "en": "Meaning-based risk"},
    "not_assessed": {"fr": "Non évalué", "en": "Not assessed"},
    "identifiers": {"fr": "Identifiants masqués", "en": "Identifiers masked"},
    "sensitive": {"fr": "Passages signalés", "en": "Flagged passages"},
    "pending": {"fr": "Décisions en attente", "en": "Pending decisions"},
    "disclaimer_title": {"fr": "À lire d’abord", "en": "Read this first"},
    "disclaimer": {
        "fr": "Première barrière, pas une certification. Le premier niveau masque des identifiants directs selon des "
              f"règles vérifiables{NNBSP}; le second niveau est une évaluation indicative par un modèle local, "
              "qui peut se tromper dans les deux sens. Vous restez responsable du document que vous partagez.",
        "en": "A first barrier, not a certification. The first level masks direct identifiers with verifiable "
              "rules; the second level is an indicative assessment by a local model, which can be wrong both ways. "
              "You remain responsible for the document you share."},
    "s1": {"fr": "1. Identifiants masqués (premier niveau)", "en": "1. Identifiers masked (first level)"},
    # W2 : pseudonymisation, jamais « anonyme » ni « irréversible » / pseudonymisation, never "anonymous".
    "s1_intro": {"fr": f"Le moteur GDPRGuardian a remplacé chaque identifiant direct par une balise{NNBSP}; une même "
                       "valeur garde la même balise dans tout le document. Le texte produit ne contient aucune table "
                       f"de correspondance. C’est une pseudonymisation, pas une anonymisation{NNBSP}: des détails du "
                       "contexte peuvent encore permettre de reconnaître une personne, traitez donc ce texte comme des "
                       "données personnelles.",
                 "en": "The GDPRGuardian engine replaced each direct identifier with a tag; the same value keeps the "
                       "same tag throughout the document. The produced text contains no correspondence table. This "
                       "is pseudonymisation, not anonymisation: contextual details may still let someone recognise "
                       "a person, so treat this text as personal data."},
    "s1_original_kept": {"fr": "L’original reste chiffré sur cet ordinateur pendant la durée de conservation "
                               "choisie{until}, puis il est effacé.",
                         "en": "The original stays encrypted on this computer for the chosen retention period"
                               "{until}, then it is erased."},
    "s1_original_until": {"fr": " (jusqu’au {date})", "en": " (until {date})"},
    "s1_original_not_kept": {"fr": "L’application ne garde pas l’original de ce document.",
                             "en": "The application does not keep the original of this document."},
    "tag": {"fr": "Balise", "en": "Tag"},
    "what": {"fr": "Ce que c’est", "en": "What it is"},
    "count": {"fr": "Nombre", "en": "Count"},
    "no_identifiers": {"fr": "Aucun identifiant direct repéré.", "en": "No direct identifier found."},
    "left_in_clear": {"fr": "Laissés en clair par le mode choisi", "en": "Left in clear by the chosen mode"},
    "kept": {"fr": "Gardés par la règle de l’entreprise", "en": "Kept by the company rule"},
    "s2": {"fr": "2. Passages sensibles par leur sens (second niveau)",
           "en": "2. Passages sensitive by their meaning (second level)"},
    "s2_intro": {"fr": "Un modèle local (Olala mini) a lu la version protégée, passage par passage, et signalé les "
                       "informations sensibles d’une liste fermée de 15 catégories. Le niveau vient d’une règle "
                       "publique, jamais du modèle.",
                 "en": "A local model (Olala mini) read the protected version, passage by passage, and flagged "
                       "sensitive information from a closed list of 15 categories. The level comes from a public "
                       "rule, never from the model."},
    "withheld_note": {"fr": f"Les extraits cités viennent de la version protégée{NNBSP}; ce que vos décisions "
                            "masquent dans la version finale est retiré de ce rapport.",
                      "en": "Quoted excerpts come from the protected version; whatever your decisions mask in the "
                            "final version is withheld from this report."},
    "no_findings": {"fr": "Aucun passage sensible n’a été repéré. Cela ne prouve pas l’absence de risque.",
                    "en": "No sensitive passage was found. This does not prove there is no risk."},
    "not_analyzed": {"fr": f"Analyse du sens non réalisée{NNBSP}: seuls les indices lexicaux (mots repères) sont "
                           "montrés.",
                     "en": "Meaning analysis not done: only lexical cues (marker words) are shown."},
    "partial": {"fr": f"Analyse du sens partielle{NNBSP}: " "{failed} passage(s) en échec et {missing} non lu(s) par "
                      "le modèle n’ont que leurs indices lexicaux (mots repères). Le niveau affiché est un minimum.",
                "en": "Partial meaning analysis: {failed} failed passage(s) and {missing} passage(s) not read by the "
                      "model only have their lexical cues (marker words). The level shown is a minimum."},
    "partial_short": {"fr": f"analyse partielle{NNBSP}: au moins ce niveau",
                      "en": "partial analysis: at least this level"},
    "passage": {"fr": "Passage", "en": "Passage"},
    "page": {"fr": "page", "en": "page"},
    # Référence juridique ou critère de la CNIL d'une catégorie : pas une « base légale » du traitement (art. 6).
    # A category's legal reference or CNIL criterion: not a "legal basis" for processing (Art. 6).
    "legal": {"fr": "Référence", "en": "Reference"},
    "level": {"fr": "Niveau", "en": "Level"},
    "excerpt": {"fr": "Extrait", "en": "Excerpt"},
    "reason": {"fr": "Pourquoi", "en": "Why"},
    "source_modele": {"fr": "Modèle local", "en": "Local model"},
    "source_indice": {"fr": "Indice lexical", "en": "Lexical cue"},
    "unverified": {"fr": f"Extrait non retrouvé dans le texte{NNBSP}: seul le masquage du passage est possible.",
                   "en": "Excerpt not found in the text: only masking the passage is possible."},
    # Raison vraie de chaque retrait (`*_withheld_why`) / the true reason of each withholding.
    "withheld": {"fr": f"Retiré du rapport{NNBSP}: masqué dans la version finale.",  # « masked »
                 "en": "Withheld from the report: masked in the final version."},
    "withheld_repeats": {"fr": f"Retiré du rapport{NNBSP}: répète un texte masqué dans la version finale.",
                         "en": "Withheld from the report: it repeats a text masked in the final version."},
    "withheld_decided": {"fr": f"Retiré du rapport{NNBSP}: ce passage fait l’objet d’une décision de masquage.",
                         "en": "Withheld from the report: this passage has a masking decision."},
    "still_in_clear": {"fr": "Encore en clair dans la version finale, malgré la décision de masquage.",
                       "en": "Still in clear in the final version, despite the masking decision."},
    "neutral_title": {"fr": "document", "en": "document"},
    "analysis_failed": {"fr": f"Analyse impossible pour ce passage{NNBSP}: indices lexicaux seulement.",
                        "en": "Analysis failed for this passage: lexical cues only."},
    "decision": {"fr": "Décision", "en": "Decision"},
    "recommended": {"fr": "Recommandé", "en": "Recommended"},
    "note": {"fr": "Note", "en": "Note"},
    "s3": {"fr": "3. Version finale", "en": "3. Final version"},
    "final_none": {"fr": f"Aucune décision prise{NNBSP}: la version exportée est la version protégée.",
                   "en": "No decision made: the exported version is the protected one."},
    "final_counts": {"fr": "Balises ajoutées par vos décisions", "en": "Tags added by your decisions"},
    "final_nothing": {"fr": "Vos décisions n’ont rien masqué de plus.", "en": "Your decisions masked nothing more."},
    "s4": {"fr": "4. Réglages de protection", "en": "4. Protection settings"},
    "mode": {"fr": "Mode", "en": "Mode"},
    "countries": {"fr": "Pays", "en": "Countries"},
    "disabled": {"fr": "Catégories laissées en clair", "en": "Categories left in clear"},
    "lists": {"fr": "Vos listes", "en": "Your lists"},
    "lists_value": {"fr": "{a} mot(s) toujours masqué(s), {n} jamais masqué(s) — non reproduits ici",
                    "en": "{a} word(s) always masked, {n} never masked — not reproduced here"},
    "none": {"fr": "aucune", "en": "none"},
    "s5": {"fr": "5. Traçabilité", "en": "5. Traceability"},
    "app": {"fr": "Application", "en": "Application"},
    "engine": {"fr": "Moteur du premier niveau", "en": "First-level engine"},
    "native": {"fr": "Cœur natif (Rust)", "en": "Native core (Rust)"},
    "model": {"fr": "Modèle local", "en": "Local model"},
    "model_sha": {"fr": "Empreinte SHA-256 du modèle", "en": "Model SHA-256"},
    "fork": {"fr": "Moteur llama.cpp (fork d’OVHai), commit", "en": "llama.cpp engine (OVHai fork), commit"},
    "prompt": {"fr": "Version des consignes", "en": "Prompt version"},
    "taxonomy": {"fr": "Version de la taxonomie", "en": "Taxonomy version"},
    "analysis": {"fr": "Analyse", "en": "Analysis"},
    "yes": {"fr": "oui", "en": "yes"},
    "no": {"fr": "non", "en": "no"},
    "unknown": {"fr": "—", "en": "—"},
    "warnings": {"fr": "Avertissements", "en": "Warnings"},
    "residual_title": {"fr": "Risque résiduel", "en": "Residual risk"},
    "residual": {
        "fr": "Un document protégé peut encore permettre de reconnaître une personne par recoupement (fonction "
              "rare, lieu, date, événement) ou par une information que ni le moteur ni le modèle n’ont vue. Relisez "
              f"la version finale avant de la partager{NNBSP}; en cas de doute, ne la diffusez pas.",
        "en": "A protected document may still let someone recognise a person by cross-checking (rare job, place, "
              "date, event) or through information neither the engine nor the model saw. Read the final version "
              "again before sharing it; if in doubt, do not share it."},
    "footer": {"fr": "Produit sur cet ordinateur, sans connexion à Internet. Ce rapport ne contient ni le document "
                     "d’origine ni les valeurs masquées.",
               "en": "Made on this computer, without any Internet connection. This report contains neither the "
                     "original document nor the masked values."},
    "file_protected": {"fr": "version protégée", "en": "protected version"},
    "file_final": {"fr": "version finale", "en": "final version"},
    "file_report": {"fr": "rapport RGPD", "en": "GDPR report"},
}
DECISION_LABELS = {
    "mask_excerpts": {"fr": "Masquer l’extrait", "en": "Mask the excerpt"},
    "mask_section": {"fr": "Masquer le passage", "en": "Mask the passage"},
    "keep": {"fr": "Garder", "en": "Keep"},
    "pending": {"fr": "En attente", "en": "Pending"},
}
MODE_LABELS = {
    "fort": {"fr": "Fort — tout ce que le moteur sait masquer", "en": "Strong — everything the engine can mask"},
    "essentiel": {"fr": "Essentiel — ce qu’une règle ou un format prouve", "en": "Essential — what a rule or a "
                  "format proves"},
    "personnalise": {"fr": "Personnalisé — fort, moins des catégories choisies", "en": "Custom — strong, minus "
                     "chosen categories"},
}
STATE_LABELS = {
    "none": {"fr": "non lancée", "en": "not started"},
    "queued": {"fr": "en file d’attente", "en": "queued"},
    "running": {"fr": "en cours", "en": "running"},
    "done": {"fr": "terminée", "en": "done"},
    "partial": {"fr": "partielle", "en": "partial"},
    "error": {"fr": "en échec", "en": "failed"},
    "unavailable": {"fr": "IA locale non installée", "en": "local AI not installed"},
}
_RISK_ICON = {  # icônes en ligne (pas de couleur seule) / inline icons (never colour alone)
    "aucun": '<path d="M5 12.5l4.2 4.2L19 7" />',
    "faible": '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v6M12 7.6v.1"/>',
    "moyen": '<path d="M12 3.5L21.5 20h-19z"/><path d="M12 10v4.5M12 17.2v.1"/>',
    "eleve": '<path d="M8.2 3h7.6L21 8.2v7.6L15.8 21H8.2L3 15.8V8.2z"/><path d="M12 7.5v6M12 16.4v.1"/>',
}
LOGO = ('<svg class="logo" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 4H4v16h3M17 4h3v16h-3" fill="none" '
        'stroke="currentColor" stroke-width="2.2"/><rect x="7.5" y="10" width="9" height="4" fill="#c23c00"/></svg>')


def french_typography(text: str) -> str:
    """Espace fine insécable avant « : ; ! ? » et à l'intérieur des guillemets / narrow no-break space before
    ": ; ! ?" and inside French quotes (les textes source gardent des espaces simples, lisibles / sources keep plain
    spaces, readable)."""
    text = re.sub(r" ([:;!?»])", NNBSP + r"\1", text)
    return text.replace("« ", "«" + NNBSP)


def warning_text(warning: Any, lang: str) -> str:
    """Avertissement dans la seule langue du rapport (C20) : un texte « fr / en » est coupé au premier « / » (la
    convention de `settings.describe_error`), le côté français en typographie française ; un texte sans « / » est
    rendu entier. A warning in the report's language only: "fr / en" is split at the first " / "; a warning
    without it is kept whole."""
    text = str(warning).strip()
    fr, sep, en = text.partition(" / ")
    fr, en = fr.strip(), en.strip()
    if not (sep and fr and en):
        return french_typography(text) if lang == "fr" else text
    return french_typography(fr) if lang == "fr" else en


def _t(key: str, lang: str) -> str:
    entry = T[key]
    if lang == "fr":
        return french_typography(entry["fr"])
    return entry.get(lang) or entry["fr"]


def _e(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _sep(lang: str) -> str:
    """« Libellé : valeur » (espace fine insécable en français) / "Label: value"."""
    return NNBSP + ": " if lang == "fr" else ": "


def _decision_label(decision: str | None, lang: str) -> str:
    return DECISION_LABELS.get(decision or "pending", DECISION_LABELS["pending"])[lang]


def _tags_html(text: str) -> str:
    """Texte échappé, balises en puces / escaped text, tags as chips (les balises ne contiennent rien à échapper)."""
    return TAG_RE.sub(lambda m: f'<span class="tag">{m.group(0)}</span>', _e(text))


def _fmt_date(value: str | None, lang: str) -> str:
    if not value:
        return _t("unknown", lang)
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone()
    except ValueError:
        return str(value)
    return moment.strftime("%d/%m/%Y %H:%M") if lang == "fr" else moment.strftime("%Y-%m-%d %H:%M")


def _fmt_day(value: str | None, lang: str) -> str | None:
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone()
    except ValueError:
        return None
    return moment.strftime("%d/%m/%Y") if lang == "fr" else moment.strftime("%Y-%m-%d")


def _original_sentence(doc: dict, lang: str) -> str:
    """Ce qui reste de l'original sur l'ordinateur (état réel du document) / what remains of the original on the
    computer (the document's real state)."""
    if not doc.get("original_available"):
        return _t("s1_original_not_kept", lang)
    day = _fmt_day(doc.get("original_expires_at"), lang)
    until = _t("s1_original_until", lang).format(date=day) if day else ""
    return _t("s1_original_kept", lang).format(until=until)


def _fmt_int(value: Any, lang: str) -> str:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return _t("unknown", lang)
    text = f"{number:,}"
    return text.replace(",", NNBSP) if lang == "fr" else text


def _level_label(level: str | None, lang: str) -> str:
    if level not in taxonomy.LEVEL_LABELS:
        return _t("not_assessed", lang)
    return taxonomy.LEVEL_LABELS[level][lang if lang in ("fr", "en") else "fr"]


def _risk_badge(level: str | None, lang: str) -> str:
    cls = level if level in _RISK_ICON else "na"
    icon = _RISK_ICON.get(level or "", '<circle cx="12" cy="12" r="8.5"/>')
    return (f'<span class="badge r-{cls}"><svg viewBox="0 0 24 24" aria-hidden="true">{icon}</svg>'
            f"{_e(_level_label(level, lang))}</span>")


# Références en anglais (la taxonomie ne les donne qu'en français) / legal references in English (French-only
# upstream). Ce sont des références (article, considérant, critère de la CNIL), pas des bases légales du traitement.
# These are references (article, recital, CNIL criterion), not legal bases for processing.
_LEGAL_EN = {
    "RGPD art. 9": "GDPR Art. 9",
    "RGPD art. 10": "GDPR Art. 10",
    "RGPD considérant 26": "GDPR Recital 26",
    "RGPD considérant 38": "GDPR Recital 38",
    f"CNIL{NNBSP}: donnée hautement personnelle": "CNIL: highly personal data",
    f"CNIL{NNBSP}: personne vulnérable": "CNIL: vulnerable person",
    f"CNIL{NNBSP}: évaluation de la personne": "CNIL: assessment of the person",
    f"CNIL{NNBSP}: vie privée": "CNIL: privacy",
}


def _category(code: str, lang: str) -> tuple[str, str]:
    cat = taxonomy.BY_CODE.get(code)
    if cat is None:
        return code, ""
    if lang == "fr":
        return cat.label_fr, french_typography(cat.legal)
    return cat.label_en, _LEGAL_EN.get(cat.legal, cat.legal)


def safe_filename(title: str, suffix: str) -> str:
    """Nom de fichier valide sous Windows, tiré du titre masqué / Windows-valid file name from the masked title."""
    stem = str(title or "document")
    if "." in stem:
        head, _dot, ext = stem.rpartition(".")
        if head and re.fullmatch(r"[A-Za-z0-9]{1,10}", ext):
            stem = head
    stem = _BAD_FILENAME.sub("_", stem).strip(" ._") or "document"
    return f"{stem[:120]}{suffix}"


@functools.cache
def _font_css() -> str:
    """Polices de l'interface en base64 (OFL), sinon pile système / UI fonts as base64 (OFL), else system stack."""
    candidates = [config.web_dir() / "fonts", config.bundle_dir() / "frontend" / "public" / "fonts"]
    rules = []
    for family, name, weight in (("GR Sans", "gr-sans.woff2", "400 600"), ("GR Mono", "gr-mono.woff2", "400")):
        for folder in candidates:
            path: Path = folder / name
            try:
                data = path.read_bytes()
            except OSError:
                continue
            if data[:4] != b"wOF2":
                continue
            b64 = base64.b64encode(data).decode("ascii")
            rules.append(f"@font-face{{font-family:'{family}';src:url(data:font/woff2;base64,{b64}) format('woff2');"
                         f"font-weight:{weight};font-style:normal;font-display:swap}}")
            break
    return "\n".join(rules)


_CSS = """
:root{--ink:#0e1116;--ink2:#3c434c;--mu:#4a5059;--line:#dde0e5;--well:#fbfbfc;--bg:#f3f4f6;--sig:#c23c00;
--tint:#fff0e6;--n-t:#1b5e20;--n-b:#e8f5e9;--n-s:#2e7d32;--l-t:#0b4f8a;--l-b:#e6f0fa;--l-s:#1565c0;
--m-t:#7a4100;--m-b:#fcefc2;--m-s:#9a5a00;--h-t:#9b1c14;--h-b:#fdeceb;--h-s:#b3261e}
*{box-sizing:border-box}
html{-webkit-print-color-adjust:exact;print-color-adjust:exact}
body{margin:0;background:var(--bg);color:var(--ink);font:10.5pt/1.55 'GR Sans','Segoe UI',system-ui,-apple-system,
'Helvetica Neue',Arial,sans-serif;font-feature-settings:"kern","liga"}
.sheet{max-width:210mm;margin:12mm auto;background:#fff;padding:16mm 15mm 14mm;border:1px solid var(--line)}
header.top{display:flex;align-items:flex-start;justify-content:space-between;gap:12mm;
border-bottom:2px solid var(--ink);padding-bottom:5mm;margin-bottom:6mm}
.brand{display:flex;align-items:center;gap:3mm;font-weight:600;letter-spacing:.01em}
.logo{width:9mm;height:9mm;color:var(--ink)}
.brand small{display:block;font-weight:400;color:var(--mu);font-size:8.5pt}
h1{font-size:20pt;line-height:1.2;margin:0 0 1mm;font-weight:600;letter-spacing:-.01em}
.doc-title{font-size:12.5pt;margin:0;color:var(--ink2);word-break:break-word}
h2{font-size:13pt;margin:9mm 0 3mm;padding-top:2mm;border-top:1px solid var(--line);font-weight:600;
break-after:avoid;page-break-after:avoid}
h3{font-size:10.5pt;margin:0;font-weight:600}
p{margin:0 0 2.5mm}
.mu{color:var(--mu)}
.meta{display:grid;grid-template-columns:auto 1fr;gap:.6mm 5mm;margin:0;font-size:9.5pt}
.meta dt{color:var(--mu)}.meta dd{margin:0}
.tiles{display:grid;grid-template-columns:repeat(4,1fr);gap:3mm;margin:5mm 0}
.tile{border:1px solid var(--line);padding:3mm 3.5mm;background:var(--well)}
.tile .k{font-size:8.5pt;color:var(--mu);display:block;margin-bottom:1mm}
.tile .v{font-size:15pt;font-weight:600;line-height:1.2}
.notice{border:1px solid var(--line);border-left:6px solid var(--sig);background:var(--tint);padding:3mm 4mm;
margin:4mm 0;break-inside:avoid}
.notice h3{margin-bottom:1mm}
.residual{border-left-color:var(--ink)}
table{border-collapse:collapse;width:100%;font-size:9.5pt;margin:2mm 0 3mm}
th{text-align:left;font-weight:600;color:var(--ink2);border-bottom:1.5px solid var(--ink);padding:1.4mm 2mm}
td{border-bottom:1px solid var(--line);padding:1.4mm 2mm;vertical-align:top}
td.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
table.kv th{width:34%;border-bottom:1px solid var(--line);vertical-align:top}
table.kv td.mono{font-size:.8em}
tr{break-inside:avoid}
.tag{font-family:'GR Mono',Consolas,'Cascadia Mono',monospace;font-size:.88em;color:var(--sig);background:var(--tint);
border:1px solid #f3c7ab;padding:0 .3em;white-space:nowrap}
code,.mono{font-family:'GR Mono',Consolas,'Cascadia Mono',monospace;font-size:.88em;word-break:break-all}
.badge{display:inline-flex;align-items:center;gap:1.2mm;font-weight:600;font-size:9pt;padding:.4mm 2mm .4mm 1.4mm;
border:1px solid currentColor;white-space:nowrap}
.badge svg{width:3.6mm;height:3.6mm;fill:none;stroke:currentColor;stroke-width:2.2;stroke-linecap:round;
stroke-linejoin:round}
.r-aucun{color:var(--n-t);background:var(--n-b)}.r-faible{color:var(--l-t);background:var(--l-b)}
.r-moyen{color:var(--m-t);background:var(--m-b)}.r-eleve{color:var(--h-t);background:var(--h-b)}
.r-na{color:var(--mu);background:var(--well)}
.card{border:1px solid var(--line);border-left:6px solid var(--line);padding:3mm 4mm;margin:0 0 3mm;
break-inside:avoid;page-break-inside:avoid}
.card.l-aucun{border-left-color:var(--n-s)}.card.l-faible{border-left-color:var(--l-s)}
.card.l-moyen{border-left-color:var(--m-s)}.card.l-eleve{border-left-color:var(--h-s)}
.card-head{display:flex;justify-content:space-between;align-items:center;gap:3mm;margin-bottom:2mm}
.finding{border-top:1px dashed var(--line);padding-top:2mm;margin-top:2mm}
.finding:first-of-type{border-top:0;padding-top:0;margin-top:0}
.cat{font-weight:600}.legal{color:var(--mu);font-size:9pt}
blockquote{margin:1.5mm 0;padding:1.5mm 3mm;border-left:3px solid var(--sig);background:var(--well);
font-size:9.5pt;word-break:break-word}
.decision{margin-top:2mm;font-size:9.5pt}
.decision b{font-weight:600}
ul.plain{margin:0 0 3mm;padding-left:5mm}
footer{margin-top:9mm;padding-top:3mm;border-top:1px solid var(--line);font-size:8.5pt;color:var(--mu)}
@page{size:A4;margin:16mm 15mm 18mm;
@bottom-left{content:"Gardien RGPD Local";font:8pt 'GR Sans',sans-serif;color:#4a5059}
@bottom-right{content:counter(page) " / " counter(pages);font:8pt 'GR Sans',sans-serif;color:#4a5059}}
@media print{body{background:#fff}.sheet{margin:0;padding:0;border:0;max-width:none}}
@media screen and (max-width:640px){.sheet{margin:0;padding:6mm 4mm;border:0}.tiles{grid-template-columns:1fr 1fr}
header.top{flex-direction:column;gap:3mm}}
"""


def _versions_rows(doc: dict, lang: str) -> list[tuple[str, str]]:
    v = doc.get("versions") or {}
    analysis = doc.get("analysis") or {}
    sha = v.get("model_sha256")
    rows = [
        (_t("app", lang), f"{APP_NAME if lang == 'fr' else APP_NAME_EN} {v.get('app') or __version__}"),
        (_t("engine", lang), f"GDPRGuardian {v.get('gdprguardian') or '?'}"),
        (_t("native", lang), _t("yes", lang) if v.get("native") else _t("no", lang)),
        (_t("model", lang), str(v.get("model_file") or v.get("model") or analysis.get("model")
                                or _t("unknown", lang))),
        (_t("model_sha", lang), str(sha) if sha else _t("unknown", lang)),
        (_t("fork", lang), str(v.get("fork_commit") or config.LLAMA_FORK_COMMIT)),
        (_t("prompt", lang), str(v.get("prompt_version") or analysis.get("prompt_version") or _t("unknown", lang))),
        (_t("taxonomy", lang), str(v.get("taxonomy_version") or taxonomy.TAXONOMY_VERSION)),
    ]
    state = str(analysis.get("state") or "none")
    label = STATE_LABELS.get(state, STATE_LABELS["none"])[lang if lang in ("fr", "en") else "fr"]
    detail = label
    if analysis.get("total"):
        detail += f" — {analysis.get('done', 0)}/{analysis.get('total')}"
    if state == "partial":
        detail += (f" — {int(analysis.get('failed') or 0)} en échec, {int(analysis.get('missing') or 0)} non lu(s)"
                   if lang == "fr" else
                   f" — {int(analysis.get('failed') or 0)} failed, {int(analysis.get('missing') or 0)} not read")
    if analysis.get("duration_ms") is not None:
        seconds = f"{int(analysis['duration_ms']) / 1000:.1f}"
        detail += f" — {seconds.replace('.', ',') if lang == 'fr' else seconds}{NBSP}s"
    if analysis.get("finished_at"):
        detail += f" — {_fmt_date(analysis.get('finished_at'), lang)}"
    rows.append((_t("analysis", lang), detail))
    return rows


def _flagged(sections: list[dict]) -> list[dict]:
    return [s for s in sections if s.get("findings") or s.get("level") in ("faible", "moyen", "eleve")]


class Disclosure:
    """Ce que le rapport peut répéter : jamais plus que la version exportée / what the report may repeat.

    Sans version finale (aucune décision), le texte exporté est la version protégée : tout extrait en vient. Avec une
    version finale : un texte cité du document (extrait vérifié, titre de passage) n'est répété que s'il y figure
    encore en clair ; un texte libre (raison, note, titre du document, extrait non retrouvé) est retiré s'il contient
    une valeur masquée (instantanés des décisions `masked_values`, extraits et titres absents de la version finale).
    Without a final version the exported text is the protected one. With one: a quoted text (verified excerpt,
    heading) is repeated only if still in clear in it; a free text (reason, note, document title, unlocated excerpt)
    is withheld when it contains a masked value.

    Les valeurs masquées (`values`) sont calculées à la première demande, et la version finale n'est repliée qu'à la
    première recherche : le titre seul (`title`, pour une liste de documents) ne la replie que s'il contient un texte
    cité du document. Masked values are computed on first use and the final version is folded on first search only:
    the title alone (`title`, for a document list) folds it only when it contains a quoted text of the document.
    """

    def __init__(self, doc: dict, *, load_final: Callable[[], str] | None = None) -> None:
        """`load_final` : le document a une version finale, lue à la première recherche seulement (au lieu de
        `final_markdown`) / the document has a final version, read on first search only."""
        final = doc.get("final_markdown")
        self.active = isinstance(final, str) or load_final is not None
        self._final: str | Callable[[], str] = final if isinstance(final, str) else (load_final or "")
        self._index: masking.TextIndex | None = None
        self._seen: dict[str, bool] = {}
        # Instantanés des décisions : toujours masqués / decision snapshots: always masked.
        self._masked = {str(v) for v in doc.get("masked_values") or [] if isinstance(v, str) and v.strip()}
        # Textes cités du document (extraits vérifiés, titres de passage) : masqués s'ils manquent en clair dans la
        # version finale / quoted document texts (verified excerpts, headings): masked when not in clear in it.
        self._quoted: list[str] = []
        if self.active:
            for s in doc.get("sections") or []:
                for f in s.get("findings") or []:
                    excerpt = f.get("excerpt")
                    if f.get("verified") and isinstance(excerpt, str) and excerpt.strip():
                        self._quoted.append(excerpt)
                heading = s.get("heading")
                if isinstance(heading, str) and heading.strip():
                    self._quoted.append(heading)
        self._values: list[str] | None = None

    @property
    def values(self) -> list[str]:
        """Textes masqués que le rapport ne répète jamais, du plus long au plus court / masked texts the report never
        repeats, longest first."""
        if self._values is None:
            values = set(self._masked)
            if self.active:
                values.update(q for q in self._quoted if not self.in_clear(q))
            self._values = sorted(values, key=lambda v: (-len(v), v))
        return self._values

    def in_clear(self, text: str | None) -> bool:
        """Texte du document encore en clair dans la version exportée / document text still in clear when exported."""
        if not self.active or not isinstance(text, str):
            return True
        if masking.TAG_RE.sub("", text).strip(" \t\r\n.,;:!?()«»\"'-") == "":
            return True  # balises seules : rien de masqué à répéter / tags only: nothing masked to repeat
        key = masking.value_key(text)
        if key not in self._seen:
            if self._index is None:  # repliée à la première recherche / folded on first search
                final = self._final() if callable(self._final) else self._final
                self._index = masking.TextIndex(final or "")
            self._seen[key] = self._index.contains(text)
        return self._seen[key]

    def mentions_masked(self, text: str | None) -> bool:
        if not self.active or not isinstance(text, str) or not text:
            return False
        hay = masking.free_text_key(text)  # repliée une fois / folded once
        return any(masking.key_has_value(hay, v) for v in self.values)

    def free_text(self, text: str | None) -> str | None:
        return None if self.mentions_masked(text) else text

    def title_withheld(self, title: str | None) -> bool:
        """Même réponse que `mentions_masked(title)`, sans calculer toutes les valeurs masquées : seuls les textes
        cités que le titre contient sont cherchés dans la version finale / same answer as `mentions_masked(title)`,
        without computing every masked value: only the quoted texts the title contains are looked up."""
        if not self.active or not isinstance(title, str) or not title:
            return False
        if self._values is not None:
            return self.mentions_masked(title)
        hay = masking.free_text_key(title)
        return any(masking.key_has_value(hay, v) for v in self._masked) or any(
            masking.key_has_value(hay, q) and not self.in_clear(q) for q in self._quoted)

    def title(self, title: str, lang: str) -> str:
        """Titre pour le rapport et les noms de fichier : « document » s'il répète un texte masqué / title for the
        report and file names: "document" when it repeats a masked text."""
        return neutral_title(lang) if self.title_withheld(title) else title


def neutral_title(lang: str) -> str:
    """Titre neutre d'un document dont le titre répète un texte masqué / neutral title of a document whose title
    repeats a masked text."""
    return _t("neutral_title", lang)


WITHHELD_LABELS = {"masked": "withheld", "repeats_masked": "withheld_repeats", "decided": "withheld_decided"}


def _excerpt_withheld_why(excerpt: Any, verified: bool, decided: bool, disclosure: Disclosure) -> str | None:
    """Pourquoi un extrait est retiré, ou None s'il peut être cité / why an excerpt is withheld, or None.

    « masked » : extrait du document absent en clair de la version finale ; « repeats_masked » : texte qui répète une
    valeur masquée ; « decided » : extrait écrit par le modèle (non retrouvé) d'un passage que l'utilisateur a fait
    masquer. Un extrait vérifié encore en clair dans la version finale n'est jamais dit masqué : il est cité.
    "masked": a document excerpt absent in clear from the final version; "repeats_masked": a text repeating a masked
    value; "decided": a model-written (unlocated) excerpt of a passage the user had masked. A verified excerpt still
    in clear in the final version is never called masked: it is quoted."""
    if not isinstance(excerpt, str) or not excerpt.strip():
        return None
    if verified and not disclosure.in_clear(excerpt):
        return "masked"
    if disclosure.mentions_masked(excerpt):
        return "repeats_masked"
    if decided and not verified:
        return "decided"
    return None


def _section_public(section: dict, lang: str, disclosure: Disclosure | None = None) -> dict:
    """Passage tel que le rapport peut le dire / passage as the report may tell it.

    Chaque retrait dit sa vraie raison (`excerpt_withheld_why`, `reason_withheld_why`, `note_withheld_why` :
    « masked », « repeats_masked », « decided ») ; `excerpt_in_clear` : l'extrait cité figure en clair dans le texte
    exporté (pour un passage que l'utilisateur a fait masquer, le rapport le signale). La raison donnée par le modèle
    pour un passage masqué est toujours retirée (elle peut décrire ce qui est masqué).
    Every withholding gives its true reason; `excerpt_in_clear`: the quoted excerpt is in clear in the exported text
    (flagged by the report for a passage the user had masked). The model's reason for a masked passage is always
    withheld (it may describe what is masked)."""
    disclosure = disclosure or Disclosure({})
    decision = section.get("decision")
    decided = decision in MASKED_DECISIONS
    findings = []
    for f in section.get("findings") or []:
        code = str(f.get("category") or "")
        label, legal = _category(code, lang)
        excerpt = f.get("excerpt")
        verified = bool(f.get("verified"))
        why = _excerpt_withheld_why(excerpt, verified, decided, disclosure)
        shown = excerpt if why is None else None
        reason = f.get("reason")
        reason_why = None
        if isinstance(reason, str) and reason.strip():
            reason_why = "decided" if decided else ("repeats_masked" if disclosure.mentions_masked(reason) else None)
        findings.append({
            "category": code, "label": label, "legal": legal, "level": f.get("level"),
            "excerpt": shown, "excerpt_withheld": why is not None, "excerpt_withheld_why": why,
            "excerpt_in_clear": bool(verified and isinstance(shown, str) and shown.strip()),
            "verified": verified, "reason": None if reason_why else reason,
            "reason_withheld": reason_why is not None, "reason_withheld_why": reason_why, "source": f.get("source"),
        })
    heading = section.get("heading")
    show_heading = not decided and disclosure.in_clear(heading) and not disclosure.mentions_masked(heading)
    note = section.get("note")
    note_withheld = bool(note) and disclosure.mentions_masked(note)
    return {
        "section_id": section.get("id"), "index": section.get("index"), "page": section.get("page"),
        "heading": heading if show_heading else None, "level": section.get("level"),
        "analyzed": bool(section.get("analyzed")), "ok": section.get("ok", True) is not False,
        "decision": decision, "recommended": section.get("recommended"), "note": disclosure.free_text(note),
        "note_withheld": note_withheld, "note_withheld_why": "repeats_masked" if note_withheld else None,
        "findings": findings,
    }


def report_data(doc: dict, lang: str = "fr") -> dict:
    """Données du rapport (aussi l'export json) / report data (also the json export)."""
    lang = lang if lang in ("fr", "en") else "fr"
    disclosure = Disclosure(doc)
    protection = doc.get("protection") or dict(doc.get("settings") or {})
    explain = doc.get("explain") or []
    left = {}
    kept = {}
    for item in explain:
        if not isinstance(item, dict):
            continue
        if "left_in_clear" in item:
            left[str(item["left_in_clear"])] = left.get(str(item["left_in_clear"]), 0) + int(item.get("count", 0))
        elif "kept" in item:
            kept[str(item["kept"])] = kept.get(str(item["kept"]), 0) + int(item.get("count", 0))
    sections = doc.get("sections") or []
    flagged = _flagged(sections)
    versions = dict(doc.get("versions") or {})
    versions.setdefault("app", __version__)
    versions.setdefault("taxonomy_version", taxonomy.TAXONOMY_VERSION)
    versions.setdefault("fork_commit", config.LLAMA_FORK_COMMIT)
    return {
        "format": "gardien-rgpd-report",
        "format_version": 1,
        "generated_at": doc.get("generated_at") or datetime.now(UTC).isoformat(timespec="seconds"),
        "language": lang,
        "app": {"name": APP_NAME, "version": __version__},
        "document": {**{k: doc.get(k) for k in ("id", "title", "kind", "pages", "chars", "created_at", "status",
                                                "risk", "identifiers_masked", "sensitive_sections",
                                                "pending_decisions", "source")},
                     "title": disclosure.title(str(doc.get("title") or "document"), lang)},
        "protection": protection,
        "identifiers": [{k: e.get(k) for k in ("label", "count", "fr", "en")} for e in doc.get("entities") or []],
        "left_in_clear_by_mode": left,
        "kept_by_policy": kept,
        "analysis": dict(doc.get("analysis") or {}),
        "passages": [_section_public(s, lang, disclosure) for s in flagged],
        "sections_total": len(sections),
        "final": {"available": doc.get("final_markdown") is not None, "counts": dict(doc.get("final_counts") or {})},
        "versions": versions,
        "warnings": [warning_text(w, lang) for w in doc.get("warnings") or []],  # C20 : une langue / one language
        "residual_risk": {"fr": T["residual"]["fr"], "en": T["residual"]["en"]},
        "disclaimer": {"fr": T["disclaimer"]["fr"], "en": T["disclaimer"]["en"]},
    }


def render_html(doc: dict, lang: str = "fr") -> str:
    """Rapport RGPD imprimable (A4), autonome / printable, self-contained GDPR report."""
    lang = lang if lang in ("fr", "en") else "fr"
    data = report_data(doc, lang)
    d = data["document"]
    out: list[str] = []
    w = out.append
    w(f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8">'
      '<meta name="viewport" content="width=device-width,initial-scale=1">'
      '<meta name="color-scheme" content="light">'
      '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; '
      'font-src data:; img-src data:">'
      f"<title>{_e(_t('report', lang))} — {_e(d.get('title'))}</title>"
      f"<style>{_font_css()}{_CSS}"
      f"@page{{@bottom-left{{content:\"{APP_NAME if lang == 'fr' else APP_NAME_EN} · {_t('report', lang)}\"}}}}"
      "</style></head><body><main class=\"sheet\">")
    # En-tête / header
    w('<header class="top"><div>')
    w(f'<div class="brand">{LOGO}<span>{_e(APP_NAME if lang == "fr" else APP_NAME_EN)}'
      f"<small>{_e(_t('subtitle', lang))}</small></span></div></div><div>")
    w(f"<h1>{_e(_t('report', lang))}</h1><p class=\"doc-title\">{_tags_html(d.get('title') or '')}</p></div>")
    w("</header>")
    w('<dl class="meta">')
    for key, value in (("kind", str(d.get("kind") or "").upper()),
                       ("pages", _fmt_int(d.get("pages"), lang) if d.get("pages") else _t("unknown", lang)),
                       ("chars", _fmt_int(d.get("chars"), lang)),
                       ("added", _fmt_date(d.get("created_at"), lang)),
                       ("generated", _fmt_date(data["generated_at"], lang))):
        w(f"<dt>{_e(_t(key, lang))}</dt><dd>{_e(value)}</dd>")
    w("</dl>")
    # Tuiles / tiles
    w('<section class="tiles">')
    partial = (data["analysis"] or {}).get("state") == "partial"
    floor = (f'<span class="k">{_e(_t("partial_short", lang))}</span>' if partial and d.get("risk") else "")
    w(f'<div class="tile"><span class="k">{_e(_t("risk", lang))}</span>{_risk_badge(d.get("risk"), lang)}'
      f"{floor}</div>")
    for key, value in (("identifiers", d.get("identifiers_masked")), ("sensitive", d.get("sensitive_sections")),
                       ("pending", d.get("pending_decisions"))):
        w(f'<div class="tile"><span class="k">{_e(_t(key, lang))}</span><span class="v">'
          f"{_e(_fmt_int(value or 0, lang))}</span></div>")
    w("</section>")
    w(f'<aside class="notice"><h3>{_e(_t("disclaimer_title", lang))}</h3><p>{_e(_t("disclaimer", lang))}</p></aside>')

    # 1. Identifiants / identifiers
    w(f"<h2>{_e(_t('s1', lang))}</h2><p class=\"mu\">{_e(_t('s1_intro', lang))} "
      f"{_e(_original_sentence(doc, lang))}</p>")
    if data["identifiers"]:
        w(f"<table><thead><tr><th>{_e(_t('tag', lang))}</th><th>{_e(_t('what', lang))}</th>"
          f"<th class=\"n\">{_e(_t('count', lang))}</th></tr></thead><tbody>")
        for ent in data["identifiers"]:
            w(f'<tr><td><span class="tag">[{_e(ent.get("label"))}_n]</span></td>'
              f"<td>{_e(ent.get(lang) or ent.get('fr'))}</td><td class=\"n\">{_e(_fmt_int(ent.get('count'), lang))}"
              "</td></tr>")
        w("</tbody></table>")
    else:
        w(f"<p>{_e(_t('no_identifiers', lang))}</p>")
    sep = _sep(lang)
    for key, values in (("left_in_clear", data["left_in_clear_by_mode"]), ("kept", data["kept_by_policy"])):
        if values:
            items = ", ".join(f"{_e(k)} ({_e(v)})" for k, v in sorted(values.items()))
            w(f"<p><b>{_e(_t(key, lang))}</b>{sep}{items}</p>")

    # 2. Sens / meaning
    analysis = data["analysis"]
    w(f"<h2>{_e(_t('s2', lang))}</h2><p class=\"mu\">{_e(_t('s2_intro', lang))}</p>")
    if analysis.get("state") == "partial":
        notice = _t("partial", lang).format(failed=int(analysis.get("failed") or 0),
                                            missing=int(analysis.get("missing") or 0))
        w(f"<p>{_e(notice)}</p>")
    elif analysis.get("state") != "done":
        w(f"<p>{_e(_t('not_analyzed', lang))}</p>")
    error = analysis.get("error")  # C8 : nouvelle analyse en échec, anciens résultats gardés / failed re-analysis
    if isinstance(error, dict) and isinstance(error.get(lang), str) and error[lang].strip():
        w(f"<p>{_e(french_typography(error['fr']) if lang == 'fr' else error['en'])}</p>")
    passages = data["passages"]
    if passages:
        w(f"<p class=\"mu\">{_e(_t('withheld_note', lang))}</p>")
    elif analysis.get("state") == "done":
        w(f"<p>{_e(_t('no_findings', lang))}</p>")
    for p in passages:
        level = p.get("level") if p.get("level") in _RISK_ICON else "na"
        where = f"{_t('passage', lang)} {int(p.get('index') or 0) + 1}"
        if p.get("page"):
            where += f" · {_t('page', lang)} {p['page']}"
        w(f'<article class="card l-{_e(level)}"><div class="card-head"><h3>{_e(where)}'
          + (f' <span class="mu">— {_tags_html(p["heading"])}</span>' if p.get("heading") else "")
          + f"</h3>{_risk_badge(p.get('level'), lang)}</div>")
        if not p.get("ok"):
            w(f"<p class=\"mu\">{_e(_t('analysis_failed', lang))}</p>")
        decided = p.get("decision") in MASKED_DECISIONS
        for f in p["findings"]:
            source = _t("source_modele", lang) if f.get("source") == "modele" else _t("source_indice", lang)
            w('<div class="finding">')
            w(f'<p><span class="cat">{_e(f["label"])}</span> <span class="legal">· {_e(f["legal"])} · '
              f"{_e(_level_label(f.get('level'), lang))} · {_e(source)}</span></p>")
            if f.get("excerpt_withheld"):
                label = WITHHELD_LABELS.get(str(f.get("excerpt_withheld_why")), "withheld_repeats")
                w(f"<p class=\"mu\">{_e(_t('excerpt', lang))}{sep}{_e(_t(label, lang))}</p>")
            elif f.get("excerpt"):
                w(f"<blockquote>{_tags_html(f['excerpt'])}</blockquote>")
                if decided and f.get("excerpt_in_clear"):  # jamais dit masqué / never called masked
                    w(f"<p class=\"mu\">{_e(_t('still_in_clear', lang))}</p>")
            if f.get("reason"):
                w(f"<p>{_tags_html(f['reason'])}</p>")
            elif f.get("reason_withheld") and not f.get("excerpt_withheld"):
                label = WITHHELD_LABELS.get(str(f.get("reason_withheld_why")), "withheld_repeats")
                w(f"<p class=\"mu\">{_e(_t('reason', lang))}{sep}{_e(_t(label, lang))}</p>")
            if not f.get("verified"):
                w(f"<p class=\"mu\">{_e(_t('unverified', lang))}</p>")
            w("</div>")
        decision = p.get("decision") or "pending"
        rec = p.get("recommended")
        line = f"<b>{_e(_t('decision', lang))}</b>{sep}{_e(_decision_label(decision, lang))}"
        if rec:
            line += f" · {_e(_t('recommended', lang))}{sep}{_e(_decision_label(rec, lang))}"
        w(f'<p class="decision">{line}</p>')
        if p.get("note"):
            w(f'<p class="decision"><b>{_e(_t("note", lang))}</b>{sep}{_e(p["note"])}</p>')
        elif p.get("note_withheld"):
            w(f'<p class="decision"><b>{_e(_t("note", lang))}</b>{sep}{_e(_t("withheld_repeats", lang))}</p>')
        w("</article>")

    # 3. Version finale / final version
    w(f"<h2>{_e(_t('s3', lang))}</h2>")
    final = data["final"]
    if not final["available"]:
        w(f"<p>{_e(_t('final_none', lang))}</p>")
    elif final["counts"]:
        w(f"<p>{_e(_t('final_counts', lang))}</p><table><tbody>")
        for label, count in sorted(final["counts"].items()):
            cat_label, legal = _category(label, lang)
            w(f'<tr><td><span class="tag">[{_e(label)}_n]</span></td><td>{_e(cat_label)}'
              f'{" · " + _e(legal) if legal else ""}</td><td class="n">{_e(_fmt_int(count, lang))}</td></tr>')
        w("</tbody></table>")
    else:
        w(f"<p>{_e(_t('final_nothing', lang))}</p>")

    # 4. Réglages / settings
    prot = data["protection"]
    mode = str(prot.get("mode") or "fort")
    disabled = prot.get("disable") or []
    w(f"<h2>{_e(_t('s4', lang))}</h2><table class=\"kv\"><tbody>")
    w(f"<tr><th>{_e(_t('mode', lang))}</th><td>{_e(MODE_LABELS.get(mode, {}).get(lang, mode))}</td></tr>")
    w(f"<tr><th>{_e(_t('countries', lang))}</th><td>{_e(', '.join(prot.get('countries') or ['FR']))}</td></tr>")
    if mode == "personnalise":
        from .settings import DISABLE_LABELS

        names = [DISABLE_LABELS.get(str(n), {}).get(lang, str(n)) for n in disabled]  # libellés clairs / plain labels
        w(f"<tr><th>{_e(_t('disabled', lang))}</th><td>{_e(', '.join(names) or _t('none', lang))}</td></tr>")
    if "always_mask_terms" in prot or "never_mask_terms" in prot:
        lists = _t("lists_value", lang).format(a=int(prot.get("always_mask_terms") or 0),
                                               n=int(prot.get("never_mask_terms") or 0))
        w(f"<tr><th>{_e(_t('lists', lang))}</th><td>{_e(lists)}</td></tr>")
    w("</tbody></table>")

    # 5. Traçabilité / traceability
    w(f"<h2>{_e(_t('s5', lang))}</h2><table class=\"kv\"><tbody>")
    for key, value in _versions_rows(doc, lang):
        cls = ' class="mono"' if re.fullmatch(r"[0-9a-f]{12,}", value) else ""
        w(f"<tr><th>{_e(key)}</th><td{cls}>{_e(value)}</td></tr>")
    w("</tbody></table>")
    if data["warnings"]:
        w(f"<h3>{_e(_t('warnings', lang))}</h3><ul class=\"plain\">")
        for warning in data["warnings"]:  # déjà dans la langue du rapport / already in the report's language
            w(f"<li>{_e(warning)}</li>")
        w("</ul>")
    w(f'<aside class="notice residual"><h3>{_e(_t("residual_title", lang))}</h3><p>{_e(_t("residual", lang))}</p>'
      "</aside>")
    w(f"<footer><p>{_e(_t('footer', lang))}</p><p>{_e(_t('disclaimer', lang))}</p></footer>")
    w("</main></body></html>")
    return "".join(out)


# Note du moteur dans le résumé d'un tableur : elle appelle le résultat « anonymisation », ce que Gardien ne dit
# jamais d'une version protégée. Réécrite dans le Word et le PDF en texte seul (documents à partager) ; le texte (.md,
# .txt) reste la sortie exacte du moteur. Motif de recherche, jamais montré (« [sz] » : les deux orthographes).
# The engine's note in a spreadsheet summary calls the result "anonymisation", which Gardien never says of a protected
# version; reworded in the text-only Word and PDF. A search pattern, never shown ("[sz]": both spellings).
_ENGINE_NOTICE_RE = re.compile(r"Anonymi[sz]ation irréversible des identifiants détectés\s*:\s*aucune table de "
                               r"correspondance n['’]est conservée\.")
_SHAREABLE_NOTICE = (f"Les identifiants détectés sont remplacés{NNBSP}; aucune table de correspondance n’est "
                     "gardée.")


def shareable_text(markdown: str) -> str:
    """Texte du Word et du PDF en texte seul : la note « Anonymisation irréversible… » du moteur réécrite / text of the
    text-only Word and PDF: the engine's "irreversible anonymisation" note reworded."""
    return _ENGINE_NOTICE_RE.sub(_SHAREABLE_NOTICE, markdown or "")


def _plain_text(markdown: str) -> str:
    """Markdown → texte lisible (titres, gras, marqueurs de page) / Markdown → readable plain text."""
    text = _PAGE_RE.sub(lambda m: f"--- page {m.group(1)} ---", markdown)
    text = re.sub(r"(?m)^[ ]{0,3}#{1,6}[ \t]+", "", text)
    text = re.sub(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1", r"\2", text)
    return text.replace("\r\n", "\n").replace("\n", "\r\n")


_EXT_RE = re.compile(r"[a-z0-9]{1,8}")


def file_name(doc: dict, ext: str, lang: str = "fr", *, final: bool | None = None) -> str:
    """Nom de la version exportée : « <titre> - version protégée.<ext> » ou « … - version finale.<ext> », le titre
    public du contrat C10 (« document » s'il répète un texte masqué). `doc` comme pour `export` (title,
    final_markdown, sections, masked_values) ; `final` force le choix (sinon : version finale présente).
    Name of the exported version: "<title> - protected version.<ext>" or "… - final version.<ext>", with the C10
    public title ("document" when it repeats a masked text); `final` forces the choice (else: a final version exists).
    """
    lang = lang if lang in ("fr", "en") else "fr"
    if final is None:
        final = doc.get("final_markdown") is not None
    return _version_name(_public_title(doc, lang), ext, lang, final)


def _public_title(doc: dict, lang: str) -> str:
    """Titre public (C10) : jamais un texte masqué / public title (C10): never a masked text."""
    return Disclosure(doc).title(str(doc.get("title") or "document"), lang)


def _version_name(title: str, ext: str, lang: str, final: bool) -> str:
    ext = str(ext or "").lower().lstrip(".")
    if not _EXT_RE.fullmatch(ext):
        raise ValueError("extension invalide / invalid extension")
    return safe_filename(title, f" - {_t('file_final' if final else 'file_protected', lang)}.{ext}")


def export(doc: dict, fmt: Literal["md", "txt", "html", "json", "docx", "pdf"], *, lang: str = "fr"
           ) -> tuple[bytes, str, str]:
    """(données, nom de fichier, type MIME) ; jamais l'original / (data, file name, MIME type); never the original.

    md, txt, docx et pdf : la version finale, sinon la version protégée ; html et json : le rapport. « file » (le
    fichier dans son format) est construit par `Pipeline.export`. docx lève `wordexport.WordExportError`, pdf
    `pdfexport.PdfExportError` (HTTP 409, message bilingue). md, txt, docx, pdf: the final version, else the protected
    one; html, json: the report. "file" is built by `Pipeline.export`. docx and pdf raise their own 409 errors."""
    lang = lang if lang in ("fr", "en") else "fr"
    if fmt not in ("md", "txt", "docx", "pdf", "html", "json"):
        raise ValueError("format inconnu / unknown format: md, txt, html, json, docx, pdf")
    title = _public_title(doc, lang)
    if fmt in ("md", "txt", "docx", "pdf"):
        final = doc.get("final_markdown")
        text = final if final is not None else (doc.get("protected_markdown") or "")
        name = _version_name(title, fmt, lang, final is not None)
        if fmt == "md":
            data = text.encode("utf-8")
        elif fmt == "txt":
            data = _plain_text(text).encode("utf-8")
        elif fmt == "docx":
            data = wordexport.build(shareable_text(text), lang=lang)
        else:
            data = pdfexport.build(shareable_text(text), title=title, lang=lang, final=final is not None)
        return data, name, MIME[fmt]
    if fmt == "html":
        return render_html(doc, lang).encode("utf-8"), safe_filename(title, f" - {_t('file_report', lang)}.html"), \
            MIME["html"]
    if fmt == "json":
        body = json.dumps(report_data(doc, lang), ensure_ascii=False, indent=2) + "\n"
        return body.encode("utf-8"), safe_filename(title, f" - {_t('file_report', lang)}.json"), MIME["json"]
    raise ValueError("format inconnu / unknown format: md, txt, html, json, docx, pdf")
