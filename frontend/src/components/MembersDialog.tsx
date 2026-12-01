import { useCallback, useEffect, useState } from "react";
import {
  Button, Input, Modal, Popconfirm, Select, Space, Table, Tag, Typography, message,
} from "antd";
import { listMembers, addMember, changeMemberRole, removeMember, type MemberItem } from "../api/spaces";

interface Props {
  open: boolean;
  space: { id: number; name: string } | null;
  onClose: () => void;
}

const ROLE_TAG: Record<string, "red" | "orange" | "blue" | "default"> = {
  OWNER: "red", ADMIN: "orange", EDITOR: "blue", VIEWER: "default",
};

/** 成员管理弹窗（M8.5）：增删改角色（ADMIN+；OWNER 行只读）。 */
export default function MembersDialog({ open, space, onClose }: Props) {
  const [members, setMembers] = useState<MemberItem[]>([]);
  const [username, setUsername] = useState("");
  const [role, setRole] = useState("VIEWER");
  const [loading, setLoading] = useState(false);

  const load = useCallback(async (spaceId: number) => {
    setLoading(true);
    try {
      setMembers((await listMembers(spaceId)).items);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (open && space) void load(space.id);
  }, [open, space, load]);

  const onAdd = async () => {
    if (!space || !username.trim()) return;
    try {
      await addMember(space.id, username.trim(), role);
      message.success(`已添加 ${username.trim()}`);
      setUsername("");
      await load(space.id);
    } catch {
      // 拦截器已提示
    }
  };

  const onRoleChange = async (userId: number, newRole: string) => {
    if (!space) return;
    try {
      await changeMemberRole(space.id, userId, newRole);
      message.success("角色已更新");
      await load(space.id);
    } catch {
      // 拦截器已提示
    }
  };

  const onRemove = async (userId: number) => {
    if (!space) return;
    try {
      await removeMember(space.id, userId);
      message.success("成员已移除");
      await load(space.id);
    } catch {
      // 拦截器已提示
    }
  };

  return (
    <Modal
      title={`成员管理「${space?.name ?? ""}」`}
      open={open}
      onCancel={onClose}
      footer={null}
      width={560}
      destroyOnClose
    >
      <Space style={{ width: "100%", marginBottom: 12 }}>
        <Input
          placeholder="用户名"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          style={{ width: 180 }}
        />
        <Select value={role} onChange={setRole} style={{ width: 110 }}
          options={[{ value: "VIEWER", label: "VIEWER" }, { value: "EDITOR", label: "EDITOR" }, { value: "ADMIN", label: "ADMIN" }]} />
        <Button type="primary" onClick={() => void onAdd()}>添加成员</Button>
      </Space>
      <Table<MemberItem>
        rowKey="user_id"
        loading={loading}
        dataSource={members}
        pagination={false}
        size="small"
        columns={[
          { title: "用户名", dataIndex: "username" },
          {
            title: "角色", dataIndex: "role", width: 140,
            render: (r: string, item) =>
              r === "OWNER" ? (
                <Tag color={ROLE_TAG[r]}>OWNER</Tag>
              ) : (
                <Select
                  value={r} size="small" style={{ width: 100 }}
                  onChange={(v) => void onRoleChange(item.user_id, v)}
                  options={Object.keys(ROLE_TAG).filter((x) => x !== "OWNER").map((x) => ({ value: x, label: x }))}
                />
              ),
          },
          {
            title: "操作", width: 90,
            render: (_, item) =>
              item.role === "OWNER" ? (
                <Typography.Text type="secondary">空间所有者</Typography.Text>
              ) : (
                <Popconfirm title={`移除 ${item.username}？`} okText="移除" cancelText="取消"
                  okButtonProps={{ danger: true }} onConfirm={() => void onRemove(item.user_id)}>
                  <Button size="small" danger>移除</Button>
                </Popconfirm>
              ),
          },
        ]}
      />
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        权限说明：VIEWER 只读 / EDITOR 可写 / ADMIN 可管理成员与分享；OWNER 不可变更或移除。
      </Typography.Text>
    </Modal>
  );
}
