# Redis 聊天室（项目一）

> 实训项目：24卓越大数据1班-2024103051120-伍慕枫-项目一

基于 **MySQL 8.0 + Redis 5.0** 的小型内部聊天室：输入昵称即可进入，实时显示最近消息与在线人数，同一昵称短时间不能重复发送相同内容，内存中的数据量可控，更早的消息可以翻页查询，缓存或服务重启后历史不丢。

## 1. 架构类型

- **分层单体（Layered Monolith）**
- **旁路缓存（Cache-Aside）**
- **热冷分层存储（Hot-Cold Tiering）**

| 层 | 代码位置 | 职责 | 禁止 |
| --- | --- | --- | --- |
| 视图层 | `app/views/`、`app/templates/` | 页面渲染、Cookie 下发与读取、表单校验提示 | 不得直接连接 Redis 或 MySQL |
| 实时服务层 | `app/services/auth_service.py`、`chat_service.py` | 昵称占位、令牌签发与校验、热消息窗口读写、刷屏判定、在线集合与心跳 | 不落库、不做历史分页 |
| 持久服务层 | `app/services/persistence_service.py` | 账号落库、消息归档、登录审计、历史分页 | 不参与毫秒级限流判定 |
| 归档机制 | `app/archive_worker.py`（独立进程） | 把 Redis 新增消息批量、幂等写入 MySQL | 不修改热窗口内容 |
| Redis 热区 | `chat:*` 六类以上 key | 当前会话、最近 200 条消息、在线状态、限流标记 | 不作唯一数据源 |
| MySQL 冷区 | `account` / `message` / `audit_log` | 历史消息、账号、审计日志 | 不承担实时判定 |

## 2. 数据架构说明

- **读用旁路缓存**：先读 Redis 热窗口，未命中或为空才回源 MySQL；回填只写最近 200 条，绝不把全量历史灌回内存。
- **写用写后异步落库**：发送请求只写 Redis（热窗口 + 归档队列）即返回成功，由归档 Worker 批量落 MySQL。收益是发送接口不等待磁盘写入；代价是允许丢失的时间窗（见第 6 节）。
- **两库逻辑关联**：用昵称关联，不建外键、不做跨库 JOIN，消息表冗余存昵称。
- **幂等键贯通**：幂等键在 Redis 消息体与 MySQL 唯一索引 `uk_idem` 中是同一个值，重复归档会被丢弃。
- **原子性**：所有"判断 + 写入"都用单条命令完成（`SADD` 占位、`SET NX EX` 令牌与限流标记、`EVAL` 写窗口与取批），不存在先读后写。

详细架构图、六条数据流向、表与 key 清单、一致性策略见 [docs/architecture.md](docs/architecture.md)。

## 3. 目录结构

```
app/                     应用代码
  config.py              环境变量与端口配置
  db/                    存储客户端（mysql.py、redis_client.py）
  services/              服务层（auth / chat / persistence / status、errors、keys）
  views/                 视图层（auth.py、chat.py、api.py）
  templates/  static/    页面模板与前端静态资源
  archive_worker.py      归档 Worker 独立进程入口
sql/01_schema.sql        建库建表脚本，可直接执行
scripts/                 启停脚本、MySQL/Redis 配置、重建、对账、造数据与 12 个验收脚本
docs/architecture.md     架构与数据架构说明
run.py                   Web 入口
requirements.txt         Python 依赖
.env.example             环境变量模板
```

不入库的本地内容（见 `.gitignore`）：`.env`、`.venv`、`.runtime` 便携运行时、`mysql-data/` 数据目录、`*.rdb` / `*.aof` 持久化文件与日志。

## 4. 运行步骤

环境：Windows + PowerShell 5；项目自带便携运行时 `.runtime`（MySQL 8.0.44、Redis 5.0.14.1、Python 3.12），端口为 **MySQL 3308、Redis 6380、Web 5000**（避开本机 3306 的系统 MySQL 服务）。

```powershell
$P = "项目绝对路径\chatroom-v2"

# 1) 首次：初始化 MySQL 数据目录（仅一次）
& "$P\scripts\init_mysql.ps1" -ProjectRoot $P

# 2) 启动 MySQL 与 Redis
& "$P\scripts\start_services.ps1" -ProjectRoot $P

# 3) 建库建表
& "$P\.runtime\mysql\bin\mysql.exe" --host=127.0.0.1 --port=3308 --user=root --default-character-set=utf8mb4 -e "source $P/sql/01_schema.sql"

# 4) 创建虚拟环境并安装依赖
& "$P\.runtime\python312\python.exe" -m venv "$P\.venv"
& "$P\.venv\Scripts\python.exe" -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r "$P\requirements.txt"

# 5) 配置环境变量（.env 不入库）
Copy-Item "$P\.env.example" "$P\.env"

# 6) 启动 Web 与归档 Worker（两个终端）
$env:PYTHONPATH = $P
& "$P\.venv\Scripts\python.exe" "$P\run.py"
& "$P\.venv\Scripts\python.exe" -m app.archive_worker
```

