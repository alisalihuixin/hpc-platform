# 项目①技术实现 · HPC 作业调度与计费管理平台

> 这份文档聚焦项目①的技术实现：架构分层、数据模型关键字段、API 清单、调度与计费链路的具体代码位置、设计决策与权衡、部署与测试策略。业务需求见 [需求文档](项目①需求文档_HPC作业调度与计费管理平台.md)；逐日进度见 [开发计划](项目①开发计划_HPC作业调度与计费管理平台.md)；实测数字见 [metrics](metrics.md)。

---

## 1. 定位与边界

**做什么**：用户向 HPC 集群提交作业（GPU/CPU/内存/墙钟），系统在其所属资源组的配额内原子预扣，模拟调度器按策略（FIFO/优先级）在空闲节点上占位，作业运行到期或故障后释放槽位并自动计费；结束产出可对账的计量流水，admin 侧有管理端（节点、配额、用户、资源组）、报表（月结、看板）、审计页。

**不做什么**：
- 未接真实调度器（Slurm/PBS/K8s），用模拟调度器进程
- 不做真实集群监控（节点 GPU/CPU 占用是写入时快照，非 Prometheus 实时采集）
- 不做多租户（共享一套库，按 group 与 RBAC 隔离）
- 无排队优先抢占 running 的高级调度（只 queued→running 单向）

---

## 2. 技术栈

| 层 | 选型 | 版本 / 说明 |
|---|---|---|
| 后端框架 | FastAPI | SQLAlchemy 2.0 async |
| 数据库 | PostgreSQL（生产） / SQLite（测试） | 同一套 SQLAlchemy 模型，迁移双向可用 |
| 缓存 / 消息 | Redis + ARQ | Pub/Sub 用于 SSE 扇出，ZSET 用于限流与黑名单 |
| 认证 | JWT + bcrypt | Access Token（2h）+ Refresh（7d），登出写 Redis 黑名单 |
| 前端 | Next.js 14 App Router + TS | Tailwind CSS + 自研 UI 模块（3 个组件） |
| 实时推送 | SSE + Redis Pub/Sub | 非 WebSocket；用 `fetch` + ReadableStream 自解帧 |
| 迁移 | Alembic | `alembic/versions/0001–0012` |
| 质量门禁 | pytest + ruff + vitest + Playwright | 覆盖率 ≥ 88%（实测 93.84%） |
| 部署 | Docker compose + Caddy | TLS 终止 + 反代 + 静态 |

---

## 3. 架构总览

```
┌─────────────────────────────────────────────────────────────────────┐
│                        apps/api (FastAPI)                            │
│                                                                       │
│  routers/  auth.py  groups.py  nodes.py  quotas.py                   │
│            jobs.py  usage.py  reports.py  users.py                   │
│            audit_logs.py  health.py                                  │
│                                                                       │
│  services/ job_service.py    quota_service.py   billing_service.py    │
│            scheduler_service.py （四段循环）                          │
│            scheduling_policy.py（FIFO / Priority）                    │
│            auth_service.py   user_service.py   report_service.py      │
│            audit_service.py  telemetry_service.py                    │
│                                                                       │
│  core/     config.py         security.py       rate_limit.py         │
│            events.py（Redis Pub/Sub 封装）                            │
│                                                                       │
│  deps/     db.py（AsyncSession）  current_user.py（RBAC）             │
│                                                                       │
│  models/   job.py  quota.py  node.py  group.py  user.py             │
│            usage_event.py  audit_log.py  telemetry.py                │
│                                                                       │
└──────────┬───────────────────┬──────────────────┬───────────────────┘
           │                   │                  │
    PostgreSQL             Redis              ARQ worker
    12 张表               Pub/Sub           scheduler_service
                         限流/黑名单         renew → recover → start → finish
```

