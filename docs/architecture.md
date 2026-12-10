# 架构与数据架构说明

## 1. 架构类型

**分层单体（Layered Monolith）+ 旁路缓存（Cache-Aside）+ 热冷分层存储（Hot-Cold Tiering）**

| 层 | 代码位置 | 职责 | 禁止事项 |
| --- | --- | --- | --- |
| 视图层 | `app/views/`、`app/templates/` | 页面渲染、Cookie 下发与读取、表单校验提示 | 不得直接连接 Redis 或 MySQL |
| 实时服务层 | `app/services/auth_service.py`、`app/services/chat_service.py` | 昵称占位、令牌签发与校验、热消息窗口读写、刷屏判定、在线集合与心跳 | 不落库、不做历史分页 |
| 持久服务层 | `app/services/persistence_service.py` | 账号落库、消息归档、登录审计、历史分页查询 | 不参与毫秒级限流判定 |
| 归档机制 | `app/archive_worker.py`（独立进程） | 把 Redis 新增消息批量、幂等写入 MySQL | 不修改热窗口内容 |
| Redis 热区 | `chat:*` | 当前会话、最近 200 条消息、在线状态、限流标记 | 不作唯一数据源 |
| MySQL 冷区 | `account` / `message` / `audit_log` | 历史消息、账号、审计日志 | 不承担实时判定 |

## 2. 架构图

```mermaid
graph TD
    B[浏览器] --> V[视图层 app/views]
    V --> R[实时服务层<br/>auth_service / chat_service]
    V --> P[持久服务层<br/>persistence_service]
    V --> S[状态服务<br/>status_service]
    R --> RD[(Redis 5.0 热区<br/>会话 / 热窗口 / 在线 / 限流 / 归档队列)]
    P --> MY[(MySQL 8.0 冷区<br/>account / message / audit_log)]
    W[归档 Worker<br/>archive_worker 独立进程] --> RD
    W --> MY
```

## 3. 架构硬性约束的落地

| 约束 | 落地方式 |
| --- | --- |
| A1 视图层不得出现存储客户端调用 | `app/views/*` 只导入 `app/services/*` 与 `app/config.py`，不导入 `app/db/*`；降级提示通过 `status_service` 获取 |
| A2 判断加写入必须单条命令 | 昵称占位 `SADD`；令牌 `SET ... EX 1800 NX`；限流 `SET ... NX EX 120`；写热窗口与入队用一条 Lua；在线超时清理用一条 Lua；归档取批用一条 Lua |
| A3 Redis 不作唯一数据源 | 昵称集合与热窗口可从 MySQL 重建；会话、在线状态、限流标记可丢弃（见第 6 节） |
| A4 说明为什么不能只用 Redis | 见第 9 节 |

## 4. 六条数据流向

| # | 触发动作 | 经过组件 | 读写的存储 | 失败分支 |
| --- | --- | --- | --- | --- |
| 1 | 登录（输入昵称提交） | 视图层 → `auth_service.login` → `persistence_service` | Redis：`SADD chat:nick:set`（占位）、`SET chat:session:<token> <nick> EX 1800 NX`（令牌）、`SADD chat:online:set` + `HSET chat:online:last`（在线）；MySQL：`account` 幂等落库、`audit_log` 写 login | `SADD` 返回 0 → 提示"昵称已被占用"；MySQL 不可用 → 降级放行，昵称唯一性暂由 Redis 裁决，恢复后由账号表兜底 |
| 2 | 发送消息 | 视图层 → `chat_service.send` | Redis：`SET chat:rl:<nick>:<sha1> 1 NX EX 120`（限流）、一条 Lua 完成 `LPUSH chat:archive:queue` + `LPUSH chat:msg:hot` + `LTRIM 0 199` | 限流命中 → 429 并返回剩余秒数；内容超 500 字 → 400；写入成功即返回，归档失败不影响发送 |
| 3 | 读热消息（首屏与轮询） | 视图层 → `chat_service.recent` | Redis：`LRANGE chat:msg:hot 0 19`；未命中回源 MySQL `SELECT ... ORDER BY id DESC LIMIT 200` 并回填热窗口 | Redis 不可用 → 页面回到登录页并提示；MySQL 无数据 → 显示"暂无消息" |
| 4 | 读历史消息（点击"加载更早消息"） | 视图层 → `persistence_service.history_before` | MySQL：`WHERE id < :before ORDER BY id DESC LIMIT 20`；按幂等键反查衔接首屏 | MySQL 不可用 → 503 并提示"历史消息暂不可用"；热窗口最旧一条尚未归档 → 返回 `pending=true`，前端提示稍后再试 |
| 5 | 在线用户与登出 | 视图层 → `chat_service.heartbeat` / `online_snapshot` / `clear_presence`、`auth_service.logout` | Redis：`SADD`/`HSET` 心跳、Lua 清理超过 600 秒的成员、登出时 `DEL` 令牌 + `SREM` + `HDEL`；MySQL：`audit_log` 写 logout | 令牌不存在或已过期 → 视为未登录，跳回登录页 |
| 6 | 故障分支 | 任意路径 | 停 MySQL：发送与读热窗口仍可用，页面横幅提示，历史 503；清空 Redis：昵称集合与热窗口为空，在线与会话需重新登录，`rebuild_redis.py` 重建 | 见第 8 节 |

## 5. MySQL 表清单

