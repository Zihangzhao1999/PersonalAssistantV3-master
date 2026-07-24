from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for download_models.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from common.config import load_perception_layer_settings
from common.utils import ensure_directory


FASTTEXT_URL = "https://dl.fbaipublicfiles.com/fasttext/supervised-models/lid.176.bin"
PYTORCH_ONLY_SENTENCE_TRANSFORMER_ALLOW_PATTERNS = [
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
]
PYTORCH_ONLY_SENTENCE_TRANSFORMER_ALLOWED_FILES = set(PYTORCH_ONLY_SENTENCE_TRANSFORMER_ALLOW_PATTERNS)
SPACY_MODEL_WHEELS = {
    "en_core_web_sm": "https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.7.1/en_core_web_sm-3.7.1-py3-none-any.whl",
    "zh_core_web_sm": "https://github.com/explosion/spacy-models/releases/download/zh_core_web_sm-3.7.0/zh_core_web_sm-3.7.0-py3-none-any.whl",
}


def _download_file(url: str, destination: Path) -> None:
    ensure_directory(destination.parent)
    with urllib.request.urlopen(url, timeout=60) as response, destination.open("wb") as handle:
        handle.write(response.read())


def _spacy_ready(model_name: str) -> bool:
    try:
        import spacy

        spacy.load(model_name)
        return True
    except Exception:
        return False


def _sentence_transformer_ready(model_name: str, cache_dir: str) -> bool:
    try:
        from sentence_transformers import SentenceTransformer

        local_model_dir = _local_sentence_transformer_dir(model_name, cache_dir)
        if local_model_dir.exists():
            SentenceTransformer(str(local_model_dir), local_files_only=True)
            return True
        SentenceTransformer(model_name, cache_folder=cache_dir, local_files_only=True)
        return True
    except Exception:
        return False


def _fasttext_ready(model_path: Path) -> bool:
    if not model_path.exists():
        return False
    try:
        import fasttext

        fasttext.load_model(str(model_path))
        return True
    except Exception:
        return False


def _sentiment_ready() -> tuple[bool, bool]:
    vader_ready = False
    snownlp_ready = False
    try:
        from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

        SentimentIntensityAnalyzer()
        vader_ready = True
    except Exception:
        vader_ready = False
    try:
        from snownlp import SnowNLP

        SnowNLP("测试")
        snownlp_ready = True
    except Exception:
        snownlp_ready = False
    return vader_ready, snownlp_ready


def _install_spacy_model(model_name: str) -> tuple[bool, str | None]:
    wheel_url = SPACY_MODEL_WHEELS.get(model_name)
    temp_dir = ensure_directory(Path("perception_layer/data/tmp/pip"))
    install_env = {
        **os.environ,
        "TMP": str(temp_dir.resolve()),
        "TEMP": str(temp_dir.resolve()),
        "PIP_NO_CACHE_DIR": "1",
        "PYTHONUTF8": "1",
    }
    if wheel_url:
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "install",
                "--progress-bar",
                "off",
                "--trusted-host",
                "github.com",
                "--trusted-host",
                "release-assets.githubusercontent.com",
                wheel_url,
            ],
            check=False,
            capture_output=True,
            text=True,
            env=install_env,
        )
        if result.returncode == 0 and _spacy_ready(model_name):
            return True, None
        message = (result.stderr or result.stdout or "").strip()
        if message:
            return False, message

    result = subprocess.run(
        [sys.executable, "-m", "spacy", "download", model_name],
        check=False,
        capture_output=True,
        text=True,
        env=install_env,
    )
    if result.returncode == 0 and _spacy_ready(model_name):
        return True, None
    message = (result.stderr or result.stdout or "").strip() or f"failed to install spaCy model {model_name}"
    return False, message


def _warm_sentence_transformer_cache(model_name: str, cache_dir: str) -> tuple[bool, str | None]:
    try:
        from huggingface_hub import snapshot_download
        from sentence_transformers import SentenceTransformer

        local_model_dir = _local_sentence_transformer_dir(model_name, cache_dir)
        snapshot_download(
            repo_id=f"sentence-transformers/{model_name}",
            local_dir=str(local_model_dir),
            local_dir_use_symlinks=False,
            allow_patterns=PYTORCH_ONLY_SENTENCE_TRANSFORMER_ALLOW_PATTERNS,
        )
        SentenceTransformer(str(local_model_dir), local_files_only=True)
        _prune_sentence_transformer_cache(local_model_dir)
        SentenceTransformer(str(local_model_dir), local_files_only=True)
        return True, None
    except Exception as exc:
        return False, str(exc)


