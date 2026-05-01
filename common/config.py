"""Environment-backed configuration objects shared across the layered architecture."""

from __future__ import annotations

import os
from dataclasses import dataclass

from common.runtime_env import load_runtime_environment

load_runtime_environment()


def _env_bool(name: str, default: bool) -> bool:
    """Parse a permissive boolean environment variable with a stable default."""
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    """Parse an integer environment variable and fall back on invalid values."""
    value = os.getenv(name)
    if value is None:
        return default
    try:
        return int(value)
    except ValueError:
        return default


def _env_list(name: str) -> list[str]:
    """Parse a comma/newline separated environment variable into clean items."""
    value = os.getenv(name)
    if not value:
        return []
    normalized = value.replace("\r", "\n").replace(",", "\n")
    return [item.strip() for item in normalized.split("\n") if item.strip()]


@dataclass(frozen=True)
class GoogleDriveSettings:
    client_secret_file: str | None
    token_file: str | None
    folder_name: str | None
    shared_drive_id: str | None
    page_size: int
    max_content_chars: int
    include_shared_drives: bool

    @property
    def is_configured(self) -> bool:
        return bool(self.client_secret_file and self.token_file)


@dataclass(frozen=True)
class RuntimeSettings:
    data_dir: str
    redis_url: str | None
    prefer_redis: bool


@dataclass(frozen=True)
class GmailSettings:
    client_secret_file: str | None
    token_file: str | None
    query: str
    max_results: int

    @property
    def is_configured(self) -> bool:
        return bool(self.client_secret_file and self.token_file)


@dataclass(frozen=True)
class AsanaSettings:
    access_token: str | None
    project_gid: str | None
    max_results: int
    request_timeout_seconds: int
    project_name: str | None = None

    @property
    def is_configured(self) -> bool:
        return bool(self.access_token and self.project_gid)


@dataclass(frozen=True)
class GmailAutoTodoSettings:
    enabled: bool
    interval_minutes: int
    query: str
    max_results: int
    assignee: str | None
    database_path: str
    ignore_ttl_hours: int


@dataclass(frozen=True)
class GmailAutoReplySettings:
    enabled: bool
    interval_minutes: int
    query: str
    max_results: int


@dataclass(frozen=True)
class ExecutiveMemorySettings:
    query: str
    max_results: int


@dataclass(frozen=True)
class RSSSettings:
    feed_urls: list[str]
    request_timeout_seconds: int

    @property
    def is_configured(self) -> bool:
        return bool(self.feed_urls)


@dataclass(frozen=True)
class QwenSettings:
    api_key: str | None
    model: str
    timeout_seconds: int
    enabled: bool

    @property
    def is_enabled(self) -> bool:
        return self.enabled and bool(self.api_key)


@dataclass(frozen=True)
class InputLayerSettings:
    database_url: str
    redis_url: str | None
    event_stream: str
    sync_interval_seconds: int
    initial_backfill_days: int
    dedupe_window_minutes: int
    max_requests_per_minute: int
    retry_max_attempts: int
    retry_backoff_factor: int
    auth_validation_ttl_seconds: int
    gmail_token_refresh_margin_seconds: int
    auth_validate_remote: bool
    debug: bool


@dataclass(frozen=True)
class PerceptionLayerSettings:
    input_redis_url: str | None
    output_redis_url: str | None
    input_stream: str
    output_stream: str
    consumer_group: str
    consumer_name: str
    batch_size: int
    max_workers: int
    stream_block_ms: int
    debug: bool
    custom_entities_path: str
    fasttext_model_path: str
    spacy_en_model: str
    spacy_zh_model: str
    embedding_model_name: str
    embedding_cache_dir: str
    auto_prepare_models: bool
    require_formal_models: bool


@dataclass(frozen=True)
class MemoryLayerSettings:
    input_redis_url: str | None
    redis_url: str | None
    input_stream: str
    consumer_group: str
    consumer_name: str
    vector_store_path: str
    graph_store_path: str
    document_store_path: str
    cache_ttl_seconds: int
    api_host: str
    api_port: int
    batch_size: int


