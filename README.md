# CloudPivot 云枢网盘

大数据存储技术课程项目（仓库代号 netdisk）。目标：以"优"级标准实现一个具备**可靠大文件传输、对象存储去重、
版本管理、细粒度分享与 RBAC** 的网盘系统。

- 设计依据：仓库外《PLAN.md》《CODING_PLAN.md》
- 当前里程碑：**M9 已交付；正在进行缺陷修复与验收材料校正**

## 技术栈

| 层 | 选型 |
|---|---|
| 后端 | FastAPI + SQLAlchemy 2.0(async) + Alembic，Python 3.11 |
| 数据库 | MySQL 8（utf8mb4） |
| 缓存 | Redis 7 |
| 对象存储 | MinIO（formal / candidate 双桶） |
| 前端 | React 18 + TypeScript + Vite + Ant Design 5 |
| 部署 | Docker Compose 全组件编排 |

## 一键启动（推荐）

前置：Docker 与 Docker Compose v2。

```bash
cp .env.example .env    # 按需修改密码（本地体验默认值即可）
docker compose up -d --build
```

启动完成后：

| 服务 | 地址 |
|---|---|
| 前端 | http://127.0.0.1:8080 |
| 后端 API | http://127.0.0.1:8000/api（首页可视化展示 /health） |
| API 文档 | http://127.0.0.1:8000/docs |
| MinIO 控制台 | http://127.0.0.1:9001 |

冒烟验证（应全绿）：

```bash
python scripts/smoke.py
```

## 本地开发（不依赖 Docker）

后端（Python 3.11+，外部依赖指向本地服务，缺失时应用仍可启动、/health 显示 degraded）：

```bash
cd backend
python -m venv .venv
.venv/Scripts/pip install -r requirements-dev.txt   # Windows
# .venv/bin/pip install -r requirements-dev.txt     # Linux/macOS
.venv/Scripts/python -m pytest tests                # 单测
.venv/Scripts/uvicorn app.main:app --reload --port 8000
```

前端（Node 18+）：

```bash
cd frontend
npm install
npm run dev    # http://localhost:5173，/api 自动代理到 127.0.0.1:8000
npm run build  # 产物 dist/，由 nginx 容器托管
```

## 目录结构

```
netdisk/
├── docker-compose.yml      # 全组件编排（M0 起纳入版本控制）
├── .env.example            # 配置模板（不含真实密码）
├── Makefile / scripts/     # 常用命令 + 冒烟脚本
├── backend/                # FastAPI：app 工厂/core/db/api/storage + alembic + tests
├── frontend/               # Vite+React+AntD：api/pages/layouts + nginx.conf
└── docs/                   # design（ER/状态机/权限矩阵）…随里程碑扩充
```

## 里程碑进度

- [x] M0 骨架与横切基础（compose 一键起 / 冒烟绿 / 前后端联通）
- [x] compose 全栈验证（五容器 healthy、/health 三依赖 up、重启持久化、浏览器实测）
- [x] M1 认证与账号（注册/登录/刷新轮换+重用检测/退出/改密/爆破防护）
- [x] M2 空间与目录树（个人空间/目录 CRUD/分页排序/面包屑/重命名 generation/越权 404 隔离）
- [x] M3 单文件闭环（三层数据模型：user_file→file_version→storage_object；流式上传
      SHA-256 核验/物理去重/完整 Range 下载/删除进回收站/配额事务校验；84 测试 +
      容器栈冒烟全绿 + 浏览器 e2e）← **"中"级 8 项功能全部就位**
- [x] M4 回收站/移动/复制/批量/搜索/ZIP（还原含子树、彻底删除释放引用与配额、
      移动循环检测、复制自动命名+ref_count++、ZIP 流式打包逐文件鉴权、搜索通配符转义；
      100 测试 + 浏览器 e2e）← **"良"级 8 项中 5 项落地**
- [x] M5 分享与在线预览（随机 token+bcrypt 提取码+防爆破、有效期/次数限制按会话计数、
      撤销 epoch 语义 T04、名额原子扣减+幂等 T06、五点实时校验、传输中周期复核、
      魔数识别预览（图片/PDF/文本 inline，SVG/HTML 强制下载）、公开页免登录；
      112 测试 + 浏览器 e2e）← **"良"级 8 项全部闭合**
