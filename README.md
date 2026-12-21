# hpc-platform

HPC 作业调度与计费管理平台（FastAPI + PostgreSQL + Redis 增强）。

当前进度：**M1–M4 全完成** ｜ **M5 LangGraph 诊断骨架 + 20 剧本 + 5 陷阱 ✅** ｜ **M6 真实模型 d61-v3 二跑 85% 命中 ✅** ｜ **M7 并行多案 + 关联分析 + 复核回流 + eval 合并 ✅ 完成（prompt d62-v4，真实模型 80%）** ｜ M8 集成环境 / 观测体系（待启动）

> **README 约定**：开工先立骨架（架构图 / 技术选型 / 量化指标占位），每完成一个里程碑补一节。
>
> **前端代码导读**：[docs/代码导读-前端.md](docs/代码导读-前端.md) —— 文件职责、六条核心链路、改动指引；每完成一个功能在末尾追加记录。
>
> **面试讲法**：[docs/面试准备.md](docs/面试准备.md) —— 90 秒自述、可深挖的技术点、高频追问与诚实边界。

---

## 1. 架构

> 系统级设计（分层、数据模型、关键链路、设计决策与已知边界）见 [技术架构](docs/技术架构.md)。

### 1.1 架构图

```mermaid
flowchart LR
    Browser["浏览器<br/>Next.js 14 前端"]

    subgraph Edge["接入层"]
        Caddy["Caddy<br/>反向代理 :80"]
    end

    subgraph App["应用层"]
        API["FastAPI<br/>uvicorn :8000"]
        Web["Next.js<br/>node server.js :3000"]
        Worker["ARQ Worker<br/>profile: workers"]
    end

    subgraph Data["数据层"]
        PG[("PostgreSQL 16")]
        Redis[("Redis 7")]
    end

    Browser --> Caddy
    Caddy -->|"/api/*, /docs, /health*"| API
    Caddy -->|"其余路径"| Web
    API --> PG
    API --> Redis
    Worker --> Redis
    Worker --> PG
```

### 1.2 目录结构

```
hpc-platform/
├── apps/
│   ├── api/                    # FastAPI 后端
│   │   ├── app/
│   │   │   ├── core/           # config / security / redis / rate_limit / events / errors
│   │   │   ├── db/             # Base、异步引擎、get_db
│   │   │   ├── models/         # SQLAlchemy 2.0 ORM（users/roles/nodes/groups/quotas/jobs/usage_events）
│   │   │   ├── schemas/        # Pydantic v2 出入参
│   │   │   ├── services/       # 业务逻辑（auth / user / node / quota / job / scheduler / policy / billing / usage）
│   │   │   ├── routers/        # HTTP 层（auth / users / nodes / quotas / jobs / usage / health）
│   │   │   ├── deps/           # 依赖注入（会话、Redis、当前用户、RBAC）
│   │   │   ├── workers/        # ARQ 后台任务（调度轮询 + ping）
│   │   │   └── main.py         # 应用工厂
│   │   ├── alembic/            # 迁移（users/roles → nodes → groups/quotas → jobs → usage_events → scheduler core）
│   │   ├── scripts/            # demo_scheduler.py（100 作业 / 策略对比 / 泄漏断言）
│   │   └── tests/              # pytest（SQLite + fakeredis，无需外部依赖）
│   └── web/                    # Next.js 14 (App Router) 前端
│       ├── src/app/            # 登录 / 概览 / 作业 / 节点 / 节点管理 / 配额管理 / 用量 / 用户管理
│       ├── src/hooks/          # useJobEvents（SSE 订阅生命周期）
│       ├── src/lib/api/        # openapi-typescript 生成的类型 + 类型化 client + SSE
│       └── scripts/gen-api.mjs # 从 /openapi.json 重新生成类型
├── deploy/Caddyfile            # 反向代理：/api → FastAPI，其余 → Next.js
├── docker-compose.yml          # api + postgres + redis + web + caddy
├── Makefile                    # 一键起停、迁移、种子、测试
└── .github/workflows/ci.yml    # ruff + pytest + web build + compose 校验
```

### 1.3 关键链路

| 链路 | 过程 |
| --- | --- |
| 登录 | Browser → Caddy → `POST /api/v1/auth/login` → **限流**(ZSET 滑动窗口) → bcrypt 校验 → 签发 access + refresh |
| 受保护请求 | `Bearer access` → 验签 / 类型 / 过期 → **jti 黑名单查 Redis** → 加载用户 + 角色 → RBAC 判定 |
| 登出 | access（及可选 refresh）的 `jti` 写黑名单，**TTL = 剩余有效期**，到期自动回收 |
| 刷新 | refresh 验签 → 旧 `jti` 立即拉黑（**轮换**）→ 签发新 token 对 |

---

## 2. 技术选型

| 领域 | 选型 | 理由 |
| --- | --- | --- |
| 后端框架 | FastAPI + Pydantic v2 | 原生异步、OpenAPI 自动生成，前端类型可直接复用 |
| ORM / 迁移 | SQLAlchemy 2.0（async）+ Alembic | 类型化 ORM，异步 IO；迁移可回滚 |
| 数据库 | PostgreSQL 16 | 关系约束强、JSONB/窗口函数为后续计费统计留空间 |
| 缓存 / 限流 | Redis 7 | 滑动窗口（ZSET）与 JWT 黑名单都需要低延迟 + TTL 语义 |
| 认证 | PyJWT + bcrypt | JWT 无状态、refresh 轮换；bcrypt 加盐哈希 |
| 后台任务 | ARQ（Redis 队列） | 复用已有 Redis，无需再引入 RabbitMQ 等中间件 |
| 前端 | Next.js 14（App Router）+ TS + Tailwind | 与后端同语言的类型闭环；App Router 便于后续 RSC |
| API 类型 | openapi-typescript | 由 `/openapi.json` 生成 `schema.d.ts`，避免手写接口类型漂移 |
| 网关 | Caddy | 配置极简、自动压缩；同源 `/api` 免 CORS 复杂度 |
| 容器 | Docker Compose + Makefile | 一条 `make up` 起全栈，环境一致 |
| CI | GitHub Actions | ruff + pytest + next build + compose 校验 |

---

## 3. 量化指标

