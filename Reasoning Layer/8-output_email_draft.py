from typing import List, Optional
from datetime import datetime
from ..models.reasoning_models import EmailDraft, TaskSignal

class EmailDraftGenerator:
    """邮件草稿生成器"""
    
    def __init__(self):
        # 语气模板
        self.tone_templates = {
            "formal": {
                "greeting": "Dear {name},",
                "closing": "Best regards,\n{signature}",
                "body_template": "I hope this message finds you well.\n\n{content}\n\nPlease let me know if you have any questions."
            },
            "casual": {
                "greeting": "Hi {name},",
                "closing": "Thanks,\n{signature}",
                "body_template": "{content}\n\nCheers,"
            },
            "urgent": {
                "greeting": "{name},",
                "closing": "Regards,\n{signature}",
                "body_template": "URGENT: {content}\n\nPlease respond as soon as possible."
            }
        }
        
    def from_task(self, task: TaskSignal, sender: str, recipient: str) -> EmailDraft:
        """根据任务生成邮件草稿"""
        # 确定语气
        if task.priority == "high":
            tone = "urgent"
        elif task.task_type in ["follow_up", "meeting"]:
            tone = "casual"
        else:
            tone = "formal"
            
        template = self.tone_templates[tone]
        
        # 生成内容
        if task.task_type == "follow_up":
            body = self._follow_up_body(task)
        elif task.task_type == "review":
            body = self._review_body(task)
        elif task.task_type == "approval":
            body = self._approval_body(task)
        elif task.task_type == "meeting":
            body = self._meeting_body(task)
        else:
            body = task.description
        
        # 组装邮件
        greeting = template["greeting"].format(name=recipient.split('@')[0])
        content = template["body_template"].format(content=body)
        closing = template["closing"].format(signature=sender.split('@')[0])
        
        full_body = f"{greeting}\n\n{content}\n\n{closing}"
        
        # 生成主题
        subject = self._generate_subject(task)
        
        return EmailDraft(
            draft_id=f"email_{datetime.utcnow().timestamp()}",
            to=[recipient],
            subject=subject,
            body=full_body,
            tone=tone,
            source_context=f"基于任务: {task.task_id}",
            requires_review=True
        )
    
    def _follow_up_body(self, task: TaskSignal) -> str:
        """跟进类邮件正文"""
        return f"I'm following up on: {task.title}\n\nCould you provide an update on the status?"
    
    def _review_body(self, task: TaskSignal) -> str:
        """评审类邮件正文"""
        return f"Could you please review the following: {task.title}\n\nYour feedback would be appreciated."
    
    def _approval_body(self, task: TaskSignal) -> str:
        """审批类邮件正文"""
        return f"Requesting your approval for: {task.title}\n\nPlease let me know if you need more information."
    
    def _meeting_body(self, task: TaskSignal) -> str:
        """会议类邮件正文"""
        if task.due_date:
            date_str = task.due_date.strftime("%Y-%m-%d %H:%M")
            return f"Let's schedule a meeting to discuss {task.title}. How about {date_str}?"
        return f"Let's schedule a meeting to discuss {task.title}. What time works for you?"
    
    def _generate_subject(self, task: TaskSignal) -> str:
        """生成邮件主题"""
        prefix_map = {
            "follow_up": "Follow up: ",
            "review": "Review request: ",
            "approval": "Approval needed: ",
            "meeting": "Meeting: ",
            "deadline": "Deadline reminder: "
        }
        
        prefix = prefix_map.get(task.task_type, "")
        return f"{prefix}{task.title[:50]}"