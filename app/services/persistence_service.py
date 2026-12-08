"""持久服务层：账号落库、消息归档、登录审计、历史分页。

约束：只访问 MySQL，不参与毫秒级限流判定。
"""

from app.db.mysql import transaction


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
