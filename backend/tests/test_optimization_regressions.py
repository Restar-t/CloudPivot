"""上传参数、分享降级下载、告警授权的回归测试。"""
from tests.conftest import auth


def test_upload_invalid_space_returns_bad_request(api, make_user):
    user = make_user("uploadcheck")
    response = api.post(
        "/api/files/upload", headers=auth(user),
        data={"space_id": "invalid"}, files={"file": ("a.txt", b"data")},
    )
    assert response.status_code == 422
    assert response.json()["code"] == 9001


def test_global_alerts_require_explicit_admin(api, make_user, monkeypatch):
    from app.core.config import get_settings

    user = make_user("alertcheck")
    monkeypatch.setenv("ALERT_ADMIN_USER_IDS", "")
    get_settings.cache_clear()
    try:
        assert api.get("/api/alerts", headers=auth(user)).status_code == 403
        assert api.get("/api/alerts/access", headers=auth(user)).json()["data"] == {"allowed": False}
        monkeypatch.setenv("ALERT_ADMIN_USER_IDS", str(user["user"]["id"]))
        get_settings.cache_clear()
        assert api.get("/api/alerts", headers=auth(user)).status_code == 200
        assert api.get("/api/alerts/access", headers=auth(user)).json()["data"] == {"allowed": True}
        assert api.get("/api/alerts").status_code == 401
    finally:
        get_settings.cache_clear()


def test_attachment_preview_uses_revocation_guard(api, make_user, monkeypatch):
    from app.services import share_service
    from tests.m5_share.test_share import _upload, _create_share, _auth_share

    user = make_user("guardcheck")
    file = _upload(api, user, b"not-a-real-image", "a.png")
    share = _create_share(api, user, file["id"], code="ABCD")
    session = _auth_share(api, share["token"], "ABCD").json()["data"]["session_token"]
    calls = []

    def guard(*args):
        async def wrapped(stream):
            calls.append(True)
            async for chunk in stream:
                yield chunk
        return wrapped

    monkeypatch.setattr(share_service, "transfer_guard", guard)
    response = api.get(f"/api/s/{share['token']}/preview", params={"session": session})
    assert response.status_code == 200
    assert "attachment" in response.headers["content-disposition"]
    assert calls == [True]
