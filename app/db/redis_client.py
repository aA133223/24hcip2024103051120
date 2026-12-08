import redis

from app.config import Config

_client = None


def get_redis():
    """全局单例客户端，redis-py 内部自带连接池。"""
    global _client
    if _client is None:
        _client = redis.Redis(
            host=Config.REDIS_HOST,
            port=Config.REDIS_PORT,
            db=Config.REDIS_DB,
            decode_responses=True,
            socket_connect_timeout=3,
            socket_timeout=3,
            health_check_interval=30,
            max_connections=20,
        )
    return _client


def ping():
    """健康探测：Redis 不可用时服务层据此降级。"""
    try:
        return bool(get_redis().ping())
    except Exception:
        return False
