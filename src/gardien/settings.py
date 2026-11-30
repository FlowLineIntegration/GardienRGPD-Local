"""Réglages de l'utilisateur / user settings.

Deux fichiers, écrits de façon atomique (fichier temporaire puis `os.replace`) : `data_dir()/settings.json` (en clair)
et `data_dir()/words.bin`, chiffré par DPAPI comme la bibliothèque, qui garde les listes « toujours masquer » et « ne
jamais masquer » : ces mots (noms de clients, de patients…) sont eux-mêmes des données personnelles. Un ancien
`settings.json` qui les contient en clair est migré à la première lecture. Deux processus (interface et serveur MCP)
partagent ces fichiers ; chacun les relit dès que leur date de modification change. Une valeur invalide n'empêche
jamais le démarrage : elle est ignorée et la valeur par défaut reprend sa place. Un `words.bin` illisible (autre compte
Windows ou autre ordinateur) laisse les listes vides et n'est jamais écrasé : quand l'utilisateur change ses listes, il
est d'abord mis de côté (`words.unreadable.bin`, puis `words.unreadable-2.bin`… sans jamais remplacer un fichier déjà
mis de côté) ; si c'est impossible, rien n'est écrit.
Two files, written atomically: `settings.json` (plain) and `words.bin`, DPAPI-encrypted like the library, holding the
always-mask and never-mask lists (those words are personal data themselves). An older plain `settings.json` holding
them is migrated on first read. An invalid value never prevents start-up. An unreadable `words.bin` (another Windows
account or computer) leaves the lists empty and is never overwritten: when the user edits the lists, it is first set
aside (`words.unreadable.bin`, then `words.unreadable-2.bin`…, never replacing an earlier aside file); if that is
impossible, nothing is written.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import threading
import time
import unicodedata
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from . import config

log = logging.getLogger("gardien.settings")

# Paquets pays du moteur (INTL est toujours ajouté par le moteur) / engine country packs (INTL always added).
COUNTRIES: tuple[str, ...] = ("FR", "BE", "CH", "LU", "MC", "DE", "ES", "IT", "NL", "PT")
# Catégories que le mode « personnalisé » peut laisser en clair (catalogue de GDPRGuardian 1.0.2 ; « secrets » ne
# se coupe jamais). Categories the custom mode can leave in clear (GDPRGuardian 1.0.2 catalogue; never "secrets").
DISABLEABLE: tuple[str, ...] = (
    "personnes", "emails", "boites_fonctionnelles", "telephones", "fragments", "adresses", "dates_naissance", "iban",
    "cartes", "numeros_nationaux", "ip", "identifiants_techniques", "codes", "nombres_longs", "plaques",
    "pseudonymes",
)
# Libellés clairs de ces catégories (Réglages, rapport, avertissement du mode) / plain labels of these categories.
DISABLE_LABELS: dict[str, dict[str, str]] = {
    "personnes": {"fr": "Noms de personnes", "en": "People's names"},
    "emails": {"fr": "Adresses e-mail", "en": "E-mail addresses"},
    "boites_fonctionnelles": {"fr": "Adresses e-mail de service (contact@, rh@…)",
                              "en": "Shared e-mail addresses (contact@, hr@…)"},
    "telephones": {"fr": "Numéros de téléphone", "en": "Phone numbers"},
    "fragments": {"fr": "Fins de numéros de téléphone", "en": "Ends of phone numbers"},
    "adresses": {"fr": "Adresses postales", "en": "Postal addresses"},
    "dates_naissance": {"fr": "Dates de naissance", "en": "Dates of birth"},
    "iban": {"fr": "IBAN et RIB", "en": "IBAN and bank details"},
    "cartes": {"fr": "Cartes bancaires", "en": "Payment cards"},
    "numeros_nationaux": {"fr": "Numéros officiels (sécurité sociale, carte d’identité, passeport, SIRET…)",
                          "en": "Official numbers (social security, ID card, passport, company number…)"},
    "ip": {"fr": "Adresses IP et MAC", "en": "IP and MAC addresses"},
    "identifiants_techniques": {"fr": "Identifiants techniques et numéros de dossier ou de client",
                                "en": "Technical identifiers and file or customer numbers"},
    "codes": {"fr": "Codes en lettres et chiffres sans libellé", "en": "Letter-and-digit codes without a label"},
    "nombres_longs": {"fr": "Longues suites de chiffres sans libellé", "en": "Long runs of digits without a label"},
    "plaques": {"fr": "Plaques d’immatriculation", "en": "Number plates"},
    "pseudonymes": {"fr": "Pseudonymes et identifiants de connexion", "en": "Nicknames and login names"},
}
NNBSP = chr(0x202F)  # espace fine insécable / narrow no-break space
MAX_TERM_CHARS = 64  # limite du moteur pour une liste de termes / engine limit for a term list
MAX_TERMS = 500
_LABEL_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,30}[A-Z0-9]$")


class SettingsError(ValueError):
    """Réglage refusé, message bilingue sans donnée / refused setting, bilingual message without data."""


def fold_label(value: str) -> str:
    """« Santé mentale » → « SANTE_MENTALE » : majuscules ASCII, chiffres et « _ » / ASCII capitals, digits, "_"."""
    decomposed = unicodedata.normalize("NFKD", value.strip())
    ascii_only = "".join(c for c in decomposed if not unicodedata.combining(c)).upper()
    return re.sub(r"[^A-Z0-9]+", "_", ascii_only).strip("_")


def _clean_terms(terms: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for term in terms:
        if not isinstance(term, str):
            raise SettingsError("terme invalide / invalid term")
        term = " ".join(term.split())
        if not term:
            continue
        if len(term) > MAX_TERM_CHARS:
            raise SettingsError(f"terme trop long (> {MAX_TERM_CHARS} caractères) / term too long "
                                f"(> {MAX_TERM_CHARS} characters)")
        key = term.casefold()
        if key not in seen:
            seen.add(key)
            out.append(term)
    if len(out) > MAX_TERMS:
        raise SettingsError(f"trop de termes (> {MAX_TERMS}) / too many terms (> {MAX_TERMS})")
    return out


class MaskRule(BaseModel):
    """Mots à toujours masquer sous une même balise / words always masked under one tag (→ `deny_list`)."""

    model_config = ConfigDict(extra="forbid")

    label: str  # ex. « PROJET » → [PROJET_1]
    terms: list[str] = Field(default_factory=list)

    @field_validator("label")
    @classmethod
    def _label(cls, value: str) -> str:
        folded = fold_label(value)
        if not _LABEL_RE.match(folded):
            raise SettingsError(f"nom de balise invalide{NNBSP}: 2 à 32 lettres, chiffres ou «{NNBSP}_{NNBSP}», "
                                "commençant par une lettre / invalid tag name: 2 to 32 letters, digits or '_', "
                                "starting with a letter")
        return folded

    @field_validator("terms")
    @classmethod
    def _terms(cls, value: list[str]) -> list[str]:
        return _clean_terms(value)


class Settings(BaseModel):
    """Réglages de l'application, valeurs par défaut sûres / application settings, safe defaults."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    mode: Literal["fort", "essentiel", "personnalise"] = "fort"
    disable: list[str] = Field(default_factory=list)  # seulement en mode « personnalise » / custom mode only
    countries: list[str] = Field(default_factory=lambda: ["FR"])
    always_mask: list[MaskRule] = Field(default_factory=list)  # → deny_list
    never_mask: list[str] = Field(default_factory=list)  # → allow_list
    model_key: str = config.DEFAULT_MODEL
    low_memory: Literal["auto", "on", "off"] = "auto"
    auto_analyze: bool = True
    keep_original: bool = True  # original chiffré pour la vue « Original » / encrypted original for the view
    retention_days: int = Field(default=30, ge=0, le=365)  # 0 : l'original n'est jamais gardé / never kept
    theme: Literal["system", "light", "dark"] = "system"
    text_size: Literal["normal", "large", "xlarge"] = "normal"
    language: Literal["fr", "en"] = "fr"
    onboarding_done: bool = False

    @field_validator("disable")
    @classmethod
    def _disable(cls, value: list[str]) -> list[str]:
        chosen: set[str] = set()
        for item in value:
            name = fold_label(str(item)).lower()
            if name == "secrets":
                raise SettingsError(f"«{NNBSP}secrets{NNBSP}» ne se coupe jamais / 'secrets' can never be disabled")
            if name not in DISABLEABLE:
                # « fr / en » : `describe_error` coupe au premier « / » / split at the first " / "
                choices = ", ".join(DISABLEABLE)
                raise SettingsError(f"catégorie inconnue, choisissez parmi{NNBSP}: {choices} / unknown category, "
                                    f"choose among: {choices}")
            chosen.add(name)
        return [c for c in DISABLEABLE if c in chosen]

    @field_validator("countries")
    @classmethod
    def _countries(cls, value: list[str]) -> list[str]:
        out: list[str] = []
        for item in value:
            code = str(item).strip().upper()
            if code not in COUNTRIES:
                choices = ", ".join(COUNTRIES)
                raise SettingsError(f"pays non pris en charge, choisissez parmi{NNBSP}: {choices} / unsupported "
                                    f"country, choose among: {choices}")
            if code not in out:
                out.append(code)
        if not out:
            raise SettingsError("au moins un pays / at least one country")
        # La France est toujours incluse, comme le disent les Réglages : ses lexiques reconnaissent les noms et les
        # adresses / France is always included, as Settings says: its lexicons find names and addresses.
        return out if "FR" in out else ["FR", *out]

    @field_validator("never_mask")
    @classmethod
    def _never(cls, value: list[str]) -> list[str]:
        return _clean_terms(value)

    @field_validator("always_mask")
    @classmethod
    def _always(cls, value: list[MaskRule]) -> list[MaskRule]:
        merged: dict[str, list[str]] = {}
        for rule in value:
            merged.setdefault(rule.label, []).extend(rule.terms)
        return [MaskRule(label=label, terms=_clean_terms(terms)) for label, terms in merged.items()]

    @field_validator("model_key")
    @classmethod
    def _model(cls, value: str) -> str:
        if value not in config.MODELS:
            raise SettingsError("modèle inconnu / unknown model: " + ", ".join(config.MODELS))
        return value

    # --- Vers le moteur / to the engine --------------------------------------------------------------------------

    def deny_list(self) -> dict[str, list[str]]:
        return {rule.label: list(rule.terms) for rule in self.always_mask if rule.terms}

    def effective_disable(self) -> list[str]:
        return list(self.disable) if self.mode == "personnalise" else []

    def keeps_original(self) -> bool:
        return self.keep_original and self.retention_days > 0

    def snapshot(self) -> dict[str, Any]:
        """Réglages de protection d'un document, sans les mots de l'utilisateur / protection settings of a document,
        without the user's words (ils peuvent eux-mêmes être personnels / they may be personal themselves)."""
        return {
            "mode": self.mode,
            "countries": list(self.countries),
            "disable": self.effective_disable(),
            "always_mask_terms": sum(len(r.terms) for r in self.always_mask),
            "never_mask_terms": len(self.never_mask),
        }


