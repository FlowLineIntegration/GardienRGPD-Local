"""Centre de retours : formulaires de GitHub, contrôle des données personnelles, lien prérempli / feedback centre.

Les modèles reprennent à l'identique ceux de GDPRGuardian (`.github/ISSUE_TEMPLATE/*.yml` : identifiants, libellés,
options et champs obligatoires ; copie de référence dans `docs/upstream-issue-templates/`), à une différence près :
nos textes français prennent l'apostrophe typographique, l'amont l'apostrophe droite (`github_text` rend le texte
exact de GitHub). Avant d'ouvrir GitHub, le message est vérifié par le moteur lui-même (mode « fort », TOUS les pays
pris en charge, et les mots que l'utilisateur fait toujours masquer ; sa liste « ne jamais masquer » ne s'applique
pas) : tout identifiant repéré est signalé, et une version où il est remplacé par une balise est proposée.
L'application elle-même ne se connecte pas à GitHub, mais le texte voyage dans l'adresse préremplie : le navigateur
l'envoie à github.com DÈS que la page s'ouvre (et le garde dans son historique), avant que la personne ne relise et
n'envoie. L'interface le dit avant d'ouvrir (`GITHUB_NOTICE`).
The templates mirror GDPRGuardian's issue forms exactly (ids, labels, options, required flags; reference copy in
`docs/upstream-issue-templates/`), but for one thing: our French texts use the typographic apostrophe, upstream the
straight one (`github_text` gives GitHub's exact text). Before GitHub opens, the message is checked by the engine
itself ("fort" mode, EVERY supported country, plus the user's always-mask words; their never-mask list does not
apply): every identifier found is reported, and a version with tags in its place is offered. The application itself
does not connect to GitHub, but the text travels in the prefilled URL: the browser sends it to github.com AS SOON AS
the page opens (and keeps it in its history), before the person reviews and submits. The UI says so before opening
(`GITHUB_NOTICE`).

Règles d'un lien prérempli (vérifiées) : seuls les champs texte (`input`, `textarea`) se préremplissent par leur
`id` ; listes et cases à cocher se choisissent sur GitHub (l'interface dit lesquelles) ; pas de `labels=` (le modèle
les pose, et sans droit l'adresse rend 404) ; 6 000 caractères au plus une fois encodée (au-delà : 500, 502 puis 414).
Prefill rules (verified): only text fields prefill by their `id`; dropdowns and checkboxes are picked on GitHub (the
UI says which); no `labels=` (the template sets them, and without permission the URL returns 404); at most 6,000
characters once encoded.
"""

from __future__ import annotations

import urllib.parse
from dataclasses import dataclass, field
from typing import Any

from . import APP_NAME, __version__, config

MAX_URL = 6000
MAX_FIELD_CHARS = 20_000  # au-delà, le texte est refusé (copie seule) / beyond, refused (clipboard only)
MAX_TITLE_CHARS = 200
TRUNCATION_MARK = "\n[…] (texte complet copié dans le presse-papiers / full text copied to the clipboard)"
TITLE_PREFIX = "[Gardien RGPD Local] "
APP_VERSION = f"{APP_NAME} {__version__} (Windows)"
SECURITY_URL = f"https://github.com/{config.GITHUB_REPO}/security/advisories/new"
NNBSP = chr(0x202F)
# À montrer avant « Ouvrir sur GitHub » / to show before "Open on GitHub".
GITHUB_NOTICE = {
    "fr": (f"Le texte de votre message est placé dans l’adresse de la page GitHub{NNBSP}: votre navigateur l’envoie "
           f"à github.com dès que la page s’ouvre, et le garde dans son historique, même si vous fermez l’onglet sans "
           f"envoyer. Le message ne devient public que si vous l’envoyez sur GitHub. Ôtez toute donnée réelle avant "
           f"d’ouvrir la page."),
    "en": ("Your message text is placed in the GitHub page address: your browser sends it to github.com as soon as the "
           "page opens, and keeps it in its history, even if you close the tab without submitting. The message only "
           "becomes public if you submit it on GitHub. Remove any real data before opening the page."),
}


