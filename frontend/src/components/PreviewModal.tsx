import { useEffect, useState } from "react";
import { Alert, Button, Modal, Spin, Typography } from "antd";
import axios from "axios";
import { useAuthStore } from "../stores/auth";
import { downloadFile } from "../api/transfer";

interface Props {
  open: boolean;
  file: { id: number; name: string } | null;
  onClose: () => void;
}
type Preview = { kind: "loading" | "image" | "pdf" | "text" | "download" | "error"; url?: string; text?: string };

export default function PreviewModal({ open, file, onClose }: Props) {
  const [preview, setPreview] = useState<Preview>({ kind: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [downloading, setDownloading] = useState(false);
  useEffect(() => {
    if (!open || !file) return;
    const controller = new AbortController();
    let objectUrl = "";
    setPreview({ kind: "loading" });
    void (async () => {
      try {
        const { accessToken } = useAuthStore.getState();
        const response = await axios.get(`/api/files/${file.id}/preview`, {
          responseType: "blob", signal: controller.signal,
          headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
        });
        const type = String(response.headers["content-type"] ?? "");
        const attachment = String(response.headers["content-disposition"] ?? "").includes("attachment");
        const blob = response.data as Blob;
        if (controller.signal.aborted) return;
        if (attachment) { setPreview({ kind: "download" }); return; }
        if (type.startsWith("image/") || type.startsWith("application/pdf")) {
          objectUrl = URL.createObjectURL(blob);
          setPreview({ kind: type.startsWith("image/") ? "image" : "pdf", url: objectUrl });
        } else if (type.startsWith("text/")) {
          const bytes = await blob.arrayBuffer();
          let text: string;
          try { text = new TextDecoder("utf-8", { fatal: true }).decode(bytes); }
          catch { text = new TextDecoder("gbk").decode(bytes); }
          if (!controller.signal.aborted) setPreview({ kind: "text", text });
        } else setPreview({ kind: "download" });
      } catch {
        if (!controller.signal.aborted) setPreview({ kind: "error" });
      }
    })();
    return () => { controller.abort(); if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [open, file?.id, attempt]);

  const download = async () => {
    if (!file) return;
    setDownloading(true);
    try { await downloadFile(file.id, file.name); }
    catch { setPreview({ kind: "error" }); }
    finally { setDownloading(false); }
  };
  return (
    <Modal title={file?.name ?? "预览"} open={open} onCancel={onClose} footer={null} width={760} destroyOnClose>
      {preview.kind === "loading" && <Spin style={{ display: "block", margin: "48px auto" }} />}
      {preview.kind === "image" && <div style={{ textAlign: "center" }}><img src={preview.url} alt={file?.name} style={{ maxWidth: "100%", maxHeight: "65vh" }} /></div>}
      {preview.kind === "pdf" && <iframe title={file?.name ?? "PDF 预览"} src={preview.url} style={{ width: "100%", height: "65vh", border: 0 }} />}
      {preview.kind === "text" && <pre style={{ maxHeight: "65vh", overflow: "auto", whiteSpace: "pre-wrap", overflowWrap: "anywhere", background: "#f7f8fa", padding: 16, borderRadius: 6 }}>{preview.text}</pre>}
      {preview.kind === "download" && <div style={{ padding: "32px 0", textAlign: "center" }}><Typography.Paragraph type="secondary">此文件暂不支持预览。</Typography.Paragraph><Button onClick={() => void download()} loading={downloading}>下载文件</Button></div>}
      {preview.kind === "error" && <Alert type="error" showIcon message="预览加载失败" action={<Button size="small" onClick={() => setAttempt((n) => n + 1)}>重试</Button>} />}
    </Modal>
  );
}
