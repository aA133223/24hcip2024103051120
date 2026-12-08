"""N3 落地时延：消息从发送到出现在 MySQL 不超过 3 秒。"""

import sys
import time

from _common import cleanup, new_session, query, report, send, wait_archived

NICK = "lag_tester"
TOTAL = 50


def main():
    session = new_session(NICK)
    try:
        start = time.time()
        for i in range(TOTAL):
            status, body = send(session, "lag-msg-{:03d}".format(i))
            if status != 200:
                print("发送失败：", status, body)
                return 1

        archived = wait_archived(NICK, TOTAL, timeout=15)
        elapsed = time.time() - start

        rows = query(
            "SELECT TIMESTAMPDIFF(MICROSECOND, sent_at, archived_at) / 1000.0 AS lag_ms "
            "FROM message WHERE nickname = %s",
            (NICK,),
        )
        lags = sorted(row["lag_ms"] for row in rows)
        max_lag = lags[-1] if lags else 0
        p95 = lags[int(len(lags) * 0.95) - 1] if lags else 0
        avg = sum(lags) / len(lags) if lags else 0

        ok = report(
            "N3 落地时延不超过 3 秒",
            archived == TOTAL and max_lag <= 3000,
            "条数={} 最大={:.1f}ms P95={:.1f}ms 平均={:.1f}ms 端到端={:.2f}s".format(
                archived, max_lag, p95, avg, elapsed
            ),
        )
        return 0 if ok else 1
    finally:
        cleanup(NICK)


if __name__ == "__main__":
    sys.exit(main())