| 指标 | 目标 | 当前实测 | 说明 |
| --- | --- | --- | --- |
| 单元测试 | 全绿 | **316 passed**（≈23s） | SQLite + fakeredis，无需外部依赖 |
| 后端规范 | 0 error | **ruff check / format 全过** | 153 个文件已格式化（不含迁移） |
| 配额并发防超卖 | 20 并发无一超扣 | **恰好 10 次成功，`gpu_used=100 ≤ gpu_limit`** | 文件库多连接真并发（非 StaticPool 串行） |
| 作业提交原子性 | 配额不足不落库 | **409 后 `gpu_used` 回滚、`jobs` 表 0 行** | 预扣与入队同事务 |
| 取消作业幂等 | 重复取消不二次返还 | **第二次 409，`gpu_used` 保持 0** | 条件 `UPDATE` + `rowcount` 判定 |
| 结束自动计费 | 流水与详情口径一致 | **2 卡 × 61 分钟 = `2.0333` 卡时** | `duration_min=ceil`，`gpu_hours=gpus×min/60` |
| 冲正对账 | 冲正后净卡时为 0 | **原行保留 + 补偿行，`net_gpu_hours=0`** | 只增不改，重复冲正幂等 |
| 用量对账 | 明细合计 = 汇总 | **`sum(signed_gpu_hours) == total_gpu_hours`** | `/usage/me` 与组排行均按净额 |
| 调度策略切换 | 一行配置 | **`SCHEDULER_POLICY=fifo\|priority`** | `Literal` 校验，拼错启动即失败 |
| 调度并发不超分 | 多调度器不重复占位 | **两路并发调度 20 作业，恰好 10 个 running / 10 个 queued** | 条件 `UPDATE` + `rowcount` |
| 100 作业 demo | 全终态、无泄漏 | **100 completed / 14 轮 / 节点 gpu=cpu=mem=0 / quota=0** | `scripts/demo_scheduler.py --compare` |
| SSE 端到端 | ≤2s 刷新 | **提交 → 订阅端 122.4ms（HTTP 层）** | `scripts/dev_stack.py` |
| 双标签实时刷新 | 另一标签免刷新 | **1.17s 出现新作业，0 console error；同时修掉 Next dev 代理缓冲 SSE 的坑** | 双标签页实测 |
| 前端类型/构建 | 构建成功 | **typecheck + lint + build 全过，19 条路由（含 1 条 BFF）** | Next 14.2.15，对着真实 OpenAPI schema 校验 |
| 前端质量门禁 | 单测 + E2E + 竞态 | **37 条 Vitest + 3 条 Playwright（SSE 双标签、axe 可访问性、热力图像素断言）；A 提交 → B 不刷新 13ms 出现（阈值 2s）** | `npm run test` / `npm run e2e`，CI 已接入单测 |
| 前端监控 | CWV + 异常可查 | **`/telemetry/events` 采集（keepalive + 10s 去重），`/telemetry/summary` 出 p75/p95，`/admin/monitoring` 展示 24h** | 迁移 `0010_telemetry`；`test_telemetry.py` 5 条 |
| 可访问性 | WCAG 2.0 A/AA | **5 个核心页面 axe 严重项 143 → 0**（对比度、下拉命名、跳转链接） | `e2e/a11y.spec.ts`，随 `npm run e2e` 回归 |
| BFF 聚合 | 一次请求出工作台 | **`/api/bff/admin/groups` 合并组列表 + 用户目录并裁剪字段；401 不转发、上游错误原样透传** | Next route handler，3 条单测 |
| Canvas 热力图 | 千节点单次重绘 | **`/nodes` GPU 利用率热力图：色阶/布局/命中测试纯函数化，11 条单测；DPR 缩放 + ResizeObserver 自适应，悬停显示节点信息；E2E 采样画布像素 + 截图验证** | `e2e/heatmap.spec.ts` |
| 前端样式收敛 | 无重复硬编码 | **11 个页面复用 `components/ui/*`；表格/输入框/徽标字面量清零** | D33 |
| 全链路回归 | 详情与计费同源 | **提交→调度→结束→流水一条用例贯穿；推翻「注入时间下 gpu_minutes 与 duration_min 不一致」的隐藏 bug** | `tests/test_regression.py` |
| 取消运行中作业 | 三类槽位全返还 | **GPU/CPU/内存归零、不产生流水、重复取消 409** | D34 |
| 前端首屏 JS | — | **shared 87.2 kB；/jobs 98.7 kB；/diagnosis 98.0 kB；/diagnosis/[id] 101 kB** | `next build` 输出 |
| 迁移可用性 | upgrade/downgrade 双向 | **已验证（0001–0012，SQLite）** | 0007/0008 在非对应方言降级为 no-op；0011 的 PG trigger 按方言跳过 |
| 诊断 mock 数据 | 固定种子可复现 | **50 节点 / 360 卡 / 200 工单（200 run + 600 step + 200 复核）；两次 seed 行级一致，二次执行为 no-op** | `make seed-diagnosis`，`tests/test_diagnosis_mock.py` |
| 故障剧本与评估真值 | 剧本/告警/真值一致 | **20 剧本（5 陷阱，位置 7/12/17/18/20）；每剧本 1 告警 + 1 `eval_case`，二次 seed no-op** | `tests/test_diagnosis_scripts.py` |
| 诊断工具（前三个） | 正常/不存在/超时三态 | **6 条用例：在线/离线节点、ECC 卡状态、日志截断、`not_found`、`invalid_args`、超时截断** | `tests/test_diagnosis_tools.py`；三模块覆盖率 100/100/94% |
| 工具注册表与 runbook | 只读工具可选，`execute_fix` 不可选 | **5 个只读工具入表；`execute_fix` 仅返回 `requires_approval` 提案（不在 `TOOLS`）；8 本 runbook 按标签/全文检索** | `tests/test_diagnosis_tools_registry.py` |
| 剧本证据链回归 | 20/20 剧本证据可取 | **56/56 次工具调用返回 ok；4 个多节点剧本的 5 节点同属一个交换机/机架** | `tests/test_diagnosis_evidence.py` |
| LLM 调用层 | 正常/重试/熔断三态 | **8 条用例：JSON Mode、chat↔reasoner 切换、3 次有界重试、4xx 不重试、超时重传、熔断短路与冷却后半开、坏负载报错** | `tests/test_llm.py`；`core/llm.py` 覆盖 96% |
| Token 预算 | 每案 40k 上限 | **6 条用例：默认 40k、累计、越限只触发一次降级钩子、恰好等于上限即降级、快照、非法上限报错** | `tests/test_diagnosis_budget.py`；`diagnosis/budget.py` 覆盖 100% |
| 告警与诊断记录 API | 提交→落库→可回查 | **8 条用例：告警创建/404/401/422、开案 201、重复开案 409、证据链按 `seq` 回放、未知 run 404** | `tests/test_diagnosis_api.py`；路由/服务/schema 覆盖 100% |
| 诊断工具耗时（M5 验收） | p95 < 50ms（mock） | **5/5 工具通过；最慢 `get_metrics` p95 7.0ms；数据规模 50 节点 / 360 卡 / 220 告警 / 20 真值 / 8 runbook** | `scripts/bench_diagnosis_tools.py --runs 50`，SQLite |
| LangGraph 诊断骨架 | 图可编译、一轮闭环 | **10 条用例：`plan→call_tool→observe→plan` 顺序、证据 `E01` 落 state、两轮计费 30 tokens、非法工具/坏 JSON/熔断快速失败、预算耗尽即停发请求** | `tests/test_diagnosis_graph.py`；`graph.py` 覆盖 100% |
| 自检与报告节点 | 结论必须引用 `evidence_id` | **空引用/未知 `E99` 均以 `report:` 失败；证据不足回环补证；无证据先提示取证据；reflect/report 断网与预算中途耗尽干净收尾** | `tests/test_diagnosis_graph.py`；`graph.py`+`report.py` 覆盖 100% |
| 循环护栏 | 死循环 ≤6 步终止 | **重复工具+参数短路；6 次工具后第 7 次只允许收尾（仍请求工具即降级）；reflect 无证据 3 次封顶；`recursion_limit=26`；降级写规则报告并引用全部证据，无证据不出报告** | `tests/test_diagnosis_graph.py`（24 条） |
| 诊断评估 | 20 case 可批量跑分 | **scripted 自检 20/20、陷阱 5/5、平均 2.8 次工具 / 87 tokens / p95 40ms；真实命中率待 `--mode deepseek`** | `scripts/eval_diagnosis.py`，输出 JSON |
| 模型对比 | chat vs reasoner 同集双跑 | **`scripts/compare_models.py`：同一图/同一 20 case 钉模型跑两遍，输出两侧摘要 + delta + 逐 case 命中差异；scripted 双跑 delta 全 0；真实数字待 API key** | `diagnosis/eval/clients.py` 的 `ForcedModelCompleter` |
| Prompt 调优 | 陷阱可解释、评估可复现 | **三处 prompt 加入「单点 vs 面故障」「症状 vs 原因」清单，报告须解释误判排除理由；`PROMPT_VERSION=d59-v2` 入评估 JSON；1 条契约用例锁定关键句** | `graph.py`；真实二跑待 API key |
| 批量并行诊断 | 5 案并行、单案失败不拖垮整批 | **`Send` 扇出 + 每案独立 session + join 汇总；5 案注入 50ms/次模型延迟：串行 1609ms → 批量 472ms（3.4 倍）；结果按 `alert_id` 排序；上限 10 案** | `graph/batch.py`、`tests/test_diagnosis_batch.py`、`scripts/demo_batch_diagnosis.py` |
| **关联分析（D62）** | 同交换机/机架自动聚合 | **纯统计（非 LLM）：同交换机 ≥3 → `switch_flap`，confidence 0.82–0.98；同机架 ≥3 单 sw → `rack_power`；其余 `node_independent`；7 条用例** | `_correlate()` / `_hostname_to_location()`；`batch.py` join 节点 |
| 步骤流式推送 | 落库与 SSE 同序、断连可恢复 | **6 个节点先落 `diagnosis_steps` 再推送同序帧；终态 run 回放不调模型；断连置 `failed` 且告警回 `open`；HTTP 返回 `text/event-stream`** | `tests/test_diagnosis_stream.py`；前端复用 `useDiagnosisEvents` |
| **复核回流（D63）** | verdict 可覆写、wrong 必填原因 | **`PUT /diagnosis/{run_id}/review`（UNIQUE run_id → overwrite，不产生重复）+ `GET` 回查；wrong 无 corrected_cause 返回 422；前端 `/diagnosis/[id]` 嵌入 `DiagnosisReviewForm`（Next.tsx 216 行，tsc 零错误）** | `routers/diagnosis.py`、`diagnosis_service.get_or_create_review`、`DiagnosisReviewForm.tsx` |
| **评估合并（D64）** | 自评 + 人工复核双维度 | **`GET /diagnosis/eval?mode=scripted|deepseek` 跑 20 case；runner.summarise 接受 `reviews_by_script_key` 可选参数 → 额外输出 `reviewed_summary`（reviewed_total / human_correct / human_wrong / agreement）；`load_reviews_by_script_key` join diagnosis_reviews → runs → alerts.script_key；前端 `/eval` 页面 312 行** | `runner.py`、`routers/diagnosis.py`、`/eval` 前端页面 |
| **真实模型（d62-v4）** | — | **deepseek-chat 20 case：命中 16/20（80%），陷阱 3/5；REPORT_PROMPT 要求 root_cause 前缀为不带 hostname 的短语；judge 改为三层（严格子串 → 软化 → 核心词覆盖 ≥0.5）** | `PROMPT_VERSION=d62-v4`、`runner.py` |
| 诊断前端 | 列表 + 完整时间线 + 复核 | **`GET /diagnosis` 状态筛选/分页；详情页增量追加步骤并去重、3s 轮询兜底；报告区 + 复核表单已嵌入** | `/diagnosis`、`/diagnosis/[id]`（首屏 98.0 / 102 kB） |
| 诊断链路追踪 | 一次诊断一条 trace | **未配置 Langfuse 时 no-op 且 `trace_id` 为空；配置后 1 个根 span + 每步 1 个子 span，trace id 确定性生成；采集器异常不影响诊断** | `tests/test_diagnosis_tracing.py`；自托管实例实测待 Docker |
| 月结报表 | 聚合口径与流水一致 | **冲正折负、`COUNT(DISTINCT job_id)`；2 行 bucket 合计 6.5 卡时** | `tests/test_reports.py` |
| 审计留痕 | 改字段即留痕、密码不外泄 | **节点更新/删除各 1 条；`before/after` 无 `hashed_password`；作业仅 `status` 变化留痕** | `tests/test_audit.py` |
| 平台看板 | 与报表同口径 | **6 个自然月补零、TOP 排序正确、非 admin 403** | `GET /reports/dashboard` |
| 读路径压测（1 万作业） | p95 < 200ms | **6/6 通过，最慢为看板 34.95ms、作业列表 5.58ms** | SQLite，10 轮，`scripts/bench_queries.py` |
| 登录接口延迟 | p95 < 200ms | **串行 p95 108.3ms；并发 10 p95 319.0ms、吞吐 39 logins/s** | bcrypt 10 轮，`scripts/bench_login.py` |
| 限流准确率 | 100% | 功能已覆盖，并发待测 | 仅单测覆盖触发路径，无并发压测 |
| 镜像体积 | — | api **825 MB** / web **223 MB** | `docker images` 实测 |
| 镜像构建时长（冷启动） | — | 待测 | 首次构建含基础镜像拉取，本机未单独计时 |
| 测试覆盖率 | ≥ 88% | **93.84%**（3929 语句，242 未覆盖） | `make cov`，低于 88% 直接失败 |