浏览器访问 <http://127.0.0.1:5000/login>。停止服务：`& "$P\scripts\stop_services.ps1" -ProjectRoot $P`。

## 5. 验收脚本

所有脚本都需要先启动 MySQL、Redis、Web 与归档 Worker，并设置 `$env:PYTHONPATH = $P`：

```powershell
& "$P\.venv\Scripts\python.exe" "$P\scripts\test_login_race.py"      # F1
& "$P\.venv\Scripts\python.exe" "$P\scripts\test_session.py"         # F2
& "$P\.venv\Scripts\python.exe" "$P\scripts\test_hot_window.py"      # F3
& "$P\.venv\Scripts\python.exe" "$P\scripts\test_rate_limit.py"      # F4
& "$P\.venv\Scripts\python.exe" "$P\scripts\test_online.py"          # F5
& "$P\.venv\Scripts\python.exe" "$P\scripts\test_history_paging.py"  # F6
& "$P\.venv\Scripts\python.exe" "$P\scripts\test_capacity.py"        # F7
& "$P\.venv\Scripts\python.exe" "$P\scripts\test_concurrency_n1.py"  # N1
& "$P\.venv\Scripts\python.exe" "$P\scripts\test_latency_n2.py"      # N2
& "$P\.venv\Scripts\python.exe" "$P\scripts\test_archive_lag_n3.py"  # N3
& "$P\.venv\Scripts\python.exe" "$P\scripts\rebuild_redis.py"        # N4 重建
& "$P\.venv\Scripts\python.exe" "$P\scripts\consistency_check.py"    # N4 对账
& "$P\.venv\Scripts\python.exe" "$P\scripts\test_kill_window.py"     # 丢失窗口
& "$P\.venv\Scripts\python.exe" "$P\scripts\test_mysql_down.py"      # 故障分支
```

造数据：`& "$P\.venv\Scripts\python.exe" "$P\scripts\seed_messages.py" --nick seed_user --count 1000`

## 6. 验收对照表（实测）

| 编号 | 要求 | 实现 | 实测结果 |
| --- | --- | --- | --- |
| F1 | 昵称 1–32 字符，重复拒绝 | `SADD chat:nick:set` 原子占位 + 账号表唯一约束 | 并发 10 次：成功 1、拒绝 9、账号表 1 行 |
| F2 | 30 分钟无操作重新登录 | `SET chat:session:<token> <nick> EX 1800 NX`，每次活动续期 | TTL=1800 秒；删除令牌后 `/chat` 返回 302 跳登录页 |
| F3 | 首屏显示最近 20 条 | `LRANGE chat:msg:hot 0 19` | 造 30 条后首屏 20 条，含昵称/内容/时间，最新在前 |
| F4 | 单条 ≤500 字；120 秒内重复内容被拒并提示剩余秒数 | `SET chat:rl:<nick>:<sha1> 1 NX EX 120` | 重复内容返回 429、剩余秒数 120；501 字返回 400；500 字放行 |
| F5 | 在线人数与昵称列表，登出消失，10 分钟无活动离线 | `SADD` + `HSET` 心跳，Lua 定时清理 | 两个昵称同时在线；登出后消失；活跃时间超 600 秒被清理 |
| F6 | 每页 20 条可向前翻，到最早一页有提示 | MySQL 主键游标分页 | 页大小 20/20/20/10，共 70 条，严格递减、不重不漏，末页 `reached_end=true` |
| F7 | 热窗口 ≤200 条，更早只能查 MySQL | `LTRIM` 控长 + 历史分页 | 发 300 条后热窗口 200 条；历史翻 15 页共 300 条并到最早一页 |
| N1 | 10 线程 × 10 轮并发正确性 | 原子命令 + 唯一索引 | 成功 100、限流命中 10、错误 0、归档 100 条 |
| N2 | 发送 P95 ≤100ms 且不随历史量增长 | 请求只写 Redis | 累计前 P95=2.7ms；累计 1000 条后 P95=2.8ms（变化 0.0ms） |
| N3 | 落地时延 ≤3 秒 | 归档 Worker 200ms 轮询、批量落库 | 最大 194.0ms、P95=188.0ms、平均 140.4ms |
| N4 | 清空 Redis 后可恢复 | `rebuild_redis.py` + `consistency_check.py` | `FLUSHALL` 后重建，对账输出 `diff=0` |
| 故障 | 归档中断、进程被杀 | 归档队列 + 在途批次 | 杀 Worker 后队列 50 条保留，重启追平丢失 0；被杀时在途批次可补写，最终丢失 0 |
| 故障 | Redis 崩溃丢队列 | 队列与在途批次不持久化 | 丢失 50 条，时间窗上界 206ms（轮询 200ms + 单批落库 6.9ms） |
| 故障 | MySQL 不可用 | 降级放行 + 页面提示 | 登录与发送仍成功，页面横幅提示，历史查询返回 503；恢复后归档追平且账号补写 |

