/** 空间与告警接口（M8）。 */
import { request } from "./request";

export interface SpaceItem {
  id: number;
  name: string;
  type: "PERSONAL" | "TEAM";
  role: "OWNER" | "ADMIN" | "EDITOR" | "VIEWER";
  owner_name: string;
  used_bytes: number;
  quota_bytes: number;
}

export interface MemberItem {
  user_id: number;
  username: string;
  role: "OWNER" | "ADMIN" | "EDITOR" | "VIEWER";
}

export function listSpaces(): Promise<SpaceItem[]> {
  return request.get("/spaces").then((data) => (data as unknown as { items: SpaceItem[] }).items);
}

export function createSpace(name: string): Promise<SpaceItem> {
  return request.post("/spaces", { name });
}

export function listMembers(spaceId: number): Promise<{ items: MemberItem[] }> {
  return request.get(`/spaces/${spaceId}/members`);
}

export function addMember(spaceId: number, username: string, role: string): Promise<MemberItem> {
  return request.post(`/spaces/${spaceId}/members`, { username, role });
}

export function changeMemberRole(spaceId: number, userId: number, role: string): Promise<MemberItem> {
  return request.patch(`/spaces/${spaceId}/members/${userId}`, { role });
}

export function removeMember(spaceId: number, userId: number): Promise<{ removed: boolean }> {
  return request.delete(`/spaces/${spaceId}/members/${userId}`);
}

// ---------- 告警 ----------
export function alertAccess(): Promise<{ allowed: boolean }> {
  return request.get("/alerts/access");
}

export interface AlertItem {
  id: number;
  type: string;
  detail: string;
  status: "OPEN" | "RESOLVED";
  created_at: string;
}

export function listAlerts(status?: string): Promise<{ items: AlertItem[] }> {
  return request.get("/alerts", { params: status ? { status } : {} });
}
