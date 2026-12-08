"""F2 会话保持：30 分钟无操作需重新登录；删除令牌后访问聊天室页跳回登录页。"""

import sys

from _common import BASE, cleanup, new_session, redis_conn, report
from app.config import Config
from app.services import keys

NICK = "session_tester"


def main():
    session = new_session(NICK)
    token = session.cookies.get(Config.COOKIE_NAME)
    r = redis_conn()

    ttl = r.ttl(keys.session_key(token))
    ok_ttl = report(
        "F2 令牌带过期时间",
        0 < ttl <= Config.SESSION_TTL,
        "TTL={} 秒（上限 {}）".format(ttl, Config.SESSION_TTL),
    )

    r.delete(keys.session_key(token))
    resp = session.get(BASE + "/chat", allow_redirects=False)
    ok_redirect = report(
        "F2 删除令牌后跳回登录页",
        resp.status_code == 302 and resp.headers.get("Location") == "/login",
        "状态={} 跳转={}".format(resp.status_code, resp.headers.get("Location")),
    )

    cleanup(NICK)
    return 0 if (ok_ttl and ok_redirect) else 1


if __name__ == "__main__":
    sys.exit(main())
