from __future__ import annotations

from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from common.http import read_json_request, write_json_response
from memory_layer.api.query_service import QueryService
from reasoning_layer.feedback.feedback_store import FeedbackStore
from reasoning_layer.feedback.model_updater import ModelUpdater
from reasoning_layer.context.retriever import MemoryRetriever
from reasoning_layer.modules.qa_engine import QAEngine
from reasoning_layer.modules.simulator import Simulator
from reasoning_layer.modules.summarizer import Summarizer

try:
    from fastapi import FastAPI
except Exception:  # pragma: no cover - optional runtime dependency
    FastAPI = None


@dataclass
class ReasoningAPI: #GET /health; POST /ask; POST /predict; POST /briefing; POST /simulate; POST /feedback; GET /feedback; GET /feedback/summary
    query_service: QueryService = field(default_factory=QueryService)
    feedback_store: FeedbackStore = field(default_factory=FeedbackStore)

    def __post_init__(self):
        retriever = MemoryRetriever(query_service=self.query_service)
        self.qa_engine = QAEngine(retriever)
        self.simulator = Simulator(retriever)
        self.summarizer = Summarizer(retriever)
        self.model_updater = ModelUpdater(self.feedback_store)


def create_handler(api: ReasoningAPI):
    class ReasoningHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/health":
                write_json_response(self, {"status": "ok", "service": "reasoning_layer"})
                return
            if self.path == "/feedback":
                write_json_response(self, {"feedback": api.feedback_store.latest()})
                return
            if self.path == "/feedback/summary":
                api.model_updater.apply_updates()
                write_json_response(self, api.model_updater.summary())
                return
            write_json_response(self, {"error": "not found"}, HTTPStatus.NOT_FOUND)

        def do_POST(self):
            payload = read_json_request(self)
            if self.path == "/ask":
                answer = api.qa_engine.answer(payload.get("question", ""), payload.get("user_id"))
                write_json_response(self, answer.to_dict())
                return
            if self.path == "/predict":
                entity_type = payload.get("entity_type", "")
                entity_name = payload.get("entity_name", "")
                if entity_type == "project":
                    write_json_response(self, api.simulator.predict_project_delay(entity_name))
                    return
                if entity_type == "customer":
                    write_json_response(self, api.simulator.predict_customer_churn(entity_name))
                    return
                write_json_response(self, {"error": "unsupported entity_type"}, HTTPStatus.BAD_REQUEST)
                return
            if self.path == "/briefing":
                briefing = api.summarizer.generate_briefing(payload.get("period", "day"), payload.get("focus"))
                write_json_response(self, briefing.to_dict())
                return
            if self.path == "/simulate":
                result = api.simulator.what_if(payload.get("scenario", ""), payload.get("parameters", {}))
                write_json_response(self, result)
                return
            if self.path == "/feedback":
                record = api.feedback_store.save(payload)
                applied_updates = api.model_updater.apply_updates()
                write_json_response(self, {"feedback": record, "summary": api.model_updater.summary(), "applied_updates": applied_updates})
                return
            write_json_response(self, {"error": "not found"}, HTTPStatus.NOT_FOUND)

        def log_message(self, format, *args):
            return

    return ReasoningHandler


def run_server(host: str = "127.0.0.1", port: int = 8001, api: ReasoningAPI | None = None):
    api = api or ReasoningAPI()
    server = ThreadingHTTPServer((host, port), create_handler(api))
    server.serve_forever()


def create_fastapi_app(api: ReasoningAPI | None = None):
    if FastAPI is None:
        return None
    api = api or ReasoningAPI()
    app = FastAPI(title="Reasoning Layer API")

    @app.get("/health")
    def health():
        return {"status": "ok", "service": "reasoning_layer"}

    @app.get("/feedback")
    def list_feedback():
        return {"feedback": api.feedback_store.latest()}

    @app.get("/feedback/summary")
    def feedback_summary():
        api.model_updater.apply_updates()
        return api.model_updater.summary()

    @app.post("/ask")
    def ask(payload: dict):
        return api.qa_engine.answer(payload.get("question", ""), payload.get("user_id")).to_dict()

    @app.post("/predict")
    def predict(payload: dict):
        entity_type = payload.get("entity_type", "")
        entity_name = payload.get("entity_name", "")
        if entity_type == "project":
            return api.simulator.predict_project_delay(entity_name)
        if entity_type == "customer":
            return api.simulator.predict_customer_churn(entity_name)
        return {"error": "unsupported entity_type"}

    @app.post("/briefing")
    def briefing(payload: dict):
        return api.summarizer.generate_briefing(payload.get("period", "day"), payload.get("focus")).to_dict()

    @app.post("/simulate")
    def simulate(payload: dict):
        return api.simulator.what_if(payload.get("scenario", ""), payload.get("parameters", {}))

    @app.post("/feedback")
    def save_feedback(payload: dict):
        record = api.feedback_store.save(payload)
        applied_updates = api.model_updater.apply_updates()
        return {"feedback": record, "summary": api.model_updater.summary(), "applied_updates": applied_updates}

    return app


app = create_fastapi_app()
