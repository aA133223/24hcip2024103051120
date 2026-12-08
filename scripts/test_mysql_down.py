"""故障分支：MySQL 不可用时的降级放行、页面提示与恢复后追平。"""

import sys

import requests

from _common import (
    BASE,
    cleanup,
    query,
    report,
    send,
    start_mysql,
    start_worker,
    stop_mysql,
    wait_archived,
    worker_pids,
)

NICK = "down_tester"


def main():
    if not worker_pids():
        start_worker()

    session = requests.Session()
    try:
        stopped = stop_mysql()
        ok_stop = report(
            "停止便携 MySQL",
            bool(stopped),
            "停止进程={}".format(stopped),
        )

        resp = session.post(
            BASE + "/login", data={"nickname": NICK}, allow_redirects=False
        )
        ok_login = report(
            "MySQL 不可用时登录降级放行",
            resp.status_code == 302,
            "状态={}".format(resp.status_code),
        )

        status, body = send(session, "down-msg-001")
        ok_send = report(
            "MySQL 不可用时发送放行",
            status == 200 and body.get("ok") is True,
            "状态={}".format(status),
        )

        data = session.get(BASE + "/api/messages").json()
        ok_hot = report(
            "热窗口仍可读且返回降级提示",
            data.get("ok") is True
            and len(data.get("messages", [])) >= 1
            and bool(data.get("degraded")),
            "条数={} 降级提示={}".format(
                len(data.get("messages", [])), data.get("degraded")
            ),
        )

        page = session.get(BASE + "/chat")
        ok_page = report(
            "页面显示降级提示",
            page.status_code == 200 and "历史消息" in page.text,
            "状态={}".format(page.status_code),
        )

        hist = session.get(BASE + "/api/history")
        ok_hist = report(
            "历史查询返回 503",
            hist.status_code == 503,
            "状态={} 提示={}".format(hist.status_code, hist.json().get("error")),
        )

        recovered = start_mysql()
        ok_recover = report("MySQL 恢复可用", recovered, "ping={}".format(recovered))

        send(session, "down-msg-002")
        archived = wait_archived(NICK, 2, timeout=60)
        accounts = query(
            "SELECT COUNT(*) AS c FROM account WHERE nickname = %s", (NICK,)
        )[0]["c"]
        ok_catchup = report(
            "恢复后归档追平且账号补写",
            archived == 2 and accounts == 1,
            "归档={} 账号表行数={}".format(archived, accounts),
        )

        results = [
            ok_stop,
            ok_login,
            ok_send,
            ok_hot,
            ok_page,
            ok_hist,
            ok_recover,
            ok_catchup,
        ]
        return 0 if all(results) else 1
    finally:
        try:
            start_mysql()
            cleanup(NICK)
        except Exception as exc:  # 清理失败不影响已得出的结论
            print("清理失败：{}".format(exc))


if __name__ == "__main__":
    sys.exit(main())
