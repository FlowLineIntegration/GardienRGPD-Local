"""Construction : chemins du poste, étiquette, licences, moteur local hors ligne / build: machine paths, tag, licences,
offline local engine.

Les tests qui demandent `runtime/llama` (moteur compilé, absent de la CI des tests) sont sautés sans lui.
Tests needing `runtime/llama` (built engine, absent from the test CI) are skipped without it.
"""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
LLAMA = ROOT / "runtime" / "llama"
LLAMA_LICENCES = ("llama.cpp-LICENSE.txt", "cpp-httplib-LICENSE.txt", "nlohmann-json-LICENSE.txt",
                  "rotate-bits-LICENSE.txt", "sha256-LICENSE.txt", "xxhash-LICENSE.txt", "ggml-cpu-file-notices.txt",
                  "llvm-mingw-LICENSE.txt", "winpthreads-COPYING.txt", "mingw-w64-runtime-COPYING.txt")


def _load(path: Path) -> ModuleType:
    if str(path.parent) not in sys.path:
        sys.path.insert(0, str(path.parent))
    name = f"_infra_{path.stem}"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# --- Chemins du poste de construction / build-machine paths (REL-2) ------------------------------------------------

def test_scan_paths_finds_every_form_of_a_build_path(tmp_path: Path) -> None:
    bh = _load(TOOLS / "build_helpers.py")
    root = r"C:\Builds\Alice\RGPD"
    app = tmp_path / "GardienRGPD"
    (app / "_internal" / "pkg-1.0.dist-info").mkdir(parents=True)
    (app / "clean.dll").write_bytes(b"MZ\0rien de local / nothing local\0" + b"llama.cpp\\ggml\\src\\ggml.c")
    (app / "back.dll").write_bytes(b"MZ\0" + root.encode() + b"\\.build\\ggml.c\0")
    (app / "forward.dll").write_bytes(b"MZ\0c:/builds/alice/rgpd/.build/llama.cpp/ggml.c\0")  # casse différente
    (app / "wide.dll").write_bytes(b"MZ\0" + root.upper().encode("utf-16-le") + b"\0\0")
    (app / "_internal" / "pkg-1.0.dist-info" / "direct_url.json").write_text(
        json.dumps({"url": "file:///C:/Builds/Alice/RGPD/vendor/wheels/pkg.whl"}), encoding="utf-8")
    with zipfile.ZipFile(app / "_internal" / "base_library.zip", "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mod.pyc", b"\0\0" + root.replace("\\", "\\\\").encode() + b"\\mod.py")
    (app / "model.gguf").write_bytes(root.encode())  # poids de l'amont, non lus / upstream weights, not read
    hits = bh.scan_paths(app, [root])
    # Le ZIP compressé ne montre rien tel quel : c'est son membre déplié qui est trouvé.
    # The compressed ZIP shows nothing as is: its unpacked member is what gets found.
    assert sorted(hits) == sorted(["back.dll", "forward.dll", "wide.dll", "_internal/base_library.zip!mod.pyc",
                                   "_internal/pkg-1.0.dist-info/direct_url.json"]), hits
    assert bh.main(["scan-paths", str(app), root]) == 1
    clean = tmp_path / "propre"
    clean.mkdir()
    (clean / "a.dll").write_bytes(b"MZ\0llama.cpp\\ggml\\src\\ggml.c")
    assert bh.main(["scan-paths", str(clean), root, r"C:\Users\alice"]) == 0


def test_scan_paths_reads_inside_pyinstaller_archives() -> None:
    """Le bytecode de l'application vit dans l'archive PYZ de l'exécutable, compressée : le contrôle la déplie.
    The app's bytecode lives in the executable's compressed PYZ archive: the check unpacks it."""
    exe = ROOT / "dist" / "GardienRGPD" / "GardienRGPD-mcp.exe"
    if not exe.is_file():
        pytest.skip("exécutable non construit / executable not built")
    bh = _load(TOOLS / "build_helpers.py")
    members = [name for name, _ in bh._blobs(exe)]
    assert any(name.endswith(":gardien.netguard") for name in members), members[:20]


