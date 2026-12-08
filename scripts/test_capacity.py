"""F7 容量控制：内存热窗口不超过 200 条，更早消息只能从 MySQL 查。"""

import sys

from _common import BASE, cleanup, new_session, redis_conn, report, send, wait_archived
from app.services import keys

NICK = "cap_tester"
TOTAL = 300


def main():
    session = new_session(NICK)
    try:
        for i in range(TOTAL):
            status, body = send(session, "cap-msg-{:03d}".format(i))
            if status != 200:
                print("发送失败：", status, body)
                return 1

        archived = wait_archived(NICK, TOTAL, timeout=60)
        hot_len = redis_conn().llen(keys.HOT_WINDOW)
        ok_hot = report(
            "F7 热窗口不超过 200",
            hot_len <= 200,
            "发送={} 归档={} 热窗口长度={}".format(TOTAL, archived, hot_len),
        )

        cursor = None
        total = 0
        pages = 0
        reached = False
        while pages < 40:
            url = BASE + "/api/history"
            if cursor is not None:
                url += "?before={}".format(cursor)
            data = session.get(url).json()
            total += len(data["messages"])
            pages += 1
            cursor = data["next_before"]
            if data["reached_end"]:
                reached = True
                break

        ok_history = report(
            "F7 更早消息可从 MySQL 查",
            reached and total >= TOTAL,
            "历史条数={} 页数={} 到最早一页={}".format(total, pages, reached),
        )
        return 0 if (ok_hot and ok_history) else 1
    finally:
        cleanup(NICK)


if __name__ == "__main__":
    sys.exit(main())
