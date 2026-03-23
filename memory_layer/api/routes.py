from __future__ import annotations

from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from common.http import read_json_request, write_json_response
from common.models import GraphQuery, StructuredQuery, VectorSearchQuery

from memory_layer.api.query_service import QueryService

try:
    from fastapi import FastAPI
except Exception:  # pragma: no cover - optional runtime dependency
    FastAPI = None


def create_handler(query_service: QueryService):
    class MemoryAPIHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/health":
                write_json_response(self, {"status": "ok", "service": "memory_layer"})
                return
            write_json_response(self, {"error": "not found"}, HTTPStatus.NOT_FOUND)

        def do_POST(self):
            payload = read_json_request(self)
            if self.path == "/search/vector":
                query = VectorSearchQuery.from_dict(payload)
                write_json_response(self, query_service.vector_search(query).to_dict())
                return
            if self.path == "/search/graph":
                query = GraphQuery.from_dict(payload)
                write_json_response(self, query_service.graph_query(query).to_dict())
                return
            if self.path == "/search/structured":
                query = StructuredQuery.from_dict(payload)
                write_json_response(self, query_service.structured_query(query).to_dict())
                return
            write_json_response(self, {"error": "not found"}, HTTPStatus.NOT_FOUND)

        def log_message(self, format, *args):
            return

    return MemoryAPIHandler


def run_server(host: str = "127.0.0.1", port: int = 8000, query_service: QueryService | None = None):
    query_service = query_service or QueryService()
    server = ThreadingHTTPServer((host, port), create_handler(query_service))
    server.serve_forever()


def create_fastapi_app(query_service: QueryService | None = None):
    if FastAPI is None:
        return None
    query_service = query_service or QueryService()
    app = FastAPI(title="Memory Layer API")

    @app.get("/health")
    def health():
        return {"status": "ok", "service": "memory_layer"}

    @app.post("/search/vector")
    def vector_search(payload: dict):
        query = VectorSearchQuery.from_dict(payload)
        return query_service.vector_search(query).to_dict()

    @app.post("/search/graph")
    def graph_search(payload: dict):
        query = GraphQuery.from_dict(payload)
        return query_service.graph_query(query).to_dict()

    @app.post("/search/structured")
    def structured_search(payload: dict):
        query = StructuredQuery.from_dict(payload)
        return query_service.structured_query(query).to_dict()

    return app


app = create_fastapi_app()
