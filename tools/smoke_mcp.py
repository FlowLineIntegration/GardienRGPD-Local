"""Test de fumée des exécutables construits / smoke test of the built executables.

Sous-commandes / sub-commands:
  mcp COMMANDE…     lance le serveur MCP (ex. `dist\\GardienRGPD\\GardienRGPD-mcp.exe`, ou
                    `.venv\\Scripts\\python.exe -m gardien mcp`) et lui parle comme Claude, en JSON-RPC sur stdio :
                    initialize, tools/list (les 7 outils de la SPEC § 8), tools/call anonymize_text sur un exemple
                    fictif, tools/call guardian_status, puis fermeture de l'entrée standard : le serveur doit s'arrêter.
                    starts the MCP server and talks to it like Claude: initialize, tools/list (the 7 SPEC § 8 tools),
                    anonymize_text on a fictitious example, guardian_status, then closes stdin: the server must exit.
  selftest EXE      lance `EXE selftest` ; une sous-commande absente est tolérée et signalée.
                    runs `EXE selftest`; a missing sub-command is tolerated and reported.
  llama DOSSIER     lance `llama-server.exe --version` depuis le dossier construit (vérifie que ses DLL sont là), puis
                    `--help`, qui doit proposer `--offline` (l'application en dépend).
                    runs `llama-server.exe --version` from the built folder (checks its DLLs are there), then `--help`,
                    which must offer `--offline` (the app relies on it).

Chaque lancement utilise un GARDIEN_HOME temporaire, effacé ensuite : rien ne touche vos vraies données.
Every run uses a temporary GARDIEN_HOME, removed afterwards: nothing touches your real data.
Code de sortie 0 = réussi, 1 = échec. Exit code 0 = passed, 1 = failed.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

EXPECTED_TOOLS = ("anonymize_file", "get_anonymized", "anonymize_text", "assess_gdpr_risk", "mask_sensitive",
                  "list_documents", "guardian_status")
READ_ONLY_TOOLS = ("get_anonymized", "list_documents", "guardian_status", "anonymize_text")
PROTOCOL_VERSION = "2025-06-18"  # vérifié contre l'exécutable figé (rapport desktop-stack) / verified frozen
# Exemple fictif de l'amont (README de GDPRGuardian) / fictitious example from upstream.
SAMPLE_TEXT = "Contactez Jean Dupont au 06 12 34 56 78."
SAMPLE_VALUES = ("Jean Dupont", "06 12 34 56 78")
SAMPLE_TAGS = ("[PERSONNE_1]", "[TEL_1]")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
NNBSP = chr(0x202F)  # espace fine insécable des messages / narrow no-break space of the messages


class SmokeError(RuntimeError):
    pass


def _resolve(command: list[str]) -> list[str]:
    """Chemin absolu du programme s'il existe (CreateProcess refuse « dossier/prog.exe » en relatif avec des « / »).
    Absolute program path when it exists (CreateProcess rejects relative paths written with forward slashes)."""
    first = Path(command[0])
    if first.exists():
        return [str(first.resolve()), *command[1:]]
    return list(command)


def _env(home: str) -> dict[str, str]:
    env = dict(os.environ)
    env["GARDIEN_HOME"] = home
    env["PYTHONUTF8"] = "1"
    return env


class StdioClient:
    """Client JSON-RPC minimal, une ligne JSON par message / minimal JSON-RPC client, one JSON line per message."""

    def __init__(self, command: list[str], env: dict[str, str]) -> None:
        try:
            self.proc = subprocess.Popen(_resolve(command), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.PIPE, env=env, creationflags=NO_WINDOW)
        except OSError as exc:
            raise SmokeError(f"lancement impossible / cannot start {command[0]!r}: {exc}") from exc
        self.lines: queue.Queue[bytes | None] = queue.Queue()
        self.stderr_tail: list[str] = []
        threading.Thread(target=self._pump_stdout, daemon=True).start()
        threading.Thread(target=self._pump_stderr, daemon=True).start()
        self._next_id = 0

    def _pump_stdout(self) -> None:
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            self.lines.put(line)
        self.lines.put(None)

    def _pump_stderr(self) -> None:
        assert self.proc.stderr is not None
        for line in self.proc.stderr:
            self.stderr_tail = [*self.stderr_tail[-19:], line.decode("utf-8", "replace").rstrip()]

    def send(self, message: dict) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write(json.dumps(message, ensure_ascii=False).encode("utf-8") + b"\n")
        self.proc.stdin.flush()

    def request(self, method: str, params: dict | None = None, *, timeout: float = 60) -> dict:
        self._next_id += 1
        rid = self._next_id
        self.send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}})
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise SmokeError(f"{method}{NNBSP}: pas de réponse en {timeout:.0f} s / no answer in {timeout:.0f} s")
            try:
                line = self.lines.get(timeout=remaining)
            except queue.Empty:
                continue
            if line is None:
                raise SmokeError(f"{method}{NNBSP}: le serveur s’est arrêté / the server exited "
                                 f"(code {self.proc.poll()})")
            try:
                msg = json.loads(line)
            except json.JSONDecodeError as exc:
                raise SmokeError(f"sortie non JSON sur stdout / non-JSON output on stdout: {line[:120]!r}") from exc
            if isinstance(msg, dict) and msg.get("id") == rid:
                if "error" in msg:
                    raise SmokeError(f"{method}{NNBSP}: erreur / error {msg['error']}")
                return msg.get("result") or {}
            # Notification ou journal du serveur : ignoré / server notification or log: ignored.

    def notify(self, method: str) -> None:
        self.send({"jsonrpc": "2.0", "method": method})

    def close_and_wait(self, timeout: float) -> int | None:
        assert self.proc.stdin is not None
        with contextlib.suppress(OSError):
            self.proc.stdin.close()
        try:
            return self.proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(timeout=10)
            return None


def _tool_text(result: dict) -> str:
    """Tout le contenu d'un résultat d'outil, en texte / whole tool result as text."""
    return json.dumps(result, ensure_ascii=False)


def smoke_mcp(command: list[str]) -> int:
    ok = True
    warnings: list[str] = []
    with tempfile.TemporaryDirectory(prefix="gardien-smoke-", ignore_cleanup_errors=True) as home:
        t0 = time.monotonic()
        try:
            client = StdioClient(command, _env(home))
        except SmokeError as exc:
            print(f"ÉCHEC / FAILED{NNBSP}: {exc}")
            print(f"SMOKE MCP{NNBSP}: ÉCHEC / FAILED")
            return 1
        try:
            init = client.request("initialize", {"protocolVersion": PROTOCOL_VERSION, "capabilities": {},
                                                 "clientInfo": {"name": "gardien-smoke", "version": "1"}}, timeout=90)
            info = init.get("serverInfo", {})
            print(f"initialize{NNBSP}: {info.get('name')} {info.get('version')}, protocole / protocol "
                  f"{init.get('protocolVersion')} ({time.monotonic() - t0:.1f} s)")
            if info.get("name") != "gardien-rgpd-local":
                warnings.append(f"nom du serveur / server name {info.get('name')!r} != 'gardien-rgpd-local'")
            client.notify("notifications/initialized")

            tools = {t["name"]: t for t in client.request("tools/list").get("tools", [])}
            missing = [n for n in EXPECTED_TOOLS if n not in tools]
            print(f"tools/list{NNBSP}: {len(tools)} outils / tools{NNBSP}: {', '.join(sorted(tools))}")
            if missing:
                ok = False
                print(f"ÉCHEC / FAILED{NNBSP}: outils absents / missing tools{NNBSP}: {', '.join(missing)}")
            for name, tool in tools.items():
                ann = tool.get("annotations") or {}
                if ann.get("openWorldHint") is not False:
                    warnings.append(f"{name}{NNBSP}: openWorldHint devrait valoir false / should be false")
                if name in READ_ONLY_TOOLS and ann.get("readOnlyHint") is not True:
                    warnings.append(f"{name}{NNBSP}: readOnlyHint devrait valoir true / should be true")

            if "anonymize_text" in tools:
                result = client.request("tools/call", {"name": "anonymize_text", "arguments": {"text": SAMPLE_TEXT}})
                text = _tool_text(result)
                leaked = [v for v in SAMPLE_VALUES if v in text]
                found = [t for t in SAMPLE_TAGS if t in text]
                if result.get("isError") or leaked or len(found) != len(SAMPLE_TAGS):
                    ok = False
                    print(f"ÉCHEC / FAILED{NNBSP}: anonymize_text (isError={result.get('isError')}, balises / tags "
                          f"{found}, valeurs restées / values left {len(leaked)})")
                else:
                    print(f"anonymize_text{NNBSP}: {', '.join(found)}{NNBSP}; aucune valeur d’origine dans la "
                          "réponse / no original value in the answer")

            if "guardian_status" in tools:
                result = client.request("tools/call", {"name": "guardian_status", "arguments": {}})
                if result.get("isError"):
                    ok = False
                    print(f"ÉCHEC / FAILED{NNBSP}: guardian_status isError")
                else:
                    keys = sorted((result.get("structuredContent") or {}).keys())
                    print(f"guardian_status{NNBSP}: OK (clés / keys{NNBSP}: {', '.join(keys) or 'texte / text'})")
        except SmokeError as exc:
            ok = False
            print(f"ÉCHEC / FAILED{NNBSP}: {exc}")
        finally:
            code = client.close_and_wait(timeout=15)
        if code is None:
            ok = False
            print(f"ÉCHEC / FAILED{NNBSP}: le serveur ne s’arrête pas quand l’entrée standard se ferme / "
                  "the server does not exit when stdin closes")
        else:
            print(f"fin de l’entrée standard -> arrêt, code {code} / stdin closed -> exit, code {code}")
        if not ok and client.stderr_tail:
            print("--- fin de stderr / stderr tail ---")
            print("\n".join(client.stderr_tail))
    for w in warnings:
        print(f"AVERTISSEMENT / WARNING{NNBSP}: {w}")
    print(f"SMOKE MCP{NNBSP}:", "OK" if ok else "ÉCHEC / FAILED")
    return 0 if ok else 1


def smoke_selftest(exe: str, timeout: float) -> int:
    with tempfile.TemporaryDirectory(prefix="gardien-smoke-", ignore_cleanup_errors=True) as home:
        t0 = time.monotonic()
        try:
            proc = subprocess.run([exe, "selftest"], capture_output=True, env=_env(home), timeout=timeout,
                                  creationflags=NO_WINDOW, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            print(f"SELFTEST{NNBSP}: ÉCHEC / FAILED (plus de {timeout:.0f} s / more than {timeout:.0f} s)")
            return 1
    out = (proc.stdout + proc.stderr).decode("utf-8", "replace")
    tail = "\n".join(out.strip().splitlines()[-25:])
    if proc.returncode == 0:
        print(tail)
        print(f"SELFTEST{NNBSP}: OK ({time.monotonic() - t0:.1f} s)")
        return 0
    if proc.returncode == 2 and ("invalid choice" in out or "usage:" in out):
        print(f"SELFTEST{NNBSP}: sous-commande absente, toléré / sub-command missing, tolerated")
        return 0
    print(tail)
    print(f"SELFTEST{NNBSP}: ÉCHEC / FAILED (code {proc.returncode})")
    return 1


def smoke_llama(dist: str) -> int:
    exe = Path(dist) / "_internal" / "runtime" / "llama" / "llama-server.exe"
    if not exe.is_file():
        print(f"LLAMA{NNBSP}: ÉCHEC / FAILED, introuvable / not found: {exe}")
        return 1
    try:
        proc = subprocess.run([str(exe), "--version"], capture_output=True, timeout=60, creationflags=NO_WINDOW,
                              stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        print(f"LLAMA{NNBSP}: ÉCHEC / FAILED (délai / timeout)")
        return 1
    out = (proc.stdout + proc.stderr).decode("utf-8", "replace").strip()
    line = next((x for x in out.splitlines() if "version" in x.lower()), out[:120])
    if proc.returncode != 0 or "version" not in out.lower():
        print(out[-2000:])
        print(f"LLAMA{NNBSP}: ÉCHEC / FAILED (code {proc.returncode}{NNBSP}; DLL manquante{NNBSP}? / missing DLL?)")
        return 1
    # L'application lance le moteur avec --offline (aucun téléchargement) : l'option doit exister dans ce binaire.
    # The app starts the engine with --offline (no download): this binary must offer it.
    try:
        helped = subprocess.run([str(exe), "--help"], capture_output=True, timeout=60, creationflags=NO_WINDOW,
                                stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        print(f"LLAMA{NNBSP}: ÉCHEC / FAILED (--help, délai / timeout)")
        return 1
    if "--offline" not in (helped.stdout + helped.stderr).decode("utf-8", "replace"):
        print(f"LLAMA{NNBSP}: ÉCHEC / FAILED (--offline absent de --help / missing from --help)")
        return 1
    print(f"LLAMA{NNBSP}: OK ({line.strip()}{NNBSP}; --offline disponible / available)")
    return 0


def main(argv: list[str] | None = None) -> int:
    src = str(Path(__file__).resolve().parents[1] / "src")
    if src not in sys.path:
        sys.path.insert(0, src)
    from gardien import console

    console.safe_streams()  # console non UTF-8 : jamais d'exception, espaces lisibles (C21) / never crash (C21)
    parser = argparse.ArgumentParser(prog="smoke_mcp", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("mcp")
    p.add_argument("cmd", nargs=argparse.REMAINDER)
    p = sub.add_parser("selftest")
    p.add_argument("exe")
    p.add_argument("--timeout", type=float, default=300)
    p = sub.add_parser("llama")
    p.add_argument("dist")
    args = parser.parse_args(argv)
    if args.command == "mcp":
        if not args.cmd:
            parser.error("commande du serveur attendue / server command expected")
        return smoke_mcp(args.cmd)
    if args.command == "selftest":
        return smoke_selftest(args.exe, args.timeout)
    return smoke_llama(args.dist)


if __name__ == "__main__":
    sys.exit(main())
