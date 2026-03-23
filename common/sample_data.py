from __future__ import annotations

SAMPLE_GMAIL_RECORD = {
    "message_id": "msg-001",
    "sender": "alice@example.com",
    "receiver": "bob@example.com",
    "subject": "Project PROJ-123 delay risk",
    "body": "Hi Bob, please review the PROJ-123 report by 2026-03-25. This is urgent because the project is behind schedule.",
    "timestamp": "2026-03-20T08:00:00+00:00",
    "thread_id": "thread-001",
}

SAMPLE_ASANA_RECORD = {
    "task_id": "task-001",
    "task_name": "Review Q2 budget",
    "project": "PROJ-123",
    "assignee": "bob@example.com",
    "project_owner": "finance@example.com",
    "status": "in_progress",
    "due_date": "2026-03-25",
    "description": "Need to review the Q2 budget board packet and confirm final approvals before the deadline.",
    "permalink_url": "https://app.asana.com/0/123456789/987654321/f",
    "created_at": "2026-03-20T09:00:00+00:00",
    "updated_at": "2026-03-20T10:00:00+00:00",
}

SAMPLE_RSS_XML = """
<rss><channel>
  <item>
    <title>Market trend affects customer renewal</title>
    <description>Research suggests rising churn risk in the enterprise segment.</description>
    <link>https://example.com/news/1</link>
    <pubDate>2026-03-20T11:00:00+00:00</pubDate>
  </item>
</channel></rss>
"""

SAMPLE_HUBSPOT_RECORD = {
    "contact_id": "contact-001",
    "contact_name": "Carol Chen",
    "company": "Acme Corp",
    "deal_id": "deal-001",
    "deal_stage": "renewal_risk",
    "deal_value": "USD 50000",
    "activity_type": "complaint_call",
    "timestamp": "2026-03-20T12:00:00+00:00",
    "owner": "sam@example.com",
}

SAMPLE_OUTLOOK_RECORD = {
    "message_id": "outlook-001",
    "sender": "pm@contoso.com",
    "recipients": ["ops@example.com"],
    "subject": "PROJ-456 review needed",
    "body": "Please review PROJ-456 by 2026-03-26. This migration is urgent and leadership needs an update.",
    "timestamp": "2026-03-20T13:00:00+00:00",
    "conversation_id": "conv-456",
}

SAMPLE_FEISHU_RECORD = {
    "task_id": "feishu-001",
    "task_name": "Finalize launch checklist",
    "project": "FEI-778",
    "assignee": "li@example.com",
    "project_owner": "owner@example.com",
    "status": "in_progress",
    "due_date": "2026-03-23",
    "priority": "high",
    "description": "Need to finalize launch checklist and review blockers before deadline.",
    "created_at": "2026-03-20T08:30:00+00:00",
    "updated_at": "2026-03-20T12:30:00+00:00",
}

SAMPLE_JIRA_RECORD = {
    "issue_id": "OPS-42",
    "summary": "Resolve blocked deployment task",
    "project_key": "OPS",
    "assignee": "dev@example.com",
    "reporter": "lead@example.com",
    "status": "blocked",
    "due_date": "2026-03-24",
    "issue_type": "Task",
    "description": "Follow up on OPS-42 deployment task. Deadline is 2026-03-24 and team needs review.",
    "created_at": "2026-03-20T09:15:00+00:00",
    "updated_at": "2026-03-20T14:45:00+00:00",
}

SAMPLE_GOOGLE_DRIVE_RECORD = {
    "file_id": "drive-001",
    "file_name": "quarterly-plan",
    "text": "Google Drive planning doc for PROJ-123 and Acme Corp renewal.",
    "mime_type": "application/vnd.google-apps.document",
    "modified_time": "2026-03-20T13:00:00+00:00",
    "owner": "planner@example.com",
    "web_view_link": "https://drive.google.com/file/d/drive-001/view",
}
