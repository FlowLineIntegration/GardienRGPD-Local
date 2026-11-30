"""Construction et documentation : lanceurs, fiches de version, icône, spec, outils, docs générées, honnêteté.
Packaging and docs: launchers, version resources, icon, spec, tools, generated docs, honesty."""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import re
import sys
import zipfile
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[1]
PACKAGING = ROOT / "packaging"
TOOLS = ROOT / "tools"


def _load(path: Path) -> ModuleType:
    """Importe un script par son chemin (aucun effet de bord attendu) / import a script by path."""
    for extra in (str(path.parent),):
        if extra not in sys.path:
            sys.path.insert(0, extra)
    name = f"_t_{path.stem}"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses a besoin du module enregistré / dataclasses needs it registered
    spec.loader.exec_module(module)
    return module


# --- Lanceurs / launchers ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["entry_gui.py", "entry_mcp.py"])
def test_entry_scripts_have_no_import_side_effects_and_freeze_first(name: str) -> None:
    """Rien à l'import ; sous `__main__`, la garde réseau puis `freeze_support()` : un processus de conversion de
    l'exécutable figé exécute ces lignes jusqu'à `freeze_support()`, qui lui donne la main (HON-5).
    Nothing at import; under `__main__`, the network guard then `freeze_support()`: a conversion process of the frozen
    executable runs these lines down to `freeze_support()`, which takes over."""
    tree = ast.parse((PACKAGING / name).read_text(encoding="utf-8"))
    main_blocks = []
    for node in tree.body:
        if isinstance(node, ast.If):
            main_blocks.append(node)
            continue
        # Au niveau du module : docstring, imports de la bibliothèque standard, constantes, fonctions.
        assert isinstance(node, ast.Expr | ast.Import | ast.ImportFrom | ast.Assign | ast.FunctionDef), ast.dump(node)
        if isinstance(node, ast.ImportFrom):
            assert node.module in ("__future__",), f"import au niveau du module : {node.module}"
        if isinstance(node, ast.Import):
            assert all(a.name in ("multiprocessing", "os", "sys") for a in node.names)
    assert len(main_blocks) == 1
    first_lines = [ast.unparse(n) for n in main_blocks[0].body[:3]]
    assert first_lines == ["from gardien import netguard", "netguard.install()", "multiprocessing.freeze_support()"]


def test_python_m_gardien_installs_the_guard_before_freeze_support() -> None:
    tree = ast.parse((ROOT / "src" / "gardien" / "__main__.py").read_text(encoding="utf-8"))
    block = next(n for n in tree.body if isinstance(n, ast.If))
    lines = [ast.unparse(n) for n in block.body]
    assert lines.index("netguard.install()") < lines.index("multiprocessing.freeze_support()")


def test_netguard_install_has_no_side_effect_beyond_the_guard(tmp_path: Path) -> None:
    """Les lanceurs l'appellent avant `freeze_support()` : ni fenêtre, ni journal, ni fichier, ni module lourd.
    The launchers call it before `freeze_support()`: no window, log, file or heavy module."""
    import subprocess

    code = ("import sys; from gardien import netguard; netguard.install(); "
            "heavy = [m for m in ('asyncio', 'webview', 'gdprguardian', 'fastapi', 'logging.handlers') "
            "if m in sys.modules]; print(heavy)")
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60, cwd=tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "[]" and not list(tmp_path.iterdir())


def test_entry_argv_routing() -> None:
    gui = _load(PACKAGING / "entry_gui.py")
    mcp = _load(PACKAGING / "entry_mcp.py")
    assert gui.gui_argv([]) == ["gui"]
    assert gui.gui_argv(["selftest"]) == ["selftest"]
    assert gui.gui_argv([r"C:\Documents\courrier.pdf"]) == ["gui"]  # fichier déposé sur l'icône
    assert gui.gui_argv(["mcp"]) == ["gui"]  # la fenêtre ne devient jamais serveur MCP
    assert mcp.mcp_argv([]) == ["mcp"]
    assert mcp.mcp_argv(["selftest"]) == ["selftest"]
    assert mcp.mcp_argv(["gui"]) == ["mcp"]
    assert mcp.started_by_double_click() is False  # pas figé : jamais / not frozen: never