@dataclass(frozen=True)
class ReasoningLayerSettings:
    redis_url: str | None
    memory_api_url: str
    api_host: str
    api_port: int
    event_poll_interval_seconds: int
    schedule_interval_minutes: int
    feedback_dir: str
    scheduler_timezone: str


@dataclass(frozen=True)
class EmailSettings:
    smtp_host: str
    smtp_port: int
    smtp_username: str | None
    smtp_password: str | None
    smtp_use_tls: bool
    smtp_timeout_seconds: int
    default_from_address: str
    delivery_mode: str


@dataclass(frozen=True)
class OutputLayerSettings:
    redis_url: str | None
    api_host: str
    api_port: int
    websocket_path: str
    frontend_origin: str
    memory_api_url: str
    memory_api_timeout_seconds: int
    reasoning_api_url: str
    reasoning_api_timeout_seconds: int
    feedback_store_path: str
    notification_store_path: str
    database_path: str
    jwt_secret: str
    jwt_expiration_minutes: int
    auth_required: bool
    slack_webhook_url: str | None
    teams_webhook_url: str | None
    default_notification_email: str | None
    default_delivery_channels: list[str]


def load_runtime_settings() -> RuntimeSettings:
    """Load process-level settings that affect the shared runtime helpers."""
    from common.runtime_env import platform_default_data_dir

    data_dir = os.getenv("APP_DATA_DIR")
    if not data_dir:
        packaged_data_dir = platform_default_data_dir()
        data_dir = str(packaged_data_dir) if packaged_data_dir is not None else "data"
    return RuntimeSettings(
        data_dir=data_dir,
        redis_url=os.getenv("REDIS_URL") or os.getenv("INPUT_REDIS_URL") or os.getenv("OUTPUT_REDIS_URL"),
        prefer_redis=_env_bool("PREFER_REDIS", True),
    )


def load_google_drive_settings() -> GoogleDriveSettings:
    """Load Google Drive OAuth settings, defaulting to the shared Gmail OAuth files."""
    return GoogleDriveSettings(
        client_secret_file=os.getenv("GOOGLE_DRIVE_CLIENT_SECRET_FILE", os.getenv("GMAIL_CLIENT_SECRET_FILE")),
        token_file=os.getenv("GOOGLE_DRIVE_TOKEN_FILE", os.getenv("GMAIL_TOKEN_FILE")),
        folder_name=os.getenv("GOOGLE_DRIVE_FOLDER_NAME"),
        shared_drive_id=os.getenv("GOOGLE_DRIVE_SHARED_DRIVE_ID"),
        page_size=_env_int("GOOGLE_DRIVE_PAGE_SIZE", 100),
        max_content_chars=_env_int("GOOGLE_DRIVE_MAX_CONTENT_CHARS", 12000),
        include_shared_drives=_env_bool("GOOGLE_DRIVE_INCLUDE_SHARED_DRIVES", True),
    )


def load_gmail_settings() -> GmailSettings:
    """Load Gmail connector settings from environment variables."""
    return GmailSettings(
        client_secret_file=os.getenv("GMAIL_CLIENT_SECRET_FILE"),
        token_file=os.getenv("GMAIL_TOKEN_FILE"),
        query=os.getenv("GMAIL_QUERY", "in:inbox category:primary"),
        max_results=_env_int("GMAIL_MAX_RESULTS", 20),
    )


def load_asana_settings() -> AsanaSettings:
    """Load Asana connector settings from environment variables."""
    return AsanaSettings(
        access_token=os.getenv("ASANA_ACCESS_TOKEN"),
        project_gid=os.getenv("ASANA_PROJECT_GID"),
        max_results=_env_int("ASANA_MAX_RESULTS", 50),
        request_timeout_seconds=_env_int("ASANA_REQUEST_TIMEOUT_SECONDS", 30),
        project_name=None,
    )


def load_gmail_auto_todo_asana_settings() -> AsanaSettings:
    """Load Asana settings for Gmail auto-todo using the required project name."""
    explicit_project_name = os.getenv("GMAIL_AUTO_TODO_ASANA_PROJECT_NAME") or None
    return AsanaSettings(
        access_token=os.getenv("ASANA_ACCESS_TOKEN"),
        project_gid=None,
        max_results=_env_int("ASANA_MAX_RESULTS", 50),
        request_timeout_seconds=_env_int("ASANA_REQUEST_TIMEOUT_SECONDS", 30),
        project_name=explicit_project_name,
    )