class FeedbackError(ValueError):
    """Demande refusée, message bilingue sûr / refused request, safe bilingual message."""

    def __init__(self, code: str, message_fr: str, message_en: str) -> None:
        super().__init__(f"{message_fr} / {message_en}")
        self.code, self.fr, self.en = code, message_fr, message_en

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "fr": self.fr, "en": self.en}


@dataclass(frozen=True)
class Field:
    """Un champ du formulaire GitHub (copie exacte) / one field of the GitHub form (exact copy)."""

    id: str | None
    type: str  # markdown | textarea | input | dropdown | checkboxes
    label: str = ""  # libellé exact de GitHub / exact GitHub label
    description: str | None = None
    placeholder: str | None = None
    required: bool = False
    options: tuple[Any, ...] = ()  # dropdown : str ; checkboxes : (label, required)
    render: str | None = None
    value: str | None = None  # bloc markdown / markdown block
    pick: str | None = None  # option à choisir sur GitHub pour cette application / option to pick on GitHub
    default: str | None = None  # valeur proposée si le champ reste vide / value used when left empty


@dataclass(frozen=True)
class Template:
    id: str
    file: str
    name: str
    description: str
    labels: tuple[str, ...]
    fields: tuple[Field, ...] = field(default_factory=tuple)


_NO_DATA_FR = ("**Ne collez aucune donnée personnelle réelle.** Les exemples doivent être fictifs.\n"
               "**Never paste real personal data.** Examples must be fictitious.\n")

TEMPLATES: tuple[Template, ...] = (
    Template(
        "evolution", "1-evolution.yml", "Demande d’évolution / Feature request",
        "Proposer une nouvelle fonction ou une amélioration / suggest a new feature or an improvement.",
        ("évolution",),
        (
            Field(None, "markdown", value=_NO_DATA_FR),
            Field("need", "textarea", "Besoin / Need",
                  "Ce que vous voulez faire et pourquoi / what you want to do and why.", required=True),
            Field("proposal", "textarea", "Proposition / Proposal",
                  "Comment vous l’imaginez (facultatif) / how you picture it (optional)."),
            Field("channel", "dropdown", "Où / Where", required=True,
                  options=("Site / Website", "API REST", "MCP en ligne / online MCP", "MCP local / local MCP",
                           "Bibliothèque Python / Python library", "Autre / Other"),
                  pick="Autre / Other"),
        ),
    ),
    Template(
        "performance", "2-performance.yml", "Problème de performance / Performance problem",
        "Lenteur, délai dépassé, limite atteinte / slowness, timeout, limit reached.",
        ("performance",),
        (
            Field(None, "markdown", value=(
                "**Ne joignez jamais de document réel.** Décrivez-le (type, taille, nombre de pages) ou fournissez un "
                "fichier\nfictif équivalent. **Never attach a real document**: describe it or provide an equivalent "
                "fictitious file.\n")),
            # Pas d'option « Autre » dans ce modèle : l'application embarque la bibliothèque Python du moteur.
            # No "Other" option in this template: the application embeds the engine's Python library.
            Field("channel", "dropdown", "Où / Where", required=True,
                  options=("Site / Website", "API REST", "MCP en ligne / online MCP", "MCP local / local MCP",
                           "Bibliothèque Python / Python library"),
                  pick="Bibliothèque Python / Python library"),
            Field("document", "input", "Document (type, taille, pages) / Document (kind, size, pages)",
                  placeholder="PDF, 8 Mo, 120 pages", required=True),
            Field("observed", "textarea", "Constaté / Observed",
                  "Temps mesuré, code d’erreur (429, 503, 422…), heure approximative / measured time, error code, "
                  "time.", required=True),
            Field("version", "input", "Version", placeholder="1.0.0", default=APP_VERSION),
        ),
    ),
    Template(
        "detection", "3-detection.yml", "Identifiant mal traité / Mishandled identifier",
        "Un identifiant non masqué, ou un texte masqué à tort / an identifier left visible, or text masked wrongly.",
        ("détection",),
        (
            Field(None, "markdown", value=(
                "## ⚠ Données fictives uniquement / Fictitious data only\n"
                "Une issue est **publique et permanente**. N’y mettez **jamais** un nom, un numéro, une adresse ou un "
                "document\nréels. Reproduisez le cas avec des valeurs inventées de même forme (par exemple un IBAN de "
                "test).\nAn issue is **public and permanent**. **Never** put a real name, number, address or document "
                "here.\nReproduce the case with invented values of the same shape.\n")),
            Field("kind", "dropdown", "Cas / Case", required=True,
                  options=("Identifiant resté visible / identifier left visible",
                           "Texte masqué à tort / text masked by mistake",
                           "Balises incohérentes / inconsistent placeholders")),
            Field("type", "input", "Type d’identifiant / Identifier type",
                  placeholder="nom, IBAN, NIR, téléphone, adresse…", required=True),
            Field("input", "textarea", "Exemple FICTIF en entrée / FICTITIOUS input example", render="text",
                  required=True),
            Field("output", "textarea", "Sortie obtenue / Output obtained", render="text", required=True),
            Field("options", "input", "Options (pays, profil) / Options (countries, profile)",
                  placeholder="countries=FR, profile=standard", default=f"countries=FR, mode=fort ({APP_VERSION})"),
            Field("consent", "checkboxes", "Confirmation", required=True,
                  options=(("Mon exemple ne contient aucune donnée personnelle réelle / my example contains no real "
                            "personal data.", True),)),
        ),
    ),
    Template(
        "autre", "4-autre.yml", "Autre problème / Other problem",
        "Erreur, comportement inattendu, documentation / error, unexpected behaviour, documentation.",
        ("bug",),
        (
            Field(None, "markdown", value="**Ne collez aucune donnée personnelle réelle.** **Never paste real "
                                          "personal data.**\n"),
            Field("what", "textarea", "Ce qui se passe / What happens", required=True),
            Field("expected", "textarea", "Ce qui était attendu / What was expected"),
            Field("steps", "textarea", "Étapes pour reproduire / Steps to reproduce"),
            Field("version", "input", "Version et canal / Version and channel",
                  placeholder="1.0.0, site / API / MCP", default=f"{APP_VERSION}, application de bureau / desktop "
                                                                 "app"),
        ),
    ),
)
BY_ID: dict[str, Template] = {t.id: t for t in TEMPLATES}
TEXT_TYPES = ("input", "textarea")
# Champ ajouté par l'application : le titre de l'issue (paramètre `title=`) / added by the app: the issue title.
TITLE_FIELD = Field("title", "input", "Titre / Title", "Une phrase courte qui résume / one short summary sentence.",
                    required=True)


