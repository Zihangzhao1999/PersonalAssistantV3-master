import React from "react";
import { Alert, Button, Col, Progress, Row, Space, Tag, Typography } from "antd";
import BriefingReader from "../components/BriefingReader";
import RiskRadar from "../components/RiskRadar";
import TaskCenter from "../components/TaskCenter";
import { BriefingPayload, getBriefings, getRisks, RiskPayload } from "../services/api";
import { useSharedTaskPayload } from "../contexts/TaskCacheContext";
import { useApiResource } from "../hooks/useApiResource";
import type { SkylarUpdateState } from "../desktop";

function useSkylarUpdater() {
  const bridge = React.useMemo(
    () => (typeof window === "undefined" ? undefined : window.skylarUpdater),
    [],
  );
  const [state, setState] = React.useState<SkylarUpdateState | null>(null);
  const [busy, setBusy] = React.useState(false);

  React.useEffect(() => {
    if (!bridge) {
      return undefined;
    }
    let active = true;
    bridge.getState()
      .then((nextState) => {
        if (active) {
          setState(nextState);
        }
      })
      .catch(() => undefined);
    const unsubscribe = bridge.onStatus((nextState) => {
      if (active) {
        setState(nextState);
      }
    });
    return () => {
      active = false;
      unsubscribe();
    };
  }, [bridge]);

  const run = React.useCallback(
    async (action: "check" | "download" | "install") => {
      if (!bridge) {
        return;
      }
      setBusy(true);
      try {
        const nextState = await (action === "check"
          ? bridge.checkForUpdates()
          : action === "download"
            ? bridge.downloadUpdate()
            : bridge.installUpdate());
        setState(nextState);
      } finally {
        setBusy(false);
      }
    },
    [bridge],
  );

  return {
    available: Boolean(bridge),
    busy,
    state,
    check: () => run("check"),
    download: () => run("download"),
    install: () => run("install"),
  };
}

function DesktopUpdateCard() {
  const updater = useSkylarUpdater();

  if (!updater.available || !updater.state) {
    return null;
  }

  const { state } = updater;
  const status = state.status;
  const updateVersion = state.updateInfo?.version;
  const percent = Math.round(state.progress?.percent || 0);
  const isBusy = updater.busy || ["checking", "downloading", "installing"].includes(status);
  const canDownload = status === "available";
  const canInstall = status === "downloaded";
  const canCheck = !["checking", "downloading", "installing"].includes(status);
  const alertType = status === "error" ? "error" : status === "available" || status === "downloaded" ? "warning" : "info";

  return (
    <div className={`desktop-update-card ${status}`}>
      <div>
        <Space size={8} wrap>
          <span className="desktop-update-title">Desktop update</span>
          <Tag color={state.supported ? "blue" : "default"}>v{state.version || "dev"}</Tag>
          {updateVersion ? <Tag color="gold">new v{updateVersion}</Tag> : null}
        </Space>
        <Alert
          className="desktop-update-alert"
          type={alertType}
          showIcon
          message={state.error || state.message || "Ready to check for updates."}
        />
        {status === "downloading" ? (
          <Progress percent={percent} size="small" status="active" />
        ) : null}
      </div>
      <Space wrap>
        {canDownload ? (
          <Button type="primary" loading={isBusy} onClick={updater.download}>
            Update now
          </Button>
        ) : canInstall ? (
          <Button type="primary" loading={isBusy} onClick={updater.install}>
            Restart to install
          </Button>
        ) : (
          <Button loading={isBusy} disabled={!state.supported || !canCheck} onClick={updater.check}>
            Check update
          </Button>
        )}
      </Space>
    </div>
  );
}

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
        <DesktopUpdateCard />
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
