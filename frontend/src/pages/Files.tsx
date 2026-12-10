import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import {
  Breadcrumb,
  Button,
  Dropdown,
  Alert,
  Empty,
  Form,
  Input,
  Modal,
  Popconfirm,
  Progress,
  Space,
  Table,
  Tooltip,
  Typography,
  message,
} from "antd";
import {
  DeleteOutlined,
  DownloadOutlined,
  FileOutlined,
  FolderOutlined,
  FolderAddOutlined,
  ReloadOutlined,
  EditOutlined,
  UploadOutlined,
  ShareAltOutlined,
  EyeOutlined,
  HistoryOutlined,
  MoreOutlined,
} from "@ant-design/icons";
import type { TablePaginationConfig } from "antd";
import { createFolder, getPath, listChildren, renameFile, type FileItem } from "../api/files";
import {
  downloadFile,
  getQuota,
  precheckFile,
  trashFile,
  type QuotaInfo,
} from "../api/transfer";
import UploadPanel, { type UploadTask } from "../components/UploadPanel";
import ShareDialog from "../components/ShareDialog";
import VersionModal from "../components/VersionModal";
import PreviewModal from "../components/PreviewModal";
import MoveCopyDialog from "../components/MoveCopyDialog";
import MembersDialog from "../components/MembersDialog";
import { batchDelete } from "../api/files";
import { createSpace, listSpaces, type SpaceItem } from "../api/spaces";
import { downloadZip } from "../api/transfer";
import { formatBytes, formatDateTime } from "../utils/format";

type SortField = "name" | "size" | "uploaded_at";

