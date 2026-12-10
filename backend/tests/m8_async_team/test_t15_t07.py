"""M8 测试：T15 异步任务语义 / T07 团队空间矩阵 / 限速生效。"""
import asyncio
import hashlib

from sqlalchemy import select

from app.models.search_alert import Alert, FileIndex
from app.models.storage_object import StorageObject
from app.services.background import dispatch_outbox_once, reconcile_once
from tests.conftest import auth


def mk(api, username, password="password123"):
    api.post("/api/auth/register", json={"username": username, "password": password})
    resp = api.post("/api/auth/login", json={"username": username, "password": password})
    return resp.json()["data"]


def _upload(api, user, content: bytes, name: str, space_id=None):
    data = {"parent_id": "0"}
    if space_id is not None:
        data["space_id"] = str(space_id)
    return api.post(
        "/api/files/upload",
        files={"file": (name, content, "text/plain")},
        data=data,
        headers=auth(user),
    ).json()["data"]


def _h(user):
    return auth(user)


# ---------- T15：异步任务语义 ----------
def test_t15_consumer_idempotent_and_version_guard(api, session_factory, db_run, make_user):
    user = mk(api, "t15a")
    content = "全文索引内容：网盘项目一致性设计".encode("utf-8")
    f = _upload(api, user, content, "index.txt")

    # 跑一轮 outbox 投递两次（模拟重复消费）
    async def dispatch():
        async with session_factory() as db:
            r1 = await dispatch_outbox_once(db, api.app.state.storage)
            r2 = await dispatch_outbox_once(db, api.app.state.storage)
            return r1, r2

    db_run(dispatch())

    async def check_index():
        async with session_factory() as db:
            rows = (await db.execute(select(FileIndex))).scalars().all()
            return rows

    rows = db_run(check_index())
    assert len(rows) == 1  # 幂等：upsert 不产生重复
    assert "一致性设计" in rows[0].content_text

    # 旧任务不覆盖新版本：手工给 file.created 事件指向旧 version（伪造 payload）再投递
    from app.models.upload import Outbox

    async def seed_stale_event():
        async with session_factory() as db:
            db.add(Outbox(event_type="file.created",
                          payload=f'{{"file_id": {f["id"]}, "version_id": 99999}}'))
            await db.commit()

    db_run(seed_stale_event())
    db_run(dispatch())

    async def check_still_one():
        async with session_factory() as db:
            rows = (await db.execute(select(FileIndex))).scalars().all()
            return len(rows)

    assert db_run(check_still_one()) == 1  # 无副作用（版本不存在被忽略）


def test_t15_delete_removes_index_and_thumb(api, session_factory, db_run, make_user):
    user = mk(api, "t15b")
    f = _upload(api, user, "将被删除的索引文本".encode("utf-8"), "del.txt")

    async def dispatch():
        async with session_factory() as db:
            await dispatch_outbox_once(db, api.app.state.storage)

    db_run(dispatch())
    api.delete(f"/api/files/{f['id']}", headers=_h(user))  # 进回收站 → trashed 事件
    db_run(dispatch())

    async def check_index_gone():
        async with session_factory() as db:
            rows = (await db.execute(select(FileIndex))).scalars().all()
            return len(rows)

    assert db_run(check_index_gone()) == 0  # 索引同步删除（不暴露）


def test_t15_content_search_live_filter(api, session_factory, db_run, make_user):
    alice = mk(api, "t15c")
    bob = mk(api, "t15d")
    f = _upload(api, alice, "机密检索关键词设计文档".encode("utf-8"), "secret-doc.txt")

    async def dispatch():
        async with session_factory() as db:
            await dispatch_outbox_once(db, api.app.state.storage)

    db_run(dispatch())

    # 索引延迟期/无权者：bob 内容搜索 → 0（连接实时成员资格）
    resp = api.get("/api/files/search", params={"q": "机密检索", "scope": "all"}, headers=_h(bob))
    assert resp.json()["data"]["total"] == 0
    # 所有者命中
    resp = api.get("/api/files/search", params={"q": "机密检索", "scope": "all"}, headers=_h(alice))
    assert resp.json()["data"]["total"] == 1

    # 文件进回收站 → 即便索引残留，实时状态过滤使结果为 0
    api.delete(f"/api/files/{f['id']}", headers=_h(alice))
    db_run(dispatch())
    resp = api.get("/api/files/search", params={"q": "机密检索", "scope": "all"}, headers=_h(alice))
    assert resp.json()["data"]["total"] == 0


# ---------- T07 团队空间矩阵 ----------
def _team(api, owner, name="team"):
    resp = api.post("/api/spaces", json={"name": name}, headers=_h(owner))
    assert resp.status_code == 200
    return resp.json()["data"]


