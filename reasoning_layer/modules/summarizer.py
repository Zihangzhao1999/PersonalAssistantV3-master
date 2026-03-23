"""Strategic briefing generation for day/week/month reasoning windows.

The summarizer pulls recent events from Memory, enriches them with risk and
task signals, and produces a ``StrategicBriefing``. Like other reasoning
modules, it keeps a deterministic fallback content path and optionally upgrades
the narrative with an LLM response.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from common.models import BriefingSection, StrategicBriefing
from common.utils import stable_event_id, utc_now
from reasoning_layer.context.retriever import MemoryRetriever
from reasoning_layer.llm.adapter import LLMAdapter
from reasoning_layer.llm.qwen_client import QwenClientError
from reasoning_layer.modules.risk_detector import RiskDetector
from reasoning_layer.modules.task_extractor import TaskExtractor


@dataclass
class Summarizer:
    """Generate strategic briefings from recent organizational context."""

    retriever: MemoryRetriever = field(default_factory=MemoryRetriever)
    llm_adapter: LLMAdapter = field(default_factory=LLMAdapter)
    risk_detector: RiskDetector = field(init=False)
    task_extractor: TaskExtractor = field(init=False)

    def __post_init__(self):
        """Reuse the same retriever across nested reasoning helpers."""
        self.risk_detector = RiskDetector(self.retriever)
        self.task_extractor = TaskExtractor(self.retriever)

    def generate_briefing(self, time_period: str = "day", focus_areas: list[str] | None = None) -> StrategicBriefing:   #support day / week / month
        """Build a strategic briefing for a predefined reporting window."""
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

        return StrategicBriefing(
            briefing_id=stable_event_id("brief", f"{time_period}:{utc_now().isoformat()}"),
            title=f"{time_period.capitalize()} strategic briefing",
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
