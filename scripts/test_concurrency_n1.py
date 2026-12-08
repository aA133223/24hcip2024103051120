"""N1 并发正确性：10 线程 × 10 轮，昵称唯一、限流准确、归档不丢不重。"""

import concurrent.futures
import sys
import time

from _common import cleanup, new_session, query, report, send

THREADS = 10
ROUNDS = 10
PREFIX = "n1_user_"


def worker(idx):
    nickname = "{}{}".format(PREFIX, idx)
    session = new_session(nickname)
    ok_sends = 0
    dup_rejected = 0
    errors = 0
    for rnd in range(ROUNDS):
        content = "n1-{}-{}".format(idx, rnd)
        status, _ = send(session, content)
        if status == 200:
            ok_sends += 1
        else:
            errors += 1
        if rnd == 0:
            # 立刻重复同一内容，必须被限流拒绝
            status2, _ = send(session, content)
            if status2 == 429:
                dup_rejected += 1
            else:
                errors += 1
    return ok_sends, dup_rejected, errors


def archived_count():
    return query(
        "SELECT COUNT(*) AS c FROM message WHERE nickname LIKE %s", (PREFIX + "%",)
    )[0]["c"]


def main():
    with concurrent.futures.ThreadPoolExecutor(max_workers=THREADS) as pool:
        results = list(pool.map(worker, range(THREADS)))

    ok_sends = sum(item[0] for item in results)
    dup_rejected = sum(item[1] for item in results)
    errors = sum(item[2] for item in results)
    expected = THREADS * ROUNDS

    deadline = time.time() + 30
    archived = archived_count()
    while archived < expected and time.time() < deadline:
        time.sleep(0.2)
        archived = archived_count()

    ok = report(
        "N1 并发发送与限流",
        ok_sends == expected and dup_rejected == THREADS and errors == 0,
        "线程={} 轮数={} 成功={} 限流命中={} 错误={}".format(
            THREADS, ROUNDS, ok_sends, dup_rejected, errors
        ),
    )
    ok_archive = report(
        "N1 归档条数一致",
        archived == expected,
        "期望={} 归档={}".format(expected, archived),
    )

    for idx in range(THREADS):
        cleanup("{}{}".format(PREFIX, idx))
    return 0 if (ok and ok_archive) else 1


if __name__ == "__main__":
    sys.exit(main())
