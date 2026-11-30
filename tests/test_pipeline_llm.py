"""Chaîne complète avec le VRAI modèle local (marqueur llm) / full pipeline with the REAL local model (llm marker).

Ignoré si llama-server ou le modèle manquent. Skipped when llama-server or the model is missing.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from _core_support import LETTER, SECRET_WORDS
from gardien.engine import ENGINE
from gardien.events import EventBus
from gardien.pipeline import Pipeline
from gardien.settings import Settings
from gardien.store import Library

pytestmark = pytest.mark.llm


def _model_dirs() -> list[Path]:
    root = Path(__file__).resolve().parents[1]
    return [Path(os.environ.get("LOCALAPPDATA", "")) / "GardienRGPD" / "models", root / ".build" / "model-dl"]


@pytest.fixture(scope="module")
def real_analyzer(tmp_path_factory: pytest.TempPathFactory):
    from gardien import config

    m = config.MODELS[config.DEFAULT_MODEL]
    if not (config.llama_dir() / "llama-server.exe").is_file() or not any((d / m.file).is_file()
                                                                          for d in _model_dirs()):
        pytest.skip("modèle ou llama-server absent / model or llama-server missing")
    from gardien import risk
    from gardien.llm.models import ModelManager
    from gardien.llm.runtime import LlamaRuntime

    home = tmp_path_factory.mktemp("home-core-llm")
    old = os.environ.get("GARDIEN_HOME")
    os.environ["GARDIEN_HOME"] = str(home)
    rt = LlamaRuntime(models=ModelManager(search_dirs=_model_dirs(), target_dir=home / "models"))
    rt.ensure_started(timeout=300)
    yield risk.RiskAnalyzer(runtime=rt)
    rt.stop()
    if old is None:
        os.environ.pop("GARDIEN_HOME", None)
    else:
        os.environ["GARDIEN_HOME"] = old


def test_real_model_end_to_end(real_analyzer, tmp_path: Path) -> None:
    library = Library(tmp_path / "lib")
    pipe = Pipeline(library, ENGINE, real_analyzer, EventBus(), settings_loader=Settings, maintenance=False)
    try:
        doc_id = pipe.import_text(LETTER, title="Lettre_Camille_Dubreuil-Martin")
        summary = pipe.wait(doc_id, until="analyzed", timeout=600)
        assert summary["status"] == "analyzed", summary
        detail = pipe.detail(doc_id)
        assert detail["analysis"]["state"] == "done" and detail["analysis"]["prompt_version"] == "risque-1.1"
        assert all(s["analyzed"] for s in detail["sections"])
        categories = {f["category"] for s in detail["sections"] for f in s["findings"] if f["source"] == "modele"}
        assert "SANTE" in categories, categories  # « diabète de type 1 » : santé, sans ambiguïté
        assert detail["risk"] == "eleve"
        final = pipe.apply_recommendations(doc_id)["final_markdown"]
        assert final and "diabète de type 1" not in final
        page = pipe.export(doc_id, "html")[0].decode()
        assert "Olala" in page or "olala" in page
        dump = json.dumps(library.journal_list(), ensure_ascii=False)
        for word in (*SECRET_WORDS, "diabète", "syndicat"):
            assert word not in dump
        for word in SECRET_WORDS:
            assert word not in final
    finally:
        pipe.shutdown()
        library.close()