> 未实测项保持「待测」占位，不做估算。

---

## 4. 里程碑

### M1 骨架与认证 —— ✅ 已完成

**任务项**

- [x] monorepo 初始化：`apps/web`(Next.js 14) + `apps/api`(FastAPI) + `deploy/`
- [x] FastAPI 分层骨架：`routers/ services/ models/ schemas/ core/ workers/`，pydantic-settings 管环境变量
- [x] Alembic 初始化 + `users/roles` 表；JWT（access + refresh）+ bcrypt；RBAC 依赖注入（admin / user）
- [x] Redis 增强：登录限流（滑动窗口）+ JWT 黑名单（登出即时失效）
- [x] Docker Compose：api + postgres + redis + web + caddy，Makefile 一键起
- [x] Next.js：登录页 + 布局壳 + openapi-typescript 生成 API client
- [x] CI：ruff + pytest + build

**交付物**

- 后端：`apps/api/app/**`、`apps/api/alembic/**`、`apps/api/tests/**`
- 前端：`apps/web/src/**`、`apps/web/src/lib/api/schema.d.ts`（生成物）
- 编排：`docker-compose.yml`、`deploy/Caddyfile`、`Makefile`、`.env.example`
- CI：`.github/workflows/ci.yml`

**验收结论**

| # | 验收项 | 结论 |
| --- | --- | --- |
| 1 | `compose up` 后两角色登录 | ✅ Docker Desktop 29.8.2 实测：浏览器 UI 用 admin 登录 → 进入 `/dashboard`，`login` / `me` 均 `200` |
| 2 | 越权返回 403 | ✅ 单测 + compose 实测（user → `/api/v1/users` 返回 `403`，admin 返回 `200`） |
| 3 | 限流生效 | ✅ 单测 + compose 实测：前 5 次 `401`，第 6 次 `429`（`Retry-After: 59s`） |
| 4 | 登出后旧 token 失效 | ✅ 单测 + compose 实测（`/auth/me` `200` → logout `200` → 同 token `/auth/me` `401`） |

**关键实现**

