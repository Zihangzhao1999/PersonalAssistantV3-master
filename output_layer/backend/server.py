"""HTTP, FastAPI, and WebSocket entrypoints for the output layer."""

from __future__ import annotations

import asyncio
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from common.config import load_output_layer_settings
from common.http import read_json_request, write_json_response, write_text_response
from output_layer.backend.api.auth import authenticate, bearer_token_from_headers, issue_token
from output_layer.backend.api.search import search_memory
from output_layer.backend.auto_todo_tasks import AutoTodoTaskViewError, AutoTodoTaskViewService
from output_layer.backend.distributors.websocket_manager import WebSocketManager
from output_layer.backend.feedback.collector import FeedbackCollector
from output_layer.backend.memory_client import MemoryClientError, MemorySearchClient
from output_layer.backend.reasoning_client import ReasoningClient, ReasoningClientError
from output_layer.backend.service import OutputCollectorService

try:
    from fastapi import FastAPI, HTTPException, Request as FastAPIRequest, WebSocket, WebSocketDisconnect
    from fastapi.middleware.cors import CORSMiddleware
except Exception:  # pragma: no cover - optional runtime dependency
    FastAPI = None
    HTTPException = Exception
    FastAPIRequest = None
    WebSocket = None
    WebSocketDisconnect = Exception
    CORSMiddleware = None


STATIC_DIR = Path(__file__).resolve().parent / "static"


def _auth_from_headers(headers) -> dict:
    """Resolve bearer-token authentication from a header collection."""
    token = bearer_token_from_headers(headers)
    return authenticate(token)


def _search_or_raise(search_backend, keywords: list[str] | None) -> dict:
    return search_memory(search_backend, keywords)


def _query_flag(parsed_query: str, key: str) -> bool:
    value = parse_qs(parsed_query).get(key, ["false"])[0]
    return value.strip().lower() in {"1", "true", "yes", "on"}


