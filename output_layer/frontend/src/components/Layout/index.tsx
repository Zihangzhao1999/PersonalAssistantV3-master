import React from "react";
import { Alert, Layout, Menu, Typography } from "antd";

type Props = {
  children: React.ReactNode;
  currentPage: string;
  onNavigate: (page: string) => void;
  outputApiHealthy: boolean;
  outputApiError: string;
  websocketConnected: boolean;
  latestChannel?: string;
  setupIncomplete?: boolean;
};

const ITEMS = [
  { key: "dashboard", label: "Dashboard" },
  { key: "risks", label: "Risks" },
  { key: "tasks", label: "Tasks" },
  { key: "mail-reply", label: "Mail Reply" },
  { key: "doc-drafts", label: "Doc Drafts" },
  { key: "executive-memory", label: "Executive Memory" },
  { key: "briefings", label: "Briefings" },
  { key: "search", label: "Knowledge Q&A" },
  { key: "settings", label: "Settings" },
  { key: "setup", label: "Setup" }
];

const PAGE_META: Record<string, { eyebrow: string; title: string; description: string }> = {
  dashboard: {
    eyebrow: "Executive overview",
    title: "Enterprise command center",
    description: "Monitor risk, execution, briefing, and knowledge signals through one unified flagship workspace.",
  },
  risks: {
    eyebrow: "Risk intelligence",
    title: "Operational risk radar",
    description: "Track live severity, signal density, and emerging enterprise issues with a cleaner decision-making view.",
  },
  tasks: {
    eyebrow: "Execution flow",
    title: "Task operations board",
    description: "Review ownership, deadlines, and reminders in a task surface designed for fast scanning and prioritization.",
  },
  "mail-reply": {
    eyebrow: "Inbox follow-up",
    title: "Mail reply studio",
    description: "Review AI-generated Gmail reply drafts, refine the message, and send back into the original thread only when you are ready.",
  },
  "doc-drafts": {
    eyebrow: "Document generation",
    title: "Document Drafts",
    description: "Review AI-generated solution documents matched from your Gmail and Drive.",
  },
  "executive-memory": {
    eyebrow: "Relationship intelligence",
    title: "Gmail contacts memory",
    description: "Extract replyable Gmail contacts, enrich executive context when detected, and preserve manual relationship decisions.",
  },
  briefings: {
    eyebrow: "Leadership briefings",
    title: "Strategic briefing studio",
    description: "Read concise executive summaries, supporting sections, and key risks in a structured flagship reading layout.",
  },
  search: {
    eyebrow: "Knowledge workspace",
    title: "Natural-language enterprise search",
    description: "Ask questions in plain language and inspect grounded answers, source confidence, and related records side by side.",
  },
  settings: {
    eyebrow: "Workspace control",
    title: "Runtime and delivery settings",
    description: "Manage authentication, notification routing, analyst feedback, and operational status from one professional settings console.",
  },
  setup: {
    eyebrow: "First-run setup",
    title: "Skylar desktop setup",
    description: "Configure local Gmail, Drive, Asana, and LLM credentials without editing files or using a terminal.",
  },
};

function StatusCard({
  label,
  value,
  ok = true,
}: {
  label: string;
  value: string;
  ok?: boolean;
}) {
  return (
    <div className="status-card">
      <span className="status-card-label">{label}</span>
      <div className="status-card-value">
        <span className={`status-dot ${ok ? "success" : "error"}`} />
        <span>{value}</span>
      </div>
    </div>
  );
}

export default function AppLayout({
  children,
  currentPage,
  onNavigate,
  outputApiHealthy,
  outputApiError,
  websocketConnected,
  latestChannel,
  setupIncomplete = false
}: Props) {
  const meta = PAGE_META[currentPage] || PAGE_META.dashboard;

  return (
    <Layout className="app-shell">
      <Layout.Sider width={272} breakpoint="lg" collapsedWidth={0} theme="light" className="app-sider">
        <div className="app-brand">
          <span className="brand-pill">Flagship workspace</span>
          <Typography.Title level={3} className="brand-title">
            Skylar
          </Typography.Title>
          <Typography.Paragraph className="brand-subtitle">
            Decision console
          </Typography.Paragraph>
        </div>
        <Menu
          mode="inline"
          selectedKeys={[currentPage]}
          items={ITEMS}
          onClick={(event) => onNavigate(event.key)}
          className="app-nav"
        />
        <div className="sider-footer">
          <span className="sider-footer-label">Workspace posture</span>
          <div className="sider-footer-copy">
            Built for leaders who need a polished operational picture without losing density, grounding, or speed.
          </div>
        </div>
      </Layout.Sider>
      <Layout className="app-main">
        <Layout.Header className="app-header">
          <div className="topbar-shell">
            <div>
              <span className="page-eyebrow">{meta.eyebrow}</span>
              <Typography.Title level={1} className="page-title">
                {meta.title}
              </Typography.Title>
              <Typography.Paragraph className="page-description">
                {meta.description}
              </Typography.Paragraph>
            </div>
            <div className="status-grid">
              <StatusCard
                label="Output API"
                value={outputApiHealthy ? "Reachable" : "Unavailable"}
                ok={outputApiHealthy}
              />
              <StatusCard
                label="Realtime"
                value={websocketConnected ? "Connected" : "Disconnected"}
                ok={websocketConnected}
              />
              <StatusCard
                label="Last signal"
                value={latestChannel || "Waiting for updates"}
                ok={Boolean(latestChannel)}
              />
            </div>
            {!outputApiHealthy ? (
              <Alert
                className="topbar-alert"
                type="warning"
                showIcon
                message={outputApiError || "Output API is currently unavailable. Pages may look empty until the backend comes back."}
              />
            ) : null}
            {setupIncomplete ? (
              <Alert
                className="topbar-alert"
                type="info"
                showIcon
                message="Desktop setup is incomplete. Complete setup before relying on Gmail, Drive, Asana, and LLM automation."
              />
            ) : null}
          </div>
        </Layout.Header>
        <Layout.Content className="app-content">{children}</Layout.Content>
      </Layout>
    </Layout>
  );
}