- 限流：[`core/rate_limit.py`](apps/api/app/core/rate_limit.py) —— ZSET + Lua 原子脚本，键 `ratelimit:login:{ip}:{identifier}`，成功即重置。
- 黑名单：[`core/redis.py`](apps/api/app/core/redis.py) —— `SETEX` 且 TTL = `exp - now`，键自过期、无需清理任务。
- RBAC：[`deps/auth.py`](apps/api/app/deps/auth.py) —— `require_roles("admin")`，**以数据库角色为准**而非信任 token 内声明。
- 令牌轮换：[`services/auth_service.py`](apps/api/app/services/auth_service.py) —— 刷新时先拉黑旧 refresh 的 `jti`。
- 前端类型闭环：[`web/scripts/gen-api.mjs`](apps/web/scripts/gen-api.mjs) → [`schema.d.ts`](apps/web/src/lib/api/schema.d.ts) → [`client.ts`](apps/web/src/lib/api/client.ts)。

**遗留 / 风险**

- 前端 token 暂存 `localStorage`，加固方向为 refresh 落 httpOnly + SameSite=Strict Cookie（含 CSRF 防护）。
- `worker` 已接入调度轮询（F4.3），但默认在 `profile: workers` 下，需 `docker compose --profile workers up -d` 才会启动。
- 尚未接入覆盖率统计与并发压测。

### M2 资源 / 配额 / 作业 / 计量 —— ✅ 已完成（D11–D25）

> 计划与逐日进度见 [`docs/项目①开发计划_HPC作业调度与计费管理平台.md`](docs/项目①开发计划_HPC作业调度与计费管理平台.md) 第 8 节。

**已完成**

- [x] F2 节点域：`nodes` 模型 + 迁移 + CRUD（admin）+ 只读资源视图（含 `gpu_free`）
- [x] F3.1 配额模型：`groups` / `user_groups` / `quotas` + 迁移
- [x] F3.2 配额扣减（防超卖核心）+ 20 并发测试
- [x] F3.3 配额返还、F3.4 配额管理、F3.5 配额查询接口
- [x] F4.1 作业模型：`jobs` 状态机 + CHECK + 索引 + 迁移
- [x] F4.2 作业提交：字段级校验 → 配额预扣 → 入队（同事务）
- [x] F4.4 取消作业：条件 `UPDATE` + `rowcount`，终态 409，取消返还预扣
- [x] F4.5 作业列表：分页 + 状态/时间筛选，user 仅见自己、admin 见全部
- [x] F4.6 作业详情：资源/起止/消耗卡时（按分钟向上取整）+ mock 日志
- [x] F4.3 模拟调度器（排队→运行）：FIFO + 最空闲节点 + 原子占卡，worker 2s 轮询
- [x] F4.3 结束流转 + F5.1 流水：walltime/故障注入 → 终态，释放节点卡并写 `usage_events`
- [x] F5.2 计费规则：卡时按分钟向上取整 + 按 `gpu_model` 固化费率快照
- [x] F5.1 冲正：追加 `reversed` 补偿行（只增不改），`net_gpu_hours` 汇总扣除
- [x] F5.3 个人用量：`/usage/me` 时间段明细，净卡时与汇总对账一致
- [x] F5.4 组用量排行：`/usage/groups/{id}` 按成员净卡时降序
- [x] 调度策略可插拔：FIFO / Priority（`SCHEDULER_POLICY` 一行切换）
- [x] CPU / 内存槽位：与 GPU 用同一条条件 `UPDATE` 原子占位与释放
- [x] 崩溃回收：作业租约 + 过期 running 置 failed 并回收资源/写流水
- [x] 100 作业 demo：全终态、零资源泄漏、FIFO/Priority 对比日志
- [x] M2 前端：`/jobs`、`/jobs/new`、`/jobs/[id]`、`/nodes`、`/usage` + 导航

**交付物**

- 后端：`app/models/{node,group,quota,job,usage_event}.py`、`app/schemas/{node,quota,job,usage}.py`、`app/services/{node_service,quota_service,job_service,scheduler_service,scheduling_policy,billing_service,usage_service}.py`、`app/routers/{nodes,quotas,jobs,usage}.py`、`app/workers/{tasks,settings}.py`
- 迁移：`alembic/versions/0002_nodes.py` … `0005_usage_events.py`、`0006_scheduler_core.py`
- 脚本：`scripts/demo_scheduler.py`（100 作业 / 策略对比 / 泄漏断言）
- 测试：`tests/test_nodes.py`、`tests/test_quota.py`、`tests/test_quota_endpoints.py`、`tests/test_job_model.py`、`tests/test_job_submit.py`、`tests/test_job_cancel_list.py`、`tests/test_job_detail.py`、`tests/test_scheduler.py`、`tests/test_scheduling_policy.py`、`tests/test_orphan_recovery.py`、`tests/test_job_finish.py`、`tests/test_billing.py`、`tests/test_usage.py`、`tests/test_job_events.py`
- 前端：`src/app/(app)/{jobs,jobs/new,jobs/[id],nodes,usage}/page.tsx`、`src/components/JobStatusBadge.tsx`、`src/lib/format.ts`、`src/lib/api/{client,types,schema.d}.ts`

**验收结论**

| # | 验收项 | 结论 |
| --- | --- | --- |
| 1 | F2.2 下线节点不再接收新作业 | ✅ `status=draining` 生效（调度器侧过滤在 D21 接入） |
| 2 | F3.1 一个用户组一条配额记录 | ✅ `quotas.group_id` 唯一索引 |
| 3 | F3.2 20 并发提交不超扣 | ✅ 恰好 10 次成功、`gpu_used=100 ≤ gpu_limit` |
| 4 | F3.4 调低配额不杀在跑作业 | ✅ 仅改上限；且不得低于已用（409） |
| 5 | F3.5 配额查询数值与扣减一致 | ✅ `/quotas/me` 返回 `gpu_available` |
| 6 | F4.2 超上限字段返回 422 + 明确字段 | ✅ 组级上限与静态上限两条来源均返回 `detail[].loc` |
| 7 | F4.2 配额不足 409 且不落库 | ✅ 预扣+入队同事务，409 后 `gpu_used` 回滚、`jobs` 0 行 |
| 8 | F4.4 终态作业取消返回 409 | ✅ 条件 `UPDATE` + `rowcount`；重复取消不二次返还 |
| 9 | F4.5 user 仅见自己、admin 见全部 | ✅ 列表强制按 `user_id` 过滤（非 admin） |
| 10 | F4.6 详情字段齐全 | ✅ 资源/起止/`gpu_minutes`（2 卡 × 30 分钟 = 60）/mock 日志；仅本人或 admin |
| 11 | F4.3 排队作业进入 Running | ✅ 单次调度扫描即流转并占卡（worker 2s 轮询；端到端未实测） |
| 12 | F4.3 结束自动计费 | ✅ walltime/故障 → 终态，释放节点卡并写 `usage_events`（2 卡 × 61 分钟 = `2.0333` 卡时） |
| 13 | F5.2 手算 3 case 与系统一致 | ✅ `0.0167` / `2.0333` / `2.0000`；A100 节点快照 `30.0000 CNY` |
| 14 | F5.1 流水只增不改 + 冲正 | ✅ 原行保留、补偿行 `reversed=true`、净卡时 0、重复冲正幂等 |
| 15 | F5.3 明细合计 = 汇总值 | ✅ `sum(signed_gpu_hours) == total_gpu_hours`（含冲正场景 `1.5`） |
| 16 | F5.4 排行与明细对账一致 | ✅ 组内成员按净卡时降序，行合计 = `total_gpu_hours` |
| 17 | M2 前端联调可用 | ✅ typecheck + lint + build 全过；浏览器 E2E 已实测（D28 替代证据，见 [metrics §2.6](docs/metrics.md)） |
| 18 | 调度策略一行切换且有差异 | ✅ FIFO 首批 `[1..10]`；Priority 首批 `[28,55,82,9,…]` |
| 19 | CPU / 内存不足时排队不崩溃 | ✅ 单测：`num_cpus=8` 对 4 核、`mem_gb=16` 对 8G 均保持 queued |
| 20 | 崩溃回收 | ✅ 租约过期 → failed + 节点槽位归零 + 流水照记（10 分钟） |
| 21 | 100 作业全终态、无死锁/泄漏 | ✅ 100 completed / 14 轮 / `gpu=cpu=mem=0` / `quota=0` / 100 条流水 |
| 22 | 并发调度不超分 | ✅ 两路并发调度 20 作业：恰好 10 running、10 queued |

