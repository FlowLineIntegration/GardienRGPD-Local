"""API HTTP locale (SPEC §6, §7) avec le vrai moteur et un FAUX analyseur / local HTTP API, real engine, FAKE analyser.

Toutes les données sont fictives. GARDIEN_HOME pointe vers un dossier temporaire.
All data is fictitious. GARDIEN_HOME points to a temporary folder.
"""

from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from _core_support import LETTER, SECRET_WORDS, SUMMARY_KEYS, FakeAnalyzer, make_docx, use_tmp_home
from gardien import config, netguard, winutil
from gardien.engine import ENGINE
from gardien.events import EventBus
from gardien.pipeline import Pipeline
from gardien.server.app import CSP, PeerCheck, bind_socket, cookie_name, create_app, start_server
from gardien.settings import load_settings
from gardien.store import Library

KEY = "cle-de-lancement-fictive-0123456789"
COOKIE = cookie_name(50999)


class FakeRuntime:
    def __init__(self) -> None:
        self.started = threading.Event()
        self.stopped = 0

    def status(self) -> dict:
        return {"state": "ready" if self.started.is_set() else "stopped", "model": None, "low_memory": False,
                "threads": 4, "parallel": 2, "ctx": 16384, "pid": None, "port": None, "error": None, "rss_mb": None}

    def ensure_started(self, timeout: float = 180) -> tuple[str, str]:
        self.started.set()
        return "http://127.0.0.1:1", "k"

    def stop(self) -> None:
        self.stopped += 1
        self.started.clear()


class FakeModels:
    def __init__(self) -> None:
        self.downloads: list[str] = []
        self.imported: list[Path] = []

    def status(self) -> dict:
        return {"installed": [], "selected": "olala-mini-q5", "catalogue": [{"key": "olala-mini-q5"}],
                "download": self.download_status()}

    def download_status(self) -> dict:
        return {"state": "idle", "received": 0, "total": 0, "speed_bps": 0, "eta_s": None, "error": None}

    def start_download(self, key: str) -> None:
        self.downloads.append(key)

    def cancel_download(self) -> None:
        pass

    def import_file(self, path: Path, *, copy: bool = True) -> dict:
        self.imported.append(Path(path))
        return {"key": "olala-mini-q5"}


class Env:
    def __init__(self, root: Path, port: int = 50999, *, peer_check: object = False) -> None:
        self.port = port
        self.cookie = cookie_name(port)
        self.library = Library(root / "lib")
        self.bus = EventBus(maxsize=100000)
        self.analyzer = FakeAnalyzer()
        self.runtime = FakeRuntime()
        self.models = FakeModels()
        self.pipe = Pipeline(self.library, ENGINE, self.analyzer, self.bus, settings_loader=load_settings,
                             maintenance=False)
        self.web = root / "web"
        (self.web / "assets").mkdir(parents=True)
        (self.web / "index.html").write_text("<!doctype html><title>Interface</title><div id=root></div>",
                                             encoding="utf-8")
        (self.web / "assets" / "app.js").write_text("console.log('ok');", encoding="utf-8")
        # TestClient n'ouvre pas de vraie connexion TCP : pas de contrôle du compte, sauf demande / no real TCP
        # connection with TestClient: no account check unless asked (the real-server test keeps it on).
        self.app = create_app(KEY, port, pipeline=self.pipe, analyzer=self.analyzer, runtime=self.runtime,
                              models=self.models, bus=self.bus, web_root=self.web, instance_token="jeton-fictif",
                              on_focus=self._focus, peer_check=peer_check)  # type: ignore[arg-type]
        self.focused = 0
        self.base = f"http://127.0.0.1:{port}"
        self.origin = {"Origin": self.base}

    def _focus(self) -> None:
        self.focused += 1

    def client(self, *, login: bool = True) -> TestClient:
        client = TestClient(self.app, base_url=self.base)
        if login:
            r = client.get(f"/?k={KEY}", follow_redirects=False)
            assert r.status_code == 303 and r.headers["location"] == "/"
            assert client.cookies.get(self.cookie)  # gardé par le client / kept by the client
        return client

    def close(self) -> None:
        self.pipe.shutdown()
        self.library.close()


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    # La garde d'abord, comme dans l'application : un bac à sable de conversion lancé ici l'hérite, et le selftest
    # d'un test suivant (qui réutilise ce bac à sable) la trouve / the guard first, as in the app: a conversion sandbox
    # started here inherits it, and a later selftest (which reuses that sandbox) finds it.
    netguard.install()
    use_tmp_home(tmp_path, monkeypatch)
    e = Env(tmp_path)
    yield e
    e.close()


def wait_status(client: TestClient, doc_id: str, wanted: tuple[str, ...], timeout: float = 60) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        detail = client.get(f"/api/documents/{doc_id}").json()
        if detail["status"] in wanted:
            return detail
        time.sleep(0.1)
    raise AssertionError(f"état non atteint / status not reached: {wanted}")


# --- Sécurité / security ------------------------------------------------------------------------------------------

