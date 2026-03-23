// Risk radar view for the web UI, combining heatmap and active-signal list summaries.

import React from "react";
import { Alert, Card, Empty, List, Space, Spin, Statistic, Tag } from "antd";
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
      <Card title="Risk Radar">
        <Spin tip="Loading risk data..." />
      </Card>
    );
  }

  if (error) {
    return (
      <Card title="Risk Radar">
        <Alert
          type="error"
          showIcon
          message="Risk data is unavailable"
          description={`${error} Try restarting the backend services and refresh this page.`}
        />
      </Card>
    );
  }

  if (!risks) {
    return <Card title="Risk Radar"><Empty description="No risk data available" /></Card>;
  }

  // The heatmap flattens severity buckets into one matrix so ECharts can color by count.
  const categories = ["high", "medium", "low"];
  const seriesData = risks.heatmap_rows.flatMap((row) => [
    [0, row.risk_type, row.high],
    [1, row.risk_type, row.medium],
    [2, row.risk_type, row.low]
  ]);

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space size="large" wrap>
        <Statistic title="Total Risks" value={risks.total_risks} />
        <Statistic title="High" value={risks.high_risk_count} />
        <Statistic title="Medium" value={risks.medium_risk_count} />
        <Statistic title="Low" value={risks.low_risk_count} />
      </Space>
      <Card title="Risk Heatmap">
        <ReactECharts
          style={{ height: 320 }}
          option={{
            tooltip: {},
            xAxis: { type: "category", data: categories },
            yAxis: { type: "category", data: risks.heatmap_rows.map((row) => row.risk_type) },
            visualMap: {
              min: 0,
              max: Math.max(1, ...seriesData.map((item) => item[2] as number)),
              calculable: true,
              orient: "horizontal",
              left: "center",
              bottom: 0
            },
            series: [
              {
                type: "heatmap",
                data: seriesData,
                label: { show: true }
              }
            ]
          }}
        />
      </Card>
      <Card title="Active Risk Signals">
        <List
          dataSource={risks.risks}
          renderItem={(item) => (
            <List.Item>
              <List.Item.Meta
                title={
                  <Space>
                    <span>{item.risk_type}</span>
                    <Tag color={item.level === "high" ? "red" : item.level === "medium" ? "gold" : "green"}>
                      {item.level}
                    </Tag>
                  </Space>
                }
                description={`${item.description} (score ${item.score})`}
              />
            </List.Item>
          )}
        />
      </Card>
    </Space>
  );
}