**关键实现**

- 防超卖：[`quota_service.py`](apps/api/app/services/quota_service.py) —— 条件原子 `UPDATE ... WHERE gpu_used + :n <= gpu_limit` + `rowcount` 判定，杜绝读-改-写竞态；`reserve`/`release` 不 commit，由调用方保证「预扣 + 入队」同事务。
- 作业提交：[`job_service.py`](apps/api/app/services/job_service.py) —— 成员校验 → 组级上限校验（422 字段级）→ 原子预扣（409）→ 入队，③④ 同一事务提交。
- 取消作业：条件 `UPDATE ... WHERE status IN ('queued','running')` + `rowcount` 判定，终态 409；取消即返还预扣，实际卡时由 `usage_events` 计费（D22）。
- 调度器：[`scheduler_service.py`](apps/api/app/services/scheduler_service.py) —— 每轮「续租 → 回收孤儿 → 排入 running → 结束到期」；占位用一条条件 `UPDATE` 同时校验 GPU/CPU/内存，放不下就保持 queued；每作业独立事务。
- 策略抽象：[`scheduling_policy.py`](apps/api/app/services/scheduling_policy.py) —— `SchedulingPolicy` Protocol + `FifoPolicy` / `PriorityPolicy`；`SCHEDULER_POLICY` 一行切换，排序与节点选择解耦。
- 崩溃回收：`jobs.lease_expires_at` 每轮续租（只续未过期），过期 running 由 `recover_orphaned_jobs` 置 failed、释放槽位、照记卡时并推送事件；旧数据无租约自动收编。
- 演示脚本：[`demo_scheduler.py`](apps/api/scripts/demo_scheduler.py) —— 100 作业跑完断言全终态 + 节点/配额零残留，并对比 FIFO 与 Priority 首批顺序。
- 结束计费：[`scheduler_service.py`](apps/api/app/services/scheduler_service.py) —— walltime 到期/故障注入 → 终态 + 释放节点卡 + 追加 `usage_events`（只增不改）；`duration_min` 向上取整，`gpu_hours` 与详情页 `gpu_minutes` 同源。
- 计费与冲正：[`billing_service.py`](apps/api/app/services/billing_service.py) —— `gpu_hours`（4 位小数）、按 `gpu_model` 固化 `rate_snapshot`（改价不影响历史）、`reverse_job_usage` 追加 `reversed` 补偿行、`net_gpu_hours` 汇总扣减。
- 用量查询：[`usage_service.py`](apps/api/app/services/usage_service.py) —— 明细按 `started_at` 过滤并逐行给出 `signed_gpu_hours`；组排行 `SUM(CASE reversed THEN -gpu_hours ELSE gpu_hours END)` + `COUNT(DISTINCT job_id)`，保证冲正后仍能对账。
- M2 前端：[`jobs/page.tsx`](apps/web/src/app/(app)/jobs/page.tsx)、[`jobs/new/page.tsx`](apps/web/src/app/(app)/jobs/new/page.tsx)、[`jobs/[id]/page.tsx`](apps/web/src/app/(app)/jobs/[id]/page.tsx)、[`nodes/page.tsx`](apps/web/src/app/(app)/nodes/page.tsx)、[`usage/page.tsx`](apps/web/src/app/(app)/usage/page.tsx) —— 提交页按组配额同规则预校验；详情页在排队/运行时 3s 轮询兜底，M3 起接 SSE 实时刷新。
- 数据兜底：[`quota.py`](apps/api/app/models/quota.py) 的 CHECK `gpu_used <= gpu_limit`，应用层有 bug 也越不过去。
- 并发用例：[`test_quota.py`](apps/api/tests/test_quota.py) 用**文件库多连接**制造真并发（in-memory + `StaticPool` 单连接会串行化，测不出竞态）。

**遗留 / 风险**

- 组管理页与报表：组管理已完成（D32），报表属 M4（D36–D37）。
- M3 已收口（D35）：9 项验收 9 项通过；D28 双标签页实测 **1.17s**（见 [metrics §2.7](docs/metrics.md)），过程中修掉 Next dev 代理缓冲 SSE 的 dev-only 缺陷。
- 浏览器端到端已实测：登录、`/jobs`、`/admin/audit`、`/dashboard`，以及建组 / 改配额 / 建用户三条表单链路（D28 替代证据，见 metrics §2.6）。
- 与 PRD 的偏差：`PUT` vs `PATCH`、`/healthz` vs `/health`、组排行仅 admin 已登记在开发计划第 8 节；**限流窗口已按 PRD 对齐为 5 分钟（300s）**

### M3 SSE + 管理页 —— ✅ 完成（D26–D35）

> 进度与验收记录见开发计划第 8 节 D26–D35。M3 验收 9 项全部通过，其中 D28 用两个真实标签页实测：标签 A 提交后标签 B **1.17s** 出现新作业（≤2s 目标）。

**已完成**

- [x] F4.7 SSE 后端：`GET /jobs/stream` + Redis Pub/Sub，提交 / 取消 / 调度 / 结束四个变更点均发布
- [x] F4.7 前端：fetch 流式订阅 `job.updated`，列表 300ms 合并刷新、详情按作业过滤并保留 3s 轮询兜底
- [x] F2.2 管理-节点页：`/admin/nodes` 注册 / 编辑 / 删除 + 在线状态切换（offline / draining 不再接收新作业）
- [x] F3.4 管理-配额页：`/admin/quotas` 全量列表 + 编辑；`gpu_limit` 不得低于已用
- [x] F8.1 管理-用户页：`/admin/users` 新建用户 / 分配角色 / 启用禁用 / 重置密码
- [x] F8.2 管理-资源组页：`/admin/groups` 建组（同时建配额）/ 改名启停 / 成员整体覆盖 / 软删除
- [x] D33 前端规则收敛：`Alert` / `StatusBadge` / `styles.ts` 三个共享模块，9 个页面统一表格、徽标、表单与提示
- [x] D34 联调回归：`tests/test_regression.py` 5 条跨模块用例，并修复 `ended_at` 写法导致「详情与流水不同源」的隐藏 bug

**交付物**

- 后端：`app/core/events.py`、[`routers/jobs.py`](apps/api/app/routers/jobs.py) 的 `/jobs/stream`、[`routers/quotas.py`](apps/api/app/routers/quotas.py) 的 `GET /quotas`、`tests/test_job_events.py`
- 前端：[`job-events.ts`](apps/web/src/lib/api/job-events.ts)、[`useJobEvents.ts`](apps/web/src/hooks/useJobEvents.ts)，接入 `/jobs` 与 `/jobs/[id]`
- 前端：[`admin/nodes/page.tsx`](apps/web/src/app/(app)/admin/nodes/page.tsx)、[`admin/quotas/page.tsx`](apps/web/src/app/(app)/admin/quotas/page.tsx)、[`admin/users/page.tsx`](apps/web/src/app/(app)/admin/users/page.tsx)、[`admin/groups/page.tsx`](apps/web/src/app/(app)/admin/groups/page.tsx)、`nodesApi` / `quotasApi` / `usersApi` / `groupsApi` 管理方法

