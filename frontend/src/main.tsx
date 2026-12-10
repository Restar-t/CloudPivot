import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import App from "./App";
import "./index.css";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <ConfigProvider locale={zhCN} button={{ autoInsertSpace: false }} theme={{
      token: { motion: false, colorPrimary: "#3568c0", colorInfo: "#3568c0", colorText: "#25272c", colorTextSecondary: "#686d76", colorTextPlaceholder: "#70757e", colorBorder: "#dfe1e5", colorBgLayout: "#f7f8fa", borderRadius: 7, controlHeight: 34, fontSize: 14 },
      components: { Button: { primaryShadow: "none", defaultShadow: "none" }, Table: { headerBg: "#fff", headerColor: "#686d76", rowHoverBg: "#f7f8fa", cellPaddingBlock: 13 }, Card: { headerFontSize: 22, headerHeight: 76 } },
    }}>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </ConfigProvider>
  </React.StrictMode>,
);
