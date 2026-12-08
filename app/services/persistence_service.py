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
