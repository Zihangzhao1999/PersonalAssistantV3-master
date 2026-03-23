import React from "react";
import { Alert, Card, Collapse, Empty, List, Space, Spin, Tag, Typography } from "antd";
import { BriefingPayload } from "../../services/api";

export default function BriefingReader({
  payload,
  loading = false,
  error = ""
}: {
  payload: BriefingPayload | null;
  loading?: boolean;
  error?: string;
}) {
  if (loading) {
    return (
      <Card title="Briefing Reader">
        <Spin tip="Loading briefings..." />
      </Card>
    );
  }

  if (error) {
    return (
      <Card title="Briefing Reader">
        <Alert
          type="error"
          showIcon
          message="Briefings are unavailable"
          description={`${error} Restart the services if the problem continues.`}
        />
      </Card>
    );
  }

  if (!payload || payload.briefings.length === 0) {
    return <Card title="Briefing Reader"><Empty description="No briefings available" /></Card>;
  }

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      {payload.briefings.slice(0, 5).map((briefing) => (
        <Card key={briefing.briefing_id} title={briefing.title} extra={<Tag>{briefing.date}</Tag>}>
          <Typography.Paragraph>{briefing.summary}</Typography.Paragraph>
          <Collapse
            items={(briefing.sections || []).map((section: any, index: number) => ({
              key: `${briefing.briefing_id}-${index}`,
              label: section.title,
              children: <Typography.Paragraph style={{ marginBottom: 0 }}>{section.content}</Typography.Paragraph>
            }))}
          />
          <List
            style={{ marginTop: 16 }}
            header="Key Risks"
            size="small"
            dataSource={briefing.key_risks || []}
            renderItem={(item: any) => <List.Item>{item.description}</List.Item>}
          />
        </Card>
      ))}
    </Space>
  );
}
