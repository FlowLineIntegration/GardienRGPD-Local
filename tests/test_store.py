"""Bibliothèque : SQLite partagée, coffre chiffré, registre sans contenu / library tests."""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from _core_support import SUMMARY_KEYS
from gardien.store import BOM, SCHEMA_VERSION, Library, StoreError, now_iso, process_alive, process_started

TITLE = "Arrêt_maladie_[PERSONNE_1].pdf"  # titre anonymisé qui révèle un sens / an anonymised title with meaning


@pytest.fixture
def lib(tmp_path: Path):
    library = Library(tmp_path / "data")
    yield library
    library.close()


def new(lib: Library, title: str = TITLE, **kw) -> str:
    args = {"title": title, "kind": "pdf", "source": "app", "size_bytes": 1234, "settings": {"mode": "fort"}}
    args.update(kw)
    return lib.create(**args)


def test_create_get_summary_shape(lib: Library) -> None:
    doc_id = new(lib)
    assert doc_id.startswith("d_") and len(doc_id) == 12
    s = lib.get(doc_id)
    assert set(s) == SUMMARY_KEYS
    assert s["title"] == TITLE and s["status"] == "converting" and s["risk"] is None and s["error"] is None
    assert s["original_available"] is False and s["progress"] is None and s["pages"] is None
    assert s["created_at"].endswith("Z") and datetime.fromisoformat(s["created_at"].replace("Z", "+00:00"))
    assert lib.get("d_0000000000") is None and lib.get("../../etc") is None
    assert lib.get_internal(doc_id)["settings"] == {"mode": "fort"}


def test_schema_wal_and_indices(lib: Library) -> None:
    db = sqlite3.connect(lib.db_path)
    assert db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    assert db.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
    names = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
    assert {"idx_documents_created", "idx_documents_status", "idx_documents_risk", "idx_journal_at"} <= names
    db.close()


def test_title_is_encrypted_at_rest(lib: Library) -> None:
    doc_id = new(lib)
    db = sqlite3.connect(lib.db_path)
    raw = db.execute("SELECT title FROM documents WHERE id = ?", (doc_id,)).fetchone()[0]
    db.close()
    assert isinstance(raw, bytes) and raw[:4] in (b"GRD1", b"GRD0")
    if sys.platform == "win32":
        assert b"maladie" not in raw


def test_newer_schema_is_refused(tmp_path: Path) -> None:
    root = tmp_path / "x"
    Library(root).close()
    db = sqlite3.connect(root / "library.sqlite")
    db.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    db.close()
    with pytest.raises(StoreError) as info:
        Library(root)
    assert info.value.code == "schema_too_new"


def test_list_filters_query_count(lib: Library) -> None:
    a = new(lib, "Bulletin_[PERSONNE_1].pdf")
    b = new(lib, "Évaluation annuelle.docx", kind="docx")
    c = new(lib, "Facture.txt", kind="txt")
    lib.update(a, status="analyzed", risk="eleve")
    lib.update(b, status="ready")
    lib.update(c, status="error", error={"code": "unsupported_format", "fr": "x", "en": "y"})
    assert [d["id"] for d in lib.list()] == [c, b, a]
    assert [d["id"] for d in lib.list(status="ready,analyzed")] == [b, a]
    assert [d["id"] for d in lib.list(risk="eleve")] == [a]
    assert [d["id"] for d in lib.list(risk="none")] == [c, b]
    assert [d["id"] for d in lib.list(query="evaluation")] == [b]  # sans accent ni casse / no accent nor case
    assert [d["id"] for d in lib.list(limit=1, offset=1)] == [b]
    assert lib.count() == 3 and lib.count(status="error") == 1 and lib.count(query="bulletin") == 1
    assert lib.list(status="bogus") == []
    assert lib.get(c)["error"]["code"] == "unsupported_format"


def test_update_validates(lib: Library) -> None:
    doc_id = new(lib)
    lib.update(doc_id, status="ready", pages=3, chars=100, progress={"done": 1, "total": 4}, original_available=True)
    s = lib.get(doc_id)
    assert (s["pages"], s["chars"], s["progress"], s["original_available"]) == (3, 100, {"done": 1, "total": 4}, True)
    with pytest.raises(StoreError):
        lib.update(doc_id, status="flying")
    with pytest.raises(StoreError):
        lib.update(doc_id, risk="enorme")
    with pytest.raises(KeyError):
        lib.update(doc_id, created_at="x")
    with pytest.raises(StoreError):
        lib.update("../evil", status="ready")