# --- Fiches de version, icône, spec / version resources, icon, spec ----------------------------------------------

def test_version_resources_follow_package_version(tmp_path: Path) -> None:
    from PyInstaller.utils.win32.versioninfo import load_version_info_from_text_file

    import gardien

    mvi = _load(PACKAGING / "make_version_info.py")
    gui_path, mcp_path = mvi.write_all(tmp_path)
    expected = mvi.version_tuple(gardien.__version__)
    for path, exe in ((gui_path, "GardienRGPD.exe"), (mcp_path, "GardienRGPD-mcp.exe")):
        info = load_version_info_from_text_file(str(path))
        ms, ls = info.ffi.fileVersionMS, info.ffi.fileVersionLS
        assert (ms >> 16, ms & 0xFFFF, ls >> 16, ls & 0xFFFF) == expected
        text = path.read_text(encoding="utf-8")
        assert f"'OriginalFilename', '{exe}'" in text
        assert f"'ProductVersion', '{gardien.__version__}'" in text
    assert "serveur MCP" in mcp_path.read_text(encoding="utf-8")
    # Les fiches du dépôt sont à jour / the repository files are current.
    assert (PACKAGING / "version_info.txt").read_text(encoding="utf-8") == gui_path.read_text(encoding="utf-8")


def test_version_tuple() -> None:
    mvi = _load(PACKAGING / "make_version_info.py")
    assert mvi.version_tuple("1.2.3") == (1, 2, 3, 0)
    assert mvi.version_tuple("1.2.3rc1") == (1, 2, 3, 0)
    with pytest.raises(ValueError):
        mvi.version_tuple("x")
    with pytest.raises(ValueError):
        mvi.version_tuple("70000.0")


def test_icon_is_multi_size_and_pixel_sharp() -> None:
    from PIL import Image

    mk = _load(PACKAGING / "make_icon.py")
    ico = Image.open(PACKAGING / "gardien.ico")
    assert sorted(ico.info["sizes"]) == [(s, s) for s in mk.SIZES]
    for size in (16, 20, 24, 32):
        ico.size = (size, size)
        colours = {c for _, c in ico.copy().convert("RGB").getcolors(maxcolors=1024)}
        assert len(colours) == 3, f"{size} px : {len(colours)} couleurs (gris intermédiaires ?)"
        g = mk.geometry(size)
        x0, y0, x1, y1 = g["bar"][0]
        assert (y0 + y1) == size and (x0 + x1) == size  # barre centrée / centred bar


def test_spec_is_valid_python_and_complete() -> None:
    text = (PACKAGING / "GardienRGPD.spec").read_text(encoding="utf-8")
    compile(text, "GardienRGPD.spec", "exec")
    for needle in ("entry_gui.py", "entry_mcp.py", 'name="GardienRGPD"', 'name="GardienRGPD-mcp"',
                   "console=False", "console=True", 'contents_directory="_internal"', "optimize=0",
                   '"runtime", "llama"', '"licenses"', "THIRD_PARTY.md", "gardien.ico"):
        assert needle in text, needle
    for package in ("gdprguardian", "gdprguardian_core", "pypdfium2", "pypdfium2_raw", "python_calamine", "webview",
                    "mcp"):
        assert f'"{package}"' in text, package
    excludes = re.search(r"EXCLUDES = \[(.*?)\]", text, re.S)
    assert excludes and '"PIL"' not in excludes.group(1)  # python-pptx en a besoin / python-pptx needs Pillow


# --- Outils / tools -------------------------------------------------------------------------------------------------

def test_doc_blocks_replace_and_read() -> None:
    db = _load(TOOLS / "doc_blocks.py")
    text = "avant\n<!-- x:debut -->\nvieux\n<!-- x:fin -->\naprès\n"
    new = db.replace_block(text, "x", "neuf")
    assert db.read_block(new, "x") == "neuf\n"
    assert new.startswith("avant\n") and new.endswith("après\n")
    with pytest.raises(ValueError):
        db.replace_block(text + text, "x", "deux blocs")
    with pytest.raises(ValueError):
        db.read_block("rien", "x")


