import React from "react";
import { Alert, Card, Empty, Space, Spin, Statistic, Table, Tag } from "antd";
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
      <Card title="Task Center">
        <Spin tip="Loading task data..." />
      </Card>
    );
  }

  if (error) {
    return (
      <Card title="Task Center">
        <Alert
          type="error"
          showIcon
          message="Task data is unavailable"
          description={`${error} Check that the Output API is running and refresh the page.`}
        />
      </Card>
    );
  }

  if (!payload) {
    return <Card title="Task Center"><Empty description="No task data available" /></Card>;
  }

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space size="large" wrap>
        <Statistic title="Tasks" value={payload.tasks.length} />
        <Statistic title="Attention Needed" value={payload.reminder_summary.requires_attention || 0} />
        <Statistic title="Due Soon" value={payload.reminder_summary.due_soon || 0} />
        <Statistic title="Overdue" value={payload.reminder_summary.overdue || 0} />
      </Space>
      <Card title="Task Center">
        <Table
          rowKey={(record) => record.task_id}
          pagination={{ pageSize: 8 }}
          dataSource={payload.tasks}
          columns={[
            { title: "Title", dataIndex: "title", key: "title" },
            { title: "Assignee", dataIndex: "assignee", key: "assignee", render: (value) => value || "-" },
            { title: "Due Date", dataIndex: "due_date", key: "due_date", render: (value) => value || "-" },
            {
              title: "Priority",
              dataIndex: "priority",
              key: "priority",
              render: (value) => <Tag color={value === "high" ? "red" : value === "medium" ? "gold" : "green"}>{value}</Tag>
            },
            {
              title: "Reminder",
              dataIndex: "due_status",
              key: "due_status",
              render: (value, record) => record.reminder_required ? <Tag color="volcano">{value}</Tag> : <Tag>{value}</Tag>
            }
          ]}
        />
      </Card>
    </Space>
  );
}