def test_blobs_roundtrip_encrypted_and_validated(lib: Library) -> None:
    doc_id = new(lib)
    secret = "Mme Fictive est atteinte d'une maladie imaginaire."
    lib.put_blob(doc_id, "protected_md", secret.encode())
    assert lib.get_text(doc_id, "protected_md") == secret
    raw = (lib.vault / doc_id / "protected_md.bin").read_bytes()
    if sys.platform == "win32":
        assert raw[:4] == b"GRD1" and b"maladie" not in raw
    lib.put_json(doc_id, "sections", [{"id": "s0001"}])
    assert lib.get_json(doc_id, "sections") == [{"id": "s0001"}]
    assert lib.get_blob(doc_id, "final_md") is None
    with pytest.raises(StoreError):
        lib.put_blob(doc_id, "../../evil", b"x")
    with pytest.raises(StoreError):
        lib.put_blob("d_../../x", "report", b"x")
    lib.delete_blob(doc_id, "protected_md")
    assert lib.get_blob(doc_id, "protected_md") is None
    assert not list((lib.vault / doc_id).glob("*.tmp"))


def test_delete_shreds_files_and_row_but_keeps_journal(lib: Library) -> None:
    doc_id = new(lib)
    for kind in ("original_md", "protected_md", "final_md"):
        lib.put_blob(doc_id, kind, b"contenu fictif")
    lib.journal("import", doc_id=doc_id, kind="pdf")
    lib.delete(doc_id)
    assert lib.get(doc_id) is None
    assert not (lib.vault / doc_id).exists()
    assert lib.journal_list()[0]["doc_id"] == doc_id


def test_purge_all(lib: Library) -> None:
    ids = [new(lib) for _ in range(3)]
    for doc_id in ids:
        lib.put_blob(doc_id, "protected_md", b"x")
    (lib.vault / "d_aaaaaaaaaa").mkdir()
    (lib.vault / "d_aaaaaaaaaa" / "report.bin").write_bytes(b"orphan")
    assert lib.purge_all() == 3
    assert lib.list() == [] and not any(lib.vault.iterdir())


def test_retention_purges_expired_originals(lib: Library) -> None:
    keep = new(lib)
    old = new(lib)
    for doc_id in (keep, old):
        lib.put_blob(doc_id, "original_md", b"original fictif")
        lib.put_json(doc_id, "spans", [])
        lib.put_blob(doc_id, "protected_md", b"protege")
    lib.update(keep, original_available=True, original_expires_at=Library.expiry_for(30))
    lib.update(old, original_available=True, original_expires_at=now_iso(datetime.now(UTC) - timedelta(hours=1)))
    assert Library.expiry_for(0) is None
    assert lib.purge_expired_originals() == 1
    assert lib.get(old)["original_available"] is False and lib.get(old)["original_expires_at"] is None
    assert lib.get_blob(old, "original_md") is None and lib.get_blob(old, "spans") is None
    assert lib.get_blob(old, "protected_md") == b"protege"
    assert lib.get(keep)["original_available"] is True
    assert lib.purge_expired_originals(now=datetime.now(UTC) + timedelta(days=31)) == 1


def test_protected_file_blobs_are_encrypted_shredded_and_kept_by_retention(lib: Library) -> None:
    """Fichier protégé dans son format et sa carte d'ancrage (contrat §2.3) / protected same-format file and map."""
    docx = b"PK\x03\x04" + "Mme [PERSONNE_1] — fichier fictif".encode() * 50
    doc_id = new(lib)
    lib.put_blob(doc_id, "protected_file", docx)
    lib.put_json(doc_id, "protected_file_map", {"v": 1, "units": [[0, "p0", [[0, 5]], "t", 0]]})
    raw = (lib.vault / doc_id / "protected_file.bin").read_bytes()
    assert b"PK\x03\x04" not in raw and b"PERSONNE" not in raw  # chiffré / encrypted
    assert lib.get_blob(doc_id, "protected_file") == docx and lib.has_blob(doc_id, "protected_file_map")
    assert lib.get_json(doc_id, "protected_file_map")["v"] == 1
    lib.put_blob(doc_id, "original_md", b"original fictif")
    lib.update(doc_id, original_available=True, original_expires_at=now_iso(datetime.now(UTC) - timedelta(hours=1)))
    assert lib.purge_expired_originals() == 1
    assert lib.get_blob(doc_id, "protected_file") == docx and lib.has_blob(doc_id, "protected_file_map")
    lib.delete(doc_id)
    assert not (lib.vault / doc_id).exists()
    ids = [new(lib) for _ in range(2)]
    for other in ids:
        lib.put_blob(other, "protected_file", docx)
        lib.put_json(other, "protected_file_map", {})
    assert lib.purge_all() == 2
    assert not list(lib.vault.rglob("protected_file*.bin"))


