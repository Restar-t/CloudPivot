# T10/T11 可靠性专项报告（M9 补充证据）

- 环境：Windows 11 / Docker Desktop(WSL2) 7.6GiB / C 盘余 110G；5 容器本机栈；入口走 nginx :8080 全链路
- 脚本：`scripts/t10_resume_1gib.py`（--gib 1/5）、`scripts/t11_concurrent.py`
- 原始日志：`t10-1gib.log` / `t10-5gib.log`（本目录）

## T10：1GiB / 5GiB 断点恢复（PLAN 场景 2 原型）

| 指标 | 1GiB | 5GiB |
|---|---|---|
| 分片数 | 128 × 8MiB | 640 × 8MiB |
| 断点 1·25% | 32 片后断网 | 160 片后断网 |
| 断点 2·75% | 96 片后断网 | 480 片后断网 |
| 坏分片注入（声明 sha≠实际） | 422/3003 拒绝 ✓ | 同左 ✓ |
| 恢复会话核对 | received/missing 精确 | 同左 ✓ |
| complete 全量核验 | 6s 通过 | 38s 通过 |
| 端到端回读 SHA-256 | 1.00GiB 一致 ✓ | 5.00GiB 一致 ✓ |
| 总耗时 | 36s | 3.1 min |

断网语义：中止发送并丢弃客户端状态（服务端无法区分真实断网）；恢复 = 全新会话经
`GET /api/uploads/{uid}` 核对 received/missing（DB+MinIO 双源）后仅补缺失分片。
分片内容确定性生成（per-part 种子），恢复重生成字节逐位一致。

## T11：真实生产并发（真 MySQL FOR UPDATE）

| 场景 | 结果 |
|---|---|
| 20 线程并发 complete（同一任务） | **20/20 返回 200**；唯一 version_id；恰 1 次真正提交，19 次幂等重复 |
| 10 并发 init（配额行锁写路径） | 10/10 成功，used 累计正确无超扣 |

### 压测发现并修复的真 bug（修复前 20 并发 → 7×200 + 13×500）

1. **任务行锁提前释放**：VERIFYING 中间提交使 FOR UPDATE 锁在合并期间失效，
   其余线程冲进建文件 → 同名唯一键 IntegrityError → 500。
   修复：**任务行锁贯穿整个 complete**（合并 I/O 在锁内；等待方释放后读到 COMPLETED → 幂等 200）。
   MySQL 50s innodb_lock_wait_timeout 覆盖 5GiB 合并（实测 38s）。
2. **跨任务同名并发**：IntegrityError 兜底 → 他线程已完成本任务则幂等 200，否则 409 UPLOAD_CONFLICT。
3. **全文索引 TEXT 列溢出**：1MiB 文本入库 DataError 1406 → 抽取上限收紧至 60KB；
   outbox dispatch 会话回滚重排（单事件失败不再污染整个批次会话）。

修复后复跑：T10 1GiB/5GiB 全过、T11 **20/20 全 200**（状态分布 {(200, None): 20}）、pytest 144 全绿、
50u 生产压测 0 个 500（仅设计内 409/429）。

### 追加发现（50u 生产压测第二轮）：去重快照读竞态

`resolve_or_register` 的去重查找为普通 SELECT——REPEATABLE READ 下读事务快照，
看不到并发事务刚提交的同内容对象行 → 误判不存在 → INSERT 撞唯一键（首轮 4 个、次轮 3 个 500）。
修复：去重读改用 **FOR UPDATE 锁定读**（读最新已提交 + 行锁/间隙锁串行化竞态），
SAVEPOINT 重试保留为兜底。修复后 50u 复跑 0×500。