def test_spec_drops_build_host_metadata() -> None:
    """`direct_url.json` (chemin local de la roue) et `uv_cache.json` ne sont jamais livrés / never shipped."""
    tree = ast.parse((ROOT / "packaging" / "GardienRGPD.spec").read_text(encoding="utf-8"))
    keep = [n for n in tree.body if (isinstance(n, ast.FunctionDef) and n.name == "without_build_host_files")
            or (isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "BUILD_HOST_FILES" for t in n.targets))]
    namespace: dict = {"os": os}
    exec(compile(ast.Module(body=keep, type_ignores=[]), "spec", "exec"), namespace)
    toc = [("gdprguardian-1.0.2.dist-info/direct_url.json", "x", "DATA"),
           ("gdprguardian_core-1.0.2.dist-info\\uv_cache.json", "x", "DATA"),
           ("gdprguardian-1.0.2.dist-info/METADATA", "x", "DATA"), ("gardien/web/index.html", "x", "DATA")]
    kept = [e[0] for e in namespace["without_build_host_files"](toc)]
    assert kept == ["gdprguardian-1.0.2.dist-info/METADATA", "gardien/web/index.html"]
    text = (ROOT / "packaging" / "GardienRGPD.spec").read_text(encoding="utf-8")
    assert "a_gui.datas = without_build_host_files(a_gui.datas)" in text
    assert "a_mcp.datas = without_build_host_files(a_mcp.datas)" in text


def test_build_script_rejects_build_machine_paths() -> None:
    text = (TOOLS / "build.ps1").read_text(encoding="utf-8")
    assert "scan-paths $App @Needles" in text and "$env:USERPROFILE" in text
    # Le dépôt est toujours cherché ; le profil aussi, sauf sur un exécuteur hébergé par GitHub (compte partagé
    # runneradmin, déjà cité par des roues de l'amont) : un exécuteur auto-hébergé garde le contrôle du profil.
    # The repository is always searched; the profile too, except on a GitHub-hosted runner (shared runneradmin
    # account, already quoted by upstream wheels): a self-hosted runner keeps the profile check.
    assert "\n  $Needles = @($Root)\n" in text
    assert ("$GitHubHosted = $env:GITHUB_ACTIONS -eq 'true' -and $env:RUNNER_ENVIRONMENT -ne 'self-hosted'"
            in text)
    assert "if ($env:USERPROFILE -and -not $GitHubHosted) { $Needles += $env:USERPROFILE }" in text
    assert text.count("$Needles +=") == 1


# Roues de l'amont qui citent le compte partagé des exécuteurs de GitHub Actions : module installé -> nom du paquet.
# Upstream wheels quoting the shared GitHub Actions runner account: installed module -> package name.
RUNNER_PROFILE_WHEELS = {"ahocorasick_rs": "ahocorasick-rs", "cryptography": "cryptography",
                         "pydantic_core": "pydantic-core", "python_calamine": "python-calamine", "rpds": "rpds-py"}


def test_upstream_wheels_quoting_the_runner_profile_are_the_documented_ones() -> None:
    """THIRD_PARTY.md, le README et build.ps1 nomment les roues qui citent C:\\Users\\runneradmin : ce sont elles, et
    elles seules, parmi les modules compilés installés. Une mise à jour qui change la liste fait échouer ce test :
    mettre à jour ces trois textes. / The docs name the wheels quoting the runner profile: exactly those among the
    installed compiled modules; when an upgrade changes the list, update the three texts."""
    def flat(path: Path) -> str:
        return " ".join(path.read_text(encoding="utf-8").split())

    third = flat(ROOT / "THIRD_PARTY.md")
    fr = third[third.index("**Chemins venus de l'amont / paths from upstream.**"):]
    fr = fr[:fr.index("**EN.**")]
    en = third[third.index("**Paths from upstream**"):third.index("## 2.")]
    for text, phrase in ((fr, "et cinq roues qui citent `C:\\Users\\runneradmin`, le compte partagé des exécuteurs de "
                               "GitHub Actions, sans nom de personne"),
                         (en, "and five wheels quoting `C:\\Users\\runneradmin`, the shared account of GitHub Actions "
                              "runners, with no person's name")):
        assert phrase in text
        assert "`gdprguardian_core`" in text
        for package in RUNNER_PROFILE_WHEELS.values():
            assert f"`{package}`" in text, package
    readme = flat(ROOT / "README.md")
    assert "`gdprguardian_core`, et cinq roues qui citent `C:\\Users\\runneradmin`" in readme
    assert "mais sur ces exécuteurs elle ne cherche que le chemin du dépôt" in readme
    assert "`gdprguardian_core`, and five wheels quoting `C:\\Users\\runneradmin`" in readme
    assert "but on those runners it only searches for the repository path" in readme
    assert "une roue de l'amont, `gdprguardian_core`" not in readme and "La CI fait de même" not in readme
    assert "one upstream wheel, `gdprguardian_core`" not in readme and "CI does the same" not in readme
    build = (TOOLS / "build.ps1").read_text(encoding="utf-8")
    assert "(ahocorasick_rs, cryptography, pydantic_core, python_calamine, rpds)" in build
    if sys.platform != "win32":
        pytest.skip("roues Windows / Windows wheels")
    site = Path(sys.prefix) / "Lib" / "site-packages"
    if not (site / "gdprguardian_core").is_dir():
        pytest.skip("environnement sans les paquets du projet / environment without the project packages")
    quoting = {path.relative_to(site).parts[0] for path in site.rglob("*")
               if path.suffix.lower() in (".pyd", ".dll") and path.is_file()
               and re.search(rb"users[\\/]+runneradmin[\\/]", path.read_bytes().lower())}
    assert quoting == set(RUNNER_PROFILE_WHEELS), sorted(quoting)