def load_gmail_auto_todo_settings() -> GmailAutoTodoSettings:
    """Load the Gmail unread-to-Asana automation settings."""
    data_dir = os.getenv("APP_DATA_DIR", "data")
    return GmailAutoTodoSettings(
        enabled=_env_bool("GMAIL_AUTO_TODO_ENABLED", True), # Default to enabled for easier testing, but can be turned off with GMAIL_AUTO_TODO_ENABLED=false
        interval_minutes=max(1, _env_int("GMAIL_AUTO_TODO_INTERVAL_MINUTES", 30)),
        query=os.getenv("GMAIL_AUTO_TODO_QUERY", "in:inbox category:primary is:unread"),
        max_results=max(1, _env_int("GMAIL_AUTO_TODO_MAX_RESULTS", 20)),
        assignee=os.getenv("GMAIL_AUTO_TODO_ASSIGNEE") or None,
        database_path=os.getenv("GMAIL_AUTO_TODO_DATABASE_PATH", os.path.join(data_dir, "gmail_auto_todo.db")),
        ignore_ttl_hours=max(1, _env_int("GMAIL_AUTO_TODO_IGNORE_TTL_HOURS", 24)),
    )


def load_gmail_auto_reply_settings() -> GmailAutoReplySettings:
    """Load the Gmail unread reply-draft automation settings."""
    return GmailAutoReplySettings(
        enabled=_env_bool("GMAIL_AUTO_REPLY_ENABLED", False),
        interval_minutes=max(1, _env_int("GMAIL_AUTO_REPLY_INTERVAL_MINUTES", 30)),
        query=os.getenv("GMAIL_AUTO_REPLY_QUERY", "in:inbox category:primary is:unread"),
        max_results=max(1, _env_int("GMAIL_AUTO_REPLY_MAX_RESULTS", 20)),
    )


def load_executive_memory_settings() -> ExecutiveMemorySettings:
    """Load Gmail scan settings for the user-facing executive/contact memory."""
    return ExecutiveMemorySettings(
        query=os.getenv("EXECUTIVE_MEMORY_GMAIL_QUERY", "in:inbox category:primary"),
        max_results=max(1, _env_int("EXECUTIVE_MEMORY_GMAIL_MAX_RESULTS", 100)),
    )


@dataclass(frozen=True)
class GmailAutoDocSettings:
    enabled: bool
    interval_minutes: int
    query: str
    max_results: int
    draft_folder_id: str | None
    database_path: str


def load_gmail_auto_doc_settings() -> GmailAutoDocSettings:
    """Load the Gmail document auto-generate settings."""
    data_dir = os.getenv("APP_DATA_DIR", "data")
    return GmailAutoDocSettings(
        enabled=_env_bool("GMAIL_AUTO_DOC_ENABLED", False),
        interval_minutes=max(1, _env_int("GMAIL_AUTO_DOC_INTERVAL_MINUTES", 30)),
        query=os.getenv("GMAIL_AUTO_DOC_QUERY", "in:inbox category:primary is:unread"),
        max_results=max(1, _env_int("GMAIL_AUTO_DOC_MAX_RESULTS", 10)),
        draft_folder_id=os.getenv("GMAIL_AUTO_DOC_DRAFT_FOLDER_ID"),
        database_path=os.getenv("GMAIL_AUTO_DOC_DATABASE_PATH", os.path.join(data_dir, "gmail_auto_doc.db")),
    )


def load_rss_settings() -> RSSSettings:
    """Load RSS connector settings from environment variables."""
    return RSSSettings(
        feed_urls=_env_list("RSS_FEED_URLS"),
        request_timeout_seconds=_env_int("RSS_REQUEST_TIMEOUT_SECONDS", 15),
    )


