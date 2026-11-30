"""Ligne de commande : selftest, analyze, journal sans contenu / command line: selftest, analyze, content-free log.

Données fictives ; GARDIEN_HOME temporaire / fictitious data; temporary GARDIEN_HOME.
"""

from __future__ import annotations

import importlib.util
import json
import logging
import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest

from _core_support import LETTER, SECRET_WORDS, use_tmp_home
from gardien import APP_NAME, cli, config, winutil

ROOT = Path(__file__).resolve().parents[1]
FOREIGN_SID = "S-1-5-21-1-2-3-1001"  # compte fictif / fictitious account


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    return use_tmp_home(tmp_path, monkeypatch)


@pytest.fixture(autouse=True)
def _restore_logging():
    """`cli.main` installe le journal du processus : retiré après chaque test / removed after each test."""
    root = logging.getLogger()
    before, level = list(root.handlers), root.level
    cli._logging_done = False
    yield
    for h in list(root.handlers):
        if h not in before:
            root.removeHandler(h)
    root.setLevel(level)
    cli._logging_done = False


def test_parser_defaults_and_subcommands() -> None:
    parser = cli.build_parser()
    assert parser.parse_args([]).command is None  # → gui
    args = parser.parse_args(["serve", "--dev"])
    assert args.port == 8765 and args.dev is True
    args = parser.parse_args(["analyze", "x.pdf", "--json", "--no-llm"])
    assert args.file == "x.pdf" and args.json and args.no_llm
    assert parser.parse_args(["selftest", "--llm"]).llm is True
    with pytest.raises(SystemExit):
        parser.parse_args(["inconnue"])


def test_console_messages_use_french_typography(home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                               capsys: pytest.CaptureFixture[str]) -> None:
    """Revue (P10) : U+202F avant « : » dans les messages de la console (erreur interne, refus d'un fichier) /
    U+202F before ':' in console messages (internal error, refused file)."""
    nnbsp = chr(0x202F)

    def boom(_args: object) -> int:
        raise RuntimeError("détail fictif / fictitious detail")

    monkeypatch.setitem(cli.COMMANDS, "selftest", boom)
    assert cli.main(["selftest"]) == 1
    err = capsys.readouterr().err
    assert f"{APP_NAME}{nnbsp}: erreur interne / internal error (RuntimeError)\n" in err
    assert "détail fictif" not in err
    assert cli.main(["analyze", str(tmp_path / "absent.txt"), "--no-llm"]) == 1
    err = capsys.readouterr().err
    assert f"file_not_found{nnbsp}: " in err and " : " not in err
    monkeypatch.setenv("COLUMNS", "200")  # aide sur une ligne par option / one line per option
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["serve", "--help"])
    help_text = capsys.readouterr().out
    assert f"port local (0{nnbsp}: libre)" in help_text and "n’ouvre pas le navigateur" in help_text


