"""Refus de l'export dans le format du document, en français et en anglais / same-format export refusals.

Chaque refus a un code stable et une phrase claire dans les deux langues (contrat §2.8). Les messages ne citent jamais
le document : un code et des comptes seulement. Every refusal has a stable code and a plain sentence in both
languages (contract §2.8). Messages never quote the document: a code and counts only.
"""

from __future__ import annotations

NNBSP = chr(0x202F)  # espace fine insécable (typographie française) / narrow no-break space (French typography)


class SamefmtError(Exception):
    """Refus sûr à afficher (aucune donnée du document) / safe-to-display refusal (no document data)."""

    def __init__(self, code: str, fr: str | None = None, en: str | None = None) -> None:
        if fr is None or en is None:
            table: dict[str, tuple[str, str]] = globals().get("REASONS", {})
            fr, en = table.get(code) or table.get("file_internal", ("", ""))
        super().__init__(f"{fr} / {en}")
        self.code = code
        self.fr = fr
        self.en = en

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "fr": self.fr, "en": self.en}


_ALL = (
    SamefmtError("file_not_supported", "Ce format n’a pas de fichier avec sa mise en page.",
                 "This format has no file with its layout."),
    SamefmtError("file_disabled", "La mise en page de ce format n’est pas encore reprise.",
                 "This format's layout is not carried over yet."),
    SamefmtError("older_document", f"Document ajouté avant cette version de Gardien{NNBSP}: ajoutez-le de nouveau "
                 "pour obtenir le fichier avec sa mise en page.",
                 "Document added before this version of Gardien: add it again to get the file with its layout."),
    SamefmtError("file_engine_version", "Cette version du moteur de protection ne permet pas de recréer le fichier.",
                 "This version of the protection engine cannot rebuild the file."),
    SamefmtError("file_unreadable", "Une partie du fichier n’a pas pu être lue.",
                 "Part of the file could not be read."),
    SamefmtError("file_kind_mismatch", "Le contenu du fichier ne correspond pas à son extension.",
                 "The file's content does not match its extension."),
    SamefmtError("file_positions", "Les identifiants masqués n’ont pas pu être replacés dans le fichier.",
                 "The masked identifiers could not be put back into the file."),
    SamefmtError("file_unchecked_text", "Une partie du texte n’a pas pu être vérifiée dans le fichier.",
                 "Part of the text could not be checked in the file."),
    SamefmtError("file_incomplete_read", "Le tableur n’a été lu qu’en partie (trop de cellules, ou feuille "
                 "illisible).", "The spreadsheet was only partly read (too many cells, or an unreadable sheet)."),
    SamefmtError("file_residual", "Un texte masqué restait visible dans le fichier.",
                 "A masked text was still visible in the file."),
    SamefmtError("file_structure", "Le fichier recréé n’a pas passé les contrôles de cohérence.",
                 "The rebuilt file failed the consistency checks."),
    SamefmtError("file_too_large", "Le fichier recréé serait trop volumineux (50 Mo au plus).",
                 "The rebuilt file would be too large (50 MB at most)."),
    SamefmtError("file_timeout", "La création du fichier a pris trop de temps.", "Building the file took too long."),
    SamefmtError("file_sandbox", "Le processus isolé qui crée le fichier n’a pas répondu.",
                 "The isolated process that builds the file did not answer."),
    SamefmtError("file_internal", "Erreur interne pendant la création du fichier.",
                 "Internal error while building the file."),
    # Création différée après « ready » (contrat partagé F4/F5) / build deferred after "ready" (shared contract).
    SamefmtError("file_preparing", f"Le fichier est encore en préparation{NNBSP}; réessayez dans un instant.",
                 "The file is still being prepared; try again in a moment."),
    SamefmtError("file_interrupted", "La préparation du fichier a été interrompue (Gardien a été fermé). Ajoutez de "
                 "nouveau le document pour obtenir le fichier.",
                 "Preparing the file was interrupted (Gardien was closed). Add the document again to get the file."),
)
REASONS: dict[str, tuple[str, str]] = {e.code: (e.fr, e.en) for e in _ALL}
CODES: tuple[str, ...] = tuple(REASONS)


def reason(code: str) -> dict[str, str]:
    """{"code", "fr", "en"} d'un code ; un code inconnu devient « file_internal » / of a code; unknown → internal."""
    if code not in REASONS:
        code = "file_internal"
    fr, en = REASONS[code]
    return {"code": code, "fr": fr, "en": en}
