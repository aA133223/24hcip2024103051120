"""F6 历史翻页：每页 20 条，可向前翻，到最早一页有明确提示；连续翻页不重不漏。"""

import sys

from _common import (
    BASE,
    cleanup,
    mysql_count,
    new_session,
    report,
    send,
    wait_archived,
)
from app.db.mysql import get_conn

NICK = "hist_tester"
TOTAL = 70


def main():
    session = new_session(NICK)
    try:
        for i in range(TOTAL):
            status, body = send(session, "history-msg-{:03d}".format(i))
            if status != 200:
                print("发送失败：", status, body)
                return 1

        archived = wait_archived(NICK, TOTAL)
        if archived != TOTAL:
            print("归档条数不足：{} / {}".format(archived, TOTAL))
            return 1

        # 连续翻 4 页（最后一页不足 20 条）
        pages = []
        cursor = None
        for _ in range(4):
            url = BASE + "/api/history"
            if cursor is not None:
                url += "?before={}".format(cursor)
            data = session.get(url).json()
            pages.append(data)
            cursor = data["next_before"]
            if data["reached_end"]:
                break

        ids = [m["id"] for page in pages for m in page["messages"]]
        sizes = [len(page["messages"]) for page in pages]
        strictly_desc = all(
            ids[i] > ids[i + 1] for i in range(len(ids) - 1)
        )
        no_dup = len(ids) == len(set(ids))

        with get_conn() as conn:
            with conn.cursor() as cur:
                # 历史分页返回全部昵称的消息，因此与库内全部消息比对
                cur.execute("SELECT id FROM message")
                db_ids = [row["id"] for row in cur.fetchall()]
            conn.commit()
        no_missing = set(ids) == set(db_ids)

        # 热窗口最旧一条与历史第一页的衔接：不得重复
        hot = session.get(BASE + "/api/messages").json()["messages"]
        oldest_idem = hot[-1]["idem_key"]
        linked = session.get(
            BASE + "/api/history?before_idem={}".format(oldest_idem)
        ).json()
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id FROM message WHERE idem_key = %s", (oldest_idem,)
                )
                oldest_id = cur.fetchone()["id"]
            conn.commit()
        linked_ok = all(m["id"] < oldest_id for m in linked["messages"])

        ok = report(
            "F6 历史翻页",
            strictly_desc and no_dup and no_missing and linked_ok,
            "页大小={} 总条数={} 严格递减={} 不重复={} 不遗漏={} 衔接无重复={}".format(
                sizes, len(ids), strictly_desc, no_dup, no_missing, linked_ok
            ),
        )
        ok = report(
            "F6 最早一页提示",
            pages[-1]["reached_end"] is True,
            "末页 reached_end={}".format(pages[-1]["reached_end"]),
        ) and ok
        return 0 if ok else 1
    finally:
        cleanup(NICK)


if __name__ == "__main__":
    sys.exit(main())
