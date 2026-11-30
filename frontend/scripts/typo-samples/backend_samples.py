"""Échantillons de non-régression de scripts/check-typography.mjs pour le Python : une ligne qui finit par le
commentaire report doit être signalée (à cette ligne : celle du premier littéral d'un message joint), aucune autre.
Lu par tests/typography.test.ts, jamais exécuté ; textes fictifs.
Regression samples of the checker for Python: a line ending with the report comment must be reported (at that line:
the first literal of a joined message), no other line. Read by tests/typography.test.ts, never run; fictitious text.
"""

import fnmatch
import re
from pathlib import Path

NNBSP = chr(0x202F)  # espace fine insécable / narrow no-break space
X = "valeur"


def publish(**messages: str) -> None:
    """Tient lieu d'un appel qui publie un message / stands for a call that publishes a message."""


# (a) Une barre échappée avant d, s ou w ne fait pas une expression régulière / an escaped backslash is no regex.
A1 = "Dossier introuvable : C:\\donnees"  # report
A2 = "Dossier introuvable : C:\\src"  # report
A3 = "Copiez le fichier dans le dossier :\n  C:\\Users\\wanda"  # report
A4 = r"^\s*Erreur : (\d+)$"
A5 = f"Dossier introuvable{NNBSP}: C:\\donnees"

# (b) Français sans accent : un mot fort suffit, ou deux faibles / unaccented French: one strong or two weak words.
B1 = "Erreur : %s"  # report
B2 = "Impossible de lire le fichier : %s"  # report
B3 = "Lecture impossible : %s"  # report
B4 = "Analyse terminee ; voir le registre"  # report
B5 = "Vos listes de mots sont pretes !"  # report
B6 = "Press any key to continue : now"
B7 = "The dossier is ready ; see the log"
B8 = "Usage : gardien serve [--port N]"
B9 = "Run du -sh on the data folder ; then retry"
B10 = "Les Paul guitar : model"
B11 = "Analysis impossible : the model is missing"
B12 = "de-identified data : see the log"

# (c) Suite d'une valeur « fr » écrite sur deux lignes / continuation literal of a two-line "fr" value.
C1 = {"fr": "La premiere partie du message, "  # report
            "suite : X", "en": "First part, then: X"}
C2 = {"fr": "La premiere partie du message, "
            f"suite{NNBSP}: X", "en": "First part, then: X"}

# (d) Signe coupé entre deux littéraux joints / sign split across implicitly concatenated literals.
D1 = ("Le fichier est verrouille "  # report
      ": attendez")
D2 = ("Le fichier est verrouille"
      f"{NNBSP}: attendez")
D3 = ["Le dossier est plein ",  # deux éléments d'une liste, pas un message / two list items, not one message
      "; videz-le"]

# (e) Signe partagé « FR / EN : X » / the shared sign of "FR / EN : X".
E1 = f"Risque du document / document risk : {X}"  # report
E2 = f"Risque du document / document risk{NNBSP}: {X}"
E3 = "Fichier introuvable / File not found: x"
E4 = "Erreur / Error : x"  # report

# Apostrophe (C22) : une élision française écrite avec ' / a French elision written with '.
P1 = "Le dossier d'origine est introuvable."  # report
P2 = "Le dossier d’origine est introuvable."
P3 = "Analyse impossible / Analysis failed: the model's answer was unreadable"
P4 = f"ÉCHEC / FAILED{NNBSP}: le serveur ne s'arrête pas / the server doesn't stop"  # report
P5 = "Gardien RGPD's data folder (\"donnees\") belongs to another Windows account."
P6 = {"fr": "Aujourd'hui, rien n'a changé", "en": "Today, nothing changed"}  # report
publish(fr="Impossible d'ouvrir le fichier", en="Cannot open the file")  # report
P7 = ("## Données fictives uniquement / Fictitious data only\n"  # report
      "N'y mettez jamais un nom réel.\n")

# Ce qui n'est pas du texte : jamais signalé / what is not text: never reported.
N1 = re.compile("l'origine|d'origine : x")  # expression régulière / regular expression
N2 = re.search("qu'il|qu'elle", X)
N3 = sorted(Path().glob("Lisez-moi d'abord*.txt"))  # motif de nom de fichier / file-name pattern
N4 = fnmatch.fnmatch(X, "Mode d'emploi*.pdf")
N5 = "# -*- coding: utf-8 -*-\n# Généré par un outil : ne pas modifier.\n"  # source générée / generated source
N6 = """Entre triples guillemets : jamais lu, même avec l'apostrophe droite."""
N7 = "fr / en"
