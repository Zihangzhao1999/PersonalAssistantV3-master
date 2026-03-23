import React from "react";
import { Alert, Badge, Layout, Menu, Space, Tag, Typography } from "antd";

type Props = {
  children: React.ReactNode;
  currentPage: string;
  onNavigate: (page: string) => void;
  outputApiHealthy: boolean;
  outputApiError: string;
  websocketConnected: boolean;
  latestChannel?: string;
};

const ITEMS = [
  { key: "dashboard", label: "Dashboard" },
  { key: "risks", label: "Risks" },
  { key: "tasks", label: "Tasks" },
  { key: "briefings", label: "Briefings" },
  { key: "search", label: "Knowledge Q&A" },
  { key: "settings", label: "Settings" }
];

export default function AppLayout({
  children,
  currentPage,
  onNavigate,
  outputApiHealthy,
  outputApiError,
  websocketConnected,
  latestChannel
}: Props) {
  return (
    <Layout style={{ minHeight: "100vh", background: "linear-gradient(180deg, #f4f1e8 0%, #f9f7f2 100%)" }}>
      <Layout.Sider width={240} theme="light" style={{ borderRight: "1px solid #dfd7c8", background: "#efe8db" }}>
        <div style={{ padding: 20 }}>
          <Typography.Title level={3} style={{ margin: 0, fontFamily: "Georgia, serif" }}>
            Skylar
          </Typography.Title>
          <Typography.Paragraph type="secondary" style={{ marginBottom: 0 }}>
            Decision console
          </Typography.Paragraph>
        </div>
        <Menu
          mode="inline"
          selectedKeys={[currentPage]}
          items={ITEMS}
          onClick={(event) => onNavigate(event.key)}
          style={{ background: "transparent", borderInlineEnd: "none" }}
        />
      </Layout.Sider>
      <Layout>
        <Layout.Header style={{ background: "transparent", padding: "16px 24px 0 24px", height: "auto" }}>
          <Space direction="vertical" size="middle" style={{ width: "100%" }}>
            <Space size="middle" wrap>
              <Badge status={outputApiHealthy ? "success" : "error"} text={outputApiHealthy ? "Output API reachable" : "Output API unreachable"} />
              <Badge status={websocketConnected ? "success" : "error"} text={websocketConnected ? "Realtime connected" : "Realtime disconnected"} />
              {latestChannel ? <Tag color="blue">Last update: {latestChannel}</Tag> : null}
            </Space>
            {!outputApiHealthy ? (
              <Alert
                type="warning"
                showIcon
                message={outputApiError || "Output API is currently unavailable. Pages may look empty until the backend comes back."}
              />
            ) : null}
          </Space>
        </Layout.Header>
        <Layout.Content style={{ padding: 24 }}>{children}</Layout.Content>
      </Layout>
    </Layout>
  );
}
