import os

from dotenv import load_dotenv

load_dotenv()


def _int(name, default):
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


class Config:
    """统一配置入口：连接参数来自 .env，业务常量来自指导书约束。"""

    # Web
    FLASK_HOST = os.getenv("FLASK_HOST", "127.0.0.1")
    FLASK_PORT = _int("FLASK_PORT", 5000)
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-key")

    # MySQL 8.0 权威持久层
    MYSQL_HOST = os.getenv("MYSQL_HOST", "127.0.0.1")
    MYSQL_PORT = _int("MYSQL_PORT", 3308)
    MYSQL_USER = os.getenv("MYSQL_USER", "root")
    MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD", "")
    MYSQL_DATABASE = os.getenv("MYSQL_DATABASE", "chatroom")

    # Redis 5.0 实时缓存与状态层
    REDIS_HOST = os.getenv("REDIS_HOST", "127.0.0.1")
    REDIS_PORT = _int("REDIS_PORT", 6380)
    REDIS_DB = _int("REDIS_DB", 0)
    REDIS_PREFIX = os.getenv("REDIS_PREFIX", "chat:")

    # 业务常量
    NICK_MIN_LEN = 1
    NICK_MAX_LEN = 32
    MAX_CONTENT_LEN = 500
    PAGE_SIZE = 20
    HOT_WINDOW_MAX = 200
    SESSION_TTL = 1800  # 30 分钟无操作需重新登录
    DUP_CONTENT_TTL = 120  # 同一昵称 120 秒内禁止重复内容
    ONLINE_TTL = 600  # 10 分钟无活动视为离线
    COOKIE_NAME = "chat_token"

    # 归档 Worker
    ARCHIVE_BATCH = 100
    ARCHIVE_INTERVAL = 0.2
