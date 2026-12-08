"""服务层：双库健康探测与降级提示。

视图层只调用本服务，不直接探测存储客户端（架构约束 A1）。
"""

from app.db import mysql, redis_client


def snapshot():
    """返回双库可用性快照。"""
    return {"mysql": mysql.ping(), "redis": redis_client.ping()}


def degraded_message(state=None):
    """生成降级提示文案；两库均可用时返回 None。"""
    state = state or snapshot()
    messages = []
    if not state["redis"]:
        messages.append("实时缓存不可用，登录与发送暂时无法使用")
    if not state["mysql"]:
        messages.append("历史消息与登录审计暂不可用，消息仅保存在缓存中")
    return "；".join(messages) if messages else None