| 组件 | 文件 | 说明 |
|---|---|---|
| 提交 / 预扣 | `services/job_service.py::submit_job` | 参数校验 → 条件 UPDATE 配额 → INSERT jobs |
| 调度循环 | `services/scheduler_service.py` | 四段：renew / recover / start / finish |
| 调度策略 | `services/scheduling_policy.py` | `SCHEDULER_POLICY=fifo\|priority`，可插拔 |
| 计费 | `services/billing_service.py` | `ceil(秒/60)` 向上取整，`gpu_hours` 与详情 `gpu_minutes` 同源 |
| 配额防超卖 | `services/quota_service.py::try_reserve` | 条件 `UPDATE SET gpu_used = gpu_used + n WHERE gpu_used + n <= gpu_limit` |
| 实时推送 | `core/events.py` + `services/diagnosis_stream.py`（诊断） | Redis Pub/Sub `jobs:events` 频道 |

---

## 4. 数据模型（核心域）

### 4.1 作业与配额

**jobs**（作业主表）

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | int | PK | |
| user_id | int | FK → users | |
| group_id | int | FK → groups | 决定所属配额 |
| status | enum | queued/running/completed/failed/canceled | 状态机严格单向 |
| gpus / cpus / mem_gb | int | CHECK ≥ 1 | 请求资源 |
| walltime_min | int | CHECK ≥ 1 | 墙钟上限 |
| node_id | int nullable | FK → nodes | 仅 running 有值 |
| lease_expires_at | datetime | | 续租标记，过期 = 崩溃 |
| queued_at / started_at / finished_at | datetime | | 三段时间 |
| log | text | | 运行日志片段 |

约束：`CHECK (status='running') IS (node_id IS NOT NULL)`（PG 有效；SQLite 降级为应用层校验）

**quotas**（资源组配额）

| 字段 | 类型 | 约束 |
|---|---|---|
| group_id | int | PK + FK |
| gpu_limit / gpu_used | int | CHECK 0 ≤ used ≤ limit |
| cpu_limit / cpu_used | int | 同上 |
| mem_limit_gb / mem_used_gb | int | 同上 |

防超卖核心：一条 `UPDATE SET gpu_used = gpu_used + :n WHERE group_id = :g AND gpu_used + :n <= gpu_limit`，`rowcount = 0` 即 `409 QuotaExceeded`。

**usage_events**（计费流水，只增不改）

| 字段 | 类型 | 说明 |
|---|---|---|
| job_id | FK → jobs | |
| kind | enum | queued / running / completed / canceled / failed / reversed |
| gpus / duration_min | int | |
| gpu_hours | numeric | `gpus × duration_min / 60` |
| reversed | bool | 冲正行标记 |
| idempotency_key | text | 幂等插入，防止调度器重启重复入账 |

**nodes**（物理节点）

| 字段 | 类型 | 说明 |
|---|---|---|
| gpus / gpus_used | int | CHECK ≤ |
| cpus / cpus_used | int | |
| mem_gb / mem_used_gb | int | |
| status | enum | online / offline / drained |

### 4.2 迁移时间线

| 迁移 | 内容 |
|---|---|
| `0001_init` | users / roles / user_roles / groups / user_groups |
| `0002_resources` | nodes / quotas |
| `0003_jobs` | jobs 主表 |
| `0004_usage` | usage_events |
| `0005_sse_heartbeat` | SSE 心跳相关 |
| `0006_billing_rate` | 计费规则（按 group × 资源 × 时段） |
| `0007_login_window` | 登录限流窗口调整 |
| `0008_audit_log` | audit_log（PG 触发器 / SQLite no-op） |
| `0009_diagnosis` | 项目② 7 张表 |
| `0010_telemetry` | telemetry_events |
| `0011_assistant` | 项目③ 5 张表 |
| `0012_assistant_latency` | 助手 TTFT 统计 |

---

## 5. API 清单（项目①）

所有路由挂 `/api/v1/*`，Bearer token 鉴权，admin 端点额外 `deps.RequireAdmin`。