def test_selftest_json_and_exit_code(home: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    # Travailleurs du bac à sable lancés par un test précédent avant la garde réseau : arrêtés, pour que selftest
    # éprouve des travailleurs nés après elle, comme dans l'application. Sandbox workers started by an earlier test
    # before the network guard are stopped, so selftest checks workers born after it, as in the app.
    from gdprguardian.convert import shutdown_sandbox

    shutdown_sandbox()
    out_file = tmp_path / "selftest.json"
    code = cli.main(["selftest", "--out", str(out_file)])
    report = json.loads(capsys.readouterr().out)
    assert report == json.loads(out_file.read_text(encoding="utf-8"))
    checks = {c["name"]: c for c in report["checks"]}
    assert {"engine", "sandbox", "netguard", "netguard_sandbox", "dpapi", "llama_binary", "model",
            "web_ui"} <= set(checks)
    for name in ("engine", "sandbox", "netguard", "netguard_sandbox", "samefmt_sandbox", "dpapi"):
        assert checks[name]["ok"], checks[name]
        assert checks[name]["required"] is True
    # Export dans le format du document par le vrai processus isolé (protect, finalize) / same-format export.
    samefmt_detail = checks["samefmt_sandbox"]["detail"]
    assert samefmt_detail.get("skipped") or (samefmt_detail["state"] == "ready" and samefmt_detail["values_left"] == 0
                                              and samefmt_detail["properties"] is False
                                              and samefmt_detail["final_same"] is True), samefmt_detail
    # Revue critique : l'exécutable figé prouve aussi le tableur (capture, famille, relecture), l'ODT et le PDF.
    # Critic review: the frozen build also proves the spreadsheet (capture, family, re-read), the ODT and the PDF.
    sheet, odf, pdf = samefmt_detail["sheet"], samefmt_detail["odf"], samefmt_detail["pdf"]
    assert sheet.get("skipped") or (sheet["captured"] and sheet["state"] == "ready" and sheet["layout"] is True
                                    and sheet["reread"] is True and sheet["values_left"] == 0), sheet
    assert odf.get("skipped") or (odf["state"] == "ready" and odf["ext"] == "odt" and odf["values_left"] == 0), odf
    assert pdf["font"] is True and pdf["values_left"] == 0 and pdf["size"] > 0, pdf
    assert checks["samefmt_sandbox"]["ms"] < 60_000  # reste rapide / stays fast
    assert checks["engine"]["detail"]["values_left"] == 0 and checks["netguard"]["detail"]["dns_blocked"]
    # La garde est aussi dans le processus de conversion, qui lit les documents (HON-5) : TCP, UDP, DNS refusés.
    # The guard is also in the conversion process, which reads the documents: TCP, UDP, DNS refused.
    for name in ("netguard", "netguard_sandbox"):
        detail = checks[name]["detail"]
        assert detail["installed"] and detail["connect_blocked"] and detail["udp_blocked"], detail
        assert detail["dns_blocked"] and detail["gethostbyname_blocked"] and detail["counted"] == 4, detail
        assert detail["coverage"]["children"] and detail["coverage"]["audit_hook"], detail
    assert checks["netguard"]["detail"]["asyncio_blocked"] is True
    assert checks["model"]["required"] is False  # sans --llm, le modèle est facultatif / optional without --llm
    assert code == (0 if report["ok"] else 1)
    assert report["ok"] == all(c["ok"] for c in report["checks"] if c["required"])
    assert "Jean Dupont" not in json.dumps(report, ensure_ascii=False)


def test_selftest_stops_its_services_when_stdout_is_unusable(home: Path, tmp_path: Path,
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    """Ronde finale : exécutable fenêtré lancé avec une redirection inutilisable. L'écriture échouait (OSError) avant
    l'arrêt des services : le processus et son bac à sable ne se terminaient jamais. Windowed exe with an unusable
    redirect: the failed write used to skip the services' shutdown, so the process never exited."""

    class BrokenStream:
        def write(self, _text: str) -> int:
            raise OSError(22, "Invalid argument")

        def flush(self) -> None:
            raise OSError(22, "Invalid argument")

    def fake_check(results: list, name: str, required: bool, _fn: object) -> None:
        results.append({"name": name, "ok": True, "required": required})

    stopped: list[bool] = []
    monkeypatch.setattr(cli, "_check", fake_check)
    monkeypatch.setattr(cli, "_shutdown_services", lambda: stopped.append(True))
    broken = BrokenStream()
    monkeypatch.setattr(sys, "stdout", broken)
    out_file = tmp_path / "selftest.json"
    args = cli.build_parser().parse_args(["selftest", "--out", str(out_file)])
    assert cli.cmd_selftest(args) == 0
    assert stopped == [True]
    assert json.loads(out_file.read_text(encoding="utf-8"))["ok"] is True
    # La sortie inutilisable est remplacée : le vidage final de l'interpréteur ne peut plus échouer.
    # The unusable stdout is replaced: the interpreter's final flush can no longer fail.
    assert sys.stdout is not broken and sys.stdout.name == os.devnull
    sys.stdout.close()


def test_selftest_keeps_its_exit_code_when_stdout_is_unusable(home: Path) -> None:
    """Revue des changements tardifs : sans remplacement de la sortie, le vidage final de l'interpréteur échouait
    encore et le processus rendait 120 au lieu de 0 ou 1. In a real process: without replacing stdout, the
    interpreter's final flush failed again and the process exited 120 instead of 0 or 1."""
    child = "\n".join([
        "import sys",
        "from gardien import cli",
        "cli._check = lambda results, name, required, fn: results.append("
        "{'name': name, 'ok': True, 'required': required})",
        "cli._shutdown_services = lambda: None",
        "class Broken:",
        "    def write(self, text):",
        "        raise OSError(22, 'Invalid argument')",
        "    def flush(self):",
        "        raise OSError(22, 'Invalid argument')",
        "sys.stdout = Broken()",
        "sys.exit(cli.cmd_selftest(cli.build_parser().parse_args(['selftest'])))",
    ])
    env = {**os.environ, "GARDIEN_HOME": str(home), "PYTHONUTF8": "1"}
    r = subprocess.run([sys.executable, "-c", child], cwd=str(ROOT), env=env, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, timeout=120,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert r.returncode == 0, r.stderr


def test_analyze_headless_prints_counts_only(home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    doc = tmp_path / "Courrier_Camille_Dubreuil.txt"
    doc.write_text(LETTER, encoding="utf-8")
    code = cli.main(["analyze", str(doc), "--json", "--no-llm"])
    captured = capsys.readouterr()
    assert code == 0, captured.err
    summary = json.loads(captured.out)
    assert summary["status"] == "ready" and summary["identifiers_masked"] >= 6
    assert {"PERSONNE", "NIR", "IBAN"} <= set(summary["identifiers"])
    assert summary["levels"].get("faible", 0) >= 1 and "SANTE" in summary["categories"]
    assert "[PERSONNE_1]" in summary["title"]
    assert captured.out.isascii()  # JSON sans perte sur toute console / lossless on any console (C21)
    decoded = json.dumps(summary, ensure_ascii=False)  # « diabète » écrit diabète : vérifier le texte décodé
    for word in (*SECRET_WORDS, "diabète"):
        assert word not in captured.out and word not in captured.err and word not in decoded
    # Rien n'est resté dans la bibliothèque de l'utilisateur / nothing left in the user's library.
    assert not (home / "library.sqlite").exists()
    code = cli.main(["analyze", str(doc), "--no-llm"])
    text = capsys.readouterr().out
    assert code == 0 and "Identifiants masqués" in text and "Camille" not in text
    assert cli.main(["analyze", str(tmp_path / "absent.txt"), "--no-llm"]) == 1


def test_log_file_has_no_content(home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    doc = tmp_path / "Dossier_Camille_Dubreuil.txt"
    doc.write_text(LETTER, encoding="utf-8")
    cli.main(["analyze", str(doc), "--no-llm", "--json"])
    logging.getLogger("tierce.bibliotheque").warning("valeur %s", "Camille Dubreuil")
    try:
        raise ValueError("Camille Dubreuil-Martin")
    except ValueError:
        logging.getLogger("gardien.test").exception("échec simulé / simulated failure")
    capsys.readouterr()
    log = (home / "logs" / "gardien.log").read_text(encoding="utf-8")
    assert "analyze" in log and "fin / end" in log
    assert "message de bibliothèque masqué" in log and "ValueError at" in log
    for word in (*SECRET_WORDS, "Dossier_Camille", "diabète"):
        assert word not in log


# --- Contrat C12 : dossier des données d'un autre compte / C12: data folder of another account --------------------

def _denied(portable: bool):
    def check() -> None:
        raise config.DataDirDenied(portable)

    return check


@pytest.fixture
def boxes(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str, int]]:
    shown: list[tuple[str, str, int]] = []

    def box(text: str, title: str, flags: int = 0) -> int:
        shown.append((text, title, flags))
        return winutil.IDOK

    monkeypatch.setattr(winutil, "message_box", box)
    return shown


@pytest.fixture
def commands(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Sous-commandes remplacées par des sentinelles : rien ne démarre vraiment (ni serveur ni évaluation) /
    sub-commands replaced by sentinels: nothing really starts (no server, no evaluation)."""
    ran: list[str] = []
    monkeypatch.setattr(cli, "COMMANDS", {name: (lambda _args, n=name: ran.append(n) or 0) for name in cli.COMMANDS})
    return ran


@pytest.mark.parametrize("argv", [["selftest"], ["analyze", "absent.txt", "--no-llm"], ["mcp"],
                                  ["serve", "--no-browser"], ["eval", "--limit", "1"]])
def test_denied_data_folder_stops_console_commands_with_code_2(home: Path, argv: list[str], boxes: list,
                                                               commands: list[str], monkeypatch: pytest.MonkeyPatch,
                                                               capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(config, "check_data_dir_access", _denied(False))
    assert cli.main(argv) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and "Traceback" not in captured.err and boxes == [] and commands == []
    assert captured.err == (f"Gardien RGPD Local (data_dir_denied)\n{config.DATA_DIR_DENIED['fr']}\n"
                            f"{config.DATA_DIR_DENIED['en']}\n")
    assert not cli._logging_done and not (home / "logs").exists()  # arrêté avant le journal / stopped before the log


def test_denied_data_folder_shows_a_message_box_for_the_window(home: Path, boxes: list, commands: list[str],
                                                               monkeypatch: pytest.MonkeyPatch,
                                                               capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(config, "check_data_dir_access", _denied(True))
    for argv in ([], ["gui"]):
        assert cli.main(argv) == 2
    text = f"{config.DATA_DIR_DENIED_PORTABLE['fr']}\n\n— {config.DATA_DIR_DENIED_PORTABLE['en']}"
    assert boxes == [(text, APP_NAME, winutil.MB_OK | winutil.MB_ICONERROR)] * 2 and commands == []
    captured = capsys.readouterr()
    assert captured.out == "" and captured.err == ""


def test_access_check_passes_on_a_usable_folder(home: Path, commands: list[str]) -> None:
    """Dossier utilisable : la commande s'exécute, comme avant / usable folder: the command runs as before."""
    assert cli.main(["selftest"]) == 0 and commands == ["selftest"]


def _load_entry(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"_test_{name}", ROOT / "packaging" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # aucun effet de bord à l'import / no import-time side effect
    return module


def test_frozen_entry_points_stop_cleanly(home: Path, boxes: list, commands: list[str],
                                          monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """GardienRGPD.exe : boîte de message ; GardienRGPD-mcp.exe : sortie d'erreur ; code 2 / message box; stderr."""
    monkeypatch.setattr(config, "check_data_dir_access", _denied(True))
    monkeypatch.setattr(sys, "argv", ["GardienRGPD.exe"])
    assert _load_entry("entry_gui").main() == 2
    assert len(boxes) == 1 and config.DATA_DIR_DENIED_PORTABLE["en"] in boxes[0][0]
    monkeypatch.setattr(sys, "argv", ["GardienRGPD-mcp.exe"])
    assert _load_entry("entry_mcp").main() == 2
    captured = capsys.readouterr()
    assert config.DATA_DIR_DENIED_PORTABLE["fr"] in captured.err and captured.out == "" and len(boxes) == 1
    assert "Traceback" not in captured.err and commands == []


@pytest.fixture
def foreign_home(tmp_path: Path) -> Iterator[Path]:
    """Dossier des données protégé au nom d'un AUTRE compte ; droits remis à zéro à la fin / protected for ANOTHER
    account; rights reset at the end (we stay its owner)."""
    home = tmp_path / "donnees"
    assert config._create_dir_with_sddl(home, config.private_sddl(FOREIGN_SID))
    try:
        yield home
    finally:
        subprocess.run(["icacls", str(home), "/reset"], capture_output=True, check=False)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows seulement / Windows only")
@pytest.mark.parametrize("command", ["selftest", "mcp"])
def test_real_foreign_data_folder_exits_2_without_traceback(foreign_home: Path, command: str) -> None:
    """Le cas du vérificateur, dans un vrai processus : avant, le serveur MCP démarrait et selftest rendait 0 sur un
    dossier inutilisable / the verifier's case in a real process: before, both ran on an unusable folder."""
    env = {**os.environ, "GARDIEN_HOME": str(foreign_home), "PYTHONUTF8": "1"}
    r = subprocess.run([sys.executable, "-m", "gardien", command], cwd=str(ROOT), env=env, capture_output=True,
                       text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, timeout=120,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert r.returncode == 2, r.stderr
    assert r.stdout == "" and "Traceback" not in r.stderr
    assert config.DATA_DIR_DENIED["fr"] in r.stderr and config.DATA_DIR_DENIED["en"] in r.stderr


def test_shared_log_handler_rotates(tmp_path: Path) -> None:
    path = tmp_path / "gardien.log"
    handler = cli._SharedFileHandler(path, max_bytes=200, backups=2)
    handler.setFormatter(logging.Formatter("%(message)s"))
    for i in range(40):
        handler.emit(logging.makeLogRecord({"msg": f"ligne {i:03d} " + "x" * 20, "levelno": 20}))
    assert path.exists() and path.with_name("gardien.log.1").exists() and path.with_name("gardien.log.2").exists()
    assert not path.with_name("gardien.log.3").exists()
    assert path.stat().st_size < 400