def test_launch_key_sets_strict_session_cookie(env: Env) -> None:
    client = env.client(login=False)
    r = client.get(f"/?k={KEY}", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"
    cookie = r.headers["set-cookie"].lower()
    assert f"{COOKIE}=" in cookie and "httponly" in cookie and "samesite=strict" in cookie and "path=/" in cookie
    assert COOKIE == "gardien_session_50999"  # propre au port / per port
    assert r.headers["cache-control"] == "no-store"
    assert "Interface" in client.get("/").text  # cookie gardé : l'interface / cookie kept: the UI
    # Sans cookie : page d'explication (pas l'interface), API refusée / without cookie: explanation page, API refused.
    client = env.client(login=False)
    page = client.get("/", follow_redirects=False)
    assert page.status_code == 401 and "depuis l’application" in page.text and "<script" not in page.text
    bad = client.get("/?k=mauvaise-cle-fictive-000000000000", follow_redirects=False)
    assert bad.status_code == 401
    api = client.get("/api/status")
    assert api.status_code == 401 and api.json()["error"]["code"] == "unauthorized"
    assert set(api.json()["error"]) == {"code", "fr", "en"}


def test_host_and_origin_checks(env: Env) -> None:
    client = env.client()
    assert client.get("/api/settings").status_code == 200
    # DNS rebinding : autre en-tête Host / other Host header.
    r = client.get("/api/settings", headers={"Host": "evil.example:50999"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "bad_host"
    r = client.get("/api/settings", headers={"Host": "localhost:50999"})
    assert r.status_code == 400
    # Écriture sans Origin, ou depuis une autre origine / write without Origin, or from another origin.
    r = client.put("/api/settings", json={"theme": "dark"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "bad_origin"
    r = client.put("/api/settings", json={"theme": "dark"}, headers={"Origin": "http://127.0.0.1:1"})
    assert r.status_code == 403
    r = client.put("/api/settings", json={"theme": "dark"}, headers=env.origin)
    assert r.status_code == 200 and r.json()["theme"] == "dark"


def test_connections_from_another_windows_account_are_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch
                                                               ) -> None:
    """SEC-5 : un cookie capté par le serveur d'un autre utilisateur de l'ordinateur ne sert à rien hors de la session
    de l'utilisateur / a cookie captured by another local user's server is useless outside the user's session."""
    use_tmp_home(tmp_path, monkeypatch)
    owner = {"account": "POSTE\\alice"}
    seen: list[tuple] = []

    def account_of(ip: str, port: int, server_port: int) -> str | None:
        seen.append((ip, port, server_port))
        return owner["account"]

    check = PeerCheck(50999, account_of=account_of, own_account=lambda: "POSTE\\Alice")
    e = Env(tmp_path, peer_check=check)
    try:
        client = e.client()  # même compte (casse ignorée) / same account (case-insensitive)
        assert client.get("/api/settings").status_code == 200
        assert seen[-1] == ("testclient", 50000, 50999)
        stolen = client.cookies.get(e.cookie)
        owner["account"] = "POSTE\\bob"  # l'autre utilisateur rejoue le cookie / the other user replays it
        thief = TestClient(e.app, base_url=e.base)
        thief.cookies.set(e.cookie, stolen)
        for r in (thief.get("/api/documents"), thief.get(f"/?k={KEY}", follow_redirects=False),
                  thief.post("/_instance/focus", headers={"X-Gardien-Instance": "jeton-fictif"})):
            assert r.status_code == 403 and r.json()["error"]["code"] == "peer_refused"
        assert e.focused == 0
        owner["account"] = None  # compte illisible (autre utilisateur, SYSTEM…) : refus / unreadable: refused
        assert client.get("/api/settings").status_code == 403
    finally:
        e.close()
    assert not PeerCheck(1, account_of=lambda *a: "x", own_account=lambda: "x")(None)  # pas d'adresse / no address
    assert not PeerCheck(1, account_of=lambda *a: "x", own_account=lambda: None)(("127.0.0.1", 5))


def test_peer_account_reads_the_real_tcp_table() -> None:
    """Le vrai propriétaire d'une connexion locale ouverte par ce processus est notre compte / the real owner of a
    loopback connection opened by this process is our own account."""
    import socket

    from gardien.server.app import _own_account, peer_account

    server = bind_socket(0)
    port = server.getsockname()[1]
    client = socket.create_connection(("127.0.0.1", port))
    try:
        accepted, _addr = server.accept()
        cport = client.getsockname()[1]
        assert peer_account("127.0.0.1", cport, port) == _own_account()
        assert peer_account("127.0.0.1", cport, port + 1) is None
        assert PeerCheck(port)(("127.0.0.1", cport)) is True
        accepted.close()
    finally:
        client.close()
        server.close()


def test_security_headers_everywhere(env: Env) -> None:
    client = env.client()
    for path in ("/api/status", "/", "/assets/app.js", "/une/page/inconnue"):
        r = client.get(path)
        assert r.headers["content-security-policy"] == CSP, path
        assert r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["referrer-policy"] == "no-referrer"
        assert r.headers["x-frame-options"] == "DENY"
    assert client.get("/api/status").headers["cache-control"] == "no-store"
    assert "frame-ancestors 'none'" in CSP and "script-src 'self';" in CSP
    js = client.get("/assets/app.js")
    assert js.headers["content-type"].startswith("text/javascript") and "immutable" in js.headers["cache-control"]
    # Index pour une route de l'interface, 404 pour un fichier absent / index for a UI route, 404 for a missing file.
    assert "Interface" in client.get("/documents/d_0123456789").text
    missing = client.get("/assets/absent.js")
    assert missing.status_code == 404 and missing.json()["error"]["code"] == "not_found"
    assert client.get("/../pyproject.toml").status_code in (401, 404)
    assert client.get("/api/inexistant").json()["error"]["code"] == "not_found"


def test_errors_never_echo_input(env: Env) -> None:
    client = env.client()
    r = client.get("/api/documents", params={"limit": "Jean Dupont"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_request" and "Jean" not in r.text
    r = client.put("/api/settings", json={"mode": "Jean Dupont"}, headers=env.origin)
    assert r.status_code == 400 and "Jean Dupont" not in r.text
    r = client.put("/api/settings", content=b"{pas du json", headers={**env.origin, "Content-Type": "application/json"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_request"
    r = client.get("/api/documents/d_0000000000")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


# --- Documents ----------------------------------------------------------------------------------------------

def test_text_import_detail_decisions_exports(env: Env, tmp_path: Path) -> None:
    client = env.client()
    r = client.post("/api/documents/import", json={"text": LETTER, "title": "Courrier fictif"}, headers=env.origin)
    assert r.status_code == 200
    item = r.json()["items"][0]
    assert set(item) == SUMMARY_KEYS and item["source"] == "paste"
    detail = wait_status(client, item["id"], ("analyzed",))
    for word in SECRET_WORDS:
        assert word not in json.dumps(detail, ensure_ascii=False)
    health = next(s for s in detail["sections"] if any(f["category"] == "SANTE" for f in s["findings"]))
    assert health["recommended"] == "mask_excerpts"
    listing = client.get("/api/documents", params={"status": "analyzed"}).json()
    assert listing["total"] == 1 and listing["items"][0]["id"] == item["id"]

    r = client.post(f"/api/documents/{item['id']}/decisions", headers=env.origin,
                    json={"section_id": health["id"], "decision": "mask_excerpts"})
    assert r.status_code == 200 and "[SANTE_1]" in r.json()["final_markdown"]
    r = client.post(f"/api/documents/{item['id']}/decisions", headers=env.origin,
                    json={"section_id": health["id"], "decision": "inconnue"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_decision"
    r = client.post(f"/api/documents/{item['id']}/apply-recommendations", headers=env.origin)
    assert r.status_code == 200 and r.json()["pending_decisions"] == 0

    r = client.post(f"/api/documents/{item['id']}/export", json={"format": "html"}, headers=env.origin)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    assert "attachment" in r.headers["content-disposition"] and "Rapport RGPD" in r.text
    assert "<script" not in r.text.lower() and "diabète" not in r.text
    target = tmp_path / "exports" / "rapport.md"
    target.parent.mkdir()
    r = client.post(f"/api/documents/{item['id']}/export", json={"format": "md", "path": str(target)},
                    headers=env.origin)
    assert r.status_code == 200 and r.json()["path"] == str(target)
    assert "[SANTE_1]" in target.read_text(encoding="utf-8")
    assert env.app.state.recent_exports  # pour « Afficher dans l'Explorateur » / for "show in Explorer"
    r = client.post(f"/api/documents/{item['id']}/export", json={"format": "exe"}, headers=env.origin)
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_format"
    r = client.post(f"/api/documents/{item['id']}/export", json={"format": "md", "path": "relatif.md"},
                    headers=env.origin)
    assert r.status_code == 400
    for unc in (r"\\serveur\partage\x.md", "/\\serveur\\partage\\x.md", "\\/serveur/partage/x.md",
                "//serveur/partage/x.md", r"\\?\UNC\serveur\partage\x.md"):
        r = client.post(f"/api/documents/{item['id']}/export", json={"format": "md", "path": unc}, headers=env.origin)
        assert r.status_code == 400 and r.json()["error"]["code"] == "network_path", unc

    original = client.get(f"/api/documents/{item['id']}/original")
    assert original.status_code == 200 and original.json()["markdown"] == LETTER
    actions = [j["action"] for j in client.get("/api/journal").json()["items"]]
    assert {"import", "anonymize", "decision", "export", "original_view"} <= set(actions)
    csv = client.get("/api/journal.csv")
    assert csv.headers["content-type"].startswith("text/csv") and "attachment" in csv.headers["content-disposition"]
    for word in (*SECRET_WORDS, "diabète"):
        assert word not in csv.text

    r = client.delete(f"/api/documents/{item['id']}", headers=env.origin)
    assert r.status_code == 204
    assert client.get(f"/api/documents/{item['id']}").status_code == 404


DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
FAKE_BYTES = b"PK\x03\x04 octets fictifs"


def _ready_document(env: Env, client: TestClient) -> str:
    r = client.post("/api/documents/import", json={"text": LETTER, "title": "Courrier fictif"}, headers=env.origin)
    assert r.status_code == 200
    doc_id = r.json()["items"][0]["id"]
    wait_status(client, doc_id, ("analyzed",))
    return doc_id


def _raiser(exc: Exception):
    def export(*_args: object, **_kwargs: object) -> tuple[bytes, str, str]:
        raise exc

    return export


def test_export_suffix_comes_from_the_server_file_name(env: Env, tmp_path: Path,
                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    """Contrat §3 : l'extension du fichier écrit vient du nom donné par le serveur (« file » donne .xlsx, .docx…), pas
    du nom du format / the written file's extension comes from the server's file name, not from the format name."""
    import os

    client = env.client()
    doc_id = _ready_document(env, client)
    names = {"file": ("document - version protégée.xlsx", XLSX_MIME),
             "docx": ("Courrier fictif - version protégée.docx", DOCX_MIME),
             "pdf": ("Courrier fictif - version protégée.pdf", "application/pdf")}
    calls: list[tuple[str, str, str]] = []

    def fake_export(d: str, fmt: str, *, source: str = "app") -> tuple[bytes, str, str]:
        calls.append((d, fmt, source))
        name, mime = names[fmt]
        return FAKE_BYTES, name, mime

    monkeypatch.setattr(env.pipe, "export", fake_export)
    folder = tmp_path / "exports"
    folder.mkdir()
    cases = ((folder / "classeur", "file", folder / "classeur.xlsx"),
             (folder / "classeur2.XLSX", "file", folder / "classeur2.XLSX"),
             (folder / "rapport.docx", "file", folder / "rapport.docx.xlsx"),
             (folder / "lettre", "docx", folder / "lettre.docx"),
             (folder / "lettre", "pdf", folder / "lettre.pdf"))
    for path, fmt, expected in cases:
        r = client.post(f"/api/documents/{doc_id}/export", json={"format": fmt, "path": str(path)},
                        headers=env.origin)
        assert r.status_code == 200 and r.json()["path"] == str(expected), (path, fmt)
        assert expected.read_bytes() == FAKE_BYTES
        assert os.path.normcase(str(expected.resolve())) in env.app.state.recent_exports
    assert [c[1] for c in calls] == ["file", "file", "file", "docx", "pdf"]
    assert all(c == (doc_id, c[1], "app") for c in calls)
    assert sorted(p.name for p in folder.iterdir()) == ["classeur.xlsx", "classeur2.XLSX", "lettre.docx",
                                                        "lettre.pdf", "rapport.docx.xlsx"]  # aucun .tmp laissé
    # Téléchargement : type MIME et nom du serveur (RFC 5987) / download: server MIME type and name.
    r = client.post(f"/api/documents/{doc_id}/export", json={"format": "file"}, headers=env.origin)
    assert r.status_code == 200 and r.headers["content-type"] == XLSX_MIME and r.content == FAKE_BYTES
    disposition = r.headers["content-disposition"]
    assert disposition.startswith('attachment; filename="document - version prot_g_e.xlsx"')
    assert "filename*=UTF-8''document%20-%20version%20prot%C3%A9g%C3%A9e.xlsx" in disposition
    # Formats inconnus : refusés avant le pipeline / unknown formats: refused before the pipeline.
    for fmt in ("exe", "", None, 3, "FILE", ["md"], "original"):
        r = client.post(f"/api/documents/{doc_id}/export", json={"format": fmt}, headers=env.origin)
        assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_format", fmt
    assert len(calls) == 6
    r = client.post("/api/documents/d_0000000000/export", json={"format": "file"}, headers=env.origin)
    assert r.status_code == 404


def test_export_conflicts_pass_through_as_409_and_write_nothing(env: Env, tmp_path: Path,
                                                                monkeypatch: pytest.MonkeyPatch) -> None:
    from gardien.pdfexport import PdfExportError
    from gardien.pipeline import PipelineError
    from gardien.wordexport import WordExportError

    client = env.client()
    doc_id = _ready_document(env, client)
    folder = tmp_path / "exports"
    folder.mkdir()
    for code in ("file_unavailable", "file_final_failed", "final_changed", "docx_export_failed",
                 "pdf_export_failed", "not_ready", "file_preparing"):
        monkeypatch.setattr(env.pipe, "export", _raiser(PipelineError(code, "Message fictif", "Fictitious message")))
        r = client.post(f"/api/documents/{doc_id}/export", json={"format": "file", "path": str(folder / code)},
                        headers=env.origin)
        assert r.status_code == 409 and r.json()["error"] == {"code": code, "fr": "Message fictif",
                                                              "en": "Fictitious message"}, code
    # Les erreurs des modules d'export restent des 409 bilingues, même sans le pipeline / the export modules' own
    # errors stay bilingual 409s, even without the pipeline.
    for exc in (WordExportError(), PdfExportError()):
        monkeypatch.setattr(env.pipe, "export", _raiser(exc))
        r = client.post(f"/api/documents/{doc_id}/export", json={"format": "pdf", "path": str(folder / "x")},
                        headers=env.origin)
        assert r.status_code == 409 and r.json()["error"] == {"code": exc.code, "fr": exc.fr, "en": exc.en}
    assert list(folder.iterdir()) == [] and not env.app.state.recent_exports


def test_export_never_writes_into_the_vault(env: Env, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import os

    client = env.client()
    doc_id = _ready_document(env, client)
    calls: list[str] = []

    def fake_export(_d: str, fmt: str, *, source: str = "app") -> tuple[bytes, str, str]:
        calls.append(fmt)
        return FAKE_BYTES, "document - version protégée.docx", DOCX_MIME

    monkeypatch.setattr(env.pipe, "export", fake_export)
    vault = config.data_dir() / "vault"
    vault.mkdir(parents=True, exist_ok=True)
    for path in (vault / "fuite", vault / "fuite.docx", vault):
        r = client.post(f"/api/documents/{doc_id}/export", json={"format": "file", "path": str(path)},
                        headers=env.origin)
        assert r.status_code == 400 and r.json()["error"]["code"] == "forbidden_folder", path
    assert calls == []  # refusé avant tout calcul / refused before any work
    # Un lien à côté, dont le nom complété pointe dans le coffre : refusé une fois l'extension connue.
    # A link next to it, whose completed name points into the vault: refused once the extension is known.
    outside = tmp_path / "dehors"
    outside.mkdir()
    try:
        os.symlink(vault / "cible.docx", outside / "lien.docx")
    except (OSError, NotImplementedError):
        return  # liens symboliques non permis à ce compte / symlinks not allowed for this account
    r = client.post(f"/api/documents/{doc_id}/export", json={"format": "file", "path": str(outside / "lien")},
                    headers=env.origin)
    assert r.status_code == 400 and r.json()["error"]["code"] == "forbidden_folder"
    assert not (vault / "cible.docx").exists() and not env.app.state.recent_exports


def test_word_and_pdf_exports_through_the_real_pipeline(env: Env, tmp_path: Path) -> None:
    """Word et PDF en texte seul, de bout en bout : jamais une valeur masquée / text-only Word and PDF, end to end:
    never a masked value."""
    import io

    import docx

    from gardien import pdfexport

    client = env.client()
    doc_id = _ready_document(env, client)
    folder = tmp_path / "exports"
    folder.mkdir()
    r = client.post(f"/api/documents/{doc_id}/export", json={"format": "docx", "path": str(folder / "lettre")},
                    headers=env.origin)
    if r.status_code == 400 and r.json()["error"]["code"] == "invalid_format":
        pytest.skip("Pipeline.export ne prend pas encore docx (lot G4) / not yet supported by the pipeline")
    assert r.status_code == 200 and r.json()["path"] == str(folder / "lettre.docx")
    text = "\n".join(p.text for p in docx.Document(folder / "lettre.docx").paragraphs)
    assert "[PERSONNE_1]" in text and "Demande de remboursement" in text
    for word in SECRET_WORDS:
        assert word not in text
    r = client.post(f"/api/documents/{doc_id}/export", json={"format": "docx"}, headers=env.origin)
    assert r.status_code == 200 and r.headers["content-type"] == DOCX_MIME
    assert "version%20prot%C3%A9g%C3%A9e.docx" in r.headers["content-disposition"]
    try:
        pdfexport.choose_fonts()
    except pdfexport.PdfExportError:
        return  # aucune police Windows / no Windows font
    import pypdf

    r = client.post(f"/api/documents/{doc_id}/export", json={"format": "pdf", "path": str(folder / "lettre")},
                    headers=env.origin)
    assert r.status_code == 200 and r.json()["path"] == str(folder / "lettre.pdf")
    reader = pypdf.PdfReader(io.BytesIO((folder / "lettre.pdf").read_bytes()), strict=True)
    pdf_text = "".join(page.extract_text() for page in reader.pages)
    assert "[PERSONNE_1]" in pdf_text and pdfexport.NOTES[("fr", False)] in pdf_text
    for word in SECRET_WORDS:
        assert word not in pdf_text


def test_same_format_csv_download_states_its_own_charset(env: Env) -> None:
    """Revue (final-ux-docs, app.py:879) : un CSV gardé en cp1252 partait avec « charset=utf-8 » (ajouté par
    Starlette) ; l'en-tête dit maintenant l'encodage du fichier. Pendant la préparation, 409 file_preparing.
    A cp1252 CSV went out with "charset=utf-8"; the header now states the file's encoding."""
    from gardien import samefmt

    client = env.client()
    csv = "Nom;Commentaire\r\nFictive;Rendez-vous à l’accueil\r\n".encode("cp1252")
    gate = threading.Event()
    real = samefmt.protect

    def held(*args: object, **kwargs: object):
        assert gate.wait(60)
        return real(*args, **kwargs)

    samefmt.protect = held
    try:
        r = client.post("/api/documents/import", files=[("files[]", ("liste.csv", csv, "text/csv"))],
                        headers=env.origin)
        doc_id = r.json()["items"][0]["id"]
        detail = wait_status(client, doc_id, ("ready", "analyzed", "error"))
        assert detail["file_export"]["state"] == "preparing" and detail["file_export"]["ext"] == "csv"
        r = client.post(f"/api/documents/{doc_id}/export", json={"format": "file"}, headers=env.origin)
        assert r.status_code == 409 and r.json()["error"]["code"] == "file_preparing"
    finally:
        gate.set()
        samefmt.protect = real
    env.pipe.wait(doc_id, until="file", timeout=120)
    r = client.post(f"/api/documents/{doc_id}/export", json={"format": "file"}, headers=env.origin)
    assert r.status_code == 200 and r.headers["content-type"] == "text/csv; charset=windows-1252"
    assert r.content.decode("cp1252").startswith("Nom;") and b"Fictive" not in r.content
    r = client.post(f"/api/documents/{doc_id}/export", json={"format": "md"}, headers=env.origin)
    assert r.headers["content-type"] == "text/markdown; charset=utf-8"


def test_multipart_upload_txt_and_docx(env: Env) -> None:
    client = env.client()
    docx = make_docx("Attestation", ["Je soussigné Bernard Fictif-Exemple, joignable au 06 12 34 56 78.",
                                     "Il souffre d'un diabète depuis 2019."])
    files = [("files[]", ("note_Bernard_Fictif.txt", b"Note de Bernard Fictif-Exemple.", "text/plain")),
             ("files[]", ("attestation.docx", docx, "application/octet-stream"))]
    r = client.post("/api/documents/import", files=files, headers=env.origin)
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert len(items) == 2 and "errors" not in r.json()
    for item in items:
        detail = wait_status(client, item["id"], ("analyzed", "ready", "error"))
        assert detail["status"] != "error", detail["error"]
        assert "Fictif-Exemple" not in detail["protected_markdown"] and "Bernard" not in detail["title"]
    kinds = sorted(i["kind"] for i in items)
    assert kinds == ["docx", "txt"]
    # Format refusé : erreur bilingue, rien n'est créé / refused format: bilingual error, nothing created.
    r = client.post("/api/documents/import", files=[("files[]", ("x.exe", b"MZ", "application/octet-stream"))],
                    headers=env.origin)
    assert r.status_code == 415 and r.json()["error"]["code"] == "unsupported_format"
    assert client.get("/api/documents").json()["total"] == 2


def test_import_paths_and_bad_requests(env: Env, tmp_path: Path) -> None:
    client = env.client()
    note = tmp_path / "note.txt"
    note.write_text("Rendez-vous avec Mme Jeanne Fictive le 3 mars.", encoding="utf-8")
    r = client.post("/api/documents/import", json={"paths": [str(note)]}, headers=env.origin)
    assert r.status_code == 200 and r.json()["items"][0]["kind"] == "txt"
    r = client.post("/api/documents/import", json={"paths": [str(tmp_path / "absent.txt")]}, headers=env.origin)
    assert r.status_code == 404 and r.json()["error"]["code"] == "file_not_found"
    r = client.post("/api/documents/import", json={"paths": ["relatif.txt"]}, headers=env.origin)
    assert r.status_code == 400
    # SEC-4 : séparateurs mêlés, chemins de périphérique : refusés avant tout accès disque / refused before any access.
    for bad, code in (("/\\203.0.113.7\\s\\x.pdf", "network_path"), ("\\/serveur/partage/x.pdf", "network_path"),
                      ("/\\attacker.example@SSL\\DavWWWRoot\\x.pdf", "network_path"),
                      ("\\\\?\\C:\\Windows\\win.ini", "invalid_request")):
        r = client.post("/api/documents/import", json={"paths": [bad]}, headers=env.origin)
        assert r.status_code == 400 and r.json()["error"]["code"] == code, bad
        r = client.post("/api/models/import", json={"path": bad}, headers=env.origin)
        assert r.status_code == 400 and r.json()["error"]["code"] == code, bad
    r = client.post("/api/documents/import", json={"text": "   "}, headers=env.origin)
    assert r.status_code == 400 and r.json()["error"]["code"] == "empty_text"
    r = client.post("/api/documents/import", json={}, headers=env.origin)
    assert r.status_code == 400
    r = client.delete("/api/documents", headers=env.origin)
    assert r.status_code == 400 and r.json()["error"]["code"] == "confirmation_required"
    r = client.delete("/api/documents", params={"confirm": "TOUT-EFFACER"}, headers=env.origin)
    assert r.status_code == 200 and r.json()["deleted"] == 1


NOT_FOUND = {"code": "file_not_found", "fr": "Fichier introuvable", "en": "File not found"}
UNSUPPORTED = {"code": "unsupported_format", "fr": "Format de fichier non pris en charge",
               "en": "Unsupported file format"}


def test_import_of_several_files_all_refused_lists_every_refusal(env: Env, tmp_path: Path) -> None:
    """Contrat C13 : aucun fichier ajouté → statut et code du premier refus, et la liste par fichier dans le corps,
    dans l'ordre / C13: none added → the first refusal's status and code, with the per-file list, in order."""
    client = env.client()
    tool = tmp_path / "outil.exe"
    tool.write_bytes(b"MZ")
    r = client.post("/api/documents/import", json={"paths": [str(tmp_path / "absent.txt"), str(tool)]},
                    headers=env.origin)
    assert r.status_code == 404, r.text
    assert r.json() == {"error": {**NOT_FOUND, "errors": [{"index": 0, **NOT_FOUND}, {"index": 1, **UNSUPPORTED}]}}
    files = [("files[]", ("x.exe", b"MZ", "application/octet-stream")),
             ("files[]", ("y.bin", b"\x00\x01", "application/octet-stream"))]
    r = client.post("/api/documents/import", files=files, headers=env.origin)
    assert r.status_code == 415
    assert r.json()["error"] == {**UNSUPPORTED, "errors": [{"index": 0, **UNSUPPORTED}, {"index": 1, **UNSUPPORTED}]}
    # Un seul fichier refusé : corps inchangé, sans liste / a single refused file: body unchanged, no list.
    r = client.post("/api/documents/import", json={"paths": [str(tool)]}, headers=env.origin)
    assert r.status_code == 415 and r.json() == {"error": UNSUPPORTED}
    assert client.get("/api/documents").json()["total"] == 0  # rien de créé / nothing created


def test_import_with_one_refused_and_one_added_stays_partial(env: Env, tmp_path: Path) -> None:
    client = env.client()
    tool = tmp_path / "outil.exe"
    tool.write_bytes(b"MZ")
    note = tmp_path / "note.txt"
    note.write_text("Rendez-vous avec Mme Jeanne Fictive le 3 mars.", encoding="utf-8")
    r = client.post("/api/documents/import", json={"paths": [str(tool), str(note)]}, headers=env.origin)
    assert r.status_code == 200, r.text
    body = r.json()
    assert [i["kind"] for i in body["items"]] == ["txt"] and body["errors"] == [{"index": 0, **UNSUPPORTED}]
    assert "error" not in body and client.get("/api/documents").json()["total"] == 1


NETWORK = {"code": "network_path", "fr": winutil.NETWORK_PATH_FR, "en": winutil.NETWORK_PATH_EN}


def test_import_paths_checks_each_path_on_its_own(env: Env, tmp_path: Path) -> None:
    """Contrat C18 : le contrôle d'un chemin (réseau, relatif, invalide) se fait dans son propre ajout ; un chemin
    refusé devient une entrée de `errors` (C13) et n'arrête pas les chemins valides / C18: each path is checked in its
    own job; a refused path becomes one `errors` entry and does not stop the valid ones."""
    client = env.client()
    share = "\\\\serveur-fictif\\partage\\x.pdf"
    note = tmp_path / "note.txt"
    note.write_text("Rendez-vous avec Mme Jeanne Fictive le 3 mars.", encoding="utf-8")
    # Une note valide, puis un chemin réseau : la note est ajoutée / a valid note, then a network path: note added.
    r = client.post("/api/documents/import", json={"paths": [str(note), share]}, headers=env.origin)
    assert r.status_code == 200, r.text
    body = r.json()
    assert [i["kind"] for i in body["items"]] == ["txt"] and body["errors"] == [{"index": 1, **NETWORK}]
    assert client.get("/api/documents").json()["total"] == 1
    # Chemin relatif ou invalide parmi d'autres : une entrée chacun, à sa place / relative or invalid path: one entry.
    r = client.post("/api/documents/import", json={"paths": ["relatif.txt", 7, str(note)]}, headers=env.origin)
    assert r.status_code == 200, r.text
    assert r.json()["errors"] == [
        {"index": 0, "code": "invalid_request", "fr": "Chemin absolu attendu", "en": "Absolute path expected"},
        {"index": 1, "code": "invalid_request", "fr": "Chemin invalide", "en": "Invalid path"}]
    assert len(r.json()["items"]) == 1 and client.get("/api/documents").json()["total"] == 2
    # Aucun ajouté : statut et code du premier refus, les deux entrées dans l'ordre / none added: first refusal.
    r = client.post("/api/documents/import", json={"paths": [str(tmp_path / "absent.txt"), share]},
                    headers=env.origin)
    assert r.status_code == 404, r.text
    assert r.json() == {"error": {**NOT_FOUND, "errors": [{"index": 0, **NOT_FOUND}, {"index": 1, **NETWORK}]}}
    r = client.post("/api/documents/import", json={"paths": [share, str(tmp_path / "absent.txt")]},
                    headers=env.origin)
    assert r.status_code == 400 and r.json()["error"]["code"] == "network_path"
    assert [e["code"] for e in r.json()["error"]["errors"]] == ["network_path", "file_not_found"]
    # Un seul chemin : son erreur, sans liste / a single path: its own error, no list.
    r = client.post("/api/documents/import", json={"paths": [share]}, headers=env.origin)
    assert r.status_code == 400 and r.json() == {"error": NETWORK}
    # Contrôles de la requête : toute la requête refusée / request-level checks: the whole request is refused.
    for bad in ("x.txt", [], {"a": 1}, None, [str(note)] * 101):
        r = client.post("/api/documents/import", json={"paths": bad}, headers=env.origin)
        assert r.status_code == 400 and r.json() == {"error": {"code": "invalid_request", "fr": "Liste de fichiers "
                                                               "invalide", "en": "Invalid file list"}}, bad
    assert client.get("/api/documents").json()["total"] == 2


# --- État, IA, retours, Claude / status, AI, feedback, Claude ---------------------------------------------------

def test_status_taxonomy_settings(env: Env) -> None:
    netguard.install()
    client = env.client()
    status = client.get("/api/status").json()
    assert status["app"]["version"] and status["engine"]["gdprguardian"] == "1.0.2"
    assert set(status["network"]) == {"guard", "blocked", "outbound", "allowed_sessions"}
    assert status["network"]["guard"] is True and isinstance(status["network"]["outbound"], int)
    assert status["llm"]["state"] == "stopped" and status["models"]["catalog"]
    assert status["library"] == {"documents": 0, "bytes": status["library"]["bytes"]}
    assert status["analyzer"]["prompt_version"] == "risque-1.0"  # analyseur factice des tests / test fake
    tax = client.get("/api/taxonomy", params={"lang": "en"}).json()
    assert len(tax["categories"]) == 15 and tax["categories"][0]["label"] == "Health"
    assert set(tax["levels"]) == {"aucun", "faible", "moyen", "eleve"}
    labels = {e["label"] for e in tax["engine_labels"]}
    assert {"PERSONNE", "IBAN", "NIR"} <= labels and "SANTE" not in labels and "PERSON" not in labels
    # Mode personnalisé : chaque catégorie servie est acceptée telle quelle par PUT /api/settings.
    # Custom mode: every category served is accepted as is by PUT /api/settings.
    names = [c["name"] for c in tax["disableable"]]
    assert names[0] == "personnes" and "secrets" not in names and all(c["fr"] and c["en"] for c in tax["disableable"])
    r = client.put("/api/settings", json={"mode": "personnalise", "disable": names}, headers=env.origin)
    assert r.status_code == 200 and r.json()["disable"] == names
    r = client.put("/api/settings", json={"disable": ["PERSONNE"]}, headers=env.origin)
    assert r.status_code == 400  # une balise n'est pas une catégorie / a tag is not a category
    client.put("/api/settings", json={"mode": "fort", "disable": []}, headers=env.origin)
    settings = client.get("/api/settings").json()
    assert settings["mode"] == "fort"
    r = client.put("/api/settings", json={"retention_days": 7, "language": "en"}, headers=env.origin)
    assert r.json()["retention_days"] == 7 and load_settings().language == "en"
    r = client.put("/api/settings", json={"inconnu": 1}, headers=env.origin)
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_settings"


def test_status_serves_the_models_folder(env: Env, tmp_path: Path) -> None:
    """Contrat C16 : /api/status sert `models.dir`, le dossier où va un téléchargement ou un import (celui du
    gestionnaire, ou `config.models_dir()`) / /api/status serves `models.dir`, where a download or an import goes."""
    from gardien.llm.models import ModelManager

    for manager, expected in ((ModelManager(search_dirs=[tmp_path / "aucun"], target_dir=tmp_path / "cible"),
                               str(tmp_path / "cible")),
                              (ModelManager(search_dirs=[tmp_path / "aucun"]), str(config.models_dir()))):
        app = create_app(KEY, 50998, pipeline=env.pipe, analyzer=env.analyzer, runtime=env.runtime,
                         models=manager, bus=env.bus, web_root=env.web, peer_check=False)
        client = TestClient(app, base_url="http://127.0.0.1:50998")
        assert client.get(f"/?k={KEY}", follow_redirects=False).status_code == 303
        models = client.get("/api/status").json()["models"]
        assert models["dir"] == expected and models["catalog"] == models["catalogue"]


EVALUATION = {"date": "2026-11-29", "prompt_version": "risque-1.1", "corpus_passages": 200,
              "passage": {"precision": 0.8268, "recall": 0.9545, "f1": 0.886, "fp_rate_negatives": 0.44},
              "category": {"micro_f1": 0.63, "macro_f1": 0.58}, "negatives_mask_recommended_rate": 0.21}


def test_status_evaluation_reads_the_packaged_c4_file(env: Env, tmp_path: Path,
                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    """HON-8 / C4 : `src/gardien/evaluation.json` (embarqué), exactement ses champs ; sinon null / exactly C4."""
    from gardien import server as server_pkg

    assert server_pkg.EVALUATION_FILE.parent.name == "gardien"  # dans le paquet, donc dans l'exécutable / bundled
    target = tmp_path / "evaluation.json"
    monkeypatch.setattr(server_pkg, "EVALUATION_FILE", target)
    monkeypatch.setattr(server_pkg, "_eval_cache", {})
    client = env.client()
    assert client.get("/api/status").json()["evaluation"] is None  # absent : rien d'inventé / missing: null
    target.write_text(json.dumps({**EVALUATION, "extra": "ignoré"}), encoding="utf-8")
    monkeypatch.setattr(server_pkg, "_eval_cache", {})
    assert client.get("/api/status").json()["evaluation"] == EVALUATION
    for broken in ({**EVALUATION, "passage": {**EVALUATION["passage"], "recall": 95.45}},  # pourcentage / percent
                   {**EVALUATION, "category": {"micro_f1": 0.6}}, {**EVALUATION, "corpus_passages": 0},
                   {k: v for k, v in EVALUATION.items() if k != "date"}, [1, 2]):
        target.write_text(json.dumps(broken), encoding="utf-8")
        monkeypatch.setattr(server_pkg, "_eval_cache", {})
        assert server_pkg.latest_evaluation() is None, broken
    target.write_text("{pas du json", encoding="utf-8")
    monkeypatch.setattr(server_pkg, "_eval_cache", {})
    assert server_pkg.latest_evaluation() is None


def test_status_storage_reports_drives_without_access_rights(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    """SEC-10 : Status.storage dit si le support du dossier des données garde les droits d'accès de Windows / whether
    the data folder's drive keeps Windows access rights."""
    client = env.client()
    storage = client.get("/api/status").json()["storage"]
    assert set(storage) == {"acl", "filesystem", "warning"}
    if sys.platform == "win32" and storage["filesystem"] == "NTFS":
        assert storage["acl"] is True and storage["warning"] is None
    monkeypatch.setattr(config, "volume_info", lambda path: (False, "exFAT"))  # clé USB / USB key
    monkeypatch.setattr(config, "_storage", {})
    storage = client.get("/api/status").json()["storage"]
    assert storage == {"acl": False, "filesystem": "exFAT", "warning": config.NO_ACL_WARNING}
    assert set(storage["warning"]) == {"code", "fr", "en"} and storage["warning"]["code"] == "no_acl"


def test_network_paths_say_what_to_do(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    """C9 : refus gardé (SEC-4), mais le message dit quoi faire ; il dépend de l'usage du chemin / the refusal stays,
    and the message says what to do, depending on what the path is for."""
    client = env.client()
    share = "\\\\203.0.113.7\\partage\\x.pdf"
    r = client.post("/api/documents/import", json={"paths": [share]}, headers=env.origin)
    assert r.status_code == 400
    assert r.json()["error"] == {"code": "network_path", "fr": winutil.NETWORK_PATH_FR,
                                 "en": winutil.NETWORK_PATH_EN}
    assert "glissez-le dans la fenêtre" in winutil.NETWORK_PATH_FR
    assert "drag it into the window" in winutil.NETWORK_PATH_EN
    r = client.post("/api/models/import", json={"path": "\\\\203.0.113.7\\partage\\olala.gguf"}, headers=env.origin)
    assert r.json()["error"] == {"code": "network_path", "fr": winutil.NETWORK_MODEL_FR,
                                 "en": winutil.NETWORK_MODEL_EN}
    r = client.post("/api/documents/import", json={"text": "Note fictive."}, headers=env.origin)
    doc_id = r.json()["items"][0]["id"]
    r = client.post(f"/api/documents/{doc_id}/export", json={"format": "md", "path": "//203.0.113.7/partage/x.md"},
                    headers=env.origin)
    assert r.json()["error"] == {"code": "network_path", "fr": winutil.NETWORK_FOLDER_FR,
                                 "en": winutil.NETWORK_FOLDER_EN}
    r = client.post("/api/documents/import", json={"paths": ["relatif.pdf"]}, headers=env.origin)
    assert r.json()["error"] == {"code": "invalid_request", "fr": "Chemin absolu attendu",
                                 "en": "Absolute path expected"}
    if sys.platform == "win32":  # lecteur réseau (net use Z:) : refusé aussi, même message / mapped drive: same
        real = winutil.drive_type
        monkeypatch.setattr(winutil, "drive_type",
                            lambda root: winutil.DRIVE_REMOTE if root.upper().startswith("Z:") else real(root))
        r = client.post("/api/documents/import", json={"paths": ["Z:\\Dossiers\\courrier.pdf"]}, headers=env.origin)
        assert r.status_code == 400 and r.json()["error"]["fr"] == winutil.NETWORK_PATH_FR


def _import_kept(client: TestClient, env: Env) -> str:
    doc_id = client.post("/api/documents/import", json={"text": "Rendez-vous avec Mme Jeanne Fictive."},
                         headers=env.origin).json()["items"][0]["id"]
    detail = wait_status(client, doc_id, ("ready", "analyzed"))
    assert detail["original_available"] is True  # gardé par défaut, 30 jours / kept by default, 30 days
    return doc_id


def test_settings_change_applies_retention_to_kept_originals_at_once(env: Env,
                                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    """C6 : « Garder l'original » ou la durée change → `apply_retention` tout de suite (sans attendre la boucle de
    maintenance, arrêtée ici) ; autre réglage ou même valeur → rien / applied at once; other or same value: nothing."""
    client = env.client()
    doc_id = _import_kept(client, env)
    calls: list[tuple[bool, int]] = []
    real = env.pipe.apply_retention

    def spy(settings=None):
        calls.append((settings.keep_original, settings.retention_days))
        return real(settings)

    monkeypatch.setattr(env.pipe, "apply_retention", spy)
    assert client.put("/api/settings", json={"theme": "dark"}, headers=env.origin).status_code == 200
    assert client.put("/api/settings", json={"retention_days": 30, "keep_original": True},
                      headers=env.origin).status_code == 200  # valeurs inchangées / unchanged values
    assert calls == []
    assert client.put("/api/settings", json={"retention_days": 7}, headers=env.origin).json()["retention_days"] == 7
    assert calls == [(True, 7)]
    assert client.get(f"/api/documents/{doc_id}/original").status_code == 200  # ajouté aujourd'hui : gardé / kept
    assert client.put("/api/settings", json={"keep_original": False}, headers=env.origin).status_code == 200
    assert calls == [(True, 7), (False, 7)]
    r = client.get(f"/api/documents/{doc_id}/original")  # effacé aussitôt / erased at once
    assert r.status_code == 404 and r.json()["error"]["code"] == "original_unavailable"
    assert client.get(f"/api/documents/{doc_id}").json()["original_available"] is False
    actions = [j["action"] for j in client.get("/api/journal").json()["items"]]
    assert "retention_purge" in actions


def test_settings_are_saved_even_if_retention_fails(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(settings=None):
        raise OSError("disque occupé / disk busy")

    monkeypatch.setattr(env.pipe, "apply_retention", broken)
    client = env.client()
    r = client.put("/api/settings", json={"retention_days": 3}, headers=env.origin)
    assert r.status_code == 200 and load_settings().retention_days == 3  # la boucle de maintenance réessaiera


def test_originals_impact_validates_like_settings(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    """C6 : GET /api/originals/impact appelle Library.original_impact(retention_days si gardé, sinon 0) ; requête
    validée comme les réglages / calls original_impact(days if kept else 0); query validated like the settings."""
    seen: list[int] = []

    def impact(retention_days: int, now=None) -> dict:
        seen.append(retention_days)
        return {"kept": 4, "erased_now": 1 if retention_days < 30 else 0}

    monkeypatch.setattr(env.library, "original_impact", impact, raising=False)
    client = env.client()
    url = "/api/originals/impact"
    r = client.get(url, params={"keep_original": "true", "retention_days": "7"})
    assert r.status_code == 200 and r.json() == {"kept": 4, "erased_now": 1}
    assert client.get(url, params={"keep_original": "false", "retention_days": "30"}).json()["erased_now"] == 1
    assert client.get(url, params={"keep_original": "true", "retention_days": "30"}).json()["erased_now"] == 0
    assert seen == [7, 0, 30]
    for params in ({"keep_original": "true", "retention_days": "400"},
                   {"keep_original": "true", "retention_days": "-1"},
                   {"keep_original": "true", "retention_days": "sept"},
                   {"keep_original": "peut-être", "retention_days": "7"}):
        r = client.get(url, params=params)
        assert r.status_code == 400, params
        body = r.json()["error"]
        assert set(body) == {"code", "fr", "en"} and body["code"] == "invalid_settings", params
        assert "peut-être" not in r.text and "sept" not in r.text  # jamais la valeur reçue / never echoes input
    for params in ({}, {"keep_original": "true"}, {"retention_days": "7"}):
        r = client.get(url, params=params)
        assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_request", params
    assert seen == [7, 0, 30]  # aucun appel pour une requête refusée / no call for a refused query
    assert env.client(login=False).get(url, params={"keep_original": "true", "retention_days": "7"}).status_code == 401


def test_originals_impact_counts_real_originals(env: Env) -> None:
    """Avec le vrai `Library.original_impact` du cœur ; une question n'efface rien / with core's real method; asking
    erases nothing."""
    client = env.client()
    doc_id = _import_kept(client, env)
    url = "/api/originals/impact"
    assert client.get(url, params={"keep_original": "true", "retention_days": "30"}).json() == {"kept": 1,
                                                                                               "erased_now": 0}
    assert client.get(url, params={"keep_original": "false", "retention_days": "30"}).json() == {"kept": 1,
                                                                                                "erased_now": 1}
    assert client.get(url, params={"keep_original": "true", "retention_days": "0"}).json()["erased_now"] == 1
    assert client.get(f"/api/documents/{doc_id}/original").status_code == 200  # une question n'efface rien


def test_analyze_resume_or_all_and_apply_recommendations_while_running(env: Env,
                                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    """C1 : corps vide → reprise, {"all": true} → tout ; C3 : 409 pendant l'analyse / C1 resume vs all; C3 409."""
    client = env.client()
    doc_id = client.post("/api/documents/import", json={"text": LETTER}, headers=env.origin).json()["items"][0]["id"]
    wait_status(client, doc_id, ("analyzed",))
    calls: list[tuple] = []
    monkeypatch.setattr(env.pipe, "analyze", lambda d, ids=None, **kw: calls.append((d, ids, kw)))
    assert client.post(f"/api/documents/{doc_id}/analyze", headers=env.origin).status_code == 200
    assert client.post(f"/api/documents/{doc_id}/analyze", json={"all": True}, headers=env.origin).status_code == 200
    assert client.post(f"/api/documents/{doc_id}/analyze", json={"all": "oui"}, headers=env.origin).status_code == 400
    assert calls == [(doc_id, None, {"source": "app"}), (doc_id, None, {"source": "app", "all_sections": True})]
    env.library.update(doc_id, status="analyzing")
    r = client.post(f"/api/documents/{doc_id}/apply-recommendations", headers=env.origin)
    assert r.status_code == 409 and r.json()["error"]["code"] == "analysis_running"
    env.library.update(doc_id, status="queued")
    assert client.post(f"/api/documents/{doc_id}/apply-recommendations", headers=env.origin).status_code == 409


def test_llm_and_models_routes(env: Env, tmp_path: Path) -> None:
    client = env.client()
    assert client.get("/api/llm").json()["state"] == "stopped"
    client.post("/api/llm/start", headers=env.origin)
    assert env.runtime.started.wait(5)
    assert client.get("/api/llm").json()["state"] == "ready"
    assert client.post("/api/llm/stop", headers=env.origin).json()["state"] == "stopped"
    assert env.runtime.stopped == 1
    assert client.get("/api/models").json()["selected"] == "olala-mini-q5"
    r = client.post("/api/models/download", json={"key": "olala-mini-q5"}, headers=env.origin)
    assert r.status_code == 200 and env.models.downloads == ["olala-mini-q5"]
    r = client.post("/api/models/download", json={"key": "inconnu"}, headers=env.origin)
    assert r.status_code == 400
    fake_model = tmp_path / "modele.gguf"
    fake_model.write_bytes(b"GGUF")
    r = client.post("/api/models/import", json={"path": str(fake_model)}, headers=env.origin)
    assert r.status_code == 200
    deadline = time.monotonic() + 5
    while not env.models.imported and time.monotonic() < deadline:
        time.sleep(0.02)
    assert env.models.imported == [fake_model]
    assert client.post("/api/models/cancel", headers=env.origin).status_code == 200


def test_feedback_routes(env: Env) -> None:
    client = env.client()
    templates = client.get("/api/feedback/templates", params={"lang": "fr"}).json()
    assert [t["id"] for t in templates["templates"]] == ["evolution", "performance", "detection", "autre"]
    assert templates["security_url"].endswith("/security/advisories/new")
    r = client.post("/api/feedback/check", headers=env.origin, json={
        "template": "autre", "fields": {"title": "Erreur à l'export", "what": "Mme Jeanne Fictive, 06 12 34 56 78"}})
    findings = {f["field"]: f for f in r.json()["findings"]}
    assert "what" in findings and "PERSONNE" in findings["what"]["labels"]
    assert "Jeanne" not in r.json()["cleaned"]["what"]
    r = client.post("/api/feedback/url", headers=env.origin, json={
        "template": "autre", "fields": {"title": "Erreur à l'export", "what": "Le bouton ne répond pas."}})
    body = r.json()
    assert body["url"].startswith("https://github.com/FlowLineIntegration/GDPRGuardian/issues/new?template=4-autre.yml")
    assert len(body["url"]) <= 6000 and body["truncated"] is False
    assert "github.com" in body["notice"] and "github.com" in templates["github_notice"]  # HON-15


def test_claude_routes_use_temp_config(env: Env, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    local, roaming = tmp_path / "Local", tmp_path / "Roaming"
    cfg = local / "Claude-Data" / "claude_fictif123" / "claude_desktop_config.json"
    cfg.parent.mkdir(parents=True)
    cfg.write_text(json.dumps({"preferences": {"x": 1}}), encoding="utf-8")
    roaming.mkdir()
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.setenv("APPDATA", str(roaming))
    client = env.client()
    status = client.get("/api/claude").json()
    assert status["desktop"]["configs"] == [{"path": str(cfg), "connected": False, "state": "disconnected"}]
    command = status["code"]["command"]
    assert command.startswith("claude mcp add --transport stdio --scope user ") and " gardien-rgpd -- " in command
    r = client.post("/api/claude/connect", headers=env.origin)
    assert r.json()["desktop"]["configs"][0]["connected"] is True
    assert r.json()["desktop"]["configs"][0]["state"] == "connected"
    data = json.loads(cfg.read_text(encoding="utf-8"))
    assert data["preferences"] == {"x": 1} and "gardien-rgpd" in data["mcpServers"]
    r = client.post("/api/claude/disconnect", headers=env.origin)
    assert r.json()["desktop"]["configs"][0]["connected"] is False
    actions = [j["action"] for j in client.get("/api/journal").json()["items"]]
    assert "claude_connect" in actions and "claude_disconnect" in actions


def test_instance_focus_needs_token(env: Env) -> None:
    client = env.client(login=False)
    assert client.post("/_instance/focus").status_code == 403
    assert client.post("/_instance/focus", headers={"X-Gardien-Instance": "faux"}).status_code == 403
    r = client.post("/_instance/focus", headers={"X-Gardien-Instance": "jeton-fictif", "Origin": "https://evil.example"})
    assert r.status_code == 403
    assert client.post("/_instance/focus", headers={"X-Gardien-Instance": "jeton-fictif"}).status_code == 200
    assert env.focused == 1


# --- Flux d'événements sur un vrai serveur / event stream on a real server ------------------------------------------

def test_sse_stream_on_real_server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    use_tmp_home(tmp_path, monkeypatch)
    sock = bind_socket(0)
    port = sock.getsockname()[1]
    env = Env(tmp_path, port=port, peer_check=True)  # vraie table TCP : ce processus est du bon compte
    handle = start_server(env.app, sock)
    try:
        with httpx.Client(base_url=handle.base_url, trust_env=False, timeout=10) as http, \
                httpx.Client(base_url=handle.base_url, trust_env=False, timeout=10) as writer, \
                httpx.Client(base_url=handle.base_url, trust_env=False, timeout=10) as stranger:
            r = http.get(f"/?k={KEY}", follow_redirects=False)
            session = r.cookies[env.cookie]
            writer.cookies.set(env.cookie, session)

            def post_text() -> None:
                writer.post("/api/documents/import", json={"text": "Bonjour Mme Jeanne Fictive."},
                            headers={"Origin": handle.base_url})
                env.bus.publish("models.verified", key="olala-mini-q5", verified=True)  # C7 : vérification finie

            events: list[dict] = []
            with http.stream("GET", "/api/events") as stream:
                assert stream.headers["content-type"].startswith("text/event-stream")
                assert stream.headers["content-security-policy"] == CSP
                deadline = time.monotonic() + 30
                imported = False
                for line in stream.iter_lines():
                    if line.startswith("data: "):
                        events.append(json.loads(line[6:]))
                        if not imported:
                            imported = True
                            threading.Thread(target=post_text, daemon=True).start()
                    ready = any(e["type"] == "document.updated" and e["document"]["status"] in ("ready", "analyzed")
                                for e in events)
                    if (ready and any(e["type"] == "models.verified" for e in events)) or time.monotonic() > deadline:
                        break
            types = [e["type"] for e in events]
            assert types[0] == "network.status" and set(events[0]["network"]) == {"guard", "blocked", "outbound",
                                                                                   "allowed_sessions"}
            assert "document.created" in types and "document.updated" in types
            assert {"type": "models.verified", "key": "olala-mini-q5", "verified": True} in events
            assert stranger.get("/api/events").status_code == 401
    finally:
        handle.stop()
        env.close()
    assert not handle.thread.is_alive()
