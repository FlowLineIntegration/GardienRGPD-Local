"""Contrat C21 : sortie de console redirigée (fichier, tube, cp1252) sans `\\u202f` au milieu des phrases.

Les espaces typographiques (U+202F, U+00A0, U+2007, U+2009) deviennent une espace ordinaire, tout autre caractère
impossible à écrire un échappement comme avant ; un flux UTF-8 (console interactive comprise) ne change pas.
C21: redirected console output (file, pipe, cp1252) never shows `\\u202f` mid-sentence. Typographic spaces become an
ordinary space, any other unencodable character a backslash escape as before; a UTF-8 stream is unchanged.
"""

from __future__ import annotations

import ast
import io
import os
import subprocess
import sys
from pathlib import Path

import pytest

from gardien import console

ROOT = Path(__file__).resolve().parents[1]
NNBSP, NBSP, FIGURE, THIN = chr(0x202F), chr(0x00A0), chr(0x2007), chr(0x2009)
EMOJI = chr(0x1F600)
ESCAPED_NNBSP = b"\\" + b"u202f"  # la suite littérale « \u202f » / the literal sequence


# --- Le gestionnaire / the handler ---------------------------------------------------------------------------------

def test_typographic_spaces_become_spaces_and_the_rest_is_escaped() -> None:
    name = console.register()
    assert name == console.HANDLER == "gardien_console"
    text = f"port local (0{NNBSP}: libre){NBSP}; 10{FIGURE}000{THIN}€ {EMOJI} ā"
    # cp1252 sait écrire U+00A0 (0xA0) : le gestionnaire ne sert qu'aux caractères qu'il ignore.
    # cp1252 can write U+00A0 (0xA0): the handler only runs for the characters it lacks.
    assert text.encode("cp1252", errors=name) == b"port local (0 : libre)\xa0; 10 000 \x80 \\U0001f600 \\u0101"
    assert text.encode("ascii", errors=name) == b"port local (0 : libre) ; 10 000 \\u20ac \\U0001f600 \\u0101"
    assert f"«{NNBSP}x{NNBSP}»".encode("cp1252", errors=name) == "« x »".encode("cp1252")
    assert text.encode("utf-8", errors=name) == text.encode("utf-8")  # UTF-8 : rien à remplacer / nothing to replace


def test_the_handler_leaves_decoding_errors_alone() -> None:
    with pytest.raises(UnicodeDecodeError):
        b"\xff".decode("utf-8", errors=console.register())


def _stream(encoding: str) -> tuple[io.BytesIO, io.TextIOWrapper]:
    raw = io.BytesIO()
    return raw, io.TextIOWrapper(raw, encoding=encoding, errors="strict", newline="\n")


def test_safe_streams_on_a_cp1252_pipe_and_on_utf8(monkeypatch: pytest.MonkeyPatch) -> None:
    raw_out, out = _stream("cp1252")
    raw_err, err = _stream("utf-8")
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", err)
    console.safe_streams()
    line = f"Document{NNBSP}: x {EMOJI}\n"
    out.write(line)
    err.write(line)
    out.flush()
    err.flush()
    assert raw_out.getvalue() == b"Document : x \\U0001f600\n" and ESCAPED_NNBSP not in raw_out.getvalue()
    assert raw_err.getvalue() == line.encode("utf-8")  # flux UTF-8 inchangé / UTF-8 stream unchanged
    assert out.encoding == "cp1252" and err.encoding == "utf-8"  # l'encodage reste le sien / encoding kept


def test_safe_streams_replaces_a_missing_stream(monkeypatch: pytest.MonkeyPatch) -> None:
    """Exécutable fenêtré : stdout et stderr valent None / windowed executable: no standard streams."""
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    console.safe_streams()
    assert sys.stdout is not None and sys.stderr is not None
    print(f"rien{NNBSP}: perdu {EMOJI}")  # ni exception ni sortie / neither an exception nor output
    sys.stdout.close()
    sys.stderr.close()


# --- Qui s'en sert / who uses it -----------------------------------------------------------------------------------

def _python_files() -> list[Path]:
    files = [p for p in sorted((ROOT / "src" / "gardien").rglob("*.py")) if "web" not in p.parts]
    return files + sorted((ROOT / "packaging").glob("*.py")) + sorted((ROOT / "tools").glob("*.py"))


def test_only_the_console_module_reconfigures_the_streams() -> None:
    """Un seul réglage d'erreurs d'écriture : `gardien.console` ; partout ailleurs, l'appel partagé / one place."""
    reconfigured, shared = [], []
    for path in _python_files():
        rel = path.relative_to(ROOT).as_posix()
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr == "reconfigure":
                    reconfigured.append(rel)
                elif node.func.attr == "safe_streams":
                    shared.append(rel)
    assert reconfigured == ["src/gardien/console.py"]
    assert {"src/gardien/cli.py", "src/gardien/evaluate.py", "tools/build_helpers.py", "tools/gen_third_party.py",
            "tools/smoke_mcp.py"} <= set(shared)


# --- Dans un vrai processus / in a real process ----------------------------------------------------------------------

def _run_piped(args: list[str], home: Path) -> subprocess.CompletedProcess[bytes]:
    """`python -m gardien …`, sortie dans un tube, sans mode UTF-8 ni PYTHONIOENCODING (cp1252 ici) / stdout to a
    pipe, no UTF-8 mode, no PYTHONIOENCODING (cp1252 here)."""
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    env.update({"PYTHONUTF8": "0", "GARDIEN_HOME": str(home), "COLUMNS": "200"})
    return subprocess.run([sys.executable, "-m", "gardien", *args], cwd=str(ROOT), env=env, capture_output=True,
                          stdin=subprocess.DEVNULL, timeout=180,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def _ansi_code_page() -> str:
    import ctypes

    return f"cp{ctypes.windll.kernel32.GetACP()}"


@pytest.mark.skipif(sys.platform != "win32", reason="console Windows / Windows console")
def test_piped_console_output_has_no_escaped_narrow_space(tmp_path: Path) -> None:
    """Le cas du critique (serve --help, analyze d'un fichier absent) : avant, « 0\\u202f: libre » et
    « file_not_found\\u202f: » / the critic's case: before, a literal backslash-u202f."""
    home = tmp_path / "home"
    helped = _run_piped(["serve", "--help"], home)
    missing = _run_piped(["analyze", str(tmp_path / "absent.txt"), "--no-llm"], home)
    assert helped.returncode == 0 and missing.returncode == 1, (helped.stderr, missing.stderr)
    for data in (helped.stdout, helped.stderr, missing.stdout, missing.stderr):
        assert ESCAPED_NNBSP not in data and b"\\xa0" not in data, data
        data.decode("cp1252")  # se lit en cp1252 / decodes as cp1252
    if _ansi_code_page() == "cp1252":  # le cas de ce poste / this machine's case
        help_text = helped.stdout.decode("cp1252")
        assert "port local (0 : libre)" in help_text and "n’ouvre pas le navigateur" in help_text
        assert missing.stderr.decode("cp1252").startswith("file_not_found : ")
