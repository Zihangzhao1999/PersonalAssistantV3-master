import React from "react";
import { Alert, Button, Card, Empty, Space, Tag, Typography, message } from "antd";
import { confirmDocDraft, formatApiError, getDocDrafts, rejectDocDraft, DocDraft } from "../services/api";

export default function DocDrafts({ refreshToken }: { refreshToken: number }) {
  const [drafts, setDrafts] = React.useState<DocDraft[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState("");
  const [confirmingIds, setConfirmingIds] = React.useState<Record<string, boolean>>({});
  const [rejectingIds, setRejectingIds] = React.useState<Record<string, boolean>>({});
  const [expandedIds, setExpandedIds] = React.useState<Record<string, boolean>>({});

  const loadDrafts = React.useCallback(async () => {
    setLoading(true);
    try {
      const payload = await getDocDrafts();
      setDrafts(payload.drafts);
      setError("");
    } catch (requestError) {
      setError(formatApiError(requestError, "Document drafts are unavailable."));
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadDrafts();
  }, [loadDrafts, refreshToken]);

  const onConfirm = async (draft: DocDraft) => {
    setConfirmingIds((prev) => ({ ...prev, [draft.id]: true }));
    try {
      const result = await confirmDocDraft(draft.id, {
        drive_file_id: "",
        drive_file_link: "",
      });
      // Show success with Drive link
      const link = result?.drive_result?.drive_file_link;
      if (link) {
        message.success({
          content: (
            <span>
              Document created! <a href={link} target="_blank" rel="noopener noreferrer">Open in Google Drive</a>
            </span>
          ),
        });
      } else {
        message.success("Document created in Google Drive.");
      }
      await loadDrafts();
    } catch (requestError) {
      message.error(formatApiError(requestError, "Unable to confirm the document draft."));
    } finally {
      setConfirmingIds((prev) => ({ ...prev, [draft.id]: false }));
    }
  };

  const onReject = async (draft: DocDraft) => {
    setRejectingIds((prev) => ({ ...prev, [draft.id]: true }));
    try {
      await rejectDocDraft(draft.id);
      message.success("Document draft rejected.");
      await loadDrafts();
    } catch (requestError) {
      message.error(formatApiError(requestError, "Unable to reject the document draft."));
    } finally {
      setRejectingIds((prev) => ({ ...prev, [draft.id]: false }));
    }
  };

  const toggleExpand = (draftId: string) => {
    setExpandedIds((prev) => ({ ...prev, [draftId]: !prev[draftId] }));
  };

  return (
    <div className="section-stack">
      <div className="section-header">
        <div className="section-copy">
          <span className="section-label">Gmail customer requirements</span>
          <Typography.Title level={2} className="panel-title">
            Document Drafts
          </Typography.Title>
          <Typography.Paragraph className="panel-subtitle">
            Review AI-generated solution documents matched from your Gmail and Drive. Confirm to create in Google Drive.
          </Typography.Paragraph>
        </div>
        <div className="section-meta">{drafts.length} pending drafts</div>
      </div>

      {loading && drafts.length === 0 ? (
        <Card className="surface-panel empty-card" title="Document Drafts">
          <Typography.Text type="secondary">Loading document drafts...</Typography.Text>
        </Card>
      ) : null}

      {error ? (
        <Card className="surface-panel empty-card" title="Document Drafts">
          <Alert type="error" showIcon message="Document drafts unavailable" description={error} />
        </Card>
      ) : null}

      {!loading && !error && drafts.length === 0 ? (
        <Card className="surface-panel empty-card" title="Document Drafts">
          <Empty description="No pending document drafts. New drafts are generated every 30 minutes from unread customer emails." />
        </Card>
      ) : null}

      <Space direction="vertical" size={18} style={{ width: "100%" }}>
        {drafts.map((draft) => {
          const isExpanded = Boolean(expandedIds[draft.id]);
          return (
            <Card
              key={draft.id}
              className="surface-panel"
              title={
                <Space size={10} wrap>
                  <Typography.Text strong>{draft.email_ref.sender}</Typography.Text>
                  <Tag color="processing">Pending Review</Tag>
                </Space>
              }
              extra={
                <Space size={10}>
                  <Typography.Text type="secondary">{draft.created_at}</Typography.Text>
                  <Button size="small" onClick={() => void toggleExpand(draft.id)}>
                    {isExpanded ? "Hide" : "Preview"}
                  </Button>
                </Space>
              }
            >
              <Space direction="vertical" size={14} style={{ width: "100%" }}>
                <div>
                  <Typography.Text type="secondary">Subject</Typography.Text>
                  <div>{draft.email_ref.subject || "(no subject)"}</div>
                </div>

                {draft.matched_docs.length > 0 ? (
                  <div>
                    <Typography.Text type="secondary">Matched Product Documents</Typography.Text>
                    <Space wrap style={{ marginTop: 4 }}>
                      {draft.matched_docs.map((doc, idx) => (
                        <Tag key={idx}>
                          <a href={doc.web_view_link} target="_blank" rel="noopener noreferrer">
                            {doc.file_name}
                          </a>
                        </Tag>
                      ))}
                    </Space>
                  </div>
                ) : null}

                {isExpanded ? (
                  <div>
                    <Typography.Text type="secondary">Generated Document (Markdown)</Typography.Text>
                    <Card className="surface-panel" style={{ marginTop: 8, maxHeight: 400, overflow: "auto" }}>
                      <Typography.Paragraph style={{ whiteSpace: "pre-wrap", marginBottom: 0 }}>
                        {draft.generated_content}
                      </Typography.Paragraph>
                    </Card>
                  </div>
                ) : null}

                <Space wrap>
                  <Button
                    type="primary"
                    onClick={() => void onConfirm(draft)}
                    loading={Boolean(confirmingIds[draft.id])}
                  >
                    Confirm &amp; Create in Drive
                  </Button>
                  <Button
                    onClick={() => void onReject(draft)}
                    loading={Boolean(rejectingIds[draft.id])}
                  >
                    Reject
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
