import React from "react";
import ReactDOM from "react-dom/client";
import { ConfigProvider } from "antd";
import "antd/dist/reset.css";
import App from "./App";
import "./styles.css";

ReactDOM.createRoot(document.getElementById("root") as HTMLElement).render(
  <React.StrictMode>
    <ConfigProvider
      theme={{
        token: {
          colorPrimary: "#47627e",
          colorSuccess: "#2f6b58",
          colorWarning: "#b57a39",
          colorError: "#b74b52",
          colorInfo: "#47627e",
          colorBgBase: "#f4f1eb",
          colorTextBase: "#203042",
          colorBorder: "#d7dfe6",
          borderRadius: 18,
          borderRadiusLG: 24,
          fontFamily: '"IBM Plex Sans", "Avenir Next", "Segoe UI", "PingFang SC", "Hiragino Sans GB", sans-serif',
          boxShadowSecondary: "0 22px 46px rgba(36, 58, 78, 0.08)",
        },
        components: {
          Layout: {
            bodyBg: "#f4f1eb",
            headerBg: "transparent",
            siderBg: "#f3efe8",
          },
          Card: {
            borderRadiusLG: 24,
            headerFontSize: 16,
          },
          Input: {
            activeBorderColor: "#56738e",
            hoverBorderColor: "#7d94a8",
          },
          Table: {
            headerBg: "#f7f4ee",
            rowHoverBg: "#f7fafc",
            borderColor: "#d7dfe6",
          },
          Menu: {
            itemBg: "transparent",
            itemHoverBg: "#edf3f8",
            itemSelectedBg: "#e4eef6",
            itemSelectedColor: "#203042",
          },
          Collapse: {
            headerBg: "#f7f4ee",
            contentBg: "#ffffff",
          },
        },
      }}
    >
      <App />
    </ConfigProvider>
  </React.StrictMode>
);