def test_journal_never_keeps_content(lib: Library) -> None:
    doc_id = new(lib)
    excerpt = "atteinte d'un cancer"
    lib.journal("decision", doc_id=doc_id, source="claude", section="s0003", decision="mask_excerpts",
                title=TITLE, note=excerpt, counts={"SANTE": 2, "texte libre": 1}, nested={"a": {"b": {"c": "d"}}},
                Bad_Key="x", ok=True, ms=12.5)
    lib.journal("export", doc_id="pas-un-id", format="html")
    items = lib.journal_list()
    assert items[1]["details"]["section"] == "s0003" and items[1]["details"]["decision"] == "mask_excerpts"
    assert items[1]["details"]["counts"] == {"SANTE": 2}
    assert items[0]["doc_id"] is None
    assert set(items[0]) == {"id", "at", "action", "doc_id", "source", "details"}  # frontend JournalEntry
    dump = json.dumps(items, ensure_ascii=False) + lib.journal_csv()
    for forbidden in (TITLE, "PERSONNE", excerpt, "cancer", "texte libre", "Bad_Key"):
        assert forbidden not in dump
    with pytest.raises(ValueError):
        lib.journal("action avec espaces")
    csv_text = lib.journal_csv()
    assert csv_text.startswith(BOM + "date;action;document;source;details\r\n")
    assert lib.journal_count() == 2


def test_two_processes_share_the_library(tmp_path: Path) -> None:
    root = tmp_path / "shared"
    gui, mcp = Library(root), Library(root)
    try:
        doc_id = gui.create(title="t.txt", kind="txt", source="app", size_bytes=1, settings={})
        assert mcp.get(doc_id)["title"] == "t.txt"
        mcp.update(doc_id, status="ready")
        assert gui.get(doc_id)["status"] == "ready"
        stamp = gui.get(doc_id)["updated_at"]
        errors: list[BaseException] = []

        def writer(library: Library, n: int) -> None:
            try:
                for i in range(30):
                    library.update(doc_id, chars=n * 1000 + i)
                    library.journal("touch", doc_id=doc_id, i=i)
            except BaseException as exc:  # pragma: no cover - échec du test / test failure
                errors.append(exc)

        threads = [threading.Thread(target=writer, args=(lib_, n)) for n, lib_ in enumerate((gui, mcp, gui, mcp))]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert not errors
        assert gui.journal_count() == 120
        assert gui.updated_since("1970-01-01T00:00:00.000Z", exclude_pid=None)
        assert gui.updated_since(stamp, exclude_pid=gui._pid) == []  # même processus / same pid in this test
    finally:
        gui.close()
        mcp.close()


def test_stats(lib: Library) -> None:
    doc_id = new(lib)
    lib.put_blob(doc_id, "protected_md", b"x" * 1000)
    st = lib.stats()
    assert st["documents"] == 1 and st["bytes"] > 1000 and st["by_status"] == {"converting": 1}


# --- Revue avant publication / pre-release review ---------------------------------------------------------------

_V1_TABLE = """CREATE TABLE documents (id TEXT PRIMARY KEY, title BLOB NOT NULL, kind TEXT NOT NULL,
source TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, updated_by INTEGER, owner_pid INTEGER,
size_bytes INTEGER NOT NULL DEFAULT 0, pages INTEGER, chars INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL,
risk TEXT, identifiers_masked INTEGER NOT NULL DEFAULT 0, sensitive_sections INTEGER NOT NULL DEFAULT 0,
pending_decisions INTEGER NOT NULL DEFAULT 0, original_available INTEGER NOT NULL DEFAULT 0, original_expires_at TEXT,
error TEXT, progress TEXT, settings TEXT NOT NULL DEFAULT '{}')"""


