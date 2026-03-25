import React from "react";
import { Alert, Card, Empty, List, Tag, Typography } from "antd";
import { BriefingPayload } from "../../services/api";

const CALIFORNIA_TIMEZONE = "America/Los_Angeles";
const californiaDateFormatter = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  year: "numeric",
  hour: "numeric",
  minute: "2-digit",
  timeZone: CALIFORNIA_TIMEZONE,
  timeZoneName: "short"
});

function formatCaliforniaTime(value: unknown) {
  if (typeof value !== "string" || !value.trim()) {
    return "";
  }
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    return value;
  }
  return californiaDateFormatter.format(parsed);
}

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
      <Card className="surface-panel empty-card" title="Briefing reader">
        <Typography.Text type="secondary">Loading briefings...</Typography.Text>
      </Card>
    );
  }

  if (error) {
    return (
      <Card className="surface-panel empty-card" title="Briefing reader">
        <Alert
          className="soft-alert"
          type="error"
          showIcon
          message="Briefings are unavailable"
          description={`${error} Restart the services if the problem continues.`}
        />
      </Card>
    );
  }

  if (!payload || payload.briefings.length === 0) {
    return <Card className="surface-panel empty-card" title="Briefing reader"><Empty description="No briefings available" /></Card>;
  }

  return (
    <div className="section-stack briefing-grid">
      <div className="section-header">
        <div className="section-copy">
          <span className="section-label">Leadership summaries</span>
          <Typography.Title level={2} className="panel-title">
            Briefing reader
          </Typography.Title>
          <Typography.Paragraph className="panel-subtitle">
            Executive-ready briefings with structured sections, timestamps, and the most relevant strategic risks.
          </Typography.Paragraph>
        </div>
        <div className="section-meta">{payload.briefings.length} briefings available</div>
      </div>
      {payload.briefings.slice(0, 5).map((briefing) => (
        <Card
          className="surface-panel briefing-card"
          key={briefing.briefing_id}
          title={briefing.title}
          extra={<Tag className="subtle-tag">{formatCaliforniaTime(briefing.date) || briefing.date}</Tag>}
        >
          <Typography.Paragraph className="briefing-summary">{briefing.summary}</Typography.Paragraph>
          {Array.isArray(briefing.sections) && briefing.sections.length ? (
            <div className="briefing-sections">
              {briefing.sections.map((section: any, index: number) => (
                <div className="briefing-section-card" key={`${briefing.briefing_id}-${index}`}>
                  <span className="briefing-section-title">{section.title}</span>
                  <Typography.Paragraph style={{ marginBottom: 0 }}>
                    {section.content}
                  </Typography.Paragraph>
                </div>
              ))}
            </div>
          ) : null}
          <div className="briefing-risk-list">
            <List
              header="Key risks"
              size="small"
              dataSource={briefing.key_risks || []}
              locale={{ emptyText: "No key risks linked to this briefing" }}
              renderItem={(item: any) => <List.Item>{item.description}</List.Item>}
            />
          </div>
        </Card>
      ))}
    </div>
  );
}
