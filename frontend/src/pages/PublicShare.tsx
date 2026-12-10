import { useState } from "react";
import { useParams } from "react-router-dom";
import {
  Button,
  Card,
  Input,
  Space,
  Typography,
  message,
} from "antd";
import { DownloadOutlined, FileOutlined } from "@ant-design/icons";
import { authShare, shareDownloadUrl, sharePreviewUrl, type ShareAuthResult } from "../api/share";
import { formatBytes, formatDateTime } from "../utils/format";

/** 公开分享访问页（M5.7）：免登录，输提取码 → 文件信息 → 预览/下载。 */
export default function PublicShare() {
  const { token = "" } = useParams();
  const [code, setCode] = useState("");
  const [authed, setAuthed] = useState<ShareAuthResult | null>(null);
  const [loading, setLoading] = useState(false);

  const submit = async () => {
    if (!code.trim()) return;
    setLoading(true);
    try {
      setAuthed(await authShare(token, code.trim()));
    } catch (e) {
      message.error((e as Error).message);
    } finally {
      setLoading(false);
    }
  };

  const dlUrl = authed ? shareDownloadUrl(token, authed.session_token) : "";
  const pvUrl = authed ? sharePreviewUrl(token, authed.session_token) : "";

  const previewInline = () => {
    // 新标签打开预览（inline 响应带 CSP，浏览器按 Content-Type 渲染）
    window.open(pvUrl, "_blank", "noopener,noreferrer");

  };

  return (
    <div className="auth-page">
      <Card className="auth-card" title={<Space><FileOutlined /> 文件分享</Space>}>
        {!authed ? (
          <Space direction="vertical" size="middle" style={{ width: "100%" }}>
            <Typography.Text type="secondary">
              输入提取码查看文件。
            </Typography.Text>
            <Input
              size="large"
              placeholder="提取码" aria-label="提取码"
              value={code}
              onChange={(e) => setCode(e.target.value)}
              onPressEnter={() => void submit()}
              maxLength={16}
              style={{ letterSpacing: 4, textAlign: "center", fontWeight: 600 }}
            />
            <Button type="primary" size="large" block loading={loading} onClick={() => void submit()}>
              访问文件
            </Button>
          </Space>
        ) : (
          <Space direction="vertical" size="middle" style={{ width: "100%" }}>
            <div>
              <Typography.Title level={4} style={{ margin: 0, wordBreak: "break-all" }}>
                {authed.file.name}
              </Typography.Title>
              <Typography.Text type="secondary">
                {formatBytes(authed.file.size)}
                {authed.file.updated_at ? ` · ${formatDateTime(authed.file.updated_at)}` : ""}
              </Typography.Text>
            </div>
            <Space>
              <Button type="primary" icon={<DownloadOutlined />} href={dlUrl} target="_blank">
                下载
              </Button>
              <Button onClick={previewInline}>在线预览</Button>
            </Space>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              分享取消后，链接失效。
            </Typography.Text>
          </Space>
        )}
      </Card>
    </div>
  );
}
