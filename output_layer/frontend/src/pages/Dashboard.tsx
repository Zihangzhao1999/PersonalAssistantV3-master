import React from "react";
import { Col, Row, Typography } from "antd";
import BriefingReader from "../components/BriefingReader";
import RiskRadar from "../components/RiskRadar";
import TaskCenter from "../components/TaskCenter";
import { BriefingPayload, getBriefings, getRisks, RiskPayload } from "../services/api";
import { useSharedTaskPayload } from "../contexts/TaskCacheContext";
import { useApiResource } from "../hooks/useApiResource";

export default function Dashboard({ refreshToken }: { refreshToken: number }) {
  const [includeCompleted, setIncludeCompleted] = React.useState(false);
  const risks = useApiResource<RiskPayload>(() => getRisks(), [refreshToken]);
  const tasks = useSharedTaskPayload(includeCompleted);
  const briefings = useApiResource<BriefingPayload>(() => getBriefings(), [refreshToken]);

  const totalRisks = risks.data?.total_risks || 0;
  const highRisks = risks.data?.high_risk_count || 0;
  const taskCount = tasks.payload?.tasks.length || 0;
  const dueSoon = tasks.payload?.reminder_summary.due_soon || 0;
  const briefingCount = briefings.data?.briefings.length || 0;

  return (
    <div>
      <div className="dashboard-banner">
        <div className="banner-copy">
          <span className="page-eyebrow">Daily enterprise pulse</span>
          <Typography.Title level={1} className="banner-title">
            One calm surface for fast, high-stakes decisions.
          </Typography.Title>
          <Typography.Paragraph className="banner-description">
            Skylar condenses operational risk, execution pressure, and strategic briefings into a single flagship dashboard built for leadership review.
          </Typography.Paragraph>
        </div>
        <div className="banner-metrics">
          {[
            { label: "Active risks", value: totalRisks, helper: `${highRisks} high priority` },
            { label: "Open tasks", value: taskCount, helper: `${dueSoon} due soon` },
            { label: "Briefings ready", value: briefingCount, helper: "Latest strategy summaries" },
            { label: "Signal coverage", value: [totalRisks > 0, taskCount > 0, briefingCount > 0].filter(Boolean).length, helper: "Risk, task, and briefing channels" },
          ].map((metric) => (
            <div key={metric.label} className="metric-card">
              <span className="metric-label">{metric.label}</span>
              <span className="metric-value">{metric.value}</span>
              <span className="metric-helper">{metric.helper}</span>
            </div>
          ))}
        </div>
      </div>
      <Row gutter={[18, 18]}>
        <Col xs={24} xl={13}>
          <RiskRadar
            risks={risks.data}
            loading={risks.status === "loading"}
            error={risks.status === "error" ? risks.error : ""}
          />
        </Col>
        <Col xs={24} xl={11}>
          <TaskCenter
            payload={tasks.payload}
            loading={tasks.loading}
            error={tasks.error}
            includeCompleted={includeCompleted}
            onIncludeCompletedChange={setIncludeCompleted}
          />
        </Col>
        <Col span={24}>
            <BriefingReader
              payload={briefings.data}
              loading={briefings.status === "loading"}
              error={briefings.status === "error" ? briefings.error : ""}
            />
        </Col>
      </Row>
    </div>
  );
}
