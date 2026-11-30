"""Fichier dans son format construit après « ready » (contrat partagé F4/F5) et cas jamais passés par la chaîne /
same-format file built after "ready" (shared contract) and cases never run through the pipeline before.

Un seul fil construit les fichiers, un à la fois, dans l'ordre ; il garde les octets d'origine en mémoire jusqu'à la
fin de la construction seulement. Pendant ce temps file_export dit « preparing » et l'export « file » répond 409
file_preparing ; un « preparing » enregistré sans travail vivant se lit « unavailable » / file_interrupted.
One worker builds the files, one at a time, in order; it holds the original bytes in memory until the build ends.

Données fictives ; GARDIEN_HOME temporaire ; vrai moteur, vrai bac à sable, faux analyseur.
Fictitious data; temporary GARDIEN_HOME; real engine, real sandbox, fake analyser.
"""

from __future__ import annotations

import io
import os
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from _core_support import FakeAnalyzer, make_docx, make_msg, make_pdf, make_xlsx, use_tmp_home
from gardien import mcp_server, pipeline, samefmt
from gardien.engine import ENGINE
from gardien.events import EventBus
from gardien.pipeline import Pipeline, PipelineError
from gardien.settings import Settings
from gardien.store import BLOB_KINDS, Library, process_started

NNBSP = chr(0x202F)
SECRETS = ("Camille", "Fictive", "Laurent Exemple", "06 98 76 54 32", "camille.fictive@exemple.fr")
PREPARING_DOCX = {"state": "preparing", "ext": "docx", "layout": True, "removed": {}, "reason": None,
                  "text_docx": False, "text_pdf": True}


class Env:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.library = Library(root / "lib")
        self.pipe = self.new_pipeline()

    def new_pipeline(self) -> Pipeline:
        return Pipeline(self.library, ENGINE, FakeAnalyzer(), EventBus(maxsize=100000),
                        settings_loader=lambda: Settings(auto_analyze=False), maintenance=False)

    def ready(self, data: bytes, name: str) -> str:
        doc_id = self.pipe.import_bytes(data, name)
        assert self.pipe.wait(doc_id, until="ready", timeout=180)["status"] == "ready"
        return doc_id

    def built(self, data: bytes, name: str) -> str:
        doc_id = self.ready(data, name)
        self.pipe.wait(doc_id, until="file", timeout=180)
        return doc_id

    def idle(self, pipe: Pipeline | None = None, timeout: float = 120) -> None:
        """Le fil des fichiers n'a plus rien en cours / the file worker has nothing left."""
        pipe = pipe or self.pipe
        deadline = time.monotonic() + timeout
        while pipe._file_pending and time.monotonic() < deadline:
            time.sleep(0.05)
        assert not pipe._file_pending

    def token(self, doc_id: str) -> str:
        return self.library.get_json(doc_id, "report", None)["file"]["job"]

    def new_pipeline_detail(self, doc_id: str) -> dict:
        """Le détail lu par une autre chaîne sur la même bibliothèque / the detail read by another pipeline."""
        other = self.new_pipeline()
        try:
            return other.detail(doc_id) or {}
        finally:
            other.shutdown()

    def close(self) -> None:
        self.pipe.shutdown()
        self.library.close()


def _until(check, timeout: float = 120) -> None:
    deadline = time.monotonic() + timeout
    while not check():
        assert time.monotonic() < deadline, "délai dépassé / timed out"
        time.sleep(0.05)


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    use_tmp_home(tmp_path, monkeypatch)
    e = Env(tmp_path)
    yield e
    e.close()


@pytest.fixture
def gate(monkeypatch: pytest.MonkeyPatch):
    """Construction des fichiers retenue jusqu'à `gate.open()` ; `calls` : le texte protégé de chaque construction,
    dans l'ordre / file builds held until `gate.open()`; `calls`: each build's protected text, in order."""
    real = samefmt.protect
    event = threading.Event()
    calls: list[str] = []

    def gated(data: bytes, ext: str, **kwargs: object):
        calls.append(str(kwargs.get("protected_md")))
        assert event.wait(120)
        return real(data, ext, **kwargs)

    monkeypatch.setattr(samefmt, "protect", gated)
    yield SimpleNamespace(open=event.set, calls=calls)
    event.set()


