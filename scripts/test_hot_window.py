"""F3 消息展示：进入聊天室显示最近 20 条（昵称、内容、时间）。"""

import sys

from _common import BASE, cleanup, new_session, report, send, wait_archived

NICK = "hot_tester"
TOTAL = 30


def main():
    session = new_session(NICK)
    try:
        for i in range(TOTAL):
            status, body = send(session, "hot-msg-{:03d}".format(i))
            if status != 200:
                print("发送失败：", status, body)
                return 1
        wait_archived(NICK, TOTAL)

        data = session.get(BASE + "/api/messages").json()
        items = data["messages"]
        fields_ok = bool(items) and all(
            key in items[0] for key in ("nickname", "content", "sent_at")
        )
        ok_count = report(
            "F3 首屏 20 条",
            len(items) == 20,
            "造 {} 条后首屏返回 {} 条".format(TOTAL, len(items)),
        )
        ok_fields = report(
            "F3 含昵称、内容、时间",
            fields_ok,
            "字段={}".format(sorted(items[0].keys()) if items else []),
        )
        ok_order = report(
            "F3 最新在前",
            bool(items) and items[0]["content"] == "hot-msg-{:03d}".format(TOTAL - 1),
            "首条={}".format(items[0]["content"] if items else None),
        )
        return 0 if (ok_count and ok_fields and ok_order) else 1
    finally:
        cleanup(NICK)


if __name__ == "__main__":
    sys.exit(main())
