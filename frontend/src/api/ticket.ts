/** 大文件下载（M9）：票据化原生下载。
 *
 * 流程：POST 票据端点（带 JWT，服务端校验权限并预扣下载额度，不足返回 429+Retry-After）
 * → 60s 一次性票据 → 触发浏览器原生 <a download>（流式写盘，前端内存零压力）。
 * 额度语义：请求级“下载额度控制”——预扣而非流内持续节流（见 known-limitations #12）。
 */
import axios from "axios";
import { request } from "./request";
import { useAuthStore } from "../stores/auth";

export interface DownloadTicket {
  ticket: string;
  ttl_seconds: number;
}

/** 从 axios 错误中提取限速信息（code 9005 + Retry-After 秒数）。 */
export function parseRateLimit(err: unknown): { retryAfter: number; message: string } | null {
  const e = err as { response?: { headers?: Record<string, string>; data?: { code?: number; message?: string } } ; message?: string };
  const headers = e?.response?.headers;
  const retryAfter = headers ? Number(headers["retry-after"]) : NaN;
  const code = e?.response?.data?.code;
  if (code === 9005 || Number.isFinite(retryAfter)) {
    return { retryAfter: Number.isFinite(retryAfter) ? retryAfter : 0, message: e?.message ?? "下载额度不足" };
  }
  return null;
}

/** 成员：签发单文件下载票据。429 → 抛出含 Retry-After 的错误（调用方提示用户）。 */
export async function getDownloadTicket(fileId: number): Promise<DownloadTicket> {
  return request.post(`/files/${fileId}/download-ticket`);
}

function triggerNativeDownload(url: string, filename: string): void {
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
}

/** 成员：原生下载单文件（先取票据再导航；浏览器流式写盘）。 */
export async function downloadNative(fileId: number, fallbackName: string): Promise<void> {
  const t = await getDownloadTicket(fileId);
  triggerNativeDownload(`/api/files/dl?ticket=${encodeURIComponent(t.ticket)}`, fallbackName);
}

/** 成员：原生 ZIP 批量下载（票据化）。 */
export async function downloadZipNative(fileIds: number[], fallbackName = "批量下载.zip"): Promise<void> {
  const { accessToken } = useAuthStore.getState();
  const resp = await axios.post(`/api/files/zip-ticket`, { file_ids: fileIds }, {
    headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
  });
  const ticket = resp.data?.data?.ticket;
  if (!ticket) throw new Error("打包请求失败");
  triggerNativeDownload(`/api/files/zip-dl?ticket=${encodeURIComponent(ticket)}`, fallbackName);
}
