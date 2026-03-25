import React from "react";
import { Alert, Card, Empty, Space, Table, Tag, Typography } from "antd";
import { TaskPayload } from "../../services/api";

export default function TaskCenter({
  payload,
  loading = false,
  error = ""
}: {
  payload: TaskPayload | null;
  loading?: boolean;
  error?: string;
}) {
  if (loading) {
    return (
      <Card className="surface-panel empty-card" title="Task center">
        <div style={{ padding: "8px 0" }}>
          <Typography.Text type="secondary">Loading task data...</Typography.Text>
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
          description={`${error} Check that the Output API is running and refresh the page.`}
        />
      </Card>
    );
  }

  if (!payload) {
    return <Card className="surface-panel empty-card" title="Task center"><Empty description="No task data available" /></Card>;
  }

  return (
    <div className="section-stack">
      <div className="section-header">
        <div className="section-copy">
          <span className="section-label">Execution command</span>
          <Typography.Title level={2} className="panel-title">
            Task center
          </Typography.Title>
          <Typography.Paragraph className="panel-subtitle">
            Review workload, approaching deadlines, and reminders in a task table designed for fast triage.
          </Typography.Paragraph>
        </div>
        <div className="section-meta">{payload.tasks.length} tracked tasks</div>
      </div>
      <div className="metric-grid compact">
        {[
          { label: "Tasks", value: payload.tasks.length, helper: "Current execution load" },
          { label: "Attention", value: payload.reminder_summary.requires_attention || 0, helper: "Immediate review" },
          { label: "Due soon", value: payload.reminder_summary.due_soon || 0, helper: "Upcoming deadlines" },
          { label: "Overdue", value: payload.reminder_summary.overdue || 0, helper: "Requires recovery" },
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
          rowKey={(record) => record.task_id}
          pagination={{ pageSize: 8, showSizeChanger: false }}
          scroll={{ x: 860 }}
          dataSource={payload.tasks}
          columns={[
            {
              title: "Title",
              dataIndex: "title",
              key: "title",
              render: (value, record) => (
                <Space direction="vertical" size={2}>
                  <Typography.Text strong>{value}</Typography.Text>
                  <Typography.Text type="secondary">
                    {record.source_event || record.task_id}
                  </Typography.Text>
                </Space>
              ),
            },
            { title: "Assignee", dataIndex: "assignee", key: "assignee", render: (value) => value || "-" },
            { title: "Due Date", dataIndex: "due_date", key: "due_date", render: (value) => value || "-" },
            {
              title: "Priority",
              dataIndex: "priority",
              key: "priority",
              render: (value) => <Tag className={`tone-tag tone-tag--${value || "default"}`}>{value || "default"}</Tag>
            },
            {
              title: "Reminder",
              dataIndex: "due_status",
              key: "due_status",
              render: (value, record) => (
                <Tag className={`tone-tag ${record.reminder_required ? "tone-tag--warning" : "tone-tag--default"}`}>
                  {value}
                </Tag>
              )
            }
          ]}
        />
      </Card>
    </div>
  );
}