def letter() -> bytes:
    return make_docx("Compte rendu", ["Réunion avec Mme Camille Fictive et M. Laurent Exemple.",
                                      "Mme Fictive est joignable au 06 98 76 54 32 ou à camille.fictive@exemple.fr."])


def _text(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return "\n".join(z.read(n).decode("utf-8", "replace") for n in z.namelist())


def _live(token: str) -> bool:
    with pipeline._live_files_lock:
        return token in pipeline._live_files


def test_ready_comes_before_the_file_and_the_file_export_waits(env: Env, gate) -> None:
    doc_id = env.ready(letter(), "lettre.docx")
    fe = env.pipe.detail(doc_id)["file_export"]
    assert fe == PREPARING_DOCX
    token = env.library.get_json(doc_id, "report", None)["file"]["job"]
    assert _live(token)
    with pytest.raises(PipelineError) as info:
        env.pipe.export(doc_id, "file")
    err = info.value
    assert (err.code, err.http_status) == ("file_preparing", 409)
    assert err.fr == f"Le fichier est encore en préparation{NNBSP}; réessayez dans un instant."
    assert err.en == "The file is still being prepared; try again in a moment."
    # Le texte, le Word et le PDF en texte seul n'attendent pas / text, Word and PDF do not wait.
    for fmt, magic in (("md", b""), ("docx", b"PK"), ("pdf", b"%PDF")):
        data = env.pipe.export(doc_id, fmt)[0]
        assert data and data.startswith(magic)
    journal = [j["details"] for j in env.library.journal_list() if j["action"] == "anonymize"]
    assert journal[0]["file"] == "preparing" and journal[0]["file_code"] is None
    assert not env.library.has_blob(doc_id, "protected_file")
    gate.open()
    env.pipe.wait(doc_id, until="file", timeout=180)
    fe = env.pipe.detail(doc_id)["file_export"]
    assert fe["state"] == "ready" and fe["ext"] == "docx" and fe["reason"] is None
    data, name, _mime = env.pipe.export(doc_id, "file")
    assert name.endswith("version protégée.docx") and not any(s in _text(data) for s in SECRETS)
    env.idle()
    assert not _live(token)  # octets oubliés / bytes released
    # Rien que les blocs connus (texte, carte, fichier protégé) : jamais les octets d'origine / only the known blobs.
    files = {p.name for p in (env.library.vault / doc_id).iterdir()}
    assert files <= {f"{kind}.bin" for kind in BLOB_KINDS}, files


def test_delete_during_preparation_stores_nothing(env: Env, gate) -> None:
    doc_id = env.ready(letter(), "efface.docx")
    _until(lambda: gate.calls)  # construction commencée / build started
    job = env.pipe._file_pending[doc_id]
    env.pipe.delete(doc_id)
    assert job.cancelled and job.data is None and job.converted is None  # octets oubliés tout de suite / released
    gate.open()
    env.idle()
    assert env.library.get(doc_id) is None and not (env.library.vault / doc_id).exists()
    assert not list(env.library.vault.rglob("protected_file*"))


def test_purge_all_during_preparation_stores_nothing(env: Env, gate) -> None:
    first = env.ready(letter(), "un.docx")
    second = env.ready(letter(), "deux.docx")
    tokens = [env.token(first), env.token(second)]
    assert env.pipe.delete_all() == 2
    gate.open()
    _until(lambda: not any(_live(t) for t in tokens))  # les deux travaux finis ou écartés / both jobs done
    env.idle()
    for doc_id in (first, second):
        assert env.library.get(doc_id) is None and not (env.library.vault / doc_id).exists()
    assert not list(env.library.vault.rglob("*.bin"))


def test_a_new_pipeline_over_a_stored_preparing_says_interrupted(env: Env, gate) -> None:
    """Gardien fermé pendant la préparation : la nouvelle chaîne lit « unavailable » / file_interrupted, et le texte
    seul reste possible / Gardien closed while preparing: the new pipeline reads file_interrupted."""
    doc_id = env.ready(letter(), "lettre.docx")
    token = env.token(doc_id)
    env.pipe.shutdown()
    gate.open()
    _until(lambda: not _live(token))
    env.idle()
    # Noté « interrompu » à l'arrêt, une seule ligne au registre / recorded "interrupted" at shutdown, one journal row.
    assert env.library.get_json(doc_id, "report", None)["file"] == {"state": "unavailable", "code": "file_interrupted",
                                                                     "text_docx": True}
    env.pipe = env.new_pipeline()
    fe = env.pipe.detail(doc_id)["file_export"]
    assert fe["state"] == "unavailable" and fe["text_docx"] is True and fe["ext"] is None
    assert fe["reason"] == samefmt.reason("file_interrupted")
    assert fe["reason"]["fr"] == ("La préparation du fichier a été interrompue (Gardien a été fermé). Ajoutez de "
                                  "nouveau le document pour obtenir le fichier.")
    with pytest.raises(PipelineError) as info:
        env.pipe.export(doc_id, "file")
    assert info.value.code == "file_unavailable" and "interrompue" in info.value.fr
    # Le message cite le Word et le PDF en texte seul, que l'export accepte ici (revue core-ux, pipeline.py:158) /
    # the message names the text-only Word and PDF, which the export accepts here.
    assert info.value.fr.endswith(" Les versions texte seul (Word ou PDF) et les exports en texte restent possibles.")
    assert info.value.en.endswith(" The text-only Word or PDF and the text exports are still available.")
    assert env.pipe.wait(doc_id, until="file", timeout=5)["status"] == "ready"
    assert env.pipe.export(doc_id, "docx")[0].startswith(b"PK")


def test_preparing_in_another_process(env: Env) -> None:
    """Préparation menée par l'autre processus : « preparing » tant qu'il vit, « interrompu » s'il est mort /
    preparation run by the other process: "preparing" while it lives, "interrupted" once dead."""
    doc_id = env.built(letter(), "lettre.docx")
    rep = env.library.get_json(doc_id, "report", None)
    parent = os.getppid()
    rep["file"] = {"state": "preparing", "family": "word", "ext": "docx", "layout": True, "text_docx": False,
                   "job": "0123456789abcdef", "pid": parent, "started": process_started(parent)}
    env.library.put_json(doc_id, "report", rep)
    assert env.pipe.detail(doc_id)["file_export"] == PREPARING_DOCX
    with pytest.raises(PipelineError) as info:
        env.pipe.export(doc_id, "file")
    assert info.value.code == "file_preparing"
    dead = subprocess.Popen([sys.executable, "-c", "pass"], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    dead.wait(60)
    rep["file"]["pid"], rep["file"]["started"] = dead.pid, 1.0
    env.library.put_json(doc_id, "report", rep)
    assert env.pipe.detail(doc_id)["file_export"]["reason"]["code"] == "file_interrupted"


def test_a_file_built_by_the_previous_version_is_never_served(env: Env) -> None:
    """Fichier construit par la version d'avant les listes à garder (carte « v » 1, report["file"] sans « v ») :
    « older_document » dans le détail et à l'export, avec ou sans décision ; le texte seul reste possible / a file
    built before the keep-list writers is never served, with or without a decision; text-only stays available."""
    doc_id = env.built(letter(), "lettre.docx")
    rep = env.library.get_json(doc_id, "report", None)
    assert rep["file"]["v"] == samefmt.types.FORMAT_VERSION == 3
    assert env.pipe.export(doc_id, "file")[0].startswith(b"PK")
    old = {k: v for k, v in rep["file"].items() if k != "v"}  # report d'avant / report from before
    env.library.put_json(doc_id, "report", {**rep, "file": old})
    fe = env.pipe.detail(doc_id)["file_export"]
    assert fe["state"] == "unavailable" and fe["reason"] == samefmt.reason("older_document") and fe["text_docx"]
    with pytest.raises(PipelineError) as info:
        env.pipe.export(doc_id, "file")
    assert info.value.code == "file_unavailable" and info.value.http_status == 409
    # Version 2 (avant les symboles comptés comme unités et le balayage de chaque attribut) : refusée de même.
    # Version 2 (before symbols became units and every attribute value was swept): refused the same way.
    env.library.put_json(doc_id, "report", {**rep, "file": {**rep["file"], "v": 2}})
    assert env.pipe.detail(doc_id)["file_export"]["reason"] == samefmt.reason("older_document")
    # Report à jour mais carte de la version 1 : refusé aussi, même sans décision / current report, version-1 map.
    env.library.put_json(doc_id, "report", rep)
    fmap = env.library.get_json(doc_id, "protected_file_map", None)
    env.library.put_json(doc_id, "protected_file_map", {**fmap, "v": 1})
    with pytest.raises(PipelineError) as info:
        env.pipe.export(doc_id, "file")
    assert info.value.code == "file_unavailable" and "ajoutez-le de nouveau" in info.value.fr
    assert env.pipe.export(doc_id, "docx")[0].startswith(b"PK") and env.pipe.export(doc_id, "pdf")[0][:4] == b"%PDF"


def test_two_imports_back_to_back_are_built_in_order(env: Env, gate) -> None:
    first = env.ready(letter(), "premier.docx")
    second = env.ready(make_docx("Note", ["Rendez-vous avec M. Laurent Exemple."]), "second.docx")
    for doc_id in (first, second):
        assert env.pipe.detail(doc_id)["file_export"]["state"] == "preparing"
    _until(lambda: second in env.pipe._file_pending)  # en file derrière le premier / queued behind the first
    time.sleep(0.3)
    assert len(gate.calls) == 1  # un seul à la fois / one at a time
    gate.open()
    for doc_id in (first, second):
        env.pipe.wait(doc_id, until="file", timeout=180)
        assert env.pipe.detail(doc_id)["file_export"]["state"] == "ready"
    texts = [env.library.get_text(d, "protected_md") for d in (first, second)]
    assert gate.calls == texts  # dans l'ordre des imports / in import order


def test_a_full_file_queue_never_delays_ready(env: Env, gate, monkeypatch: pytest.MonkeyPatch) -> None:
    """Chaque travail en attente garde ses octets : au-delà de la limite, le fil d'import attend une place, mais le
    document est déjà « ready » / each pending job holds its bytes: beyond the limit the import thread waits for room,
    but the document is already "ready"."""
    monkeypatch.setattr(pipeline, "MAX_PENDING_FILES", 1)
    first = env.ready(letter(), "un.docx")
    _until(lambda: gate.calls)
    second = env.ready(make_docx("Note", ["Rendez-vous avec M. Laurent Exemple."]), "deux.docx")
    assert env.pipe.detail(second)["file_export"]["state"] == "preparing"
    assert second not in env.pipe._file_pending  # attend une place / waits for room
    gate.open()
    for doc_id in (first, second):
        env.pipe.wait(doc_id, until="file", timeout=180)
        assert env.pipe.detail(doc_id)["file_export"]["state"] == "ready"


def test_mcp_anonymize_file_answers_within_its_delay_while_the_file_is_long(env: Env, gate, tmp_path: Path,
                                                                           monkeypatch: pytest.MonkeyPatch) -> None:
    """Le fichier est attendu dans le délai de l'outil (FILE_WAIT_S), jamais au-delà / the file is waited for within
    the tool's delay, never beyond."""
    monkeypatch.setattr(mcp_server, "FILE_WAIT_S", 1.5)
    source = tmp_path / "lettre.docx"
    source.write_bytes(letter())
    started = time.monotonic()
    page = mcp_server.Gardien(env.pipe).anonymize_file(str(source), None, None)
    assert time.monotonic() - started < 60 and page.status in ("ready", "queued", "analyzing", "analyzed")
    assert page.text and not any(s in page.text for s in SECRETS)
    assert env.pipe.detail(page.document_id)["file_export"]["state"] == "preparing"
    gate.open()


def test_mcp_anonymize_file_stores_a_quick_file_before_answering(env: Env, tmp_path: Path) -> None:
    """Revue (completeness, mcp_server.py:539) : comme avant la construction différée, un fichier construit dans le
    délai de l'outil est enregistré avant sa réponse / as before the deferred build, a file built within the tool's
    delay is stored before it answers."""
    source = tmp_path / "lettre.docx"
    source.write_bytes(letter())
    page = mcp_server.Gardien(env.pipe).anonymize_file(str(source), None, None)
    assert env.pipe.detail(page.document_id)["file_export"]["state"] == "ready"


def test_mcp_session_end_finishes_the_file_instead_of_dropping_it(env: Env, gate, tmp_path: Path,
                                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    """Revue (completeness, mcp_server.py:539) : la fin de la session Claude (entrée standard fermée) annulait la
    construction en cours ; l'application lisait « interrompue (Gardien a été fermé) » et le fichier était perdu. La
    fin de session laisse désormais finir les fichiers en préparation (au plus FILE_DRAIN_S). The end of the Claude
    session cancelled the running build; it now lets the files being prepared finish (at most FILE_DRAIN_S)."""
    monkeypatch.setattr(mcp_server, "FILE_WAIT_S", 0.5)
    source = tmp_path / "lettre.docx"
    source.write_bytes(letter())
    gardien = mcp_server.Gardien(env.pipe)
    page = gardien.anonymize_file(str(source), None, None)
    doc_id = page.document_id
    assert env.pipe.detail(doc_id)["file_export"]["state"] == "preparing"
    threading.Timer(1.0, gate.open).start()  # la construction finit pendant l'arrêt / the build ends during shutdown
    gardien.shutdown()
    env.pipe = env.new_pipeline()  # l'application, sur la même bibliothèque / the app, on the same library
    fe = env.pipe.detail(doc_id)["file_export"]
    assert fe["state"] == "ready", fe
    data, name, _mime = env.pipe.export(doc_id, "file")
    assert name.endswith("version protégée.docx") and not any(s in _text(data) for s in SECRETS)


def _file_journal(env: Env) -> list[dict]:
    return [j for j in env.library.journal_list() if j["action"] == "file_build"]


def test_the_outcome_of_the_deferred_build_is_journalled(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    """Décision du responsable : l'issue de la construction différée est inscrite au registre (document, famille,
    extension, état prêt ou indisponible, raison), jamais aucun contenu / owner's decision: the outcome of the
    deferred build is journalled (document, family, extension, state, reason), never any content."""
    doc_id = env.built(letter(), "lettre.docx")
    entries = _file_journal(env)
    assert len(entries) == 1 and entries[0]["doc_id"] == doc_id and entries[0]["source"] == "app"
    details = entries[0]["details"]
    assert {k: details[k] for k in ("family", "ext", "file")} == {"family": "word", "ext": "docx", "file": "ready"}
    assert "file_code" not in details and isinstance(details["duration_ms"], int)
    # Refus pendant la construction : l'état et sa raison / refused during the build: the state and its reason.
    monkeypatch.setattr(samefmt, "protect", lambda *a, **k: samefmt.Outcome("unavailable", None, "file_residual", 3))
    refused = env.built(make_xlsx([["Nom"], ["Camille Fictive"]]), "liste.xlsx")
    entry = next(e for e in _file_journal(env) if e["doc_id"] == refused)
    assert {k: entry["details"].get(k) for k in ("family", "ext", "file", "file_code")} == {
        "family": "sheet", "ext": "xlsx", "file": "unavailable", "file_code": "file_residual"}
    assert env.pipe.detail(refused)["file_export"]["reason"]["code"] == "file_residual"
    dump = str(env.library.journal_list()) + env.library.journal_csv()
    assert not any(s in dump for s in (*SECRETS, "lettre", "liste"))
    # Un format sans fichier (PDF) n'a pas de construction : rien de plus / a format without a file: nothing more.
    env.built(make_pdf([["Note", "Réunion avec Mme Camille Fictive."]]), "note.pdf")
    assert len(_file_journal(env)) == 2


def test_a_build_dropped_at_shutdown_is_journalled_as_interrupted(env: Env, gate) -> None:
    doc_id = env.ready(letter(), "lettre.docx")
    _until(lambda: gate.calls)
    env.pipe.shutdown()
    gate.open()
    entries = _file_journal(env)
    assert [(e["doc_id"], e["details"]["file"], e["details"]["file_code"]) for e in entries] == [
        (doc_id, "unavailable", "file_interrupted")]
    env.idle()
    assert len(_file_journal(env)) == 1  # construction finie ensuite : rien de plus / the build ends later: nothing


def test_a_build_storing_at_shutdown_is_journalled_once(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    """Revue finale (pipeline.py:1176) : l'arrêt pendant l'enregistrement du fichier construit inscrivait « interrompu »
    pendant que la construction inscrivait « prêt » ; le registre et son CSV disaient « interrompu » pour un fichier
    prêt. La construction qui enregistre finit et inscrit seule son issue. Shutdown during the store journalled
    "interrupted" while the build journalled "ready"; the storing build now finishes and journals alone."""
    storing = threading.Event()
    real = env.library.put_blob

    def slow(doc_id: str, kind: str, data: bytes) -> None:
        if kind == "protected_file":
            storing.set()
            time.sleep(1.5)  # gros fichier chiffré puis fsync / large encrypted file then fsync
        real(doc_id, kind, data)

    monkeypatch.setattr(env.library, "put_blob", slow)
    doc_id = env.ready(letter(), "lettre.docx")
    assert storing.wait(120)
    env.pipe.shutdown()
    entries = _file_journal(env)
    assert [(e["doc_id"], e["details"]["file"]) for e in entries] == [(doc_id, "ready")], entries
    assert env.library.get_json(doc_id, "report", None)["file"]["state"] == "ready"
    assert env.library.has_blob(doc_id, "protected_file")


def test_a_build_lost_with_its_process_is_journalled_when_seen(env: Env) -> None:
    """Revue finale (mcp_server.py:804) : un client MCP conforme ferme l'entrée standard, attend 2 s puis tue tout le
    processus ; la construction était perdue sans aucune ligne au registre (l'arrêt qui l'inscrit ne tournait
    jamais). Un « preparing » sans travail vivant est noté et inscrit, une seule fois, par le premier qui le voit. A
    spec-compliant MCP client kills the process 2 s after closing stdin; the lost build left no journal row. A
    "preparing" without a live job is recorded and journalled once, by whoever sees it first."""
    doc_id = env.built(letter(), "lettre.docx")
    before = len(_file_journal(env))
    rep = env.library.get_json(doc_id, "report", None)
    dead = subprocess.Popen([sys.executable, "-c", "pass"], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    dead.wait(60)
    rep["file"] = {"state": "preparing", "family": "word", "ext": "docx", "layout": True, "text_docx": False,
                   "job": "0123456789abcdef", "pid": dead.pid, "started": 1.0}
    env.library.put_json(doc_id, "report", rep)
    for _ in range(3):  # lu plusieurs fois, et par une autre chaîne : une seule ligne / read again: one row
        assert env.pipe.detail(doc_id)["file_export"]["reason"]["code"] == "file_interrupted"
        assert env.new_pipeline_detail(doc_id)["file_export"]["reason"]["code"] == "file_interrupted"
    entries = _file_journal(env)[: len(_file_journal(env)) - before]
    assert [(e["doc_id"], e["details"]) for e in entries] == [
        (doc_id, {"family": "word", "ext": "docx", "file": "unavailable", "file_code": "file_interrupted"})]
    assert env.library.get_json(doc_id, "report", None)["file"]["state"] == "unavailable"


def test_a_file_that_cannot_be_stored_reads_unavailable_not_interrupted(env: Env,
                                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    """Revue (completeness, pipeline.py:973) : un échec d'écriture du fichier (disque plein) laissait « preparing »
    avec un travail mort, lu « interrompue (Gardien a été fermé) » alors que Gardien tournait, et rien au registre.
    A failed write left a dead "preparing", read "interrupted (Gardien was closed)" while Gardien was running."""
    real = env.library.put_blob

    def full(doc_id: str, kind: str, data: bytes) -> None:
        if kind == "protected_file":
            raise OSError(28, "No space left on device")
        real(doc_id, kind, data)

    monkeypatch.setattr(env.library, "put_blob", full)
    doc_id = env.built(letter(), "lettre.docx")
    fe = env.pipe.detail(doc_id)["file_export"]
    assert fe["state"] == "unavailable" and fe["reason"]["code"] == "file_internal" and fe["text_docx"], fe
    assert not env.library.has_blob(doc_id, "protected_file") and not env.library.has_blob(doc_id,
                                                                                          "protected_file_map")
    with pytest.raises(PipelineError) as info:
        env.pipe.export(doc_id, "file")
    assert info.value.code == "file_unavailable" and "interrompue" not in info.value.fr
    assert [e["details"]["file_code"] for e in _file_journal(env)] == ["file_internal"]
    assert env.pipe.export(doc_id, "docx")[0].startswith(b"PK")


def test_word_and_pdf_are_accepted_for_every_document_with_text(env: Env, gate,
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    """Contrat partagé : « docx » et « pdf » pour tout document qui a du texte, quel que soit file_export / shared
    contract: "docx" and "pdf" for any document with text, whatever file_export says."""
    preparing = env.ready(letter(), "prepare.docx")  # fichier en préparation / file being prepared
    gate.open()
    docs = {"preparing": preparing,
            "ready": env.built(letter(), "pret.docx"),
            "sheet": env.built(make_xlsx([["Nom"], ["Fictive"]]), "liste.xlsx"),
            "pdf": env.built(make_pdf([["Mme Camille Fictive est suivie."]]), "note.pdf"),
            "txt": env.built(b"Bonjour Mme Camille Fictive.", "note.txt")}
    pasted = env.pipe.import_text("Bonjour Mme Camille Fictive.", title="collé")
    env.pipe.wait(pasted, until="ready", timeout=60)
    docs["pasted"] = pasted
    from gardien.samefmt import sandbox

    def boom(*_a: object, **_k: object) -> None:
        raise RuntimeError("Camille Fictive")

    monkeypatch.setattr(sandbox, "run_protect", boom)
    docs["failed"] = env.built(letter(), "rate.docx")
    assert env.pipe.detail(docs["failed"])["file_export"]["state"] == "unavailable"
    for label, doc_id in docs.items():
        for fmt, magic in (("docx", b"PK"), ("pdf", b"%PDF")):
            data, name, _mime = env.pipe.export(doc_id, fmt)
            assert data.startswith(magic) and name.endswith("." + fmt), (label, fmt)


def test_file_too_large_is_refused_with_its_reason(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    from gardien.samefmt import sandbox

    monkeypatch.setattr(sandbox, "MAX_FILE_BYTES", 64)
    doc_id = env.built(letter(), "gros.docx")
    fe = env.pipe.detail(doc_id)["file_export"]
    assert fe["state"] == "unavailable" and fe["reason"]["code"] == "file_too_large" and fe["text_docx"] is True
    assert "50 Mo au plus" in fe["reason"]["fr"]
    with pytest.raises(PipelineError) as info:
        env.pipe.export(doc_id, "file")
    assert info.value.code == "file_unavailable" and "trop volumineux" in info.value.fr
    assert env.pipe.export(doc_id, "md")[0] and not env.library.has_blob(doc_id, "protected_file")


def test_ods_template_through_the_pipeline(env: Env) -> None:
    from samefmt_sheet_docs import build_ods

    doc_id = env.built(build_ods(template=True), "modele.ots")
    detail = env.pipe.detail(doc_id)
    assert detail["tabular"] is True
    fe = detail["file_export"]
    assert fe["state"] == "ready" and fe["ext"] == "ods", fe
    data, name, mime = env.pipe.export(doc_id, "file")
    assert name.endswith("version protégée.ods") and mime == samefmt.MIME["ods"]
    raw = _text(data)
    assert "spreadsheet-template" not in raw  # un classeur, plus un modèle / a workbook, no longer a template
    for marker in ("06 98 76 54 32", "Loupiac", "Metacreateur", "Imprimante Rocamadour", "Entetecahors"):
        if marker not in detail["protected_markdown"]:
            assert marker not in raw, marker


def test_dot_holding_rtf_through_the_pipeline(env: Env) -> None:
    rtf = (b"{\\rtf1\\ansi{\\fonttbl\\f0\\fswiss Helvetica;}\\f0\\pard Rapport de Mme Camille Fictive, joignable au "
           b"06 98 76 54 32.\\par}")
    doc_id = env.built(rtf, "modele.dot")
    detail = env.pipe.detail(doc_id)
    assert detail["kind"] == "rtf" and "Camille" not in detail["protected_markdown"]
    fe = detail["file_export"]
    assert fe["state"] == "none" and fe["text_docx"] is True and fe["text_pdf"] is True
    for fmt in ("docx", "pdf", "md"):
        data, _name, _mime = env.pipe.export(doc_id, fmt)
        text = _text(data) if fmt == "docx" else data.decode("latin-1")
        assert "Camille" not in text
    assert any("RTF" in w for w in detail["warnings"])  # extension trompeuse / misleading extension


def test_outlook_message_through_the_pipeline(env: Env) -> None:
    msg = make_msg("Dossier de Mme Camille Fictive", "Bonjour, Mme Camille Fictive est joignable au 06 98 76 54 32 "
                   "ou à camille.fictive@exemple.fr. Cordialement.")
    assert ENGINE.convert(msg, "c.msg").kind == "msg"
    doc_id = env.built(msg, "courriel.msg")
    detail = env.pipe.detail(doc_id)
    assert detail["status"] == "ready" and detail["kind"] == "msg"
    protected = detail["protected_markdown"]
    assert "[PERSONNE_" in protected and not any(s in protected for s in SECRETS)
    fe = detail["file_export"]
    assert fe["state"] == "none" and fe["text_docx"] is True
    assert env.pipe.export(doc_id, "docx")[0].startswith(b"PK")


def test_csv_file_export_says_its_own_charset(env: Env) -> None:
    csv = "Nom;Commentaire\r\nFictive;Rendez-vous à l’accueil\r\n".encode("cp1252")
    doc_id = env.built(csv, "liste.csv")
    assert env.pipe.detail(doc_id)["file_export"]["state"] == "ready"
    data, name, mime = env.pipe.export(doc_id, "file")
    assert name.endswith(".csv") and mime == "text/csv; charset=windows-1252"
    assert b"Fictive" not in data and data.decode("cp1252").startswith("Nom;")
    utf = env.built("Nom\tVille\nFictive\tGrasse\n".encode("utf-16"), "liste.tsv")
    assert env.pipe.export(utf, "file")[2] == "text/tab-separated-values; charset=utf-16"
