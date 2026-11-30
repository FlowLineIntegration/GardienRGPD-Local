"""Adaptateur du bac à sable de l'export dans le format du document / same-format sandbox adapter (contract §2.2).

Vrai bac à sable du moteur (processus isolé) avec des cibles de ce module : aller-retour Body + base64, refus codé,
délai dépassé → file_timeout, plantage → file_sandbox, moteur épinglé, et le vrai `worker` avec une famille factice.
Real engine sandbox (isolated process) with targets from this module: Body + base64 round trip, coded refusal,
timeout → file_timeout, crash → file_sandbox, pinned engine, and the real `worker` with a fake family.
"""

from __future__ import annotations

import base64
import os
import time

import pytest

from gardien.samefmt import sandbox
from gardien.samefmt import types as T
from gardien.samefmt.errors import SamefmtError

MODULE = __name__  # importé par son nom dans le processus isolé (sys.path transmis) / imported by name in the child

JOB = T.ProtectJob(T.Target("word", "docx", True), ".docx", "fr", "Jean Dupont", "[PERSONNE_1]",
                   [(0, 11, "[PERSONNE_1]")], ["Jean Dupont"], None)


# --- cibles exécutées dans le processus isolé / targets run in the isolated process ------------------------------

def _body(meta: dict, text: str) -> object:
    from gdprguardian.convert._sandbox import Body

    return Body(meta, text)


def fake_protect(data: bytes, job_json: str) -> object:
    job = T.load_protect_job(job_json)
    unit = T.Unit("word/document.xml", "p0", ((0, len(job.protected_md)),))
    return _body({"ok": True, "units": [T.unit_to_json(unit)], "removed": {"images": 1}, "meta": {"n": 1},
                  "checks": {"units": 1}}, base64.b64encode(bytes(reversed(data))).decode("ascii"))


def fake_refuse(data: bytes, job_json: str) -> object:
    return _body({"ok": False, "code": "file_residual"}, "")


def fake_unknown_code(data: bytes, job_json: str) -> object:
    return _body({"ok": False, "code": "Jean Dupont"}, "")


def fake_bad_base64(data: bytes, job_json: str) -> object:
    return _body({"ok": True, "units": [], "removed": {}, "meta": {}, "checks": {}}, "pas du base64 !")


def fake_sleep(data: bytes, job_json: str) -> object:
    time.sleep(60)
    return None


def fake_crash(data: bytes, job_json: str) -> object:
    os._exit(3)


def worker_with_fake_family(data: bytes, job_json: str) -> object:
    """Le vrai worker, avec la famille factice de test_samefmt_core / the real worker with the fake family."""
    import sys

    import test_samefmt_core as core
    from gardien.samefmt import worker

    saved = worker._MODULES["word"]
    sys.modules["gardien_fake_family"] = core._fake_module({})
    worker._MODULES["word"] = "gardien_fake_family"
    try:
        return worker.protect(data, job_json)
    finally:
        worker._MODULES["word"] = saved
        sys.modules.pop("gardien_fake_family", None)


# --- tests ----------------------------------------------------------------------------------------------------

def test_engine_is_pinned_for_the_private_apis() -> None:
    import gdprguardian
    from gdprguardian.convert import _archive, _sandbox

    from gardien import samefmt

    assert gdprguardian.__version__ == T.PINNED_ENGINE == "1.0.2"
    assert callable(_sandbox.run) and isinstance(_sandbox.Body, type) and isinstance(_archive.SafeArchive, type)
    assert samefmt.engine_supported()


def test_body_base64_round_trip_through_the_real_sandbox(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sandbox, "PROTECT_TARGET", f"{MODULE}:fake_protect")
    out = sandbox.run_protect(b"PK\x03\x04abc", JOB, timeout_s=60)
    assert out.data == b"cba\x04\x03KP"
    assert out.removed == {"images": 1} and out.checks == {"units": 1}
    assert out.map["units"] == [[0, "p0", [[0, len(JOB.protected_md)]], "t", 0]]
    assert out.map["md_len"] == len(JOB.protected_md) and out.map["meta"] == {"n": 1}
    assert "Jean" not in repr(out.map)


@pytest.mark.parametrize(("target", "code"), [("fake_refuse", "file_residual"),
                                              ("fake_unknown_code", "file_internal"),
                                              ("fake_bad_base64", "file_sandbox")])