**验收结论**

| # | 验收项 | 结论 |
| --- | --- | --- |
| 1 | 状态变更即发布、非 admin 只见自己的作业 | ✅ 发布/订阅往返、用户过滤、四处变更点单测覆盖 |
| 2 | 前端收到 `job.updated` 即刷新 | ✅ 代码已接入（列表去抖 / 详情过滤） |
| 3 | 双浏览器 ≤2s 刷新 | ✅ 两真实标签页实测 **1.17s**；修复 dev 代理缓冲 SSE（`NEXT_PUBLIC_SSE_BASE_URL`） |
| 4 | 下线节点不再接收新作业 | ✅ 调度器用例覆盖 offline / draining 跳过 |
| 5 | 调低配额不杀在跑作业 | ✅ 仅改上限；`gpu_limit < gpu_used` 返回 409（前后端双校验） |
| 6 | 用户管理：新用户可登录、角色即时生效 | ✅ 重置密码后旧密码 401；改角色后旧 token 直接获得新权限（RBAC 每请求读库） |
| 7 | 资源组：建组即建配额、停用不破历史 | ✅ 重名 409、未知成员 404、成员覆盖幂等、`gpu_used>0` 停用 409（软删除后仍可查） |
| 8 | 前端规则统一 | ✅ 页面层表格/输入框/徽标类名字面量清零，统一走 `components/ui/*`；build 全过 |
| 9 | 全链路回归 | ✅ 提交→调度→结束→计费一条用例贯穿；取消运行中作业三类槽位全返还 |

**关键实现**

- 单频道 `jobs:events`，消息 `{type, job_id, user_id, status, at}`；流内按 `user_id` 过滤（admin 全量），15s `: ping` 心跳；发布失败只告警、不影响已提交事务。
- 前端订阅：[`job-events.ts`](apps/web/src/lib/api/job-events.ts) —— `fetch` + `ReadableStream` 解析 SSE（Bearer 头，避免 token 进 URL），401 先刷新令牌再重连；列表 300ms 去抖，详情按 `job_id` 过滤。
- 配额管理：`GET /quotas`（admin 全量）+ `/admin/quotas` 编辑；`gpu_limit ≥ gpu_used` 前后端双校验，调低只影响后续提交。
- 顺带修复：取消运行中作业时释放 `node.gpu_used`，避免节点卡泄漏。

**遗留**

- 生产形态（真实 Redis + 多副本）与 PG 侧指标仍待环境实测；单实例链路已由 `scripts/dev_stack.py` + 双标签页实测覆盖。

### M4 报表 + 审计 + 上线 —— ✅ 完成（D36–D40）

> D36–D39 见上；D40 收口：看板聚合由两次降为一次、1 万作业压测 6/6 p95 < 200ms、worker 默认随栈启动、上线清单见第 5 节。

**已完成**

- [x] F6.1 月结物化视图 `mv_monthly_billing`（月 × 用户 × 组：净卡时 + 去重作业数），唯一索引支撑 `REFRESH CONCURRENTLY`
- [x] `GET /reports/monthly`（admin 全量，成员仅自己）+ `POST /reports/monthly/refresh`（admin）
- [x] ARQ 定时任务：每小时 `:05` 刷新物化视图（`cron_jobs`）
- [x] D37 报表页 `/reports`：月结表格 + 起止月筛选 + admin 组筛选/手动刷新；普通成员仅见自身 bucket
- [x] F7.1/F7.3 审计：`audit_log` + UPDATE/DELETE 触发器（密码不入审计、作业仅状态变化留痕）+ `GET /audit-logs`（admin）
- [x] F7.2 操作人注入：PG 走 `set_config('app.user_id', ..., true)`，后台写记为 `system`
- [x] D39 平台看板：`GET /reports/dashboard` + `/dashboard` admin 区块（totals / 6 月趋势 / TOP 用户与组）
- [x] D39 审计页 `/admin/audit`：表名/动作/操作人/时间窗筛选 + 分页 + 变更摘要
- [x] D40 压测与收口：`scripts/bench_queries.py`（1 万作业，6/6 p95 < 200ms）+ 看板聚合改写 + worker 默认启动

**关键实现**

- [`report_service.py`](apps/api/app/services/report_service.py)：PG 走物化视图，SQLite 无物化视图时退化为实时聚合，两条路径输出同一 `MonthlyRow`；冲正行取负、`job_count` 用 `COUNT(DISTINCT job_id)`。
- [`0007_monthly_billing.py`](apps/api/alembic/versions/0007_monthly_billing.py)、[`0008_audit_log.py`](apps/api/alembic/versions/0008_audit_log.py)：非对应方言降级为 no-op，迁移链 `0001–0009` 在 SQLite 上 upgrade/downgrade 双向通过。
- `REFRESH ... CONCURRENTLY` 不能在事务块内执行，刷新走引擎的 AUTOCOMMIT 连接。
- [`reports/page.tsx`](apps/web/src/app/(app)/reports/page.tsx)：月份用原生 `type="month"` 换算月首/月末；刷新失败或 no-op 时原样展示后端说明，不静默成功。
- [`audit_triggers.py`](apps/api/app/db/audit_triggers.py)：触发器 DDL 单一来源，迁移与 pytest 引导共用；`jobs` 只在 `status` 变化时留痕，避免调度轮询写爆审计表。
- 审计的 `hashed_password` 在 PG 用 `to_jsonb(...) - 'hashed_password'` 剔除，SQLite 触发器只挑选白名单列。
- [`dashboard/page.tsx`](apps/web/src/app/(app)/dashboard/page.tsx)：看板用 Tailwind 自绘柱状趋势，未引入 ECharts（首屏预算优先，偏差已登记在开发计划 D39）。
- [`admin/audit/page.tsx`](apps/web/src/app/(app)/admin/audit/page.tsx)：变更摘要只展示前 3 个变化字段，`delete` 只显示被删记录标识。
- [`bench_queries.py`](apps/api/scripts/bench_queries.py)：临时 SQLite 造 1 万作业 + 1 万流水，对 6 条读路径跑 p50/p95/max，p95 超 200ms 即非零退出（可作为 CI 基线）。
- 未在本机验证：PG 物化视图路径与 PG 触发器 `app.user_id` 链路（Docker 未运行）；SQLite 兜底路径分别有 5 条 / 4 条用例覆盖；压测数字同样来自 SQLite。

---

## 5. 快速开始

```bash
make up        # 生成 .env → docker compose up -d --build
make migrate   # 应用数据库迁移（容器启动时也会自动执行）
make seed      # 创建演示账号
```

> 构建镜像时若 npm / PyPI 拉取慢或被墙，可在 `.env` 覆盖构建源（默认指向官方源，仓库保持可移植）：
> `NPM_REGISTRY=https://registry.npmmirror.com`、`PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple`
> （Docker 拉基础镜像慢可另在 `~/.docker/daemon.json` 配 `registry-mirrors`。）

访问：

| 入口 | 地址 |
| --- | --- |
| 前端 | http://localhost |
| API 文档 | http://localhost/docs |
| OpenAPI | http://localhost/openapi.json |
| 健康检查 | http://localhost/health · /health/ready |

