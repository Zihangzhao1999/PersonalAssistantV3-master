from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import Optional, List

from ..modules.qa_engine import QAEngine
from ..modules.simulator import Simulator
from ..modules.summarizer import Summarizer
from ..context.retriever import MemoryRetriever
from ..models.reasoning_models import KnowledgeAnswer, StrategicBriefing

app = FastAPI(title="Reasoning Layer API")

qa_engine = QAEngine()
simulator = Simulator()
summarizer = Summarizer()
retriever = MemoryRetriever()

class QuestionRequest(BaseModel):
    question: str
    user_id: Optional[str] = None

class PredictRequest(BaseModel):
    entity_type: str  # project, customer
    entity_name: str

class BriefingRequest(BaseModel):
    period: str = "day"  # day, week, month
    focus: Optional[List[str]] = None

@app.post("/ask", response_model=KnowledgeAnswer)
async def ask_question(request: QuestionRequest):
    """回答问题"""
    try:
        answer = qa_engine.answer(request.question, request.user_id)
        return answer
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/predict")
async def predict(request: PredictRequest):
    """预测"""
    try:
        if request.entity_type == "project":
            result = simulator.predict_project_delay(request.entity_name)
        elif request.entity_type == "customer":
            result = simulator.predict_customer_churn(request.entity_name)
        else:
            raise HTTPException(status_code=400, detail="Unsupported entity type")
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/briefing", response_model=StrategicBriefing)
async def generate_briefing(request: BriefingRequest):
    """生成简报"""
    try:
        briefing = summarizer.generate_briefing(
            time_period=request.period,
            focus_areas=request.focus
        )
        return briefing
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/simulate")
async def simulate(scenario: str, params: dict):
    """模拟场景"""
    try:
        result = simulator.what_if(scenario, params)
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/health")
async def health():
    return {"status": "ok"}