def load_qwen_settings() -> QwenSettings:
    """Load the optional Qwen configuration used by the reasoning layer."""
    return QwenSettings(
        api_key=os.getenv("DASHSCOPE_API_KEY"),
        model=os.getenv("DASHSCOPE_MODEL", "qwen-plus"),
        timeout_seconds=_env_int("DASHSCOPE_TIMEOUT_SECONDS", 30),
        enabled=_env_bool("ENABLE_QWEN", True),
    )


def load_input_layer_settings() -> InputLayerSettings:
    """Load input-layer settings for auth, fetch, sync, and event publication."""
    return InputLayerSettings(
        database_url=os.getenv("DATABASE_URL", "sqlite:///data/input_layer.db"),
        redis_url=os.getenv("REDIS_URL"),
        event_stream=os.getenv("INPUT_EVENT_STREAM", "stream:organizational_events"),
        sync_interval_seconds=_env_int("SYNC_INTERVAL_SECONDS", 300),
        initial_backfill_days=_env_int("INITIAL_BACKFILL_DAYS", 30),
        dedupe_window_minutes=_env_int("DEDUP_WINDOW_MINUTES", 60),
        max_requests_per_minute=_env_int("MAX_REQUESTS_PER_MINUTE", 100),
        retry_max_attempts=_env_int("RETRY_MAX_ATTEMPTS", 3),
        retry_backoff_factor=_env_int("RETRY_BACKOFF_FACTOR", 2),
        auth_validation_ttl_seconds=_env_int("AUTH_VALIDATION_TTL_SECONDS", 3600),
        gmail_token_refresh_margin_seconds=_env_int("GMAIL_TOKEN_REFRESH_MARGIN_SECONDS", 300),
        auth_validate_remote=_env_bool("AUTH_VALIDATE_REMOTE", True),
        debug=_env_bool("DEBUG", False),
    )


def load_perception_layer_settings() -> PerceptionLayerSettings:
    """Load perception-layer settings for model bootstrap and stream processing."""
    return PerceptionLayerSettings(
        input_redis_url=os.getenv("INPUT_REDIS_URL", os.getenv("REDIS_URL")),
        output_redis_url=os.getenv("OUTPUT_REDIS_URL", os.getenv("REDIS_URL")),
        input_stream=os.getenv("INPUT_REDIS_STREAM", "stream:organizational_events"),
        output_stream=os.getenv("OUTPUT_REDIS_STREAM", "stream:perceived_objects"),
        consumer_group=os.getenv("INPUT_CONSUMER_GROUP", "perception_layer"),
        consumer_name=os.getenv("INPUT_CONSUMER_NAME", "worker_1"),
        batch_size=_env_int("BATCH_SIZE", 10),
        max_workers=_env_int("MAX_WORKERS", 4),
        stream_block_ms=_env_int("PERCEPTION_STREAM_BLOCK_MS", 200),
        debug=_env_bool("DEBUG", False),
        custom_entities_path=os.getenv("CUSTOM_ENTITIES_PATH", "perception_layer/data/custom_entities.txt"),
        fasttext_model_path=os.getenv("FASTTEXT_MODEL_PATH", "perception_layer/data/fasttext/lid.176.bin"),
        spacy_en_model=os.getenv("SPACY_EN_MODEL", "en_core_web_sm"),
        spacy_zh_model=os.getenv("SPACY_ZH_MODEL", "zh_core_web_sm"),
        embedding_model_name=os.getenv("EMBEDDING_MODEL_NAME", "all-MiniLM-L6-v2"),
        embedding_cache_dir=os.getenv("EMBEDDING_CACHE_DIR", "perception_layer/data/models"),
        auto_prepare_models=_env_bool("PERCEPTION_AUTO_PREPARE_MODELS", True),
        require_formal_models=_env_bool("PERCEPTION_REQUIRE_FORMAL_MODELS", True),
    )


