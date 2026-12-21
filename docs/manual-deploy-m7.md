# M7 手动部署 & 验收指南

> 目标：在本地 macOS 上把「集群故障诊断 Agent」M7（D62 关联分析 + D63 复核回流）跑起来，按清单验收。
> 
> 数据库策略（先讲清楚）：
> 
> | 场景 | 数据库 | 为什么 |
> |---|---|---|
> | **生产 / docker-compose** | **PostgreSQL + Redis** | `config.py` 默认 postgres，没设 DATABASE_URL 自动拼 asyncpg URL |
> | **pytest 单元测试** | SQLite :memory:（conftest 强制覆盖） | 隔离、快、无依赖，不代表生产 |
> | **demo 脚本** | SQLite file（脚本自行设 DATABASE_URL） | standalone，不代表生产 |
> 
> **本文档所有"部署验收"均用 PostgreSQL**；SQLite 只是 pytest 的测试隔离层。

---

## 0. 前置检查

```bash
# 核心工具
python3 --version        # 3.12+
uv --version             # 0.5+
docker --version         # 模式 B 需要
docker compose version   # 模式 B 需要

# 本机 PostgreSQL（brew 装的就够）
psql --version           # 需要 16+，本机已装 17.12
redis-cli --version      # 可选；没装用 docker 起一个 redis:7-alpine 也行
```

没装的：`brew install uv postgresql@17 redis`；Postgres 装完要先建库：

```bash
brew services start postgresql@17   # 启动服务
createdb hpc                         # 建一个空库（默认 postgres 用户，本机不需要密码）
# 如果要密码: createuser -P hpc && createdb -O hpc hpc
```

---

## 模式 A · 后端轻量（15 分钟）

只启 **本地 Postgres + Redis**，API 用 `uvicorn --reload` 直跑（不 build Docker，不起前端和 Caddy）。

适合：验收后端逻辑、D62 correlation、D63 review API、真实模型评估。

### A1. 装依赖 + 建 .env

```bash
cd /Users/lihuixin/LHX/2026/workspace/hpc-platform/apps/api

# sync 依赖（建 .venv）
uv sync

# 写 .env.local——用本地 Postgres（config.py 读取）
cat > .env.local <<'EOF'
# 空字符串 = 使用 config.py 默认值（postgresql+asyncpg://hpc:hpc@localhost:5432/hpc）
# 如果没改本机 postgres 的默认用户: postgres/hpc，下面密码改成 postgres
DATABASE_URL=postgresql+asyncpg://postgres:@localhost:5432/hpc
REDIS_URL=redis://localhost:6379/0

JWT_SECRET_KEY=dev-only-key-not-for-prod
ENV=development
DEBUG=true
BCRYPT_ROUNDS=4

# 评审账号（initial_data.py 会 seed）
FIRST_ADMIN_EMAIL=admin@hpc.local
FIRST_ADMIN_USERNAME=admin
FIRST_ADMIN_PASSWORD=admin12345
EOF
```

### A2. Redis 起不来？可选方案

```bash
# 方案 1: 本机 brew 装了就直接用
brew services start redis
redis-cli ping    # PONG

# 方案 2: 用 docker 只起一个 redis（不影响其他）
docker run -d --name hpc-redis -p 6379:6379 redis:7-alpine redis-server --appendonly yes

# 忘了 REDIS_URL 也不致命——config.py 默认 redis://localhost:6379/0
```

### A3. 迁移 + seed

```bash
cd /Users/lihuixin/LHX/2026/workspace/hpc-platform/apps/api

# 1. 迁移到最新（0012_assistant_latency）
uv run alembic upgrade head
# 看到 Running upgrade 0009_diagnosis -> 0010_telemetry 之类的就是成功

# 2. seed 账号（admin + user + 默认组）
uv run python -m app.initial_data

# 3. seed 故障诊断数据（必须按这个顺序）
uv run python -m app.diagnosis.data.mock      # 50 node + 10 rack + 200 历史 run
uv run python -m app.diagnosis.data.scripts   # 20 eval case + 220 alerts
uv run python -m app.diagnosis.data.runbooks  # 8 篇 runbook
```

三条 diagnosis seed 都是幂等的——跑两次不会重复插入。

### A4. 启动 API

```bash
cd /Users/lihuixin/LHX/2026/workspace/hpc-platform/apps/api
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
# 另开一个终端验收
```

### A5. 验收清单（模式 A）

#### ✅ A5-1. 健康检查 + Swagger

