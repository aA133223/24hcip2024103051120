"""持久服务层：账号落库、消息归档、登录审计、历史分页。

约束：只访问 MySQL，不参与毫秒级限流判定。
"""

from app.db.mysql import get_conn, transaction


def format_message_row(row):
    """把 MySQL 行转成与 Redis 消息体一致的结构（时间保留毫秒）。"""
    sent_at = row["sent_at"]
    if hasattr(sent_at, "strftime"):
        sent_at = sent_at.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
    return {
        "idem_key": row["idem_key"],
        "nickname": row["nickname"],
        "content": row["content"],
        "sent_at": str(sent_at),
    }


def upsert_account(nickname):
    """账号落库：昵称唯一约束是唯一性的最终裁决，重复登录只刷新最近登录时间。"""
    sql = (
        "INSERT INTO account (nickname, status, created_at, last_login_at) "
        "VALUES (%s, 1, NOW(3), NOW(3)) "
        "ON DUPLICATE KEY UPDATE last_login_at = NOW(3)"
    )
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (nickname,))


def write_audit(nickname, action, ip):
    """登录与登出留痕。"""
    sql = (
        "INSERT INTO audit_log (nickname, action, ip, created_at) "
        "VALUES (%s, %s, %s, NOW(3))"
    )
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (nickname, action, ip or ""))


def recent_messages(limit):
    """旁路缓存回源：取最近 limit 条消息，id 倒序（最新在前）。"""
    sql = (
        "SELECT idem_key, nickname, content, sent_at FROM message "
        "ORDER BY id DESC LIMIT %s"
    )
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (limit,))
            return cur.fetchall()


def archive_messages(messages):
    """批量幂等归档：INSERT IGNORE 依赖 uk_idem 丢弃重复归档。"""
    if not messages:
        return 0
    sql = (
        "INSERT IGNORE INTO message (idem_key, nickname, content, sent_at) "
        "VALUES (%s, %s, %s, %s)"
    )
    rows = [
        (m["idem_key"], m["nickname"], m["content"], m["sent_at"]) for m in messages
    ]
    with transaction() as conn:
        with conn.cursor() as cur:
            return cur.executemany(sql, rows)


def history_before(before_id, limit):
    """历史分页：按主键游标（keyset）向前翻，只走 MySQL，不走缓存。"""
    if before_id:
        sql = (
            "SELECT id, idem_key, nickname, content, sent_at FROM message "
            "WHERE id < %s ORDER BY id DESC LIMIT %s"
        )
        params = (before_id, limit)
    else:
        sql = (
            "SELECT id, idem_key, nickname, content, sent_at FROM message "
            "ORDER BY id DESC LIMIT %s"
        )
        params = (limit,)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall()


def oldest_message_id():
    """最早一条消息的 id，用于判定"已到最早一页"。"""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT MIN(id) AS min_id FROM message")
            row = cur.fetchone()
    return row["min_id"] if row else None


def message_id_by_idem(idem_key):
    """按幂等键反查消息序号，用于从热窗口最旧一条衔接到历史分页。"""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM message WHERE idem_key = %s", (idem_key,))
            row = cur.fetchone()
    return row["id"] if row else None
