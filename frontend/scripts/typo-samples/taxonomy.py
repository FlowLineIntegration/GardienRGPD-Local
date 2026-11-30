"""Échantillon de non-régression : un fichier nommé taxonomy.py, dont les définitions hint_fr (entrée du modèle) et
les indices lexicaux (cues) ne sont pas lus ; les autres textes le sont. Une ligne qui finit par le commentaire
report doit être signalée, aucune autre. Lu par tests/typography.test.ts, jamais exécuté.
Regression sample: a file named taxonomy.py, whose hint_fr definitions (model input) and lexical cues are not read;
its other texts are. A line ending with the report comment must be reported, no other line.
"""

from dataclasses import dataclass, field

NNBSP = chr(0x202F)  # espace fine insécable / narrow no-break space


@dataclass(frozen=True)
class Category:
    code: str
    level: int
    legal: str
    label_fr: str
    label_en: str
    hint_fr: str
    hint_en: str
    icon: str
    cues: tuple[str, ...] = field(default_factory=tuple)


CATEGORIES = (
    Category(
        "FINANCES", 2, f"CNIL{NNBSP}: donnée hautement personnelle",
        "Situation d'une personne", "A person's situation",  # report
        "dettes, impayés, revenus ou salaire d'une personne",
        "debts, unpaid bills, a person's income",
        "wallet",
        ("avis d'imposition", "hebergement d'urgence"),
    ),
    Category(
        code="MINEUR", level=2, legal="RGPD considérant 38",
        label_fr="Données d'un enfant",  # report
        label_en="Data about a child",
        hint_fr="informations sur l'enfant d'une personne", hint_en="information about a child", icon="baby",
        cues=("aide sociale a l'enfance", "juge d'instruction"),
    ),
    Category(
        "SOCIAL", 2, "CNIL : personne vulnérable",  # report
        "Difficultés sociales", "Social hardship",
        "aides sociales, précarité, hébergement d'urgence",
        "welfare benefits, poverty, emergency housing",
        "home",
    ),
)