```bash
# 健康检查（health_router 不挂 /api/v1 前缀，直接 /health）
curl http://localhost:8000/health
# 期望: {"status":"ok","app":"HPC Platform API",...}

# readiness 检查（会 ping Postgres + Redis）
curl http://localhost:8000/health/ready
# 期望: {"status":"ok","checks":{"postgres":true,"redis":true}}

# Swagger UI 浏览器打开
open http://localhost:8000/docs
# 期望: 能看到 /diagnosis/* /auth/* /alerts/* 全部端点

# OpenAPI schema 里有 D63 新加的 review 端点
curl -s http://localhost:8000/openapi.json | jq '.paths | keys | map(select(.|contains("review")))'
# 期望: ["/api/v1/diagnosis/{run_id}/review"]
```

#### ✅ A5-2. 登录拿 Token

```bash
TOKEN=$(curl -s http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin@hpc.local","password":"admin12345"}' | jq -r '.access_token')
echo "TOKEN=$TOKEN"
# 不是空值就对
```

#### ✅ A5-3. 开告警 + 诊断 + 流式跑完

```bash
# 1. POST 一条 sw-02 交换机告警（对应 switch_partition eval case）
ALERT_ID=$(curl -s -X POST http://localhost:8000/api/v1/alerts \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"script_key":"switch_partition","severity":"critical","summary":"sw-02 5 节点失联"}' \
  | jq -r '.id')
echo "ALERT_ID=$ALERT_ID"

# 2. 开 diagnosis run
RUN_ID=$(curl -s -X POST http://localhost:8000/api/v1/diagnosis \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d "{\"alert_id\":$ALERT_ID}" | jq -r '.id')
echo "RUN_ID=$RUN_ID"

# 3. 流式跑完（会执行 graph、persist steps）
curl -N http://localhost:8000/api/v1/diagnosis/$RUN_ID/stream \
  -H "Authorization: Bearer $TOKEN" 2>&1 | head -60
# 期望: 看到 data: {"phase":"plan"...} → ...phase":"conclude"...
```

#### ✅ A5-4. 查诊断结果

```bash
curl -s http://localhost:8000/api/v1/diagnosis/$RUN_ID \
  -H "Authorization: Bearer $TOKEN" | jq '{status, root_cause, confidence, iterations, tokens, steps: (.steps|length)}'
# 期望: status = succeeded/degraded，root_cause 有值
```

#### ✅ A5-5. D63 复核回流 PUT + GET

```bash
# 提交 verdict=correct
curl -s -X PUT http://localhost:8000/api/v1/diagnosis/$RUN_ID/review \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"verdict":"correct"}' | jq
# 期望: {"id":..., "run_id":..., "verdict":"correct", "corrected_cause":null, ...}

# 同一 run_id 二次提交 wrong（UNIQUE 约束 → overwrite，不是重复）
curl -s -X PUT http://localhost:8000/api/v1/diagnosis/$RUN_ID/review \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"verdict":"wrong","corrected_cause":"ib 链路抖动，不是 switch"}' | jq
# 期望: 同一个 id 值，verdict 改成 wrong

# GET 读回
curl -s http://localhost:8000/api/v1/diagnosis/$RUN_ID/review \
  -H "Authorization: Bearer $TOKEN" | jq
```

#### ✅ A5-6. 边界校验

```bash
# verdict=wrong 缺 corrected_cause → 422
curl -s -o /dev/null -w "%{http_code}" -X PUT http://localhost:8000/api/v1/diagnosis/$RUN_ID/review \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"verdict":"wrong"}'
# 期望: 422

# verdict=correct 可以空 → 200
curl -s -o /dev/null -w "%{http_code}" -X PUT http://localhost:8000/api/v1/diagnosis/$RUN_ID/review \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"verdict":"correct"}'
# 期望: 200

# GET 一个没 review 过的 run → null（不是 404）
NEW_RUN=$(curl -s -X POST http://localhost:8000/api/v1/diagnosis \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d "{\"alert_id\":$ALERT_ID}" | jq -r '.id')
curl -s http://localhost:8000/api/v1/diagnosis/$NEW_RUN/review \
  -H "Authorization: Bearer $TOKEN" | jq
# 期望: null
```

#### ✅ A5-7. 单元测试全绿（pytest 自动走 SQLite :memory: 隔离）

```bash
cd apps/api
uv run pytest tests/ -q
# 期望: 316 passed in ~24s（conftest 强制 SQLite :memory:，不影响生产验收）

uv run ruff check .
# 期望: All checks passed!
```

