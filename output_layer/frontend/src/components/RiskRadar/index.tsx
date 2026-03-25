// Risk radar view for the web UI, combining heatmap and active-signal list summaries.

import React from "react";
import { Alert, Card, Empty, List, Space, Tag, Typography } from "antd";
import ReactECharts from "echarts-for-react";
import { RiskPayload } from "../../services/api";

export default function RiskRadar({
  risks,
  loading = false,
  error = ""
}: {
  risks: RiskPayload | null;
  loading?: boolean;
  error?: string;
}) {
  if (loading) {
    return (
      <Card className="surface-panel empty-card" title="Risk radar">
        <Typography.Text type="secondary">Loading risk data...</Typography.Text>
      </Card>
    );
  }

  if (error) {
    return (
      <Card className="surface-panel empty-card" title="Risk radar">
        <Alert
          className="soft-alert"
          type="error"
          showIcon
          message="Risk data is unavailable"
          description={`${error} Try restarting the backend services and refresh this page.`}
        />
      </Card>
    );
  }

  if (!risks) {
    return <Card className="surface-panel empty-card" title="Risk radar"><Empty description="No risk data available" /></Card>;
  }

  // The heatmap flattens severity buckets into one matrix so ECharts can color by count.
  const categories = ["high", "medium", "low"];
  const seriesData = risks.heatmap_rows.flatMap((row) => [
    [0, row.risk_type, row.high],
    [1, row.risk_type, row.medium],
    [2, row.risk_type, row.low]
  ]);

  return (
    <div className="section-stack">
      <div className="section-header">
        <div className="section-copy">
          <span className="section-label">Risk monitoring</span>
          <Typography.Title level={2} className="panel-title">
            Risk radar
          </Typography.Title>
          <Typography.Paragraph className="panel-subtitle">
            Severity, density, and active enterprise signals aligned into one calm risk surface.
          </Typography.Paragraph>
        </div>
        <div className="section-meta">{risks.heatmap_rows.length} risk vectors tracked</div>
      </div>
      <div className="metric-grid compact">
        {[
          { label: "Total risks", value: risks.total_risks, helper: "All active signals" },
          { label: "High", value: risks.high_risk_count, helper: "Immediate attention" },
          { label: "Medium", value: risks.medium_risk_count, helper: "Watch closely" },
          { label: "Low", value: risks.low_risk_count, helper: "Background monitoring" },
        ].map((metric) => (
          <div key={metric.label} className="metric-card">
            <span className="metric-label">{metric.label}</span>
            <span className="metric-value">{metric.value}</span>
            <span className="metric-helper">{metric.helper}</span>
          </div>
        ))}
      </div>
      <Card className="surface-panel" title="Risk heatmap">
        <div className="chart-shell">
          <ReactECharts
            style={{ height: 340 }}
            option={{
              tooltip: {
                backgroundColor: "rgba(26, 41, 57, 0.92)",
                borderWidth: 0,
                textStyle: { color: "#f4f7fb" },
              },
              grid: { left: 56, right: 18, top: 24, bottom: 64 },
              xAxis: {
                type: "category",
                data: categories,
                axisLine: { lineStyle: { color: "#d5dde4" } },
                axisTick: { show: false },
                axisLabel: { color: "#6a7988", fontWeight: 600 },
              },
              yAxis: {
                type: "category",
                data: risks.heatmap_rows.map((row) => row.risk_type),
                axisLine: { show: false },
                axisTick: { show: false },
                axisLabel: { color: "#4b5b6b", fontWeight: 500 },
              },
              visualMap: {
                min: 0,
                max: Math.max(1, ...seriesData.map((item) => item[2] as number)),
                calculable: true,
                orient: "horizontal",
                left: "center",
                bottom: 8,
                textStyle: { color: "#5f7183" },
                inRange: {
                  color: ["#eef3f7", "#b6c6d4", "#6b879d", "#314c63"],
                },
              },
              series: [
                {
                  type: "heatmap",
                  data: seriesData,
                  label: { show: true, color: "#1a2939", fontWeight: 700 },
                  itemStyle: {
                    borderRadius: 14,
                    borderColor: "rgba(255,255,255,0.75)",
                    borderWidth: 2,
                  },
                  emphasis: {
                    itemStyle: {
                      shadowBlur: 16,
                      shadowColor: "rgba(49, 76, 99, 0.22)",
                    },
                  },
                }
              ]
            }}
          />
        </div>
      </Card>
      <Card className="surface-panel" title="Active risk signals">
        <List
          className="signal-list"
          locale={{ emptyText: <Empty description="No active risk signals" /> }}
          dataSource={risks.risks}
          renderItem={(item) => (
            <List.Item>
              <List.Item.Meta
                title={
                  <Space size="middle" wrap>
                    <Typography.Text strong>{item.risk_type}</Typography.Text>
                    <Tag className={`tone-tag tone-tag--${item.level || "default"}`}>{item.level}</Tag>
                    <Tag className="subtle-tag">score {item.score}</Tag>
                  </Space>
                }
                description={<span className="signal-description">{item.description}</span>}
              />
            </List.Item>
          )}
        />
      </Card>
    </div>
  );
}
