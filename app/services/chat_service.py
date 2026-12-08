"""实时服务层：热消息窗口读写、刷屏判定、在线集合与心跳、超时清理。

约束：只访问 Redis；不落库、不做历史分页。回源与归档交给持久服务层。
"""

import hashlib
import json
import time
import uuid

from app.config import Config
from app.db import redis_client
from app.services import keys, persistence_service
from app.services.errors import RateLimited, ServiceError

# A2：入归档队列 + 写热窗口 + 裁剪，用一条 Lua 原子完成。
# 顺序必须是"先入队再裁剪"，否则被裁掉的消息会从归档队列里消失，丢失窗口无上界。
LUA_PUBLISH = """
local queue = KEYS[1]
local hot = KEYS[2]
local payload = ARGV[1]
local maxlen = tonumber(ARGV[2])
redis.call('LPUSH', queue, payload)
redis.call('LPUSH', hot, payload)
redis.call('LTRIM', hot, 0, maxlen - 1)
return redis.call('LLEN', hot)
"""

# A2：在线超时清理，用一条 Lua 原子完成"判定 + 清理"。
LUA_EVICT_ONLINE = """
local online = KEYS[1]
local last = KEYS[2]
local deadline = tonumber(ARGV[1])
local members = redis.call('HGETALL', last)
local evicted = {}
for i = 1, #members, 2 do
  local nick = members[i]
  local ts = tonumber(members[i + 1])
  if ts ~= nil and ts < deadline then
    redis.call('SREM', online, nick)
    redis.call('HDEL', last, nick)
    table.insert(evicted, nick)
  end
end
return evicted
"""

# 旁路缓存回填：仅当热窗口仍为空时写入，避免覆盖并发写入的新消息。
LUA_BACKFILL = """
local hot = KEYS[1]
if redis.call('LLEN', hot) > 0 then
  return 0
end
for i = 1, #ARGV do
  redis.call('RPUSH', hot, ARGV[i])
end
return #ARGV
"""


def _r():
    return redis_client.get_redis()


def _now_ts():
    return int(time.time())


def _now_str():
    now = time.time()
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)) + ".%03d" % int(
        (now % 1) * 1000
    )


def _digest(content):
    return hashlib.sha1(content.encode("utf-8")).hexdigest()


def _row_to_message(row):
    return persistence_service.format_message_row(row)


def validate_content(raw):
    content = (raw or "").strip()
    if not content:
        raise ServiceError("消息内容不能为空")
    if len(content) > Config.MAX_CONTENT_LEN:
        raise ServiceError("单条消息不超过 {} 字".format(Config.MAX_CONTENT_LEN))
    return content


def send(nickname, raw_content):
    """发送消息：限流判定 → 写热窗口并入归档队列 → 立即返回成功。

    写后异步落库：请求只写 Redis，归档 Worker 批量落 MySQL。
    """
    content = validate_content(raw_content)
    r = _r()

    # A2：SET NX EX 单条命令完成"重复内容判定 + 标记写入"
    rl_key = keys.rate_limit_key(nickname, _digest(content))
    if not r.set(rl_key, "1", ex=Config.DUP_CONTENT_TTL, nx=True):
        ttl = r.ttl(rl_key)
        retry_after = ttl if ttl and ttl > 0 else Config.DUP_CONTENT_TTL
        raise RateLimited(
            "同一昵称 {} 秒内不能重复发送相同内容，请等待 {} 秒".format(
                Config.DUP_CONTENT_TTL, retry_after
            ),
            retry_after,
        )

    message = {
        "idem_key": uuid.uuid4().hex,
        "nickname": nickname,
        "content": content,
        "sent_at": _now_str(),
    }
    payload = json.dumps(message, ensure_ascii=False)
    r.eval(
        LUA_PUBLISH,
        2,
        keys.ARCHIVE_QUEUE,
        keys.HOT_WINDOW,
        payload,
        Config.HOT_WINDOW_MAX,
    )
    return message


def recent(limit=None):
    """读热消息：先读 Redis 热窗口，为空才回源 MySQL（旁路缓存）。

    回填只写最近 HOT_WINDOW_MAX 条，绝不把全量历史灌回内存。
    """
    limit = limit or Config.PAGE_SIZE
    r = _r()
    items = r.lrange(keys.HOT_WINDOW, 0, limit - 1)
    if items:
        return [json.loads(item) for item in items]

    rows = persistence_service.recent_messages(Config.HOT_WINDOW_MAX)
    if not rows:
        return []

    # rows 为 id 倒序（最新在前）；热窗口头部也要是最新，因此按最旧到最新依次 RPUSH
    payloads = [
        json.dumps(_row_to_message(row), ensure_ascii=False) for row in reversed(rows)
    ]
    r.eval(LUA_BACKFILL, 1, keys.HOT_WINDOW, *payloads)
    return [json.loads(item) for item in payloads[::-1][:limit]]


def heartbeat(nickname):
    """心跳：标记在线、刷新活跃时间，并顺带清理超时成员。"""
    r = _r()
    pipe = r.pipeline()
    pipe.sadd(keys.ONLINE_SET, nickname)
    pipe.hset(keys.ONLINE_LAST, nickname, _now_ts())
    pipe.execute()
    evict_expired()


def evict_expired():
    """10 分钟无活动视为离线：一条 Lua 原子完成判定与清理。"""
    r = _r()
    deadline = _now_ts() - Config.ONLINE_TTL
    return r.eval(LUA_EVICT_ONLINE, 2, keys.ONLINE_SET, keys.ONLINE_LAST, deadline)


def online_snapshot():
    """在线昵称列表（先清理超时成员）。"""
    r = _r()
    evict_expired()
    return sorted(r.smembers(keys.ONLINE_SET))


def clear_presence(nickname):
    """登出时清理在线状态。"""
    r = _r()
    pipe = r.pipeline()
    pipe.srem(keys.ONLINE_SET, nickname)
    pipe.hdel(keys.ONLINE_LAST, nickname)
    pipe.execute()