def github_text(text: str) -> str:
    """Texte tel que le formulaire GitHub l'écrit : nos textes français prennent l'apostrophe typographique (C22),
    les formulaires de l'amont l'apostrophe droite ; rien d'autre ne change (identifiants, libellés, options).
    Text as the GitHub form writes it: our French texts use the typographic apostrophe (C22), the upstream forms the
    straight one; nothing else differs (ids, labels, options)."""
    return text.replace(chr(0x2019), "'")


def _half(label: str, lang: str) -> str:
    """« Besoin / Need » → « Besoin » (fr) ou « Need » (en) / picks one side of a bilingual GitHub label."""
    fr, sep, en = label.partition(" / ")
    return (en if lang == "en" else fr).strip() if sep else label


def _pick_text(f: Field, lang: str) -> str | None:
    if f.type == "dropdown":
        if f.pick:
            return (f"Sur GitHub, choisissez{NNBSP}: «{NNBSP}{f.pick}{NNBSP}»" if lang == "fr"
                    else f"On GitHub, pick: \"{f.pick}\"")
        return ("Sur GitHub, choisissez la même option dans la liste" if lang == "fr"
                else "On GitHub, pick the same option in the list")
    if f.type == "checkboxes":
        return "Sur GitHub, cochez la case de confirmation" if lang == "fr" else "On GitHub, tick the confirmation box"
    return None