| 资源 | 方法 | 路径 | auth | 说明 |
|---|---|---|---|---|
| 健康 | GET | `/health` | 无 | liveness |
| 健康 | GET | `/health/ready` | 无 | readiness（PG + Redis） |
| 登录 | POST | `/auth/login` | 无 | 限流 5/5min |
| 刷新 | POST | `/auth/refresh` | refresh token | |
| 登出 | POST | `/auth/logout` | access token | 黑名单 TTL=剩余有效期 |
| 当前用户 | GET | `/auth/me` | user | |
| 作业 | POST | `/jobs` | user | 原子预扣 + 入队 |
| 作业 | GET | `/jobs` | user/admin | admin 全量，user 仅自己 |
| 作业 | GET | `/jobs/stream` | user/admin | SSE |
| 作业 | GET | `/jobs/{id}` | 本人/admin | |
| 作业 | POST | `/jobs/{id}/cancel` | 本人/admin | 返还配额 + 取消 running |
| 节点 | GET | `/nodes` | user | 读-only 资源视图 |
| 节点 | POST | `/nodes` | admin | |
| 节点 | PATCH | `/nodes/{id}` | admin | |
| 节点 | DELETE | `/nodes/{id}` | admin | soft delete（置 is_active=False） |
| 配额 | GET | `/quotas` | admin | 所有 |
| 配额 | GET | `/quotas/me` | user | 我的资源组 |
| 配额 | PATCH | `/quotas/{id}` | admin | |
| 用量 | GET | `/usage/me` | user | 个人明细 |
| 用量 | GET | `/usage/groups` | admin | 组排行 |
| 报表 | GET | `/reports/dashboard` | admin | 6 月看板 |
| 报表 | GET | `/reports/monthly` | admin | 月结物化视图 |
| 用户 | GET / POST | `/users` | admin | |
| 用户 | GET / PATCH | `/users/{id}` | admin | |
| 资源组 | GET / POST | `/groups` | admin | |
| 资源组 | GET / PATCH / DELETE | `/groups/{id}` | admin | 停用不破历史、不误停占卡组 |
| 资源组 | PUT | `/groups/{id}/members` | admin | 成员覆盖幂等 |
| 审计 | GET | `/audit-logs` | admin | 列表 |

---

## 6. 关键实现

### 6.1 原子预扣（防超卖）

`job_service.submit_job` 的核心：

```python
async def _try_reserve_quota(db, group_id, gpus, cpus, mem):
    result = await db.execute(
        select(Quota).where(Quota.group_id == group_id,
                            Quota.gpu_used + gpus <= Quota.gpu_limit)
    )
    row = result.scalar_one_or_none()
    if not row:
        raise HTTPException(409, "Quota exceeded")
    row.gpu_used += gpus
    row.cpu_used += cpus
    row.mem_used_gb += mem
    return row
```

更硬的一行写法（并发更可靠）：

```python
UPDATE quotas SET gpu_used = gpu_used + :n
 WHERE group_id = :g AND gpu_used + :n <= gpu_limit
```

**测试用例**：20 协程真并发，恰好 10 次成功，`gpu_used = gpu_limit = 100`，其余 10 次 `rowcount = 0` 即 409。

### 6.2 四段调度循环

`scheduler_service` 的 `tick()` 方法是 ARQ 周期性任务：

```
renew   → UPDATE jobs SET lease_expires_at = now() + 60s
          WHERE status = 'running' AND lease_expires_at > now()
recover → UPDATE jobs SET status = 'failed'
          WHERE status = 'running' AND lease_expires_at <= now()
          + 释放节点槽位 + 计费（冲正）
start   → 按 SCHEDULER_POLICY 排序 queued
          条件 UPDATE nodes SET gpus_used = gpus_used + :n
           WHERE gpus_used + :n <= gpus
          INSERT job_events('start') → SSE
finish  → walltime 到期 OR 故障
          释放槽位 + INSERT usage_events + publish
```

每段独立事务，失败不拖垮其他段。

### 6.3 SSE + Redis Pub/Sub

后端：`core/events.publish_job_event(job_id, user_id, status)` → Redis 频道 `jobs:events`（payload JSON）。
订阅路由：`GET /jobs/stream`（StreamingResponse）→ `PubSub.subscribe` → 发 SSE 帧。admin 过滤全量，user 按 `user_id` 字段过滤。15s 心跳帧防代理断连。

前端：`lib/api/sse.ts` 用 `fetch` + `ReadableStream.getReader()` 自解帧（不是 EventSource，因为 EventSource 不能加 Authorization 头）。300ms 去抖刷新列表，避免每次状态变化都 rerender。

### 6.4 计费口径统一