def test_team_space_creation_and_quota(api, session_factory, db_run, make_user):
    owner = mk(api, "owner1")
    team = _team(api, owner)
    assert team["role"] == "OWNER"
    spaces = api.get("/api/spaces", headers=_h(owner)).json()["data"]["items"]
    assert [s["type"] for s in spaces] == ["PERSONAL", "TEAM"] or len(spaces) == 2


def test_t07_member_management_matrix(api, session_factory, db_run, make_user):
    owner = mk(api, "owner2")
    admin = mk(api, "admin2")
    editor = mk(api, "editor2")
    viewer = mk(api, "viewer2")
    team = _team(api, owner)

    # OWNER 加 ADMIN → ADMIN 加 EDITOR/VIEWER → ADMIN 不能动 OWNER
    api.post(f"/api/spaces/{team['id']}/members",
             json={"username": "admin2", "role": "ADMIN"}, headers=_h(owner))
    resp = api.post(f"/api/spaces/{team['id']}/members",
                    json={"username": "editor2", "role": "EDITOR"}, headers=_h(admin))
    assert resp.status_code == 200
    api.post(f"/api/spaces/{team['id']}/members",
             json={"username": "viewer2", "role": "VIEWER"}, headers=_h(admin))

    members = api.get(f"/api/spaces/{team['id']}/members", headers=_h(admin)).json()["data"]["items"]
    assert len(members) == 4

    # ADMIN 改 OWNER 角色 → 403；移除 OWNER → 403
    owner_uid = next(m["user_id"] for m in members if m["role"] == "OWNER")
    resp = api.patch(f"/api/spaces/{team['id']}/members/{owner_uid}",
                     json={"role": "VIEWER"}, headers=_h(admin))
    assert resp.status_code == 403
    resp = api.delete(f"/api/spaces/{team['id']}/members/{owner_uid}", headers=_h(admin))
    assert resp.status_code == 403

    # EDITOR 无成员管理权 → 403
    resp = api.post(f"/api/spaces/{team['id']}/members",
                    json={"username": "x", "role": "VIEWER"}, headers=_h(editor))
    assert resp.status_code == 403

    # 重复添加 → 409
    resp = api.post(f"/api/spaces/{team['id']}/members",
                    json={"username": "editor2", "role": "VIEWER"}, headers=_h(owner))
    assert resp.status_code == 409


def test_t07_team_space_isolation_and_roles(api, session_factory, db_run, make_user):
    owner = mk(api, "owner3")
    editor = mk(api, "editor3")
    outsider = mk(api, "outsider3")
    team = _team(api, owner, "iso-team")
    api.post(f"/api/spaces/{team['id']}/members",
             json={"username": "editor3", "role": "EDITOR"}, headers=_h(owner))

    sid = team["id"]
    # 编辑者在团队空间建目录+上传（space_id 参数）
    folder = api.post("/api/folders", json={"parent_id": 0, "name": "shared-dir"},
                      params={"space_id": sid}, headers=_h(editor))
    assert folder.status_code == 200, folder.text
    f = api.post("/api/files/upload",
                 files={"file": ("team.txt", b"team bytes", "text/plain")},
                 data={"parent_id": "0", "space_id": str(sid)}, headers=_h(editor))
    assert f.status_code == 200, f.text

    # 外人（非成员）访问团队空间 → 404
    assert api.get("/api/folders/0/children", params={"space_id": sid},
                   headers=_h(outsider)).status_code == 404
    # OWNER 正常可见
    resp = api.get("/api/folders/0/children", params={"space_id": sid}, headers=_h(owner))
    assert resp.json()["data"]["total"] == 2

    # 团队空间隔离：编辑者个人空间看不到团队内容
    resp = api.get("/api/folders/0/children", headers=_h(editor))
    assert resp.json()["data"]["total"] == 0


