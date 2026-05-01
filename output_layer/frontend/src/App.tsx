// Main SPA shell that routes between dashboard pages and refreshes data from websocket events.

import React, { useEffect, useState } from "react";
import Dashboard from "./pages/Dashboard";
import Risks from "./pages/Risks";
import Tasks from "./pages/Tasks";
import MailReply from "./pages/MailReply";
import DocDrafts from "./pages/DocDrafts";
import ExecutiveMemory from "./pages/ExecutiveMemory";
import Briefings from "./pages/Briefings";
import Search from "./pages/Search";
import Settings from "./pages/Settings";
import DesktopSetup from "./pages/DesktopSetup";
import AppLayout from "./components/Layout";
import { TaskCacheProvider } from "./contexts/TaskCacheContext";
import { DesktopSetupStatusPayload, getDesktopSetupStatus } from "./services/api";
import { buildWebSocketUrl } from "./services/websocket";
import { useOutputApiHealth } from "./hooks/useOutputApiHealth";
import { useWebSocket } from "./hooks/useWebSocket";

const DEFAULT_PAGE = "dashboard";
const PAGE_TITLES: Record<string, string> = {
  dashboard: "Command Center",
  risks: "Risk Intelligence",
  tasks: "Task Operations",
  "mail-reply": "Mail Reply",
  "doc-drafts": "Document Drafts",
  "executive-memory": "Executive Memory",
  briefings: "Executive Briefings",
  search: "Knowledge Q&A",
  settings: "Workspace Settings",
  setup: "Setup",
};

function currentPageFromHash() {
  // The app uses hash routing so the static and dev-server deployments share one simple router.
  const raw = window.location.hash.replace(/^#\/?/, "");
  return raw || DEFAULT_PAGE;
}

export default function App() {
  const [page, setPage] = useState(currentPageFromHash());
  const { connected, latestMessage } = useWebSocket(buildWebSocketUrl());
  const { healthy: apiHealthy, error: apiError } = useOutputApiHealth();
  const [refreshToken, setRefreshToken] = useState(0);
  const [setupStatus, setSetupStatus] = useState<DesktopSetupStatusPayload | null>(null);

  useEffect(() => {
    const onHashChange = () => setPage(currentPageFromHash());
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  useEffect(() => {
    // Any websocket payload is treated as a cache-bust signal for page-level data fetches.
    if (latestMessage) {
      setRefreshToken((value) => value + 1);
    }
  }, [latestMessage]);

  useEffect(() => {
    getDesktopSetupStatus()
      .then((payload) => {
        setSetupStatus(payload);
        if (!payload.setup_complete && currentPageFromHash() !== "setup") {
          window.location.hash = "setup";
          setPage("setup");
        }
      })
      .catch(() => undefined);
  }, []);

  const goTo = (nextPage: string) => {
    window.location.hash = nextPage;
    setPage(nextPage);
  };

  useEffect(() => {
    const pageLabel = PAGE_TITLES[page] || "Control Center";
    document.title = `Skylar | ${pageLabel}`;
  }, [page]);

  let content = <Dashboard refreshToken={refreshToken} />;
  if (page === "risks") {
    content = <Risks refreshToken={refreshToken} />;
  } else if (page === "tasks") {
    content = <Tasks />;
  } else if (page === "mail-reply") {
    content = <MailReply refreshToken={refreshToken} />;
  } else if (page === "doc-drafts") {
    content = <DocDrafts refreshToken={refreshToken} />;
  } else if (page === "executive-memory") {
    content = <ExecutiveMemory refreshToken={refreshToken} />;
  } else if (page === "briefings") {
    content = <Briefings refreshToken={refreshToken} />;
  } else if (page === "search") {
    content = <Search refreshToken={refreshToken} />;
  } else if (page === "settings") {
    content = <Settings refreshToken={refreshToken} websocketConnected={connected} />;
  } else if (page === "setup") {
    content = <DesktopSetup refreshToken={refreshToken} />;
  }

  return (
    <TaskCacheProvider>
      <AppLayout
        currentPage={page}
        onNavigate={goTo}
        outputApiHealthy={apiHealthy}
        outputApiError={apiError}
        websocketConnected={connected}
        latestChannel={latestMessage?.channel}
        setupIncomplete={setupStatus ? !setupStatus.setup_complete : false}
      >
        <div key={page} className="page-enter">
          {content}
        </div>
      </AppLayout>
    </TaskCacheProvider>
  );
}