- [x] M6 分片上传/断点续传/秒传（上传状态机 CREATED→UPLOADING→VERIFYING→COMPLETED
      及 CANCELLED/EXPIRED/FAILED 终态守卫、配额原子预留→消耗/释放恰一次、
      分片校验和+大小核验、DB+MinIO 双源断点核对、完成全量流式 SHA-256+幂等、
      取消/完成锁内线性化、generation 冲突 409 保留限时任务、秒传仅本人个人空间（T13）、
      outbox 事件表、惰性过期；124 测试 + 20MiB 浏览器 e2e：3 分片上传/秒传/续传）← **优级核心就位**
- [x] M7 版本管理与一致性治理（版本列表/恢复/删指定版本含配额释放、对象状态机
      复用/复活/两阶段删除、outbox 调度、对账 GC：预留过期/回收站保留期/孤儿/偏差修复；
      T05/T08/T12）← **优级③落地**
- [x] M8 异步任务/限速/团队空间（Pillow 缩略图消费者旧任务不覆盖 T15、FULLTEXT ngram
      全文索引+删除同步清索引+实时状态过滤搜索、Redis 字节令牌桶限速（配置开关）、
      告警落库+列表页、团队空间 RBAC 成员管理（ADMIN+ 不动 OWNER）+ 跨空间复制双向校验；
      137 测试 + 浏览器 e2e：中文全文检索/缩略图生成/空间隔离）← **优级 10 项全部就位；
      此后功能冻结（只修不加）**

## 已知边界（当前）

- 完整边界以 [known-limitations](docs/known-limitations.md) 为准，尤其注意上传总大小、异步任务延迟与下载额度控制的区别。
- 系统告警默认不向任何用户开放。在 `.env` 设置 `ALERT_ADMIN_USER_IDS=用户ID`（多值逗号分隔）并重启后端；该用户刷新前端后可见“系统告警”。请仅配置可信运维账号，团队 ADMIN 不自动拥有此权限。
- Windows 若旧 `.venv` 指向已卸载的 Python，可用 `python -m venv .venv-check` 创建独立测试环境，再执行 `.venv-check\Scripts\python.exe -X utf8 -m pip install -r requirements-dev.txt` 与 `.venv-check\Scripts\python.exe -X utf8 -m pytest tests`（在 backend 目录运行）。

- **MinIO 渠道变更**：MinIO 社区版已停摆（2025 源码化 → 2026-04 仓库归档 → 2026-09 Docker Hub
  `minio/minio` 镜像删除、dl.min.io 二进制全部 410）。本项目 compose 改用
  `bitnamilegacy/minio:2025.7.23-debian-12-r5`（Bitnami 冻结镜像，内含真 MinIO 服务端，
  版本固定保证可复现）；应用侧使用 minio-py SDK 走标准 S3 协议，不受影响。
- 构建镜像内 pip/npm 已切换清华源/npmmirror（国内直连稳定），拉取基础镜像需代理或加速器（仅首次）。
- Docker Desktop 代理为手动模式指向 `127.0.0.1:7890`（改机时需按实际代理调整或删除
  `%APPDATA%\Docker\settings-store.json` 中的 OverrideProxy* 键）。

## 功能冻结（M8 起）

自 M8 完成（本版本）起**功能冻结**：只修复缺陷与补测试，不再新增功能。
- [x] M9 加固、性能与交付（T14 安全专项 29 用例全过并归档、Locust 基线
      列表 P95≈330ms ≤500ms 目标、init_demo 幂等演示账号、八场景演示脚本、
      features 完成度表、known-limitations、一页一致性设计、OpenAPI 43 路径导出；
      T01–T15 全量回归 137 测试全绿）← **全部里程碑完成**

## 最新修复验证（2026-12-10）

当前后端 144 项回归、前端 SHA-256 标准对照 56 组、浏览器分片上传及空间操作夹具回归通过。复现命令与验证边界见 [回归记录](docs/evidence/ui/regression-2026-12-10.md)。前端哈希检查可在 frontend 目录运行 `npm run test:hash`。
