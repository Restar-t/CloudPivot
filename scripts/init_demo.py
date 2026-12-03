#!/usr/bin/env python3
"""演示账号幂等初始化（M9.3，T09）：重复执行不重复建号、不破坏既有数据。

账号：demo / Demo12345678（个人空间 10GiB）。
用法：python scripts/init_demo.py [--base http://127.0.0.1:8000]
"""
import json
import os
import sys
import urllib.error
import urllib.request

BASE = os.environ.get("NETDISK_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
ACCOUNTS = [
    ("demo", "Demo12345678", "演示主账号"),
    ("demo2", "Demo22345678", "第二账号（隔离/分享演示）"),
]


def call(path, method="GET", data=None, token=None):
    h = {"Accept": "application/json"}
    body = None
    if data is not None:
        body = json.dumps(data).encode()
        h["Content-Type"] = "application/json"
    if token:
        h["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(BASE + path, data=body, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode())
        except Exception:
            return e.code, {}


def main():
    ok = True
    for username, password, note in ACCOUNTS:
        st, body = call("/api/auth/register", "POST", {"username": username, "password": password})
        created = st == 200 and body.get("code") == 0
        exists = body.get("code") == 1006
        if not (created or exists):
            print(f"[FAIL] {username}: HTTP {st} code={body.get('code')}")
            ok = False
            continue
        st, body = call("/api/auth/login", "POST", {"username": username, "password": password})
        if st != 200 or body.get("code") != 0:
            print(f"[FAIL] {username} 登录失败: HTTP {st}")
            ok = False
            continue
        quota = body["data"]["user"]["quota_bytes"]
        print(f"[OK]   {username}（{note}）登录成功 quota={quota} "
              f"({'新建' if created else '已存在，幂等跳过'})")
    print("结果：", "全部就绪" if ok else "存在失败")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