# --- Lecture et écriture / load and save ---------------------------------------------------------------------------

_lock = threading.RLock()
_Stamp = tuple[tuple[int, int] | None, tuple[int, int] | None]
_cache: dict[str, tuple[_Stamp, Settings]] = {}
_words_unreadable: dict[str, bool] = {}
WORD_KEYS = ("always_mask", "never_mask")  # chiffrés dans words.bin / encrypted in words.bin
WORDS_FILE = "words.bin"
UNREADABLE_WORDS_FILE = "words.unreadable.bin"


def settings_path() -> Path:
    return config.data_dir() / "settings.json"


def words_path() -> Path:
    return config.data_dir() / WORDS_FILE


def _stamp(path: Path) -> tuple[int, int] | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size)


def _read_words(path: Path) -> tuple[dict[str, Any], bool]:
    """(listes de mots, lisible ?) depuis words.bin / (word lists, readable?) from words.bin."""
    from . import crypto

    try:
        blob = path.read_bytes()
    except FileNotFoundError:
        return {}, True
    except OSError:
        return {}, False
    try:
        if crypto.available() and blob[:4] == b"GRD0":  # jamais un blob en clair sous Windows / never plain
            raise ValueError("blob non chiffré / unencrypted blob")
        data = json.loads(crypto.unprotect(blob).decode("utf-8"))
    except (OSError, ValueError, UnicodeError):
        log.warning("words.bin illisible (autre compte ou autre ordinateur), listes de mots non appliquées / "
                    "unreadable (another account or computer?), word lists not applied")
        return {}, False
    if not isinstance(data, dict):
        return {}, False
    return {k: data[k] for k in WORD_KEYS if k in data}, True


