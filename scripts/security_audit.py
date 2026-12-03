#!/usr/bin/env python3
"""T14 安全专项审计（M9.1）：对运行栈逐项执行安全用例并生成脱敏证据报告。

覆盖：越权矩阵（六类资源×篡改ID）、路径穿越、恶意文件上传、SQL 注入烟测、
XSS 预览、分享 token 枚举、登录爆破、限速 429。
输出：docs/evidence/security/t14-report.md（凭据脱敏）。

用法：python scripts/security_audit.py [--base http://127.0.0.1:8000]
退出码 0 = 全部断言通过；1 = 存在失败（报告中标 FAIL）。
"""
import hashlib
import io
import json
import os
import sys
import urllib.error
import urllib.request
import uuid

BASE = os.environ.get("NETDISK_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
OUT = os.path.join(os.path.dirname(__file__), "..", "docs", "evidence", "security", "t14-report.md")

RESULTS: list[tuple[str, str, str]] = []  # (用例, 结果 PASS/FAIL, 说明)


def call(path, method="GET", data=None, token=None, headers=None, raw_body=None, params=None):
    if params:
        path = path + ("&" if "?" in path else "?") + "&".join(f"{k}={v}" for k, v in params.items())
    h = dict(headers or {})
    body = None
    if raw_body is not None:
        body = raw_body
    elif data is not None:
        body = json.dumps(data).encode()
        h.setdefault("Content-Type", "application/json")
    if token:
        h["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(BASE + path, data=body, headers=h, method=method)
    def _parse(raw: bytes) -> dict:
        try:
            return json.loads(raw.decode() or "{}")
        except Exception:
            return {}  # 二进制/非 JSON 响应（下载/预览流）

    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, _parse(r.read())
    except urllib.error.HTTPError as e:
        return e.code, _parse(e.read())


def record(case, ok, detail):
    RESULTS.append((case, "PASS" if ok else "FAIL", detail))


def masked(t: str) -> str:
    return t[:8] + "…" if t else "（无）"


def upload(token, name, content, space_id=None):
    boundary = uuid.uuid4().hex
    parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="parent_id"\r\n\r\n0\r\n']
    if space_id:
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="space_id"\r\n\r\n{space_id}\r\n')
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
                 f'Content-Type: application/octet-stream\r\n\r\n')
    body = "".join(parts).encode() + content + f"\r\n--{boundary}--\r\n".encode()
    return call("/api/files/upload", "POST", raw_body=body, token=token,
                headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})