#### ✅ A5-8. D62 correlation 纯函数直接验证（不跑 API）

```bash
cd apps/api
# 5 个 sw-02 节点（gpu-006..010 → rack-02/sw-02）
uv run python -c "
from app.diagnosis.graph.batch import _correlate, _hostname_to_location

hostnames = [f'gpu-{n:03d}' for n in range(6, 11)]
results = [{'hostname': h, 'rack': _hostname_to_location(h)[0],
            'switch': _hostname_to_location(h)[1]} for h in hostnames]

corrs = _correlate(results)
for c in corrs:
    print(f\"  type={c['type']:16} target={c['target']:8} rack={c['rack']} conf={c['confidence']} why={c['why'][:60]}\")

assert len(corrs) == 1 and corrs[0]['type'] == 'switch_flap' and corrs[0]['target'] == 'sw-02'
print('✅ D62 switch_flap correlation OK')

# 2 同 sw 不够 threshold → node_independent
r2 = [{'hostname': h, 'rack': _hostname_to_location(h)[0], 'switch': _hostname_to_location(h)[1]}
      for h in ['gpu-001','gpu-002']]
assert [c['type'] for c in _correlate(r2)] == ['node_independent','node_independent']
print('✅ D62 边界阈值 OK')
"
```

---

## 模式 B · Docker 全栈（20 分钟）

完整形态：Postgres + Redis + FastAPI + Next.js + Caddy。localhost:80 = 前端 + API 同源。

适合：前端页面验收、浏览器端 SSE 体验。

### B1. 准备 .env

```bash
cd /Users/lihuixin/LHX/2026/workspace/hpc-platform

# 从模板生成
cp .env.example .env

# 关键值（按需改）
cat >> .env <<'EOF'
# Diagnosis 真实模型（模式 C 才需要，留空也能跑）
DEEPSEEK_API_KEY=<your-key-here>
# CORS
CORS_ORIGINS=["http://localhost:3000","http://localhost","http://localhost:80"]
EOF
```

> ⚠️ 容器内 service discovery 会覆盖 localhost 地址——`docker-compose.yml` 里 `DATABASE_URL` 固定用 `postgres` host、`REDIS_URL` 固定用 `redis` host，不需要在 `.env` 里改。

### B2. 启动全栈

```bash
cd /Users/lihuixin/LHX/2026/workspace/hpc-platform

make up         # docker compose up -d --build
# 或手动: docker compose up -d --build

# 等所有服务 healthy（api 容器会自动 alembic upgrade head）
make ps
# 期望: postgres/redis/api/worker/web/caddy 全部 Up 或 healthy

# 看 api 日志确认迁移跑了
make logs -f api     # Ctrl-C 退出
```

### B3. seed（容器外跑，用容器暴露的端口）

```bash
cd apps/api

# 用容器 postgres（5432 已映射到 localhost）
DATABASE_URL=postgresql+asyncpg://hpc:hpc@localhost:5432/hpc \
  uv run python -m app.initial_data
DATABASE_URL=postgresql+asyncpg://hpc:hpc@localhost:5432/hpc \
  uv run python -m app.diagnosis.data.mock
DATABASE_URL=postgresql+asyncpg://hpc:hpc@localhost:5432/hpc \
  uv run python -m app.diagnosis.data.scripts
DATABASE_URL=postgresql+asyncpg://hpc:hpc@localhost:5432/hpc \
  uv run python -m app.diagnosis.data.runbooks
```

> 嫌麻烦？直接 `make api-shell` 进容器，里面 `python -m app.initial_data` 也能跑（容器内 DATABASE_URL 已设好）。

### B4. 验收清单（模式 B）

#### ✅ B4-1. 同源代理 OK（Caddy）

```bash
curl http://localhost:80/api/v1/health
# 期望: {"status":"ok",...}

open http://localhost:80/docs
# 期望: FastAPI Swagger
```

#### ✅ B4-2. 前端页面

| 页面 | URL | 验收点 |
|---|---|---|
| 登录 | http://localhost:80/login | admin@hpc.local / admin12345 |
| 列表 | http://localhost:80/diagnosis | 20 条 seeded 记录 |
| 详情 | http://localhost:80/diagnosis/{id} | root_cause + evidence chain |
| 健康 | http://localhost:80/health | OK |

#### ✅ B4-3. A5-2 ~ A5-6 所有 API 验收项