演示账号（来自 `.env.example`）：

| 角色 | 账号 | 密码 |
| --- | --- | --- |
| admin | `admin@hpc.local` / `admin` | `admin12345` |
| user | `user@hpc.local` / `user` | `user12345` |

> 数据库 / Redis 端口（5432 / 6379）与 API（8000）、Web（3000）均已映射到宿主机，便于本地调试。

### 上线检查清单

1. `.env`：改 `POSTGRES_PASSWORD`、`JWT_SECRET_KEY`、`FIRST_ADMIN_PASSWORD`，不要把 `.env.example` 的值带上线
2. `make up`：现在默认包含 `worker`（ARQ 调度 + 每小时物化视图刷新），少了它作业会永远停在 queued
3. `make migrate` → `make seed`，确认 `/health/ready` 的 db / redis 均为 ok
4. admin 登录 → 建资源组（自动带配额）→ 注册节点 → 成员入组
5. 提交一个作业，确认 2s 内进入 running（worker 在轮询）
6. 开两个浏览器对照 `/jobs`，确认状态变更 ≤2s 刷新（D28 验收项）
7. `/reports` 有月结数据、`/admin/audit` 有留痕（改一次节点配额即可看到）
8. HTTPS：把 `deploy/Caddyfile` 的 `:80` 改成你的域名（Caddy 会自动申请证书），并在 compose 中放开 443
9. 备份：`pgdata` / `redisdata` 两个 volume 纳入备份策略
10. 压测基线：`cd apps/api && python scripts/bench_queries.py`，与 `docs/metrics.md` 的 p95 对照

### 本地开发（不用 Docker）

> **最省事的演示方式**：`cd apps/api && python scripts/dev_stack.py --reset` —— SQLite + fakeredis + 进程内调度循环，自动建演示账号与一台 8 卡节点；再 `cd apps/web && npm run dev` 即可用两个浏览器验收 SSE。

推荐做法：**基础设施仍用 Docker，后端与前端在本机手动跑** —— 依赖版本与生产一致，前端又有热更新。

> 手动起之前必须先腾端口：容器版全栈会占用 8000 / 3000 / 80。

```powershell
# 0) 只保留基础设施，释放 8000 / 3000 / 80
docker compose stop api web caddy
docker compose up -d postgres redis

# 1) 后端（新开一个终端）
cd apps/api
python -m venv .venv
.\.venv\Scripts\Activate.ps1     # 被执行策略拦则先跑 Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
pip install -e ".[dev]"
alembic upgrade head             # 幂等：已到 head 会提示 already up to date
python -m app.initial_data       # 幂等：重复执行不会重复建账号
uvicorn app.main:app --reload --port 8000

# 2) 前端（再开一个终端）
cd apps/web
npm install
Copy-Item .env.local.example .env.local
npm run dev                      # :3000；/api/** 由 next.config.mjs 的 rewrite 转发到 :8000
```

> **SSE 必须直连后端**：`npm run dev` 的 `/api` rewrite 会缓冲流式响应（实测 10s 内收不到任何事件），所以 `.env.local` 里的 `NEXT_PUBLIC_SSE_BASE_URL=http://localhost:8000` 让作业状态流绕过代理直连 API；后端 CORS 默认已允许 `http://localhost:3000`。容器栈里留空即可（Caddy 在 Next 之前转发 `/api`）。

访问 <http://localhost:3000>（手动跑时**不需要** Caddy）；API 文档在 <http://localhost:8000/docs>。

> 不想激活 venv 的话，把上面的 `pip` / `alembic` / `python` / `uvicorn` 换成 `.\.venv\Scripts\python.exe -m <命令>` 即可。

**注意事项**

| 事项 | 说明 |
| --- | --- |
| `.env` 的查找位置 | [`config.py`](apps/api/app/core/config.py) 的 `env_file=".env"` 相对**运行目录**解析。在 `apps/api` 下运行且该目录无 `.env` 时全用代码默认值（`hpc/hpc/hpc@localhost:5432`、`redis://localhost:6379/0`），恰好与 Docker 起的基础设施一致，可直接跑。要沿用仓库根 `.env` 的自定义值：`Copy-Item ..\..\.env .env`。 |
| JWT 密钥不一致 | 本地与容器两条路 `JWT_SECRET_KEY` 不同时，切换后旧 token 立即失效（401），属预期而非缺陷。 |
| 端口冲突 | 不先 `stop` 会报 `[Errno 10048]`。若想与容器并存：后端换 `--port 8001`，并把 `apps/web/.env.local` 的 `API_PROXY_TARGET` 改为 `http://localhost:8001`。 |
| Python 版本 | `requires-python>=3.11`；若 `pip install` 报缺 wheel 或需要编译，改用 3.12 建 venv。 |

---

## 6. 接口一览（`/api/v1`）

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| POST | `/auth/login` | 匿名 | 登录，**限流**；返回 access + refresh |
| POST | `/auth/refresh` | 匿名 | 刷新令牌（**轮换**，旧 refresh 立即失效） |
| POST | `/auth/logout` | 登录 | 登出，access/refresh 的 `jti` 进入黑名单 |
| GET | `/auth/me` | 登录 | 当前用户资料（含角色） |
| GET | `/users` | admin | 用户列表 |
| POST | `/users` | admin | 创建用户 |
| GET / PATCH | `/users/{id}` | admin | 查询 / 更新用户 |
| GET | `/nodes` · `/nodes/{id}` | 登录 | 节点列表 / 详情（只读资源视图，含 `gpu_free`） |
| POST / PATCH / DELETE | `/nodes` · `/nodes/{id}` | admin | 节点增删改（含上下线 / draining） |
| GET | `/quotas/me` | 登录 | 我所属各组的配额余量 |
| GET | `/quotas` | admin | 全部组配额列表（管理页） |
| GET / PATCH | `/quotas/{group_id}` | admin | 查询 / 调整组配额 |
| POST | `/jobs` | 登录 | 提交作业（校验 + 配额预扣 + 入队，201） |
| GET | `/jobs` | 登录 | 作业列表（分页 + 状态/时间筛选；user 仅自己、admin 全部） |
| GET | `/jobs/{id}` | 本人/admin | 作业详情（资源/起止/消耗卡时 + mock 日志） |
| GET | `/jobs/stream` | 登录 | SSE 状态推送（`job.updated`；非 admin 仅自己的作业） |
| POST | `/jobs/{id}/cancel` | 本人/admin | 取消作业（终态 409，返还预扣与节点卡） |
| GET | `/usage/me` | 登录 | 我的卡时明细（`since`/`until`，净额对账） |
| GET | `/usage/groups/{group_id}` | admin | 组内成员用量排行（净卡时降序） |
| GET | `/health` · `/health/ready` | 匿名 | 存活 / 就绪（检查 PG + Redis） |
| POST | `/alerts` | 登录 | 记录一个告警（201） |
| POST | `/diagnosis` | 登录 | 开案（201，pending）；重复开案 409 |
| GET | `/diagnosis` | 登录 | 工单列表（状态筛选 + 分页，扁平告警摘要） |
| GET | `/diagnosis/eval` | 登录 | 跑 20 case harness（`mode=scripted\|deepseek`；`merge_reviews=true` 则输出 `reviewed_summary`） |
| GET | `/diagnosis/{run_id}` | 登录 | 工单详情（证据链按 `seq` 排序） |
| GET | `/diagnosis/{run_id}/stream` | 登录 | SSE 流式执行（pending run 才调模型，终态回放） |
| PUT | `/diagnosis/{run_id}/review` | 登录 | 人工复核（UNIQUE run_id 覆盖；`wrong` 必须给 `corrected_cause`，否则 422） |
| GET | `/diagnosis/{run_id}/review` | 登录 | 回查当前复核（未提交返回 `null`） |

