"""演示数据脚本：通过真实 Web 接口登录并发送消息，造出可直接用于答辩演示的数据。

用法：python scripts/seed_demo.py --count 70
用途：与 seed_messages.py 不同，本脚本不走直写 MySQL，而是走"登录 → 发送 → 热窗口 →
归档队列 → Worker 落库"的完整链路，造出的数据同时存在于 Redis 热窗口与 MySQL，
可直接演示首屏、在线列表、历史翻页与归档落库。
需要先启动 MySQL、Redis、Web 与归档 Worker（scripts/start_all.ps1）。
默认先清掉同名旧数据（含热窗口，热窗口会在下次读取时从 MySQL 回源重建），可重复执行；
加 --keep 保留旧数据。注意昵称登录后会被永久占用（chat:nick:set 不释放），
重复执行依赖前置清理释放，脚本结束时演示昵称保持登录，便于展示在线列表。
"""

import argparse
import sys
import time

from _common import (
    cleanup,
    mysql_count,
    new_session,
    redis_conn,
    send,
    wait_archived,
)
from app.services import keys

DEFAULT_USERS = ["演示用户甲", "演示用户乙"]
PHRASES = [
    "大家好，我来做演示",
    "Redis 热窗口正常",
    "归档 Worker 在跑",
    "历史翻页可以用了",
    "这是演示数据",
    "昵称唯一性已验证",
    "会话令牌 30 分钟过期",
    "刷屏限制 120 秒",
    "热窗口上限 200 条",
    "MySQL 冷数据落库正常",
]


def build_content(index, total):
    """每条内容带序号，保证不触发"同一昵称重复内容"限流，也便于核对翻页顺序。"""
    phrase = PHRASES[(index - 1) % len(PHRASES)]
    return "演示消息 {:02d}/{} · {}".format(index, total, phrase)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--users", default=",".join(DEFAULT_USERS), help="逗号分隔的演示昵称")
    parser.add_argument("--count", type=int, default=70, help="发送条数")
    parser.add_argument("--interval", type=float, default=0.15, help="每条之间的间隔秒数")
    parser.add_argument("--keep", action="store_true", help="保留同名旧数据")
    args = parser.parse_args()

    users = [item.strip() for item in args.users.split(",") if item.strip()]
    if not users:
        print("未指定演示昵称")
        return 1

    if not args.keep:
        for user in users:
            cleanup(user, clear_hot=True)

    sessions = {}
    for user in users:
        sessions[user] = new_session(user)

    expected = {user: 0 for user in users}
    sent = 0
    limited = 0
    failed = 0
    for index in range(1, args.count + 1):
        user = users[index % len(users)]
        expected[user] += 1
        status, body = send(sessions[user], build_content(index, args.count))
        if status == 200 and body.get("ok"):
            sent += 1
        elif status == 429:
            limited += 1
        else:
            failed += 1
        time.sleep(args.interval)

    archived = 0
    for user in users:
        archived += wait_archived(user, expected[user], timeout=20)

    r = redis_conn()
    print(
        "演示数据完成：昵称={} 发送={} 条 限流={} 失败={} 库内={} 条 "
        "热窗口长度={} 归档队列={} 在线人数={}".format(
            "/".join(users),
            sent,
            limited,
            failed,
            archived,
            r.llen(keys.HOT_WINDOW),
            r.llen(keys.ARCHIVE_QUEUE),
            r.scard(keys.ONLINE_SET),
        )
    )
    print("消息表总行数={}".format(mysql_count()))
    return 0 if failed == 0 and sent == args.count else 1


if __name__ == "__main__":
    sys.exit(main())
