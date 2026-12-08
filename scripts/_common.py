"""验收脚本公共工具：登录、发送、查询、等待归档、进程与数据库启停、清理测试数据。

脚本不是视图层，允许直接访问存储客户端用于核对与清理。
"""

import json
import os
import subprocess
import sys
import time

import requests

from app.config import Config
from app.db import mysql as mysql_db
from app.db import redis_client
from app.db.mysql import get_conn
from app.services import keys

BASE = "http://127.0.0.1:{}".format(Config.FLASK_PORT)
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MYSQL_PORT = Config.MYSQL_PORT


def redis_conn():
    return redis_client.get_redis()


def query(sql, params=None):
    """执行只读查询并返回字典列表。"""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params or ())
            rows = cur.fetchall()
        conn.commit()
    return rows


def new_session(nickname):
    """登录并返回带 Cookie 的会话。"""
    session = requests.Session()
    resp = session.post(
        BASE + "/login", data={"nickname": nickname}, allow_redirects=False
    )
    if resp.status_code != 302:
        raise RuntimeError("登录失败：{} {}".format(resp.status_code, resp.text[:200]))
    return session


def send(session, content):
    """发送一条消息，返回 (状态码, 响应体)。"""
    resp = session.post(BASE + "/api/send", json={"content": content})
    return resp.status_code, resp.json()


def mysql_count(nickname=None):
    if nickname:
        rows = query(
            "SELECT COUNT(*) AS c FROM message WHERE nickname = %s", (nickname,)
        )
    else:
        rows = query("SELECT COUNT(*) AS c FROM message")
    return rows[0]["c"]


def wait_archived(nickname, expected, timeout=15.0):
    """等待归档完成：MySQL 中该昵称的消息条数达到 expected。"""
    deadline = time.time() + timeout
    count = mysql_count(nickname)
    while count < expected and time.time() < deadline:
        time.sleep(0.2)
        count = mysql_count(nickname)
    return count


def count_in_db(nickname):
    """某昵称在 MySQL 中已归档的消息条数。"""
    return mysql_count(nickname)


def wait_count(nickname, expected, timeout=30.0):
    """等待某昵称的归档条数达到 expected。"""
    return wait_archived(nickname, expected, timeout)


# ---------- 进程与数据库启停（故障实验用） ----------


def port_pids(port):
    out = subprocess.run(["netstat", "-ano"], capture_output=True, text=True).stdout
    pids = set()
    for line in out.splitlines():
        if "LISTENING" not in line:
            continue
        parts = line.split()
        if len(parts) >= 5 and parts[1].endswith(":{}".format(port)):
            pids.add(int(parts[-1]))
    return sorted(pids)


def worker_pids():
    """找出正在运行的归档 Worker 进程。"""
    cmd = [
        "powershell",
        "-NoProfile",
        "-Command",
        "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" "
        "| Select-Object ProcessId,CommandLine | ConvertTo-Json -Compress",
    ]
    out = subprocess.run(cmd, capture_output=True, text=True)
    text = out.stdout.strip()
    if not text:
        return []
    data = json.loads(text)
    if isinstance(data, dict):
        data = [data]
    return [
        int(item["ProcessId"])
        for item in data
        if item.get("CommandLine") and "app.archive_worker" in item["CommandLine"]
    ]


def kill_workers():
    pids = worker_pids()
    for pid in pids:
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
    if pids:
        time.sleep(1)
    return pids


def start_worker():
    """以子进程方式启动归档 Worker（测试结束后由沙箱回收）。"""
    env = dict(os.environ)
    env["PYTHONPATH"] = PROJECT_ROOT
    return subprocess.Popen(
        [sys.executable, "-m", "app.archive_worker"],
        cwd=PROJECT_ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def stop_mysql():
    """停止本项目端口上的便携 MySQL（不影响系统 MySQL80 服务）。"""
    pids = port_pids(MYSQL_PORT)
    for pid in pids:
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
    if pids:
        time.sleep(2)
    return pids


def start_mysql(timeout=60):
    """重新启动便携 MySQL 并等待可用。"""
    subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-File",
            os.path.join(PROJECT_ROOT, "scripts", "start_services.ps1"),
            "-ProjectRoot",
            PROJECT_ROOT,
        ],
        capture_output=True,
    )
    deadline = time.time() + timeout
    while time.time() < deadline:
        if mysql_db.ping():
            return True
        time.sleep(0.5)
    return False


# ---------- 清理 ----------


def _purge_archive(r, nickname):
    """清掉归档队列与在途批次中属于该昵称的条目，避免 Worker 稍后把它们写回。"""
    for raw in r.lrange(keys.ARCHIVE_QUEUE, 0, -1):
        try:
            msg = json.loads(raw)
        except ValueError:
            continue
        if msg.get("nickname") == nickname:
            r.lrem(keys.ARCHIVE_QUEUE, 0, raw)

    for field, raw in r.hgetall(keys.ARCHIVE_PENDING).items():
        try:
            msg = json.loads(raw)
        except ValueError:
            continue
        if msg.get("nickname") == nickname:
            r.hdel(keys.ARCHIVE_PENDING, field)


def _delete_rows(nickname):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM message WHERE nickname = %s", (nickname,))
            cur.execute("DELETE FROM audit_log WHERE nickname = %s", (nickname,))
            cur.execute("DELETE FROM account WHERE nickname = %s", (nickname,))
        conn.commit()


def cleanup(nickname, clear_hot=True):
    """清理某个测试昵称留下的数据，保持两库可对账。"""
    r = redis_conn()
    r.srem(keys.NICK_SET, nickname)
    r.srem(keys.ONLINE_SET, nickname)
    r.hdel(keys.ONLINE_LAST, nickname)
    for key in r.scan_iter("{}rl:{}:*".format(Config.REDIS_PREFIX, nickname)):
        r.delete(key)
    if clear_hot:
        # 热窗口整体丢弃，后续读取会按旁路缓存从 MySQL 回源重建
        r.delete(keys.HOT_WINDOW)

    # 归档队列与在途批次可能仍在被 Worker 消费，先清一次再删库，
    # 稍等片刻后再清一次并重删，覆盖"清理时正好有一批在途"的情况。
    _purge_archive(r, nickname)
    _delete_rows(nickname)
    time.sleep(0.5)
    _purge_archive(r, nickname)
    _delete_rows(nickname)


def report(name, passed, detail=""):
    print("[{}] {} {}".format("PASS" if passed else "FAIL", name, detail))
    return passed
