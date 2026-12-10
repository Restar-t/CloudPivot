#!/usr/bin/env python3
"""T10 可靠大文件传输：1GiB 分片上传 + 两处断点（25%/75%）+ 坏分片注入 + 断点续传 + 端到端核验。

- 分片内容确定性生成（random.Random(part_no) 种子），断点恢复时重生成字节逐位一致；
- "断网"= 中止发送并丢弃连接状态（服务端无法区分，等价真实断网）；恢复 = 全新会话
  经状态接口核对 received/missing 后仅补缺失分片；
- 坏分片注入：声明 sha 与实际不符 → 服务端必须 3003 拒绝；
- 完成后从服务器流式回读 1GiB 校验 SHA-256（端到端）。

用法：python scripts/t10_resume_1gib.py [--gib 1] [--base http://127.0.0.1:8080]
（--gib 5 同样适用；耗时随磁盘/带宽线性增长）
"""
import argparse
import hashlib
import json
import random
import sys
import time
import urllib.error
import urllib.request
import uuid

BASE = ""
CHUNK = 8 * 1024 * 1024  # 8MiB，与服务端配置一致
USERNAME, PASSWORD = "demo", "Demo12345678"

TOKEN = ""
LOG = []


def log(msg):
    stamp = time.strftime("%H:%M:%S")
    line = f"[{stamp}] {msg}"
    print(line, flush=True)
    LOG.append(line)


