"""Faux llama-server pour les tests (sans modèle) / fake llama-server for tests (no model).

Implémente /health (503 pendant le « chargement »), /props, /completion, /apply-template et /tokenize avec la clé
`--api-key`. Utilisable dans le processus (`FakeLlama`) ou comme exécutable lancé par `LlamaRuntime` (`main`).
Implements the endpoints the app uses, with the `--api-key`. Usable in-process (`FakeLlama`) or as the executable
started by `LlamaRuntime` (`main`).

Réponses de /completion : la première règle dont la clé apparaît dans le passage gagne ; sinon `{"signalements":[]}`.
Une règle vaut soit un contenu (str), soit une liste d'actions jouées dans l'ordre : "truncate", "invalid", "500",
"401", "ctx", "slow", ou un contenu. Completion rules: first key found in the passage wins.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REFERENCE = Path(__file__).resolve().parents[1] / "src" / "gardien" / "llm" / "olala_prompt_disabled.reference.txt"
CONTROL = {"<|endoftext|>": 151643, "<|im_start|>": 151644, "<|im_end|>": 151645, "<|channel_start|>": 151646,
           "<|channel_end|>": 151647, "<|content|>": 151654}
_CONTROL_RE = re.compile("|".join(re.escape(t) for t in CONTROL))
_USER_RE = re.compile(r"<\|im_start\|>user<\|channel_start\|>text<\|content\|>(.*?)<\|channel_end\|><\|im_end\|>"
                      r"<\|im_start\|>assistant", re.S)


def tokenize(text: str, parse_special: bool) -> list[int]:
    out: list[int] = []
    pos = 0
    if parse_special:
        for m in _CONTROL_RE.finditer(text):
            out.extend(b + 1000 for b in text[pos:m.start()].encode("utf-8"))
            out.append(CONTROL[m.group(0)])
            pos = m.end()
    out.extend(b + 1000 for b in text[pos:].encode("utf-8"))
    return out


def render_template(messages: list[dict]) -> str:
    """Rendu du gabarit pour [système, (utilisateur, assistant)*, utilisateur] à partir de la référence jinja2.

    Template rendering for [system, (user, assistant)*, user], built from the jinja2 reference file; an assistant
    turn follows chat_template.jinja line 42 (empty reasoning).
    """
    ref = REFERENCE.read_text(encoding="utf-8").replace("DEV_INSTRUCTIONS", (messages[0].get("content") or "").strip())
    head, tail = ref.split("<|im_start|>user", 1)
    out = [head]
    for m in messages[1:]:
        content = m.get("content") or ""
        if m.get("role") == "user":
            out.append(f"<|im_start|>user<|channel_start|>text<|content|>{content}<|channel_end|><|im_end|>")
        else:
            out.append("<|im_start|>assistant<|channel_start|>analysis<|content|><|channel_end|>"
                       f"<|channel_start|>final<|content|>{content}<|channel_end|><|im_end|>")
    out.append(tail.split("<|im_end|>", 1)[1])  # ouverture de la génération / generation prompt
    return "".join(out)


class FakeLlama:
    """Serveur factice / fake server."""

    def __init__(self, *, api_key: str = "test-key", port: int = 0, model_path: str = "fake.gguf",
                 load_s: float = 0.0, rules: dict | None = None, template_bug: bool = False,
                 log_path: Path | None = None, parallel: int = 2) -> None:
        self.api_key, self.model_path, self.load_s = api_key, model_path, load_s
        self.rules: dict = dict(rules or {})
        self.template_bug = template_bug
        self.log_path = log_path
        self.parallel = parallel
        self.requests: list[dict] = []
        self.counters: dict[str, int] = {}
        self.lock = threading.Lock()
        self.started = time.monotonic()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", port), self._handler())
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self) -> FakeLlama:
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        return self

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()

    def __enter__(self) -> FakeLlama:
        return self.start()

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _record(self, entry: dict) -> None:
        with self.lock:
            self.requests.append(entry)
        if self.log_path is not None:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def _completion(self, body: dict) -> tuple[int, dict]:
        turns = _USER_RE.findall(body.get("prompt", ""))
        user = turns[-1] if turns else ""  # le dernier tour, après les exemples / the last turn, after examples
        for key, rule in self.rules.items():
            if key not in user:
                continue
            with self.lock:
                n = self.counters.get(key, 0)
                self.counters[key] = n + 1
            action = rule[min(n, len(rule) - 1)] if isinstance(rule, list) else rule
            if action == "truncate":
                return 200, {"content": '{"signalements":[{"categorie":"SANTE","extrait":"incompl',
                             "stop_type": "limit", "truncated": False, "tokens_predicted": body.get("n_predict")}
            if action == "invalid":
                return 200, {"content": "ceci n'est pas du JSON", "stop_type": "eos", "truncated": False}
            if action == "500":
                return 500, {"error": {"code": 500, "message": "boom", "type": "server_error"}}
            if action == "401":
                return 401, {"error": {"code": 401, "message": "Invalid API Key", "type": "authentication_error"}}
            if action == "ctx":
                return 400, {"error": {"code": 400, "type": "exceed_context_size_error",
                                       "message": "request (99999 tokens) exceeds the available context size"}}
            if action == "slow":
                time.sleep(3)
                action = '{"signalements":[]}'
            return 200, {"content": action, "stop_type": "eos", "truncated": False, "tokens_evaluated": 1300,
                         "tokens_cached": 1290, "tokens_predicted": 20,
                         "timings": {"cache_n": 1200, "prompt_n": 100, "prompt_ms": 50.0, "predicted_n": 20,
                                     "predicted_ms": 100.0}}
        return 200, {"content": '{"signalements":[]}', "stop_type": "eos", "truncated": False,
                     "tokens_evaluated": 1300, "tokens_cached": 1290, "tokens_predicted": 8,
                     "timings": {"cache_n": 1200, "prompt_n": 100, "prompt_ms": 50.0, "predicted_n": 8,
                                 "predicted_ms": 40.0}}

    def _handler(self) -> type[BaseHTTPRequestHandler]:
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: object) -> None:  # silencieux / quiet
                pass

            def _send(self, status: int, data: dict) -> None:
                raw = json.dumps(data).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _authorized(self) -> bool:
                if self.headers.get("Authorization") == f"Bearer {fake.api_key}":
                    return True
                self._send(401, {"error": {"code": 401, "message": "Invalid API Key",
                                           "type": "authentication_error"}})
                return False

            def _loading(self) -> bool:
                if time.monotonic() - fake.started < fake.load_s:
                    self._send(503, {"error": {"code": 503, "message": "Loading model", "type": "unavailable_error"}})
                    return True
                return False

            def do_GET(self) -> None:  # nom imposé par http.server / name required by http.server
                if self.path == "/health":
                    if not self._loading():
                        self._send(200, {"status": "ok"})
                    return
                if self._loading() or not self._authorized():
                    return
                if self.path == "/props":
                    self._send(200, {"model_path": fake.model_path, "total_slots": fake.parallel, "n_ctx": 8192})
                    return
                self._send(404, {"error": {"code": 404, "message": "not found", "type": "not_found_error"}})

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length) or b"{}")
                if self._loading() or not self._authorized():
                    return
                fake._record({"path": self.path, "body": body, "auth": self.headers.get("Authorization")})
                if self.path == "/completion":
                    self._send(*fake._completion(body))
                elif self.path == "/apply-template":
                    prompt = render_template(body.get("messages", []))
                    if fake.template_bug:
                        prompt = prompt.replace("Reasoning effort: disabled", "Reasoning effort: none")
                    self._send(200, {"prompt": prompt})
                elif self.path == "/tokenize":
                    self._send(200, {"tokens": tokenize(body.get("content", ""), body.get("parse_special", True))})
                else:
                    self._send(404, {"error": {"code": 404, "message": "not found", "type": "not_found_error"}})

        return Handler


def main(argv: list[str] | None = None) -> int:
    """Point d'entrée « exécutable » : accepte les options de llama-server / executable entry point."""
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("-m", dest="model", default="fake.gguf")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--api-key", default="")
    ap.add_argument("-np", type=int, default=1)
    ap.add_argument("--fake-log", default=None)
    ap.add_argument("--fake-load-s", type=float, default=0.3)
    ap.add_argument("--fake-exit", default=None, help="message d'erreur puis sortie / error message then exit")
    ap.add_argument("--fake-rules", default=None)
    args, _unknown = ap.parse_known_args(argv)  # les autres options de llama-server sont ignorées / ignored
    if args.fake_log:
        with open(args.fake_log, "a", encoding="utf-8") as f:
            f.write(json.dumps({"argv": sys.argv[1:] if argv is None else argv}) + "\n")
    print("build: fake (tests)", flush=True)
    if args.fake_exit:
        print(args.fake_exit, flush=True)
        return 1
    rules = json.loads(Path(args.fake_rules).read_text(encoding="utf-8")) if args.fake_rules else None
    fake = FakeLlama(api_key=args.api_key, port=args.port, model_path=args.model, load_s=args.fake_load_s,
                     rules=rules, parallel=args.np)
    print(f"srv  llama_server: listening on http://127.0.0.1:{fake.port}", flush=True)
    print("srv  llama_server: model loaded", flush=True)
    fake.httpd.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