def test_schema_1_is_upgraded_in_place(tmp_path: Path) -> None:
    root = tmp_path / "v1"
    root.mkdir()
    db = sqlite3.connect(root / "library.sqlite")
    db.execute(_V1_TABLE)
    db.execute("CREATE TABLE journal (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, action TEXT NOT NULL, "
               "doc_id TEXT, source TEXT NOT NULL, details TEXT NOT NULL DEFAULT '{}')")
    db.execute("INSERT INTO documents (id, title, kind, source, created_at, updated_at, status) VALUES "
               "('d_0123456789', x'', 'txt', 'app', '2026-11-01T00:00:00.000Z', '2026-11-01T00:00:00.000Z', "
               "'analyzed')")
    db.execute("PRAGMA user_version = 1")
    db.commit()
    db.close()
    lib = Library(root)
    try:
        assert lib.get("d_0123456789")["analysis_state"] == "none"  # inconnue avant la v2 / unknown before v2
        assert lib.ids_without_analysis_state() == ["d_0123456789"]
        lib.update("d_0123456789", analysis_state="partial")
        assert lib.get("d_0123456789")["analysis_state"] == "partial" and lib.ids_without_analysis_state() == []
        assert new(lib) and lib.ids_without_analysis_state() == []  # un nouveau document part de « none »
    finally:
        lib.close()
    db = sqlite3.connect(root / "library.sqlite")
    assert db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION == 3
    db.close()
    Library(root).close()  # rouvrir ne refait rien / reopening does nothing


def test_schema_2_gains_the_checked_title_state(tmp_path: Path) -> None:
    """Version 3 : `title_state` (titre vérifié à l'import contre le texte masqué). Un document d'avant n'en a pas :
    NULL, que la chaîne traite comme « jamais vérifié » (titre neutre hors de l'application). Version 3 adds
    `title_state`; an older document has NULL, which the pipeline treats as "never checked"."""
    root = tmp_path / "v2"
    Library(root).close()
    db = sqlite3.connect(root / "library.sqlite")
    db.execute("ALTER TABLE documents DROP COLUMN title_state")
    db.execute("PRAGMA user_version = 2")
    db.execute("INSERT INTO documents (id, title, kind, source, created_at, updated_at, status, analysis_state) "
               "VALUES ('d_0123456789', x'', 'pdf', 'app', '2026-11-01T00:00:00.000Z', '2026-11-01T00:00:00.000Z', "
               "'ready', 'none')")
    db.commit()
    db.close()
    lib = Library(root)
    try:
        assert lib.get_internal("d_0123456789")["title_state"] is None  # jamais vérifié / never checked
        assert "title_state" not in lib.get("d_0123456789")  # résumé public inchangé / public summary unchanged
        lib.update("d_0123456789", title_state="masked")
        assert lib.get_internal("d_0123456789")["title_state"] == "masked"
        doc_id = new(lib)
        assert lib.get_internal(doc_id)["title_state"] is None  # posé à « ready » par la chaîne / set at "ready"
        with pytest.raises(StoreError) as info:
            lib.update(doc_id, title_state="peut-être")
        assert info.value.code == "invalid_title_state"
        lib.update(doc_id, title_state=None)
    finally:
        lib.close()
    db = sqlite3.connect(root / "library.sqlite")
    assert db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    db.close()


def test_analysis_state_in_summaries(lib: Library) -> None:
    doc_id = new(lib)
    assert lib.get(doc_id)["analysis_state"] == "none"
    lib.update(doc_id, status="queued")
    assert lib.get(doc_id)["analysis_state"] == "queued"
    lib.update(doc_id, status="analyzing")
    assert lib.get(doc_id)["analysis_state"] == "running"
    lib.update(doc_id, status="analyzed", analysis_state="done")
    assert [s["analysis_state"] for s in lib.list()] == ["done"]
    with pytest.raises(StoreError):
        lib.update(doc_id, analysis_state="running")  # dérivé de l'état, jamais gardé / derived, never stored


def test_owner_identity_is_pid_and_create_time(lib: Library) -> None:
    doc_id = new(lib)
    row = lib.get_internal(doc_id)
    assert row["owner_pid"] == os.getpid() and row["owner_started"] == process_started()
    assert lib.owner_alive(row) and process_alive(os.getpid(), process_started())
    # Même pid, autre heure de création : un pid recyclé, donc un processus mort / recycled pid: a dead process.
    assert not lib.owner_alive({**row, "owner_started": 1.0}) and not process_alive(os.getpid(), 1.0)
    dead = subprocess.run([sys.executable, "-c", "import os; print(os.getpid())"], capture_output=True, text=True,
                          check=True)
    assert not process_alive(int(dead.stdout), None) and not process_alive(None) and not process_alive(-1)
    lib.update(doc_id, owner_pid=None)
    assert lib.get_internal(doc_id)["owner_started"] is None


