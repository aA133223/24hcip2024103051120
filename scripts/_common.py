"""验收脚本公共工具：登录、发送、查询、等待归档、清理测试数据。

脚本不是视图层，允许直接访问存储客户端用于核对与清理。
"""

import os
import time

import requests

from app.config import Config
from app.db import redis_client
from app.db.mysql import get_conn
from app.services import keys

BASE = "http://127.0.0.1:{}".format(Config.FLASK_PORT)
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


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

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM message WHERE nickname = %s", (nickname,))
            cur.execute("DELETE FROM audit_log WHERE nickname = %s", (nickname,))
            cur.execute("DELETE FROM account WHERE nickname = %s", (nickname,))
        conn.commit()


def report(name, passed, detail=""):
    print("[{}] {} {}".format("PASS" if passed else "FAIL", name, detail))
    return passed
