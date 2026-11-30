"""Taxonomie des risques « de sens » / taxonomy of meaning-based risks.

Le premier niveau (GDPRGuardian) masque les identifiants directs. Le second niveau, ici, repère ce qui dépend du
sens : les catégories particulières du RGPD (art. 9), les infractions (art. 10) et les données que la CNIL
qualifie de « hautement personnelles ». Liste fermée : le modèle local ne peut rien proposer d'autre.

The first level (GDPRGuardian) masks direct identifiers. This second level spots what depends on meaning: GDPR
special categories (Art. 9), offences (Art. 10) and data the CNIL deems "highly personal". A closed list: the local
model cannot propose anything else.

La politique est publique et déterministe : le niveau d'un passage est le plus haut niveau des catégories que le
modèle a justifiées par un extrait exact ; le modèle ne fixe jamais le niveau lui-même.
The policy is public and deterministic: a passage's level is the highest level among the categories the model
justified with an exact excerpt; the model never sets the level itself.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from enum import IntEnum

NNBSP = chr(0x202F)  # espace fine insécable des textes français / narrow no-break space of French text
TAXONOMY_VERSION = "1.0"


class Level(IntEnum):
    """Niveau de risque / risk level (ordonné / ordered)."""

    AUCUN = 0  # none
    FAIBLE = 1  # low: risque faible, à vérifier / low risk, to check
    MOYEN = 2  # medium
    ELEVE = 3  # high

    @property
    def code(self) -> str:
        return {0: "aucun", 1: "faible", 2: "moyen", 3: "eleve"}[int(self)]

    @classmethod
    def from_code(cls, code: str) -> Level:
        return {"aucun": cls.AUCUN, "faible": cls.FAIBLE, "moyen": cls.MOYEN, "eleve": cls.ELEVE}[code]


# Libellés des niveaux, les mêmes que l'interface (UX-5) / level labels, the same as the UI.
LEVEL_LABELS = {
    "aucun": {"fr": "Aucun risque repéré", "en": "No risk found"},
    "faible": {"fr": "Risque faible", "en": "Low risk"},
    "moyen": {"fr": "Risque moyen", "en": "Medium risk"},
    "eleve": {"fr": "Risque élevé", "en": "High risk"},
}


@dataclass(frozen=True)
class Category:
    code: str  # balise du second niveau, ex. [SANTE_1] / second-level tag
    level: Level  # niveau imposé par la politique / level set by the policy
    # Référence (article, considérant, critère de la CNIL), pas une base légale du traitement (art. 6).
    # Reference (article, recital, CNIL criterion), not a legal basis for processing (Art. 6).
    legal: str
    label_fr: str
    label_en: str
    # Définition donnée au modèle, telle quelle : elle fait partie de l'invite mesurée (risk._developer_block), sa
    # typographie ne change pas. L'utilisateur voit `description_fr`. Definition given to the model, as is: part of
    # the measured prompt, its typography does not change. The user sees `description_fr`.
    hint_fr: str
    hint_en: str
    icon: str  # nom d'icône pour l'interface / UI icon name
    cues: tuple[str, ...] = field(default_factory=tuple)  # filet lexical / lexical safety net

    @property
    def description_fr(self) -> str:
        """Définition montrée à l'utilisateur : `hint_fr` avec l'apostrophe typographique (’) / definition shown to
        the user: `hint_fr` with the typographic apostrophe."""
        return self.hint_fr.replace("'", "’")


CATEGORIES: tuple[Category, ...] = (
    Category(
        "SANTE", Level.ELEVE, "RGPD art. 9",
        "Santé", "Health",
        "santé physique ou mentale, maladie, handicap, grossesse, traitement, soins, arrêt maladie, addiction",
        "physical or mental health, illness, disability, pregnancy, treatment, care, sick leave, addiction",
        "heart-pulse",
        ("maladie", "malade", "diagnostic", "diagnostique", "cancer", "tumeur", "chimiotherapie", "radiotherapie",
         "diabete", "diabetique", "depression", "depressif", "depressive", "burn-out", "burnout", "anxiete",
         "psychiatre", "psychiatrique", "psychologue", "hospitalise", "hospitalisee", "hospitalisation",
         "arret maladie", "arret de travail", "medecin traitant", "ordonnance medicale", "traitement medical",
         "handicap", "handicape", "handicapee", "invalidite", "mdph", "rqth", "enceinte", "grossesse",
         "fausse couche", "ivg", "seropositif", "seropositive", "vih", "epilepsie", "alzheimer", "parkinson",
         "addiction", "alcoolisme", "toxicomanie", "sevrage", "chirurgie", "convalescence", "accident du travail",
         "maladie professionnelle", "inaptitude", "medecine du travail", "affection de longue duree",
         "antidepresseur", "anxiolytique", "insuline", "dialyse", "autisme", "autiste", "schizophrenie",
         "bipolaire", "sclerose en plaques", "avc", "infarctus"),
    ),
    Category(
        "GENETIQUE", Level.ELEVE, "RGPD art. 9",
        "Données génétiques", "Genetic data",
        "ADN, test génétique, mutation héréditaire, recherche de filiation ou de parenté par prélèvement",
        "DNA, genetic test, inherited mutation, kinship or paternity search from a sample",
        "dna",
        ("adn", "genetique", "genome", "test genetique", "oncogenetique", "test de paternite"),
    ),
    Category(
        "BIOMETRIE", Level.ELEVE, "RGPD art. 9",
        "Données biométriques", "Biometric data",
        "empreintes digitales, visage, iris, voix ou démarche utilisés pour reconnaître une personne",
        "fingerprints, face, iris, voice or gait used to recognise a person",
        "fingerprint",
        ("empreinte digitale", "empreintes digitales", "reconnaissance faciale", "biometrique", "biometriques",
         "gabarit facial", "empreinte vocale", "scan de l'iris"),
    ),
    Category(
        "ORIGINE", Level.ELEVE, "RGPD art. 9",
        "Origine raciale ou ethnique", "Racial or ethnic origin",
        "origine raciale ou ethnique, couleur de peau, appartenance à une communauté ethnique",
        "racial or ethnic origin, skin colour, membership of an ethnic community",
        "globe",
        ("origine ethnique", "ethnie", "ethnique", "couleur de peau", "racise", "racisee", "origine raciale"),
    ),
    Category(
        "OPINION_POLITIQUE", Level.ELEVE, "RGPD art. 9",
        "Opinions politiques", "Political opinions",
        "opinions ou engagements politiques, vote, militantisme, adhésion à un parti",
        "political opinions or commitments, vote, activism, party membership",
        "landmark",
        ("parti politique", "opinions politiques", "opinion politique", "militant politique",
         "militante politique", "adherent du parti", "adherente du parti", "sympathisant", "sympathisante",
         "extreme droite", "extreme gauche", "a vote pour", "vote pour le", "engagement politique"),
    ),
    Category(
        "RELIGION", Level.ELEVE, "RGPD art. 9",
        "Convictions religieuses ou philosophiques", "Religious or philosophical beliefs",
        "religion, pratique religieuse, convictions philosophiques, appartenance à un culte ou une loge",
        "religion, religious practice, philosophical beliefs, membership of a faith or a lodge",
        "sparkles",
        ("religion", "religieux", "religieuse", "musulman", "musulmane", "chretien", "chretienne", "catholique",
         "protestant", "protestante", "juif", "juive", "bouddhiste", "athee", "mosquee", "synagogue", "ramadan",
         "careme", "shabbat", "voile islamique", "kippa", "pratiquant", "pratiquante", "croyant", "croyante",
         "franc-macon", "franc-maconnerie", "temoin de jehovah", "temoins de jehovah", "convictions religieuses",
         "convictions philosophiques"),
    ),
    Category(
        "SYNDICAT", Level.ELEVE, "RGPD art. 9",
        "Appartenance syndicale", "Trade union membership",
        "adhésion ou activité dans un syndicat de salariés, mandat syndical",
        "membership or activity in a workers' union, union mandate",
        "users",
        ("syndique", "syndiquee", "delegue syndical", "deleguee syndicale", "adherent syndical",
         "adherente syndicale", "section syndicale", "mandat syndical", "activite syndicale", "cgt", "cfdt",
         "force ouvriere", "cfe-cgc", "cftc", "unsa"),
    ),
    Category(
        "VIE_SEXUELLE", Level.ELEVE, "RGPD art. 9",
        "Vie ou orientation sexuelle", "Sex life or sexual orientation",
        "vie sexuelle, orientation sexuelle, identité de genre",
        "sex life, sexual orientation, gender identity",
        "heart",
        ("homosexuel", "homosexuelle", "homosexualite", "lesbienne", "bisexuel", "bisexuelle", "transgenre",
         "orientation sexuelle", "vie sexuelle", "relations sexuelles", "partenaire sexuel", "coming out",
         "coming-out", "lgbt", "identite de genre"),
    ),
    Category(
        "INFRACTION", Level.ELEVE, "RGPD art. 10",
        "Infractions et condamnations", "Offences and convictions",
        "infraction, plainte, enquête pénale, garde à vue, condamnation, casier judiciaire, détention",
        "offence, criminal complaint or investigation, police custody, conviction, criminal record, detention",
        "gavel",
        ("casier judiciaire", "condamne", "condamnee", "condamnation", "garde a vue", "mis en examen",
         "mise en examen", "incarcere", "incarceree", "detenu", "detenue", "prison", "sursis", "delit",
         "plainte penale", "porte plainte", "porter plainte", "depot de plainte", "escroquerie", "agression",
         "tribunal correctionnel", "cour d'assises", "controle judiciaire", "bracelet electronique",
         "stupefiants", "recidive", "infraction penale", "poursuites penales"),
    ),
    Category(
        "FINANCES", Level.MOYEN, f"CNIL{NNBSP}: donnée hautement personnelle",
        "Situation financière", "Financial situation",
        "dettes, surendettement, impayés, revenus ou salaire d'une personne, fichage bancaire",
        "debts, over-indebtedness, unpaid bills, a person's income or salary, banking blacklist",
        "wallet",
        ("surendettement", "surendette", "endettement", "impaye", "impayes", "interdit bancaire", "ficp",
         "saisie sur salaire", "commissaire de justice", "huissier", "recouvrement", "avis d'imposition",
         "faillite personnelle", "retablissement personnel", "pension alimentaire", "plan de surendettement",
         "salaire brut", "salaire net", "remuneration annuelle"),
    ),
    Category(
        "SOCIAL", Level.MOYEN, f"CNIL{NNBSP}: personne vulnérable",
        "Difficultés sociales", "Social hardship",
        "aides sociales, précarité, hébergement d'urgence, mesure de protection (tutelle, curatelle)",
        "welfare benefits, poverty, emergency housing, legal protection measure (guardianship)",
        "home",
        ("rsa", "revenu de solidarite", "aide sociale", "minima sociaux", "sans domicile", "sdf",
         "hebergement d'urgence", "precarite", "assistante sociale", "assistant social", "curatelle", "tutelle",
         "banque alimentaire", "restos du coeur", "restos du cœur", "expulsion locative",
         "allocation adulte handicape", "aah"),
    ),
    Category(
        "MINEUR", Level.MOYEN, "RGPD considérant 38",
        "Données d’un enfant", "Data about a child",
        "informations sur un enfant ou un mineur identifiable (scolarité, famille, comportement)",
        "information about an identifiable child or minor (school, family, behaviour)",
        "baby",
        ("mineur", "mineure", "eleve de", "collegien", "collegienne", "lyceen", "lyceenne", "ecolier",
         "ecoliere", "nourrisson", "aide sociale a l'enfance", "juge des enfants", "placement familial"),
    ),
    Category(
        "EVALUATION_RH", Level.MOYEN, f"CNIL{NNBSP}: évaluation de la personne",
        "Évaluation ou sanction", "Assessment or sanction",
        "évaluation professionnelle, avertissement, sanction disciplinaire, licenciement, conflit au travail",
        "performance review, warning, disciplinary sanction, dismissal, workplace conflict",
        "clipboard",
        ("entretien annuel", "avertissement", "mise a pied", "licenciement", "sanction disciplinaire",
         "rupture conventionnelle", "insuffisance professionnelle", "faute grave", "faute lourde",
         "periode d'essai", "objectifs non atteints", "entretien prealable", "harcelement"),
    ),
    Category(
        "LOCALISATION", Level.FAIBLE, f"CNIL{NNBSP}: vie privée",
        "Localisation et habitudes", "Location and habits",
        "déplacements, habitudes de vie ou horaires qui permettent de suivre une personne",
        "movements, daily habits or schedules that make it possible to track a person",
        "map-pin",
        ("geolocalisation", "localisation gps", "trajet quotidien", "tous les matins a", "tous les soirs a",
         "itineraire habituel", "badgeage"),
    ),
    Category(
        "RECOUPEMENT", Level.MOYEN, "RGPD considérant 26",
        "Recoupement possible", "Re-identification risk",
        "détails qui, mis ensemble (fonction rare, âge, lieu, événement), permettent de reconnaître une personne "
        "malgré le masquage",
        "details that, put together (rare job, age, place, event), let someone recognise a person despite the "
        "masking",
        "puzzle",
        (),
    ),
)

BY_CODE: dict[str, Category] = {c.code: c for c in CATEGORIES}
CODES: tuple[str, ...] = tuple(c.code for c in CATEGORIES)


def policy_level(codes: list[str] | tuple[str, ...] | set[str]) -> Level:
    """Niveau imposé par la politique pour un ensemble de catégories / policy level for a set of categories."""
    return max((BY_CODE[c].level for c in codes if c in BY_CODE), default=Level.AUCUN)


# --- Filet lexical / lexical safety net --------------------------------------------------------------------------
# Indices déterministes, indépendants du modèle : un indice que le modèle n'a pas confirmé ne masque rien, il classe
# le passage en « risque faible », à vérifier. Deterministic cues, independent of the model: an unconfirmed cue masks
# nothing, it only marks the passage "low risk", to check.


_NFD_CHUNK = 65536  # caractères normalisés d'un coup / characters normalised at once
# Diacritiques courants U+0300 à U+036F, tous Mn, nommés jamais écrits / common diacritics, all Mn, never literal.
_COMBINING_RE = re.compile("[" + chr(0x300) + "-" + chr(0x36F) + "]")
_NON_ASCII_RE = re.compile(r"[^\x00-\x7f]+")


def _nfd(text: str) -> str:
    """NFD par morceaux coupés juste avant un caractère ASCII (jamais dans une suite de diacritiques : un caractère
    ASCII ne se décompose pas et ouvre une nouvelle suite), même résultat ; `unicodedata.normalize` d'un seul tenant
    coûte bien plus que linéaire sur un long texte (2,5 s pour 6 millions de caractères, 0,03 s par morceaux).
    NFD in pieces cut just before an ASCII character (never inside a combining sequence), same result; one call on a
    long text costs far more than linear."""
    size = len(text)
    if size <= _NFD_CHUNK:
        return unicodedata.normalize("NFD", text)
    parts: list[str] = []
    pos = 0
    while pos < size:
        end = min(pos + _NFD_CHUNK, size)
        while end < size and not text[end].isascii():
            end += 1
        parts.append(unicodedata.normalize("NFD", text[pos:end]))
        pos = end
    return "".join(parts)


def _drop_marks(m: re.Match[str]) -> str:
    return "".join(ch for ch in m.group() if unicodedata.category(ch) != "Mn")


def fold(text: str) -> str:
    """Minuscules sans accents, apostrophes unifiées / lower case, no accents, unified apostrophes.

    Retire chaque caractère Mn après NFD ; les diacritiques courants d'abord, d'une seule expression, puis les autres
    dans les seuls morceaux non ASCII. Removes every Mn character after NFD: common diacritics first, in one regex,
    then the others in the non-ASCII runs only."""
    text = _nfd(text.replace("’", "'").replace("ʼ", "'").casefold())
    if text.isascii():
        return text
    text = _COMBINING_RE.sub("", text)
    if text.isascii():
        return text
    return _NON_ASCII_RE.sub(_drop_marks, text)


def _cue_regex(cues: tuple[str, ...]) -> re.Pattern[str] | None:
    if not cues:
        return None
    alts = sorted({re.escape(c) for c in cues}, key=len, reverse=True)
    # Pluriels simples tolérés (s/x) ; frontières de mot hors tiret / simple plurals; word boundaries.
    return re.compile(r"(?<![\w-])(?:" + "|".join(alts) + r")(?:s|x)?(?![\w-])")


_CUE_RE: dict[str, re.Pattern[str]] = {c.code: rx for c in CATEGORIES if (rx := _cue_regex(c.cues))}
# Âge d'un mineur : « 12 ans », « âgé de 9 ans » / a minor's age.
_MINOR_AGE_RE = re.compile(r"(?<!\d)(?:[1-9]|1[0-7])\s?ans(?![\w])")
_MINOR_CONTEXT_RE = re.compile(r"(?:age|agee|fils|fille|enfant|enfants|petit|petite|ne|nee)\b[^.\n]{0,24}$")


@dataclass(frozen=True)
class Cue:
    code: str
    start: int  # positions dans le texte d'origine / offsets in the original text
    end: int
    text: str


def _fold_with_map(text: str) -> tuple[str, list[int]]:
    """Texte replié et, pour chaque caractère replié, sa position d'origine / folded text and origin offsets."""
    chars: list[str] = []
    origin: list[int] = []
    for i, ch in enumerate(text):
        for c in fold(ch):
            chars.append(c)
            origin.append(i)
    origin.append(len(text))
    return "".join(chars), origin