/** 文件页（M2+M3）：面包屑 / 目录浏览 / 新建文件夹 / 重命名 / 上传 / 下载 / 删除进回收站 / 配额条。 */
export default function Files() {
  const { folderId } = useParams();
  const currentId = folderId ? Number(folderId) : 0;
  const navigate = useNavigate();
  const [modal, modalContext] = Modal.useModal();

  const [items, setItems] = useState<FileItem[]>([]);
  const [total, setTotal] = useState(0);
  const [path, setPath] = useState<{ id: number; name: string }[]>([{ id: 0, name: "根目录" }]);
  const [loading, setLoading] = useState(false);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [sort, setSort] = useState<SortField>("name");
  const [order, setOrder] = useState<"asc" | "desc">("asc");

  const [createOpen, setCreateOpen] = useState(false);
  const [createLoading, setCreateLoading] = useState(false);
  const [renameTarget, setRenameTarget] = useState<FileItem | null>(null);
  const [renameLoading, setRenameLoading] = useState(false);
  const [createForm] = Form.useForm<{ name: string }>();
  const [renameForm] = Form.useForm<{ new_name: string }>();

  // M3：上传队列 / 配额 / 正在下载的行
  const [uploadQueue, setUploadQueue] = useState<UploadTask[]>([]);
  const [quota, setQuota] = useState<QuotaInfo | null>(null);
  const [downloading, setDownloading] = useState<Set<number>>(new Set());
  const [zipping, setZipping] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  // M4：多选批量 / 移动复制对话框 / 搜索
  const [selectedIds, setSelectedIds] = useState<import("react").Key[]>([]);
  const [dialog, setDialog] = useState<"move" | "copy" | null>(null);
  const [shareFile, setShareFile] = useState<FileItem | null>(null);
  const [previewFile, setPreviewFile] = useState<FileItem | null>(null);
  const [versionFile, setVersionFile] = useState<FileItem | null>(null);
  const [spaces, setSpaces] = useState<SpaceItem[]>([]);
  const [params] = useSearchParams();
  const currentSpaceId = Number(params.get("space")) || null;
  const spaceQuery = currentSpaceId ? `?space=${currentSpaceId}` : "";
  const [teamOpen, setTeamOpen] = useState(false);
  const [teamLoading, setTeamLoading] = useState(false);
  const [teamForm] = Form.useForm<{ name: string }>();
  const [loadError, setLoadError] = useState(false);
  const loadSequence = useRef(0);
  const [membersOpen, setMembersOpen] = useState(false);

  const load = useCallback(async () => {
    const sequence = ++loadSequence.current;
    setLoading(true);
    setLoadError(false);
    try {
      const data = await listChildren(currentId, { page, page_size: pageSize, sort, order, space_id: currentSpaceId ?? undefined });
      const nextPath = await getPath(currentId, currentSpaceId ?? undefined);
      if (sequence !== loadSequence.current) return;
      setPath(nextPath);
      setItems(data.items);
      setTotal(data.total);

    } catch {
      if (sequence === loadSequence.current) { setItems([]); setTotal(0); setLoadError(true); }
    } finally {
      if (sequence === loadSequence.current) setLoading(false);
    }
  }, [currentId, page, pageSize, sort, order, currentSpaceId]);

  useEffect(() => {
    setPage(1);
    setSelectedIds([]);
    setItems([]);
  }, [currentId, currentSpaceId]);

  useEffect(() => () => { loadSequence.current++; }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const loadQuota = useCallback(async () => {
    try {
      setQuota(await getQuota());
    } catch {
      // 配额读取失败不阻塞页面
    }
  }, []);

  useEffect(() => {
    void loadQuota();
    void (async () => {
      try {
        setSpaces(await listSpaces());
      } catch {
        // 拦截器已提示
      }
    })();
  }, [loadQuota]);

  // ---------- M3：上传 / 下载 / 删除 ----------
  const onPickFiles = (list: FileList | null) => {
    if (!list) return;
    const accepted: UploadTask[] = [];
    Array.from(list).forEach((file) => {
      const problem = precheckFile(file);
      if (problem) {
        message.warning(`「${file.name}」${problem}`);
        return;
      }
      accepted.push({ uid: `${Date.now()}-${Math.random().toString(16).slice(2)}`, file, parentId: currentId, spaceId: currentSpaceId ?? undefined });
    });
    if (accepted.length) setUploadQueue((q) => [...q, ...accepted]);
    if (fileInputRef.current) fileInputRef.current.value = ""; // 允许重复选同一文件
  };

  const onUploadFinished = async () => {
    await Promise.all([load(), loadQuota()]);
  };

  const removeUploadTask = (uid: string) =>
    setUploadQueue((q) => q.filter((t) => t.uid !== uid));

  const onDownload = async (item: FileItem) => {
    setDownloading((s) => new Set(s).add(item.id));
    try {
      await downloadFile(item.id, item.name);
    } catch (e) {
      message.error((e as Error).message || "下载失败");
    } finally {
      setDownloading((s) => {
        const next = new Set(s);
        next.delete(item.id);
        return next;
      });
    }
  };

  const onTrash = async (item: FileItem) => {
    try {
      const r = await trashFile(item.id);
      message.success(`「${r.name}」已移入回收站${r.trashed > 1 ? `（含 ${r.trashed} 项）` : ""}`);
      setSelectedIds([]);
      await Promise.all([load(), loadQuota()]);
    } catch {
      // 拦截器已提示
    }
  };

  // ---------- M4：批量操作 ----------
  const selectedNumeric = selectedIds.map(Number);

  const onBatchDelete = async () => {
    try {
      const r = await batchDelete(selectedNumeric);
      const ok = r.results.filter((x) => x.ok);
      const failed = r.results.filter((x) => !x.ok);
      if (failed.length === 0) {
        message.success(`已删除 ${ok.length} 项进回收站`);
      } else {
        message.warning(`${ok.length} 项成功，${failed.length} 项失败：${failed[0].message ?? ""}`);
      }
      setSelectedIds([]);
      await Promise.all([load(), loadQuota()]);
    } catch {
      // 拦截器已提示
    }
  };

  const onZip = async () => {
    setZipping(true);
    try {
      await downloadZip(selectedNumeric);
    } catch (e) {
      message.error((e as Error).message || "打包下载失败");
    } finally {
      setZipping(false);
    }
  };

  const onMoveCopyDone = async () => {
    setSelectedIds([]);
    await Promise.all([load(), loadQuota()]);
  };

  const onCreate = async ({ name }: { name: string }) => {
    setCreateLoading(true);
    try {
      await createFolder(currentId, name.trim(), currentSpaceId ?? undefined);
      message.success(`已创建文件夹「${name.trim()}」`);
      setCreateOpen(false);
      createForm.resetFields();
      await load();
    } catch {
      // 拦截器已提示（重名 2002 / 非法名 2003）
    } finally {
      setCreateLoading(false);
    }
  };

  const onRename = async ({ new_name }: { new_name: string }) => {
    if (!renameTarget) return;
    setRenameLoading(true);
    try {
      await renameFile(renameTarget.id, new_name.trim());
      message.success("已重命名");
      setRenameTarget(null);
      await load();
    } catch {
      // 拦截器已提示
    } finally {
      setRenameLoading(false);
    }
  };

  const onTableChange = (pagination: TablePaginationConfig, _f: unknown, sorter: unknown) => {
    setSelectedIds([]);
    const s = sorter as { columnKey?: string; order?: "ascend" | "descend" };
    if (s?.columnKey && s.order) {
      setSort(s.columnKey as SortField);
      setOrder(s.order === "descend" ? "desc" : "asc");
    }
    if (pagination.current) setPage(pagination.current);
    if (pagination.pageSize) setPageSize(pagination.pageSize);
  };

  const activeSpace = spaces.find((sp) => sp.id === (currentSpaceId ?? spaces.find((x) => x.type === "PERSONAL")?.id));
  const canManage = activeSpace?.type === "TEAM" && ["OWNER", "ADMIN"].includes(activeSpace.role);
  const readOnly = activeSpace?.role === "VIEWER";
  const shownUsage = activeSpace?.type === "TEAM" ? activeSpace.used_bytes : quota?.used_bytes;
  const shownQuota = activeSpace?.type === "TEAM" ? activeSpace.quota_bytes : quota?.quota_bytes;
  const createTeam = async ({ name }: { name: string }) => {
    setTeamLoading(true);
    try {
      const created = await createSpace(name.trim());
      setSpaces(await listSpaces());
      setTeamOpen(false); teamForm.resetFields();
      navigate(`/?space=${created.id}`);
    } catch { /* unified API feedback */ }
    finally { setTeamLoading(false); }
  };

  return (
    <section className="workspace-page" aria-label="文件">
      {modalContext}
      <header className="page-heading">
        <h1>文件</h1>
        <div className="heading-actions">
          <select aria-label="当前空间" value={currentSpaceId ?? activeSpace?.id ?? ""}
            onChange={(event) => {
              const id = Number(event.currentTarget.value);
              setPage(1); setSelectedIds([]);
              navigate(id === spaces.find((sp) => sp.type === "PERSONAL")?.id ? "/" : `/?space=${id}`);
            }} className="space-select">
            {spaces.length === 0 && <option value="">空间</option>}
            {spaces.map((sp) => <option key={sp.id} value={sp.id}>{sp.type === "PERSONAL" ? "个人空间" : sp.name}</option>)}
          </select>
          <Dropdown placement="bottomRight" trigger={["click"]} menu={{ items: [
            ...(canManage ? [{ key: "members", label: "管理成员", onClick: () => setMembersOpen(true) }] : []),
            { key: "team", label: "新建团队", onClick: () => setTeamOpen(true) },
          ] }}>
            <Button type="text" icon={<MoreOutlined />} aria-label="空间操作" />
          </Dropdown>
        </div>
      </header>
      <div className="file-toolbar">
        <Breadcrumb items={path.map((p) => ({ title: <Link to={`${p.id === 0 ? "/" : `/folders/${p.id}`}${spaceQuery}`}>{p.id === 0 ? "全部文件" : p.name}</Link> }))} />
        <div className="toolbar-actions">
          <Input.Search aria-label="搜索文件" placeholder="搜索文件" allowClear className="file-search"
            onSearch={(value) => navigate(`/search${value.trim() ? `?q=${encodeURIComponent(value.trim())}` : ""}`)} />
          <Tooltip title="刷新"><Button type="text" aria-label="刷新文件" loading={loading} icon={<ReloadOutlined />} onClick={() => void load()} /></Tooltip>
          <Tooltip title="新建文件夹"><Button aria-label="新建文件夹" icon={<FolderAddOutlined />} disabled={readOnly} onClick={() => setCreateOpen(true)} /></Tooltip>
          <Button type="primary" aria-label="上传" icon={<UploadOutlined />} disabled={readOnly} onClick={() => fileInputRef.current?.click()}>上传</Button>
          <input ref={fileInputRef} type="file" multiple hidden aria-label="选择上传文件" onChange={(e) => onPickFiles(e.target.files)} />
        </div>
      </div>
      {loadError && <Alert type="error" showIcon message="文件加载失败" action={<Button size="small" onClick={() => void load()}>重试</Button>} />}
      {selectedIds.length > 0 && (
        <div className="selection-toolbar" role="region" aria-label="已选文件操作">
          <Typography.Text>已选 {selectedIds.length} 项</Typography.Text>
          <Button size="small" icon={<DownloadOutlined />} loading={zipping} onClick={() => void onZip()}>
            下载
          </Button>
          <Button size="small" disabled={readOnly} onClick={() => setDialog("move")}>
            移动到…
          </Button>
          <Button size="small" onClick={() => setDialog("copy")}>
            复制到…
          </Button>
          <Popconfirm
            title={`删除选中的 ${selectedIds.length} 项？`}
            description="将移入回收站（可在回收站还原）。"
            okText="删除"
            cancelText="取消"
            okButtonProps={{ danger: true }}
            onConfirm={() => void onBatchDelete()}
          >
            <Button size="small" disabled={readOnly} danger icon={<DeleteOutlined />}>
              删除
            </Button>
          </Popconfirm>
          <Button size="small" type="text" onClick={() => setSelectedIds([])}>
            取消选择
          </Button>
        </div>
      )}
      <UploadPanel
        queue={uploadQueue}
        onFinished={() => void onUploadFinished()}
        onRemove={removeUploadTask}
      />
      <Table<FileItem>
      rowKey="id"
      className="file-table"
      tableLayout="fixed"
      loading={loading}
      dataSource={items}
      onChange={onTableChange}
      rowSelection={{
        selectedRowKeys: selectedIds,
        onChange: (keys) => setSelectedIds(keys),
      }}
      locale={{
        emptyText: <Empty description="暂无文件" />,
      }}
        pagination={{
          current: page,
          pageSize,
          total,
          showSizeChanger: true,
          showTotal: (t) => `共 ${t} 项`,
        }}
        columns={[
          {
            title: "名称",
            dataIndex: "name",
            key: "name",
            sorter: true,
            render: (_, item) => (
              <Button
                type="text"
                icon={item.is_folder ? <FolderOutlined /> : <FileOutlined />}
                onClick={() => item.is_folder ? navigate(`/folders/${item.id}${spaceQuery}`) : setPreviewFile(item)}
                className="file-name-button"
                aria-label={item.name}
                title={item.name}
              >
                <span
                  style={{
                    overflow: "hidden",
                    textOverflow: "ellipsis",
                    whiteSpace: "nowrap",
                  }}
                >
                  {item.name}
                </span>
              </Button>
            ),
          },
          {
            title: "大小",
            dataIndex: "size",
            key: "size",
            responsive: ["md"],
            width: 110,
            sorter: true,
            render: (v: number, item) => (item.is_folder ? "—" : formatBytes(v)),
          },
          {
            title: "修改时间",
            dataIndex: "updated_at",
            key: "uploaded_at",
            responsive: ["lg"],
            width: 170,
            sorter: true,
            render: (v: string) => formatDateTime(v),
          },
          {
            title: "", key: "actions", width: 96,
            render: (_, item) => (
              <Space size={0}>
                {!item.is_folder && <Tooltip title="下载"><Button type="text" aria-label={`下载 ${item.name}`} icon={<DownloadOutlined />} loading={downloading.has(item.id)} onClick={() => void onDownload(item)} /></Tooltip>}
                <Dropdown placement="bottomRight" trigger={["click"]} menu={{ items: [
                  ...(!item.is_folder ? [
                    { key: "preview", label: "预览", icon: <EyeOutlined />, onClick: () => setPreviewFile(item) },
                    { key: "versions", label: "版本历史", icon: <HistoryOutlined />, onClick: () => setVersionFile(item) },
                    { key: "share", label: "分享", icon: <ShareAltOutlined />, disabled: !["OWNER", "ADMIN"].includes(activeSpace?.role ?? "OWNER"), onClick: () => setShareFile(item) },
                  ] : []),
                  { key: "rename", label: "重命名", icon: <EditOutlined />, disabled: readOnly, onClick: () => { setRenameTarget(item); renameForm.setFieldsValue({ new_name: item.name }); } },
                  { key: "delete", label: "移到回收站", icon: <DeleteOutlined />, danger: true, disabled: readOnly, onClick: () => modal.confirm({ title: `将“${item.name}”移到回收站？`, content: "可在回收站还原。", okText: "移到回收站", cancelText: "取消", okButtonProps: { danger: true }, onOk: () => onTrash(item) }) },
                ] }}>
                  <Button type="text" aria-label={`更多操作 ${item.name}`} icon={<MoreOutlined />} />
                </Dropdown>
              </Space>
            ),
          },
        ]}
      />

      {shownUsage !== undefined && shownQuota !== undefined && <div className="storage-usage" aria-label="空间用量"><Progress percent={shownQuota > 0 ? Math.min(100, shownUsage / shownQuota * 100) : 0} showInfo={false} size="small" /><span>{formatBytes(shownUsage)} / {formatBytes(shownQuota)}</span></div>}

      <MoveCopyDialog
        open={dialog !== null}
        mode={dialog === "copy" ? "copy" : "move"}
        fileIds={selectedNumeric}
        spaceId={activeSpace?.id}
        spaces={spaces}
        onClose={() => setDialog(null)}
        onDone={() => void onMoveCopyDone()}
      />

      <MembersDialog
        open={membersOpen}
        space={(() => {
          const sp = spaces.find((x) => x.id === (currentSpaceId ?? spaces[0]?.id));
          return sp ? { id: sp.id, name: sp.name } : null;
        })()}
        onClose={() => setMembersOpen(false)}
      />
      <VersionModal
        open={versionFile !== null}
        file={versionFile}
        onClose={(changed) => {
          setVersionFile(null);
          if (changed) void Promise.all([load(), loadQuota()]);
        }}
      />
      <ShareDialog
        open={shareFile !== null}
        file={shareFile}
        onClose={() => setShareFile(null)}
      />
      <PreviewModal
        open={previewFile !== null}
        file={previewFile}
        onClose={() => setPreviewFile(null)}
      />

      <Modal title="新建团队" open={teamOpen} onCancel={() => setTeamOpen(false)} footer={null} destroyOnClose>
        <Form form={teamForm} layout="vertical" onFinish={createTeam}>
          <Form.Item name="name" label="名称" rules={[{ required: true, whitespace: true, message: "请输入团队名称" }, { max: 64, message: "最多 64 个字符" }]}><Input autoFocus /></Form.Item>
          <Button type="primary" htmlType="submit" block loading={teamLoading}>创建</Button>
        </Form>
      </Modal>
      <Modal
        title="新建文件夹"
        open={createOpen}
        onCancel={() => setCreateOpen(false)}
        footer={null}
        destroyOnClose
      >
        <Form form={createForm} layout="vertical" onFinish={onCreate}>
          <Form.Item
            name="name"
            label="文件夹名称"
            rules={[
              { required: true, message: "请输入名称" },
              { max: 255, message: "名称过长" },
              {
                pattern: /^[^\\\\/:*?"<>|]+$/,
                message: "名称不能包含 / \\ : * ? \" < > | 等字符",
              },
            ]}
          >
            <Input placeholder="例如：课程资料" autoFocus />
          </Form.Item>
          <Button type="primary" htmlType="submit" block loading={createLoading}>
            创建
          </Button>
        </Form>
      </Modal>

      <Modal
        title={`重命名「${renameTarget?.name ?? ""}」`}
        open={renameTarget !== null}
        onCancel={() => setRenameTarget(null)}
        footer={null}
        destroyOnClose
      >
        <Form form={renameForm} layout="vertical" onFinish={onRename}>
          <Form.Item
            name="new_name"
            label="新名称"
            rules={[
              { required: true, message: "请输入新名称" },
              { max: 255, message: "名称过长" },
              {
                pattern: /^[^\\\\/:*?"<>|]+$/,
                message: "名称不能包含 / \\ : * ? \" < > | 等字符",
              },
            ]}
          >
            <Input autoFocus />
          </Form.Item>
          <Button type="primary" htmlType="submit" block loading={renameLoading}>
            确认
          </Button>
        </Form>
      </Modal>
    </section>
  );
}