def test_taxonomy_table_in_sync_with_code() -> None:
    gen = _load(TOOLS / "gen_taxonomy_table.py")
    db = _load(TOOLS / "doc_blocks.py")
    from gardien import taxonomy

    block = db.read_block((ROOT / "docs" / "GOUVERNANCE.md").read_text(encoding="utf-8"), "taxonomie")
    assert block == gen.render(), "lancer / run: python tools/gen_taxonomy_table.py --write"
    for c in taxonomy.CATEGORIES:
        assert f"`{c.code}`" in block


def test_third_party_tables_in_sync_and_cover_direct_dependencies() -> None:
    gen = _load(TOOLS / "gen_third_party.py")
    db = _load(TOOLS / "doc_blocks.py")
    doc = (ROOT / "THIRD_PARTY.md").read_text(encoding="utf-8")
    assert db.read_block(doc, "python") == gen.render_python(), "lancer / run: python tools/gen_third_party.py --write"
    assert db.read_block(doc, "frontend") == gen.render_frontend()
    names = {p["name"] for p in gen.python_closure()}
    assert {"gdprguardian", "gdprguardian-core", "fastapi", "mcp", "pywebview", "pythonnet", "pillow"} <= names
    assert not {"pytest", "ruff", "pyinstaller"} & names  # outils de développement exclus / dev tools excluded


def test_build_helpers_text_renders_for_notepad(tmp_path: Path) -> None:
    bh = _load(TOOLS / "build_helpers.py")
    src = tmp_path / "modele.txt"
    src.write_text("Version {version}\nCliquez sur « Exécuter » : c’est prêt ?\nEnglish: fine?\n", encoding="utf-8")
    out = tmp_path / "LISEZMOI.txt"
    assert bh.main(["text", str(src), str(out), "--version", "9.8.7"]) == 0
    raw = out.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf") and b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b"")
    text = raw.decode("utf-8-sig")
    assert "Version 9.8.7" in text
    assert "«\u00a0Exécuter\u00a0»\u00a0:" in text and "prêt\u00a0?" in text
    assert "English: fine?" in text  # l'anglais n'est pas touché / English untouched


def test_build_helpers_zip_and_digest(tmp_path: Path) -> None:
    bh = _load(TOOLS / "build_helpers.py")
    app = tmp_path / "GardienRGPD"
    (app / "_internal").mkdir(parents=True)
    (app / "GardienRGPD.exe").write_bytes(b"MZ" + b"\0" * 64)
    (app / "_internal" / "modele.gguf").write_bytes(b"GGUF" + b"\1" * 64)
    archive = tmp_path / "out" / "GardienRGPD-0.0.0-windows-x64.zip"
    assert bh.main(["zip", str(app), str(archive)]) == 0
    with zipfile.ZipFile(archive) as zf:
        infos = {i.filename: i for i in zf.infolist()}
    assert set(infos) == {"GardienRGPD/GardienRGPD.exe", "GardienRGPD/_internal/modele.gguf"}
    assert infos["GardienRGPD/_internal/modele.gguf"].compress_type == zipfile.ZIP_STORED
    digest, name = archive.with_name(archive.name + ".sha256").read_text(encoding="ascii").split()
    assert name == f"*{archive.name}" and digest == hashlib.sha256(archive.read_bytes()).hexdigest()


def test_build_helpers_rejects_unknown_model(tmp_path: Path) -> None:
    bh = _load(TOOLS / "build_helpers.py")
    fake = tmp_path / "Olala-v1.0-mini-7A1B-q5_k_m.gguf"
    fake.write_bytes(b"GGUF" * 10)
    assert bh.main(["verify-model", str(fake)]) == 1
    assert bh.main(["verify-model", str(tmp_path / "absent.gguf")]) == 1