def test_child_refusals_become_codes(monkeypatch: pytest.MonkeyPatch, target: str, code: str) -> None:
    monkeypatch.setattr(sandbox, "PROTECT_TARGET", f"{MODULE}:{target}")
    with pytest.raises(SamefmtError) as err:
        sandbox.run_protect(b"x", JOB, timeout_s=60)
    assert err.value.code == code
    assert "Jean" not in str(err.value)


def test_timeout_gives_file_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sandbox, "PROTECT_TARGET", f"{MODULE}:fake_sleep")
    with pytest.raises(SamefmtError) as err:
        sandbox.run_protect(b"x", JOB, timeout_s=3)
    assert err.value.code == "file_timeout"


def test_the_delay_follows_the_text_length() -> None:
    """Ronde finale : un classeur de 60 000 lignes (6,4 millions de caractères) a pris 114 s sur un portable ralenti ;
    un délai fixe de 120 s l'aurait refusé sur un ordinateur plus lent. A 60,000-row workbook took 114 s on a
    throttled laptop; a fixed 120 s would have refused it on a slower computer."""
    assert T.file_timeout_s(0) == T.file_timeout_s(-5) == T.FILE_TIMEOUT_S == 120.0
    assert T.file_timeout_s(20_000) == pytest.approx(120.6)  # un document ordinaire / an ordinary document
    assert T.file_timeout_s(6_400_000) == pytest.approx(312.0)
    assert T.file_timeout_s(10**9) == T.FILE_TIMEOUT_MAX_S == 600.0


def test_each_call_gets_the_delay_of_its_text(monkeypatch: pytest.MonkeyPatch) -> None:
    """Le délai vient du texte protégé ou final, jamais de la taille du fichier : un gros fichier presque vide n'allonge
    rien ; un délai donné par l'appelant reste prioritaire. The delay comes from the protected or final text, never
    from the file's size; a delay given by the caller still wins."""
    seen: list[tuple[str, float]] = []

    def fake_call(target: str, _data: object, _job: str, timeout_s: float) -> object:
        seen.append((target, timeout_s))
        raise SamefmtError("file_residual")

    monkeypatch.setattr(sandbox, "_call", fake_call)
    big = "x" * 4_000_000
    jobs = [T.ProtectJob(JOB.target, ".docx", "fr", "", big, [], [], None),
            T.ProtectJob(JOB.target, ".docx", "fr", "court", "court", [], [], None)]
    for job in jobs:
        with pytest.raises(SamefmtError):
            sandbox.run_protect(b"PK" + b"\0" * 5_000_000, job)
    with pytest.raises(SamefmtError):
        sandbox.run_finalize(b"x", T.FinalJob(JOB.target, [], {}, "a", big, [], []))
    with pytest.raises(SamefmtError):
        sandbox.run_protect(b"x", jobs[0], timeout_s=7)
    assert [round(t, 1) for _target, t in seen] == [240.0, 120.0, 240.0, 7]
    assert [target for target, _t in seen] == [sandbox.PROTECT_TARGET] * 2 + [sandbox.FINALIZE_TARGET,
                                                                               sandbox.PROTECT_TARGET]


def test_crash_gives_file_sandbox(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sandbox, "FINALIZE_TARGET", f"{MODULE}:fake_crash")
    job = T.FinalJob(JOB.target, [], {}, "a", "a", [], [])
    with pytest.raises(SamefmtError) as err:
        sandbox.run_finalize(b"x", job, timeout_s=60)
    assert err.value.code == "file_sandbox"


def test_the_export_module_loads_in_the_sandbox() -> None:
    assert sandbox.probe() is True


def test_real_worker_with_a_fake_family_in_the_sandbox(monkeypatch: pytest.MonkeyPatch) -> None:
    import test_samefmt_core as core

    monkeypatch.setattr(sandbox, "PROTECT_TARGET", f"{MODULE}:worker_with_fake_family")
    out = sandbox.run_protect(b"PK", core.JOB, timeout_s=60)
    assert [u[1] for u in out.map["units"]] == ["p0", "p1", "p2"]
    assert out.checks["units"] == 3 and out.removed == {"images": 2}
    assert b"[PERSONNE_1] a un diab" in out.data
