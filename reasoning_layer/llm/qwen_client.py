from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from common.config import QwenSettings, load_qwen_settings


class QwenClientError(RuntimeError):
    """Raised when a DashScope Qwen request fails."""


@dataclass
class QwenClient:
    api_key: str | None
    model: str = "qwen-plus"
    timeout_seconds: int = 30
    enabled: bool = True
    generation_api: Any | None = None

    @classmethod
    def from_settings(cls, settings: QwenSettings | None = None):
        settings = settings or load_qwen_settings()
        return cls(
            api_key=settings.api_key,
            model=settings.model,
            timeout_seconds=settings.timeout_seconds,
            enabled=settings.is_enabled,
        )

    def is_enabled(self) -> bool:
        return self.enabled and bool(self.api_key) and bool(self.model)

    def chat(self, messages: list[dict[str, str]]) -> str:
        if not self.is_enabled():
            raise QwenClientError("qwen is disabled")
        generation = self.generation_api or self._load_generation_api()
        try:
            response = generation.call(
                model=self.model,
                messages=messages,
                result_format="message",
                timeout=self.timeout_seconds,
            )
        except Exception as exc:
            raise QwenClientError(f"qwen request failed: {exc}") from exc
        return self._extract_message_text(response)

    def _load_generation_api(self):
        try:
            import dashscope
            from dashscope import Generation
        except ImportError as exc:
            raise QwenClientError("dashscope dependency is not installed") from exc
        dashscope.api_key = self.api_key
        return Generation

    def _extract_message_text(self, response: Any) -> str:
        if response is None:
            raise QwenClientError("qwen returned an empty response")

        status_code = getattr(response, "status_code", None)
        if status_code and int(status_code) >= 400:
            message = getattr(response, "message", "") or getattr(response, "code", "") or "unknown error"
            raise QwenClientError(f"qwen returned status {status_code}: {message}")

        if isinstance(response, dict):
            output = response.get("output", {})
        else:
            output = getattr(response, "output", None)
            if output is None and hasattr(response, "__dict__"):
                output = response.__dict__.get("output")

        if isinstance(output, dict):
            choices = output.get("choices") or []
        else:
            choices = getattr(output, "choices", None) or []

        if not choices:
            raise QwenClientError("qwen returned no choices")

        first = choices[0]
        message = first.get("message") if isinstance(first, dict) else getattr(first, "message", None)
        if message is None:
            raise QwenClientError("qwen returned no message payload")

        content = message.get("content") if isinstance(message, dict) else getattr(message, "content", None)
        if isinstance(content, str):
            text = content
        elif isinstance(content, list):
            text_parts = []
            for item in content:
                if isinstance(item, dict):
                    text_parts.append(str(item.get("text", "")))
                else:
                    text_parts.append(str(getattr(item, "text", "")))
            text = "\n".join(part for part in text_parts if part)
        else:
            text = str(content or "")

        cleaned = text.strip()
        if not cleaned:
            raise QwenClientError("qwen returned empty content")
        return cleaned