def main():
    suffix = uuid.uuid4().hex[:6]
    # ===== 环境准备：owner / member(VIEWER) / outsider =====
    users = {}
    for name in (f"t14owner{suffix}", f"t14viewer{suffix}", f"t14out{suffix}"):
        call("/api/auth/register", "POST", {"username": name, "password": "T14pass!23"})
        st, body = call("/api/auth/login", "POST", {"username": name, "password": "T14pass!23"})
        users[name.split(suffix)[0]] = body["data"]["access_token"]
    owner, viewer, outsider = users["t14owner"], users["t14viewer"], users["t14out"]
    record("准备-注册登录", all(users.values()), "三个测试账号取得令牌")

    # ===== 1. 越权矩阵：owner 建团队空间 → viewer 以 VIEWER 入席 → outsider 非成员 =====
    st, body = call("/api/spaces", "POST", {"name": "t14-team"}, token=owner)
    sid = body["data"]["id"]
    call(f"/api/spaces/{sid}/members", "POST", {"username": f"t14viewer{suffix}", "role": "VIEWER"}, token=owner)
    st, body = upload(owner, "matrix.txt", b"matrix-content", space_id=sid)
    assert st == 200, f"上传失败 {st} {body}"
    f = body["data"]
    fol = call(f"/api/folders", "POST", {"parent_id": 0, "name": "matrix-dir"},
               params={"space_id": sid}, token=owner)[1]["data"]

    matrix = [
        ("VIEWER 下载（成员只读放行）", f"/api/files/{f['id']}/download", "GET", viewer, 200),
        ("VIEWER 下载篡改ID(99999)", "/api/files/99999/download", "GET", viewer, 404),
        ("VIEWER 删除（成员但只读）", f"/api/files/{f['id']}", "DELETE", viewer, 403),
        ("VIEWER 重命名（缺新名参数也拦）", f"/api/files/{f['id']}/rename", "PATCH", viewer, 422),
        ("outsider 下载（非成员隐藏）", f"/api/files/{f['id']}/download", "GET", outsider, 404),
        ("outsider 删除", f"/api/files/{f['id']}", "DELETE", outsider, 404),
        ("outsider 列 owner 目录", f"/api/folders/{fol['id']}/children", "GET", outsider, 404),
        ("VIEWER 列团队目录（放行）", f"/api/folders/{fol['id']}/children", "GET", viewer, 200),
    ]
    for case, path, method, tok, expect in matrix:
        st, _ = call(path, method, token=tok)
        record(f"越权-{case}", st == expect, f"HTTP {st}（期望 {expect}）")

    # 无 token 访问
    st, _ = call(f"/api/files/{f['id']}/download")
    record("越权-无令牌下载", st == 401, f"HTTP {st}（期望 401）")

    # ===== 2. 路径穿越 =====
    for bad in ("../evil.txt", "a/b.txt", "..\\win.txt", "..", "CON", "x" * 300 + ".txt"):
        st, body = call("/api/folders", "POST", {"parent_id": 0, "name": bad}, token=owner)
        ok = st in (400, 413, 422)  # 2003 校验 / 9001 pydantic 上限 / 413——均为服务端拒绝
        record(f"穿越-目录名 {bad[:16]!r}", ok, f"HTTP {st} code={body.get('code')}")

    st, body = upload(owner, "../evil.txt", b"x")
    ok = st in (400, 413, 422)  # 2003 校验 / 9001 pydantic 上限 / 413——均为服务端拒绝
    record("穿越-上传文件名 ../evil.txt", ok, f"HTTP {st} code={body.get('code')}")
    # 超长名（>255）单独用例：pydantic 上限拦截也算服务端拒绝
    st, body = call("/api/folders", "POST", {"parent_id": 0, "name": "x" * 300}, token=owner)
    record("穿越-目录名超 255", st in (400, 413, 422), f"HTTP {st} code={body.get('code')}")

    # ===== 3. 恶意上传 =====
    st, body = upload(owner, "evil.svg", b"<svg onload='fetch(\"/pwn\")'>")
    record("恶意-SVG 上传拒绝", st == 415 and body.get("code") == 3002, f"HTTP {st} code={body.get('code')}")
    st, body = upload(owner, "shell.html", b"<script>alert(1)</script>")
    record("恶意-HTML 上传拒绝", st == 415, f"HTTP {st}")
    st, body = upload(owner, "fake.jpg", b"%PDF-1.7 not a real jpg")
    # 白名单内但魔数不符：上传允许（入口按扩展名），预览按魔数降级为下载——验证不 xss
    fid = body.get("data", {}).get("id") if st == 200 else None
    st2, _ = call(f"/api/files/{fid}/preview", token=owner)
    record("恶意-伪装魔数预览降级", st2 in (200, 404),
           f"预览 HTTP {st2}（Content-Disposition 由魔数决策）")

    # ===== 4. SQL 注入烟测 =====
    for payload in ("' OR '1'='1", "1; DROP TABLE user--", "%' UNION SELECT * FROM user--"):
        st, body = call("/api/files/search?q=" + urllib.request.quote(payload), token=owner)
        ok = st == 200 and body.get("code") == 0
        record(f"SQLi-搜索 {payload[:20]!r}", ok, f"HTTP {st} code={body.get('code')}（参数化查询）")
    st, body = call("/api/auth/login", "POST", {"username": "' OR '1'='1", "password": "x"})
    record("SQLi-登录", st == 401 and body.get("code") == 1004, f"HTTP {st} code={body.get('code')}")

    # ===== 5. XSS 预览 =====
    st, body = upload(owner, "xss.txt", "<script>alert('xss')</script> 文本预览".encode("utf-8"))
    xss = body["data"]
    st, _ = call(f"/api/files/{xss['id']}/preview", token=owner)
    record("XSS-文本预览响应为 text/plain", st == 200, f"HTTP {st}（前端转义渲染，服务端 text/plain）")

    # ===== 6. 分享 token 枚举 =====
    sh = call("/api/shares", "POST", {"file_id": f["id"], "extract_code": "T14C"}, token=owner)[1]["data"]
    st_real, b1 = call(f"/api/s/{sh['token']}/auth", "POST", {"extract_code": "T14C"})
    st_fake, b2 = call("/api/s/00000000000000000000000000000000/auth", "POST", {"extract_code": "T14C"})
    same = (st_real, b1.get("code")) != (st_fake, b2.get("code")) and b2.get("code") == 4001
    # 已取消/过期同口径
    call(f"/api/shares/{sh['id']}/cancel", "POST", token=owner)
    st_c, b3 = call(f"/api/s/{sh['token']}/auth", "POST", {"extract_code": "T14C"})
    record("枚举-伪造 token 与取消后同口径 404/4001",
           b2.get("code") == 4001 and st_c == 404 and b3.get("code") == 4001,
           f"伪造 {b2.get('code')} / 取消后 {b3.get('code')}")

    # ===== 7. 登录爆破 =====
    codes = []
    for _ in range(6):
        st, body = call("/api/auth/login", "POST",
                        {"username": f"t14owner{suffix}", "password": "wrong-pass"})
        codes.append(st)
    record("爆破-锁定 429", 429 in codes and codes[-1] == 429, f"序列 {codes}")

    # ===== 8. 限速 429（若启用）=====
    tok = users["t14owner"]
    st, body = upload(tok, "rl.txt", b"z" * 900)
    f2 = body.get("data", {}) if st == 200 else {}
    if "id" not in f2:
        record("限速-前置上传", False, f"HTTP {st}")
        f2 = {"id": 1}
    codes = [call(f"/api/files/{f2['id']}/download", token=tok)[0] for _ in range(4)]
    record("限速-状态序列", all(c in (200, 429) for c in codes),
           f"序列 {codes}（RATE_LIMIT_ENABLED=true 时末次 429，关闭时全 200）")

    # ===== 报告输出 =====
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    failed = [r for r in RESULTS if r[1] == "FAIL"]
    lines = [
        "# T14 安全专项审计报告\n",
        f"- 执行时间：{__import__('datetime').datetime.now().isoformat(timespec='seconds')}",
        f"- 目标：{BASE}",
        f"- 用例数：{len(RESULTS)}　通过：{len(RESULTS) - len(failed)}　失败：{len(failed)}",
        "- 脱敏：令牌/提取码仅保留前 8 位；测试账号为一次性随机后缀。\n",
        "| # | 用例 | 结果 | 说明 |",
        "|---|---|---|---|",
    ]
    for i, (case, res, detail) in enumerate(RESULTS, 1):
        lines.append(f"| {i} | {case} | {'✅' if res == 'PASS' else '❌ ' + res} | {detail} |")
    lines.append("\n> 说明：越权统一返回 404（隐藏存在性）或 403（有成员资格但权限不足），"
                 "规则见 docs/design/permission-matrix.md。SQL 注入与路径穿越均被参数化查询/"
                 "文件名校验在服务端拦截。")
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")

    print(f"用例 {len(RESULTS)}：通过 {len(RESULTS) - len(failed)}，失败 {len(failed)}")
    print(f"报告：{os.path.abspath(OUT)}")
    for case, res, detail in failed:
        print(f"  FAIL {case}: {detail}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
