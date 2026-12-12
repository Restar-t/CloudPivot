# 功能完成度表（M9.5，如实标注）

> 等级依据《附件3 网盘项目功能分级评价参考》。✅=完整实现并验证；🔶=部分实现（说明差距）；❌=未实现。

## 共同底线（资格线）

| 功能 | 状态 | 证据 |
|---|---|---|
| 真实持久化（MySQL+MinIO，重启可恢复） | ✅ | T08 用例 + compose 命名卷 |
| 登录与隔离（JWT+服务端逐请求校验） | ✅ | tests/m1_auth、m2_space/test_isolation |
| 基本错误处理（统一响应包+错误码表） | ✅ | tests/test_envelope、errors.py 全表 |
| 基础安全（BCrypt/文件名校验/全接口鉴权） | ✅ | T14 审计 29 用例全过 |
| 可复现交付（README+compose+演示初始化） | ✅ | scripts/init_demo.py 幂等验证 |

## "中"级 8 项 —— 全部 ✅

| 功能 | 状态 | 证据 |
|---|---|---|
| 注册/登录/退出/修改密码 | ✅ | tests/m1_auth（19 用例）|
| 上传/下载/删除/重命名（进度条+大小类型限制） | ✅ | tests/m3_files + 浏览器 e2e |
| 文件列表+多级目录+返回上级 | ✅ | tests/m2_space + Files 页 |
| 新建文件夹 | ✅ | 浏览器 e2e 截图 |
| 个人空间用量统计 | ✅ | /users/me/quota + 空间用量显示 |
| 文件仅本人可见 | ✅ | test_cross_user_isolation_* |

## "良"级 8 项 —— 全部 ✅

| 功能 | 状态 | 证据 |
|---|---|---|
| 移动/复制/批量删除/批量 ZIP | ✅ | tests/m4_batch（循环检测/ref++/哈希一致） |
| 回收站（软删/还原/彻底删/清空/30天保留） | ✅ | tests/m4_batch/test_trash + Trash 页 |
| 搜索+分页+排序 | ✅ | test_search_*（通配符转义） |
| 分享链接（提取码 hash+有效期+次数+取消+统计） | ✅ | tests/m5_share（T04/T06） |
| 在线预览（图片/PDF/文本，SVG 强制下载） | ✅ | preview_service 魔数决策 + 单测 |
| 大文件分片/断点续传 | ✅ | tests/m6_upload（优级实现，见下） |
| 下载次数按会话计数 | ✅ | test_t06_* |
| 响应式 UI（加载态/空态/操作反馈） | ✅ | 浏览器 e2e 截图 |

## "优"级进阶能力 —— 功能覆盖与验证边界

验收边界（2026-12-10 更新）：1GiB/5GiB 断点恢复、20 并发完成唯一性、50u 生产压测
（0×500）已有证据（evidence/performance/t10-t11-reliability.md 与 summary.md）。
下载额度控制为请求级预扣（防频繁下载成立；流内持续节流未实现，见 known-limitations
#12），覆盖成员下载/预览/ZIP 与公开分享下载/预览。系统告警需显式配置
ALERT_ADMIN_USER_IDS，页面入口按服务端授权显示。

| 能力 | 状态 | 证据 |
|---|---|---|
| ① 可靠大文件传输（分片+续传+重试+SHA-256+秒传） | ✅ | tests/m6_upload + 20MiB e2e |
| ② MinIO 对象存储一致性 | ✅ | 三层模型 + tests/m7_versions（T12 GC 竞争） |
| ③ 版本管理（同名新版本/恢复/删指定版本） | ✅ | tests/m7_versions（T05）+ VersionModal |
| ④ 细粒度分享（有效期/次数/token 防枚举/错码计数/epoch 撤销） | ✅ | tests/m5_share（T04/T06） |
| ⑤ 异步任务×2（缩略图+全文索引 FULLTEXT ngram） | ✅ | tests/m8_async_team（T15）+ 容器 e2e |
| ⑥ 资源与访问控制（配额+去重+下载额度+鉴权网关） | 🔶 | 配额与去重已实现；成员下载/ZIP 额度预扣，尚非严格流式限速 |
| ⑦ 团队协作 RBAC（四级角色/成员管理/跨空间复制） | ✅ | tests/m8_async_team（T07 团队矩阵） |
| ⑧ 可观测（操作审计+登录日志+告警） | ✅ | operation_log/login_log/alert + 告警页 |
| ⑨ Docker Compose 一键部署 | ✅ | compose 五容器 healthcheck 串联 |
| ⑩ 自动化测试+压测 | ✅ | 144 pytest + Locust（evidence/performance） |

## 🔶 部分实现 / 已知差距（如实）

| 项 | 差距 | 去向 |
|---|---|---|
| 跨空间移动 | 首版禁止（PLAN §2.4 决策），复制已支持双向校验 | 保持禁止（决策） |
| 多段 Range | 降级为 200 全量（PLAN §2.1.1 首版策略） | known-limitations |
| 传输中撤销复核 | chunk 计数近似间隔（默认 3s 配置化），非逐字节 | 已实现增强项 |
| 回收站 30 天自动清理 | 已实现（对账循环），但清理即物理删除不可恢复 | 与设计一致 |
| 全文索引延迟 | 异步（默认 15s 事件轮询；对账 120s），检索连接实时状态防泄露 | T15 覆盖 |
| Celery 独立进程 | 按 PLAN §七 预案降级为进程内任务表轮询 | known-limitations |
| 视频转码 | 未实现（PLAN 标注可选扩展） | — |
| 所有权转让 | 未实现（OWNER 唯一） | known-limitations |

## 测试资产

- 后端 pytest：**144 用例**（T01/T02/T03/T04/T05/T06/T07/T08/T10 预演/T11 顺序幂等+真并发留容器检查点/T12/T13/T15）
- T14 安全专项：29 用例（scripts/security_audit.py → docs/evidence/security/t14-report.md）
- 性能：Locust 基线（docs/evidence/performance/summary.md）
- T09 干净环境复现：init_demo.py 幂等验证 + compose 一键起（README）

## 2026-12-10 回归修复

上传哈希与目标空间解析已修复；SHA-256 标准对照、分片上传重试与空间权限验证见 [回归记录](evidence/ui/regression-2026-12-10.md)。上述历史里程碑条目不构成真实超大文件或生产容量承诺。