def _public_field(f: Field, lang: str) -> dict:
    options: list[Any] = []
    for o in f.options:
        if isinstance(o, tuple):
            options.append({"label": o[0], "required": bool(o[1])})
        else:
            options.append(o)
    return {
        "id": f.id or "", "type": f.type, "label": _half(f.label, lang) if f.label else "",
        "github_label": github_text(f.label) if f.label else None,
        "description": _half(f.description, lang) if f.description else None,
        "placeholder": f.placeholder, "required": f.required, "options": options, "render": f.render,
        "value": f.value, "pick": f.pick, "pick_hint": _pick_text(f, lang), "default": f.default,
    }


def templates(lang: str = "fr") -> dict:
    """Modèles pour l'interface (titre ajouté en tête) / templates for the UI (title field first)."""
    lang = "en" if lang == "en" else "fr"
    out = []
    for t in TEMPLATES:
        out.append({"id": t.id, "file": t.file, "name": _half(t.name, lang), "github_name": github_text(t.name),
                    "description": _half(t.description, lang), "labels": list(t.labels),
                    "fields": [_public_field(TITLE_FIELD, lang), *(_public_field(f, lang) for f in t.fields)]})
    return {"templates": out, "security_url": SECURITY_URL, "max_url": MAX_URL, "github_notice": GITHUB_NOTICE[lang]}


def _template(template_id: str) -> Template:
    t = BY_ID.get(str(template_id))
    if t is None:
        raise FeedbackError("unknown_template", "Modèle de message inconnu", "Unknown message template")
    return t


def _text_fields(t: Template) -> list[Field]:
    return [TITLE_FIELD, *(f for f in t.fields if f.type in TEXT_TYPES and f.id)]


def _clean_fields(t: Template, fields: Any) -> dict[str, str]:
    """Seuls les champs texte connus, en texte, bornés / only known text fields, as text, bounded."""
    if not isinstance(fields, dict):
        raise FeedbackError("invalid_fields", "Champs attendus", "Fields expected")
    known = {f.id for f in _text_fields(t)}
    out: dict[str, str] = {}
    for key, value in fields.items():
        if key not in known or value is None:
            continue
        if not isinstance(value, str):
            raise FeedbackError("invalid_fields", "Texte attendu dans chaque champ", "Text expected in each field")
        if len(value) > MAX_FIELD_CHARS:
            raise FeedbackError("field_too_long", f"Texte trop long (plus de {MAX_FIELD_CHARS} caractères)",
                                f"Text too long (more than {MAX_FIELD_CHARS} characters)")
        out[key] = value.replace("\r\n", "\n")
    return out


# --- Contrôle des données personnelles / personal data check ------------------------------------------------------

def check_settings() -> Any:
    """Réglages du contrôle : la vérification la plus large possible avant une page publique et permanente — mode
    « fort », tous les pays pris en charge, les mots que l'utilisateur fait toujours masquer ; jamais sa liste « ne
    jamais masquer » ni ses catégories laissées en clair / the broadest check before a public, permanent page: "fort",
    every supported country, the user's always-mask words; never their never-mask list or disabled categories."""
    from .settings import COUNTRIES, Settings, load_settings

    try:
        always = load_settings().always_mask
    except Exception:  # réglages illisibles : contrôle sans ces mots / unreadable settings: check without them
        always = []
    return Settings(mode="fort", countries=list(COUNTRIES), always_mask=always)


def check(template_id: str, fields: Any, *, engine: Any = None) -> dict:
    """Passe chaque champ texte au moteur (`check_settings`) / runs each text field through the engine.

    Rend `{"findings": [{field, count, labels}], "cleaned": {field: texte masqué}}`. Rien n'est journalisé.
    Returns findings per field and the masked text of every checked field. Nothing is logged.
    """
    t = _template(template_id)
    values = _clean_fields(t, fields)
    if engine is None:
        from .engine import ENGINE as engine

    settings = check_settings()
    findings: list[dict] = []
    cleaned: dict[str, str] = {}
    for f in _text_fields(t):
        text = values.get(f.id or "")
        if not text or not text.strip():
            continue
        result = engine.anonymize(text, settings)
        report = result.report or {}
        count = int(report.get("total_replaced") or 0)
        cleaned[f.id or ""] = result.text
        if count:
            labels = sorted(str(k) for k, v in (report.get("entities") or {}).items() if v)
            findings.append({"field": f.id, "count": count, "labels": labels})
    return {"findings": findings, "cleaned": cleaned}


