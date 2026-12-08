"""归档中断与进程被杀：量化丢失窗口。

阶段 1：杀 Worker 后发送消息，消息留在 Redis 归档队列，重启后追平，丢失 0 条。
阶段 2：Worker 正在消费积压时被杀，量化在途批次条数；重启后由在途记录补写，最终丢失 0 条。
阶段 3：模拟 Redis 崩溃导致归档队列与在途批次丢失，量化真正的丢失条数与时间窗上界。
"""

import json
import os
import subprocess
import sys
import time
import uuid

from _common import PROJECT_ROOT, cleanup, new_session, query, redis_conn, report, send
from app.config import Config
from app.db.mysql import get_conn
from app.services import keys

NICK = "kill_tester"
PHASE1_COUNT = 50
PHASE2_COUNT = 2000
PHASE3_COUNT = 50


def worker_pids():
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
    env = dict(os.environ)
    env["PYTHONPATH"] = PROJECT_ROOT
    return subprocess.Popen(
        [sys.executable, "-m", "app.archive_worker"],
        cwd=PROJECT_ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def count_in_db():
    return query("SELECT COUNT(*) AS c FROM message WHERE nickname = %s", (NICK,))[0][
        "c"
    ]


def wait_count(expected, timeout):
    deadline = time.time() + timeout
    count = count_in_db()
    while count < expected and time.time() < deadline:
        time.sleep(0.2)
        count = count_in_db()
    return count


def measure_batch_write(size):
    """实测单批落库耗时（写后回滚，不留数据）。"""
    rows = [
        (uuid.uuid4().hex, "bench_nick", "bench", "2026-01-01 00:00:00.000")
        for _ in range(size)
    ]
    sql = (
        "INSERT IGNORE INTO message (idem_key, nickname, content, sent_at) "
        "VALUES (%s, %s, %s, %s)"
    )
    start = time.perf_counter()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.executemany(sql, rows)
        conn.rollback()
    return (time.perf_counter() - start) * 1000


def main():
    session = new_session(NICK)
    r = redis_conn()
    try:
        # 阶段 1：归档中断后补写
        killed = kill_workers()
        for i in range(PHASE1_COUNT):
            send(session, "kill-p1-{:03d}".format(i))
        queue_len = r.llen(keys.ARCHIVE_QUEUE)
        db_before = count_in_db()

        start_worker()
        db_after = wait_count(PHASE1_COUNT, 20)
        ok1 = report(
            "归档中断后补写",
            queue_len == PHASE1_COUNT and db_before == 0 and db_after == PHASE1_COUNT,
            "杀掉 Worker={} 个；发送={} 队列={} 落库={} 重启后落库={} 丢失={}".format(
                len(killed),
                PHASE1_COUNT,
                queue_len,
                db_before,
                db_after,
                PHASE1_COUNT - db_after,
            ),
        )

        # 阶段 2：消费积压途中被杀，验证在途批次可补写
        baseline = count_in_db()
        kill_workers()
        for i in range(PHASE2_COUNT):
            send(session, "kill-p2-{:04d}".format(i))

        start_worker()
        deadline = time.time() + 15
        while time.time() < deadline:
            if r.hlen(keys.ARCHIVE_PENDING) > 0:
                break
            time.sleep(0.005)
        kill_workers()

        queue_len = r.llen(keys.ARCHIVE_QUEUE)
        pending = r.hlen(keys.ARCHIVE_PENDING)
        db_mid = count_in_db() - baseline
        accounted = db_mid + queue_len + pending

        start_worker()
        db_final = wait_count(baseline + PHASE2_COUNT, 60) - baseline
        ok2 = report(
            "进程被杀后在途批次可补写",
            db_final == PHASE2_COUNT and accounted == PHASE2_COUNT,
            "发送={} 被杀时 落库={} 队列={} 在途={} 合计={} 重启后落库={} 最终丢失={}".format(
                PHASE2_COUNT,
                db_mid,
                queue_len,
                pending,
                accounted,
                db_final,
                PHASE2_COUNT - db_final,
            ),
        )

        # 阶段 3：模拟 Redis 崩溃，队列与在途批次丢失
        baseline = count_in_db()
        kill_workers()
        for i in range(PHASE3_COUNT):
            send(session, "kill-p3-{:03d}".format(i))
        lost_queue = r.llen(keys.ARCHIVE_QUEUE) + r.hlen(keys.ARCHIVE_PENDING)
        r.delete(keys.ARCHIVE_QUEUE, keys.ARCHIVE_PENDING)

        start_worker()
        time.sleep(1)
        db_phase3 = count_in_db() - baseline
        lost = PHASE3_COUNT - db_phase3
        batch_ms = measure_batch_write(Config.ARCHIVE_BATCH)
        window_ms = int(Config.ARCHIVE_INTERVAL * 1000) + batch_ms
        ok3 = report(
            "队列数据丢失的丢失窗口",
            lost == PHASE3_COUNT,
            "发送={} 队列中丢失={} 落库={} 丢失={} 时间窗上界={}ms（轮询间隔 {}ms + 单批落库 {:.1f}ms）".format(
                PHASE3_COUNT,
                lost_queue,
                db_phase3,
                lost,
                int(window_ms),
                int(Config.ARCHIVE_INTERVAL * 1000),
                batch_ms,
            ),
        )

        return 0 if (ok1 and ok2 and ok3) else 1
    finally:
        cleanup(NICK)


if __name__ == "__main__":
    sys.exit(main())