def test_smoke_helper_against_stub_mcp_server() -> None:
    """Le test de fumée parle à un vrai serveur MCP (SDK 2.x, vrai moteur) et vérifie l'arrêt en fin de stdin.
    The smoke test talks to a real MCP server (SDK 2.x, real engine) and checks the exit on stdin EOF."""
    smoke = _load(TOOLS / "smoke_mcp.py")
    assert smoke.smoke_mcp([sys.executable, str(ROOT / "tests" / "fixtures" / "stub_mcp_server.py")]) == 0


def test_smoke_helper_reports_missing_program() -> None:
    smoke = _load(TOOLS / "smoke_mcp.py")
    assert smoke.smoke_mcp([str(ROOT / "absent" / "GardienRGPD-mcp.exe")]) == 1


# --- Gabarits d'issues et honnêteté des textes / issue templates and honesty of the texts -------------------------

def _ids(path: Path) -> list[str]:
    return re.findall(r"^\s+id: (\w+)\s*$", path.read_text(encoding="utf-8"), re.M)


@pytest.mark.parametrize("name", ["1-evolution.yml", "2-performance.yml", "3-detection.yml", "4-autre.yml"])
def test_issue_templates_keep_upstream_field_ids(name: str) -> None:
    ours = ROOT / ".github" / "ISSUE_TEMPLATE" / name
    upstream = ROOT / "docs" / "upstream-issue-templates" / name
    assert [i for i in _ids(ours) if i != "machine"] == _ids(upstream)
    text = ours.read_text(encoding="utf-8")
    # L'avertissement « aucune donnée personnelle réelle » de l'amont est gardé / upstream warning kept.
    assert re.search(r"donnée personnelle réelle|document réel|données fictives", text, re.I)
    assert re.search(r"real personal data|real document|fictitious data", text, re.I)
    if name in ("1-evolution.yml", "2-performance.yml"):
        assert "Application de bureau (Gardien RGPD Local) / desktop app" in text
    assert "\t" not in text


def test_issue_config_has_private_security_link() -> None:
    text = (ROOT / ".github" / "ISSUE_TEMPLATE" / "config.yml").read_text(encoding="utf-8")
    assert "blank_issues_enabled: false" in text
    assert "https://github.com/FlowLineIntegration/GDPRGuardian/security/advisories/new" in text


PUBLIC_TEXTS = ["README.md", "THIRD_PARTY.md", "SECURITY.md", "CHANGELOG.md", "docs/GOUVERNANCE.md",
                "docs/ARCHITECTURE.md", "docs/LOCAL-LLM.md", "packaging/LISEZMOI.txt", "packaging/portable.txt",
                "licenses/README.md"]
FORBIDDEN = [
    r"conforme (au )?RGPD", r"\banonymes?\b", r"(?<!sans )(?<!without )\bgaranti(e|es|s)?\b", r"\bcertifi[ée]",
    r"z[ée]ro fuite", r"GDPR[- ]compliant", r"\banonymous\b", r"(?<!not )(?<!no )(?<!without )\bguarantee[ds]?\b",
    r"\bcertified\b", r"zero[- ]leak",
]  # les limites dites à la négative restent permises / limits stated in the negative stay allowed


@pytest.mark.parametrize("name", PUBLIC_TEXTS)
def test_public_texts_make_no_forbidden_claims(name: str) -> None:
    text = (ROOT / name).read_text(encoding="utf-8")
    for pattern in FORBIDDEN:
        hits = [m.group(0) for m in re.finditer(pattern, text, re.I)]
        assert not hits, f"{name} : {hits}"


def test_readme_has_measurement_block_and_credits() -> None:
    db = _load(TOOLS / "doc_blocks.py")
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    block = db.read_block(text, "mesures")
    assert "| Configuration |" in block
    for needle in ("docs/img/accueil.png", "Offert gratuitement par", "Licence MIT", "160 passages",
                   "un seul", "Apache 2.0", "première barrière, pas une certification", "Ni certification ni conseil"):
        assert needle in text, needle