模式 A 的 curl 命令全部复用，只把 host 从 `localhost:8000` 换成 `localhost:80`（Caddy 代理到 api 容器）。

---

## 模式 C · 真实模型评估（10 分钟）

有 API key 时复跑 M6 的 20 case benchmark。**用 Postgres（模式 A 已起）**。

```bash
cd /Users/lihuixin/LHX/2026/workspace/hpc-platform/apps/api

# 先确保 seed 跑过（模式 A3 已做过就跳过）

# 真实模型评估（用 config.py 默认的 Postgres，显式给 API key）
DEEPSEEK_API_KEY=<your-key-here> \
uv run python scripts/eval_diagnosis.py \
  --mode deepseek --model chat --out /tmp/eval.json
```

期望输出（**D61-v3 验收基线**）：

```
hits     17/20 (85%)
traps    5/5 caught
succ     19  degraded 0  fail 1
p95      10.5s
```

> 历史对比：v2=25%, **v3=85%（验收）**, v4=75%（已回滚）。当前 `graph.py PROMPT_VERSION = "d61-v3"`。

---

## 常见问题排障

| 症状 | 根因 | 解法 |
|---|---|---|
| `connection refused` 连不上 Postgres | 本地 Postgres 没起或密码不对 | `brew services start postgresql@17`；检查 `.env.local` 的 DATABASE_URL 用户名密码 |
| docker-compose api 容器启动失败 | alembic 找不到 postgres | `docker compose logs api`；等 postgres healthy 后 `make restart` |
| `DEEPSEEK_API_KEY` 不生效 | config.py 字段是小写 s | 确认 `.env` 写的是 `DEEPSEEK_API_KEY=...`（无引号） |
| Caddy 502 on /docs | FastAPI 还没 ready | `make logs -f api` 等看到 `Uvicorn running on 0.0.0.0:8000` |
| seed 报错 `node_ids[hostname] KeyError` | mock 机队没 seed | 严格按 mock → scripts → runbooks 顺序 |
| `/diagnosis/{id}/stream` 挂起 | api key 设了但 LLM 调用超时 | 看 api 容器日志；没设 api key 时会降级到 degraded 状态但仍返回 |
| pytest 里 SQLAlchemy async 锁冲突 | SQLite :memory: 被并发访问 | conftest 已用 StaticPool + check_same_thread=false，正常不会 |

## 清理 & 重置

```bash
# 模式 A（只清 Postgres 数据）
psql -h localhost -U postgres -c "DROP DATABASE IF EXISTS hpc; CREATE DATABASE hpc;"
# 然后重新跑 A3 的 4 条 seed

# 模式 B 全清（含 Postgres volume + Redis volume）
cd /Users/lihuixin/LHX/2026/workspace/hpc-platform
docker compose down -v
# 然后 make up 重来

# 清 node 构建缓存
rm -rf apps/web/.next apps/web/node_modules apps/assistant-web/node_modules
```

## 验收 Checklist 总览

- [x] `uv run pytest tests/ -q` → **316 passed**（pytest 自动 SQLite :memory:）
- [x] `uv run ruff check .` → **All checks passed**
- [ ] `uv run alembic upgrade head` → 迁移跑完
- [ ] `python -m app.diagnosis.data.mock + scripts + runbooks` → 三次 seed OK
- [ ] `curl /api/v1/health` → status ok
- [ ] `curl POST /api/v1/alerts + /diagnosis` → 告警入队、run 创建
- [ ] `curl GET /api/v1/diagnosis/{id}/stream` → SSE 帧正常（plan → investigate → conclude）
- [ ] `curl GET /api/v1/diagnosis/{id}` → root_cause 有值
- [ ] `curl PUT /api/v1/diagnosis/{id}/review verdict=correct` → 200
- [ ] `curl PUT same run_id verdict=wrong + corrected_cause` → 200、同一 id（overwrite）
- [ ] `curl PUT verdict=wrong 无 corrected_cause` → **422**
- [ ] `curl GET /api/v1/diagnosis/{id}/review` → 读回刚才的 verdict / 新 run 返回 null
- [ ] `_correlate(['gpu-006'..'gpu-010'])` → **switch_flap target=sw-02 conf≥0.85**
- [ ] `_correlate(['gpu-001','gpu-002'])` → 2 node_independent（阈值边界）
- [ ] 真实模型 eval → **17/20 (85%) hits, 5/5 traps**（模式 C，可选）
- [ ] 前端登录 + diagnosis 列表 + 详情页渲染（模式 B，可选）