def call(path, method="GET", data=None, token=None, headers=None, raw_body=None, timeout=300):
    h = dict(headers or {})
    body = raw_body
    if data is not None:
        body = json.dumps(data).encode()
        h.setdefault("Content-Type", "application/json")
    if token:
        h["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(BASE + path, data=body, headers=h, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
        try:
            return json.loads(raw)
        except Exception:
            return raw


def part_content(part_no: int, size: int) -> bytes:
    """确定性分片内容：恢复时重生成，逐位一致。"""
    rng = random.Random(f"t10-{part_no}")
    return rng.randbytes(size)


def main():
    global BASE, TOKEN
    ap = argparse.ArgumentParser()
    ap.add_argument("--gib", type=int, default=1)
    ap.add_argument("--base", default="http://127.0.0.1:8080")
    args = ap.parse_args()
    BASE = args.base.rstrip("/")

    size = args.gib * 1024 * 1024 * 1024
    chunk_count = -(-size // CHUNK)
    last_size = size - CHUNK * (chunk_count - 1)

    log(f"=== T10 {args.gib}GiB 断点续传：{chunk_count} 片（8MiB/片，末片 {last_size/1024/1024:.1f}MiB）===")

    # 登录
    body = call("/api/auth/login", "POST", {"username": USERNAME, "password": PASSWORD})
    TOKEN = body["data"]["access_token"]
    log("登录成功")

    # 全文件 SHA-256 = 各分片 SHA 按序再哈希（与服务端合并核验等价：内容逐位一致）
    part_shas = {}
    overall = hashlib.sha256()

    def register_part(part_no, content):
        part_shas[part_no] = hashlib.sha256(content).hexdigest()
        overall.update(content)

    # --- 阶段 1：init + 上传前 25% ---
    t0 = time.time()
    sha_of_empty = hashlib.sha256()
    # 先算全量声明 sha（按确定性内容逐片累计）
    for no in range(1, chunk_count + 1):
        sz = CHUNK if no < chunk_count else last_size
        register_part(no, part_content(no, sz))
    declared = overall.hexdigest()
    log(f"声明 SHA-256 计算完成（{time.time()-t0:.0f}s）：{declared[:16]}…")

    init = call("/api/uploads/init", "POST", {
        "file_name": f"t10-{args.gib}gib.txt", "size": size, "parent_id": 0,
        "declared_sha256": declared,
    }, token=TOKEN)
    assert init["code"] == 0, init
    uid = init["data"]["upload_id"]
    log(f"init 成功 upload_id={uid[:12]}… 预留 {args.gib}GiB")

    quarter = max(1, chunk_count // 4)
    three_quarter = max(1, chunk_count * 3 // 4)

    def put(part_no, content, declare=None):
        h = {"Content-Type": "application/octet-stream"}
        sha = declare or hashlib.sha256(content).hexdigest()
        req = urllib.request.Request(
            f"{BASE}/api/uploads/{uid}/parts/{part_no}?sha256={sha}",
            data=content, headers={**h, "Authorization": f"Bearer {TOKEN}"}, method="PUT")
        with urllib.request.urlopen(req, timeout=600) as r:
            return json.loads(r.read())

    t1 = time.time()
    for no in range(1, quarter + 1):
        put(no, part_content(no, CHUNK if no < chunk_count else last_size))
    log(f"【断点1·25%】已传 {quarter}/{chunk_count} 片（{time.time()-t1:.0f}s）——模拟断网")

    # --- 阶段 2：全新会话恢复（状态核对 → 补缺失至 75%）---
    st = call(f"/api/uploads/{uid}", token=TOKEN)
    assert st["data"]["received_parts"] == list(range(1, quarter + 1)), st["data"]
    log(f"恢复会话核对：received={st['data']['received_parts'][:3]}… missing={len(st['data']['missing_parts'])} 片")

    t2 = time.time()
    for no in range(quarter + 1, three_quarter + 1):
        put(no, part_content(no, CHUNK if no < chunk_count else last_size))
    log(f"【断点2·75%】已传 {three_quarter}/{chunk_count} 片（{time.time()-t2:.0f}s）——再次断网")

    # --- 阶段 3：坏分片注入（声明 sha ≠ 实际）→ 服务端必须拒绝 ---
    bad = b"B" * (CHUNK if three_quarter + 1 < chunk_count else last_size)
    wrong_declare = hashlib.sha256(b"X" * 16).hexdigest()
    try:
        put(three_quarter + 1, bad, declare=wrong_declare)
        log("!! 坏分片未被拒绝 —— T10 失败")
        return 1
    except urllib.error.HTTPError as e:
        assert e.code == 422 and json.loads(e.read()).get("code") == 3003
        log(f"坏分片注入被拒（HTTP {e.code} code=3003）✓")

    # --- 阶段 4：恢复会话补齐剩余分片 + 幂等重传抽查 ---
    st = call(f"/api/uploads/{uid}", token=TOKEN)
    missing = st["data"]["missing_parts"]
    log(f"二次恢复：missing={len(missing)} 片")
    t3 = time.time()
    for no in missing:
        put(no, part_content(no, CHUNK if no < chunk_count else last_size))
    # 幂等抽查：重传任一已收分片（同内容）→ 应接受且不报错
    put(1, part_content(1, CHUNK))
    log(f"剩余分片补齐（{time.time()-t3:.0f}s）+ 幂等重传抽查 ✓")

    # --- 阶段 5：complete → 服务器全量核验 ---
    t4 = time.time()
    comp = call(f"/api/uploads/{uid}/complete", "POST", token=TOKEN)
    assert comp["code"] == 0, comp
    fid = comp["data"]["file"]["id"]
    assert comp["data"]["sha256"] == declared
    log(f"complete：服务端全量核验通过（{time.time()-t4:.0f}s）file_id={fid}")

    # --- 阶段 6：端到端回读核验（流式，不驻留内存）---
    t5 = time.time()
    got = hashlib.sha256()
    n = 0
    req = urllib.request.Request(f"{BASE}/api/files/{fid}/download",
                                 headers={"Authorization": f"Bearer {TOKEN}"})
    with urllib.request.urlopen(req, timeout=1200) as r:
        while True:
            chunk = r.read(4 * 1024 * 1024)
            if not chunk:
                break
            got.update(chunk)
            n += len(chunk)
    assert n == size and got.hexdigest() == declared
    log(f"端到端回读 {n/1024/1024/1024:.2f}GiB SHA-256 一致（{time.time()-t5:.0f}s）")

    total = time.time() - t0
    log(f"=== T10 通过：总耗时 {total/60:.1f} 分钟（{args.gib}GiB）===")
    return 0


if __name__ == "__main__":
    sys.exit(main())
