"""Locust 压测（M9.2）：元数据接口 P95 / 上传吞吐 / 下载吞吐。

用法（对运行栈）：
    pip install locust==2.29.1
    locust -f scripts/locustfile.py --headless -u 10 -r 2 -t 1m --csv docs/evidence/performance/run1 \
        --host http://127.0.0.1:8000

环境变量：
    LOCUST_USERNAME / LOCUST_PASSWORD  压测账号（默认演示账号）
文件分类：
    - 列表/元数据接口（元数据 P95 目标 ≤500ms）
    - 小文件上传（1MiB × 并发）
    - 下载（512KiB 文件）
"""
import hashlib
import os
import uuid

from locust import HttpUser, between, events, task

USERNAME = os.environ.get("LOCUST_USERNAME", "demo")
PASSWORD = os.environ.get("LOCUST_PASSWORD", "Demo12345678")
SMALL = os.urandom(1024 * 1024)          # 1MiB 上传载荷
DL_NAME = os.environ.get("LOCUST_DL_FILE", "perf-download.txt")
DL_SHA = None

_tokens: dict[str, str] = {}


def _auth(self) -> dict:
    key = self.username if hasattr(self, "username") else "anon"
    if key not in _tokens:
        resp = self.client.post("/api/auth/login",
                                json={"username": USERNAME, "password": PASSWORD})
        _tokens[key] = resp.json()["data"]["access_token"]
    return {"Authorization": f"Bearer {_tokens[key]}"}


class NetdiskUser(HttpUser):
    wait_time = between(0.2, 0.8)

    def on_start(self):
        self.username = uuid.uuid4().hex[:8] + "-loc" if USERNAME == "demo" else USERNAME
        if USERNAME == "demo":
            self.client.post("/api/auth/register",
                             json={"username": self.username, "password": PASSWORD})
        self.headers = _auth(self)
        self._seed_download_file()

    def _seed_download_file(self):
        global DL_SHA
        content = os.urandom(512 * 1024)
        DL_SHA = hashlib.sha256(content).hexdigest()
        name = DL_NAME
        boundary = uuid.uuid4().hex
        body = (f'--{boundary}\r\nContent-Disposition: form-data; name="parent_id"\r\n\r\n0\r\n'
                f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
                f'Content-Type: application/octet-stream\r\n\r\n').encode() + content + \
            f"\r\n--{boundary}--\r\n".encode()
        self.client.post("/api/files/upload", body,
                         headers={**self.headers, "Content-Type": f"multipart/form-data; boundary={boundary}"},
                         name="/api/files/upload[seed]")

    @task(4)
    def list_root(self):
        """元数据接口：P95 目标 ≤500ms。"""
        self.client.get("/api/folders/0/children", headers=self.headers, name="/api/folders/0/children[list]")

    @task(2)
    def quota(self):
        self.client.get("/api/users/me/quota", headers=self.headers)

    @task(2)
    def download(self):
        """下载吞吐：512KiB 基准文件。"""
        resp = self.client.get(f"/api/files/search?q={DL_NAME}", headers=self.headers)
        items = resp.json().get("data", {}).get("items", [])
        if not items:
            return
        with self.client.get(f"/api/files/{items[0]['id']}/download",
                             headers=self.headers, stream=True,
                             name="/api/files/[id]/download[512K]") as r:
            if r.status == 200:
                got = hashlib.sha256()
                for chunk in r.iter_content(65536):
                    got.update(chunk)
                r.close()
                assert got.hexdigest() == DL_SHA, "下载内容哈希不符"

    @task(1)
    def upload_1mib(self):
        """上传吞吐：1MiB 单请求直传（分片路径压测建议另起大批量场景）。"""
        boundary = uuid.uuid4().hex
        name = f"loc-{uuid.uuid4().hex[:8]}.txt"
        body = (f'--{boundary}\r\nContent-Disposition: form-data; name="parent_id"\r\n\r\n0\r\n'
                f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
                f'Content-Type: application/octet-stream\r\n\r\n').encode() + SMALL + \
            f"\r\n--{boundary}--\r\n".encode()
        self.client.post("/api/files/upload", body,
                         headers={**self.headers, "Content-Type": f"multipart/form-data; boundary={boundary}"},
                         name="/api/files/upload[1MiB]")
