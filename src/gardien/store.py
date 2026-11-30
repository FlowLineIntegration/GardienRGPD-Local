"""Bibliothèque : SQLite, coffre chiffré et registre / library: SQLite, encrypted vault and journal.

- `data_dir()/library.sqlite` (mode WAL, délai d'attente : l'interface et le serveur MCP la partagent) : une ligne par
  document, sans contenu ; même le titre (identifiants déjà masqués) y est chiffré, car il peut révéler un sens (« arrêt
  maladie… ») ;
- `data_dir()/vault/<doc_id>/<sorte>.bin` : textes et analyses, chiffrés par DPAPI (clé de la session Windows) ;
- registre (RGPD art. 5.2, responsabilité) : actions, comptes et codes, JAMAIS de contenu, de titre ni de nom.
- `data_dir()/library.sqlite` (WAL mode, busy timeout: the UI and the MCP server share it): one row per document,
  no content; even the title (identifiers already masked) is encrypted, since it can reveal meaning;
- `vault/<doc_id>/<kind>.bin`: texts and analyses, DPAPI-encrypted (Windows session key);
- journal (GDPR Art. 5.2, accountability): actions, counts and codes, NEVER content, title or name.

Effacement : la ligne est supprimée d'abord, puis chaque fichier est réécrit avec des zéros et supprimé ; un dossier du
coffre sans ligne (effacement interrompu) est effacé au démarrage et par la maintenance. Sur un SSD, l'usure répartie
peut garder d'anciens blocs : ils restent chiffrés par DPAPI. Deletion: the row goes first, then each file is
overwritten with zeros and removed; a vault folder without a row (interrupted deletion) is erased at start-up and by
the maintenance loop. On an SSD, wear levelling may keep old blocks: they stay DPAPI-encrypted.

Verrou par document (`Library.lock`) : fils et processus (interface, serveur MCP) ne lisent-modifient-écrivent un
document que l'un après l'autre (fichier `locks/<doc_id>.lock`, verrou du système). Per-document lock across threads
and processes (an OS lock on `locks/<doc_id>.lock`): read-modify-write of a document happens one at a time.
"""

from __future__ import annotations

import contextlib
import csv
import io
import json
import logging
import os
import re
import secrets
import sqlite3
import threading
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from . import config, crypto, taxonomy

log = logging.getLogger("gardien.store")

NNBSP = chr(0x202F)  # espace fine insécable des textes français / narrow no-break space of French text
SCHEMA_VERSION = 3
# Titre vérifié à l'import contre les valeurs masquées du texte (pipeline) : « clear » (gardé tel quel), « masked »
# (valeurs remplacées par leur balise), « neutral » (titre neutre) ; NULL : jamais vérifié (document d'avant le
# schéma 3, import en cours ou en échec), alors tout ce qui sort de l'application dit le titre neutre. Title checked
# at import against the masked values of the text; NULL: never checked, then everything leaving the app uses the
# neutral title.
TITLE_STATES = ("clear", "masked", "neutral")
# protected_file : le fichier protégé dans le format du document ; protected_file_map : sa carte d'ancrage (positions
# seulement, jamais de texte). Ils vivent avec le document, jamais effacés par la conservation (comme protected_md).
# protected_file: the protected same-format file; protected_file_map: its anchor map (offsets only, never text). They
# live with the document and are never purged by retention (like protected_md).
BLOB_KINDS = frozenset({"original_md", "protected_md", "final_md", "spans", "sections", "analysis", "report",
                        "decisions", "protected_file", "protected_file_map"})
STATUSES = ("converting", "anonymizing", "ready", "queued", "analyzing", "analyzed", "error")
RISKS = ("aucun", "faible", "moyen", "eleve")
# Issue d'une analyse gardée en base (« queued »/« running » viennent de l'état, « unavailable » de l'IA locale) /
# stored analysis outcome ("queued"/"running" come from the status, "unavailable" from the local AI).
ANALYSIS_STATES = ("none", "done", "partial", "error")
TRANSIENT = ("converting", "anonymizing", "queued", "analyzing")
LOCK_TIMEOUT_S = 30.0
SOURCES = ("app", "claude", "paste")
DOC_ID_RE = re.compile(r"^d_[0-9a-f]{10}$")
_CODE_RE = re.compile(r"^[A-Za-z0-9_.:\-]{1,64}$")
_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
_REDACTED = "[retiré]"
BOM = chr(0xFEFF)  # marque d'ordre des octets : Excel lit alors l'UTF-8 / byte order mark: Excel then reads UTF-8

_SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    title BLOB NOT NULL,
    kind TEXT NOT NULL,
    source TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    updated_by INTEGER,
    owner_pid INTEGER,
    size_bytes INTEGER NOT NULL DEFAULT 0,
    pages INTEGER,
    chars INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    risk TEXT,
    identifiers_masked INTEGER NOT NULL DEFAULT 0,
    sensitive_sections INTEGER NOT NULL DEFAULT 0,
    pending_decisions INTEGER NOT NULL DEFAULT 0,
    original_available INTEGER NOT NULL DEFAULT 0,
    original_expires_at TEXT,
    error TEXT,
    progress TEXT,
    settings TEXT NOT NULL DEFAULT '{}',
    analysis_state TEXT,
    owner_started REAL,
    cancel_requested INTEGER NOT NULL DEFAULT 0,
    title_state TEXT
);
CREATE INDEX IF NOT EXISTS idx_documents_created ON documents(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_documents_updated ON documents(updated_at);
CREATE INDEX IF NOT EXISTS idx_documents_status ON documents(status);
CREATE INDEX IF NOT EXISTS idx_documents_risk ON documents(risk);
CREATE INDEX IF NOT EXISTS idx_documents_expiry ON documents(original_expires_at)
    WHERE original_expires_at IS NOT NULL;
CREATE TABLE IF NOT EXISTS journal (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    action TEXT NOT NULL,
    doc_id TEXT,
    source TEXT NOT NULL,
    details TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_journal_at ON journal(at DESC);
CREATE INDEX IF NOT EXISTS idx_journal_doc ON journal(doc_id);
"""

# Colonnes ajoutées par la version 2 du schéma / columns added by schema version 2.
_V2_COLUMNS = (("analysis_state", "TEXT"), ("owner_started", "REAL"),
               ("cancel_requested", "INTEGER NOT NULL DEFAULT 0"))
# Colonne ajoutée par la version 3 : titre vérifié (TITLE_STATES) / column added by version 3: checked title.
_V3_COLUMNS = (("title_state", "TEXT"),)

_UPDATABLE = frozenset({
    "title", "kind", "source", "size_bytes", "pages", "chars", "status", "risk", "identifiers_masked",
    "sensitive_sections", "pending_decisions", "original_available", "original_expires_at", "error", "progress",
    "settings", "owner_pid", "owner_started", "analysis_state", "cancel_requested", "title_state",
})
_COLUMNS = ("id, title, kind, source, created_at, updated_at, updated_by, owner_pid, size_bytes, pages, chars, status, "
            "risk, identifiers_masked, sensitive_sections, pending_decisions, original_available, "
            "original_expires_at, error, progress, settings, analysis_state, owner_started, cancel_requested, "
            "title_state")


class StoreError(Exception):
    """Erreur de la bibliothèque, message bilingue sûr / library error, safe bilingual message."""

    def __init__(self, code: str, message_fr: str, message_en: str, http_status: int | None = None) -> None:
        super().__init__(f"{message_fr} / {message_en}")
        self.code = code
        self.fr = message_fr
        self.en = message_en
        if http_status is not None:
            self.http_status = http_status

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "fr": self.fr, "en": self.en}


def now_iso(moment: datetime | None = None) -> str:
    """Horodatage UTC « 2026-11-29T10:00:00.123Z » (lisible par JavaScript, triable) / UTC timestamp."""
    moment = (moment or datetime.now(UTC)).astimezone(UTC)
    return moment.strftime("%Y-%m-%dT%H:%M:%S.") + f"{moment.microsecond // 1000:03d}Z"


def _check_id(doc_id: str) -> str:
    if not isinstance(doc_id, str) or not DOC_ID_RE.match(doc_id):
        raise StoreError("invalid_id", "Identifiant de document invalide", "Invalid document id")
    return doc_id


def _check_kind(kind: str) -> str:
    if kind not in BLOB_KINDS:
        raise StoreError("invalid_blob", "Sorte de contenu inconnue", "Unknown content kind")
    return kind


def _safe_value(value: Any, depth: int = 0) -> Any:
    """Valeur admise au registre : nombres, booléens, codes courts ; jamais un texte libre / journal-safe value."""
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, str):
        return value if _CODE_RE.match(value) else _REDACTED
    if depth >= 2:
        return _REDACTED
    if isinstance(value, list | tuple | set | frozenset):
        return [_safe_value(v, depth + 1) for v in list(value)[:50]]
    if isinstance(value, dict):
        out = {}
        for k, v in list(value.items())[:60]:
            key = str(k)
            if _CODE_RE.match(key):
                out[key] = _safe_value(v, depth + 1)
        return out
    return _REDACTED


def shred(path: Path) -> None:
    """Réécrit le fichier avec des zéros, puis le supprime (réessayé si Windows le verrouille un instant) /
    overwrites the file with zeros, then deletes it (retried while Windows briefly locks it)."""
    for attempt in range(10):
        try:
            size = path.stat().st_size
            with open(path, "r+b", buffering=0) as fh:
                zeros = b"\0" * 65536
                left = size
                while left > 0:
                    left -= fh.write(zeros[:min(left, len(zeros))])
                os.fsync(fh.fileno())
            path.unlink()
            return
        except FileNotFoundError:
            return
        except PermissionError:
            if attempt == 9:
                raise
            time.sleep(0.05)


def process_started(pid: int | None = None) -> float | None:
    """Heure de création d'un processus (le nôtre par défaut), pour reconnaître un pid recyclé / process create time,
    to tell a recycled pid apart."""
    try:
        import psutil

        return float(psutil.Process(pid).create_time()) if pid is not None else float(
            psutil.Process().create_time())
    except Exception:  # psutil absent ou processus disparu / psutil missing or process gone
        return None


def process_alive(pid: Any, started: Any = None) -> bool:
    """Le processus `pid` existe et c'est bien celui créé à `started` (± 1 s) / the process exists and is the same.

    Sans `started` (lignes anciennes), seul le pid est vérifié / without `started` (old rows) only the pid is checked.
    """
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    try:
        import psutil
    except ImportError:  # pragma: no cover - dépendance du projet : prudence, on le croit vivant / assume alive
        return True
    try:
        proc = psutil.Process(pid)
        if started is not None and abs(proc.create_time() - float(started)) > 1.0:
            return False
        return proc.is_running() and proc.status() != psutil.STATUS_ZOMBIE
    except (psutil.Error, ValueError, TypeError, OverflowError, OSError):
        return False


def _busy() -> StoreError:
    return StoreError("busy", f"Document occupé ailleurs (autre fenêtre ou Claude){chr(0x202F)}: réessayez",
                      "Document busy elsewhere (another window or Claude): try again", 409)


def _try_lock_file(fh: Any) -> bool:
    try:
        fh.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:  # pragma: no cover - application Windows / Windows application
            import fcntl

            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _unlock_file(fh: Any) -> None:
    with contextlib.suppress(OSError):
        fh.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        else:  # pragma: no cover
            import fcntl

            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    with contextlib.suppress(OSError):
        fh.close()


class _DocLock:
    """Verrou réentrant d'un document : fils de ce processus (RLock) et autres processus (verrou de fichier du système,
    pris par l'appel le plus extérieur) / re-entrant per-document lock: threads (RLock) and processes (OS file lock,
    taken by the outermost acquire)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._rlock = threading.RLock()
        self._depth = 0
        self._fh: Any = None

    def acquire(self, timeout: float, *, blocking: bool = True) -> bool:
        deadline = time.monotonic() + max(0.0, timeout)
        got = self._rlock.acquire(timeout=max(0.0, timeout)) if blocking else self._rlock.acquire(blocking=False)
        if not got:
            if blocking:
                raise _busy()
            return False
        try:
            if self._depth == 0:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                fh = open(self.path, "a+b")  # noqa: SIM115 - fermé par release / closed by release
                while not _try_lock_file(fh):
                    if not blocking or time.monotonic() >= deadline:
                        fh.close()
                        if not blocking:
                            self._rlock.release()
                            return False
                        raise _busy()
                    time.sleep(0.02)
                self._fh = fh
        except BaseException:
            self._rlock.release()
            raise
        self._depth += 1
        return True

    def release(self) -> None:
        self._depth -= 1
        if self._depth == 0 and self._fh is not None:
            _unlock_file(self._fh)
            self._fh = None
        self._rlock.release()


class Library:
    """Bibliothèque de documents d'un dossier de données / document library of one data folder."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = Path(root) if root is not None else config.data_dir()
        self.root.mkdir(parents=True, exist_ok=True)
        self.vault = self.root / "vault"
        self.vault.mkdir(exist_ok=True)
        self.db_path = self.root / "library.sqlite"
        self.locks_dir = self.root / "locks"
        self._lock = threading.RLock()
        self._pid = os.getpid()
        self._started = process_started()
        self._doc_locks: dict[str, _DocLock] = {}
        self._doc_locks_guard = threading.Lock()
        self._db = sqlite3.connect(self.db_path, timeout=15.0, isolation_level=None, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA busy_timeout = 15000")
        mode = self._db.execute("PRAGMA journal_mode = WAL").fetchone()[0]
        if str(mode).lower() != "wal":
            log.warning("SQLite sans WAL / without WAL: %s", mode)
        self._db.execute("PRAGMA synchronous = NORMAL")
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.execute("PRAGMA secure_delete = ON")  # pages libérées remises à zéro / freed pages zeroed
        self._migrate()

    # --- Schéma / schema ---------------------------------------------------------------------------------------

    def _migrate(self) -> None:
        """Schéma créé ou mis à jour dans une transaction d'écriture (deux processus peuvent ouvrir la bibliothèque
        en même temps : la version est relue sous verrou) / schema created or upgraded in a write transaction (the
        version is read again under the lock, since two processes may open the library at once)."""
        with self._lock:
            version = self._db.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise StoreError("schema_too_new",
                                 "Bibliothèque créée par une version plus récente de Gardien RGPD",
                                 "Library created by a newer version of GDPR Guardian")
            if version >= SCHEMA_VERSION:
                return
            self._db.execute("BEGIN IMMEDIATE")
            try:
                version = self._db.execute("PRAGMA user_version").fetchone()[0]
                if version < 1:
                    for statement in _SCHEMA.split(";"):
                        if statement.strip():
                            self._db.execute(statement)
                else:  # 1 → 2 : issue d'analyse, propriétaire, annulation ; 2 → 3 : titre vérifié / checked title
                    have = {r[1] for r in self._db.execute("PRAGMA table_info(documents)")}
                    for name, decl in (*(_V2_COLUMNS if version < 2 else ()), *_V3_COLUMNS):
                        if name not in have:
                            self._db.execute(f"ALTER TABLE documents ADD COLUMN {name} {decl}")
                if version < SCHEMA_VERSION:
                    self._db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise

    @property
    def pid(self) -> int:
        """Processus inscrit comme auteur et propriétaire des travaux / process recorded as writer and owner."""
        return self._pid

    @property
    def started(self) -> float | None:
        """Heure de création de ce processus (avec `pid`, reconnaît un pid recyclé) / creation time of this process
        (with `pid`, tells a recycled pid apart)."""
        return self._started

    def close(self) -> None:
        with self._lock, contextlib.suppress(sqlite3.Error):
            self._db.close()

    @contextlib.contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        """Transaction d'écriture (BEGIN IMMEDIATE) / write transaction."""
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield self._db
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            self._db.execute("COMMIT")

    # --- Lignes / rows -------------------------------------------------------------------------------------------

    def _title(self, blob: bytes | None) -> str:
        if not blob:
            return "document"
        try:
            return crypto.unprotect(bytes(blob)).decode("utf-8")
        except (OSError, ValueError, UnicodeDecodeError):
            return "document"

    @staticmethod
    def _analysis_state(row: sqlite3.Row) -> str:
        """État d'analyse public d'une ligne : « queued »/« running » d'après l'état du document, sinon l'issue gardée
        (« none » si aucune) / public analysis state of a row: from the status while queued/running, else the stored
        outcome. « unavailable » (IA locale absente) n'est connu que du détail / only the detail knows it."""
        if row["status"] == "queued":
            return "queued"
        if row["status"] == "analyzing":
            return "running"
        stored = row["analysis_state"]
        return stored if stored in ANALYSIS_STATES else "none"

    def _summary(self, row: sqlite3.Row) -> dict:
        error = json.loads(row["error"]) if row["error"] else None
        progress = json.loads(row["progress"]) if row["progress"] else None
        return {
            "id": row["id"],
            "title": self._title(row["title"]),
            "kind": row["kind"],
            "source": row["source"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "size_bytes": int(row["size_bytes"] or 0),
            "pages": row["pages"],
            "chars": int(row["chars"] or 0),
            "status": row["status"],
            "risk": row["risk"],
            "identifiers_masked": int(row["identifiers_masked"] or 0),
            "sensitive_sections": int(row["sensitive_sections"] or 0),
            "pending_decisions": int(row["pending_decisions"] or 0),
            "original_available": bool(row["original_available"]),
            "original_expires_at": row["original_expires_at"],
            "error": error,
            "progress": progress,
            "analysis_state": self._analysis_state(row),
        }

    def create(self, *, title: str, kind: str, source: str, size_bytes: int, settings: dict,
               status: str = "converting") -> str:
        """Nouvelle ligne ; rend l'identifiant « d_xxxxxxxxxx » / new row; returns the id."""
        if source not in SOURCES:
            source = "app"
        if status not in STATUSES:
            raise StoreError("invalid_status", "État inconnu", "Unknown status")
        stamp = now_iso()
        with self._tx() as db:
            for _ in range(10):
                doc_id = "d_" + secrets.token_hex(5)
                if db.execute("SELECT 1 FROM documents WHERE id = ?", (doc_id,)).fetchone() is None:
                    break
            else:  # pragma: no cover - 10 collisions sur 2^40 / 10 collisions out of 2^40
                raise StoreError("id_collision", "Identifiant indisponible", "Id unavailable")
            db.execute(
                "INSERT INTO documents (id, title, kind, source, created_at, updated_at, updated_by, owner_pid, "
                "owner_started, size_bytes, status, settings, analysis_state) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'none')",
                (doc_id, crypto.protect(str(title).encode("utf-8")), str(kind)[:16], source, stamp, stamp,
                 self._pid, self._pid, self._started, int(size_bytes), status,
                 json.dumps(settings or {}, ensure_ascii=False)))
        (self.vault / doc_id).mkdir(exist_ok=True)
        return doc_id

    def get(self, doc_id: str) -> dict | None:
        """Résumé du document (DocumentSummary, §6) ou None / document summary or None."""
        row = self._row(doc_id)
        return self._summary(row) if row is not None else None

    def get_internal(self, doc_id: str) -> dict | None:
        """Résumé + champs internes (`settings`, `owner_pid`, `owner_started`, `updated_by`, `cancel_requested`,
        `stored_analysis_state`, `title_state`) / summary + internal fields."""
        row = self._row(doc_id)
        if row is None:
            return None
        out = self._summary(row)
        out["settings"] = json.loads(row["settings"] or "{}")
        out["owner_pid"] = row["owner_pid"]
        out["owner_started"] = row["owner_started"]
        out["updated_by"] = row["updated_by"]
        out["cancel_requested"] = bool(row["cancel_requested"])
        out["stored_analysis_state"] = row["analysis_state"]
        out["title_state"] = row["title_state"] if row["title_state"] in TITLE_STATES else None
        return out

    def cancel_requested(self, doc_id: str) -> bool | None:
        """Annulation demandée par un autre processus ; None si le document n'existe plus (sans déchiffrer le titre) /
        cancel requested by another process; None when the document is gone (no title decryption)."""
        if not isinstance(doc_id, str) or not DOC_ID_RE.match(doc_id):
            return None
        with self._lock:
            row = self._db.execute("SELECT cancel_requested FROM documents WHERE id = ?", (doc_id,)).fetchone()
        return None if row is None else bool(row[0])

    def owner_alive(self, row: dict) -> bool:
        """Le processus qui travaille sur ce document (`owner_pid`) vit encore / the owner process is still alive."""
        pid = row.get("owner_pid")
        if not pid:
            return False
        if int(pid) == self._pid and (row.get("owner_started") is None or self._started is None
                                      or abs(float(row["owner_started"]) - self._started) <= 1.0):
            return True
        return process_alive(pid, row.get("owner_started"))

    def _row(self, doc_id: str) -> sqlite3.Row | None:
        if not isinstance(doc_id, str) or not DOC_ID_RE.match(doc_id):
            return None
        with self._lock:
            return self._db.execute(f"SELECT {_COLUMNS} FROM documents WHERE id = ?", (doc_id,)).fetchone()

    @staticmethod
    def _filters(status: str | None, risk: str | None) -> tuple[str, list[Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        for column, value, allowed in (("status", status, STATUSES), ("risk", risk, (*RISKS, "none"))):
            if not value:
                continue
            values = [v.strip() for v in str(value).split(",") if v.strip() in allowed]
            if not values:
                clauses.append("0")
                continue
            parts = []
            if "none" in values:
                parts.append(f"{column} IS NULL")
                values = [v for v in values if v != "none"]
            if values:
                parts.append(f"{column} IN ({','.join('?' * len(values))})")
                params.extend(values)
            clauses.append("(" + " OR ".join(parts) + ")")
        return (" WHERE " + " AND ".join(clauses)) if clauses else "", params

    def list(self, *, query: str = "", status: str | None = None, risk: str | None = None, limit: int = 200,
             offset: int = 0) -> list[dict]:
        """Résumés, du plus récent au plus ancien. `status`/`risk` : une valeur ou plusieurs séparées par des
        virgules (`risk="none"` : non évalué). `query` cherche dans le titre (sans casse ni accents).
        Summaries, newest first; comma-separated filters; `query` searches the title (case/accent-insensitive)."""
        limit = max(0, min(int(limit), 1000))
        offset = max(0, int(offset))
        where, params = self._filters(status, risk)
        order = " ORDER BY created_at DESC, rowid DESC"
        if query:
            return self._matching(query, where, params)[offset:offset + limit]
        with self._lock:
            rows = self._db.execute(f"SELECT {_COLUMNS} FROM documents{where}{order} LIMIT ? OFFSET ?",
                                    (*params, limit, offset)).fetchall()
        return [self._summary(r) for r in rows]

    def _matching(self, query: str, where: str, params: list[Any]) -> list[dict]:
        """Titres déchiffrés puis comparés repliés (le titre est chiffré en base) / decrypted titles, folded match."""
        with self._lock:
            rows = self._db.execute(f"SELECT {_COLUMNS} FROM documents{where} ORDER BY created_at DESC, rowid DESC",
                                    params).fetchall()
        needle = taxonomy.fold(query.strip())
        return [s for s in (self._summary(r) for r in rows) if needle in taxonomy.fold(s["title"])]

    def count(self, *, query: str = "", status: str | None = None, risk: str | None = None) -> int:
        """Nombre de documents pour ces filtres (le `total` de l'API) / count for these filters (API `total`)."""
        where, params = self._filters(status, risk)
        if query:
            return len(self._matching(query, where, params))
        with self._lock:
            return int(self._db.execute(f"SELECT COUNT(*) FROM documents{where}", params).fetchone()[0])

    def update(self, doc_id: str, **fields: Any) -> None:
        """Met à jour des champs du résumé (et `settings`, `owner_pid`) / updates summary fields."""
        _check_id(doc_id)
        unknown = set(fields) - _UPDATABLE
        if unknown:
            raise KeyError(f"champs non modifiables / not updatable: {sorted(unknown)}")
        if "owner_pid" in fields and "owner_started" not in fields:  # identité du propriétaire / owner identity
            owner = fields["owner_pid"]
            fields["owner_started"] = self._started if owner is not None and owner == self._pid else None
        sets: list[str] = []
        params: list[Any] = []
        for key, value in fields.items():
            if key == "title":
                value = crypto.protect(str(value).encode("utf-8"))
            elif key in ("error", "progress", "settings"):
                value = json.dumps(value, ensure_ascii=False) if value is not None else None
                if key == "settings" and value is None:
                    value = "{}"
            elif key in ("original_available", "cancel_requested"):
                value = 1 if value else 0
            elif key == "analysis_state" and value not in ANALYSIS_STATES:
                raise StoreError("invalid_analysis_state", "Issue d’analyse inconnue", "Unknown analysis outcome")
            elif key == "status" and value not in STATUSES:
                raise StoreError("invalid_status", "État inconnu", "Unknown status")
            elif key == "risk" and value is not None and value not in RISKS:
                raise StoreError("invalid_risk", "Niveau de risque inconnu", "Unknown risk level")
            elif key == "title_state" and value is not None and value not in TITLE_STATES:
                raise StoreError("invalid_title_state", "État du titre inconnu", "Unknown title state")
            sets.append(f"{key} = ?")
            params.append(value)
        sets += ["updated_at = ?", "updated_by = ?"]
        params += [now_iso(), self._pid]
        with self._tx() as db:
            db.execute(f"UPDATE documents SET {', '.join(sets)} WHERE id = ?", (*params, doc_id))

    def updated_since(self, stamp: str, *, exclude_pid: int | None = None, limit: int = 200,
                      inclusive: bool = False) -> list[dict]:
        """Documents modifiés après `stamp` (par un autre processus si `exclude_pid`), du plus ancien au plus récent /
        documents changed after `stamp` (by another process with `exclude_pid`), oldest first."""
        sql = f"SELECT {_COLUMNS} FROM documents WHERE updated_at {'>=' if inclusive else '>'} ?"
        params: list[Any] = [stamp]
        if exclude_pid is not None:
            sql += " AND (updated_by IS NULL OR updated_by != ?)"
            params.append(exclude_pid)
        sql += " ORDER BY updated_at LIMIT ?"
        params.append(limit)
        with self._lock:
            rows = self._db.execute(sql, params).fetchall()
        return [self._summary(r) for r in rows]

    def ids(self) -> list[str]:
        with self._lock:
            return [r[0] for r in self._db.execute("SELECT id FROM documents ORDER BY created_at")]

    def ids_without_analysis_state(self) -> list[str]:
        """Documents d'une bibliothèque d'avant le schéma 2, sans issue d'analyse gardée / rows from before schema 2."""
        with self._lock:
            return [r[0] for r in self._db.execute(
                "SELECT id FROM documents WHERE analysis_state IS NULL ORDER BY created_at")]

    # --- Verrou par document / per-document lock ------------------------------------------------------------------

    def _doc_lock(self, doc_id: str) -> _DocLock:
        _check_id(doc_id)
        with self._doc_locks_guard:
            lock = self._doc_locks.get(doc_id)
            if lock is None:
                lock = self._doc_locks[doc_id] = _DocLock(self.locks_dir / f"{doc_id}.lock")
            return lock

    @contextlib.contextmanager
    def lock(self, doc_id: str, timeout: float = LOCK_TIMEOUT_S) -> Iterator[None]:
        """Verrou réentrant d'un document, entre fils et entre processus ; lève `StoreError("busy")` (409) après
        `timeout` secondes / re-entrant per-document lock across threads and processes."""
        lock = self._doc_lock(doc_id)
        lock.acquire(timeout)
        try:
            yield
        finally:
            lock.release()

    # --- Coffre / vault ------------------------------------------------------------------------------------------

    def _blob_path(self, doc_id: str, kind: str) -> Path:
        return self.vault / _check_id(doc_id) / f"{_check_kind(kind)}.bin"

    def put_blob(self, doc_id: str, kind: str, data: bytes) -> None:
        """Écrit un contenu chiffré (atomique) / writes an encrypted content (atomic)."""
        path = self._blob_path(doc_id, kind)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{kind}.{os.getpid()}.{threading.get_ident()}.tmp")
        with open(tmp, "wb") as fh:
            fh.write(crypto.protect(bytes(data)))
            fh.flush()
            os.fsync(fh.fileno())
        for attempt in range(20):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if attempt == 19:
                    shred(tmp)
                    raise
                time.sleep(0.05)

    def get_blob(self, doc_id: str, kind: str) -> bytes | None:
        path = self._blob_path(doc_id, kind)
        for attempt in range(10):
            try:
                raw = path.read_bytes()
                break
            except FileNotFoundError:
                return None
            except PermissionError:
                if attempt == 9:
                    raise
                time.sleep(0.05)
        try:
            return crypto.unprotect(raw)
        except (OSError, ValueError):
            raise StoreError("blob_unreadable", f"Contenu illisible (chiffré pour un autre compte Windows{NNBSP}?)",
                             "Unreadable content (encrypted for another Windows account?)") from None

    def has_blob(self, doc_id: str, kind: str) -> bool:
        """Le contenu existe, sans le lire ni le déchiffrer (liste rapide) / the content exists, neither read nor
        decrypted (fast listing)."""
        return self._blob_path(doc_id, kind).is_file()

    def put_json(self, doc_id: str, kind: str, value: Any) -> None:
        self.put_blob(doc_id, kind, json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))

    def get_json(self, doc_id: str, kind: str, default: Any = None) -> Any:
        data = self.get_blob(doc_id, kind)
        return json.loads(data.decode("utf-8")) if data is not None else default

    def get_text(self, doc_id: str, kind: str) -> str | None:
        data = self.get_blob(doc_id, kind)
        return data.decode("utf-8") if data is not None else None

    def delete_blob(self, doc_id: str, kind: str) -> None:
        shred(self._blob_path(doc_id, kind))

    # --- Effacement / deletion ---------------------------------------------------------------------------------

    def _shred_dir(self, doc_id: str) -> None:
        folder = self.vault / _check_id(doc_id)
        if not folder.is_dir():
            return
        for item in folder.iterdir():
            if item.is_file():
                shred(item)
        with contextlib.suppress(OSError):
            folder.rmdir()

    def delete(self, doc_id: str) -> None:
        """Efface la ligne, puis les fichiers (zéros puis suppression), sous le verrou du document : un autre
        processus qui écrit ce document attend, puis voit qu'il n'existe plus. Le registre garde l'action.
        Erases the row, then the files (zeros, then removal), under the document lock: another process writing this
        document waits, then sees it is gone. The journal keeps the action."""
        _check_id(doc_id)
        with self.lock(doc_id):
            with self._tx() as db:
                db.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
            self._shred_dir(doc_id)

    def sweep_orphans(self) -> int:
        """Efface les dossiers du coffre sans ligne (effacement interrompu, écriture tardive d'un autre processus) ;
        un dossier dont le verrou est tenu est laissé pour le passage suivant. Rend le nombre de dossiers effacés.
        Erases vault folders without a row (interrupted deletion, late write by another process); a folder whose lock
        is held is left for the next pass. Returns the number of folders erased."""
        if not self.vault.is_dir():
            return 0
        known = set(self.ids())
        count = 0
        for folder in list(self.vault.iterdir()):
            if not folder.is_dir() or not DOC_ID_RE.match(folder.name) or folder.name in known:
                continue
            lock = self._doc_lock(folder.name)
            if not lock.acquire(0.0, blocking=False):
                continue
            try:
                if self._row(folder.name) is None:  # relu sous verrou / re-read under the lock
                    self._shred_dir(folder.name)
                    count += 1
            except OSError as exc:
                log.warning("dossier orphelin non effacé / orphan folder not erased: %s", type(exc).__name__)
            finally:
                lock.release()
        if os.name == "nt" and self.locks_dir.is_dir():  # fichiers de verrou vides devenus inutiles / stale locks
            for item in list(self.locks_dir.glob("d_*.lock")):
                if item.stem not in known and item.stem not in self._doc_locks:
                    with contextlib.suppress(OSError):
                        item.unlink()  # échoue si un autre processus l'a ouvert / fails while open elsewhere
        return count

    def purge_all(self) -> int:
        """Efface tous les documents (le registre, sans contenu, est gardé). Les restes du coffre ne sont effacés que
        si leur ligne n'existe pas, relue sous le verrou du document : un document importé entre-temps par l'autre
        processus garde ses fichiers. Erases every document (the content-free journal is kept). Vault leftovers are
        erased only when their row is absent, re-read under the document lock: a document imported meanwhile by the
        other process keeps its files."""
        ids = self.ids()
        for doc_id in ids:
            self.delete(doc_id)
        for folder in list(self.vault.iterdir()):  # restes orphelins / orphan leftovers
            if folder.is_dir() and DOC_ID_RE.match(folder.name):
                with self.lock(folder.name):
                    if self._row(folder.name) is None:  # relu sous verrou / re-read under the lock
                        self._shred_dir(folder.name)
        return len(ids)

    def expired_originals(self, now: datetime | None = None) -> list[str]:
        with self._lock:
            return [r[0] for r in self._db.execute(
                "SELECT id FROM documents WHERE original_expires_at IS NOT NULL AND original_expires_at <= ?",
                (now_iso(now),))]

    @staticmethod
    def _retention_cap(created_at: Any, retention_days: int, moment: datetime) -> str:
        """Échéance qu'une durée de conservation impose à un original ajouté à `created_at` (0 jour : maintenant) /
        expiry a retention period sets for an original added at `created_at` (0 days: now)."""
        if retention_days <= 0:
            return now_iso(moment)
        try:
            created = datetime.fromisoformat(str(created_at).replace("Z", "+00:00"))
        except ValueError:
            created = moment
        return now_iso(created + timedelta(days=int(retention_days)))

    def original_impact(self, retention_days: int, now: datetime | None = None) -> dict:
        """Effet de réglages de conservation sur les originaux déjà gardés, sans rien changer (contrat C6) :
        {"kept": originaux gardés, "erased_now": combien seraient effacés aussitôt}. Mêmes règles que
        `cap_original_expiry` puis `expired_originals` : échéance = min(échéance actuelle, ajout + `retention_days`),
        effacé si elle est passée ; `retention_days` <= 0 : original plus gardé, tous effacés.
        Effect of retention settings on originals already stored, changing nothing (C6): same rules as
        `cap_original_expiry` then `expired_originals`; `retention_days` <= 0 means "not kept": all erased."""
        moment = (now or datetime.now(UTC)).astimezone(UTC)
        stamp = now_iso(moment)
        days = int(retention_days)
        with self._lock:
            rows = self._db.execute("SELECT created_at, original_expires_at FROM documents "
                                    "WHERE original_available = 1").fetchall()
        erased = 0
        for row in rows:
            current = row["original_expires_at"]
            cap = self._retention_cap(row["created_at"], days, moment)
            expiry = cap if current is None or cap < current else current
            erased += int(expiry <= stamp)
        return {"kept": len(rows), "erased_now": erased}

    def cap_original_expiry(self, retention_days: int, now: datetime | None = None) -> int:
        """Applique une durée de conservation aux originaux déjà gardés : échéance = min(échéance actuelle, ajout +
        `retention_days`) ; 0 jour (ou original non gardé) : échéance immédiate. Rend le nombre d'échéances avancées ;
        `expired_originals` les trouve ensuite. Applies a retention period to originals already stored: expiry =
        min(current expiry, added + days); 0 days: due now. Returns how many expiries moved earlier."""
        moment = (now or datetime.now(UTC)).astimezone(UTC)
        with self._lock:
            rows = self._db.execute("SELECT id, created_at, original_expires_at FROM documents "
                                    "WHERE original_available = 1 OR original_expires_at IS NOT NULL").fetchall()
        changed = 0
        for row in rows:
            cap = self._retention_cap(row["created_at"], retention_days, moment)
            current = row["original_expires_at"]
            if current is not None and current <= cap:
                continue
            with self._tx() as db:
                db.execute("UPDATE documents SET original_expires_at = ?, updated_at = ?, updated_by = ? WHERE id = ? "
                           "AND (original_expires_at IS NULL OR original_expires_at > ?)",
                           (cap, now_iso(), self._pid, row["id"], cap))
            changed += 1
        return changed

    def purge_expired_originals(self, now: datetime | None = None) -> int:
        """Efface les originaux arrivés à échéance (et leurs positions) / erases originals past their expiry."""
        ids = self.expired_originals(now)
        for doc_id in ids:
            for kind in ("original_md", "spans"):
                self.delete_blob(doc_id, kind)
            self.update(doc_id, original_available=False, original_expires_at=None)
        return len(ids)

    @staticmethod
    def expiry_for(retention_days: int, now: datetime | None = None) -> str | None:
        if retention_days <= 0:
            return None
        return now_iso((now or datetime.now(UTC)) + timedelta(days=int(retention_days)))

    # --- Registre / journal --------------------------------------------------------------------------------------

    def journal(self, action: str, *, doc_id: str | None = None, source: str = "app", **details: Any) -> None:
        """Inscrit une action. Seuls des nombres, booléens et codes courts sont gardés : tout texte libre est
        remplacé par « [retiré] ». Records an action; only numbers, booleans and short codes are kept."""
        if not _CODE_RE.match(str(action)):
            raise ValueError("action : code attendu / code expected")
        if doc_id is not None and not DOC_ID_RE.match(str(doc_id)):
            doc_id = None
        safe = {k: _safe_value(v) for k, v in details.items() if _KEY_RE.match(k)}
        with self._tx() as db:
            db.execute("INSERT INTO journal (at, action, doc_id, source, details) VALUES (?, ?, ?, ?, ?)",
                       (now_iso(), action, doc_id, source if _CODE_RE.match(str(source)) else "app",
                        json.dumps(safe, ensure_ascii=False, separators=(",", ":"))))

    def journal_list(self, limit: int = 500, offset: int = 0) -> list[dict]:
        limit = max(0, min(int(limit), 5000))
        with self._lock:
            rows = self._db.execute("SELECT id, at, action, doc_id, source, details FROM journal "
                                    "ORDER BY id DESC LIMIT ? OFFSET ?", (limit, max(0, int(offset)))).fetchall()
        return [{"id": r["id"], "at": r["at"], "action": r["action"], "doc_id": r["doc_id"],
                 "source": r["source"], "details": json.loads(r["details"] or "{}")} for r in rows]

    def journal_count(self) -> int:
        with self._lock:
            return int(self._db.execute("SELECT COUNT(*) FROM journal").fetchone()[0])

    def journal_csv(self) -> str:
        """Registre complet en CSV (« ; », UTF-8 avec BOM pour Excel) / full journal as CSV (";" + BOM for Excel)."""
        buf = io.StringIO()
        writer = csv.writer(buf, delimiter=";", lineterminator="\r\n")
        writer.writerow(["date", "action", "document", "source", "details"])
        with self._lock:
            rows = self._db.execute("SELECT at, action, doc_id, source, details FROM journal ORDER BY id").fetchall()
        for r in rows:
            writer.writerow([r["at"], r["action"], r["doc_id"] or "", r["source"], r["details"]])
        return BOM + buf.getvalue()

    # --- Statistiques / stats ------------------------------------------------------------------------------------

    def stats(self) -> dict:
        with self._lock:
            documents = int(self._db.execute("SELECT COUNT(*) FROM documents").fetchone()[0])
            by_status = {r[0]: r[1] for r in self._db.execute("SELECT status, COUNT(*) FROM documents GROUP BY 1")}
            by_risk = {(r[0] or "none"): r[1]
                       for r in self._db.execute("SELECT risk, COUNT(*) FROM documents GROUP BY 1")}
        size = 0
        for path in (self.vault.rglob("*.bin") if self.vault.is_dir() else ()):
            with contextlib.suppress(OSError):
                size += path.stat().st_size
        for suffix in ("", "-wal", "-shm"):
            with contextlib.suppress(OSError):
                size += Path(str(self.db_path) + suffix).stat().st_size
        return {"documents": documents, "bytes": size, "by_status": by_status, "by_risk": by_risk}


_library: Library | None = None
_library_lock = threading.Lock()


def get_library() -> Library:
    """Bibliothèque du processus (créée au premier appel) / process library (created on first call)."""
    global _library
    with _library_lock:
        if _library is None:
            _library = Library()
        return _library


def __getattr__(name: str) -> Any:
    if name == "LIBRARY":
        return get_library()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