def find_cues(text: str) -> list[Cue]:
    """Indices lexicaux d'un passage (positions dans `text`) / lexical cues of a passage (offsets in `text`)."""
    folded, origin = _fold_with_map(text)

    def cue(code: str, m: re.Match[str]) -> Cue:
        s, e = origin[m.start()], origin[m.end() - 1] + 1
        return Cue(code, s, e, text[s:e])

    out: list[Cue] = []
    for code, rx in _CUE_RE.items():
        out.extend(cue(code, m) for m in rx.finditer(folded))
    for m in _MINOR_AGE_RE.finditer(folded):
        if _MINOR_CONTEXT_RE.search(folded[max(0, m.start() - 30):m.start()]):
            out.append(cue("MINEUR", m))
    out.sort(key=lambda c: (c.start, c.code))
    return out


def as_public_dict(lang: str = "fr") -> list[dict]:
    """Taxonomie pour l'interface et le MCP / taxonomy for the UI and the MCP."""
    return [
        {
            "code": c.code,
            "level": c.level.code,
            "legal": c.legal,
            "label": c.label_fr if lang == "fr" else c.label_en,
            "hint": c.description_fr if lang == "fr" else c.hint_en,
            "label_fr": c.label_fr,
            "label_en": c.label_en,
            "icon": c.icon,
        }
        for c in CATEGORIES
    ]
