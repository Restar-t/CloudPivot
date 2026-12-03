# 一页状态与一致性设计（M9.5 交付物）

> 目标读者：评审人。一页讲清五类核心实体的状态机与不变量。
> 配图：docs/design/er-diagram.md（ER）、docs/design/upload-state-machine.md（上传状态机）。

## 五类实体关系

```
user ─┬─ space(PERSONAL/TEAM) ── quota_usage(used/reserved)
      └─ space_member(role: OWNER>ADMIN>EDITOR>VIEWER)

user_file(逻辑文件/目录, generation, status: NORMAL/TRASH/DELETED)
   │ current_version_id 指针（恢复=切指针+generation+1，不增用量）
   └─ file_version(version_no 唯一) ──ref_count── storage_object(唯一 (sha256,size))

upload_task(状态机) ── upload_part(唯一 task+part_no)   [candidate 桶 up/{uid}/*]
share(token, epoch, visit_count/max) ── share_session(绑 version_id + epoch)
outbox(事件) ──→ 消费者（缩略图 / 全文索引，M8）
```

## 关键不变量（全部有测试守卫）

| # | 不变量 | 守卫测试 |
|---|---|---|
| 1 | 同目录活跃名唯一（TRASH 置 alive=NULL 放行同名） | m2_space/test_folder_api |
| 2 | 引用计数 = 指向该对象的 file_version 行数；同事务增减 | m4/T02、m7 reconcile 修复 |
| 3 | 配额 = 空间内保留版本逻辑大小之和（含回收站）；预留只在 init，消耗/释放恰一次 | m3/m6/T08/T11 |
| 4 | 撤销语义：share.epoch+1 ⇒ 一切旧会话新请求 404 | m5/T04 |
| 5 | 名额按会话计：同会话预览+任意 Range 只扣一次；原子条件扣减 | m5/T06 |
| 6 | 上传终态不可复活；COMPLETED 重复 complete 幂等返回同一 version | m6/T11 |
| 7 | 取消 vs 完成在任务行锁下线性化（取消先提交⇒complete 409；反之返回已完成） | m6/T03 |
| 8 | 逻辑删除 → 物理删除走两阶段（DELETING 阻新引用 → 物理删 → DELETED 行保留） | m4/m7 |
| 9 | 服务端全量 SHA-256/大小核验，不信任客户端声明与分片 etag | m6 complete |
| 10 | 异步产物（索引/缩略图）写回前校验版本仍有效；查询侧实时状态+成员过滤 | m8/T15 |

## 一致性写路径（提交顺序）

```
[上传] 收字节(限流+哈希) → MinIO 写入 → 单事务{配额校验→对象复用/登记→版本→文件→事件}
[分片完成] 合并临时文件+全量核验 → 事务{角色/ generation /终态重检 → 去重 → 版本/指针
          → 预留转已用 → outbox} → COMPLETED
[删除] TRASH(子树, generation+1, 占配额) → [彻底删除] 版本行删→ref--→0⇒DELETING
       →提交→物理删 MinIO→行 DELETED
```

失败语义：MinIO 成功但事务回滚 → 孤儿字节（对账 GC 按 24h 宽限回收，不掩盖）；
DB 成功但 MinIO 删除失败 → 留 DELETING（对账重试）。**发现被引用对象缺失 → 告警，绝不删版本行掩盖。**

## 撤销与失效一览

| 动作 | 立即失效 |
|---|---|
| 取消分享 | epoch+1 ⇒ 所有旧会话 404；新输码 404（同口径防枚举） |
| 文件进回收站 | 分享五点校验失败（文件状态）⇒ 下载/预览 404 |
| 成员被移除/降级 | 分享创建者权限校验失败 ⇒ 分享失效；空间访问 404 |
| 改密/退出 | refresh 族撤销 + min_iat 时间线 ⇒ 旧 access 黑名单 |
