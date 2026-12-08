"""实时服务层：昵称占位、令牌签发与校验、会话续期、登出。

约束：只访问 Redis，不落库、不做历史分页；账号与审计交给持久服务层。
"""

import secrets

from app.config import Config
from app.db import redis_client
from app.services import chat_service, keys, persistence_service
from app.services.errors import NicknameTaken, ServiceError


def _r():
    return redis_client.get_redis()


def validate_nickname(raw):
    nickname = (raw or "").strip()
    if not (Config.NICK_MIN_LEN <= len(nickname) <= Config.NICK_MAX_LEN):
        raise ServiceError(
            "昵称需为 {} 至 {} 个字符".format(Config.NICK_MIN_LEN, Config.NICK_MAX_LEN)
        )
    return nickname


def login(raw_nickname, ip=""):
    """登录：昵称原子占位 → 账号落库与审计 → 签发令牌。

    A2：昵称占位用 SADD 单条命令完成"判断+写入"，令牌用 SET NX EX 单条命令签发。
    MySQL 不可用时降级放行：昵称唯一性暂时只由 Redis 裁决，恢复后由账号表兜底。
    """
    nickname = validate_nickname(raw_nickname)
    r = _r()

    if r.sadd(keys.NICK_SET, nickname) == 0:
        raise NicknameTaken()

    try:
        persistence_service.upsert_account(nickname)
        persistence_service.write_audit(nickname, "login", ip)
    except Exception:
        # 降级放行：实时路径不能被持久层阻塞
        pass

    token = secrets.token_urlsafe(32)
    if not r.set(keys.session_key(token), nickname, ex=Config.SESSION_TTL, nx=True):
        raise ServiceError("令牌签发失败，请重试", status=500, code="token_issue_failed")

    # 登录即视为进入聊天室：立即标记在线，后续由页面心跳续期
    chat_service.heartbeat(nickname)
    return nickname, token


def resolve_token(token):
    """校验令牌并续期；令牌不存在或已过期返回 None（30 分钟无操作需重新登录）。"""
    if not token:
        return None
    r = _r()
    key = keys.session_key(token)
    nickname = r.get(key)
    if nickname is None:
        return None
    r.expire(key, Config.SESSION_TTL)
    return nickname


def logout(token, ip=""):
    """登出：删除会话令牌、清理在线状态并写审计，返回被登出的昵称。"""
    if not token:
        return None
    r = _r()
    key = keys.session_key(token)
    nickname = r.get(key)
    if nickname is None:
        return None
    r.delete(key)
    chat_service.clear_presence(nickname)
    try:
        persistence_service.write_audit(nickname, "logout", ip)
    except Exception:
        pass
    return nickname
