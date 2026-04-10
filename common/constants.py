from pathlib import Path

from common.config import load_runtime_settings

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / load_runtime_settings().data_dir

STREAM_ORGANIZATIONAL_EVENTS = "stream:organizational_events"
STREAM_PERCEIVED_OBJECTS = "stream:perceived_objects"

CHANNEL_MEMORY_UPDATES = "memory:updates"
CHANNEL_MEMORY_FEEDBACK = "memory:feedback"
CHANNEL_OUTPUT_RISK_RADAR = "output:risk_radar" # 风险雷达输出通道
CHANNEL_OUTPUT_TASKS = "output:tasks" # 任务输出通道
CHANNEL_OUTPUT_BRIEFINGS = "output:briefings" # 战略简报输出通道
CHANNEL_OUTPUT_EMAIL_DRAFTS = "output:email_drafts" # 邮件草稿输出通道

CHANNEL_OUTPUT_MAIL_REPLIES = "output:mail_replies"
CHANNEL_OUTPUT_DOC_DRAFTS = "output:doc_drafts"

SOURCE_CATEGORIES = ("email", "project", "document", "network", "crm")
EMBEDDING_DIMENSIONS = 384
