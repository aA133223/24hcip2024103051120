"""重建脚本：Redis 被清空后，从 MySQL 重建昵称集合与最近 200 条热消息。

用法：python scripts/rebuild_redis.py [--limit 200]
注意：归档队列与在途批次不可重建，本脚本只报告不清理，避免丢消息。
"""

import argparse
import json
import sys

from _common import query, redis_conn
from app.config import Config
from app.services import keys, persistence_service


def rebuild_nick_set(r):
    nicks = [row["nickname"] for row in query("SELECT nickname FROM account")]
    r.delete(keys.NICK_SET)
    if nicks:
        r.sadd(keys.NICK_SET, *nicks)
    return len(nicks)


def rebuild_hot_window(r, limit):
    rows = persistence_service.recent_messages(limit)  # 最新在前
    # RPUSH 的第一个元素落在列表头部，按"最新在前"写入即可保证头部为最新消息
    payloads = [
        json.dumps(persistence_service.format_message_row(row), ensure_ascii=False)
        for row in rows
    ]
    r.delete(keys.HOT_WINDOW)
    if payloads:
        r.rpush(keys.HOT_WINDOW, *payloads)
    return len(payloads)


def clear_volatile(r):
    """清理易失状态：在线集合、活跃时间映射、刷屏标记（本来就不可重建）。"""
    r.delete(keys.ONLINE_SET, keys.ONLINE_LAST)
    for key in r.scan_iter("{}rl:*".format(Config.REDIS_PREFIX)):
        r.delete(key)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=Config.HOT_WINDOW_MAX)
    args = parser.parse_args()

    r = redis_conn()
    nicks = rebuild_nick_set(r)
    hot = rebuild_hot_window(r, args.limit)
    clear_volatile(r)

    queue_len = r.llen(keys.ARCHIVE_QUEUE)
    pending_len = r.hlen(keys.ARCHIVE_PENDING)
    print(
        "重建完成：昵称集合 {} 个，热窗口 {} 条；归档队列 {} 条、在途 {} 条（不可重建，保留给 Worker 消费）".format(
            nicks, hot, queue_len, pending_len
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
