"""Bootstrap helpers for the perception layer's formal model chain."""

from __future__ import annotations

from common.config import load_perception_layer_settings
from perception_layer.scripts.download_models import ensure_formal_models, model_status


class FormalModelBootstrapError(RuntimeError):
    """Raised when formal perception models are required but cannot be prepared."""
    pass


_LAST_MODEL_STATUS: dict | None = None


def bootstrap_formal_models() -> dict:
    """Prepare or inspect the formal model chain and enforce strict startup when configured."""
    settings = load_perception_layer_settings()
    status = ensure_formal_models() if settings.auto_prepare_models else model_status()
    cache_formal_model_status(status)
    if settings.require_formal_models and not status.get("overall_ready", False):
        raise FormalModelBootstrapError(_build_error_message(status))
    return status


def cache_formal_model_status(status: dict) -> None:
    """Keep the latest model status in memory for runtime summaries."""
    global _LAST_MODEL_STATUS
    _LAST_MODEL_STATUS = status


def current_formal_model_status() -> dict:
    """Return the last known bootstrap status or compute a fresh one on demand."""
    return _LAST_MODEL_STATUS or model_status()


def _build_error_message(status: dict) -> str:
    """Build a human-readable summary of the missing formal model components."""
    failures = []
    for name in ("custom_entities", "fasttext", "spacy", "sentence_transformer", "sentiment"):
        component = status.get(name, {})
        if component.get("ready"):
            continue
        error = component.get("error") or "not ready"
        failures.append(f"{name}: {error}")
    if not failures:
        failures.append("formal model chain is not ready")
    return "Perception formal model bootstrap failed: " + "; ".join(failures)
