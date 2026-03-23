from typing import List
from ..models.reasoning_models import RiskIndicator

class RiskRadarFormatter:
    """风险雷达输出格式化"""
    
    def format_for_display(self, risks: List[RiskIndicator]) -> dict:
        """格式化用于前端展示"""
        
        # 按风险等级分组
        by_level = {
            "high": [],
            "medium": [],
            "low": []
        }
        
        for risk in risks:
            by_level[risk.level].append(risk)
        
        # 按类型分组
        by_type = {}
        for risk in risks:
            if risk.risk_type not in by_type:
                by_type[risk.risk_type] = []
            by_type[risk.risk_type].append(risk)
        
        return {
            "total_risks": len(risks),
            "high_risk_count": len(by_level["high"]),
            "medium_risk_count": len(by_level["medium"]),
            "low_risk_count": len(by_level["low"]),
            "by_type": {
                risk_type: len(risks)
                for risk_type, risks in by_type.items()
            },
            "risks": [
                {
                    "id": r.risk_id,
                    "type": r.risk_type,
                    "level": r.level,
                    "score": r.score,
                    "description": r.description,
                    "related": r.related_entities[:3],
                    "detected_at": r.detected_at.isoformat()
                }
                for r in risks
            ],
            "radar_chart_data": self._generate_radar_data(by_type)
        }
    
    def _generate_radar_data(self, by_type: dict) -> dict:
        """生成雷达图数据"""
        categories = list(by_type.keys())
        series = [
            {
                "name": "风险分布",
                "value": [len(risks) for risks in by_type.values()]
            }
        ]
        
        return {
            "categories": categories,
            "series": series
        }
    
    def format_for_email(self, risks: List[RiskIndicator]) -> str:
        """格式化为邮件内容"""
        if not risks:
            return "✅ 暂无风险"
            
        lines = ["🚨 **风险雷达简报**", ""]
        
        for level in ["high", "medium", "low"]:
            level_risks = [r for r in risks if r.level == level]
            if level_risks:
                lines.append(f"**{level.upper()}风险 ({len(level_risks)})**")
                for risk in level_risks[:3]:  # 每种类型最多显示3个
                    lines.append(f"- [{risk.risk_type}] {risk.description}")
                lines.append("")
        
        return "\n".join(lines)