"""Question-answering module that combines Memory retrieval with optional LLM synthesis."""

from __future__ import annotations

from dataclasses import dataclass, field

from common.models import KnowledgeAnswer
from common.utils import stable_event_id
from reasoning_layer.context.retriever import MemoryRetriever
from reasoning_layer.feedback.model_updater import ModelUpdater
from reasoning_layer.llm.adapter import LLMAdapter
from reasoning_layer.llm.qwen_client import QwenClientError


@dataclass
class QAEngine:     # 支持 LLM 增强和 fallback 的问答引擎，能够从 Memory 中检索相关文档并生成答案。
    """Answer enterprise questions with retrieval-first grounding and LLM enhancement."""
    retriever: MemoryRetriever = field(default_factory=MemoryRetriever)
    llm_adapter: LLMAdapter = field(default_factory=LLMAdapter)

    def answer(self, question: str, user_id: str | None = None) -> KnowledgeAnswer:
        """Retrieve candidate documents, optionally synthesize with Qwen, and return sources."""
        keywords = [token for token in question.lower().replace("?", " ").split() if len(token) > 2][:5]
        documents = self.retriever.search_structured(keywords=keywords, limit=5)
        if not documents:
            return KnowledgeAnswer(
                answer_id=stable_event_id("ans", question),
                question=question,
                answer="No matching enterprise context was found.",
                confidence=0.0,
                sources=[],
                follow_up_questions=["Try a more specific project, customer, or document name."],
            )

        answer_text = self._fallback_answer(documents)
        used_llm = False
        if self.llm_adapter.is_enabled():
            try:
                answer_text = self.llm_adapter.answer_question(question=question, documents=documents)
                used_llm = True
            except QwenClientError:
                answer_text = self._fallback_answer(documents)

        best = documents[0]
        adjustments = ModelUpdater().load_adjustments()
        confidence_penalty = float(adjustments.get("qa_confidence_penalty", 0.0))
        return KnowledgeAnswer(
            answer_id=stable_event_id("ans", question + best.get("perception_id", "")),
            question=question,
            answer=answer_text,
            confidence=max(0.0, (0.82 if used_llm else 0.68) - confidence_penalty),
            sources=documents,
            follow_up_questions=self._follow_up_questions(),
        )

    def _fallback_answer(self, documents: list[dict]) -> str:
        """Fallback to the best retrieved preview when the LLM path is disabled or fails."""
        best = documents[0]
        return best.get("content_preview", "")[:240] or "A related record was found, but it has no preview."

    def _follow_up_questions(self) -> list[str]:
        """Return stable follow-up prompts that keep the user anchored in enterprise context."""
        return [
            "Which entities are related to this topic?",
            "Show me the latest risks connected to it.",
            "Summarize the recent updates for this area.",
        ]
