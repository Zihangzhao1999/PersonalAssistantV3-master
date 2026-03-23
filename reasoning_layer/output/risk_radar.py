from __future__ import annotations

from common.models import RiskIndicator


class RiskRadarFormatter:
    def format_for_display(self, risks: list[RiskIndicator]) -> dict:
        by_type = {}
        by_level = {"high": 0, "medium": 0, "low": 0}
        heatmap = {}
        for risk in risks:
            by_type[risk.risk_type] = by_type.get(risk.risk_type, 0) + 1
            by_level[risk.level] = by_level.get(risk.level, 0) + 1
            row = heatmap.setdefault(risk.risk_type, {"risk_type": risk.risk_type, "high": 0, "medium": 0, "low": 0, "max_score": 0.0})
            row[risk.level] = row.get(risk.level, 0) + 1
            row["max_score"] = max(row["max_score"], risk.score)
        return {
            "total_risks": len(risks),
            "high_risk_count": by_level["high"],
            "medium_risk_count": by_level["medium"],
            "low_risk_count": by_level["low"],
            "by_type": by_type,
            "heatmap_rows": sorted(heatmap.values(), key=lambda item: (-(item["high"] + item["medium"] + item["low"]), item["risk_type"])),
            "risks": [risk.to_dict() for risk in risks],
        }

    def format_for_email(self, risks: list[RiskIndicator]) -> str:
        if not risks:
            return "No active risks."
        lines = ["Risk radar summary", ""]
        for risk in risks:
            lines.append(f"- [{risk.level}] {risk.risk_type}: {risk.description}")
        return "\n".join(lines)