ASIDE_FAILED = (f"Vos listes de mots n’ont pas été enregistrées{NNBSP}: l’ancien fichier des listes, illisible ici "
                "(créé sous un autre compte Windows ou sur un autre ordinateur), n’a pas pu être gardé à part. "
                "Vérifiez que le support n’est ni plein ni protégé en écriture, puis réessayez / Your word lists were "
                "not saved: the previous list file, unreadable here (made under another Windows account or on another "
                "computer), could not be kept aside. Check that the drive is not full or write-protected, then try "
                "again")
# words.bin illisible ici, mais un fichier mis de côté l'est : ses listes s'appliquent (clé FAT : le compte A, puis B,
# puis A retrouve les siennes) / unreadable words.bin, but a readable aside file: its lists apply.
_restored_aside: dict[str, Path] = {}


def _aside_names(path: Path) -> Iterator[Path]:
    """words.unreadable.bin, puis words.unreadable-2.bin… / then words.unreadable-2.bin…"""
    yield path.with_name(UNREADABLE_WORDS_FILE)
    stem, suffix = os.path.splitext(UNREADABLE_WORDS_FILE)
    for n in range(2, 1000):
        yield path.with_name(f"{stem}-{n}{suffix}")


def _readable_aside(path: Path) -> tuple[dict[str, Any], Path] | None:
    """Listes d'un fichier mis de côté que ce compte sait lire, s'il y en a un / lists of an aside file this account
    can read, if any."""
    for target in _aside_names(path):
        if not target.is_file():
            continue
        words, readable = _read_words(target)
        if readable and words:
            return words, target
    return None


