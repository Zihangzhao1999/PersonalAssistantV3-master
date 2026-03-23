from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ReasoningOutputModel:
    kind: str
    payload: dict
    metadata: dict = field(default_factory=dict)


@dataclass
class RiskRadarOutputModel:
    total_risks: int
    high_risk_count: int
    medium_risk_count: int
    low_risk_count: int
    by_type: dict = field(default_factory=dict)
    heatmap_rows: list[dict] = field(default_factory=list)
    risks: list[dict] = field(default_factory=list)


@dataclass
class TaskSignalBatchOutputModel:
    tasks: list[dict] = field(default_factory=list)
    reminder_summary: dict = field(default_factory=dict)
    scheduled: bool = False


@dataclass
class BriefingOutputModel:
    briefing: dict
    scheduled: bool = False


@dataclass
class EmailDraftBatchOutputModel:
    drafts: list[dict] = field(default_factory=list)
    scheduled: bool = False
