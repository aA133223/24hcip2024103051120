"""造数据脚本：直接向 MySQL 批量写入历史消息，并重建热窗口保持两库一致。

用法：python scripts/seed_messages.py --nick seed_user --count 1000
用途：快速造出"历史量很大"的场景，用于验证热窗口控长与响应时间不随历史增长。
"""

import argparse
import sys
import time
import uuid

from _common import cleanup, query, redis_conn
from app.config import Config
from app.db.mysql import transaction
from app.services import keys, persistence_service

import rebuild_redis


def seed(nickname, count):
    """写入 count 条历史消息（sent_at 递增，最新一条接近当前时间）。"""
    now = time.time()
    rows = []
    for i in range(count):
        sent = now - (count - i)
        sent_at = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(sent)) + ".%03d" % (
            int((sent % 1) * 1000)
        )
        rows.append((uuid.uuid4().hex, nickname, "seed-msg-{:05d}".format(i), sent_at))

    sql = (
        "INSERT IGNORE INTO message (idem_key, nickname, content, sent_at) "
        "VALUES (%s, %s, %s, %s)"
    )
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.executemany(sql, rows)

    # 账号与昵称集合同步登记，保持两库可对账
    persistence_service.upsert_account(nickname)
    r = redis_conn()
    r.sadd(keys.NICK_SET, nickname)
    rebuild_redis.rebuild_hot_window(r, Config.HOT_WINDOW_MAX)
    return len(rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--nick", default="seed_user")
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--keep", action="store_true", help="保留同名旧数据")
    args = parser.parse_args()

    if not args.keep:
        cleanup(args.nick, clear_hot=False)

    written = seed(args.nick, args.count)
    total = query(
        "SELECT COUNT(*) AS c FROM message WHERE nickname = %s", (args.nick,)
    )[0]["c"]
    hot_len = redis_conn().llen(keys.HOT_WINDOW)
    print(
        "造数据完成：昵称={} 写入={} 条 库内该昵称={} 条 热窗口长度={}".format(
            args.nick, written, total, hot_len
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
