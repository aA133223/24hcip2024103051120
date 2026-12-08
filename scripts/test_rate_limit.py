"""F4 发送与限流：单条不超过 500 字；同一昵称 120 秒内重复内容被拒并提示剩余秒数。"""

import sys

from _common import cleanup, new_session, report, send
from app.config import Config

NICK = "rate_tester"


def main():
    session = new_session(NICK)
    try:
        status1, _ = send(session, "dup-content")
        status2, body2 = send(session, "dup-content")
        ok_dup = report(
            "F4 重复内容被拒",
            status1 == 200 and status2 == 429 and body2.get("code") == "rate_limited",
            "首次={} 二次={} code={}".format(status1, status2, body2.get("code")),
        )

        retry_after = body2.get("retry_after", 0)
        ok_seconds = report(
            "F4 提示剩余秒数正确",
            0 < retry_after <= Config.DUP_CONTENT_TTL,
            "剩余秒数={}（上限 {}）".format(retry_after, Config.DUP_CONTENT_TTL),
        )

        status3, _ = send(session, "other-content")
        ok_other = report("F4 不同内容放行", status3 == 200, "状态={}".format(status3))

        status4, body4 = send(session, "x" * (Config.MAX_CONTENT_LEN + 1))
        ok_long = report(
            "F4 超长被拒",
            status4 == 400,
            "状态={} 提示={}".format(status4, body4.get("error")),
        )

        status5, _ = send(session, "y" * Config.MAX_CONTENT_LEN)
        ok_limit = report(
            "F4 恰好 500 字放行", status5 == 200, "状态={}".format(status5)
        )

        ok = ok_dup and ok_seconds and ok_other and ok_long and ok_limit
        return 0 if ok else 1
    finally:
        cleanup(NICK)


if __name__ == "__main__":
    sys.exit(main())
