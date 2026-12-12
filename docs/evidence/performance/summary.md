# 性能压测报告（M9.2 + T10/T11 专项）

> **阅读规则：本文“一、当前结论”是唯一有效的验收结论，每项均标注测试轮次、配置与
> 原始文件。“二、历史与勘误”中列出的已作废轮次不得引用为验收依据。**

- 环境：Windows 11 / Docker Desktop(WSL2, 7.6GiB) / 5 容器本机栈；入口 nginx :8080 全链路
- 工具：Locust 2.29.1；配置：`RATE_LIMIT_ENABLED=true`，下载额度 rate=2MiB/s、桶=8MiB
- 复现命令见文末

## 一、当前结论（唯一有效）

### 1. 元数据与吞吐基线 — 轮次 `production-50u-v3`

50 并发用户（各自独立账号与空间，隔离模型）、60s、经 nginx 全链路。
原始文件：`production-50u-v3_stats.csv` / `_failures.csv`（本目录）。

| 指标 | 数值 | 判定 |
|---|---|---|
| 总请求 | 4103 / 60s（~68 RPS） | — |
| **失败合计** | **0**（无 500、无哈希不符） | ✅ |
| 列表接口 P95 | **31ms** | ✅（内部目标 ≤500ms） |
| 1MiB 上传 P95 | **120ms**（423 次 0 失败） | ✅ |
| 下载 930 次 | 200 与 429 均计入成功，0 次 SHA-256 不符 | ✅ 内容一致性 |
| 服务端 ERROR 日志 | 0 | ✅ |

### 2. 下载额度控制证据 — 轮次 `production-50u-final`

50 并发用户**共享 demo 账号**（同一额度桶竞争）时下载出现 **742 次显式 429**
（原始文件：`production-50u-final_failures.csv`）——这是额度控制按设计生效的
直接证据（额度不足 → 429 + Retry-After），不是故障。

### 3. 大文件可靠性（T10）— `t10-1gib.log` / `t10-5gib.log`

| 指标 | 1GiB | 5GiB |
|---|---|---|
| 分片数 | 128 × 8MiB | 640 × 8MiB |
| 断点恢复（25%/75% 两处断网） | ✓ | ✓ |
| 坏分片注入 | 422/3003 拒绝 ✓ | ✓ |
| complete 全量核验 | 6s | 38s |
| 端到端回读 SHA-256 | 1.00GiB 一致 ✓ | 5.00GiB 一致 ✓ |
| 总耗时 | 36s | 3.1 min |

### 4. 并发完成唯一性（T11）— `t11_concurrent.py` 输出

20 线程并发 complete 同一任务（真 MySQL FOR UPDATE 生效）：**20/20 全 200、
唯一 version_id、恰 1 次真正提交**。

## 二、历史与勘误（不得引用为验收依据）

| 轮次/文件 | 问题 | 处置 |
|---|---|---|
| `run1_*`（首轮 10u） | 下载任务 `r.status` 属性不存在 → 875 次脚本异常，**下载完整性校验未执行**；上传基准 `.bin` 被白名单拒绝 | 脚本已修（`status_code` + `.txt`）；数据作废 |
| `production-50u-final` 的“下载完整性” | 同上缺陷——**该轮下载均未经哈希校验**；50 个 seed 同名 409 为并发播种预期冲突 | “下载校验通过”声明撤回；429 计数保留为限速生效证据 |
| `verify-download-hash_*` / `verify-check_*` | 校验分支已执行，但多用户共享 demo 账号时 `DL_SHA` 全局键错位 → 173 次哈希“不符”（校验键错位，非内容损坏） | 哈希键改为自持（per-user 文件）；该两轮作废 |
| `production-50u-v2` | 3×500：`resolve_or_register` 去重快照读竞态（REPEATABLE READ） | 产品已修（FOR UPDATE 锁定读 + SAVEPOINT 兜底）；复跑 `production-50u-v3` 0×500 |

## 三、压测发现并修复的产品缺陷（均已验证）

1. 20 并发 complete 同一任务 → 13×500：任务行锁提前释放（VERIFYING 中间提交）；
   修复为任务行锁贯穿 complete 全程 → 复跑 20/20 全 200 幂等；
2. 同内容并发上传去重快照读竞态 → 锁定读 + SAVEPOINT 兜底 → 复跑 0×500；
3. 对账循环 aware/naive datetime 比较崩溃 → 统一 naive；
4. 并发同名单请求上传 500（IntegrityError 未转 409）→ 已修；
5. outbox 单事件失败污染会话 + 全文索引 TEXT 列 1406 溢出 → 逐行回滚重排 +
   抽取上限 60KB。

## 四、复现命令

```bash
# 基线（10 并发）
LOCUST_USERNAME=demo LOCUST_PASSWORD=Demo12345678   backend/.venv/Scripts/locust -f scripts/locustfile.py --headless   -u 10 -r 2 -t 45s --csv docs/evidence/performance/<name> --host http://127.0.0.1:8080
# 生产并发（50 并发）
... -u 50 -r 5 -t 60s --csv docs/evidence/performance/<name> --host http://127.0.0.1:8080
```
