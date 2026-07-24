from __future__ import annotations

import importlib.util
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_runtime_models.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

import os
import shutil
import sys
import types
import unittest
import uuid
from unittest.mock import patch

from common.constants import DATA_DIR
from perception_layer.model_bootstrap import FormalModelBootstrapError, bootstrap_formal_models
from perception_layer.pipeline.processor import PerceptionProcessor
from perception_layer.scripts import download_models
from perception_layer.scripts.download_models import ensure_formal_models, model_status


class PerceptionRuntimeTests(unittest.TestCase):
    def test_runtime_summary_contains_backend_status(self):
        summary = PerceptionProcessor().runtime_summary()
        self.assertIn("formal_model_chain", summary)
        self.assertIn("language_detection", summary)
        self.assertIn("entity_extraction", summary)
        self.assertIn("sentiment_analysis", summary)
        self.assertIn("embedding_generation", summary)
        self.assertIn("backend", summary["language_detection"])

    def test_model_status_reports_expected_sections(self):
        status = model_status()
        self.assertIn("overall_ready", status)
        self.assertIn("custom_entities", status)
        self.assertIn("fasttext", status)
        self.assertIn("spacy", status)
        self.assertIn("sentence_transformer", status)
        self.assertIn("sentiment", status)

    def test_ensure_formal_models_marks_prepared_components(self):
        tmpdir = DATA_DIR / f"perception_runtime_test_{uuid.uuid4().hex}"
        tmpdir.mkdir(parents=True, exist_ok=False)
        try:
            fasttext_path = tmpdir / "fasttext" / "lid.176.bin"
            custom_entities = tmpdir / "custom_entities.txt"
            custom_entities.write_text("Acme\n", encoding="utf-8")
            state = {
                "fasttext_ready": False,
                "spacy": {"en_core_web_sm": False, "zh_core_web_sm": False},
                "embedding_ready": False,
            }

            def fake_download(url, destination):
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(b"ok")
                state["fasttext_ready"] = True

            def fake_fasttext_ready(path):
                return state["fasttext_ready"]

            def fake_spacy_ready(model_name):
                return state["spacy"].get(model_name, False)

            def fake_install(model_name):
                state["spacy"][model_name] = True
                return True, None

            def fake_st_ready(model_name, cache_dir):
                return state["embedding_ready"]

            def fake_warm(model_name, cache_dir):
                state["embedding_ready"] = True
                return True, None

            with patch.dict(
                os.environ,
                {
                    "FASTTEXT_MODEL_PATH": str(fasttext_path),
                    "CUSTOM_ENTITIES_PATH": str(custom_entities),
                    "EMBEDDING_CACHE_DIR": str(tmpdir / "models"),
                    "SPACY_EN_MODEL": "en_core_web_sm",
                    "SPACY_ZH_MODEL": "zh_core_web_sm",
                },
                clear=False,
            ):
                with patch("perception_layer.scripts.download_models._download_file", side_effect=fake_download):
                    with patch("perception_layer.scripts.download_models._fasttext_ready", side_effect=fake_fasttext_ready):
                        with patch("perception_layer.scripts.download_models._spacy_ready", side_effect=fake_spacy_ready):
                            with patch("perception_layer.scripts.download_models._install_spacy_model", side_effect=fake_install):
                                with patch(
                                    "perception_layer.scripts.download_models._sentence_transformer_ready",
                                    side_effect=fake_st_ready,
                                ):
                                    with patch(
                                        "perception_layer.scripts.download_models._warm_sentence_transformer_cache",
                                        side_effect=fake_warm,
                                    ):
                                        with patch(
                                            "perception_layer.scripts.download_models._sentiment_ready",
                                            return_value=(True, True),
                                        ):
                                            status = ensure_formal_models()

            self.assertTrue(status["overall_ready"])
            self.assertTrue(status["fasttext"]["prepared_this_run"])
            self.assertTrue(status["spacy"]["prepared_this_run"])
            self.assertTrue(status["sentence_transformer"]["prepared_this_run"])
        finally:
            shutil.rmtree(str(tmpdir), ignore_errors=True)

    def test_bootstrap_raises_in_strict_mode_when_formal_models_not_ready(self):
        with patch.dict(
            os.environ,
            {
                "PERCEPTION_AUTO_PREPARE_MODELS": "false",
                "PERCEPTION_REQUIRE_FORMAL_MODELS": "true",
            },
            clear=False,
        ):
            with patch(
                "perception_layer.model_bootstrap.model_status",
                return_value={
                    "overall_ready": False,
                    "custom_entities": {"ready": True, "error": None},
                    "fasttext": {"ready": False, "error": "missing fasttext"},
                    "spacy": {"ready": True, "error": None},
                    "sentence_transformer": {"ready": True, "error": None},
                    "sentiment": {"ready": True, "error": None},
                },
            ):
                with self.assertRaises(FormalModelBootstrapError):
                    bootstrap_formal_models()

    def test_warm_embedding_downloads_only_pytorch_sentence_transformer_files(self):
        tmpdir = DATA_DIR / f"perception_runtime_test_{uuid.uuid4().hex}"
        calls = {}

        def fake_snapshot_download(**kwargs):
            calls.update(kwargs)

        class FakeSentenceTransformer:
            def __init__(self, model_path, local_files_only=False):
                self.model_path = model_path
                self.local_files_only = local_files_only

        fake_hub = types.SimpleNamespace(snapshot_download=fake_snapshot_download)
        fake_sentence_transformers = types.SimpleNamespace(SentenceTransformer=FakeSentenceTransformer)
        try:
            with patch.dict(
                sys.modules,
                {
                    "huggingface_hub": fake_hub,
                    "sentence_transformers": fake_sentence_transformers,
                },
            ):
                ok, error = download_models._warm_sentence_transformer_cache("all-MiniLM-L6-v2", str(tmpdir))

            self.assertTrue(ok, error)
            self.assertEqual("sentence-transformers/all-MiniLM-L6-v2", calls["repo_id"])
            self.assertEqual(download_models.PYTORCH_ONLY_SENTENCE_TRANSFORMER_ALLOW_PATTERNS, calls["allow_patterns"])
            self.assertFalse(any(pattern.startswith(("onnx/", "openvino/")) for pattern in calls["allow_patterns"]))
        finally:
            shutil.rmtree(str(tmpdir), ignore_errors=True)

    def test_prune_sentence_transformer_cache_keeps_only_pytorch_runtime_files(self):
        tmpdir = DATA_DIR / f"perception_runtime_test_{uuid.uuid4().hex}"
        model_dir = tmpdir / "models" / "all-MiniLM-L6-v2"
        keep_files = {
            "pytorch_model.bin",
            "config.json",
            "tokenizer.json",
            "tokenizer_config.json",
            "vocab.txt",
            "modules.json",
            "sentence_bert_config.json",
            "special_tokens_map.json",
            "config_sentence_transformers.json",
            "1_Pooling/config.json",
        }
        removable_files = {
            "onnx/model.onnx",
            "openvino/openvino_model.bin",
            "tf_model.h5",
            "rust_model.ot",
            "model.safetensors",
            "train_script.py",
            "README.md",
            ".gitattributes",
            ".cache/huggingface/download/model.onnx.metadata",
            "__pycache__/train_script.cpython-311.pyc",
        }
        try:
            for relpath in keep_files | removable_files:
                path = model_dir / relpath
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"content")

            result = download_models._prune_sentence_transformer_cache(model_dir)
            second_result = download_models._prune_sentence_transformer_cache(model_dir)

            for relpath in keep_files:
                self.assertTrue((model_dir / relpath).exists(), relpath)
            for relpath in removable_files:
                self.assertFalse((model_dir / relpath).exists(), relpath)
            self.assertGreaterEqual(result["removed_count"], len(removable_files))
            self.assertEqual(0, second_result["removed_count"])
        finally:
            shutil.rmtree(str(tmpdir), ignore_errors=True)

    def test_minimal_pytorch_sentence_transformer_directory_is_ready(self):
        tmpdir = DATA_DIR / f"perception_runtime_test_{uuid.uuid4().hex}"
        model_dir = tmpdir / "models" / "all-MiniLM-L6-v2"
        required_files = {
            "pytorch_model.bin",
            "config.json",
            "tokenizer.json",
            "tokenizer_config.json",
            "vocab.txt",
            "modules.json",
            "sentence_bert_config.json",
            "special_tokens_map.json",
            "config_sentence_transformers.json",
            "1_Pooling/config.json",
        }

        class FakeSentenceTransformer:
            def __init__(self, model_path, local_files_only=False):
                self.model_path = Path(model_path)
                self.local_files_only = local_files_only
                missing = [relpath for relpath in required_files if not (self.model_path / relpath).exists()]
                if missing:
                    raise RuntimeError(f"missing files: {missing}")

        fake_sentence_transformers = types.SimpleNamespace(SentenceTransformer=FakeSentenceTransformer)
        try:
            for relpath in required_files:
                path = model_dir / relpath
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"content")

            with patch.dict(sys.modules, {"sentence_transformers": fake_sentence_transformers}):
                self.assertTrue(download_models._sentence_transformer_ready("all-MiniLM-L6-v2", str(tmpdir / "models")))
        finally:
            shutil.rmtree(str(tmpdir), ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