限流与黑名单的手工复现脚本：

```bash
# 1) 限流：前 5 次 401，第 6 次 429
for i in $(seq 1 6); do
  curl -s -o /dev/null -w "%{http_code}\n" -X POST http://localhost/api/v1/auth/login \
    -H 'Content-Type: application/json' \
    -d '{"username":"admin@hpc.local","password":"wrong"}'
done

# 2) 登出后旧 token 立即失效
TOKEN=$(curl -s -X POST http://localhost/api/v1/auth/login -H 'Content-Type: application/json' \
  -d '{"username":"admin@hpc.local","password":"admin12345"}' | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")
curl -s -o /dev/null -w "me=%{http_code}\n" http://localhost/api/v1/auth/me -H "Authorization: Bearer $TOKEN"
curl -s -o /dev/null -w "logout=%{http_code}\n" -X POST http://localhost/api/v1/auth/logout -H "Authorization: Bearer $TOKEN"
curl -s -o /dev/null -w "me_after_logout=%{http_code}\n" http://localhost/api/v1/auth/me -H "Authorization: Bearer $TOKEN"
```

---

## 7. 埋点话术（评审要点）

**1. 为什么登录限流用「滑动窗口」而不是令牌桶？**

- 固定窗口计数器（`INCR` + `EXPIRE`）在窗口边界可被"2 倍超额"打穿：59s 打满、61s 再打满。
- 滑动窗口用 Redis **有序集合**存储每次命中（member 唯一、score=毫秒时间戳）：每次先 `ZREMRANGEBYSCORE` 清掉窗口外的成员，再 `ZCARD` 计数，因此"窗口"是连续滑动的，计数语义始终是"最近 N 秒内的命中数"。
- 整个"清理 → 计数 → 判定 → 写入"封装为一段 **Lua 脚本**（`core/rate_limit.py`），由 Redis 单线程原子执行，多副本并发下不会出现读改写竞争。
- 与令牌桶的取舍：滑动窗口**精确**、可解释，内存与请求数成正比（仅登录这种低频场景完全可接受）；令牌桶 O(1) 内存、允许受控突发，适合 QPS 极高的限流。登录限流更看重"精确与可解释"，故选滑动窗口。

**2. JWT 黑名单为什么放 Redis，而不是数据库？**

- JWT 本身无状态、无法"撤回"，登出/踢下线只能靠外部记录，属于典型的**短生命周期、高频读**数据。
- 用 Redis 的 `SETEX`，**TTL = 令牌剩余有效期**（`exp - now`）：令牌自然过期时黑名单键也自动过期，**无需任何清理任务**，也不会无限增长。
- 校验发生在每个受保护请求的鉴权阶段（`deps/auth.py` 的 `get_token_payload`），要求 O(1) 低延迟 —— Redis 天然合适；放关系库则每次请求都多一次 DB 往返，且要自己写清理逻辑。
- 生产上可进一步：Redis 集群/主从保证可用性，键加前缀 `jwt:blacklist:` 便于观测与批量排查。

**3. RBAC 如何落地？**

- 令牌里带 `roles` 声明便于前端展示，但**服务端以数据库为准**鉴权（`require_roles("admin")` 依赖会重新加载用户的角色），避免角色变更后旧令牌仍越权。
- 角色为多对多（`users ↔ roles`），依赖注入返回的用户对象以 `lazy="selectin"` 预加载角色，避免异步会话下的隐式 IO。

**4. 安全细节**

- 密码 bcrypt 加盐哈希，`bcrypt_rounds` 可配置（测试降到 4 提速，生产 12）。
- 登录时对不存在的用户也执行一次哈希校验，**抹平响应时间差**，降低账号枚举风险。
- refresh token **一次性轮换**：刷新时先把旧 `jti` 拉黑，再签发新对，被盗刷新令牌最多只能用一次。

---

## 8. 常用命令与 CI

```bash
make help                       # 列出全部目标
make up / down / logs / ps      # 编排
make migrate / makemigration m="..." / seed
make test / lint / fmt          # 质量保障
make fe-test / fe-e2e           # 前端单测（vitest）/ 端到端（playwright）
make gen-api                    # 从 OpenAPI 重新生成前端类型
make fe-dev / api-dev           # 分别起前端 / 后端
```

调度层 demo（默认自建 SQLite 库，不需要 PG/Redis）：

```powershell
cd apps/api
.\.venv\Scripts\python.exe scripts\demo_scheduler.py --compare   # 100 作业，FIFO vs Priority
```

CI（`.github/workflows/ci.yml`）：后端 `ruff check` + `ruff format --check` + `pytest`；前端 `next lint` + `next build`；另校验 `docker compose config`。

---

## 9. 后续：项目②

同一 monorepo 内继续开发「集群故障诊断 Agent」（LangGraph + 并行多案 + 复核回流），复用本项目 JWT / SSE / 前端组件。

- 需求：[项目②需求文档](docs/项目②需求文档_集群故障诊断Agent.md)
- 计划：[项目②开发计划](docs/项目②开发计划_集群故障诊断Agent.md)（D41–D65）
- 进度：**M5 诊断骨架 + 20 剧本 + 5 陷阱 ✅ → M6 真实模型 d61-v3 85% 命中 ✅ → M7 并行多案 3.4 倍 + 关联分析（switch_flap conf 0.9）+ 复核回流 + eval 合并（d62-v4 真实模型 16/20 = 80%）✅** —— 共 11 commits on main（9907408 → 810c7c1）。详情见 `docs/metrics.md` §2.13 / §2.15–2.17

---

## 10. 后续：项目③

同一 monorepo 内新增 `apps/assistant-web`（Vue 3 + Vite）——「超算中心智能助手前端」。

- 需求：[项目③需求文档](docs/项目③需求文档_超算中心智能助手前端.md)
- 计划：[项目③开发计划](docs/项目③开发计划_超算中心智能助手前端.md)（D1–D22）
- 进度：**M0–M3 已交付**（D1–D22）：Vue 3 + Vite 骨架、SSE 流式与中断、localStorage 会话、真实后端（5 表 + migration 0011 + SSE/会话/工单/知识库 API）、admin 知识库与工单页、指标接口、Docker compose service
- 验证现状：后端 `pytest` **305 passed / 93.84%**、`ruff` 全过；前端 `vue-tsc` 绿、Vitest **21 条**、build 主包 137 kB（gzip 53 kB）；`docker compose config -q` 通过；迁移 0001–0012 在 SQLite 双向可用
- 真实后端鉴权：聊天请求自动附带 localStorage 的 JWT（`hpc_assistant_token`，兼容 admin 页的 `hpc_admin_token`）；登录页尚未实现，演示时先用项目①的登录接口换 token 再写入 localStorage
- 指标口径：拒答率 0.25、引用覆盖率 0.50、首字延迟 p50/p95 200/400ms 来自受控数据（4 轮 / 3 引用 / 1 工单），详见 [metrics §2.13](docs/metrics.md)；真实流量分位与日均会话数待测
- 待人工复核：登录 → 会话 → 流式 → 引用 → 工单的浏览器全链路；`make up` 起完整栈需 Docker daemon
- 内置 mock SSE 中间件，`make assistant-dev` 即可启动独立演示，无需后端