def test_lock_is_reentrant_and_excludes_another_library(tmp_path: Path) -> None:
    # CORE-8 : deux bibliothèques sur le même dossier se comportent comme deux processus.
    root = tmp_path / "shared"
    gui, mcp = Library(root), Library(root)
    try:
        doc_id = gui.create(title="t.txt", kind="txt", source="app", size_bytes=1, settings={})
        with gui.lock(doc_id), gui.lock(doc_id):  # réentrant / re-entrant
            with pytest.raises(StoreError) as info, mcp.lock(doc_id, timeout=0.3):
                pass
            assert info.value.code == "busy" and info.value.http_status == 409
        with mcp.lock(doc_id, timeout=1.0):  # libéré / released
            pass
    finally:
        gui.close()
        mcp.close()


_HOLDER = """
import sys, time
from pathlib import Path
from gardien.store import Library
lib = Library(Path(sys.argv[1]))
with lib.lock(sys.argv[2]):
    print("locked", flush=True)
    time.sleep(float(sys.argv[3]))
"""


def test_lock_excludes_a_real_other_process(tmp_path: Path) -> None:
    root = tmp_path / "proc"
    lib = Library(root)
    try:
        doc_id = new(lib)
        script = tmp_path / "holder.py"
        script.write_text(_HOLDER, encoding="utf-8")
        proc = subprocess.Popen([sys.executable, str(script), str(root), doc_id, "2.5"], stdout=subprocess.PIPE,
                                text=True)
        try:
            assert proc.stdout.readline().strip() == "locked"
            with pytest.raises(StoreError), lib.lock(doc_id, timeout=0.3):
                pass
            with lib.lock(doc_id, timeout=20):  # attend la fin de l'autre processus / waits for the other one
                assert proc.poll() is not None or proc.wait(timeout=5) == 0
        finally:
            proc.kill()
            proc.wait()
    finally:
        lib.close()


def test_delete_removes_the_row_first_under_the_lock(tmp_path: Path) -> None:
    # CORE-10 : un autre processus qui écrit pendant l'effacement attend le verrou, puis voit le document disparu.
    root = tmp_path / "del"
    gui, mcp = Library(root), Library(root)
    try:
        doc_id = gui.create(title="t.txt", kind="txt", source="app", size_bytes=1, settings={})
        gui.put_blob(doc_id, "analysis", b"{}")
        checked = threading.Event()
        written: list[bool] = []

        def late_writer() -> None:  # comme _persist_live dans l'autre processus / like the other's _persist_live
            with mcp.lock(doc_id):
                exists = mcp.get(doc_id) is not None
                checked.set()
                time.sleep(0.3)  # l'effacement aurait lieu ici sans verrou / deletion would happen here unlocked
                if exists:
                    mcp.put_blob(doc_id, "analysis", b"{}")
                written.append(exists)

        with gui.lock(doc_id):
            t = threading.Thread(target=late_writer)
            t.start()
            assert not checked.wait(0.5)  # l'autre attend le verrou / the other one waits for the lock
            gui.delete(doc_id)  # réentrant : la ligne d'abord, puis les fichiers / re-entrant: row, then files
        t.join(10)
        assert written == [False] and not (gui.vault / doc_id).exists() and gui.get(doc_id) is None
    finally:
        gui.close()
        mcp.close()


def test_orphan_vault_folders_are_swept(lib: Library) -> None:
    keep = new(lib)
    lib.put_blob(keep, "protected_md", b"x")
    orphan = lib.vault / "d_bbbbbbbbbb"
    orphan.mkdir()
    (orphan / "analysis.bin").write_bytes(b"reste chiffre")
    (lib.vault / "pas-un-document").mkdir()
    assert lib.sweep_orphans() == 1
    assert not orphan.exists() and (lib.vault / keep / "protected_md.bin").exists()
    assert (lib.vault / "pas-un-document").exists()
    assert lib.sweep_orphans() == 0


