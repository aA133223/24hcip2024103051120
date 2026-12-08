"""F5 在线用户：显示在线人数与昵称列表，登出后消失，10 分钟无活动视为离线。"""

import sys
import time

from _common import BASE, cleanup, new_session, redis_conn, report
from app.config import Config
from app.services import keys

NICK_A = "online_a"
NICK_B = "online_b"


def main():
    a = new_session(NICK_A)
    b = new_session(NICK_B)
    try:
        data = a.get(BASE + "/api/online").json()
        ok_both = report(
            "F5 在线列表含两个昵称",
            NICK_A in data["online"] and NICK_B in data["online"],
            "在线={} 人数={}".format(data["online"], data["online_count"]),
        )

        b.get(BASE + "/logout", allow_redirects=False)
        data = a.get(BASE + "/api/online").json()
        ok_logout = report(
            "F5 登出后消失",
            NICK_B not in data["online"],
            "在线={}".format(data["online"]),
        )

        # 把 A 的活跃时间改到超时阈值之前，验证定时清理
        r = redis_conn()
        r.hset(keys.ONLINE_LAST, NICK_A, int(time.time()) - Config.ONLINE_TTL - 1)
        data = a.get(BASE + "/api/online").json()
        ok_timeout = report(
            "F5 10 分钟无活动视为离线",
            NICK_A not in data["online"],
            "在线={} 阈值={} 秒".format(data["online"], Config.ONLINE_TTL),
        )

        ok = ok_both and ok_logout and ok_timeout
        return 0 if ok else 1
    finally:
        cleanup(NICK_A)
        cleanup(NICK_B)


if __name__ == "__main__":
    sys.exit(main())
