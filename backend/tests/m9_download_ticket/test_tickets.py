"""M9 下载票据测试：签发/一次性/额度预扣/ZIP/权限。"""
import hashlib

from sqlalchemy import select

from app.models.quota_usage import QuotaUsage
from app.models.storage_object import StorageObject
from tests.conftest import auth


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


def test_ticket_flow_one_time_and_content(api, session_factory, db_run, make_user):
    user = make_user("ticketuser")
    content = b"ticket download body"
    f = _upload(api, user, content, "t.txt")

    resp = api.post(f"/api/files/{f['id']}/download-ticket", headers=auth(user))
    assert resp.status_code == 200
    ticket = resp.json()["data"]["ticket"]

    # 原生下载入口：200 + 内容一致
    dl = api.get(f"/api/files/dl?ticket={ticket}", headers=auth(user))
    assert dl.status_code == 200
    assert dl.content == content
    assert dl.headers["content-disposition"].startswith("attachment")

    # 一次性：第二次使用 → 404
    assert api.get(f"/api/files/dl?ticket={ticket}", headers=auth(user)).status_code == 404

    # 伪造票据 → 404
    assert api.get("/api/files/dl?ticket=" + "0" * 64, headers=auth(user)).status_code == 404


def test_ticket_requires_membership(api, make_user):
    alice = make_user("tktowner")
    bob = make_user("tktout")
    f = _upload(api, alice, b"private", "p.txt")

    resp = api.post(f"/api/files/{f['id']}/download-ticket", headers=auth(bob))
    assert resp.status_code == 404  # 非成员隐藏存在性
    assert api.get("/api/files/dl?ticket=" + "0" * 64, headers=auth(bob)).status_code == 404


def test_zip_ticket_hash_and_one_time(api, session_factory, db_run, make_user):
    user = make_user("zipuser")
    c1, c2 = b"alpha-part", b"beta-part-content"
    f1 = _upload(api, user, c1, "a1.txt")
    f2 = _upload(api, user, c2, "a2.txt")

    resp = api.post("/api/files/zip-ticket", json={"file_ids": [f1["id"], f2["id"]]},
                    headers=auth(user))
    assert resp.status_code == 200
    ticket = resp.json()["data"]["ticket"]

    import zipfile
    import io
    dl = api.get(f"/api/files/zip-dl?ticket={ticket}", headers=auth(user))
    assert dl.status_code == 200
    zf = zipfile.ZipFile(io.BytesIO(dl.content))
    assert zf.read("a1.txt") == c1 and zf.read("a2.txt") == c2

    # 一次性
    assert api.get(f"/api/files/zip-dl?ticket={ticket}", headers=auth(user)).status_code == 404


def test_zip_ticket_cross_user_rejected(api, make_user):
    alice = make_user("zka")
    bob = make_user("zkb")
    mine = _upload(api, alice, b"mine", "m.txt")
    theirs = _upload(api, bob, b"theirs", "t.txt")
    resp = api.post("/api/files/zip-ticket", json={"file_ids": [mine["id"], theirs["id"]]},
                    headers=auth(alice))
    assert resp.status_code == 404


def test_ticket_quota_pre_deduct(api, session_factory, db_run, make_user, monkeypatch):
    """额度在签发票据时预扣（429 在取票据时返回，而非导航下载时）。"""
    from app.core.config import get_settings

    user = make_user("preuser")
    f = _upload(api, user, b"s" * 600, "s.txt")  # 600B > 桶容量 512B

    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    monkeypatch.setenv("DOWNLOAD_RATE_LIMIT_BYTES", "256")
    monkeypatch.setenv("DOWNLOAD_RATE_BURST_BYTES", "512")
    get_settings.cache_clear()
    try:
        resp = api.post(f"/api/files/{f['id']}/download-ticket", headers=auth(user))
        assert resp.status_code == 429  # 600B 超过整桶 512B → 首张即拒
        assert resp.headers.get("retry-after") is not None
        assert resp.json()["code"] == 9005
    finally:
        monkeypatch.delenv("RATE_LIMIT_ENABLED", raising=False)
        monkeypatch.delenv("DOWNLOAD_RATE_LIMIT_BYTES", raising=False)
        monkeypatch.delenv("DOWNLOAD_RATE_BURST_BYTES", raising=False)
        get_settings.cache_clear()
