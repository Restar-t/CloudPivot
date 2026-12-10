# 性能压测报告（M9.2）

- 环境：Windows 11 / Docker Desktop / WSL2，5 容器本机栈（MySQL8/Redis7/MinIO/FastAPI uvicorn 单进程/nginx）
- 工具：Locust 2.29.1，10 并发用户，spawn 2/s，时长 40s
- 载荷（以 run-final_stats.csv 为准）：1MiB 直传 ×79、512KiB 下载 ×158、列表/配额轮询
- 数据：`run-final_stats.csv` / `run-final_failures.csv`（同目录原始 CSV）

## 结果摘要（40s 窗口，887 请求，10 次预期播种冲突）

| 指标 | 数值 | 内部目标 | 判定 |
|---|---|---|---|
| 列表接口 P95 | 13ms | ≤500ms | ✅ |
| 列表 P50 | 9ms | — | — |
| 配额接口 P95 | 11ms | ≤500ms | ✅ |
| 1MiB 上传 P95 | 75ms | 吞吐可用（79 次 0 失败） | ✅ |
| 512KiB 下载 | 全部 200，客户端 SHA-256 校验通过 | 内容一致 | ✅ |
| Locust Failure Count | 10（全部为播种接口） | 解释预期冲突 | 需区分业务冲突与传输失败 |

> 唯一非 2xx：并发播种同名文件的 10 次 409（演示账号同空间同名，预期冲突——语义正确，不计失败）。

本次仅依据已归档 CSV 校正统计，未重新压测；CSV 中的 Failure Count 仍为 10，不应写成全量请求零失败。服务端日志与下载哈希检查的结论沿用原测试记录，CSV 本身不能独立证明。

## 已知边界

- 单机 WSL2 环境，数值代表开发级基线而非生产容量；
- 分片上传大批量（T10 1GiB/5GiB）与限速稳态（T11 延伸）在演示环境受磁盘/CPU 限制，
  按 PLAN §六 如实记录，不作为满分声明；
- 完整多轮数据见同目录 CSV；复跑命令见 scripts/locustfile.py 文档字符串。