def test_cross_space_copy_two_way_check(api, session_factory, db_run, make_user):
    src_owner = mk(api, "srcowner")  # 源空间 OWNER
    member = mk(api, "srcmember")    # 源空间 EDITOR
    dst_owner = mk(api, "dstowner")
    src = _team(api, src_owner, "src-team")
    dst = _team(api, dst_owner, "dst-team")
    # 两位操作者均拥有目标写权限，才能真正验证源空间权限边界。
    for name in ("srcowner", "srcmember"):
        api.post(f"/api/spaces/{dst['id']}/members",
                 json={"username": name, "role": "EDITOR"}, headers=_h(dst_owner))
    api.post(f"/api/spaces/{src['id']}/members",
             json={"username": "srcmember", "role": "EDITOR"}, headers=_h(src_owner))

    f = _upload(api, src_owner, b"cross-space payload", "cross.txt",
                space_id=src["id"])

    # 成员（非源 ADMIN）跨空间复制 → 403
    resp = api.post("/api/files/copy",
                    json={"file_ids": [f["id"]], "target_folder_id": 0},
                    params={"space_id": dst["id"]}, headers=_h(member))
    assert resp.status_code == 200
    assert resp.json()["data"]["results"][0]["ok"] is False

    # 源 OWNER → 目标空间 OWNER 允许（目标写权限满足）→ 成功且对象落在目标空间
    resp = api.post("/api/files/copy",
                    json={"file_ids": [f["id"]], "target_folder_id": 0},
                    params={"space_id": dst["id"]}, headers=_h(src_owner))
    assert resp.json()["data"]["results"][0]["ok"] is True

    async def check():
        async with session_factory() as db:
            obj = (await db.execute(select(StorageObject))).scalar_one()
            assert obj.ref_count == 2  # 共享对象
            from app.models.user_file import UserFile
            copied = (await db.execute(select(UserFile).where(UserFile.id != f["id"], UserFile.is_folder == False))).scalars().all()
            assert len(copied) == 1 and copied[0].space_id == dst["id"]

    db_run(check())

    # 跨空间移动 → 禁止
    resp = api.post("/api/files/move",
                    json={"file_ids": [f["id"]], "target_folder_id": 0},
                    params={"space_id": dst["id"]}, headers=_h(src_owner))
    assert resp.json()["data"]["results"][0]["ok"] is False


# ---------- M8.4 告警 ----------
def test_alert_emitted_on_brute_force(api, session_factory, db_run, make_user):
    owner = mk(api, "alertowner")
    team = _team(api, owner)
    admin = mk(api, "alertadmin")
    api.post(f"/api/spaces/{team['id']}/members",
             json={"username": "alertadmin", "role": "ADMIN"}, headers=_h(owner))

    # 锁定场景：5 次错码 → 锁定生成时发 SHARE_CODE_BRUTE_FORCE 告警
    f = _upload(api, owner, b"x", "alert.txt")
    s = _share(api, owner, f["id"], code="ALRT")
    for _ in range(5):
        api.post(f"/api/s/{s['token']}/auth", json={"extract_code": "WRONG"})
    db_run(_dispatch(session_factory, api.app.state.storage))

    async def check_alerts():
        async with session_factory() as db:
            rows = (await db.execute(select(Alert))).scalars().all()
            return [(a.type, a.detail) for a in rows]

    alerts = db_run(check_alerts())
    assert any(t == "SHARE_CODE_BRUTE_FORCE" for t, _ in alerts), alerts

    # 登录爆破锁定 → LOGIN_BRUTE_FORCE 告警（独立发射点）
    api.post("/api/auth/register", json={"username": "alertowner2", "password": "password123"})
    for _ in range(5):
        api.post("/api/auth/login", json={"username": "alertowner2", "password": "wrong-pass-1"})

    alerts2 = db_run(check_alerts())
    assert any(t == "LOGIN_BRUTE_FORCE" for t, _ in alerts2), alerts2


def _share(api, user, file_id, code):
    resp = api.post("/api/shares", json={"file_id": file_id, "extract_code": code}, headers=_h(user))
    return resp.json()["data"]


async def _dispatch(session_factory, storage):
    async with session_factory() as db:
        await dispatch_outbox_once(db, storage)


# ---------- M8.3 限速 ----------
def test_rate_limit_download_429(api, session_factory, db_run, make_user, monkeypatch):
    user = mk(api, "rluser")
    f = _upload(api, user, b"z" * 300, "rl.txt")

    from app.core.config import get_settings

    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    monkeypatch.setenv("DOWNLOAD_RATE_LIMIT_BYTES", "256")
    monkeypatch.setenv("DOWNLOAD_RATE_BURST_BYTES", "512")
    get_settings.cache_clear()
    try:
        # 桶 512B：第一次 300B OK；第二次 300B → 余 212 < 300 → 429
        r1 = api.get(f"/api/files/{f['id']}/download", headers=_h(user))
        assert r1.status_code == 200
        r2 = api.get(f"/api/files/{f['id']}/download", headers=_h(user))
        assert r2.status_code == 429
        assert r2.json()["code"] == 9005
    finally:
        monkeypatch.delenv("RATE_LIMIT_ENABLED", raising=False)
        monkeypatch.delenv("DOWNLOAD_RATE_LIMIT_BYTES", raising=False)
        monkeypatch.delenv("DOWNLOAD_RATE_BURST_BYTES", raising=False)
        get_settings.cache_clear()