def create_handler(
    collector: OutputCollectorService,
    search_backend: object | None = None,
    reasoning_client: ReasoningClient | None = None,
    task_view_service: AutoTodoTaskViewService | None = None,
):
    """Build the standard-library HTTP handler used as the fallback backend runtime."""
    search_backend = search_backend or MemorySearchClient()
    reasoning_client = reasoning_client or ReasoningClient()
    task_view_service = task_view_service or AutoTodoTaskViewService()
    settings = load_output_layer_settings()

    class OutputHandler(BaseHTTPRequestHandler):
        """Serve output-layer APIs when FastAPI is unavailable in the runtime."""

        feedback_collector = FeedbackCollector(
            storage=collector.store.feedback_storage,
            reasoning_client=reasoning_client,
        )

        def _refresh(self):
            """Drain any waiting output messages before serving a synchronous request."""
            collector.refresh_for_request()

        def _auth(self, required: bool = False) -> dict | None:
            """Apply optional authentication based on the configured runtime policy."""
            auth = _auth_from_headers(self.headers)
            if required and settings.auth_required and not auth.get("authenticated"):
                write_json_response(self, {"error": "authentication required"}, HTTPStatus.UNAUTHORIZED)
                return None
            return auth

        def _require_user(self) -> dict | None:
            """Require a fully authenticated user identity for user-specific endpoints."""
            auth = _auth_from_headers(self.headers)
            if not auth.get("authenticated") or not auth.get("user_id"):
                write_json_response(self, {"error": "authenticated user required"}, HTTPStatus.UNAUTHORIZED)
                return None
            return auth

        def do_GET(self):
            """Serve read APIs, static assets, and lightweight fallback HTML pages."""
            self._refresh()
            parsed = urlparse(self.path)
            if parsed.path == "/health":
                write_json_response(self, {"status": "ok", "service": "output_layer"})
                return
            if parsed.path == "/api/risks":
                write_json_response(self, collector.store.get_risks())
                return
            if parsed.path == "/api/tasks":
                try:
                    payload = task_view_service.get_tasks_payload(
                        include_completed=_query_flag(parsed.query, "include_completed")
                    )
                except AutoTodoTaskViewError as exc:
                    write_json_response(self, {"error": str(exc)}, HTTPStatus.SERVICE_UNAVAILABLE)
                    return
                write_json_response(self, payload)
                return
            if parsed.path == "/api/briefings":
                write_json_response(self, collector.store.get_briefings())
                return
            if parsed.path == "/api/email-drafts":
                write_json_response(self, collector.store.get_drafts())
                return
            if parsed.path == "/api/mail-replies":
                write_json_response(self, collector.store.get_mail_replies())
                return
            if parsed.path == "/api/doc-drafts":
                write_json_response(self, collector.store.get_doc_drafts())
                return
            if parsed.path == "/api/doc-drafts/submit" and self.command == "POST":
                self._handle_doc_draft_submit(read_json_request(self))
                return
            if parsed.path.startswith("/api/doc-drafts/"):
                draft_id = parsed.path.split("/api/doc-drafts/", 1)[-1]
                if draft_id:
                    try:
                        write_json_response(self, collector.store.get_doc_draft(draft_id))
                    except KeyError as exc:
                        write_json_response(self, {"error": str(exc)}, HTTPStatus.NOT_FOUND)
                    return
            if parsed.path == "/api/auth/me":
                auth = self._require_user()
                if auth is None:
                    return
                write_json_response(self, {"user": collector.store.get_user_preference(auth["user_id"])})
                return
            if parsed.path == "/api/preferences":
                auth = self._require_user()
                if auth is None:
                    return
                write_json_response(self, {"preference": collector.store.get_user_preference(auth["user_id"])})
                return
            if parsed.path == "/api/feedback":
                auth = self._auth(required=True)
                if auth is None:
                    return
                write_json_response(self, collector.store.get_feedback())
                return
            if parsed.path == "/api/notifications":
                auth = self._auth(required=True)
                if auth is None:
                    return
                write_json_response(self, collector.store.get_notifications())
                return
            if parsed.path == "/api/search":
                query = parse_qs(parsed.query)
                keywords = [query.get("q", [""])[0]] if query.get("q", [""])[0] else None
                try:
                    response = _search_or_raise(search_backend, keywords)
                except MemoryClientError as exc:
                    write_json_response(self, {"error": str(exc)}, HTTPStatus.SERVICE_UNAVAILABLE)
                    return
                write_json_response(self, response)
                return
            file_name = "index.html" if parsed.path in {"/", ""} else parsed.path.lstrip("/")
            file_path = STATIC_DIR / file_name
            if file_path.exists():
                write_text_response(self, file_path.read_text(encoding="utf-8"), content_type="text/html; charset=utf-8")
                return
            write_json_response(self, {"error": "not found"}, HTTPStatus.NOT_FOUND)

        def do_POST(self):
            """Handle login, ask, feedback, draft actions, preferences, and manual distribution."""
            self._refresh()
            payload = read_json_request(self)
            if self.path == "/api/auth/login":
                user_id = payload.get("user_id", "").strip()
                password = payload.get("password", "").strip()
                if not user_id or not password:
                    write_json_response(self, {"error": "user_id and password are required"}, HTTPStatus.BAD_REQUEST)
                    return
                try:
                    user = collector.store.login_user(user_id, password, payload.get("email"))
                except ValueError as exc:
                    write_json_response(self, {"error": str(exc)}, HTTPStatus.UNAUTHORIZED)
                    return
                token = issue_token(user.user_id, user.email)
                write_json_response(self, {"token": token, "user": user.to_dict()})
                return
            if self.path == "/api/ask":
                auth = self._auth(required=False) or {}
                question = payload.get("question", "")
                try:
                    answer = reasoning_client.ask(question, auth.get("user_id"))
                except ReasoningClientError as exc:
                    write_json_response(self, {"error": str(exc)}, HTTPStatus.SERVICE_UNAVAILABLE)
                    return
                write_json_response(self, answer)
                return

            if self.path in {
                "/api/email-drafts/approve",
                "/api/email-drafts/send",
                "/api/email-drafts/retry",
                "/api/mail-replies/save",
                "/api/mail-replies/send",
            }:
                auth = self._auth(required=True)
                if auth is None:
                    return
            else:
                auth = self._auth(required=False) or {}

            if self.path == "/api/preferences":
                auth = self._require_user()
                if auth is None:
                    return
                updated = collector.store.update_user_preference(auth["user_id"], payload)
                write_json_response(self, {"preference": updated})
                return
            if self.path == "/api/email-drafts/approve":
                self._handle_draft_action(payload, "approve")
                return
            if self.path == "/api/email-drafts/send":
                self._handle_draft_action(payload, "send")
                return
            if self.path == "/api/email-drafts/retry":
                self._handle_draft_action(payload, "retry")
                return
            if self.path == "/api/mail-replies/save":
                self._handle_mail_reply_save(payload)
                return
            if self.path == "/api/mail-replies/send":
                self._handle_mail_reply_send(payload)
                return
            if self.path == "/api/feedback":
                payload = payload | {"user_id": auth.get("user_id")}
                write_json_response(self, {"feedback": self.feedback_collector.collect(payload)})
                return
            if self.path == "/api/distribute/slack":
                auth = self._require_user()
                if auth is None:
                    return
                webhook_url = collector.store.get_user_preference(auth["user_id"]).get("slack_webhook_url")
                write_json_response(
                    self,
                    {"result": collector.store.send_webhook_notification("slack", payload, webhook_url=webhook_url)},
                )
                return
            if self.path == "/api/distribute/teams":
                auth = self._require_user()
                if auth is None:
                    return
                webhook_url = collector.store.get_user_preference(auth["user_id"]).get("teams_webhook_url")
                write_json_response(
                    self,
                    {"result": collector.store.send_webhook_notification("teams", payload, webhook_url=webhook_url)},
                )
                return
            if self.path == "/api/distribute/mobile":
                auth = self._require_user()
                if auth is None:
                    return
                endpoint = collector.store.get_user_preference(auth["user_id"]).get("mobile_endpoint")
                write_json_response(
                    self,
                    {"result": collector.store.send_webhook_notification("mobile", payload, webhook_url=endpoint)},
                )
                return
            if self.path.startswith("/api/doc-drafts/") and self.path.endswith("/confirm"):
                draft_id = self.path.split("/api/doc-drafts/")[1].replace("/confirm", "")
                self._handle_doc_draft_confirm(draft_id, read_json_request(self))
                return
            if self.path.startswith("/api/doc-drafts/") and self.path.endswith("/reject"):
                draft_id = self.path.split("/api/doc-drafts/")[1].replace("/reject", "")
                self._handle_doc_draft_reject(draft_id)
                return
            write_json_response(self, {"error": "not found"}, HTTPStatus.NOT_FOUND)

        def _handle_draft_action(self, payload: dict, action: str) -> None:
            """Map review actions to the store while keeping HTTP-level error translation local."""
            draft_id = payload.get("draft_id", "")
            if not draft_id:
                write_json_response(self, {"error": "draft_id is required"}, HTTPStatus.BAD_REQUEST)
                return
            try:
                updated = collector.store.update_draft_status(draft_id, action)
            except KeyError as exc:
                write_json_response(self, {"error": str(exc)}, HTTPStatus.NOT_FOUND)
                return
            except ValueError as exc:
                write_json_response(self, {"error": str(exc)}, HTTPStatus.CONFLICT)
                return
            write_json_response(self, {"draft": updated})

        def _handle_mail_reply_save(self, payload: dict) -> None:
            draft_id = payload.get("draft_id", "")
            if not draft_id:
                write_json_response(self, {"error": "draft_id is required"}, HTTPStatus.BAD_REQUEST)
                return
            try:
                updated = collector.store.save_mail_reply_edit(
                    draft_id,
                    str(payload.get("subject", "")),
                    str(payload.get("body", "")),
                )
            except KeyError as exc:
                write_json_response(self, {"error": str(exc)}, HTTPStatus.NOT_FOUND)
                return
            except ValueError as exc:
                write_json_response(self, {"error": str(exc)}, HTTPStatus.CONFLICT)
                return
            write_json_response(self, {"draft": updated})

        def _handle_mail_reply_send(self, payload: dict) -> None:
            draft_id = payload.get("draft_id", "")
            if not draft_id:
                write_json_response(self, {"error": "draft_id is required"}, HTTPStatus.BAD_REQUEST)
                return
            try:
                updated = collector.store.send_mail_reply(draft_id)
            except KeyError as exc:
                write_json_response(self, {"error": str(exc)}, HTTPStatus.NOT_FOUND)
                return
            except ValueError as exc:
                write_json_response(self, {"error": str(exc)}, HTTPStatus.CONFLICT)
                return
            write_json_response(self, {"draft": updated})

        def _handle_doc_draft_confirm(self, draft_id: str, payload: dict) -> None:
            try:
                draft = collector.store.get_doc_draft(draft_id)
            except KeyError as exc:
                write_json_response(self, {"error": str(exc)}, HTTPStatus.NOT_FOUND)
                return

            # Create the actual Drive document
            from common.config import load_gmail_auto_doc_settings, load_google_drive_settings
            from input_layer.connectors.google_drive import GoogleDriveConnector

            doc_settings = load_gmail_auto_doc_settings()
            drive_settings = load_google_drive_settings()

            title = f"解决方案: {draft.get('email_ref', {}).get('subject', '无标题')[:100]}"
            content = draft.get("generated_content", "")
            folder_id = doc_settings.draft_folder_id

            try:
                drive_connector = GoogleDriveConnector(
                    client_secret_file=drive_settings.client_secret_file,
                    token_file=drive_settings.token_file,
                    folder_name=drive_settings.folder_name,
                )
                drive_result = drive_connector.create_document(title, content, folder_id)
            except Exception as exc:
                write_json_response(self, {"error": f"Failed to create Drive document: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)
                return

            # Now confirm with the real result
            confirmed = collector.store.confirm_doc_draft(draft_id, {
                "drive_file_id": drive_result.get("id", ""),
                "drive_file_link": drive_result.get("web_view_link", ""),
            })
            write_json_response(self, confirmed)

        def _handle_doc_draft_submit(self, payload: dict) -> None:
            try:
                collector.store.add_doc_draft(payload)
            except Exception as exc:
                write_json_response(self, {"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            write_json_response(self, {"status": "submitted", "id": payload.get("id")})

        def _handle_doc_draft_reject(self, draft_id: str) -> None:
            try:
                collector.store.reject_doc_draft(draft_id)
            except KeyError as exc:
                write_json_response(self, {"error": str(exc)}, HTTPStatus.NOT_FOUND)
                return
            write_json_response(self, {"status": "rejected", "id": draft_id})

        def log_message(self, format, *args):
            return

    return OutputHandler


def run_server(
    host: str = "127.0.0.1",
    port: int = 8002,
    collector: OutputCollectorService | None = None,
    search_backend: object | None = None,
):
    """Run the fallback standard-library HTTP server for constrained environments."""
    collector = collector or OutputCollectorService()
    collector.start_background()
    search_backend = search_backend or MemorySearchClient()
    server = ThreadingHTTPServer((host, port), create_handler(collector, search_backend))
    server.serve_forever()


def create_fastapi_app(
    collector: OutputCollectorService | None = None,
    search_backend: object | None = None,
    websocket_manager: WebSocketManager | None = None,
    reasoning_client: ReasoningClient | None = None,
    task_view_service: AutoTodoTaskViewService | None = None,
):
    """Create the formal FastAPI application with background consumers and WebSocket support."""
    if FastAPI is None:
        return None
    collector = collector or OutputCollectorService()
    search_backend = search_backend or MemorySearchClient()
    websocket_manager = websocket_manager or WebSocketManager()
    reasoning_client = reasoning_client or ReasoningClient()
    task_view_service = task_view_service or AutoTodoTaskViewService()
    feedback_collector = FeedbackCollector(
        storage=collector.store.feedback_storage,
        reasoning_client=reasoning_client,
    )
    settings = load_output_layer_settings()
    app = FastAPI(title="Output Layer API")
    if CORSMiddleware is not None:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=[settings.frontend_origin, "http://127.0.0.1:3000", "http://localhost:3000"],
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    def require_auth(request: FastAPIRequest) -> dict:
        """Apply optional JWT validation according to the runtime setting."""
        auth = _auth_from_headers(request.headers)
        if settings.auth_required and not auth.get("authenticated"):
            raise HTTPException(status_code=401, detail="authentication required")
        return auth

    def require_user(request: FastAPIRequest) -> dict:
        """Require a logged-in user for endpoints that mutate user-specific state."""
        auth = _auth_from_headers(request.headers)
        if not auth.get("authenticated") or not auth.get("user_id"):
            raise HTTPException(status_code=401, detail="authenticated user required")
        return auth

    @app.on_event("startup")
    async def startup_event():
        collector.start_background()

    @app.on_event("shutdown")
    async def shutdown_event():
        collector.stop_background()

    @app.get("/health")
    def health():
        collector.refresh_for_request()
        return {"status": "ok", "service": "output_layer"}

    @app.get("/api/risks")
    def risks():
        collector.refresh_for_request()
        return collector.store.get_risks()

    @app.get("/api/tasks")
    def tasks(include_completed: bool = False):
        collector.refresh_for_request()
        try:
            return task_view_service.get_tasks_payload(include_completed=include_completed)
        except AutoTodoTaskViewError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.get("/api/briefings")
    def briefings():
        collector.refresh_for_request()
        return collector.store.get_briefings()

    @app.get("/api/email-drafts")
    def drafts():
        collector.refresh_for_request()
        return collector.store.get_drafts()

    @app.get("/api/mail-replies")
    def mail_replies():
        collector.refresh_for_request()
        return collector.store.get_mail_replies()

    @app.get("/api/doc-drafts")
    def doc_drafts():
        collector.refresh_for_request()
        return collector.store.get_doc_drafts()

    @app.post("/api/doc-drafts/submit")
    def submit_doc_draft(payload: dict):
        collector.refresh_for_request()
        collector.store.add_doc_draft(payload)
        return {"status": "submitted", "id": payload.get("id")}

    @app.get("/api/doc-drafts/{draft_id}")
    def doc_draft(draft_id: str):
        collector.refresh_for_request()
        try:
            return collector.store.get_doc_draft(draft_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @app.post("/api/doc-drafts/{draft_id}/confirm")
    def confirm_doc_draft(draft_id: str, payload: dict):
        collector.refresh_for_request()
        try:
            draft = collector.store.get_doc_draft(draft_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

        from common.config import load_gmail_auto_doc_settings, load_google_drive_settings
        from input_layer.connectors.google_drive import GoogleDriveConnector

        doc_settings = load_gmail_auto_doc_settings()
        drive_settings = load_google_drive_settings()

        title = f"解决方案: {draft.get('email_ref', {}).get('subject', '无标题')[:100]}"
        content = draft.get("generated_content", "")

        try:
            drive_connector = GoogleDriveConnector(
                client_secret_file=drive_settings.client_secret_file,
                token_file=drive_settings.token_file,
                folder_name=drive_settings.folder_name,
            )
            drive_result = drive_connector.create_document(title, content, doc_settings.draft_folder_id)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Failed to create Drive document: {exc}")

        return collector.store.confirm_doc_draft(draft_id, {
            "drive_file_id": drive_result.get("id", ""),
            "drive_file_link": drive_result.get("web_view_link", ""),
        })

    @app.post("/api/doc-drafts/{draft_id}/reject")
    def reject_doc_draft(draft_id: str):
        collector.refresh_for_request()
        try:
            return collector.store.reject_doc_draft(draft_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @app.get("/api/notifications")
    def notifications(request: FastAPIRequest):
        require_auth(request)
        collector.refresh_for_request()
        return collector.store.get_notifications()

    @app.get("/api/search")
    def search(q: str = ""):
        collector.refresh_for_request()
        keywords = [q] if q else None
        try:
            return _search_or_raise(search_backend, keywords)
        except MemoryClientError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.get("/api/feedback")
    def list_feedback(request: FastAPIRequest):
        require_auth(request)
        return collector.store.get_feedback()

    @app.get("/api/auth/me")
    def me(request: FastAPIRequest):
        auth = require_user(request)
        return {"user": collector.store.get_user_preference(auth["user_id"])}

    @app.get("/api/preferences")
    def get_preferences(request: FastAPIRequest):
        auth = require_user(request)
        return {"preference": collector.store.get_user_preference(auth["user_id"])}

    @app.post("/api/auth/login")
    def login(payload: dict):
        user_id = payload.get("user_id", "").strip()
        password = payload.get("password", "").strip()
        if not user_id or not password:
            raise HTTPException(status_code=400, detail="user_id and password are required")
        try:
            user = collector.store.login_user(user_id, password, payload.get("email"))
        except ValueError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        return {"token": issue_token(user.user_id, user.email), "user": user.to_dict()}

    @app.post("/api/preferences")
    def save_preferences(payload: dict, request: FastAPIRequest):
        auth = require_user(request)
        return {"preference": collector.store.update_user_preference(auth["user_id"], payload)}

    @app.post("/api/ask")
    def ask(payload: dict, request: FastAPIRequest):
        auth = _auth_from_headers(request.headers)
        try:
            return reasoning_client.ask(payload.get("question", ""), auth.get("user_id"))
        except ReasoningClientError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/api/feedback")
    def save_feedback(payload: dict, request: FastAPIRequest):
        auth = require_auth(request)
        enriched = payload | {"user_id": auth["user_id"]}
        return {"feedback": feedback_collector.collect(enriched)}

    @app.post("/api/distribute/slack")
    def distribute_slack(payload: dict, request: FastAPIRequest):
        auth = require_user(request)
        webhook_url = collector.store.get_user_preference(auth["user_id"]).get("slack_webhook_url")
        return {"result": collector.store.send_webhook_notification("slack", payload, webhook_url=webhook_url)}

    @app.post("/api/distribute/teams")
    def distribute_teams(payload: dict, request: FastAPIRequest):
        auth = require_user(request)
        webhook_url = collector.store.get_user_preference(auth["user_id"]).get("teams_webhook_url")
        return {"result": collector.store.send_webhook_notification("teams", payload, webhook_url=webhook_url)}

    @app.post("/api/distribute/mobile")
    def distribute_mobile(payload: dict, request: FastAPIRequest):
        auth = require_user(request)
        endpoint = collector.store.get_user_preference(auth["user_id"]).get("mobile_endpoint")
        return {"result": collector.store.send_webhook_notification("mobile", payload, webhook_url=endpoint)}

    @app.post("/api/email-drafts/approve")
    def approve(payload: dict, request: FastAPIRequest):
        require_auth(request)
        draft_id = payload.get("draft_id", "")
        if not draft_id:
            raise HTTPException(status_code=400, detail="draft_id is required")
        try:
            return {"draft": collector.store.update_draft_status(draft_id, "approve")}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/email-drafts/send")
    def send(payload: dict, request: FastAPIRequest):
        require_auth(request)
        draft_id = payload.get("draft_id", "")
        if not draft_id:
            raise HTTPException(status_code=400, detail="draft_id is required")
        try:
            return {"draft": collector.store.update_draft_status(draft_id, "send")}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/email-drafts/retry")
    def retry(payload: dict, request: FastAPIRequest):
        require_auth(request)
        draft_id = payload.get("draft_id", "")
        if not draft_id:
            raise HTTPException(status_code=400, detail="draft_id is required")
        try:
            return {"draft": collector.store.update_draft_status(draft_id, "retry")}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/mail-replies/save")
    def save_mail_reply(payload: dict, request: FastAPIRequest):
        require_auth(request)
        draft_id = payload.get("draft_id", "")
        if not draft_id:
            raise HTTPException(status_code=400, detail="draft_id is required")
        try:
            return {
                "draft": collector.store.save_mail_reply_edit(
                    draft_id,
                    str(payload.get("subject", "")),
                    str(payload.get("body", "")),
                )
            }
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/mail-replies/send")
    def send_mail_reply(payload: dict, request: FastAPIRequest):
        require_auth(request)
        draft_id = payload.get("draft_id", "")
        if not draft_id:
            raise HTTPException(status_code=400, detail="draft_id is required")
        try:
            return {"draft": collector.store.send_mail_reply(draft_id)}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    if WebSocket is not None:

        @app.websocket(settings.websocket_path)
        async def websocket_endpoint(websocket: WebSocket):
            websocket_manager.attach_loop(asyncio.get_running_loop())
            await websocket_manager.connect(websocket)
            try:
                while True:
                    message = await websocket.receive_text()
                    if message.strip().lower() == "ping":
                        await websocket.send_json({"channel": "system", "payload": {"status": "pong"}})
            except WebSocketDisconnect:
                websocket_manager.disconnect(websocket)
            except Exception:
                websocket_manager.disconnect(websocket)

    return app


_WEBSOCKET_MANAGER = WebSocketManager()
_SEARCH_BACKEND = MemorySearchClient()
_COLLECTOR = OutputCollectorService(broadcaster=_WEBSOCKET_MANAGER.broadcast)
_REASONING_CLIENT = ReasoningClient()

app = create_fastapi_app(_COLLECTOR, _SEARCH_BACKEND, _WEBSOCKET_MANAGER, _REASONING_CLIENT)