def load_memory_layer_settings() -> MemoryLayerSettings:
    return MemoryLayerSettings(
        input_redis_url=os.getenv("INPUT_REDIS_URL", os.getenv("REDIS_URL")),
        redis_url=os.getenv("REDIS_URL"),
        input_stream=os.getenv("INPUT_REDIS_STREAM", "stream:perceived_objects"),
        consumer_group=os.getenv("INPUT_CONSUMER_GROUP", "memory_layer"),
        consumer_name=os.getenv("INPUT_CONSUMER_NAME", "writer_1"),
        vector_store_path=os.getenv("VECTOR_STORE_PATH", "data/chromadb"),
        graph_store_path=os.getenv("GRAPH_STORE_PATH", "data/graph.json"),
        document_store_path=os.getenv("DOCUMENT_STORE_PATH", "data/memory.db"),
        cache_ttl_seconds=_env_int("CACHE_TTL_SECONDS", 300),
        api_host=os.getenv("API_HOST", "127.0.0.1"),
        api_port=_env_int("API_PORT", 8000),
        batch_size=_env_int("BATCH_SIZE", 20),
    )


def load_reasoning_layer_settings() -> ReasoningLayerSettings:
    return ReasoningLayerSettings(
        redis_url=os.getenv("REDIS_URL"),
        memory_api_url=os.getenv("MEMORY_API_URL", "http://127.0.0.1:8000"),
        api_host=os.getenv("API_HOST", "127.0.0.1"),
        api_port=_env_int("API_PORT", 8001),
        event_poll_interval_seconds=_env_int("EVENT_POLL_INTERVAL_SECONDS", 2),
        schedule_interval_minutes=_env_int("SCHEDULE_INTERVAL_MINUTES", 60),
        feedback_dir=os.getenv("FEEDBACK_DIR", "data/feedback"),
        scheduler_timezone=os.getenv("SCHEDULER_TIMEZONE", "UTC"),
    )


def load_email_settings() -> EmailSettings:
    return EmailSettings(
        smtp_host=os.getenv("SMTP_HOST", "localhost"),
        smtp_port=_env_int("SMTP_PORT", 25),
        smtp_username=os.getenv("SMTP_USERNAME"),
        smtp_password=os.getenv("SMTP_PASSWORD"),
        smtp_use_tls=_env_bool("SMTP_USE_TLS", False),
        smtp_timeout_seconds=_env_int("SMTP_TIMEOUT_SECONDS", 10),
        default_from_address=os.getenv("DEFAULT_FROM_ADDRESS", "system@agent-analysis.local"),
        delivery_mode=os.getenv("EMAIL_DELIVERY_MODE", "smtp" if os.getenv("SMTP_HOST") else "simulated_send"),
    )


def load_output_layer_settings() -> OutputLayerSettings:
    return OutputLayerSettings(
        redis_url=os.getenv("REDIS_URL"),
        api_host=os.getenv("API_HOST", "127.0.0.1"),
        api_port=_env_int("API_PORT", 8002),
        websocket_path=os.getenv("WEBSOCKET_PATH", "/ws"),
        frontend_origin=os.getenv("FRONTEND_ORIGIN", "http://127.0.0.1:3000"),
        memory_api_url=os.getenv("MEMORY_API_URL", "http://127.0.0.1:8000"),
        memory_api_timeout_seconds=_env_int("MEMORY_API_TIMEOUT_SECONDS", 15),
        reasoning_api_url=os.getenv("REASONING_API_URL", "http://127.0.0.1:8001"),
        reasoning_api_timeout_seconds=_env_int("REASONING_API_TIMEOUT_SECONDS", 15),
        feedback_store_path=os.getenv("FEEDBACK_STORE_PATH", "data/output_feedback.json"),
        notification_store_path=os.getenv("NOTIFICATION_STORE_PATH", "data/output_notifications.json"),
        database_path=os.getenv("OUTPUT_DATABASE_PATH", "data/output_layer.db"),
        jwt_secret=os.getenv("OUTPUT_JWT_SECRET", "output-layer-dev-secret"),
        jwt_expiration_minutes=_env_int("OUTPUT_JWT_EXPIRATION_MINUTES", 1440),
        auth_required=_env_bool("OUTPUT_AUTH_REQUIRED", False),
        slack_webhook_url=os.getenv("SLACK_WEBHOOK_URL"),
        teams_webhook_url=os.getenv("TEAMS_WEBHOOK_URL"),
        default_notification_email=os.getenv("DEFAULT_NOTIFICATION_EMAIL"),
        default_delivery_channels=_env_list("DEFAULT_DELIVERY_CHANNELS"),
    )