def _local_sentence_transformer_dir(model_name: str, cache_dir: str) -> Path:
    return ensure_directory(Path(cache_dir) / model_name.replace("/", "--"))


def _allowed_sentence_transformer_directories() -> set[str]:
    directories = {""}
    for relpath in PYTORCH_ONLY_SENTENCE_TRANSFORMER_ALLOWED_FILES:
        parent = Path(relpath).parent
        while str(parent) not in {"", "."}:
            directories.add(parent.as_posix())
            parent = parent.parent
    return directories


def _relative_posix(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def _prune_sentence_transformer_cache(local_model_dir: Path) -> dict:
    """Keep only the PyTorch SentenceTransformer runtime files."""
    if not local_model_dir.exists():
        return {"removed_count": 0, "removed_paths": []}

    allowed_directories = _allowed_sentence_transformer_directories()
    removed_paths: list[str] = []

    for item in sorted(local_model_dir.rglob("*"), key=lambda path: len(path.relative_to(local_model_dir).parts), reverse=True):
        relpath = _relative_posix(item, local_model_dir)
        if item.is_file():
            if relpath not in PYTORCH_ONLY_SENTENCE_TRANSFORMER_ALLOWED_FILES:
                item.unlink()
                removed_paths.append(relpath)
            continue
        if item.is_dir() and relpath not in allowed_directories:
            shutil.rmtree(item, ignore_errors=False)
            removed_paths.append(relpath + "/")

    return {"removed_count": len(removed_paths), "removed_paths": sorted(removed_paths)}


def _component(required: bool, ready: bool, prepared_this_run: bool = False, error: str | None = None, **extra) -> dict:
    payload = {
        "required": required,
        "ready": ready,
        "prepared_this_run": prepared_this_run,
        "error": error,
    }
    payload.update(extra)
    return payload


def _finalize_status(status: dict) -> dict:
    required_components = [
        status["custom_entities"],
        status["fasttext"],
        status["spacy"],
        status["sentence_transformer"],
        status["sentiment"],
    ]
    status["overall_ready"] = all(component["ready"] for component in required_components if component["required"])
    return status


def model_status() -> dict:
    settings = load_perception_layer_settings()
    fasttext_path = Path(settings.fasttext_model_path)
    custom_entities_path = Path(settings.custom_entities_path)
    fasttext_ready = _fasttext_ready(fasttext_path)
    spacy_en_ready = _spacy_ready(settings.spacy_en_model)
    spacy_zh_ready = _spacy_ready(settings.spacy_zh_model)
    sentence_ready = _sentence_transformer_ready(settings.embedding_model_name, settings.embedding_cache_dir)
    vader_ready, snownlp_ready = _sentiment_ready()
    status = {
        "strict_mode": settings.require_formal_models,
        "auto_prepare_models": settings.auto_prepare_models,
        "custom_entities": _component(
            required=True,
            ready=custom_entities_path.exists(),
            path=str(custom_entities_path),
            error=None if custom_entities_path.exists() else f"custom entities file is missing: {custom_entities_path}",
        ),
        "fasttext": _component(
            required=True,
            ready=fasttext_ready,
            path=str(fasttext_path),
            error=None if fasttext_ready else f"fastText model is unavailable or unreadable: {fasttext_path}",
        ),
        "spacy": _component(
            required=True,
            ready=spacy_en_ready and spacy_zh_ready,
            en_model=settings.spacy_en_model,
            en_ready=spacy_en_ready,
            zh_model=settings.spacy_zh_model,
            zh_ready=spacy_zh_ready,
            error=None if spacy_en_ready and spacy_zh_ready else "spaCy models are not fully installed",
        ),
        "sentence_transformer": _component(
            required=True,
            ready=sentence_ready,
            model_name=settings.embedding_model_name,
            cache_dir=settings.embedding_cache_dir,
            error=None if sentence_ready else f"sentence-transformers model cache is missing for {settings.embedding_model_name}",
        ),
        "sentiment": _component(
            required=True,
            ready=vader_ready and snownlp_ready,
            english_ready=vader_ready,
            chinese_ready=snownlp_ready,
            error=None if vader_ready and snownlp_ready else "sentiment dependencies are not fully available",
        ),
    }
    return _finalize_status(status)


def prepare_models(
    download_fasttext: bool = False,
    install_spacy: bool = False,
    warm_embedding: bool = False,
    prune_embedding: bool = False,
    ensure: bool = False,
) -> dict:
    settings = load_perception_layer_settings()
    fasttext_path = Path(settings.fasttext_model_path)
    prepared_this_run = {
        "fasttext": False,
        "spacy": False,
        "sentence_transformer": False,
    }
    embedding_prune_result = {"removed_count": 0, "removed_paths": []}
    component_errors: dict[str, str] = {}

    if ensure:
        download_fasttext = True
        install_spacy = True
        warm_embedding = True
        prune_embedding = True

    if download_fasttext and not fasttext_path.exists():
        try:
            _download_file(FASTTEXT_URL, fasttext_path)
            prepared_this_run["fasttext"] = True
        except Exception as exc:
            component_errors["fasttext"] = str(exc)

    if install_spacy:
        for model_name in (settings.spacy_en_model, settings.spacy_zh_model):
            if _spacy_ready(model_name):
                continue
            installed, error = _install_spacy_model(model_name)
            prepared_this_run["spacy"] = prepared_this_run["spacy"] or installed
            if not installed and error:
                component_errors["spacy"] = error

    if warm_embedding and not _sentence_transformer_ready(settings.embedding_model_name, settings.embedding_cache_dir):
        warmed, error = _warm_sentence_transformer_cache(settings.embedding_model_name, settings.embedding_cache_dir)
        prepared_this_run["sentence_transformer"] = warmed
        if not warmed and error:
            component_errors["sentence_transformer"] = error

    if (warm_embedding or prune_embedding) and _sentence_transformer_ready(settings.embedding_model_name, settings.embedding_cache_dir):
        local_model_dir = _local_sentence_transformer_dir(settings.embedding_model_name, settings.embedding_cache_dir)
        try:
            embedding_prune_result = _prune_sentence_transformer_cache(local_model_dir)
        except Exception as exc:
            component_errors["sentence_transformer"] = str(exc)

    status = model_status()
    for key, prepared in prepared_this_run.items():
        status[key]["prepared_this_run"] = prepared and status[key]["ready"]
        if not status[key]["ready"] and component_errors.get(key):
            status[key]["error"] = component_errors[key]
    status["sentence_transformer"]["pruned_this_run"] = embedding_prune_result["removed_count"] > 0
    status["sentence_transformer"]["pruned_paths"] = embedding_prune_result["removed_paths"]
    status["sentence_transformer"]["pytorch_only_files"] = PYTORCH_ONLY_SENTENCE_TRANSFORMER_ALLOW_PATTERNS
    return _finalize_status(status)


def ensure_formal_models() -> dict:
    return prepare_models(ensure=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare and validate perception models.")
    parser.add_argument("--check", action="store_true", help="Only print the current model status.")
    parser.add_argument("--ensure", action="store_true", help="Ensure all required formal models are prepared.")
    parser.add_argument("--download-fasttext", action="store_true", help="Download lid.176.bin if missing.")
    parser.add_argument("--install-spacy", action="store_true", help="Install missing spaCy models.")
    parser.add_argument("--warm-embedding", action="store_true", help="Warm the sentence-transformers model cache.")
    parser.add_argument("--prune-embedding", action="store_true", help="Remove non-PyTorch sentence-transformer artifacts from the local model cache.")
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON output.")
    args = parser.parse_args()

    if args.check or not any((args.ensure, args.download_fasttext, args.install_spacy, args.warm_embedding, args.prune_embedding)):
        payload = model_status()
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    payload = prepare_models(
        download_fasttext=args.download_fasttext,
        install_spacy=args.install_spacy,
        warm_embedding=args.warm_embedding,
        prune_embedding=args.prune_embedding,
        ensure=args.ensure,
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    if args.ensure and not payload["overall_ready"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