| 表 | 关键字段 | 约束与索引 | 说明 |
| --- | --- | --- | --- |
| `account` | `id`、`nickname`、`status`、`created_at`、`last_login_at` | `UNIQUE KEY uk_nickname (nickname)` | 昵称唯一性的最终裁决 |
| `message` | `id`（序号）、`idem_key`、`nickname`、`content`、`sent_at`、`archived_at` | `UNIQUE KEY uk_idem (idem_key)`、`KEY idx_sent_at (sent_at)`、`KEY idx_nick_seq (nickname, id)` | 历史消息冷区，只由归档 Worker 写入 |
| `audit_log` | `id`、`nickname`、`action`（login/logout）、`ip`、`created_at` | `KEY idx_nick_time (nickname, created_at)` | 登录与登出留痕 |

两库用昵称逻辑关联：不建外键、不做跨库 JOIN，消息表冗余存昵称。序号使用自增主键 `id`，归档队列 FIFO 保证 `id` 顺序与发送顺序基本一致。

## 6. Redis key 清单

统一前缀 `chat:`，全部登记在 `app/services/keys.py`。

| key | 类型 | 内容 | 过期策略 | 能否重建 |
| --- | --- | --- | --- | --- |
| `chat:nick:set` | Set | 已占用昵称 | 不过期 | 能，从 `account` 全量重建 |
| `chat:session:<token>` | String | 昵称 | `EX 1800`，每次活动续期 | 不能，需重新登录 |
| `chat:msg:hot` | List | 最近消息 JSON（含 `idem_key`） | 不过期，`LTRIM` 控长 200 | 能，从 `message` 最近 200 条重建 |
| `chat:online:set` | Set | 在线昵称 | 定时清理（10 分钟） | 不能，丢失后重新登录即可 |
| `chat:online:last` | Hash | 昵称 → 最近活跃时间戳 | 定时清理（10 分钟） | 不能，丢失后重新心跳即可 |
| `chat:rl:<nick>:<sha1(content)>` | String | "1" | `EX 120` | 不需要重建 |
| `chat:archive:queue` | List | 待归档消息 JSON | 不过期 | 不能，是丢失窗口的来源 |
| `chat:archive:pending` | Hash | `idem_key` → 消息 JSON（在途批次） | 不过期 | 不能，Worker 重启后重放 |

## 7. 缓存与关联策略

- **读：旁路缓存**。先读 Redis 热窗口；为空才回源 MySQL，并且只回填最近 200 条，不把全量历史灌回内存。回填用 Lua 仅在热窗口仍为空时写入，避免覆盖并发写入的新消息。
- **写：写后异步落库**。请求只写 Redis 即返回成功，归档 Worker 批量落 MySQL。收益是发送接口不等待磁盘写入（实测累计前 P95=2.7ms，累计 1000 条后 P95=2.8ms，不随历史量增长）；代价是允许丢失的时间窗，见第 8 节。
- **关联**：两库用昵称逻辑关联，不建外键、不做跨库 JOIN。
- **幂等**：幂等键在 Redis 消息体与 MySQL `uk_idem` 中是同一个值，归档使用 `INSERT IGNORE`，重复归档被丢弃。

## 8. 一致性与恢复策略

| 场景 | 现象 | 处理方式 | 实测 |
| --- | --- | --- | --- |
| Redis 被清空 | 昵称集合与热窗口为空，在线与会话失效 | `rebuild_redis.py` 重建昵称集合与最近 200 条热窗口，再跑 `consistency_check.py` | `FLUSHALL` 后重建，对账 `diff=0` |
| 归档中断（Worker 被杀） | 消息留在归档队列，未落库 | 队列保留在 Redis，Worker 重启后继续消费 | 杀 Worker 后队列 50 条，重启追平，丢失 0 |
| 消费积压途中被杀 | 在途批次已出队但可能未提交 | 取批时同步写入 `chat:archive:pending`，重启后先重放 pending 再消费队列 | 发送 2000 条，被杀后合计可核对，最终丢失 0 |
| Redis 崩溃丢队列 | 归档队列与在途批次一起丢失 | 无法恢复，只能量化丢失窗口 | 丢失 50 条，时间窗上界 206ms（轮询 200ms + 单批落库 6.9ms），最大风险条数等于归档批量 100 |
| MySQL 不可用 | 账号与审计写失败、历史查询失败 | 登录与发送降级放行，页面横幅提示，历史返回 503；恢复后归档追平并幂等补写账号 | 8 项检查全部通过，归档追平且账号补写 |
| 两库不一致 | 昵称集合与账号表、热窗口与消息表不一致 | `consistency_check.py` 逐项输出差异，全部为 0 才输出 `diff=0` | 日常与重建后均为 `diff=0` |

对账判据：账号表行数 = 昵称集合基数；热窗口 `idem_key` 序列 = MySQL 最近 200 条序列；热窗口每条在 `message` 中可查；归档队列与在途批次为空；`message` 无重复幂等键；审计无孤儿昵称；热窗口长度不超过 200。

## 9. 为什么不能只用 Redis

| 维度 | 只用 Redis 的问题 | 本项目的做法 |
| --- | --- | --- |
| 唯一性约束 | Redis 的 Set 只能保证"当前占用"，没有持久化的唯一约束；重启或被清空后唯一性裁决消失 | 昵称唯一性最终由 MySQL `uk_nickname` 裁决，Redis 集合可从账号表重建 |
| 历史翻查 | 需要翻页、排序、长期保存；全量放内存成本随历史量线性增长，且分页偏移无界 | 热窗口只留最近 200 条，更早消息走 MySQL 主键游标分页，内存占用恒定 |
| 内存成本 | 消息历史是不断增长的数据，放进内存无法控制上限 | 内存只放会话、在线状态、限流标记与 200 条热消息；历史落盘 |

因此 Redis 承担"实时、可丢弃、可重建"的部分，MySQL 承担"权威、需长期保存、需约束"的部分。
