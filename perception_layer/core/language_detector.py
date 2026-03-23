from __future__ import annotations

from pathlib import Path

from common.config import load_perception_layer_settings
from common.utils import contains_chinese


class LanguageDetector:
    def __init__(self):
        settings = load_perception_layer_settings()
        self._model = None
        self.model_path = Path(settings.fasttext_model_path)
        self._fallback_enabled = True
        model_path = self.model_path
        if model_path.exists():
            try:
                import fasttext

                self._model = fasttext.load_model(str(model_path))
            except Exception:
                self._model = None

    def detect(self, text: str) -> dict[str, float | str]:
        if not text.strip():
            return {"language": "unknown", "confidence": 0.0}
        has_chinese = contains_chinese(text)
        if self._model is not None:
            try:
                labels, scores = self._model.predict(text.replace("\n", " "), k=1)
                label = labels[0].replace("__label__", "")
                language = "zh" if label.startswith("zh") else "en" if label.startswith("en") else label
                confidence = round(float(scores[0]), 3)
                if has_chinese and (language != "zh" or confidence < 0.6):
                    return {"language": "zh", "confidence": max(confidence, 0.92)}
                if not has_chinese and language not in {"en", "zh"}:
                    return {"language": "en", "confidence": max(confidence, 0.88)}
                return {"language": language, "confidence": confidence}
            except Exception:
                pass
        if has_chinese:
            return {"language": "zh", "confidence": 0.92}
        return {"language": "en", "confidence": 0.88}

    def backend_name(self) -> str:
        if self._model is not None:
            return "fasttext"
        return "heuristic"

    def runtime_status(self) -> dict:
        return {
            "component": "language_detection",
            "backend": self.backend_name(),
            "model_path": str(self.model_path),
            "ready": self._model is not None,
            "fallback_enabled": self._fallback_enabled,
        }
