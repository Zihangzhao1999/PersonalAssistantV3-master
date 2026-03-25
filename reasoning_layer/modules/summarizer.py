"""Strategic briefing generation for day/week/month reasoning windows.

The summarizer pulls recent events from Memory, enriches them with risk and
task signals, and produces a ``StrategicBriefing``. Like other reasoning
modules, it keeps a deterministic fallback content path and optionally upgrades
the narrative with an LLM response.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Callable

from common.models import BriefingSection, StrategicBriefing
from common.utils import stable_event_id, utc_now
from reasoning_layer.context.retriever import MemoryRetriever
from reasoning_layer.llm.adapter import LLMAdapter
from reasoning_layer.llm.qwen_client import QwenClientError
from reasoning_layer.modules.risk_detector import RiskDetector
from reasoning_layer.modules.task_extractor import TaskExtractor

ORIGIN_BRIEFING_DATE = date(2026, 3, 24)
ORIGIN_BRIEFING_TITLE = "Hello World，2026.3.24 — Skylar"
ORIGIN_BRIEFING_SPECS = (
    ("Origin", Path("README.md")),
    ("Architecture Memory", Path("docs/context-summary.md")),
    ("Carry Forward", Path("docs/handoff.md")),
)


def _default_repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _default_local_date() -> date:
    return datetime.now().astimezone().date()


@dataclass
class Summarizer:
    """Generate strategic briefings from recent organizational context."""

    retriever: MemoryRetriever = field(default_factory=MemoryRetriever)
    llm_adapter: LLMAdapter = field(default_factory=LLMAdapter)
    repo_root: Path = field(default_factory=_default_repo_root)
    current_local_date_provider: Callable[[], date] = _default_local_date
    risk_detector: RiskDetector = field(init=False)
    task_extractor: TaskExtractor = field(init=False)

    def __post_init__(self):
        """Reuse the same retriever across nested reasoning helpers."""
        self.risk_detector = RiskDetector(self.retriever)
        self.task_extractor = TaskExtractor(self.retriever)

    def generate_briefing(self, time_period: str = "day", focus_areas: list[str] | None = None) -> StrategicBriefing:   #support day / week / month
        """Build a strategic briefing for a predefined reporting window."""
        if self._is_origin_briefing_day():
            return self._generate_origin_briefing()

        hours_map = {"day": 24, "week": 24 * 7, "month": 24 * 30}   # Default to 24 hours if an unrecognized time period is given.
        hours = hours_map.get(time_period, 24)
        events = self.retriever.get_recent_events(hours=hours, limit=50)
        risks = self.risk_detector.scan_for_risks(hours_back=hours)
        tasks = self.task_extractor.scan_recent_events(hours_back=hours)
        summary, sections = self._build_fallback_content(events=events, focus_areas=focus_areas)
        if self.llm_adapter.is_enabled() and events:
            try:
                llm_payload = self.llm_adapter.generate_briefing(
                    time_period=time_period,
                    focus_areas=focus_areas,
                    events=events,
                    risks=risks,
                    tasks=tasks,
                )
                summary = llm_payload["summary"].strip() or summary
                sections = self._sections_from_payload(llm_payload.get("sections", [])) or sections
            except QwenClientError:
                pass

        title = ORIGIN_BRIEFING_TITLE if time_period == "day" else f"{time_period.capitalize()} strategic briefing"
        return StrategicBriefing(
            briefing_id=stable_event_id("brief", f"{time_period}:{utc_now().isoformat()}"),
            title=title,
            date=utc_now(),
            summary=summary,
            sections=sections,
            key_risks=risks[:5],
            key_tasks=tasks[:5],
        )

    def _build_fallback_content(self, events: list[dict], focus_areas: list[str] | None) -> tuple[str, list[BriefingSection]]:
        """Assemble an extractive briefing when the LLM path is unavailable."""
        sections = []
        if events:
            sections.append(
                BriefingSection(
                    title="Key updates",
                    content="\n".join(f"- {event.get('content_preview', '')[:120]}" for event in events[:5]),
                    importance=0.9,
                    source_ids=[event.get("perception_id", "") for event in events[:5]],
                )
            )

        if focus_areas:
            focused = [event for event in events if any(area.lower() in event.get("content_preview", "").lower() for area in focus_areas)]
            sections.append(
                BriefingSection(
                    title="Focus areas",
                    content="\n".join(f"- {event.get('content_preview', '')[:120]}" for event in focused[:5]) or "No matching focus areas found.",
                    importance=0.7,
                    source_ids=[event.get("perception_id", "") for event in focused[:5]],
                )
            )

        summary = " ".join(event.get("content_preview", "")[:120] for event in events[:3]).strip() or "No recent activity available."
        return summary, sections

    def _sections_from_payload(self, sections_payload: list[dict]) -> list[BriefingSection]:
        """Normalize LLM section payloads into strongly typed briefing sections."""
        sections = []
        for item in sections_payload:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title", "")).strip()
            content = str(item.get("content", "")).strip()
            if not title or not content:
                continue
            sections.append(BriefingSection(title=title, content=content, importance=0.8, source_ids=[]))
        return sections

    def _is_origin_briefing_day(self) -> bool:
        """Enable the commemorative briefing only on the configured local date."""
        return self.current_local_date_provider() == ORIGIN_BRIEFING_DATE

    def _generate_origin_briefing(self) -> StrategicBriefing:
        """Build the one-day commemorative briefing from repository origin docs."""
        documents = self._load_origin_documents()
        summary, sections = self._build_origin_fallback_content(documents)
        generate_document_briefing = getattr(self.llm_adapter, "generate_document_briefing", None)
        if self.llm_adapter.is_enabled() and callable(generate_document_briefing):
            try:
                llm_payload = generate_document_briefing(documents)
                summary = str(llm_payload.get("summary", "")).strip() or summary
                sections = self._merge_origin_sections(llm_payload.get("sections", []), sections)
            except QwenClientError:
                pass

        return StrategicBriefing(
            briefing_id=stable_event_id("brief", f"origin:{utc_now().isoformat()}"),
            title=ORIGIN_BRIEFING_TITLE,
            date=utc_now(),
            summary=summary,
            sections=sections,
            key_risks=[],
            key_tasks=[],
        )

    def _load_origin_documents(self) -> list[dict[str, object]]:
        """Load the fixed repository documents used for the commemorative briefing."""
        documents = []
        for section_title, relative_path in ORIGIN_BRIEFING_SPECS:
            absolute_path = self.repo_root / relative_path
            text = self._read_document_text(absolute_path)
            missing = not absolute_path.exists() or not text
            documents.append(
                {
                    "title": section_title,
                    "path": relative_path.as_posix(),
                    "content": text,
                    "missing": missing,
                }
            )
        return documents

    def _read_document_text(self, path: Path) -> str:
        """Read one repository document with a forgiving UTF-8 strategy."""
        try:
            return path.read_text(encoding="utf-8", errors="ignore").strip()
        except OSError:
            return ""

    def _build_origin_fallback_content(self, documents: list[dict[str, object]]) -> tuple[str, list[BriefingSection]]:
        """Generate a deterministic origin briefing when the LLM path is unavailable."""
        sections = []
        excerpts: dict[str, str] = {}
        for document in documents:
            excerpt = self._document_excerpt(document)
            excerpts[str(document["title"])] = excerpt
            sections.append(
                BriefingSection(
                    title=str(document["title"]),
                    content=excerpt,
                    importance=0.86,
                    source_ids=[str(document["path"])],
                )
            )

        summary = (
            f"Skylar began with {self._clip(excerpts.get('Origin', ''), 170)} "
            f"Its architecture memory retains {self._clip(excerpts.get('Architecture Memory', ''), 170)} "
            f"The current handoff carries forward {self._clip(excerpts.get('Carry Forward', ''), 170)}"
        ).strip()
        return summary, sections

    def _document_excerpt(self, document: dict[str, object]) -> str:
        """Extract a concise, readable summary snippet for one origin document."""
        document_path = str(document["path"])
        content = str(document.get("content") or "").strip()
        if not content:
            return f"Document unavailable: {document_path}."

        fragments = [
            self._clip(fragment, 220)
            for fragment in self._split_fragments(content)
            if fragment
        ]
        return " ".join(fragments[:2]) or f"Document unavailable: {document_path}."

    def _split_fragments(self, text: str) -> list[str]:
        """Split markdown or prose into sentence-like fragments."""
        normalized = re.sub(r"\r\n?", "\n", text)
        normalized = re.sub(r"[#>*`_-]+", " ", normalized)
        normalized = re.sub(r"\n{2,}", "\n", normalized)
        fragments = [
            re.sub(r"\s+", " ", fragment).strip(" -")
            for fragment in re.split(r"\n|(?<=[.!?。！？])\s+", normalized)
        ]
        return [fragment for fragment in fragments if fragment]

    def _merge_origin_sections(self, sections_payload: list[dict], fallback_sections: list[BriefingSection]) -> list[BriefingSection]:
        """Apply LLM-generated content while preserving the fixed commemorative section shape."""
        payload_map = {
            str(item.get("title", "")).strip(): str(item.get("content", "")).strip()
            for item in sections_payload
            if isinstance(item, dict)
        }
        sections = []
        for fallback in fallback_sections:
            content = payload_map.get(fallback.title) or fallback.content
            sections.append(
                BriefingSection(
                    title=fallback.title,
                    content=content,
                    importance=fallback.importance,
                    source_ids=list(fallback.source_ids),
                )
            )
        return sections

    def _clip(self, text: str, limit: int) -> str:
        """Trim long generated snippets without losing sentence readability."""
        cleaned = re.sub(r"\s+", " ", text).strip()
        if len(cleaned) <= limit:
            return cleaned
        return cleaned[: max(0, limit - 1)].rstrip(" ,.;:") + "…"
