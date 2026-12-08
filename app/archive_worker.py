"""归档 Worker：把 Redis 归档队列中的消息批量、幂等地写入 MySQL。

独立进程运行：python -m app.archive_worker
约束：只写 MySQL 与归档相关 key，不修改热窗口内容。
"""

import json
import time

from app.config import Config
from app.db import redis_client
from app.services import keys, persistence_service

# A2：取批 + 记录在途批次，用一条 Lua 原子完成。
# 先记在途（pending）再裁剪队列，进程被杀后重启可从 pending 补写。
LUA_TAKE_BATCH = """
local queue = KEYS[1]
local pending = KEYS[2]
local size = tonumber(ARGV[1])
local items = redis.call('LRANGE', queue, 0, size - 1)
if #items == 0 then
  return {}
end
redis.call('LTRIM', queue, size, -1)
for i = 1, #items do
  local raw = items[i]
  local ok, msg = pcall(cjson.decode, raw)
  if ok and type(msg) == 'table' and msg['idem_key'] then
    redis.call('HSET', pending, msg['idem_key'], raw)
  else
    redis.call('HSET', pending, 'raw:' .. redis.sha1hex(raw), raw)
  end
end
return items
"""


def _r():
    return redis_client.get_redis()


def _parse(raw):
    try:
        return json.loads(raw)
    except ValueError:
        return None


def _take_batch(r, size):
    items = r.eval(LUA_TAKE_BATCH, 2, keys.ARCHIVE_QUEUE, keys.ARCHIVE_PENDING, size)
    return [msg for msg in (_parse(raw) for raw in items) if msg]


def _write(r, messages):
    """落库成功后清除在途记录；失败时保留，下一轮由 _flush_pending 补写。"""
    if not messages:
        return
    persistence_service.archive_messages(messages)
    # MySQL 不可用期间登录的账号可能未落库，归档时幂等补写，保证两库可对账
    for nickname in {m["nickname"] for m in messages}:
        persistence_service.upsert_account(nickname)
    r.hdel(keys.ARCHIVE_PENDING, *[m["idem_key"] for m in messages])


def _flush_pending(r):
    """补写：重启或上一轮失败遗留的在途批次。"""
    pending = r.hgetall(keys.ARCHIVE_PENDING)
    if not pending:
        return
    messages = []
    invalid = []
    for field, raw in pending.items():
        msg = _parse(raw)
        if msg and msg.get("idem_key"):
            messages.append(msg)
        else:
            invalid.append(field)
    if invalid:
        # 无法解析的异常数据只记录不阻塞归档
        print("[archive] 丢弃无法解析的在途数据 {} 条".format(len(invalid)), flush=True)
        r.hdel(keys.ARCHIVE_PENDING, *invalid)
    _write(r, messages)


def run():
    r = _r()
    backoff = 0.5
    print("[archive] worker 启动，队列 {}".format(keys.ARCHIVE_QUEUE), flush=True)
    while True:
        try:
            _flush_pending(r)
            batch = _take_batch(r, Config.ARCHIVE_BATCH)
            if not batch:
                time.sleep(Config.ARCHIVE_INTERVAL)
                continue
            _write(r, batch)
            backoff = 0.5
        except Exception as exc:  # 归档失败不能丢批，退避后重试
            print(
                "[archive] 归档失败：{}，{} 秒后重试".format(exc, backoff), flush=True
            )
            time.sleep(backoff)
            backoff = min(backoff * 2, 30)


if __name__ == "__main__":
    run()