# --- Lien prérempli / prefilled link --------------------------------------------------------------------------------

def _encoded_len(params: list[tuple[str, str]]) -> int:
    return len(urllib.parse.urlencode(params, quote_via=urllib.parse.quote))


def _fit(value: str, budget: int, key: str) -> str:
    """Plus long préfixe de `value` (+ marque de coupe) dont l'encodage tient dans `budget` / longest fitting prefix."""
    mark = TRUNCATION_MARK
    lo, hi = 0, len(value)
    best = ""
    while lo <= hi:
        mid = (lo + hi) // 2
        candidate = value[:mid].rstrip() + mark
        if _encoded_len([(key, candidate)]) <= budget:
            best, lo = candidate, mid + 1
        else:
            hi = mid - 1
    return best


def body_text(t: Template, values: dict[str, str], lang: str = "fr") -> str:
    """Texte complet du message, section par section comme GitHub l'affiche / full message, one section per field."""
    lines = [f"# {values.get('title', '').strip()}", ""]
    for f in t.fields:
        if f.type == "markdown" or not f.id:
            continue
        lines.append(f"### {github_text(f.label)}")  # titre de section de GitHub / GitHub's section heading
        lines.append("")
        if f.type in TEXT_TYPES:
            value = values.get(f.id, "").strip() or (f.default or "")
            lines.append(f"```{f.render}\n{value}\n```" if f.render and value else (value or "_No response_"))
        elif f.type == "dropdown":
            lines.append(f.pick or ("(à choisir sur GitHub)" if lang == "fr" else "(pick on GitHub)"))
        elif f.type == "checkboxes":
            lines.extend(f"- [ ] {o[0]}" for o in f.options if isinstance(o, tuple))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def build_url(template_id: str, fields: Any, *, lang: str = "fr") -> dict:
    """Adresse GitHub préremplie (≤ 6 000 caractères) et texte complet / prefilled GitHub URL and full text.

    Rend `{"url", "truncated", "body_text", "notice"}`. Les champs trop longs sont coupés (`truncated`), du plus long
    au plus court ; le texte complet reste dans `body_text` pour le presse-papiers. `notice` : l'adresse porte le texte,
    que le navigateur envoie à github.com dès l'ouverture (`GITHUB_NOTICE`).
    Returns the URL, whether fields were cut (longest first), the full text for the clipboard, and the notice that the
    browser sends the URL's text to github.com as soon as it opens.
    """
    t = _template(template_id)
    values = _clean_fields(t, fields)
    title = " ".join(values.get("title", "").split())[:MAX_TITLE_CHARS]
    if not title:
        raise FeedbackError("title_required", "Donnez un titre à votre message", "Give your message a title")
    values["title"] = title
    base = f"https://github.com/{config.GITHUB_REPO}/issues/new?"
    params: list[tuple[str, str]] = [("template", t.file), ("title", TITLE_PREFIX + title)]
    for f in t.fields:
        if f.type not in TEXT_TYPES or not f.id:
            continue
        value = values.get(f.id, "").strip() or (f.default or "")
        if value:
            params.append((f.id, value))
    truncated = False
    budget = MAX_URL - len(base)
    # Coupe d'abord le plus long champ, jusqu'à tenir / cut the longest field first, until it fits.
    while _encoded_len(params) > budget:
        index = max(range(2, len(params)), key=lambda i: _encoded_len([params[i]]), default=None)
        if index is None:
            break
        key, value = params[index]
        others = _encoded_len(params[:index] + params[index + 1:]) + 1  # « & » / "&"
        room = budget - others
        cut = _fit(value, room, key) if room > len(key) + 1 else ""
        truncated = True
        if not cut or cut == value:
            params.pop(index)
        else:
            params[index] = (key, cut)
    if _encoded_len(params) > budget:  # titre seul trop long (impossible à 200 caractères) / title alone too long
        params = params[:2]
        truncated = True
    url = base + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
    notice = GITHUB_NOTICE["en" if lang == "en" else "fr"]
    return {"url": url, "truncated": truncated, "body_text": body_text(t, values, lang), "notice": notice}