def test_gitattributes_keeps_lf_text_and_the_corpus_bytes() -> None:
    """Fins de ligne fixées quel que soit core.autocrlf (des tests lisent des octets) ; le corpus de mesure, dont le
    sha256 est publié dans benchmarks/, est gardé octet pour octet, CRLF compris. / Line ends fixed whatever
    core.autocrlf says; the measured corpus, whose sha256 benchmarks/ publishes, is kept byte for byte."""
    rules = [line.split() for line in (ROOT / ".gitattributes").read_text(encoding="utf-8").splitlines()
             if line.strip() and not line.startswith("#")]
    assert rules.index(["*", "text=auto", "eol=lf"]) < rules.index(["eval/corpus_risque.jsonl", "-text"])
    for pattern in ("*.whl", "*.png", "*.jpg", "*.ico", "*.woff2", "*.gguf", "*.pyd", "*.dll", "*.exe", "*.zip"):
        assert [pattern, "binary"] in rules, pattern
    digest = hashlib.sha256((ROOT / "eval" / "corpus_risque.jsonl").read_bytes()).hexdigest()
    published = {json.loads(p.read_text(encoding="utf-8"))["corpus_sha256"]
                 for p in (ROOT / "benchmarks").glob("risk-*.json")}
    assert published == {digest}


# --- Étiquette de version / release tag (REL-9) --------------------------------------------------------------------

def test_check_tag_compares_tag_version_and_changelog() -> None:
    bh = _load(TOOLS / "build_helpers.py")
    changelog = "# Journal\n\n## 1.2.0\n\n- x\n\n## 1.1.0\n"
    assert bh.check_tag("v1.2.0", "1.2.0", changelog) == []
    assert len(bh.check_tag("v1.2.1", "1.2.0", changelog)) == 1  # étiquette sans changement de __version__
    assert len(bh.check_tag("v1.3.0", "1.3.0", changelog)) == 1  # section du CHANGELOG absente
    assert len(bh.check_tag("1.2.0", "1.2.0", changelog)) == 1   # sans le « v »


def test_current_version_has_its_changelog_section() -> None:
    bh = _load(TOOLS / "build_helpers.py")
    assert bh.main(["check-tag", f"refs/tags/v{bh.app_version()}"]) == 0


def test_release_workflow_checks_the_tag_before_building() -> None:
    text = (ROOT / ".github" / "workflows" / "build-windows.yml").read_text(encoding="utf-8")
    check = text.index("tools/build_helpers.py check-tag")
    assert text.rfind("if: startsWith(github.ref, 'refs/tags/v')", 0, check) > text.index("jobs:")
    assert check < text.index("./tools/build.ps1 -SkipUI")


def _workflow_job(text: str, job: str) -> str:
    """Texte d'un job d'un workflow, de « <job>: » au job suivant / one job's text, up to the next job."""
    start = re.search(rf"^  {re.escape(job)}:\n", text, re.M)
    assert start, job
    rest = text[start.end():]
    end = re.search(r"^  [A-Za-z0-9_-]+:\n", rest, re.M)
    return rest[:end.start()] if end else rest


def test_workflow_job_reader_stops_at_the_next_job() -> None:
    text = "jobs:\n  a:\n    steps:\n      - run: x\n  b:\n    steps:\n      - run: y\n"
    assert _workflow_job(text, "a") == "    steps:\n      - run: x\n"
    assert _workflow_job(text, "b") == "    steps:\n      - run: y\n"


