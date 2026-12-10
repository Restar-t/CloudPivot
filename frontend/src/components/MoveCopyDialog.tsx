import { useEffect, useRef, useState } from "react";
import { Alert, Button, Modal, Space, Spin, Tree, Typography, message } from "antd";
import type { DataNode } from "antd/es/tree";
import type { SpaceItem } from "../api/spaces";
import { listChildren, moveFiles, copyFiles } from "../api/files";

interface Props {
  open: boolean;
  mode: "move" | "copy";
  fileIds: number[];
  spaceId?: number;
  spaces: SpaceItem[];
  onClose: () => void;
  onDone: (results: { ok: boolean }[]) => void;
}

interface FolderNode extends DataNode {
  children?: FolderNode[];
}

/** 移动/复制对话框：异步加载目录树（含根），选择目标后批量执行。 */
export default function MoveCopyDialog({ open, mode, fileIds, spaceId, spaces, onClose, onDone }: Props) {
  const [tree, setTree] = useState<FolderNode[]>([]);
  const [selected, setSelected] = useState<number | null>(null);
  const [loadingTree, setLoadingTree] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const [targetSpace, setTargetSpace] = useState<number | undefined>(spaceId);
  const [error, setError] = useState(false);
  const [retry, setRetry] = useState(0);
  const generation = useRef(0);

  useEffect(() => {
    if (!open) return;
    const writable = spaces.filter((space) => ["OWNER", "ADMIN", "EDITOR"].includes(space.role));
    setTargetSpace(mode === "move" || writable.some((space) => space.id === spaceId) ? spaceId : writable[0]?.id);
  }, [open, spaceId, mode, spaces]);

  const loadFolder = async (id: number, target = targetSpace): Promise<FolderNode[]> => {
    const nodes: FolderNode[] = [];
    let page = 1;
    while (true) {
      const data = await listChildren(id, { folder_only: true, page_size: 100, page, space_id: target });
      nodes.push(...data.items.map((f) => ({ key: f.id, title: f.name, isLeaf: false })));
      if (!data.items.length || nodes.length >= data.total) return nodes;
      page++;
    }
  };

  useEffect(() => {
    const current = ++generation.current;
    if (!open) return;
    setSelected(null); setTree([]); setError(false); setLoadingTree(true);
    void loadFolder(0, targetSpace).then((children) => {
      if (current === generation.current) setTree([{ key: 0, title: spaces.find((s) => s.id === targetSpace)?.name ?? "根目录", isLeaf: !children.length, children }]);
    }).catch(() => { if (current === generation.current) setError(true); })
      .finally(() => { if (current === generation.current) setLoadingTree(false); });
    return () => { generation.current++; };
    // Loading is scoped to the selected destination, never to a previous popup.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, targetSpace, retry]);

  const onLoadData = async (node: FolderNode): Promise<void> => {
    if (node.children?.length) return;
    const current = generation.current;
    const children = await loadFolder(Number(node.key));
    if (current !== generation.current) return;
    setTree((orig) => updateTree(orig, Number(node.key), children));
  };

  const updateTree = (nodes: FolderNode[], key: number, children: FolderNode[]): FolderNode[] =>
    nodes.map((n) =>
      n.key === key
        ? { ...n, children: children.length ? children : undefined, isLeaf: children.length === 0 }
        : n.children
          ? { ...n, children: updateTree(n.children as FolderNode[], key, children) }
          : n,
    );

  const onSubmit = async () => {
    if (selected === null) {
      message.warning("请先在目录树中选择目标文件夹");
      return;
    }
    setSubmitting(true);
    try {
      const r =
        mode === "move"
          ? await moveFiles(fileIds, selected, targetSpace)
          : await copyFiles(fileIds, selected, targetSpace);
      const ok = r.results.filter((x) => x.ok).length;
      const failed = r.results.filter((x) => !x.ok);
      if (failed.length === 0) {
        message.success(`${mode === "move" ? "移动" : "复制"}完成（${ok} 项）`);
      } else {
        message.warning(`${ok} 项成功，${failed.length} 项失败：${failed[0].message ?? ""}`);
      }
      onDone(r.results);
      onClose();
    } catch {
      // 拦截器已提示
    } finally {
      setSubmitting(false);
    }
  };

  const title = mode === "move" ? "移动到…" : "复制到…";

  return (
    <Modal
      title={
        <Space size="small">
          {title}
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            已选 {fileIds.length} 项
          </Typography.Text>
        </Space>
      }
      open={open}
      onCancel={onClose}
      onOk={() => void onSubmit()}
      confirmLoading={submitting}
      okText={mode === "move" ? "移动" : "复制"}
      okButtonProps={{ disabled: selected === null || loadingTree || error }}
      width={420}
    >
      {mode === "copy" && <select className="space-select" aria-label="目标空间" disabled={submitting} value={targetSpace ?? ""} style={{ width: "100%", marginBottom: 16 }} onChange={(event) => { setSelected(null); setTargetSpace(Number(event.currentTarget.value)); }}>
        {spaces.filter((s) => ["OWNER", "ADMIN", "EDITOR"].includes(s.role)).map((s) => <option key={s.id} value={s.id}>{s.type === "PERSONAL" ? "个人空间" : s.name}</option>)}
      </select>}
      {error && <Alert type="error" showIcon message="目录加载失败" action={<Button size="small" onClick={() => setRetry((n) => n + 1)}>重试</Button>} />}
      {loadingTree ? (
        <Spin style={{ display: "block", margin: "32px auto" }} />
      ) : (
        <Tree<FolderNode>
          treeData={tree}
          showLine
          defaultExpandAll
          selectedKeys={selected === null ? [] : [selected]}
          onSelect={(keys) => setSelected(keys.length ? Number(keys[0]) : null)}
          loadData={async (node) => {
            await onLoadData(node as FolderNode);
          }}
        />
      )}
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        {mode === "move" ? "仅可在当前空间内移动。" : "跨空间复制需源空间管理权限；同名文件自动保留两份。"}
      </Typography.Text>
    </Modal>
  );
}
