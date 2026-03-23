"""Persisted prompt and rule adjustments derived from reasoning feedback."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from common.config import load_reasoning_layer_settings
from common.utils import ensure_directory, utc_now, read_json_file, write_json_file

from reasoning_layer.feedback.feedback_store import FeedbackStore

DEFAULT_ADJUSTMENTS = {
    "version": 1,
    "updated_at": None,
    "source_grounding_required": False,
    "qa_confidence_penalty": 0.0,
    "task_phrase_hints": [],
    "risk_level_thresholds": {"high_min": 0.75, "medium_min": 0.45},
    "qwen_prompt_suffixes": {
        "global": [],
        "qa": [],
        "briefing": [],
        "risks": [],
        "tasks": [],
        "simulate": [],
    },
}


def _deep_copy_adjustments() -> dict:
    return {
        "version": DEFAULT_ADJUSTMENTS["version"],
        "updated_at": DEFAULT_ADJUSTMENTS["updated_at"],
        "source_grounding_required": DEFAULT_ADJUSTMENTS["source_grounding_required"],
        "qa_confidence_penalty": DEFAULT_ADJUSTMENTS["qa_confidence_penalty"],
        "task_phrase_hints": list(DEFAULT_ADJUSTMENTS["task_phrase_hints"]),
        "risk_level_thresholds": dict(DEFAULT_ADJUSTMENTS["risk_level_thresholds"]),
        "qwen_prompt_suffixes": {
            key: list(values) for key, values in DEFAULT_ADJUSTMENTS["qwen_prompt_suffixes"].items()
        },
    }


@dataclass
class ModelUpdater:
    """Summarize feedback and materialize lightweight reasoning adjustments on disk."""
    feedback_store: FeedbackStore = field(default_factory=FeedbackStore)
    adjustments_path: Path | None = None

    def __post_init__(self):
        """Resolve the adjustments file location and make sure its parent exists."""
        if self.adjustments_path is None:
            settings = load_reasoning_layer_settings()
            self.adjustments_path = Path(settings.feedback_dir) / "reasoning_adjustments.json"
        ensure_directory(self.adjustments_path.parent)

    def summary(self, limit: int = 100) -> dict:
        """Summarize recent feedback together with the currently applied adjustments."""
        feedback = self.feedback_store.latest(limit=limit)
        adjustments = self.load_adjustments()
        by_type: dict[str, int] = {}
        corrected = 0
        prompts = []
        for item in feedback:
            feedback_type = str(item.get("feedback_type", "general"))
            by_type[feedback_type] = by_type.get(feedback_type, 0) + 1
            if item.get("correction"):
                corrected += 1
            if item.get("prompt"):
                prompts.append(str(item["prompt"]))
        return {
            "total_feedback": len(feedback),
            "with_corrections": corrected,
            "by_type": by_type,
            "recent_prompts": prompts[:10],
            "recommended_actions": self.recommended_actions(feedback),
            "applied_adjustments": adjustments,
        }

    def recommended_actions(self, feedback: list[dict] | None = None) -> list[str]:
        """Translate raw feedback types into human-readable adjustment suggestions."""
        feedback = feedback if feedback is not None else self.feedback_store.latest(limit=100)
        actions: list[str] = []
        if any(item.get("feedback_type") == "hallucination" for item in feedback):
            actions.append("Strengthen source-grounding instructions for Qwen responses.")
        if any(item.get("feedback_type") == "missing_task" for item in feedback):
            actions.append("Increase task extraction sensitivity for deadline and follow-up phrasing.")
        if any(item.get("feedback_type") == "risk_misclassification" for item in feedback):
            actions.append("Tighten risk level calibration before publishing output:risk_radar.")
        if not actions:
            actions.append("No prompt or rule adjustments are currently recommended.")
        return actions

    def load_adjustments(self) -> dict:
        """Load stored adjustments and merge them with safe defaults."""
        stored = read_json_file(self.adjustments_path, {})
        merged = _deep_copy_adjustments()
        merged["updated_at"] = stored.get("updated_at")
        merged["source_grounding_required"] = bool(stored.get("source_grounding_required", merged["source_grounding_required"]))
        merged["qa_confidence_penalty"] = float(stored.get("qa_confidence_penalty", merged["qa_confidence_penalty"]))
        merged["task_phrase_hints"] = [
            str(item).strip()
            for item in stored.get("task_phrase_hints", merged["task_phrase_hints"])
            if str(item).strip()
        ]
        stored_thresholds = stored.get("risk_level_thresholds", {})
        if isinstance(stored_thresholds, dict):
            merged["risk_level_thresholds"].update(
                {
                    "high_min": float(stored_thresholds.get("high_min", merged["risk_level_thresholds"]["high_min"])),
                    "medium_min": float(stored_thresholds.get("medium_min", merged["risk_level_thresholds"]["medium_min"])),
                }
            )
        stored_suffixes = stored.get("qwen_prompt_suffixes", {})
        if isinstance(stored_suffixes, dict):
            for key in merged["qwen_prompt_suffixes"]:
                merged["qwen_prompt_suffixes"][key] = [
                    str(item).strip()
                    for item in stored_suffixes.get(key, merged["qwen_prompt_suffixes"][key])
                    if str(item).strip()
                ]
        return merged

    def apply_updates(self, limit: int = 100) -> dict:
        """Derive persisted adjustments from recent feedback without retraining any model."""
        feedback = self.feedback_store.latest(limit=limit)
        adjustments = _deep_copy_adjustments()

        for item in feedback:
            feedback_type = str(item.get("feedback_type", "general"))
            if feedback_type == "hallucination":
                adjustments["source_grounding_required"] = True
                adjustments["qa_confidence_penalty"] = max(adjustments["qa_confidence_penalty"], 0.12)
                self._append_unique(
                    adjustments["qwen_prompt_suffixes"]["qa"],
                    "Use only the provided enterprise context and explicitly say when the context is insufficient.",
                )
                self._append_unique(
                    adjustments["qwen_prompt_suffixes"]["global"],
                    "Favor grounded answers over speculation and never invent missing source details.",
                )
            elif feedback_type == "missing_task":
                for hint in ("action item", "next step", "please handle", "follow through"):
                    self._append_unique(adjustments["task_phrase_hints"], hint)
                self._append_unique(
                    adjustments["qwen_prompt_suffixes"]["tasks"],
                    "Be more sensitive to implicit follow-up requests, ownership changes, and deadline language.",
                )
            elif feedback_type == "risk_misclassification":
                adjustments["risk_level_thresholds"]["high_min"] = min(0.9, adjustments["risk_level_thresholds"]["high_min"] + 0.05)
                adjustments["risk_level_thresholds"]["medium_min"] = min(0.75, adjustments["risk_level_thresholds"]["medium_min"] + 0.03)
                self._append_unique(
                    adjustments["qwen_prompt_suffixes"]["risks"],
                    "Apply stricter level calibration and avoid labeling medium evidence as high risk.",
                )

        adjustments["updated_at"] = utc_now().isoformat()
        write_json_file(self.adjustments_path, adjustments)
        return adjustments

    def _append_unique(self, items: list[str], value: str) -> None:
        """Append a prompt or hint only once to keep the adjustments file stable."""
        if value not in items:
            items.append(value)
