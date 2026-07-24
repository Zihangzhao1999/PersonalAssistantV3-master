from __future__ import annotations

import json
from dataclasses import dataclass, field

from reasoning_layer.feedback.model_updater import ModelUpdater
from reasoning_layer.llm.qwen_client import QwenClient, QwenClientError


@dataclass
class LLMAdapter:
    client: QwenClient = field(default_factory=QwenClient.from_settings)

    def is_enabled(self) -> bool:
        return self.client.is_enabled()

    def answer_question(self, question: str, documents: list[dict]) -> str:
        qa_suffix = self._build_suffix("qa")
        sources_text = "\n\n".join(
            f"Source {index + 1} ({doc.get('perception_id', 'unknown')}): {doc.get('content_preview', '')}"
            for index, doc in enumerate(documents)
        )
        messages = [
            {
                "role": "system",
                "content": (
                    "You answer only from the provided enterprise context. "
                    "If the context is insufficient, say so clearly. "
                    "Do not invent facts outside the sources."
                    f"{qa_suffix}"
                ).strip(),
            },
            {
                "role": "user",
                "content": f"Question: {question}\n\nEnterprise context:\n{sources_text}",
            },
        ]
        return self.client.chat(messages)

    def generate_briefing(
        self,
        time_period: str,
        focus_areas: list[str] | None,
        events: list[dict],
        risks: list,
        tasks: list,
    ) -> dict:
        briefing_suffix = self._build_suffix("briefing")
        focus_text = ", ".join(focus_areas or []) or "none"
        event_text = "\n".join(f"- {event.get('content_preview', '')}" for event in events[:10])
        risk_text = "\n".join(f"- {risk.description}" for risk in risks[:5]) or "- none"
        task_text = "\n".join(f"- {task.title}" for task in tasks[:5]) or "- none"
        messages = [
            {
                "role": "system",
                "content": (
                    "You generate concise enterprise briefings. "
                    "Return strict JSON with keys summary and sections. "
                    "sections must be a list of objects with title and content."
                    f"{briefing_suffix}"
                ).strip(),
            },
            {
                "role": "user",
                "content": (
                    f"Time period: {time_period}\n"
                    f"Focus areas: {focus_text}\n\n"
                    f"Recent events:\n{event_text or '- none'}\n\n"
                    f"Detected risks:\n{risk_text}\n\n"
                    f"Detected tasks:\n{task_text}"
                ),
            },
        ]
        return self._chat_json(messages, required_string_fields=["summary"], list_fields=["sections"])

    def generate_document_briefing(self, documents: list[dict]) -> dict:
        """Generate a strategic briefing from the repository origin documents."""
        document_text = "\n\n".join(
            (
                f"{doc.get('title', 'Document')} [{doc.get('path', 'unknown')}]\n"
                f"{str(doc.get('content', '') or 'Document unavailable.')[:3000]}"
            )
            for doc in documents
        )
        messages = [
            {
                "role": "system",
                "content": (
                    "You generate strategic enterprise briefings from product-origin documents. "
                    "Return strict JSON with keys summary and sections. "
                    "sections must be a list of objects with title and content. "
                    "Use exactly these section titles: Origin, Architecture Memory, Carry Forward."
                ).strip(),
            },
            {
                "role": "user",
                "content": (
                    "Analyze the creation and handoff materials below. "
                    "Write a concise executive summary plus the three required sections.\n\n"
                    f"{document_text}"
                ),
            },
        ]
        return self._chat_json(messages, required_string_fields=["summary"], list_fields=["sections"])

    def detect_risks(self, events: list[dict]) -> list[dict]:
        if not events:
            return []
        risk_suffix = self._build_suffix("risks")
        event_text = "\n".join(
            f"- {event.get('perception_id', 'unknown')}: {event.get('content_preview', '')}"
            for event in events[:12]
        )
        payload = self._chat_json(
            [
                {
                    "role": "system",
                    "content": (
                    "You extract enterprise risk signals from recent events. "
                    "Return strict JSON with key risks, a list of objects containing "
                    "risk_type, level, score, description, related_entities, evidence."
                    f"{risk_suffix}"
                    ).strip(),
                },
                {"role": "user", "content": f"Recent events:\n{event_text}"},
            ]
        )
        risks = payload.get("risks", [])
        if not isinstance(risks, list):
            raise QwenClientError("qwen risk payload risks must be a list")
        return [item for item in risks if isinstance(item, dict)]

    def extract_tasks(self, event: dict) -> list[dict]:
        task_suffix = self._build_suffix("tasks")
        payload = self._chat_json(
            [
                {
                    "role": "system",
                    "content": (
                        "You extract tasks from enterprise context. "
                        "Return strict JSON with key tasks, a list of objects containing "
                        "title, description, assignee, priority, due_date, task_type."
                        f"{task_suffix}"
                    ).strip(),
                },
                {
                    "role": "user",
                    "content": (
                        f"Source event id: {event.get('perception_id', 'unknown')}\n"
                        f"Content: {event.get('content_preview', '')}\n"
                        f"Entities: {event.get('entities', [])}"
                    ),
                },
            ]
        )
        tasks = payload.get("tasks", [])
        if not isinstance(tasks, list):
            raise QwenClientError("qwen task payload tasks must be a list")
        return [item for item in tasks if isinstance(item, dict)]

    def simulate(self, mode: str, prompt: str, context: list[dict]) -> dict:
        simulate_suffix = self._build_suffix("simulate")
        context_text = "\n".join(f"- {item.get('content_preview', '')}" for item in context[:10]) or "- none"
        return self._chat_json(
            [
                {
                    "role": "system",
                    "content": (
                        "You perform enterprise simulations and forecasts. "
                        "Return strict JSON object with the requested fields only."
                        f"{simulate_suffix}"
                    ).strip(),
                },
                {
                    "role": "user",
                    "content": f"Mode: {mode}\nRequest: {prompt}\nContext:\n{context_text}",
                },
            ]
        )

    def classify_gmail_for_asana(self, email_record: dict) -> dict:
        payload = self._chat_json(
            [
                {
                    "role": "system",
                    "content": (
                        "You classify unread enterprise emails for an automation that can create Asana tasks. "
                        "Return strict JSON with keys classification, reason, summary, suggested_title, todo_items, due_hint. "
                        "classification must be exactly one of: important_customer_requirement, important_meeting, ignore. "
                        "Only classify as important_customer_requirement when the mail reflects a meaningful customer need or request. "
                        "Only classify as important_meeting when the mail is clearly about an important meeting or invite. "
                        "Do not invent missing dates or todo items. Use an empty string for due_hint when there is no clear date signal."
                    ).strip(),
                },
                {
                    "role": "user",
                    "content": (
                        f"From: {email_record.get('sender', '')}\n"
                        f"To: {email_record.get('receiver', '')}\n"
                        f"Subject: {email_record.get('subject', '')}\n"
                        f"Timestamp: {email_record.get('timestamp', '')}\n"
                        f"Thread ID: {email_record.get('thread_id', '')}\n\n"
                        f"Body:\n{str(email_record.get('body', '') or '')[:6000]}"
                    ),
                },
            ],
            required_string_fields=["classification", "reason", "summary", "suggested_title", "due_hint"],
            list_fields=["todo_items"],
        )
        classification = str(payload.get("classification", "")).strip().lower()
        if classification not in {"important_customer_requirement", "important_meeting", "ignore"}:
            raise QwenClientError(f"qwen payload has unsupported classification: {classification}")
        return payload

    def generate_gmail_reply_draft(self, email_record: dict) -> dict:
        payload = self._chat_json(
            [
                {
                    "role": "system",
                    "content": (
                        "You write professional Gmail reply drafts for unread enterprise emails. "
                        "Return strict JSON with keys subject and body. "
                        "Keep the reply concise, helpful, and review-friendly. "
                        "Do not promise actions that are not explicitly supported by the original email. "
                        "Do not say the email has already been sent. "
                        "Do not include placeholders like [Your Name]."
                    ).strip(),
                },
                {
                    "role": "user",
                    "content": (
                        f"From: {email_record.get('sender', '')}\n"
                        f"To: {email_record.get('receiver', '')}\n"
                        f"Subject: {email_record.get('subject', '')}\n"
                        f"Timestamp: {email_record.get('timestamp', '')}\n\n"
                        f"Body:\n{str(email_record.get('body', '') or '')[:6000]}"
                    ),
                },
            ],
            required_string_fields=["subject", "body"],
        )
        return payload

    def generate_document_draft(self, email_record: dict, matched_docs: list[dict]) -> str:
        """Generate a solution document draft from an email and matched product docs.

        Args:
            email_record: dict with keys sender, subject, body, timestamp
            matched_docs: list of dicts with keys file_name, text, web_view_link

        Returns:
            Markdown-formatted document content string.
        """
        doc_context = "\n\n".join(
            f"=== Document: {doc.get('file_name', 'Unknown')} ===\n{doc.get('text', '')[:3000]}"
            for doc in matched_docs[:3]
        ) or "No relevant product documents found."

        messages = [
            {
                "role": "system",
                "content": (
                    "You generate professional customer solution documents in Chinese Markdown format. "
                    "Use this exact structure:\n"
                    "# 客户需求解决方案\n\n"
                    "## 需求摘要\n"
                    "[Summarize the customer's request clearly]\n\n"
                    "## 相关产品\n"
                    "[List matched products with Drive links]\n\n"
                    "## 解决方案\n"
                    "[Detailed solution based on the matched product docs]\n\n"
                    "## 报价建议（可选）\n"
                    "[Pricing guidance if available from the documents]\n\n"
                    "---\n"
                    "原始邮件: [From] [时间]\n"
                    "参考文档: [Drive link list]\n"
                    "Do not invent information not present in the source documents. "
                    "Keep the solution section detailed and actionable."
                ).strip(),
            },
            {
                "role": "user",
                "content": (
                    f"Customer email:\n"
                    f"From: {email_record.get('sender', '')}\n"
                    f"Subject: {email_record.get('subject', '')}\n"
                    f"Timestamp: {email_record.get('timestamp', '')}\n\n"
                    f"Email body:\n{str(email_record.get('body', '') or '')[:4000]}\n\n"
                    f"Matched product documents:\n{doc_context}"
                ),
            },
        ]
        return self.client.chat(messages)

    def generate_executive_memory_summary(self, executive: dict) -> dict:
        sources = executive.get("sources") or []
        source_text = "\n".join(
            (
                f"- Gmail message {source.get('gmailMessageId', 'unknown')} "
                f"at {source.get('observedAt', 'unknown')}: {source.get('snippet', '')}"
            )
            for source in sources[:8]
        ) or "- No Gmail source snippets are stored yet."
        group_text = ", ".join(group.get("name", "") for group in executive.get("groups", []) if group.get("name")) or "Ungrouped"
        messages = [
            {
                "role": "system",
                "content": (
                    "You summarize relationship memory for one contact. "
                    "Use only the provided Gmail snippets, saved notes, and explicit metadata. "
                    "WeChat is not connected yet; mention it only as unavailable/reserved if relevant. "
                    "Return strict JSON with keys summary and source_types. "
                    "source_types must be a list of strings."
                ).strip(),
            },
            {
                "role": "user",
                "content": (
                    f"Name: {executive.get('name', '')}\n"
                    f"Email: {executive.get('email', '')}\n"
                    f"Company: {executive.get('company', '')}\n"
                    f"Domain: {executive.get('domain', '')}\n"
                    f"Groups: {group_text}\n"
                    f"Last seen: {executive.get('lastSeenAt', '')}\n"
                    f"Saved notes: {executive.get('notes', '')}\n\n"
                    f"Gmail snippets:\n{source_text}"
                ),
            },
        ]
        payload = self._chat_json(messages, required_string_fields=["summary"], list_fields=["source_types"])
        payload["model"] = self.client.model
        return payload

    def _chat_json(self, messages: list[dict[str, str]], required_string_fields: list[str] | None = None, list_fields: list[str] | None = None) -> dict:
        raw = self.client.chat(messages)
        payload = self._parse_json_payload(raw)
        for field_name in required_string_fields or []:
            if not isinstance(payload.get(field_name), str):
                raise QwenClientError(f"qwen payload is missing {field_name}")
        for field_name in list_fields or []:
            if not isinstance(payload.get(field_name, []), list):
                raise QwenClientError(f"qwen payload field {field_name} must be a list")
        return payload

    def _parse_json_payload(self, raw: str) -> dict:
        cleaned = raw.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.strip("`")
            if cleaned.lower().startswith("json"):
                cleaned = cleaned[4:].strip()
        try:
            payload = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise QwenClientError(f"qwen returned invalid json: {exc}") from exc
        if not isinstance(payload, dict):
            raise QwenClientError("qwen payload must be a JSON object")
        return payload

    def _build_suffix(self, section: str) -> str:
        adjustments = ModelUpdater().load_adjustments()
        suffixes = []
        suffixes.extend(adjustments.get("qwen_prompt_suffixes", {}).get("global", []))
        suffixes.extend(adjustments.get("qwen_prompt_suffixes", {}).get(section, []))
        if adjustments.get("source_grounding_required"):
            suffixes.append("When evidence is insufficient, say that the enterprise context is insufficient instead of guessing.")
        return (" " + " ".join(suffixes).strip()) if suffixes else ""