def test_retention_change_applies_to_stored_originals(lib: Library) -> None:
    # CORE-12 / HON-4 : la nouvelle durée s'applique aux originaux déjà gardés, jamais pour allonger.
    doc_id = new(lib)
    lib.update(doc_id, original_available=True, original_expires_at=Library.expiry_for(30))
    created = datetime.fromisoformat(lib.get(doc_id)["created_at"].replace("Z", "+00:00"))
    assert lib.cap_original_expiry(1) == 1
    assert lib.get(doc_id)["original_expires_at"] == now_iso(created + timedelta(days=1))
    assert lib.cap_original_expiry(90) == 0  # jamais repoussée / never pushed back
    assert lib.expired_originals(datetime.now(UTC) + timedelta(days=2)) == [doc_id]
    assert lib.cap_original_expiry(0) == 1  # original plus gardé : échéance immédiate / no longer kept: due now
    assert lib.expired_originals() == [doc_id]


def test_purge_all_keeps_a_document_imported_meanwhile(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    # K7 : l'autre processus importe un document juste après la lecture des identifiants ; ses fichiers restent.
    # K7: the other process imports a document right after the ids were read; its files stay.
    old = new(lib)
    lib.put_blob(old, "protected_md", b"ancien")
    orphan = lib.vault / "d_aaaaaaaaaa"
    orphan.mkdir()
    (orphan / "report.bin").write_bytes(b"orphelin")
    other = Library(lib.root)  # « l'autre processus » / "the other process"
    late: list[str] = []
    real_ids = lib.ids

    def ids_then_import() -> list[str]:
        listed = real_ids()
        if not late:
            doc_id = new(other, title="arrive.pdf")
            other.put_blob(doc_id, "protected_md", b"nouveau")
            late.append(doc_id)
        return listed

    monkeypatch.setattr(lib, "ids", ids_then_import)
    try:
        assert lib.purge_all() == 1
        assert lib.get(old) is None and not (lib.vault / old).exists() and not orphan.exists()
        assert lib.get(late[0]) is not None and lib.get_blob(late[0], "protected_md") == b"nouveau"
        assert other.get_blob(late[0], "protected_md") == b"nouveau"
    finally:
        other.close()


def test_original_impact_tells_what_new_retention_settings_would_erase(lib: Library) -> None:
    # K9 / C6 : mêmes règles que cap_original_expiry puis expired_originals, sans rien changer.
    # K9 / C6: same rules as cap_original_expiry then expired_originals, changing nothing.
    now = datetime.now(UTC)
    assert lib.original_impact(30) == {"kept": 0, "erased_now": 0}
    fresh = new(lib)  # ajouté maintenant, gardé 30 jours / added now, kept 30 days
    lib.update(fresh, original_available=True, original_expires_at=Library.expiry_for(30))
    older = new(lib)  # ajouté il y a 10 jours, gardé 30 jours / added 10 days ago, kept 30 days
    lib.update(older, original_available=True, original_expires_at=now_iso(now + timedelta(days=20)))
    due = new(lib)  # échéance passée, pas encore effacé / past its expiry, not erased yet
    lib.update(due, original_available=True, original_expires_at=now_iso(now - timedelta(minutes=5)))
    new(lib)  # document sans original / document without an original
    db = sqlite3.connect(lib.db_path)
    db.execute("UPDATE documents SET created_at = ? WHERE id = ?", (now_iso(now - timedelta(days=10)), older))
    db.commit()
    db.close()
    before = {d["id"]: d["original_expires_at"] for d in lib.list()}
    assert lib.original_impact(0) == {"kept": 3, "erased_now": 3}  # original plus gardé / no longer kept
    assert lib.original_impact(-1) == {"kept": 3, "erased_now": 3}
    assert lib.original_impact(365) == {"kept": 3, "erased_now": 1}  # seul l'échu / only the one past its date
    assert lib.original_impact(5, now=now) == {"kept": 3, "erased_now": 2}  # ajouté + 5 jours déjà passé
    assert lib.original_impact(5, now=now + timedelta(days=6)) == {"kept": 3, "erased_now": 3}
    assert {d["id"]: d["original_expires_at"] for d in lib.list()} == before  # rien de changé / nothing changed
    for days in (365, 5, 0):  # du plus long au plus court : les échéances ne font qu'avancer / caps only move earlier
        expected = lib.original_impact(days, now=now)["erased_now"]
        lib.cap_original_expiry(days, now=now)
        assert len(lib.expired_originals(now)) == expected, days
