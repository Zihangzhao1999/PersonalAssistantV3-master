import React from "react";
import { Alert, Button, Card, Empty, Input, Space, Tag, Typography, message } from "antd";
import { formatApiError, getMailReplies, MailReplyDraft, MailReplyPayload, saveMailReply, sendMailReply } from "../services/api";

type EditorState = {
  subject: string;
  body: string;
  dirty: boolean;
};

function statusColor(status: string) {
  if (status === "edited") {
    return "processing";
  }
  if (status === "send_failed") {
    return "error";
  }
  if (status === "sent") {
    return "success";
  }
  return "default";
}

export default function MailReply({ refreshToken }: { refreshToken: number }) {
  const [payload, setPayload] = React.useState<MailReplyPayload | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState("");
  const [editors, setEditors] = React.useState<Record<string, EditorState>>({});
  const [savingIds, setSavingIds] = React.useState<Record<string, boolean>>({});
  const [sendingIds, setSendingIds] = React.useState<Record<string, boolean>>({});

  const loadReplies = React.useCallback(async () => {
    setLoading(true);
    try {
      const nextPayload = await getMailReplies();
      setPayload(nextPayload);
      setError("");
      setEditors((previous) => {
        const next: Record<string, EditorState> = {};
        for (const draft of nextPayload.drafts) {
          const existing = previous[draft.draft_id];
          if (existing?.dirty) {
            next[draft.draft_id] = existing;
            continue;
          }
          next[draft.draft_id] = {
            subject: draft.subject,
            body: draft.body,
            dirty: false,
          };
        }
        return next;
      });
    } catch (requestError) {
      setError(formatApiError(requestError, "Mail reply drafts are unavailable."));
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadReplies();
  }, [loadReplies, refreshToken]);

  const updateEditor = (draftId: string, field: "subject" | "body", value: string) => {
    setEditors((previous) => ({
      ...previous,
      [draftId]: {
        subject: field === "subject" ? value : previous[draftId]?.subject ?? "",
        body: field === "body" ? value : previous[draftId]?.body ?? "",
        dirty: true,
      },
    }));
  };

  const onSave = async (draft: MailReplyDraft) => {
    const editor = editors[draft.draft_id];
    setSavingIds((previous) => ({ ...previous, [draft.draft_id]: true }));
    try {
      const response = await saveMailReply(draft.draft_id, editor?.subject ?? draft.subject, editor?.body ?? draft.body);
      const updatedDraft = response.draft as MailReplyDraft;
      setPayload((previous) =>
        previous
          ? {
              drafts: previous.drafts.map((item) => (item.draft_id === draft.draft_id ? updatedDraft : item)),
            }
          : { drafts: [updatedDraft] }
      );
      setEditors((previous) => ({
        ...previous,
        [draft.draft_id]: {
          subject: updatedDraft.subject,
          body: updatedDraft.body,
          dirty: false,
        },
      }));
      message.success("Mail reply draft saved.");
    } catch (requestError) {
      message.error(formatApiError(requestError, "Unable to save the reply draft."));
    } finally {
      setSavingIds((previous) => ({ ...previous, [draft.draft_id]: false }));
    }
  };

  const onSend = async (draft: MailReplyDraft) => {
    setSendingIds((previous) => ({ ...previous, [draft.draft_id]: true }));
    try {
      await sendMailReply(draft.draft_id);
      message.success("Reply sent through Gmail.");
      await loadReplies();
    } catch (requestError) {
      message.error(formatApiError(requestError, "Unable to send the reply."));
      await loadReplies();
    } finally {
      setSendingIds((previous) => ({ ...previous, [draft.draft_id]: false }));
    }
  };

  return (
    <div className="section-stack">
      <div className="section-header">
        <div className="section-copy">
          <span className="section-label">Unread primary Gmail replies</span>
          <Typography.Title level={2} className="panel-title">
            Mail reply
          </Typography.Title>
          <Typography.Paragraph className="panel-subtitle">
            Review locally generated Gmail reply drafts, edit the subject and body, then confirm send into the original Gmail thread.
          </Typography.Paragraph>
        </div>
        <div className="section-meta">{payload?.drafts.length || 0} pending replies</div>
      </div>

      {loading && !payload ? (
        <Card className="surface-panel empty-card" title="Mail reply">
          <Typography.Text type="secondary">Loading Gmail reply drafts...</Typography.Text>
        </Card>
      ) : null}

      {error ? (
        <Card className="surface-panel empty-card" title="Mail reply">
          <Alert type="error" showIcon message="Mail reply data is unavailable" description={error} />
        </Card>
      ) : null}

      {!loading && !error && payload && payload.drafts.length === 0 ? (
        <Card className="surface-panel empty-card" title="Mail reply">
          <Empty description="No unread Primary Gmail replies are waiting for review." />
        </Card>
      ) : null}

      <Space direction="vertical" size={18} style={{ width: "100%" }}>
        {(payload?.drafts || []).map((draft) => {
          const editor = editors[draft.draft_id] || {
            subject: draft.subject,
            body: draft.body,
            dirty: false,
          };
          return (
            <Card
              key={draft.draft_id}
              className="surface-panel"
              title={
                <Space size={10} wrap>
                  <Typography.Text strong>{draft.sender_name || draft.sender_email}</Typography.Text>
                  <Tag color={statusColor(draft.status)}>{draft.status}</Tag>
                </Space>
              }
              extra={<Typography.Text type="secondary">{draft.updated_at || draft.generated_at}</Typography.Text>}
            >
              <Space direction="vertical" size={14} style={{ width: "100%" }}>
                <div>
                  <Typography.Text type="secondary">Original email</Typography.Text>
                  <div>{draft.original_subject || "(no subject)"}</div>
                </div>
                <div>
                  <Typography.Text type="secondary">Excerpt</Typography.Text>
                  <div>{draft.source_excerpt || "No preview available."}</div>
                </div>
                <div>
                  <Typography.Text type="secondary">Reply subject</Typography.Text>
                  <Input
                    value={editor.subject}
                    onChange={(event) => updateEditor(draft.draft_id, "subject", event.target.value)}
                  />
                </div>
                <div>
                  <Typography.Text type="secondary">Reply body</Typography.Text>
                  <Input.TextArea
                    autoSize={{ minRows: 8, maxRows: 16 }}
                    value={editor.body}
                    onChange={(event) => updateEditor(draft.draft_id, "body", event.target.value)}
                  />
                </div>
                {draft.last_error ? (
                  <Alert type="warning" showIcon message="Last send attempt reported an issue" description={draft.last_error} />
                ) : null}
                <Space wrap>
                  <Button
                    onClick={() => void onSave(draft)}
                    loading={Boolean(savingIds[draft.draft_id])}
                  >
                    Save draft
                  </Button>
                  <Button
                    type="primary"
                    onClick={() => void onSend(draft)}
                    loading={Boolean(sendingIds[draft.draft_id])}
                  >
                    Confirm send
                  </Button>
                </Space>
              </Space>
            </Card>
          );
        })}
      </Space>
    </div>
  );
}