def _same_bytes(a: Path, b: Path) -> bool:
    try:
        return os.path.samefile(a, b) or a.read_bytes() == b.read_bytes()
    except OSError:
        return False


def _set_aside(path: Path) -> None:
    """Met de côté un words.bin illisible ici, sans jamais remplacer un fichier déjà mis de côté (FAT : le compte A,
    puis B, puis A garde les listes de chacun) ni le garder deux fois. Lève `SettingsError` si c'est impossible : les
    nouvelles listes ne sont alors pas écrites. Sets an unreadable words.bin aside, never replacing an earlier aside
    file nor keeping it twice; raises `SettingsError` when impossible, and the new lists are then not written."""
    for target in _aside_names(path):
        if target.exists():
            if _same_bytes(path, target):
                return  # déjà gardé à part / already kept aside
            continue
        try:
            os.link(path, target)  # échoue si la cible existe : rien n'est remplacé / fails if it exists
        except FileExistsError:
            continue
        except OSError:  # liens impossibles (certains systèmes de fichiers) / no hard links on this file system
            if target.exists():
                continue
            try:
                os.rename(path, target)  # Windows : jamais par-dessus un fichier / never over a file
            except FileExistsError:
                continue
            except OSError as exc:
                log.warning("words.bin illisible non mis de côté / unreadable words.bin not set aside: %s",
                            type(exc).__name__)
                raise SettingsError(ASIDE_FAILED) from None
            return
        return
    raise SettingsError(ASIDE_FAILED)


def _write_words(words: dict[str, Any]) -> None:
    from . import crypto

    path = words_path()
    blob = crypto.protect(json.dumps(words, ensure_ascii=False).encode("utf-8"))  # avant la mise de côté / first
    if _words_unreadable.get(str(path)) and path.exists():  # garder la version illisible ici / keep it aside
        _set_aside(path)
    atomic_write_bytes(path, blob)
    _words_unreadable[str(path)] = False
    restored = _restored_aside.pop(str(path), None)
    if restored is not None:  # ses listes sont maintenant dans words.bin / its lists are now in words.bin
        with contextlib.suppress(OSError):
            restored.unlink()


def _write_settings_file(path: Path, data: dict[str, Any]) -> None:
    plain = {k: v for k, v in data.items() if k not in WORD_KEYS}
    atomic_write_text(path, json.dumps(plain, ensure_ascii=False, indent=2) + "\n")


def _tolerant(raw: Any) -> Settings:
    """Valeurs valides du fichier, défaut pour les autres / valid values from the file, default for the others."""
    if not isinstance(raw, dict):
        return Settings()
    try:
        return Settings.model_validate(raw)
    except ValidationError:
        pass
    good: dict[str, Any] = {}
    for key, value in raw.items():
        if key not in Settings.model_fields:
            continue
        try:
            Settings.model_validate({key: value})
        except ValidationError:
            log.warning("réglage ignoré / setting ignored: %s", key)
            continue
        good[key] = value
    return Settings.model_validate(good)


