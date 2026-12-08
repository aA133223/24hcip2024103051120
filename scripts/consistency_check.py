"""对账脚本：比对 Redis 与 MySQL，全部一致才输出 diff=0（退出码 0）。

判据：
1. 账号表行数 == 昵称占用集合基数
2. 热窗口 idem_key 序列 == MySQL 最近 200 条 idem_key 序列
3. 热窗口每条 idem_key 在 message 表中可查
4. 归档队列与在途批次为空（全部已落库）
5. message 表无重复幂等键
6. 审计表无孤儿昵称
7. 热窗口长度不超过 200（内存可控）
"""

import json
import sys

from _common import query, redis_conn
from app.config import Config
from app.services import keys


def main():
    r = redis_conn()
    diff = 0

    account_count = query("SELECT COUNT(*) AS c FROM account")[0]["c"]
    nick_card = r.scard(keys.NICK_SET)
    d1 = abs(account_count - nick_card)
    diff += d1
    print("1) 账号表 {} 行 / 昵称集合 {} 个 -> 差异 {}".format(account_count, nick_card, d1))

    hot_raw = r.lrange(keys.HOT_WINDOW, 0, -1)
    hot_keys = [json.loads(item)["idem_key"] for item in hot_raw]
    db_rows = query(
        "SELECT idem_key FROM message ORDER BY id DESC LIMIT %s",
        (Config.HOT_WINDOW_MAX,),
    )
    db_keys = [row["idem_key"] for row in db_rows]
    d2 = 0 if hot_keys == db_keys else max(1, abs(len(hot_keys) - len(db_keys)))
    diff += d2
    print(
        "2) 热窗口 {} 条 / MySQL 最近 {} 条，序列{} -> 差异 {}".format(
            len(hot_keys), len(db_keys), "一致" if d2 == 0 else "不一致", d2
        )
    )

    if hot_keys:
        placeholders = ",".join(["%s"] * len(hot_keys))
        found = query(
            "SELECT COUNT(*) AS c FROM message WHERE idem_key IN ({})".format(
                placeholders
            ),
            tuple(hot_keys),
        )[0]["c"]
    else:
        found = 0
    d3 = len(hot_keys) - found
    diff += d3
    print("3) 热窗口消息在 MySQL 中可查 {} / {} -> 差异 {}".format(found, len(hot_keys), d3))

    queue_len = r.llen(keys.ARCHIVE_QUEUE)
    pending_len = r.hlen(keys.ARCHIVE_PENDING)
    d4 = queue_len + pending_len
    diff += d4
    print(
        "4) 归档队列 {} 条 / 在途批次 {} 条 -> 待归档 {}".format(
            queue_len, pending_len, d4
        )
    )

    dup = query(
        "SELECT COUNT(*) AS c FROM (SELECT idem_key FROM message GROUP BY idem_key HAVING COUNT(*) > 1) t"
    )[0]["c"]
    diff += dup
    print("5) message 重复幂等键 {} 组 -> 差异 {}".format(dup, dup))

    orphan = query(
        "SELECT COUNT(*) AS c FROM audit_log a LEFT JOIN account c "
        "ON a.nickname = c.nickname WHERE c.id IS NULL"
    )[0]["c"]
    diff += orphan
    print("6) 审计孤儿昵称 {} 条 -> 差异 {}".format(orphan, orphan))

    d7 = 0 if len(hot_keys) <= Config.HOT_WINDOW_MAX else len(hot_keys) - Config.HOT_WINDOW_MAX
    diff += d7
    print("7) 热窗口长度 {}（上限 {}） -> 差异 {}".format(len(hot_keys), Config.HOT_WINDOW_MAX, d7))

    print("diff={}".format(diff))
    return 0 if diff == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
