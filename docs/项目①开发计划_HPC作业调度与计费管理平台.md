# 项目① HPC 作业调度与计费管理平台 · 开发计划（逐日任务分解）

> 版本：v1.0 ｜ 2026-10-13
> 依据：`docs/项目①需求文档_HPC作业调度与计费管理平台.md`（PRD v1.0）
> 排期口径：单人力，1 天 = 1 个工作日（5 天/周），共 8 周 / **D1–D40**
> 里程碑映射沿用 PRD 第 8 节：M1(W1–W2) / M2(W3–W5) / M3(W6–W7) / M4(W8)

---

## 0. 总览

| 里程碑 | 周次 | 天次 | 覆盖模块 | 验收（DoD 汇总） |
|---|---|---|---|---|
| M1 骨架 + 认证 | W1–W2 | D1–D10 | F1 全部、F8.3、工程骨架 | 两角色登录、越权 403、限流生效、登出失效 |
| M2 资源/配额/作业/计量 | W3–W5 | D11–D25 | F2、F3、F4(除 SSE)、F5 | 全链路跑通 + 20 并发不超扣测试绿 |
| M3 SSE + 管理页 | W6–W7 | D26–D35 | F4.7、F2.3 前端、管理页(F2.2/F3.4/F8.1/F8.2) | 双浏览器秒级刷新、管理页可用 |
| M4 报表 + 审计 + 上线 | W8 | D36–D40 | F6、F7 + README + 上线 | 报表可见、审计全覆盖、metrics.md 数据齐 |

