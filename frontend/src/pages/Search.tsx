import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Button, Card, Empty, Input, Space, Table } from "antd";
import { DownloadOutlined, FolderOutlined, FileOutlined, SearchOutlined } from "@ant-design/icons";
import type { TablePaginationConfig } from "antd";
import { searchFiles, type FileItem } from "../api/files";
import { downloadFile } from "../api/transfer";
import PreviewModal from "../components/PreviewModal";
import { formatBytes, formatDateTime } from "../utils/format";

/** 搜索结果页（M4）：文件名匹配（含目录），点击目录可跳转。 */
export default function Search() {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const q = params.get("q") ?? "";

  const [previewFile, setPreviewFile] = useState<FileItem | null>(null);
  const [input, setInput] = useState(q);
  const [items, setItems] = useState<FileItem[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [loading, setLoading] = useState(false);
  const sequence = useRef(0);

  useEffect(() => {
    setInput(q);
  }, [q]);

  const run = useCallback(
    async (query: string, p: number, ps: number) => {
      const requestId = ++sequence.current;
      if (!query.trim()) {
        setLoading(false);
        setItems([]);
        setTotal(0);
        return;
      }
      setLoading(true);
      try {
        const data = await searchFiles(query.trim(), { page: p, page_size: ps });
        if (requestId !== sequence.current) return;
        setItems(data.items);
        setTotal(data.total);
      } catch {
        if (requestId === sequence.current) { setItems([]); setTotal(0); }
      } finally {
        if (requestId === sequence.current) setLoading(false);
      }
    },
    [],
  );

  useEffect(() => {
    void run(q, page, pageSize);
  }, [run, q, page, pageSize]);

  const submit = () => { setPage(1); setParams(input.trim() ? { q: input.trim() } : {}); };

  const onTableChange = (pagination: TablePaginationConfig) => {
    if (pagination.current) setPage(pagination.current);
    if (pagination.pageSize) setPageSize(pagination.pageSize);
  };

  return (
    <Card
      title={
        <Space>
          <SearchOutlined />
          {q ? `“${q}”` : "搜索文件"}
        </Space>
      }
    >
      <Space.Compact style={{ width: "100%", maxWidth: 560, marginBottom: 16 }}>
        <Input
          placeholder="搜索文件" aria-label="搜索文件"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onPressEnter={submit}
          allowClear
        />
        <Button type="primary" icon={<SearchOutlined />} onClick={submit}>
          搜索
        </Button>
      </Space.Compact>

      <Table<FileItem>
        rowKey="id"
        scroll={{ x: 640 }}
        loading={loading}
        dataSource={items}
        onChange={onTableChange}
        locale={{ emptyText: <Empty description={q ? "无匹配结果" : "输入关键词开始搜索"} /> }}
        pagination={{ current: page, pageSize, total, showSizeChanger: true, showTotal: (t) => `共 ${t} 项` }}
        columns={[
          {
            title: "名称",
            dataIndex: "name",
            key: "name",
            render: (_, item) => (
              <Button
                type="text"
                icon={item.is_folder ? <FolderOutlined /> : <FileOutlined />}
                aria-label={item.name}
                onClick={() => item.is_folder ? navigate(`/folders/${item.id}`) : setPreviewFile(item)}
                style={{ maxWidth: 420, justifyContent: "flex-start" }}
              >
                <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                  {item.name}
                </span>
              </Button>
            ),
          },
          {
            title: "大小",
            dataIndex: "size",
            key: "size",
            width: 100,
            render: (v: number, item) => (item.is_folder ? "—" : formatBytes(v)),
          },
          {
            title: "修改时间",
            dataIndex: "updated_at",
            key: "time",
            width: 160,
            render: (v: string) => formatDateTime(v),
          },
          {
            title: "操作",
            key: "actions",
            width: 90,
            render: (_, item) =>
              !item.is_folder ? (
                <Button
                  size="small"
                  icon={<DownloadOutlined />}
                  onClick={() => void downloadFile(item.id, item.name)}
                >
                  下载
                </Button>
              ) : (
                null
              ),
          },
        ]}
      />
      <PreviewModal open={previewFile !== null} file={previewFile} onClose={() => setPreviewFile(null)} />
    </Card>
  );
}