def test_tests_workflow_runs_the_ui_tests_and_both_typography_checks() -> None:
    """D21 : la CI des tests lance, pour l'interface, le typage, les tests (`npm test`) et les deux contrôles de
    typographie ; check:typo:backend lit ../src/gardien, ../packaging et ../tools depuis frontend/ : le job prend le
    dépôt entier. CI runs the UI type check, tests and both typography checks; the backend check reads the Python
    folders from frontend/, so the job checks out the whole repository."""
    text = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
    job = _workflow_job(text, "frontend")
    runs = re.findall(r"^\s+- run: (.+?)\s*$", job, re.M)
    assert runs == ["npm ci --no-audit --no-fund", "npm run typecheck", "npm test", "npm run check:typo",
                    "npm run check:typo:backend"], runs
    assert re.search(r"^\s+working-directory: frontend\s*$", job, re.M)
    assert re.search(r"^    runs-on: ubuntu-latest\s*$", job, re.M)
    checkout = job[job.index("actions/checkout@"):job.index("actions/setup-node@")]
    assert "sparse-checkout" not in checkout and "path:" not in checkout  # dépôt entier / whole repository
    scripts = json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))["scripts"]
    for run in runs[1:]:
        name = run.removeprefix("npm run ").removeprefix("npm ")
        assert name in scripts, name
    assert "--backend" in scripts["check:typo:backend"]
    for folder in (("src", "gardien"), ("packaging",), ("tools",)):  # lus par check:typo:backend / read by it
        assert (ROOT / "frontend" / ".." / Path(*folder)).is_dir(), folder
    # Les tests rapides Python restent dans leur job / the fast Python tests stay in their job.
    python = _workflow_job(text, "python")
    assert 'pytest -m "not llm"' in python and "ruff check" in python


# --- Licences (REL-3, REL-4) --------------------------------------------------------------------------------------

def test_collect_licenses_ships_every_text_and_fails_when_one_is_missing(tmp_path: Path,
                                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    gen = _load(TOOLS / "gen_third_party.py")
    out = tmp_path / "licenses"
    assert gen.collect_licenses(out) == 0
    cobble = (out / "python" / "cobble-0.1.4" / "LICENSE.txt").read_text(encoding="utf-8")
    proxy = (out / "python" / "proxy-tools-0.1.0" / "LICENSE.txt").read_text(encoding="utf-8")
    assert "Michael Williamson" in cobble and "Redistributions in binary form" in cobble
    assert "Jonathan Tushman" in proxy and "Armin Ronacher" in proxy
    monkeypatch.setattr(gen, "REQUIRED_REPO_TEXTS", (*gen.REQUIRED_REPO_TEXTS, "absent/LICENSE"))
    assert gen.collect_licenses(tmp_path / "again") == 1
    monkeypatch.setattr(gen, "repo_python_text", lambda name, version: None)
    monkeypatch.setattr(gen, "REQUIRED_REPO_TEXTS", ())
    assert gen.collect_licenses(tmp_path / "third") == 1  # cobble et proxy-tools sans texte / without text


def test_repository_licence_texts_are_complete() -> None:
    lic = ROOT / "licenses"
    winpthreads = (lic / "winpthreads" / "COPYING.txt").read_text(encoding="utf-8")
    assert "Copyright (c) 2011 mingw-w64 project" in winpthreads
    assert "(C) 2010 Lockless Inc." in winpthreads and "Redistributions in binary form" in winpthreads
    webview2 = (lic / "webview2" / "LICENSE.txt").read_text(encoding="utf-8")
    assert "Copyright (C) Microsoft Corporation" in webview2 and "Redistributions in binary form" in webview2
    assert "1.0.3856.49" in webview2
    third = (ROOT / "THIRD_PARTY.md").read_text(encoding="utf-8")
    for needle in ("cpp-httplib", "nlohmann/json", "xxHash", "rotate-bits", "Mozilla Foundation",
                   "Jeffrey Quesnelle and Bowen Peng", "MIT AND BSD-3-Clause", "licenses/webview2/LICENSE.txt",
                   "mingw-w64-runtime-COPYING.txt", "gdprguardian_core"):
        assert needle in third, needle


def test_webview2_sdk_version_matches_the_bundled_dll() -> None:
    dll = ROOT / ".venv" / "Lib" / "site-packages" / "webview" / "lib" / "Microsoft.Web.WebView2.Core.dll"
    if sys.platform != "win32" or not dll.is_file():
        pytest.skip("pywebview absent")
    import ctypes

    size = ctypes.windll.version.GetFileVersionInfoSizeW(str(dll), None)
    buf = ctypes.create_string_buffer(size)
    ctypes.windll.version.GetFileVersionInfoW(str(dll), 0, size, buf)
    pointer, length = ctypes.c_void_p(), ctypes.c_uint()
    ctypes.windll.version.VerQueryValueW(buf, "\\", ctypes.byref(pointer), ctypes.byref(length))
    info = ctypes.cast(pointer, ctypes.POINTER(ctypes.c_uint32 * 13)).contents
    ms, ls = info[2], info[3]
    assert f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}.{ls & 0xFFFF}" == "1.0.3856.49"


