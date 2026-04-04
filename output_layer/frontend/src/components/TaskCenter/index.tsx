import React from "react";
import { Alert, Card, Empty, Segmented, Space, Table, Tag, Typography } from "antd";
import { AutoTodoTask, TaskPayload } from "../../services/api";

function classificationLabel(classification: string) {
  if (classification === "important_customer_requirement") {
    return "Customer requirement";
  }
  if (classification === "important_meeting") {
    return "Important meeting";
  }
  return classification || "Automation";
}

function statusLabel(status: string) {
  return status === "completed" ? "Completed" : "In progress";
}

export default function TaskCenter({
  payload,
  loading = false,
  error = "",
  includeCompleted = false,
  onIncludeCompletedChange,
}: {
  payload: TaskPayload | null;
  loading?: boolean;
  error?: string;
  includeCompleted?: boolean;
  onIncludeCompletedChange: (value: boolean) => void;
}) {
  if (loading) {
        return (
      <Card className="surface-panel empty-card" title="Task center">
        <div style={{ padding: "8px 0" }}>
          <Typography.Text type="secondary">Loading auto-created tasks from unread Primary Gmail messages...</Typography.Text>
        </div>
      </Card>
    );
  }

  if (error) {
    return (
      <Card className="surface-panel empty-card" title="Task center">
        <Alert
          className="soft-alert"
          type="error"
          showIcon
          message="Task data is unavailable"
          description={`${error} Check that the Gmail auto todo worker and Output API are running, then refresh the page.`}
        />
      </Card>
    );
  }

  if (!payload) {
    return (
      <Card className="surface-panel empty-card" title="Task center">
        <Empty description="No unread Primary-source Gmail automation tasks yet." />
      </Card>
    );
  }

  return (
    <div className="section-stack">
      <div className="section-header">
        <div className="section-copy">
          <span className="section-label">Unread Primary-source automation</span>
          <Typography.Title level={2} className="panel-title">
            Task center
          </Typography.Title>
          <Typography.Paragraph className="panel-subtitle">
            Show auto-created Asana to-do items whose source Gmail messages are still unread and still in Primary.
          </Typography.Paragraph>
        </div>
        <Space direction="vertical" size={10} align="end">
          <div className="section-meta">{payload.tasks.length} automation tasks</div>
          <Segmented
            options={[
              { label: "Open", value: "open" },
              { label: "All", value: "all" },
            ]}
            value={includeCompleted ? "all" : "open"}
            onChange={(value) => onIncludeCompletedChange(value === "all")}
          />
        </Space>
      </div>
      <div className="metric-grid compact">
        {[
          { label: "Tasks", value: payload.tasks.length, helper: "Unread Primary Gmail to-do" },
          { label: "Attention", value: payload.reminder_summary.requires_attention || 0, helper: "Immediate review" },
          { label: "Due soon", value: payload.reminder_summary.due_soon || 0, helper: "Upcoming deadlines" },
          { label: "Overdue", value: payload.reminder_summary.overdue || 0, helper: "Needs recovery" },
        ].map((metric) => (
          <div key={metric.label} className="metric-card">
            <span className="metric-label">{metric.label}</span>
            <span className="metric-value">{metric.value}</span>
            <span className="metric-helper">{metric.helper}</span>
          </div>
        ))}
      </div>
      <Card className="surface-panel" title="Execution queue">
        <Table
          className="table-shell"
          rowKey={(record) => record.asana_task_gid || record.task_id}
          pagination={{ pageSize: 8, showSizeChanger: false }}
          scroll={{ x: 980 }}
          dataSource={payload.tasks}
          locale={{
            emptyText: (
              <Empty
                description={
                  includeCompleted
                    ? "No auto-created tasks remain linked to unread Primary Gmail messages."
                    : "No open auto-created tasks remain linked to unread Primary Gmail messages."
                }
              />
            ),
          }}
          columns={[
            {
              title: "Title",
              dataIndex: "title",
              key: "title",
              render: (value, record: AutoTodoTask) => (
                <Space direction="vertical" size={2}>
                  <Typography.Text strong>{value}</Typography.Text>
                  {record.permalink_url ? (
                    <Typography.Link href={record.permalink_url} target="_blank" rel="noreferrer">
                      Open in Asana
                    </Typography.Link>
                  ) : null}
                  <Typography.Text type="secondary">Gmail: {record.gmail_message_id}</Typography.Text>
                </Space>
              ),
            },
            {
              title: "Classification",
              dataIndex: "classification",
              key: "classification",
              render: (value: string) => <Tag className="tone-tag tone-tag--info">{classificationLabel(value)}</Tag>,
            },
            {
              title: "Sender",
              dataIndex: "sender",
              key: "sender",
              render: (value: string) => value || "-",
            },
            { title: "Assignee", dataIndex: "assignee", key: "assignee", render: (value: string) => value || "-" },
            { title: "Due Date", dataIndex: "due_date", key: "due_date", render: (value: string) => value || "-" },
            {
              title: "Priority",
              dataIndex: "priority",
              key: "priority",
              render: (value: string) => (
                <Tag className={`tone-tag tone-tag--${value || "default"}`}>{value || "default"}</Tag>
              ),
            },
            {
              title: "Status",
              dataIndex: "status",
              key: "status",
              render: (value: string) => (
                <Tag className={`tone-tag ${value === "completed" ? "tone-tag--default" : "tone-tag--warning"}`}>
                  {statusLabel(value)}
                </Tag>
              ),
            },
          ]}
        />
      </Card>
    </div>
  );
}
