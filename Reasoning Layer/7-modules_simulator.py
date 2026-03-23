from typing import List, Dict, Optional
from datetime import datetime, timedelta
import numpy as np
from ..context.retriever import MemoryRetriever

class Simulator:
    """模拟预测器 - 基于历史数据的简单预测"""
    
    def __init__(self):
        self.retriever = MemoryRetriever()
        
    def predict_project_delay(self, project_name: str) -> Dict:
        """预测项目延期概率"""
        # 获取项目相关历史
        events = self.retriever.search_structured(
            keywords=[project_name],
            limit=100
        )
        
        if len(events) < 5:
            return {
                "project": project_name,
                "delay_probability": 0.5,
                "confidence": 0.3,
                "factors": ["数据不足"],
                "estimated_delay_days": None
            }
        
        # 分析历史延期模式
        delay_indicators = 0
        
        # 1. 检查最近的情绪趋势
        recent_events = events[:20]
        sentiments = [e.get('sentiment', {}).get('polarity', 0.5) for e in recent_events]
        
        if sentiments and np.mean(sentiments) < 0.4:
            delay_indicators += 1
            
        # 2. 检查紧急词频率
        urgent_events = 0
        for e in recent_events:
            content = e.get('content_preview', '').lower()
            if any(w in content for w in ['delay', 'behind', 'urgent', '延期', '滞后']):
                urgent_events += 1
                
        if urgent_events > len(recent_events) * 0.3:
            delay_indicators += 1
            
        # 3. 检查截止日期临近
        has_deadline = False
        for e in recent_events:
            content = e.get('content_preview', '')
            if 'deadline' in content.lower() or 'due' in content.lower() or '截止' in content:
                has_deadline = True
                break
                
        if has_deadline:
            delay_indicators += 1
            
        # 计算概率
        probability = 0.3 + (delay_indicators * 0.2)
        probability = min(probability, 0.95)
        
        # 估算延期天数
        if probability > 0.6:
            estimated_days = int(probability * 10)  # 简单估算
        else:
            estimated_days = None
        
        return {
            "project": project_name,
            "delay_probability": round(probability, 2),
            "confidence": round(min(0.5 + len(events) * 0.01, 0.9), 2),
            "factors": [
                "负面情绪增加" if sentiments and np.mean(sentiments) < 0.4 else None,
                "紧急讨论增多" if urgent_events > len(recent_events) * 0.3 else None,
                "截止日期临近" if has_deadline else None
            ],
            "estimated_delay_days": estimated_days
        }
    
    def predict_customer_churn(self, customer_name: str) -> Dict:
        """预测客户流失风险"""
        # 获取客户相关沟通
        events = self.retriever.search_structured(
            keywords=[customer_name],
            limit=100
        )
        
        if len(events) < 5:
            return {
                "customer": customer_name,
                "churn_probability": 0.5,
                "confidence": 0.3,
                "factors": ["沟通数据不足"]
            }
        
        # 分析沟通模式
        recent_events = events[:30]
        
        # 1. 沟通频率趋势
        time_window = 30  # 天
        cutoff = datetime.utcnow() - timedelta(days=time_window)
        
        recent_count = sum(1 for e in recent_events 
                          if datetime.fromisoformat(e['timestamp']) > cutoff)
        
        historical_count = len(events) - recent_count
        
        freq_decline = 0
        if historical_count > 0:
            freq_ratio = recent_count / historical_count
            if freq_ratio < 0.3:  # 沟通大幅减少
                freq_decline = 1
        
        # 2. 情绪趋势
        sentiments = [e.get('sentiment', {}).get('polarity', 0.5) for e in recent_events]
        sentiment_trend = 0
        if sentiments:
            if len(sentiments) >= 2:
                avg_first = np.mean(sentiments[:len(sentiments)//2])
                avg_last = np.mean(sentiments[len(sentiments)//2:])
                if avg_last < avg_first - 0.2:
                    sentiment_trend = 1
        
        # 3. frustration 词频
        frustration_count = 0
        for e in recent_events:
            content = e.get('content_preview', '').lower()
            if any(w in content for w in ['unhappy', 'disappointed', 'cancel', '不满', '取消']):
                frustration_count += 1
                
        frustration_level = min(frustration_count / len(recent_events) * 2, 1)
        
        # 计算概率
        probability = 0.3 + (freq_decline * 0.2) + (sentiment_trend * 0.2) + (frustration_level * 0.3)
        probability = min(probability, 0.95)
        
        return {
            "customer": customer_name,
            "churn_probability": round(probability, 2),
            "confidence": round(min(0.5 + len(events) * 0.01, 0.9), 2),
            "factors": [
                "沟通频率下降" if freq_decline else None,
                "情绪恶化" if sentiment_trend else None,
                f"frustration迹象 ({frustration_count}次)" if frustration_count > 0 else None
            ]
        }
    
    def what_if(self, scenario: str, parameters: Dict) -> Dict:
        """模拟假设场景"""
        scenario = scenario.lower()
        
        if "increase target" in scenario or "提高目标" in scenario:
            return self._simulate_target_increase(parameters)
        elif "competitor" in scenario or "竞争对手" in scenario:
            return self._simulate_competitor(parameters)
        elif "hire" in scenario or "招聘" in scenario or "招人" in scenario:
            return self._simulate_hiring(parameters)
        else:
            return {
                "scenario": scenario,
                "feasible": False,
                "message": "暂不支持此场景模拟"
            }
    
    def _simulate_target_increase(self, params: Dict) -> Dict:
        """模拟目标提高的影响"""
        increase_pct = params.get('increase_percent', 20)
        
        # 简单线性估算
        workload_increase = increase_pct * 0.8  # 工作量增加
        risk_increase = increase_pct * 0.5      # 风险增加
        morale_impact = -increase_pct * 0.3     # 士气影响
        
        return {
            "scenario": f"提高目标 {increase_pct}%",
            "feasible": True,
            "impacts": {
                "workload_increase": f"{workload_increase:.0f}%",
                "risk_increase": f"{risk_increase:.0f}%",
                "morale_impact": f"{morale_impact:.0f}%",
                "estimated_success_rate": max(30, 80 - increase_pct)
            },
            "recommendations": [
                "考虑增加资源",
                "加强进度监控",
                "设置阶段性目标"
            ]
        }
    
    def _simulate_competitor(self, params: Dict) -> Dict:
        """模拟竞争对手影响"""
        competitor_strength = params.get('strength', 'medium')
        
        impact_map = {
            'low': 10,
            'medium': 25,
            'high': 40
        }
        
        impact = impact_map.get(competitor_strength, 20)
        
        return {
            "scenario": f"竞争对手进入 (强度: {competitor_strength})",
            "feasible": True,
            "impacts": {
                "customer_impact": f"{impact}% 潜在流失",
                "price_pressure": f"{impact/2:.0f}% 价格压力",
                "response_time": "需要1-3个月应对"
            },
            "recommendations": [
                "加强客户沟通",
                "突出差异化优势",
                "考虑打包销售策略"
            ]
        }
    
    def _simulate_hiring(self, params: Dict) -> Dict:
        """模拟招聘影响"""
        positions = params.get('positions', 1)
        
        return {
            "scenario": f"招聘 {positions} 个新员工",
            "feasible": True,
            "impacts": {
                "productivity_boost": f"{positions * 15}% (3个月后)",
                "short_term_load": f"{positions * 20}% 培训负担",
                "cost_increase": f"${positions * 10000}/月"
            },
            "recommendations": [
                "提前准备培训材料",
                "分配导师",
                "设定90天目标"
            ]
        }