# --- Moteur local hors ligne / offline local engine (HON-7, REL-1, REL-2, REL-5) -----------------------------------

def test_build_llama_script_is_honest_about_download_code_and_paths() -> None:
    text = (TOOLS / "build_llama.ps1").read_text(encoding="utf-8")
    assert "-DLLAMA_CURL" not in text  # option ignorée par ce fork / ignored by this fork
    assert "-DLLAMA_OPENSSL=OFF" in text and "-DLLAMA_BUILD_BORINGSSL=OFF" in text
    for target in ("$src", "$bld", "$llvm"):
        assert f"-ffile-prefix-map=$(Slash {target})=" in text, target
    assert '"cmake==$CMakeVersion"' in text and '"ninja==$NinjaVersion"' in text  # versions exactes
    assert "--offline" in text and "même source, même binaire" not in text
    for name in LLAMA_LICENCES:
        assert f"'{name}'" in text, name


def test_launch_arguments_keep_llama_server_offline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from gardien.llm import runtime

    args = runtime.build_args(tmp_path / "m.gguf", 4321, "cle", runtime.make_plan("off", {
        "physical_cores": 8, "logical_cores": 16, "performance_cores": None, "ram_total_mb": 32768}))
    assert args[:2] == ["-m", str(tmp_path / "m.gguf")] and "--offline" in args
    assert args[args.index("--host") + 1] == "127.0.0.1" and "--no-webui" in args
    assert not {"-hf", "-hfr", "--hf-repo", "-mu", "--model-url", "-dr", "--docker-repo"} & set(args)
    for name in ("LLAMA_ARG_MODEL_URL", "LLAMA_ARG_HF_REPO", "HF_TOKEN", "HF_ENDPOINT", "LLAMA_ARG_OFFLINE"):
        monkeypatch.setenv(name, "x")
    env = runtime._clean_env()
    assert not [k for k in env if k.upper().startswith(("LLAMA_", "HF_"))]


needs_llama = pytest.mark.skipif(not (LLAMA / "llama-server.exe").is_file(),
                                 reason="runtime/llama non construit / not built")


@needs_llama
def test_built_engine_has_its_licences_and_honest_build_info() -> None:
    for name in LLAMA_LICENCES:
        assert (LLAMA / "licenses" / name).is_file(), name
    notices = (LLAMA / "licenses" / "ggml-cpu-file-notices.txt").read_text(encoding="utf-8")
    assert "Copyright 2024 Mozilla Foundation" in notices and "Jeffrey Quesnelle and Bowen Peng" in notices
    info = json.loads((LLAMA / "BUILD.json").read_text(encoding="utf-8-sig"))
    assert "LLAMA_CURL" not in info["flags"] and "LLAMA_OPENSSL=OFF" in info["flags"]
    assert info["cmake"] and info["ninja"] and "--offline" in info["download_code"]


@needs_llama
def test_built_engine_quotes_no_build_machine_path() -> None:
    bh = _load(TOOLS / "build_helpers.py")
    needles = [str(ROOT)] + ([os.environ["USERPROFILE"]] if os.environ.get("USERPROFILE") else [])
    assert bh.scan_paths(LLAMA, needles) == []


@needs_llama
def test_built_engine_offers_offline_mode() -> None:
    proc = subprocess.run([str(LLAMA / "llama-server.exe"), "--help"], capture_output=True, timeout=60,
                          stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    out = (proc.stdout + proc.stderr).decode("utf-8", "replace")
    assert "--offline" in out
