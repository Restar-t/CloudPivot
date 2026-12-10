import { useCallback, useEffect, useState } from "react";
import { Alert, Button, Card, Empty, Table, Tag } from "antd";
import { ReloadOutlined } from "@ant-design/icons";
import { listAlerts, type AlertItem } from "../api/spaces";
import { formatDateTime } from "../utils/format";

const TYPE_LABELS: Record<string, string> = {
  LOGIN_BRUTE_FORCE: "登录爆破锁定",
  SHARE_CODE_BRUTE_FORCE: "提取码爆破锁定",
  REF_COUNT_MISMATCH: "引用计数偏差（已修复）",
  REFERENCED_OBJECT_MISSING: "被引用对象缺失",
  OUTBOX_DELIVERY_FAILED: "事件投递失败",
};

/** 告警页（M8.4）：爆破/对账偏差/对象缺失/投递失败 落库展示。 */
export default function Alerts() {
  const [items, setItems] = useState<AlertItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setItems((await listAlerts()).items);
    } catch {
      setItems([]);
      setError("告警加载失败，请确认拥有系统告警权限后重试。");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <Card
      title="告警"
      extra={<Button icon={<ReloadOutlined />} onClick={() => void load()}>刷新</Button>}
    >
      <Table<AlertItem>
        title={error ? () => <Alert type="error" showIcon message={error} /> : undefined}
        scroll={{ x: 700 }}
        rowKey="id"
        loading={loading}
        dataSource={items}
        locale={{ emptyText: <Empty description="暂无告警" /> }}
        pagination={{ showSizeChanger: true, showTotal: (t) => `共 ${t} 条` }}
        columns={[
          {
            title: "类型",
            dataIndex: "type",
            width: 200,
            render: (t: string) => <Tag color="orange">{TYPE_LABELS[t] ?? t}</Tag>,
          },
          { title: "详情", dataIndex: "detail", ellipsis: true },
          { title: "状态", dataIndex: "status", width: 90,
            render: (s: string) => (s === "OPEN" ? <Tag color="red">未处理</Tag> : <Tag>已处理</Tag>) },
          { title: "时间", dataIndex: "created_at", width: 170, render: (v: string) => formatDateTime(v) },
        ]}
      />
    </Card>
  );
}