> **M1 状态**：骨架与认证已交付（对齐现有提交「M1 骨架与认证」）。下表 M1 保留为**复核清单**，用于核对实现与 PRD 的差距（例：PRD F1.4 要求滑窗 5 次/**5 分钟**，现实现为 5 次/**60 秒**，需按 PRD 对齐）。

---

## 1. M1：骨架 + 认证（D1–D10）

| Day | 任务 | 产出物 | 完成标志 |
|---|---|---|---|
| D1 | 仓库骨架：monorepo、`docker-compose.yml`、`Makefile`、`deploy/Caddyfile`、CI 工作流 | 可 `make up` 起 api/pg/redis/web/caddy | compose config 校验通过 |
| D2 | FastAPI 应用工厂 + `core/config`(pydantic-settings) + `db`(异步引擎/Base/get_db) | 应用启动、DB 连接池就绪 | `/healthz` 返回 200 |
| D3 | 模型 `users`/`roles` + Alembic 初始迁移 + `make seed` 种子账号 | 迁移 upgrade/downgrade 双向可用 | 种子 admin/user 落库 |
| D4 | 安全模块：bcrypt 加盐、JWT 签发/验签（access 30m + refresh 7d） | `core/security.py` | 单测：签发→验签→过期失败 |
| D5 | Redis 客户端 + 登录限流（ZSET 滑动窗口） | `core/rate_limit.py` | 连点第 6 次返回 429 + retry_after |
| D6 | JWT 黑名单 + 登出/刷新轮换 | `core/blacklist.py`、refresh 轮换 | 登出后旧 token 401；旧 refresh 重放失效 |
| D7 | auth 路由（login/refresh/logout/me）+ RBAC 依赖注入 `require_role` | `routers/auth.py`、`deps` | user 访问管理接口 403（非 401） |
| D8 | F8.3 健康检查（API+DB+Redis 探活）+ 统一错误/响应格式 | `/healthz`（Redis 断开→503） | 断 Redis 探活 503 |
| D9 | pytest：登录/限流/黑名单/RBAC（SQLite + fakeredis） | `tests/` 全绿 | 24 passed，无需外部依赖 |
| D10 | 前端登录页 + layout 壳 + openapi-typescript 生成 client | `/login` 可登录跳转 `/dashboard` | 浏览器实测登录 200、`me` 200 |

**M1 收口**：对照 PRD F1.4 限流窗口（5min）修正；确认 F1.5 越权 403 用例入库。

---

## 2. M2：资源 / 配额 / 作业 / 计量（D11–D25）

| Day | 任务 | 产出物 | 完成标志 |
|---|---|---|---|
| D11 | F2.1 节点模型（`nodes`：hostname/CPU/GPU/内存/状态/tags JSONB）+ 迁移；F2.2 节点 CRUD（admin） | 节点表 + `/api/v1/nodes` 增删改查 | 表结构符合 ERD |
| D12 | F2.2 上下线（online/offline/draining）；F2.3 资源视图（用户只读 + 实时空闲卡数） | 下线/上线接口 + 只读列表接口 | 下线后新作业不分配到该节点 |
| D13 | F3.1 配额模型（`quotas`）+ `groups` 模型与迁移；F8.2 组模型基础 | 组 × 资源维度配额表 | 一组一条配额记录 |
| D14 | **F3.2 配额扣减（防超卖核心）**：`UPDATE quotas SET used=used+? WHERE id=? AND limit-used>=? RETURNING` | `services/quota.py` + 提交时同事务预扣 | rowcount=0 即拒绝（409） |
| D15 | **F3.2 并发测试**：`asyncio.gather` 20 并发提交，断言总预扣 ≤ 限额 | `tests/test_quota_concurrency.py` | 20 并发无一超扣，入 CI 常驻 |
| D16 | F3.3 配额返还（终态按未消耗返还）；F3.4 配额管理（admin 调整）；F3.5 配额查询（本组余量） | 返还逻辑 + `/quotas/me`、`/quotas/{group_id}` | 取消运行中作业：已消耗照扣、剩余返还 |
| D17 | F4.1 作业模型（`jobs` 状态机、params JSONB、排队序号）+ 索引 + 迁移 | 状态机 CHECK + `(status,queued_at)`/`(user_id,created_at)` 索引 | 状态流转受 CHECK 约束 |
| D18 | F4.2 作业提交：Pydantic 校验(`Field(le=...)`) → 配额预扣 → 入队（同事务） | `POST /api/v1/jobs` | 超上限 422（字段级）；配额不足 409 |
| D19 | F4.4 取消作业（`UPDATE ... WHERE status IN ('Queued','Running') RETURNING`）；F4.5 列表（分页/筛选/权限） | `/jobs/{id}/cancel`、`GET /jobs` | 终态取消 409；user 仅见自己 |
| D20 | F4.6 作业详情（状态/资源/起止/消耗卡时/日志 mock） | `GET /jobs/{id}` | 详情字段齐全，仅本人/admin |
| D21 | F4.3 模拟调度器：worker 扫描 Queued → 按空闲+配额+FIFO 分配 → Running（记 start_time） | ARQ/APScheduler worker | 提交后秒级进 Running |
| D22 | F4.3 结束流转（walltime/故障率 → Failed/Completed）+ 写 `usage_events` | 调度器计费落库 | 结束自动产生流水 |
| D23 | F5.1 流水模型（`usage_events` 只增不改、reversal 冲正）；F5.2 计费规则（卡时=GPU×分钟向上取整，费率快照） | 流水表 + 计费函数 | 手算 3 case 与系统一致 |
| D24 | F5.3 个人用量（按时间段查明细）；F5.4 组用量排行 | `/usage/me`、`/usage/groups/{id}` | 明细合计 = 汇总值 |
| D25 | M2 前端：作业列表/提交/详情、节点列表、用量页；前后端联调回归 | `/jobs`、`/jobs/new`、`/jobs/[id]`、`/nodes`、`/usage` | 全链路跑通 + 20 并发测试绿 |

**M2 收口**：F3.2 并发用例 + F4 状态机乐观锁用例进 CI；禁止读-改-写。

---

## 3. M3：SSE 实时 + 管理页（D26–D35）

| Day | 任务 | 产出物 | 完成标志 |
|---|---|---|---|
| D26 | F4.7 后端：作业状态变更经 Redis Pub/Sub 扇出 + `GET /jobs/stream`(SSE) | SSE 端点 + 发布点 | 单浏览器可收到推送 |
| D27 | F4.7 前端：SSE 接入 + 收到事件即 `invalidateQueries` | 作业列表实时刷新 | 无手动刷新即更新 |
| D28 | F4.7 双浏览器验收；F2.3 节点列表页（只读表格 + GPU 占用条） | `/nodes` 页面 | 两浏览器 ≤2s 同步 |
| D29 | 管理-节点页 `/admin/nodes`（F2.2：CRUD + 上下线） | 管理节点页 | 下线后不再接收新作业 |
| D30 | 管理-配额页 `/admin/quotas`（F3.4：组配额编辑） | 管理配额页 | 调低配额不杀在跑作业 |
| D31 | F8.1 用户管理：admin 建用户/分配角色/重置密码 + `/admin/users` 页 | 用户管理接口 + 页面 | 新用户可登录且角色生效 |
| D32 | F8.2 用户组管理：组增删改/成员维护 + `/admin/groups` 页 | 组管理接口 + 页面 | 绑配额后组不可硬删 |
| D33 | 前端统一：shadcn/ui + TanStack Query 规范、Data Table/状态徽标/表单校验同规则 | 组件与样式统一 | 视觉/交互一致性通过 |
| D34 | M2+M3 联调回归：越权、边界、状态机、配额边界用例 | 回归清单 | 关键用例全绿 |
| D35 | M3 验收 + 缓冲 | 验收记录 | 双浏览器秒级刷新达成 |

---

## 4. M4：报表 + 审计 + 上线（D36–D40）

| Day | 任务 | 产出物 | 完成标志 |
|---|---|---|---|
| D36 | F6.1 月结物化视图 `mv_monthly_billing`（月×用户×组×卡时）+ 定时 `REFRESH CONCURRENTLY` | 物化视图 + 定时任务 | 流水插入 ≤1h 报表可见，刷新不锁表 |
| D37 | F6.2 报表接口 `/reports/monthly`、`/reports/dashboard` | 报表聚合接口 | 数据与流水对账一致 |
| D38 | F7.1 审计触发器（users/quotas/nodes/jobs 的 UPDATE/DELETE→`audit_log`）；F7.2 操作人注入中间件 `SET LOCAL app.user`；F7.3 审计查询接口 | 触发器 + 中间件 + `/audit-logs` | 改字段即留痕，操作人=登录人 |
| D39 | F6.2 前端看板（ECharts：卡时趋势/队列占用/热力图/TOP）；F7.3 前端审计页 `/admin/audit` | `/admin/reports`、`/admin/audit` 页 | 看板加载 <2s；审计筛选可用 |
| D40 | F6.3 慢查询优化（复合索引/改写）+ 种子 1 万作业 + 压测 p95<200ms；README、metrics.md、demo 视频、上线 | 优化前后对比 + demo + 线上地址 | metrics.md 有前后数字；线上可访问 |

**M4 收口**：非功能需求核对——并发正确性(CI)、性能(p95<200ms)、安全、审计 100% 覆盖、可观测、一键部署。

---

## 5. 关键路径与依赖

```
D11 节点模型 ─┐
D13 组/配额模型 ─┴─> D14 配额扣减(防超卖) ─> D18 作业提交 ─> D21/22 调度器+计费
                                                    │
D23 流水模型 ───────────────────────────────────────┘
                                                    │
D26 SSE ─> D27 前端实时          D36 物化视图 ─> D37 报表接口 ─> D39 看板
D38 审计触发器/中间件 ─> D39 审计页 ─┐
D17 作业模型 ───────────────────────┴─> D19/D20 列表/详情 ─> D25 前端联调
```

- **不可砍（业务立身）**：F3.2 防超卖、F5 计费流水、F7.1 审计。
- **可延期先砍**：F4.6 日志、F6.2 热力图、分片上传。

---

## 6. 每日 DoD（完成定义）

每条任务收口须满足：

1. 代码合入 + 迁移（若有）upgrade/downgrade 双向可用；
2. 对应验收标准（PRD 表格）逐条自测通过；
3. 新增逻辑有 pytest 覆盖（并发/状态机类必测）；
4. `ruff check/format`、`next build` 全绿；
5. 涉及指标的场景，实测数字写入 `metrics.md`，未测保持占位、不得编造。

---

## 7. 风险与缓冲

| 风险 | 影响 | 应对 |
|---|---|---|
| 配额并发正确性 | 超卖 → 业务不可信 | D15 用例先行、CI 常驻；必要时 PG 行锁兜底 |
| 调度器多实例抢占 | 重复调度 | 单实例先行；多实例用 PG advisory lock（D22 备注） |
| 物化视图刷新锁表 | 报表阻塞业务 | 强约束用 `REFRESH CONCURRENTLY` |
| M4 单周偏紧 | 报表/审计/上线挤在 5 天 | D35 缓冲压到 M3 联调；F6.2 热力图列为可砍项 |

---

## 8. 进度记录（实际执行）

> 逐日回填：完成日 / 实际产出 / 证据 / 与计划的差异。未实测的数字不写。

### D11–D12 · F2 节点域 —— 已完成

- **产出**：`app/models/node.py`、`app/schemas/node.py`、`app/services/node_service.py`、`app/routers/nodes.py`、`alembic/versions/0002_nodes.py`、`tests/test_nodes.py`
- **接口**：`GET /nodes`、`GET /nodes/{id}`（登录可读，F2.3 只读资源视图，含 `gpu_free`）；`POST/PATCH/DELETE /nodes`（admin）
- **证据**：pytest **34 passed**；ruff check/format 全过；`upgrade → downgrade base → upgrade` 在 SQLite 双向通过，`nodes` 表含 2 条 CHECK（status 枚举、`gpu_used<=gpu_total`）+ 2 个索引
- **差异**：PRD 写 `PUT /nodes`，实现沿用项目既有约定 `PATCH`（与 `users.py` 一致）

### D13–D15 · F3.1 / F3.2 配额模型 + 防超卖核心 —— 已完成

- **产出**：`app/models/group.py`、`app/models/quota.py`、`app/db/types.py`（共享 `JSONDict`）、`app/db/base.py`（`user_groups`）、`alembic/versions/0003_groups_quotas.py`、`app/services/quota_service.py`、`tests/test_quota.py`；`app/initial_data.py` 种子新增 `default` 组 + 配额（gpu_limit=1000）
- **证据**：pytest **43 passed**；**20 并发预扣恰好 10 次成功、`gpu_used=100` 且 `<= gpu_limit`，无超卖**；ruff 全过；迁移 `0002 → head → base → head` 通过
- **差异 1**：D14（扣减）与 D15（并发测试）合并一次交付
- **差异 2**：并发用例改用**文件库多连接**（conftest 的 in-memory SQLite 用 `StaticPool` 单连接，会串行化，测不出竞态）
- **实现要点**：条件原子更新 `UPDATE quotas SET gpu_used = gpu_used + :n WHERE group_id = :g AND gpu_used + :n <= gpu_limit` + `rowcount` 判定；未采用 `SELECT ... FOR UPDATE` 或 `RETURNING`（前者需额外事务管理，后者跨库兼容性略差），DB 层 CHECK 约束兜底；`reserve` / `release` **不 commit**，由调用方保证「预扣 + 入队」同事务

### D16 · F3.3 / F3.4 / F3.5 配额返还 + 管理 + 查询 —— 已完成

- **产出**：`app/schemas/quota.py`、`app/routers/quotas.py`、`quota_service.list_user_quotas` / `update_quota`、`tests/test_quota_endpoints.py`
- **接口**：`GET /quotas/me`（登录，我所属各 active 组余量）；`GET /quotas/{group_id}`、`PATCH /quotas/{group_id}`（admin）
- **证据**：pytest **52 passed**；ruff 全过；OpenAPI 已生成 3 条新路径
- **差异**：PRD 写 `PUT`，实现用 `PATCH`；新增规则 `gpu_limit` 不得低于已用 `gpu_used`（否则 409），保证 CHECK 不被应用层击穿

### 计划偏差清单（待统一口径）

| 项 | PRD | 当前实现 | 处置建议 |
|---|---|---|---|
| 节点/配额更新方法 | `PUT /nodes`、`PUT /quotas/{id}` | `PATCH`（与 `users` 一致） | 先保持内部一致，或统一改 `PUT` |
| 健康检查路径 | `/healthz`（F8.3） | `/health`、`/health/ready` | 归入 M1 收口时对齐 |
| 登录限流窗口 | 5 次 / **5 分钟**（F1.4） | 5 次 / **60 秒** | 归入 M1 收口时按 PRD 调整 |
| 组用量排行权限 | admin / **组管**（F5.4） | 仅 admin | 「组管」角色尚未建模，先用 admin 代行 |

### D17 · F4.1 作业模型 + 状态机 + 索引 + 迁移 —— 已完成

- **产出**：`app/models/job.py`（`Job` + `JobStatus` + `ALLOWED_TRANSITIONS` + `TERMINAL_STATUSES`）、`alembic/versions/0004_jobs.py`、`tests/test_job_model.py`
- **表结构**：`user_id`/`group_id`（**不设 ON DELETE CASCADE**，作业是对账/审计证据必须留存）、`node_id`（`ON DELETE SET NULL`，删节点不影响账单真相）、`num_nodes`/`num_gpus`/`walltime_min`/`params` JSONB/`status`/`queued_at`/`started_at`/`ended_at`
- **约束与索引**：CHECK `status IN (5 态)`、`num_nodes>0 AND num_gpus>=0`、`walltime_min>0`；索引 `(status, queued_at)`（喂调度器扫描）、`(user_id, created_at)`（喂用户作业历史）
- **证据**：pytest **58 passed**；ruff 全过；迁移 `head → 0003 → head → base → head` 双向通过；`jobs` 含 3 条 CHECK + 4 个索引
- **设计取舍**：「排队序号」不建列，按 `ORDER BY (queued_at, id)` 计算，避免额外的原子自增计数器；状态机用 `UPDATE ... WHERE status IN (...)` 乐观检查（D19 落地），禁止读-改-写

### D18 · F4.2 作业提交（校验 → 配额预扣 → 入队同事务）—— 已完成

- **产出**：`app/schemas/job.py`（`JobCreate`/`JobRead`/`JobList`）、`app/services/job_service.py`、`app/routers/jobs.py`、`tests/test_job_submit.py`；`app/core/errors.py` 新增 `UnprocessableEntityError`（422，携带字段级 `errors`，与 FastAPI 校验体同形）
- **接口**：`POST /jobs`（登录，返回 201）
- **执行顺序**：① 校验组存在且 active + 调用者是成员（`user_groups`，非成员 403、组不存在 404）→ ② 拉组配额，校验 `num_nodes ≤ max_nodes_per_job`、`num_gpus ≤ max_gpus_per_job`（越限 **422 字段级**）→ ③ `quota_service.reserve_or_raise`（原子条件更新，越限 **409**）→ ④ 建 `queued` 作业；**③④ 同一事务**（`reserve` 不 commit，`db.commit()` 一次性提交预扣 + 入队）
- **证据**：pytest **67 passed**（新增 9 例）；ruff check/format 全过；无新迁移（复用 `0004_jobs`）
- **用例**：匿名 401；成功 201 + `status=queued` + 配额 `gpu_used` 递增；`num_gpus=0`（CPU-only）不动配额；超组上限 422（断言 `loc=["body","num_gpus"]`/`["body","num_nodes"]`）；`walltime_min` 超静态上限 422；配额不足 409 且 **`gpu_used` 回滚、jobs 表 0 行**（原子性）；非成员 403；未知组 404
- **设计取舍**：静态上限（`Field(le=…)`，如 `num_gpus ≤ 4096`、`walltime_min ≤ 一周`）与组级上限（依赖配额、动态）分两层校验——前者在 schema，后者在 service 抛 422 同形错误体，保证「超上限字段返回 422 及明确字段错误」这条验收同时覆盖两种来源

### D19 · F4.4 取消作业 + F4.5 作业列表 —— 已完成

- **产出**：`job_service.list_jobs` / `get_job` / `cancel_job`、`app/models/job.py` 新增 `CANCELABLE_STATUSES`、`app/routers/jobs.py` 新增 `GET /jobs` 与 `POST /jobs/{id}/cancel`、`tests/test_job_cancel_list.py`
- **取消（F4.4）**：`UPDATE jobs SET status='canceled', ended_at=now() WHERE id=? AND status IN ('queued','running')` 单语句完成「状态检查 + 写入」，`rowcount != 1` → **409**（已终态/并发取消的败者都不会重复返还）；权限为**本人或 admin**（他人 403、不存在 404）；取消成功后按 `num_gpus` **返还配额预扣**（实际消耗的卡时由 D22 的 `usage_events` 计费，不走配额池）
- **列表（F4.5）**：分页 `skip/limit`（limit ≤ 200）+ `status` / `since` / `until`（按 `queued_at`）筛选；**非 admin 强制 `user_id = 当前用户`**，admin 看全部；排序 `(queued_at DESC, id DESC)`；返回 `{items, total}`
- **证据**：pytest **81 passed**（新增 14 例）；ruff check/format 全过
- **用例**：本人取消 200 且配额回 0；重复取消 409 且不二次返还；已完成作业取消 409；admin 可取消他人作业；非本人非 admin 403；未知作业 404；匿名 401；用户仅见自己 / admin 见全部；状态筛选；分页 `total` 与不重叠；时间窗口（未来/过去/覆盖）筛选；非法 status 参数 422
- **设计取舍**：列表按 `queued_at` 过滤而非 `created_at`——同一语义更贴近「排队时间」，且与 `ix_jobs_status_queued_at` 索引对齐；取消不做读-改-写，避免两个请求都判定可取消

### D20 · F4.6 作业详情 —— 已完成

- **产出**：`app/schemas/job.py` 新增 `JobDetail`（继承 `JobRead`，追加 `gpu_minutes` / `log`）、`job_service.get_visible_job` / `used_gpu_minutes` / `build_log`、`GET /jobs/{id}`、`tests/test_job_detail.py`
- **详情字段**：状态、节点数/卡数、walltime、params、`queued_at`/`started_at`/`ended_at`、**消耗卡时 `gpu_minutes`**、**mock 日志 `log`**
- **卡时口径**：`gpu_minutes = num_gpus × ceil(elapsed_seconds / 60)`，与 F5.2 计费规则（按分钟向上取整）一致；未启动为 0，运行中按「到当前时刻」累计，结束后按 `ended_at` 固定
- **权限**：仅本人或 admin（`get_visible_job`，他人 403、不存在 404、匿名 401）；取消接口复用同一权限函数
- **证据**：pytest **88 passed**（新增 7 例）；ruff check/format 全过
- **用例**：匿名 401；本人读排队中作业（`gpu_minutes=0`、日志含 `[queued]`）；已完成作业 `2 卡 × 30 分钟 = 60` 且日志含 queued/running/completed；运行中按当前时刻累计；admin 可读他人；非本人 403；未知 404
- **实现要点**：SQLite 读回的是 naive datetime，统一 `_as_utc()` 归一后再做差值，避免 `naive - aware` 报错（PG 下为 aware，同样兼容）

### D21 · F4.3 模拟调度器（排队 → Running）—— 已完成

- **产出**：`app/services/scheduler_service.py`（`schedule_once` / `_claim_node`）、`app/workers/tasks.py`（`schedule_jobs` ARQ 任务）、`app/workers/settings.py`（启动轮询循环）、`core/config.py` 新增 `scheduler_interval_seconds`（默认 2s）、`tests/test_scheduler.py`
- **调度逻辑**：扫描 `status='queued'` 按 `(queued_at, id)` **FIFO**；候选节点为 `status='online'` 且 `gpu_total - gpu_used >= num_gpus`，按 `gpu_used ASC, hostname ASC` **优先最空闲**；用条件 `UPDATE nodes SET gpu_used = gpu_used + :n WHERE ... AND gpu_used + :n <= gpu_total` 原子占卡（与配额同一防超卖模式）；再条件 `UPDATE jobs SET status='running', node_id=?, started_at=now() WHERE id=? AND status='queued'`，若已被别的实例抢占则回滚并释放节点卡
- **事务粒度**：每个作业独立事务（节点占卡 + 状态流转一起提交），单个作业不可调度不会阻塞后续队列；无可调度节点时 job 保持 `queued`
- **运行时**：ARQ worker（`arq app.workers.settings.WorkerSettings`）在 `on_startup` 启动 2s 轮询循环，`on_shutdown` 取消；也可把 `schedule_jobs` 当普通任务入队
- **证据**：pytest **96 passed**（新增 8 例）；ruff check/format 全过；worker 配置导入校验通过（`functions=[ping, schedule_jobs]`）
- **用例**：有容量即启动并占卡；容量不足保持 queued；offline/draining 节点跳过；FIFO 先到先得；优先最空闲节点；节点被填满后第 3 个作业继续排队；二次调度不重复启动（`started_at`/`gpu_used` 不变）；`num_gpus=0` 的 CPU-only 作业可落节点且不占卡
- **计划偏差**：MVP 每个作业只落到**单个节点**（`jobs` 仅有一个 `node_id`），`num_nodes` 先作为请求参数保留；D22 结束时可按该 `node_id` 精确释放节点卡

### D22 · F4.3 结束流转 + usage_events —— 已完成

- **产出**：`app/models/usage_event.py`、`alembic/versions/0005_usage_events.py`、`scheduler_service.finish_due_jobs`、worker 每轮执行「启动 + 结束」两趟、`core/config.py` 新增 `scheduler_failure_rate`（默认 0）、`tests/test_job_finish.py`
- **结束规则**：扫描 `running` 作业，`duration_min = ceil(elapsed_seconds / 60)`；`duration_min >= walltime_min` → `completed`；或命中失败率 → `failed`；终态写 `ended_at`
- **资源与流水（同一事务）**：条件更新 `jobs WHERE status='running'`（`rowcount != 1` 回滚跳过，防重复结束）→ 释放 `node.gpu_used`（`WHERE gpu_used >= n` 钳位不为负）→ 追加一条 `usage_events`（`gpus` / `started_at` / `ended_at` / `duration_min` / `gpu_hours` / `rate_snapshot` / `reversed`）
- **计费口径**：`gpu_hours = gpus × duration_min / 60`（保留 4 位，四舍五入），与 F4.6 的 `gpu_minutes` 同源，保证详情页与流水对账一致
- **证据**：pytest **103 passed**（新增 7 例）；ruff check/format 全过；迁移 `base → head → base → head` 双向通过，`usage_events` 含 3 条 CHECK + 3 个索引
- **用例**：walltime 到期 → completed + 释放节点 + 流水（2 卡 × 61 分钟 = `2.0333` 卡时）；未到期不动；恰好到期；注入失败 → failed + 流水（`0.1667`）；二次结束不重复产生流水；queued/终态忽略；多作业结束流水条数一致
- **计划偏差**：`usage_events` 模型本应在 D23 建，因 D22 需要「结束即落流水」而**提前到 D22**；D23 继续完成 F5.2 费率快照填充、冲正（`reversed`）与流水查询
- **设计取舍**：`scheduler_failure_rate` 默认 **0**（2s 轮询下非零故障率会过快杀作业，不符合演示预期）；失败路径通过配置 + 注入 `rng` 在测试中确定性验证

### D23 · F5.1 冲正 + F5.2 费率快照与计费规则 —— 已完成

- **产出**：`app/services/billing_service.py`（`gpu_hours` / `rate_snapshot` / `net_gpu_hours` / `reverse_job_usage`）、`core/config.py` 新增 `billing_currency` 与 `gpu_hour_rates`（按 `gpu_model` 定价，`default` 兜底）、`scheduler_service.finish_due_jobs` 改为落费率快照、`tests/test_billing.py`
- **计费规则（F5.2）**：`duration_min = ceil(elapsed/60)`，`gpu_hours = gpus × duration_min / 60`（4 位小数，四舍五入）；手算 3 个 case 与系统一致：`1 卡×1 分钟=0.0167`、`2 卡×61 分钟=2.0333`、`4 卡×30 分钟=2.0000`
- **费率快照**：按作业所在节点的 `gpu_model` 取单价，写入 `rate_snapshot`（`gpu_model` / `rate_key` / `gpu_hour` / `currency`，金额以字符串存避免 JSON 浮点误差）；未知型号回退 `default`；改价不影响历史流水
- **冲正（F5.1）**：原流水**永不修改/删除**；`reverse_job_usage(job_id)` 追加 `reversed=true` 的补偿行（金额与时长同原行，可带 `reversal_reason`）；`net_gpu_hours` 汇总时**减法**处理补偿行；同一作业重复冲正为幂等空操作
- **证据**：pytest **111 passed**（新增 8 例）；ruff check/format 全过；无新迁移（复用 `0005_usage_events`）
- **用例**：3 组手算卡时；已知/未知型号与缺省费率快照；A100 节点结束落 `30.0000` 费率快照；冲正追加补偿行且净卡时为 0；原行保持不变；重复冲正幂等；无流水冲正为空操作

### D24 · F5.3 个人用量 + F5.4 组用量排行 —— 已完成

- **产出**：`app/schemas/usage.py`、`app/services/usage_service.py`、`app/routers/usage.py`、`UsageEvent.signed_gpu_hours` 属性、`tests/test_usage.py`
- **接口**：`GET /usage/me`（登录，`since`/`until` 按 `started_at` 过滤，返回 `items + total + total_gpu_hours`）；`GET /usage/groups/{group_id}`（admin，组内成员排行，返回 `items[user_id, username, gpu_hours, job_count] + total_gpu_hours`）
- **对账口径**：明细与排行均按**净卡时**统计（`reversed` 补偿行做减法）；每条明细额外给出 `signed_gpu_hours`（冲正为负），因此 `sum(items.signed_gpu_hours) == total_gpu_hours` 恒成立；排行 `job_count` 用 `count(distinct job_id)`，冲正行不会重复计数
- **权限**：`/usage/me` 仅本人；组排行 admin（PRD 的「组管」角色尚未建模，先用 admin 代行，已登记偏差）
- **证据**：pytest **119 passed**（新增 8 例）；ruff check/format 全过；无新迁移
- **用例**：匿名 401；明细仅本人且净额 `2.0 - 0.5 = 1.5`；明细时间筛选；排行按净卡时降序且「行合计 = 汇总」；排行时间筛选；非 admin 403；未知组 404；跨组数据不串
- **设计取舍**：`/usage/me` 不做分页——时间段本身是天然边界，且能保证「明细合计 = 汇总值」这条验收字面成立；数据量增大后可改为游标分页 + 独立汇总查询

### D25 · M2 前端（作业 / 节点 / 用量）—— 已完成

- **产出**：页面 `/jobs`、`/jobs/new`、`/jobs/[id]`、`/nodes`、`/usage`；`AppShell` 导航（作业 / 提交作业 / 节点 / 我的用量）；`lib/api/client.ts` 新增 `jobsApi` / `nodesApi` / `quotasApi` / `usageApi`，`types.ts` 扩展 F2–F5 类型；`components/JobStatusBadge.tsx`、`lib/format.ts`；`schema.d.ts` 由当前 OpenAPI 重新生成（17 条路径）
- **交互**：作业列表支持状态筛选、取消与刷新；提交页从 `/quotas/me` 取组与余量，前端按「组上限 + 当前余量 + params JSON」同规则预校验；详情页 `queued`/`running` 时每 3s 轮询（SSE 留给 D26）；用量页按时间段筛选并展示净卡时与冲正标记
- **体验细节**：`parseError` 支持 FastAPI 422 的 `detail[]` 字段消息；导航高亮取最长前缀，避免 `/jobs/new` 同时点亮 `/jobs`
- **验证**：`npm run typecheck`、`npm run lint`、`npm run build` 全过（10 条路由，shared JS 87.2 kB）；后端 pytest **119 passed** 不变
- **未验证**：浏览器端到端（本机未启动 PG/Redis/worker）；计划在 D26 SSE 完成后与双浏览器联动一起实测

### D26 · F4.7 SSE 实时推送（后端）—— 已完成

- **产出**：`app/core/events.py`（`publish_job_event` / `job_event_stream`）、`GET /jobs/stream`、各状态变更点接入发布（提交 / 取消 / 调度 / 结束 / worker 轮询）、`tests/test_job_events.py`
- **通道设计**：单频道 `jobs:events`，消息体 `{type, job_id, user_id, status, at}`；非 admin 在流内按 `user_id` 过滤，admin 收全量；15s 发送 `: ping` 心跳，响应头带 `Cache-Control: no-cache`、`X-Accel-Buffering: no`
- **发布点**：`submit_job` → `queued`；`cancel_job` → `canceled`；`schedule_once` → `running`；`finish_due_jobs` → `completed` / `failed`；worker 通过 `get_redis()` 注入客户端。发布失败只记 warning，**不影响已提交的事务**
- **顺带修复**：取消**运行中**作业时同步释放 `node.gpu_used`（此前只返还配额，节点卡会永久泄漏）
- **证据**：pytest **127 passed**（新增 8 例）；ruff check/format 全过；无新迁移
- **用例**：发布/订阅往返；`redis=None` 为 no-op；非 admin 过滤他人事件；admin 收全量；未登录 401；提交发布 `queued`；调度 + 取消依次发布 `running`/`canceled` 且节点卡归零；结束发布 `completed`
- **未验证**：真实 Redis + 浏览器 `EventSource` 联动（D27 前端接入后实测）

### 追加 · 调度层加固（F4.3 / F5.2）—— 已完成

- **产出**：`app/services/scheduling_policy.py`、`scheduler_service` 重构（占位/释放/租约/回收）、迁移 `0006_scheduler_core`、`scripts/demo_scheduler.py`、新增与扩展测试
- **可插拔策略**：`SchedulingPolicy` Protocol；`FifoPolicy`（`queued_at, id`）与 `PriorityPolicy`（`priority` 降序 → FIFO）；`SCHEDULER_POLICY=fifo|priority` 一行切换（配置用 `Literal` 校验，拼错启动即报错）
- **资源槽位**：`nodes.cpu_used/mem_used`（含 CHECK）、`jobs.num_cpus/mem_gb/priority`；占位用**一条条件 `UPDATE`** 同时校验 GPU/CPU/内存，释放用 `CASE` 钳位到 0，绝不出现负计数
- **崩溃回收**：`jobs.lease_expires_at`；每轮调度先 `renew_leases`（只续未过期租约）→ `recover_orphaned_jobs`（过期 running → `failed` + 释放节点槽位 + 写 `usage_events` + 发布 SSE）；历史无租约数据自动收编
- **demo 暴露并修复的两个真实泄漏**：① 作业自然结束/崩溃回收时**未返还配额**（此前仅取消返还，完成即泄漏）；② 取消运行中作业只释放 GPU、未释放 CPU/内存
- **demo 实测**：`python scripts/demo_scheduler.py --compare`，100 作业 / 4 节点 × 8 卡 / 每作业 2 卡+8 核+32G
  - FIFO：14 轮跑完，`{'completed': 100}`，节点 `gpu=cpu=mem=0`，`quota.gpu_used=0`，`usage_events=100`（6.6700 GPU·h）
  - Priority：同样 100 completed / 零泄漏；首批顺序 `[28,55,82,9,36,63,90,17,44,71]`，FIFO 为 `[1..10]`
- **证据**：pytest **142 passed**（新增策略 3、调度 6、回收 5、配额返还 1）；ruff 全过；迁移 `base → head → base → head` 通过

### D27 · F4.7 前端 SSE 实时刷新 —— 已完成

- **产出**：`lib/api/job-events.ts`（fetch + `ReadableStream` 解析 SSE 帧）、`hooks/useJobEvents.ts`（组件生命周期内保持订阅）、作业列表 300ms 合并刷新、详情页按 `job_id` 过滤 + 保留 3s 轮询兜底
- **设计取舍**：不使用原生 `EventSource`——它无法设置 `Authorization` 头，把 token 放进 URL 会进入访问日志；改用 `fetch` 携带 Bearer 头流式读取，401 时先刷新令牌再重连，断线 3s 自动重连
- **刷新策略**：列表对事件做 300ms 去抖，避免 100 作业 demo 的事件风暴打爆接口；详情只关心当前作业的事件
- **验证**：`npm run typecheck` / `lint` / `build` 全过（10 条路由，/jobs 首屏 98.7 kB）
- **未验证**：双浏览器 ≤2s 端到端（需 PG/Redis/worker 起服务，归入 D28；后续已用 `dev_stack.py` + 双标签页实测 1.17s 收口）

### D28 · 双浏览器 SSE 验收 —— 已完成（dev 代理坑已修）

- **首次实测 FAIL**：两个标签页都在 `/jobs`，A 提交后 B 既不刷新、`/api/v1/jobs` 请求数也不变，但 B 的 `/api/v1/jobs/stream` 长连接始终存在 → 说明「连上了但收不到事件」，不是后端没推
- **根因定位**：写对照探针 `_sse_proxy_probe.py`（已删除）分别直连 8000 与经 3000 代理订阅：`direct:8000 head=45ms / event_after_submit=0ms`，`via-next:3000` 10s 内连响应头都没收到。`npm run dev` 的 `/api/*` rewrite 会缓冲流式响应；线上 Caddy 在 Next 之前转发 `/api`，故**仅 dev 受影响**
- **修复**：`NEXT_PUBLIC_SSE_BASE_URL` 单独给作业状态流用，`.env.local` 指向 `http://localhost:8000`（后端 CORS 已含 3000），容器栈留空走同源；`.env.local.example` 与 README 同步说明
- **复测 PASS**：两标签页同时停在 `/jobs`，A 在 `/jobs/new` 提交 → B **1.17s** 出现该作业，B 全程未手动刷新、控制台 0 error、网络面板可见直连 `:8000` 的 stream 长连接
- **遗留**：ARQ worker + 真 Redis 组合下的同一验证（当前用 `scripts/dev_stack.py` 的进程内调度循环替代，投递链路一致）

### D29 · 管理-节点页（F2.2）—— 已完成

- **产出**：`/admin/nodes` 页面（列表 + 注册 / 编辑 / 删除 + 在线状态切换）、`AppShell` 导航「节点管理」、`/nodes` 增加 admin 入口、`nodesApi.create/update/remove`、`NodeCreate/NodeUpdate` 类型
- **交互**：创建与编辑复用同一表单；编辑时 `gpu_total` 不得低于 `gpu_used`；状态下拉直接 `PATCH`；删除二次确认；非 admin 显示 403 提示
- **验收依据**：`offline` / `draining` 节点不再接收新作业，由调度器用例 `test_offline_and_draining_nodes_are_skipped` 覆盖
- **验证**：`typecheck` / `lint` / `build` 全过（11 条路由；/admin/nodes 首屏 99.1 kB）
- **未验证**：浏览器端到端（同 D28 环境阻塞）

### D30 · 管理-配额页（F3.4）—— 已完成

- **产出**：后端 `GET /quotas`（admin 全量列表，`skip/limit`）、前端 `/admin/quotas`（余量表格 + 编辑表单）、`AppShell` 导航「配额管理」、`quotasApi.list/update`、`QuotaUpdate` 类型
- **交互**：表格展示 GPU 余量条与单作业上限；编辑时前端校验 `gpu_limit ≥ gpu_used`，服务端 409 兜底；调低上限只影响后续提交，不终止运行中的作业
- **证据**：pytest **144 passed**（新增 admin 列表 / 非 admin 403）；`typecheck` / `lint` / `build` 全过（12 条路由；/admin/quotas 首屏 91.8 kB）
- **未验证**：浏览器端到端（同 D28 环境阻塞）

### D31 · 管理-用户页（F8.1）—— 已完成

- **产出**：`/admin/users` 页面交互补齐（新建用户 / 编辑姓名与角色 / 启用禁用 / 重置密码）、`usersApi.update`、编辑面板与新建表单复用同一角色复选组
- **交互**：新建校验邮箱、用户名 ≥3、密码 ≥8、至少一个角色；编辑面板密码留空表示不修改，填写则重置（≥8）；重置密码后旧密码立即失效，已有 access token 在过期前仍可用（与 JWT 无状态语义一致）
- **后端**：复用既有 `POST /users`、`PATCH /users/{id}`，无需迁移；RBAC 每请求从库中读取角色，因此改角色无需重新登录即生效
- **证据**：pytest **146 passed**（新增「重置密码后旧密码 401、新密码 200」「改角色后旧 token 直接获得 admin 权限」）；`ruff` 全过；`typecheck` / `lint` / `build` 全过（13 条路由；`/admin/users` 首屏 92.5 kB）
- **未验证**：浏览器端到端（同 D28 环境阻塞）

### D32 · 管理-资源组页（F8.2）—— 已完成

- **产出**：`/api/v1/groups` 全套（列表 / 创建 / 详情 / 改名与启停 / 停用 / 成员整体覆盖）、`/admin/groups` 页面、`AppShell` 导航「资源组」、`groupsApi`
- **数据**：创建组时同事务建 1:1 配额行（`gpu_limit` / 单作业上限由表单给出）；成员用 `PUT /groups/{id}/members` 全量覆盖，天然幂等
- **删除语义**：停用是软删除（`is_active=False`），作业与流水历史不断链；`quota.gpu_used > 0` 时返回 409，避免把仍在占卡的组停掉
- **证据**：pytest **153 passed**（新增 7 条：非 admin 403、建组带配额、重名 409、未知成员 404、成员覆盖幂等、改名冲突、停用拦截/软删）；`ruff check` + `ruff format` 全过；`typecheck` / `lint` / `build` 全过（14 条路由；`/admin/groups` 首屏 92.9 kB）
- **工具链**：`scripts/gen-api.mjs` 支持本地 `openapi.json`（`OPENAPI_URL=../api/openapi.json npm run gen:api`），不再强制先起服务
- **未验证**：浏览器端到端（同 D28 环境阻塞）
- **计划偏差**：D33 计划写「引入 shadcn/ui + TanStack Query」，实际前端为 Next 14 + Tailwind + 自研 `fetch` 客户端与 `useJobEvents` hook；若后续确需组件库改造，单独立项，不在 M3 收尾窗口内塞入

### D33 · 前端规则收敛（Data Table / 徽标 / 表单 / 提示）—— 已完成

- **产出**：`components/ui/Alert.tsx`（error / success / info / warning 四态）、`components/ui/StatusBadge.tsx`（tone 单一来源 + 作业/节点状态映射）、`components/ui/styles.ts`（表格外壳/表头/页脚/空态/三档按钮/两档输入框）
- **收敛范围**：`/jobs`、`/jobs/new`、`/jobs/[id]`、`/nodes`、`/usage`、`/admin/{nodes,quotas,users,groups}` 九个页面全部改用共享组件与类名常量；`JobStatusBadge` 改为 `StatusBadge` 的薄封装
- **规则统一**：错误提示统一走 `Alert`（4 种 tone）、表格统一 `tableShell + tableHead + th + tableFooter + emptyState`、表单输入统一 `inputClass`、主/次/工具栏按钮各一档；状态徽标颜色只允许 5 种 tone，不再逐页手写颜色
- **验证**：`grep` 复查旧硬编码（`overflow-hidden rounded-2xl`、`mt-1 w-full rounded-lg`、`rounded-full px-2 py-0.5`）在页面层已归零；`typecheck` / `lint` / `build` 全过（14 条路由，首屏 JS 与收敛前基本持平：`/jobs` 98.9→99.2 kB、`/admin/nodes` 99.2→99.6 kB）
- **未验证**：浏览器视觉回归（同 D28 环境阻塞）——样式为等价替换，风险点集中在 `admin/nodes` 状态下拉的 tone 取值

### D34 · M2+M3 联调回归 —— 已完成

- **产出**：`tests/test_regression.py` 5 条跨模块用例（HTTP → service → DB），补在既有单点用例之上
  1. 全链路：提交 → `schedule_once` 占槽 → `finish_due_jobs` → 详情 `completed` → `usage/me` 合计 → 配额归零 → 节点三计数器归零
  2. 取消**运行中**作业：配额 + GPU/CPU/内存三类槽位全部返还，不产生流水，重复取消 409
  3. 提交越界（`num_nodes=0`、负值、`walltime_min=0`、空名称、`group_id=0`）逐项 422
  4. 分页与查询边界（`limit=0/201`、`skip=-1`、未知状态）逐项 422
  5. 停用资源组：成员 `quotas/me` 不再返回该组，再次提交 404
- **回归揪出的真 bug**：`_finalize_job` 的 `ended_at` 原本写 `func.now()`，而计费用的是注入的 `current`。两者在真实时钟下几乎相等所以旧用例全绿，但一旦回放/注入时间（如 2026-03-02 起跑），作业详情 `gpu_minutes` 会算成 72 万分钟，与 `usage_events.duration_min=60` 对不上。已改为统一写 `current`，作业详情与计费流水同源。
- **证据**：pytest **158 passed**（+5）；`ruff check` / `ruff format` 全过

### D35 · M3 验收 —— 已完成（D28 已于追加轮次实测收口）

| # | 验收项 | 结论 | 证据 |
|---|---|---|---|
| 1 | 状态变更即发布、非 admin 只见自己的作业 | ✅ | `test_job_events.py` 发布/订阅往返、用户过滤、四处变更点 |
| 2 | 前端收到 `job.updated` 即刷新 | ✅ 代码级 | `fetch` 流式 + 401 刷新重连；列表 300ms 去抖、详情按 `job_id` 过滤 |
| 3 | 双浏览器 ≤2s 刷新 | ✅ 1.17s | 两个真实标签页，A 提交后 B 未刷新即出现新作业；修掉 dev 代理缓冲 SSE（见「浏览器四轮」） |
| 4 | 节点管理页可用 | ✅ | `/admin/nodes` CRUD + 上下线；`offline`/`draining` 不接收新作业（调度器用例） |
| 5 | 配额管理页可用 | ✅ | `/admin/quotas` 编辑；`gpu_limit < gpu_used` 前后端双校验（409） |
| 6 | 用户管理页可用 | ✅ | `/admin/users` 新建/角色/启停/重置密码；角色变更无需重新登录 |
| 7 | 资源组管理页可用 | ✅ | `/admin/groups` 建组即建配额、成员整体覆盖、软删除拦截占卡组 |
| 8 | 前端规则统一 | ✅ | 9 个页面复用 `components/ui/*`，类名字面量清零 |
| 9 | 联调回归 | ✅ | `test_regression.py` 5 条跨模块用例；全量 **158 passed** |

**收口命令与结果**

```
cd apps/api && pytest -q          → 158 passed in 14.48s
ruff check app tests              → All checks passed
ruff format --check app tests     → 79 files already formatted
cd apps/web && npm run build      → 14 条路由，typecheck + lint 全过
```

**D28 收口（已实测 1.17s）**

D35 当时因 Docker 未运行、本机 Redis 需认证而挂起，后续用 `scripts/dev_stack.py`（SQLite + fakeredis）+ `npm run dev` 补齐：两个标签页停在 `/jobs`，A 提交 → B **1.17s** 出现新作业，0 console error。过程中定位并修复了 Next dev rewrite 缓冲 SSE 的 dev-only 缺陷（详见「浏览器四轮：双标签 SSE」）。

复现方式（保留供回归）：

1. `cd apps/api && python scripts/dev_stack.py --reset`，另起 `cd apps/web && npm run dev`
2. 浏览器 A 打开 `/jobs`，浏览器 B 打开 `/jobs/new` 并提交作业
3. 记录 A 侧列表出现该作业的延迟，断言 ≤2s；数字写入 `docs/metrics.md`

**遗留（不阻塞 M3 收口）**

- PRD 口径偏差 3 项（`PUT` vs `PATCH`、`/healthz` vs `/health`、组排行仅 admin）；限流窗口已按 PRD 对齐为 300s
- 限流并发压测未做（需 load 工具）

### D36 · 月结物化视图（F6.1）—— 已完成

- **产出**：迁移 `0007_monthly_billing`（PG 建 `mv_monthly_billing`：月 × 用户 × 组，净卡时 + `COUNT(DISTINCT job_id)`，并建 `(month, user_id, group_id)` 唯一索引供 `REFRESH CONCURRENTLY`）、`report_service.py`、`GET /reports/monthly`、`POST /reports/monthly/refresh`、ARQ 每小时 `:05` 刷新任务
- **双路径**：PG 读物化视图；SQLite 无物化视图，服务层实时聚合 `usage_events`，两条路径输出同一个 `MonthlyRow`，测试可在无 PG 环境下覆盖口径
- **权限**：admin 可看全量并按 `user_id`/`group_id` 过滤；普通成员强制 `user_id=自己`，显式查他人 403
- **刷新**：`REFRESH ... CONCURRENTLY` 不能在事务块内执行，走引擎的 AUTOCOMMIT 连接；非 PG 返回 `refreshed=false`（不改报错）
- **证据**：pytest **163 passed**（+5：admin 全量/成员自见/越权 403/组过滤/刷新 no-op）；`ruff check` + `format` 全过；迁移链 `0001–0007` upgrade→downgrade→upgrade 三连通过
- **未验证**：PG 物化视图与 `CONCURRENTLY` 的实际执行（Docker 未运行），需起 PG 后补一次刷新实测

### D37 · 月结报表页（F6.2 前端）—— 已完成

- **产出**：`/reports` 页面（月结表格 + 起始月/结束月筛选 + admin 资源组筛选 + 总净卡时/条目数汇总 + admin「刷新物化视图」按钮）、`AppShell` 导航「月结报表」、`reportsApi.monthly/refresh`
- **口径**：与 `usage/me` 一致（冲正折负）；普通成员只看到自己的 bucket，admin 可看全部并按组过滤
- **交互**：月份用原生 `type="month"`，前端换算成月首/月末时间戳再调接口；刷新按钮把后端 `refreshed=false` 的说明原样展示（SQLite 环境提示「实时聚合」），不做静默成功
- **偏差**：计划 D37 还包含 `/reports/dashboard`，本轮未做——它没有前端消费方，挪到 D39 与 ECharts 看板一起交付，避免先造无用接口
- **证据**：`typecheck` / `lint` / `build` 全过（**15 条路由**；`/reports` 首屏 92.5 kB）；后端接口由 D36 的 5 条用例覆盖
- **未验证**：浏览器视觉与交互（同 D28 环境阻塞）

### D38 · 审计（F7.1–F7.3）—— 已完成

- **F7.1 触发器**：迁移 `0008_audit_log` 建 `audit_log` 表并为 `users` / `quotas` / `nodes` / `jobs` 安装 UPDATE / DELETE 触发器；`jobs` 只在 `status` 真正变化时留痕（否则调度轮询会写爆）。`hashed_password` 一律剔除。
- **F7.2 操作人注入**：PG 触发器读 `current_setting('app.user_id', true)`；应用侧在 `get_current_user` 里用 `set_config(..., true)`（事务级）写入，worker/后台写为 `system`。SQLite 无会话变量，`changed_by` 为 NULL，仅验证触发器本身。
- **F7.3 查询接口**：`GET /audit-logs`（admin），支持 `table_name` / `record_id` / `action` / `changed_by` / 时间窗 / 分页，按 `changed_at desc, id desc` 排序。
- **DDL 单一来源**：`app/db/audit_triggers.py` 同时供迁移与 pytest 引导使用，避免「迁移建了、测试没建」的双份漂移。
- **偏差**：计划写「操作人注入中间件」，实际放在 `get_current_user` 依赖里——中间件拿不到依赖注入的 session，而依赖在请求内每请求执行一次，语义等价且更可靠。
- **证据**：pytest **167 passed**（+4：节点更新/删除留痕、密码不入审计、作业仅状态变化留痕、接口权限与参数校验）；`ruff check` + `format` 全过；迁移链 `0001–0008` upgrade→downgrade→upgrade 三连通过
- **未验证**：PG 触发器 + `app.user_id` 的真实链路（Docker 未运行），需起 PG 后补一条「admin 改配额 → 审计里 `changed_by=1`」实测

### D39 · 看板与审计页 —— 已完成

- **后端**：`GET /reports/dashboard`（admin）返回四类数据——作业/节点 totals、近 6 个月净卡时趋势（缺月补 0）、本月 TOP5 用户与资源组；趋势与 TOP 复用 `monthly_billing`，与报表同口径（冲正折负）
- **前端看板**：升级 `/dashboard`——admin 可见「平台看板」区块（运行中/排队作业、在线节点、GPU 占用、纯 CSS 柱状趋势图、TOP 用户/组），普通用户仍看个人信息
- **前端审计页**：`/admin/audit`——表名/动作/操作人/时间窗筛选 + 分页 + 变更摘要（最多展示 3 个字段的 before→after），导航新增「审计日志」
- **偏差 1**：计划写 ECharts，实际用 Tailwind 自绘柱状图。理由：项目全程零 UI 依赖、首屏 shared 87.2 kB，ECharts 会引入约 330 kB gzip；看板只需「趋势 + TOP」，自绘已够。若后续要交互式图表（缩放/联动/热力图）再单独立项评估。
- **偏差 2**：看板放在 `/dashboard` 而非新建 `/admin/reports`，避免与 `/reports`（月结）概念分裂。
- **证据**：pytest **168 passed**（+1：看板 totals/趋势补零/TOP 排序/非 admin 403）；`ruff check` + `format` 全过；`typecheck` / `lint` / `build` 全过（**16 条路由**；`/dashboard` 92.2 kB、`/admin/audit` 92.8 kB）
- **未验证**：浏览器图表渲染与筛选交互（同 D28 环境阻塞）

### D40 · 收口：查询优化 + 压测 + 上线 —— 已完成

- **查询改写**：`dashboard_overview` 原先对 `usage_events` 聚合两次（趋势窗口 + 本月 TOP），改为一次聚合后按月份分流——本月是趋势窗口的子集，省掉一次全表扫描。
- **优化前后（2026-12-03 同机复测）**：1 万作业、10 轮，D39 的两次聚合写法 p95 **26.87ms** → 一次聚合 **20.74ms（-22.8%）**。上表 34.95ms 是 D40 当日独立压测值，跨轮只看趋势，前后对比只认同一轮。
- **索引核查**：`EXPLAIN QUERY PLAN` 确认作业列表命中 `ix_jobs_user_created_at`；`nodes.status`、`(status, queued_at)`、`(user_id, started_at)` 等热点索引均已在早期迁移中建好，本轮无需新增迁移。
- **压测脚本**：`scripts/bench_queries.py` —— 自建 1 万作业 + 1 万流水 + 100 节点，对 6 条读路径各跑 10 轮取 p50/p95/max，p95 超 200ms 即非零退出。

| 查询 | p50 | p95 | max |
|---|---|---|---|
| 作业列表（用户 + 分页 50） | 4.19 ms | 5.58 ms | 7.52 ms |
| 作业列表（状态 + 分页 50） | 4.13 ms | 4.69 ms | 5.38 ms |
| 个人用量明细 | 19.46 ms | 23.63 ms | 77.30 ms |
| 组用量排行 | 18.02 ms | 20.34 ms | 27.37 ms |
| 月结聚合（按组） | 7.23 ms | 8.28 ms | 8.38 ms |
| 平台看板（totals/趋势/TOP） | 32.13 ms | 34.95 ms | 38.51 ms |

> 6/6 p95 < 200 ms（SQLite，1 万作业，10 轮）。SQLite 单进程无网络开销，数字是 PG 的下界参考。

- **上线准备**：`docker-compose.yml` 移除 worker 的 `profiles` —— 此前 `make up` 不启动 ARQ worker，作业会永远停在 queued；现在默认随栈启动。上线检查清单写入 README。
- **证据**：pytest **168 passed**；`ruff check` / `format` 全过（含 `scripts/`）；前端 16 条路由 build 通过
- **未验证**：PG 上的 p95、真实域名 HTTPS、Docker 全栈启动（本机 Docker 未运行）

### 项目①状态

- M1–M4 全部完成（M3 含 D28 双标签 1.17s 实测；M4 含浏览器四轮复核）
- 剩余待办：PG 物化视图 / 触发器与 p95 实测、真实域名部署
- 说明：D29–D37 各日写下的「未验证：浏览器…（同 D28 环境阻塞）」是当日实况，后续「浏览器一~四轮」已统一补齐（登录、`/jobs`、四个管理页、`/dashboard`、双标签 SSE），以本节与 `docs/metrics.md` 为准

### 追加 · 登录延迟闭环（D40 后）

- **发现**：`authenticate` 里 `verify_password` 是同步 CPU 密集调用，会阻塞事件循环——并发登录会被串行化
- **修复**：登录校验与建/改用户的 `hash_password` 统一走 `asyncio.to_thread`；新增 `scripts/bench_login.py`（串行 + 并发双口径，报告并发/串行 p50 比值）
- **调参**：默认 `BCRYPT_ROUNDS` 12 → 10（OWASP 下限）。实测串行 p95 350.5 → 108.3ms、吞吐 16.6 → 39.0 logins/s；并发/串行 p50 比值 1.8–2.4（阻塞时会接近 10）
- **证据**：pytest **168 passed**；`ruff` 全过；数据写入 `docs/metrics.md` §2.5

### 追加 · 无 Docker 端到端验证（D28 替代）

- **产出**：`scripts/dev_stack.py` —— 一条命令起本地演示栈（SQLite + fakeredis + 进程内调度循环），自动建角色/演示账号/default 组/一台 8 卡 A100 节点，前端 `npm run dev` 连上即可双浏览器验收
- **实测**：提交 `walltime_min=1` 作业 → 4s 内 `completed`、`gpu_minutes=2`、配额与槽位归零；另一客户端订阅 SSE，从提交到收到 `queued` 事件 **122.4ms**（目标 ≤2s）
- **顺带修的 bug**：`initial_data._ensure_group` 访问 `group.members` 触发 async 懒加载 → `make seed` 在组已存在时直接 `MissingGreenlet` 崩溃。改为直接查/插 `user_groups` 关联表，命令幂等
- **仍未闭环**：浏览器渲染层（需人工开两个窗口）、真实 PG/Redis 栈 —— 均已在后续「浏览器二~四轮」补齐，仅真实 PG/Redis 栈仍待环境

### 追加 · 覆盖率门槛（D40 后）

- 安装 `pytest-cov` 并写入 dev 依赖；`make cov` 低于门槛直接失败
- 首版门槛 `--cov-fail-under=80`，实测 80.09%，长期贴着阈值线
- **追加修正**：排查「服务层为何只有 41%」时发现是测量失真——SQLAlchemy 异步经 greenlet 交还同步驱动，默认 tracer 在协程第一个 DB `await` 之后不再记录；同一批用例加 `--concurrency=greenlet` 后 `node_service` 37% → 92%
- 已在 `pyproject.toml` 固化 `[tool.coverage.run] concurrency = ["greenlet", "thread"]`，门槛同步提到 **88%**（CI 与 Makefile）
- 修正后真实覆盖率 **90.18%**（1924 语句 / 189 未覆盖），另补 5 条 token 校验用例覆盖 `deps/auth.py` 的全部 401 分支
- 修正后核心服务 92%–100%（`job_service` 100%）；0% 仍是 `initial_data.py`、`workers/*` 等胶水代码，剩余缺口集中在 404/冲突/非法入参等防御分支

### 追加 · 浏览器实测与移动端导航修复

- **浏览器验证 PASS**：`dev_stack` + `npm run dev` 下，真实浏览器登录 admin → 跳转 `/dashboard` → `/jobs` 渲染出 2 行作业（含名称/状态/资源/walltime），服务端日志记录 `GET /api/v1/jobs/stream 200`，证明 SSE 订阅在浏览器内建立
- **发现并修复的 UX 缺陷**：侧栏为 `hidden md:flex`，窄视口（<768px）完全无导航且没有替代入口。已在 `AppShell` 的 header 下增加 `md:hidden` 的可横向滚动导航条，与侧栏共用同一份 `items` 与高亮逻辑
- **未闭环**：管理页逐页点按（已于「浏览器二轮/三轮」补齐）

### 追加 · 浏览器二轮复核（管理页）

- `/admin/audit`：4 条真实留痕，表名/动作/变更摘要均正确（SQLite 无会话变量，`changed_by` 显示 `—`，符合设计）
- `/dashboard`：四张指标卡正常；发现**趋势图柱子高度恒为 0px** —— 外层 `items-end` 让列按内容收缩，内部 `flex-1` 轨道被压成 0。修复为列 `h-full` + 柱体 `minHeight: 2`，实测 6 根柱均 2.75px、轨道 138px
- **登录回跳**：复核时发现从深层链接（如 `/admin/audit`）被踢到登录页后，登录成功固定跳 `/dashboard`。已支持 `?next=`：`AppShell` 跳转时带上当前路径，登录页校验为站内路径后回跳
- 服务端日志显示 `/admin/{groups,users,quotas,nodes}` 的列表请求均为 200，说明四个管理页可正常加载（未逐一操作表单）

### 追加 · 浏览器三轮：表单交互

- **建组**：`/admin/groups` 建 team-alpha（GPU 上限 500、勾选 1 名成员）→ 成功提示「已创建资源组 team-alpha（配额 500 卡）」，刷新后仍在
- **改配额**：`/admin/quotas` 把 team-alpha 从 500 改 800 → 行变 `0/800（余 800）`，刷新后保持；同时发现该页**保存后没有任何成功提示**（`groups`/`users` 有 `notice`，`quotas`/`nodes` 没有）
- **建用户**：`/admin/users` 建 bob（角色 user）→ 提示「已创建用户 bob」，计数 3 → 4，刷新后仍在
- **修复**：`quotas` 与 `nodes` 页补 `notice` 成功提示（与建组/建用户同款 `Alert tone="success"`），统一四个管理页的反馈口径
- 服务端日志佐证：`POST /groups 201`、`PATCH /quotas/2 200`、`POST /users 201`

### 追加 · 浏览器四轮：双标签 SSE（D28 收口）

- **先用探针分离故障层**：直连 8000 订阅，提交后事件 **0ms** 到达；经 3000 代理 10s 都收不到响应头 → 断定是 `npm run dev` 的 rewrite 缓冲了流式响应，而非后端或前端解析问题
- **修复**：新增 `NEXT_PUBLIC_SSE_BASE_URL`（作业状态流专用地址），dev 下直连后端；容器栈留空，线上仍由 Caddy 同源转发
- **复测 PASS**：两个标签页同时停在 `/jobs`，A 提交 `e2e-sse-20261110062353` → B **1.17s** 出现该作业（状态「运行中」），未手动刷新、0 console error
- 至此 D28 验收项闭环：M3 验收表 9/9