## 7. Trae 使用说明

本项目代码、脚本与文档由 Trae（AI 编程助手）根据实训指导书生成，并在本机实际运行验收脚本后修正。过程中通过对话提出需求、逐条核对指导书约束、运行脚本并根据输出定位问题。实际发生过的修正包括：

- 登录成功后未标记在线，导致在线列表为空，改为登录即写入在线集合与活跃时间。
- 旁路缓存回填与重建脚本的 `RPUSH` 顺序写反，导致热窗口头部不是最新消息，改为按"最新在前"写入。
- 便携 MySQL 初始化后只有 `root@localhost`，`skip-name-resolve` 使 127.0.0.1 无法匹配，去掉该参数。
- PowerShell 5 读取无 BOM 的 UTF-8 脚本会按 GBK 解析，脚本统一加 UTF-8 BOM。

提交信息由 AI 生成后按实际改动修订；`.env`、`.venv`、`.runtime`、数据目录均已在 `.gitignore` 中排除。

## 8. 数据模型速查

完整说明见 [docs/architecture.md](docs/architecture.md) 第 5、6 节。

### 8.1 MySQL 三张表

| 表 | 关键字段 | 约束与索引 | 用途 |
| --- | --- | --- | --- |
| `account` | `id`、`nickname`、`status`、`created_at`、`last_login_at` | `UNIQUE KEY uk_nickname (nickname)` | 昵称唯一性的最终裁决 |
| `message` | `id`、`idem_key`、`nickname`、`content`、`sent_at`、`archived_at` | `UNIQUE KEY uk_idem (idem_key)`、`KEY idx_sent_at (sent_at)`、`KEY idx_nick_seq (nickname, id)` | 历史消息冷区，只由归档 Worker 写入 |
| `audit_log` | `id`、`nickname`、`action`（login/logout）、`ip`、`created_at` | `KEY idx_nick_time (nickname, created_at)` | 登录与登出留痕 |

### 8.2 Redis 八类 key

统一前缀 `chat:`，全部登记在 `app/services/keys.py`，禁止在别处拼字符串。

| key | 类型 | 内容 | 过期策略 | 能否重建 |
| --- | --- | --- | --- | --- |
| `chat:nick:set` | Set | 已占用昵称 | 不过期 | 能，从 `account` 全量重建 |
| `chat:session:<token>` | String | 昵称 | `EX 1800`，每次活动续期 | 不能，需重新登录 |
| `chat:msg:hot` | List | 最近消息 JSON（含 `idem_key`） | 不过期，`LTRIM` 控长 200 | 能，从 `message` 最近 200 条重建 |
| `chat:online:set` | Set | 在线昵称 | 定时清理（10 分钟） | 不能，重新登录即可 |
| `chat:online:last` | Hash | 昵称 → 最近活跃时间戳 | 定时清理（10 分钟） | 不能，重新心跳即可 |
| `chat:rl:<nick>:<sha1(content)>` | String | `1` | `EX 120` | 不需要重建 |
| `chat:archive:queue` | List | 待归档消息 JSON | 不过期 | 不能，是丢失窗口的来源 |
| `chat:archive:pending` | Hash | `idem_key` → 消息 JSON（在途批次） | 不过期 | 不能，Worker 重启后重放 |

## 9. 常见问题排查

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| 启动 MySQL 报端口占用 | 本机 3306 已被系统 MySQL 服务占用 | 本项目固定用 3308；若仍冲突，同步修改 `scripts/my-3308.ini` 与 `.env` 的 `MYSQL_PORT` |
| Redis 连接失败 | 6380 未启动或端口不一致 | 先执行 `scripts/start_services.ps1`，确认 `.env` 中 `REDIS_PORT=6380` |
| 发送成功但翻页提示"稍后再试" | 归档 Worker 未启动，消息还在 Redis 归档队列 | 另开终端执行 `python -m app.archive_worker` |
| 历史查询返回 503 | MySQL 不可用 | 恢复 MySQL 后 Worker 自动追平，页面横幅消失 |
| 登录后被跳回登录页 | 会话过期（30 分钟）或 Redis 被清空 | 重新登录；若昵称集合与热窗口也丢失，先跑 `rebuild_redis.py` 再跑 `consistency_check.py` |
| 页面提示"昵称已被占用" | 昵称集合中已存在该昵称 | 换昵称；若确认无人使用，用 `consistency_check.py` 核对账号表与昵称集合 |
| PowerShell 5 执行脚本中文乱码或报错 | 无 BOM 的 UTF-8 脚本被按 GBK 解析 | 脚本统一保存为 UTF-8 BOM（项目内脚本已处理） |
| `git push` 报 `Failed to connect to github.com:443` | 本机 git 不走系统代理 | 推送时加 `-c http.proxy=http://127.0.0.1:10808` |
| 缺少 `.env` | 未从模板复制 | `Copy-Item .env.example .env`，并把 `SECRET_KEY` 换成随机值 |
