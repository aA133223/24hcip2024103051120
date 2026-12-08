"""N2 响应时间：发送接口 P95 不超过 100 毫秒，且不随历史量增长。

累计历史用 seed_messages 直接入库（1000 条），再复测发送接口并对比。
"""

import sys
import time

import seed_messages
from _common import cleanup, new_session, report, send

NICK = "n2_tester"
SEED_NICK = "n2_seed"
SAMPLES = 200
SEED_COUNT = 1000


def measure(session, prefix):
    latencies = []
    for i in range(SAMPLES):
        start = time.perf_counter()
        status, _ = send(session, "{}-{:04d}".format(prefix, i))
        latencies.append((time.perf_counter() - start) * 1000)
        if status != 200:
            raise RuntimeError("发送失败，状态码 {}".format(status))
    latencies.sort()
    p95 = latencies[int(len(latencies) * 0.95) - 1]
    return p95, sum(latencies) / len(latencies), latencies[-1]


def main():
    session = new_session(NICK)
    try:
        p95_before, avg_before, max_before = measure(session, "n2-base")

        seed_messages.seed(SEED_NICK, SEED_COUNT)

        p95_after, avg_after, max_after = measure(session, "n2-after")

        ok = report(
            "N2 发送 P95 不超过 100 毫秒",
            p95_before <= 100 and p95_after <= 100,
            "累计前 P95={:.1f}ms 平均={:.1f}ms；累计 {} 条后 P95={:.1f}ms 平均={:.1f}ms".format(
                p95_before, avg_before, SEED_COUNT, p95_after, avg_after
            ),
        )
        ok_growth = report(
            "N2 不随历史量增长",
            p95_after - p95_before <= 20,
            "P95 变化={:.1f}ms（阈值 20ms）".format(p95_after - p95_before),
        )
        return 0 if (ok and ok_growth) else 1
    finally:
        cleanup(NICK)
        cleanup(SEED_NICK)


if __name__ == "__main__":
    sys.exit(main())
