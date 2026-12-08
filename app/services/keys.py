"""Redis key 统一命名入口：所有 key 必须在此登记，禁止在别处拼字符串。"""

from app.config import Config

P = Config.REDIS_PREFIX

# 昵称占用集合（Set）：昵称原子去重，不过期，可从 account 表全量重建
NICK_SET = P + "nick:set"

# 会话令牌（String）：值为昵称，EX 1800，不可重建，需重新登录
SESSION_KEY = P + "session:{token}"

# 热消息窗口（List）：最近消息 JSON，靠 LTRIM 控长，不设过期，可从 message 表最近 200 条重建
HOT_WINDOW = P + "msg:hot"

# 在线集合（Set）：在线昵称，靠定时清理，易失不可重建
ONLINE_SET = P + "online:set"

# 活跃时间映射（Hash）：昵称 -> 最近活跃时间戳，靠定时清理，易失不可重建
ONLINE_LAST = P + "online:last"

# 刷屏限制标记（String）：EX 120，不需要重建
RATE_LIMIT_KEY = P + "rl:{nick}:{digest}"

# 归档队列（List）：待归档消息 JSON，不过期，不可重建，是丢失窗口的来源
ARCHIVE_QUEUE = P + "archive:queue"

# 归档在途批次（Hash）：idem_key -> 消息 JSON，落库成功后删除，不可重建
ARCHIVE_PENDING = P + "archive:pending"


def session_key(token):
    return SESSION_KEY.format(token=token)


def rate_limit_key(nickname, digest):
    return RATE_LIMIT_KEY.format(nick=nickname, digest=digest)