`billing_service.compute_gpu_hours(gpus, duration_min)`：

```python
def compute(duration_min: int, gpus: int) -> Decimal:
    return Decimal(gpus) * Decimal(duration_min) / Decimal(60)
```

详情页的 `gpu_minutes`（整数）和流水的 `duration_min` 必须同源——都来自 `usage_events` 表，不现场重算。

---

## 7. 部署

### 7.1 本地开发

```bash
# 方案 A：完整 Docker 栈
make up        # caddy + api + worker + web + postgres + redis

# 方案 B：无外部依赖（推荐）
cd apps/api
uv run scripts/dev_stack.py  # SQLite + fakeredis + 进程内调度
cd ../.. && cd apps/web && npm run dev   # Next.js 指向 dev API
```

环境变量：

| 变量 | 默认 | 说明 |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./hpc.db` | 开发用 SQLite |
| `REDIS_URL` | `redis://localhost:6379/0` | Pub/Sub + 限流 + 黑名单 |
| `JWT_SECRET` | dev 硬编码 | 生产必须覆盖 |
| `SCHEDULER_POLICY` | `fifo` | 切换调度策略 |

### 7.2 生产（Docker compose）

`docker-compose.yml` 服务清单：

```
postgres      # 持久化数据
redis         # Pub/Sub + 限流
api           # FastAPI（端口 8000）
worker        # ARQ（周期性调度循环）
web           # Next.js 14（端口 3000）
assistant-web # Nginx + SPA（端口 5173，生产设 VITE_API_BASE_URL）
caddy         # 统一入口（TLS + 反代）
```

### 7.3 迁移

```bash
cd apps/api
alembic upgrade head       # 全部上
alembic downgrade base     # 全部下
alembic downgrade 0010     # 回滚到某个版本（PG 物化视图需 REFRESH CONCURRENTLY，SQLite降级为 no-op）
```

双向可用（**实测 `base → head → base → head` 通过**）。

---

## 8. 测试策略

| 层级 | 手段 | 范围 | 当前数字 |
|---|---|---|---|
| 后端单测 | pytest + SQLite + fakeredis | services 事务、并发防超卖、计费、状态机、SSE 订阅 | **305 passed**，覆盖率 **93.84%** |
| 并发防超卖 | `test_quota.py::test_concurrent_reservations_never_oversell` | 20 协程 `asyncio.gather` 真并发 | 恰好 10 次成功 |
| 调度 | `test_scheduler.py` | 100 作业全终态、无泄漏、节点归零 | 通过 |
| SSE 端到端 | `scripts/dev_stack.py` | 提交 → 订阅端收到事件 | 122.4ms |
| 双标签 SSE | Playwright | 两浏览器上下文，A 提交 B 不刷新自动出现 | 13ms（从响应返回算） |
| 前端 vitest | 纯函数 + 无 mock 测试 | SSE 解帧（含半包/CRLF）、表单校验、色阶/布局、BFF 合并、序号守卫竞态 | 37 条 |
| 前端 E2E | Playwright | SSE 双标签、axe 可访问性、热力图像素 | 3 条 |
| 覆盖率门槛 | `make cov` | `--cov-fail-under=88` | 93.84%（过） |
| 全链路回归 | `test_regression.py` | 提交 → 调度 → 结束 → 计费一致；详情 gpu_minutes 与流水 duration_min 同源 | 通过 |

---

## 9. 已知边界与扩展点

| 方向 | 现状 | 扩展点 |
|---|---|---|
| 真实调度器 | 模拟调度器 | `services/scheduler_service.py` 替换为 `sbatch`/`sacct` 适配，上层不变 |
| 抢占优先级 | 无 | 在 `scheduling_policy.py` 的 `sort_key` 里加 preemption 字段，新策略不影响旧 |
| PG 物化视图 | SQLite 降级为 no-op | `0008` 迁移里 PG 才 `REFRESH CONCURRENTLY`；生产起 PG 后补压测 |
| 多租户 | 单库共享 | `group_id` 是天然隔离键；如需严格物理隔离，可按 group_id 分 schema |
| 计费规则 | 固定单价 | `0006_billing_rate` 按 group × 资源 × 时段定价，实现已完成 |