def load_settings() -> Settings:
    """Réglages courants (relus si un des deux fichiers a changé) / current settings (re-read when a file changed)."""
    path, wpath = settings_path(), words_path()
    with _lock:
        stamp: _Stamp = (_stamp(path), _stamp(wpath))
        cached = _cache.get(str(path))
        if cached is not None and stamp != (None, None) and cached[0] == stamp:
            return cached[1].model_copy(deep=True)
        if stamp == (None, None):
            _words_unreadable[str(wpath)] = False
            return Settings()
        raw: Any = {}
        if stamp[0] is not None:
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                log.warning("settings.json illisible, valeurs par défaut / unreadable, defaults used")
                raw = {}
        raw = dict(raw) if isinstance(raw, dict) else {}
        plain_words = {k: raw.pop(k) for k in WORD_KEYS if k in raw}  # ancien format en clair / old plain format
        words, readable = _read_words(wpath)
        _words_unreadable[str(wpath)] = not readable
        _restored_aside.pop(str(wpath), None)
        if not readable and (found := _readable_aside(wpath)) is not None:
            words, _restored_aside[str(wpath)] = found  # ses propres listes, gardées à part / own lists, kept aside
        value = _tolerant({**raw, **(plain_words or words)})
        if plain_words:
            stamp = _migrate_words(path, raw, value) or stamp
        _cache[str(path)] = (stamp, value)
        return value.model_copy(deep=True)


def _migrate_words(path: Path, raw: dict[str, Any], value: Settings) -> _Stamp | None:
    """Ancien settings.json avec les mots en clair : mots vers words.bin (chiffré), puis settings.json sans eux / old
    plain file: words to the encrypted words.bin, then settings.json without them."""
    dump = value.model_dump(mode="json")
    try:
        _write_words({k: dump[k] for k in WORD_KEYS})
        _write_settings_file(path, raw)
    except (OSError, SettingsError) as exc:  # réessayée au prochain chargement / retried on the next load
        log.warning("migration des listes de mots impossible / word list migration failed: %s", type(exc).__name__)
        return None
    log.info("listes de mots chiffrées dans words.bin / word lists moved to the encrypted words.bin")
    return (_stamp(path), _stamp(words_path()))


def atomic_write_text(path: Path, text: str) -> None:
    """Écriture atomique d'un texte UTF-8 (fins de ligne « \\n ») / atomic write of a UTF-8 text."""
    atomic_write_bytes(path, text.encode("utf-8"))


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Écriture atomique (temporaire + `os.replace`, réessayée si Windows verrouille un instant le fichier) / atomic
    write (temporary + `os.replace`, retried when Windows briefly locks the file)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    with open(tmp, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    for attempt in range(20):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == 19:
                with contextlib.suppress(OSError):
                    tmp.unlink()
                raise
            time.sleep(0.05)


def describe_error(exc: ValueError) -> dict[str, str]:
    """Erreur de réglage → {"code", "fr", "en"} pour l'API / setting error → API error body."""
    message = str(exc)
    if isinstance(exc, ValidationError) and exc.errors():
        first = exc.errors()[0]
        message = str(first.get("msg", ""))
        message = message.removeprefix("Value error, ")
        loc = ".".join(str(p) for p in first.get("loc", ()))
        if loc and " / " not in message:
            message = f"{loc}{NNBSP}: valeur invalide / {loc}: invalid value"
    fr, sep, en = message.partition(" / ")
    return {"code": "invalid_settings", "fr": fr.strip() or "Réglage invalide", "en": (en if sep else fr).strip()
            or "Invalid setting"}


def save_settings(patch: dict) -> Settings:
    """Valide et fusionne `patch`, écrit le fichier, rend la nouvelle valeur / validates, merges, writes, returns.

    Lève `SettingsError` (ou `pydantic.ValidationError`, toutes deux des `ValueError`) sans rien écrire.
    Raises `SettingsError` (or `pydantic.ValidationError`, both `ValueError`) without writing anything.
    """
    if not isinstance(patch, dict):
        raise SettingsError("objet attendu / object expected")
    unknown = sorted(set(patch) - set(Settings.model_fields))
    if unknown:
        raise SettingsError("réglage inconnu / unknown setting: " + ", ".join(k[:40] for k in unknown))
    with _lock:
        current = load_settings().model_dump(mode="json")
        current.update(patch)
        value = Settings.model_validate(current)
        path, wpath = settings_path(), words_path()
        dump = value.model_dump(mode="json")
        # words.bin illisible ici : il n'est mis de côté (jamais écrasé) que si l'utilisateur change ses listes /
        # unreadable here: set aside (never overwritten) only when the user changes the lists.
        if not _words_unreadable.get(str(wpath)) or any(k in patch for k in WORD_KEYS):
            _write_words({k: dump[k] for k in WORD_KEYS})
        _write_settings_file(path, dump)
        _cache[str(path)] = ((_stamp(path), _stamp(wpath)), value)
        return value.model_copy(deep=True)
