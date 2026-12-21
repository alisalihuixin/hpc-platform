# 项目②技术实现 · 集群故障诊断 Agent

> 这份文档聚焦项目②的技术实现：LangGraph 图结构、工具层、护栏机制、评估管线、批量并行 Supervisor、数据模型。业务需求见 [需求文档](项目②需求文档_集群故障诊断Agent.md)；逐日进度见 [开发计划](项目②开发计划_集群故障诊断Agent.md)；实测数字见 [metrics](metrics.md)。

---

## 1. 定位与边界

**做什么**：当集群发生告警时（ECC 卡异常、交换机端口 flap、调度失败风暴、调度延迟突增），LangGraph Agent 独立执行：计划 → 调工具取证据 → 观察 → 再计划 → 反思证据是否充分 → 输出根因报告（必须引用真实 `evidence_id`）。整个过程落库 + 流式推送 SSE。

**不做什么**：
- 不自动执行修复动作（只有诊断，`execute_fix` 故意不给模型，安全边界）
- 不接真实监控系统（数据全为固定种子 mock 机队）
- 不做告警聚合 / 抑制（告警由外部系统触发）
- 真实模型二跑验收还没做（D60 待 API key）

---

## 2. 技术栈

| 层 | 选型 | 说明 |
|---|---|---|
| 图编排 | LangGraph | 原生循环 / 分支 / 步数上限；节点函数可独立测试 |
| 语言模型 | DeepSeek（chat + reasoner） | 接入封装在 `core/llm.py`，含熔断 / 重试 / JSON Mode |
| 调用层 | 自研 `core/llm.py` | `ForcedModelCompleter` 支持同图双跑（chat vs reasoner） |
| 预算 | `diagnosis/budget.py` | 40k token 上限，越限只降级一次 |
| 证据约束 | 强制 `evidence_id` 引用 | 空引用或未知 id → `report:` 失败，不出结论 |
| 可观测 | Langfuse（可选） | 配置驱动，未配置即 no-op |
| 批量并行 | LangGraph Supervisor + Send | 多案独立 session，join 汇总 |
| 前端 | Next.js 14 | `/diagnosis` 列表 + `/diagnosis/[id]` 时间线与报告 |

---

## 3. 架构总览

```
┌──────────────────────────────────────────────────────────┐
│                    diagnosis/graph/                        │
│                                                           │
│  graph.py      图定义 + 护栏常量                          │
│  report.py     reflect + report 逻辑（证据引用校验）        │
│  batch.py      Supervisor 并行多案                        │
│                                                           │
└───────┬──────────────────────────────────────────────────┘
        │ 被 services 调用
        ▼
┌──────────────────────────────────────────────────────────┐
│ services/diagnosis_service.py   开案 + 单案诊断入口        │
│ services/diagnosis_stream.py   流式落库 + SSE 推送         │
│                                                           │
│ core/llm.py       LLM 调用层（JSON Mode / 熔断 / 重试）    │
│ diagnosis/budget.py  Token 预算                            │
│ diagnosis/tools/  5 个只读工具（node / metrics / logs …） │
│ diagnosis/data/   mock 机队 + 20 剧本 + 真值               │
│ diagnosis/eval/   评估管线（scripted + deepseek）          │
└──────────────────────────────────────────────────────────┘
        │
        ▼
┌──────────────────────────────────────────────────────────┐
│  数据库：diagnosis_runs / diagnosis_steps / alerts / ...   │
│  Redis Pub/Sub → SSE（与项目①复用同一频道的独立前缀）        │
└──────────────────────────────────────────────────────────┘
```

### 图结构（`diagnosis/graph/graph.py`）

```
plan ── has tool? ──▶ call_tool ──▶ observe ──▶ plan
  │                                                  │
  └─ done ─▶ reflect ── 充分 ──▶ report ──▶ END
                 └─ 不足 ──▶ plan（回环）

任一护栏触发 ──▶ fallback（0 置信度规则报告）──▶ END
```

| 节点 | 输入 | 输出 | 关键约束 |
|---|---|---|---|
| plan | state（历史证据 + 剩余预算） | `{"action": "call_tool"|"done"|"quit"|...}` + tool 参数 | 不得请求 `execute_fix` |
| call_tool | tool_name + args | `{"tool_result": {...}}` | 工具 + 参数去重（同一 tool+args 第二次不再执行） |
| observe | tool_result | 标准化 evidence 条目（`evidence_id`, `content`, `latency_ms`） | — |
| reflect | 全部 evidence | `{"ready": bool, "missing": [...]}` | 第 7 次起只允许收尾，仍请求工具 → 降级 |
| report | evidence + alert | `{"root_cause": ..., "suggestion": ..., "evidence_refs": [...]}` | **必须引用真实存在的 `evidence_id`** |

---

## 4. 护栏机制（防死循环 / 防烧钱）

四道护栏，任一触发都终止并降级：

| 护栏 | 常量 | 触发条件 | 降级行为 |
|---|---|---|---|
| 最大迭代次数 | `MAX_ITERATIONS = 6` | 第 7 次起只允许收尾（report / quit） | 仍请求工具 → fallback（0 置信度规则报告，列出已取证据） |
| 递归上限 | `recursion_limit = 26` | LangGraph 运行时强制 | 图运行时抛 `RecursionError` → 外层 catch → fallback |
| 工具参数去重 | — | 同一 `(tool_name, args_json)` 第二次不再执行 | 回 plan，增加 `skipped_duplicate` 标记 |
| Token 预算 | 40k | `diagnosis/budget.py` charge 累计越限 | 只降级一次（防止降级过程再次越限），已取证据全部引用 |

降级不是失败：run 仍有终态（`completed`），`confidence = 0.0`，report 列出「已取证据」和「缺失证据」，让管理员知道为什么没结论。

---

## 5. 数据模型（诊断域 7 表）

### 5.1 核心

**diagnosis_runs**（诊断主记录）

| 字段 | 说明 |
|---|---|
| alert_id | FK → alerts |
| status | pending / running / completed / failed |
| root_cause / suggestion / confidence | 报告产出（confidence ∈ [0,1]） |
| trace_id | Langfuse 深链（配置驱动，未配置即空） |
| prompt_version | 记录用的是哪版 prompt（契约测试用） |

**diagnosis_steps**（过程证据 + 时间线）

| 字段 | 说明 |
|---|---|
| run_id | FK → diagnosis_runs |
| seq | 步骤序号（回环时递增） |
| node | plan / call_tool / observe / reflect / report |
| tool_name / tool_args | call_tool 节点专有 |
| tool_result | observe 节点专有（JSON） |
| evidence_id | observe 产出（如 `E01`, `E02`） |
| latency_ms | 耗时 |
| budget_charged | 本次节点消耗的 token |

**diagnosis_reviews**（人工复核）

| 字段 | 说明 |
|---|---|
| run_id | |
| verdict | correct / partial / wrong |
| correction | 人工修正的根因 |
| reviewer | 操作人 |

**alerts**（告警）

| 字段 | 说明 |
|---|---|
| node_ids | 涉及的节点（JSON 数组） |
| summary | 告警摘要（自然语言） |
| kind | ecc_error / port_flap / queue_failure / scheduling_latency |
| status | open / diagnosing / resolved |

### 5.2 数据（评估用）

**runbooks**（排障手册）

- 8 本，按标签（多 token AND）与全文检索匹配
- 诊断过程中可能被工具检索出来作为 evidence

**eval_cases**（20 剧本 + 5 陷阱）

- 20 条告警 → 20 条真值（正确根因 + 正确工具）
- 5 个陷阱 case（第 7、12、17、18、20 条）— 测试 Agent 会不会被最显眼的误判带偏
- 数据来源固定种子，**二次 seed 为 no-op**

### 5.3 mock 机队

- 50 节点 / 360 GPU / 200 工单历史 / 600 step / 8 本 runbook / 20 剧本真值
- `diagnosis/data/mock.py` 覆盖 100%
- seed 幂等：固定 seed 两次执行逐行相同

---

## 6. API 清单（项目②）

| 资源 | 方法 | 路径 | auth | 说明 |
|---|---|---|---|---|
| 开案 | POST | `/api/v1/diagnosis/alerts` | user/admin | 创建告警（201） |
| 诊断 | POST | `/api/v1/diagnosis/runs` | user/admin | 开案 → 诊断（201），重复开案 409 |
| 诊断列表 | GET | `/api/v1/diagnosis/diagnosis` | user/admin | 状态筛选 + 分页 |
| 诊断详情 | GET | `/api/v1/diagnosis/diagnosis/{id}` | 本人/admin | run + 全部 evidence |
| 诊断流 | GET | `/api/v1/diagnosis/diagnosis/{id}/stream` | 本人/admin | SSE；每节点先写库再推帧 |

---

## 7. 关键实现

### 7.1 流式落库 + SSE

`services/diagnosis_stream.py::stream_diagnosis`：

```
async for event in graph.astream(...):
    step = async db.insert(diagnosis_steps)   # 落库
    await db.commit()
    yield format_sse("step", step)             # 推 SSE
# 图结束后
yield format_sse("run.finished", run)        # 终态帧
```

**一致性保证**：每帧对应的 step 已经在数据库里了。前端刷新页面 → 读库重放，不会看到「界面有但库没有」或反过来。

**终态回放**：`GET /diagnosis/{id}` 检测到 run 已 completed/failed → 不调用 LangGraph，直接从库重放 step 列表 → 立刻返回。避免重复花模型钱。

**断连处理**：`services/diagnosis_stream.py` 外层 try/except 捕获断连 → run 置 `failed` + 告警放回 `open`。下次刷新看到的是干净的终态，不是假 running。

### 7.2 强制 evidence_id 引用

`diagnosis/graph/report.py::validate_report`：

```python
async def validate_report(state):
    known_ids = {e['evidence_id'] for e in state['evidence']}
    for ref in state['report']['evidence_refs']:
        if ref not in known_ids:
            raise EvidenceRefError(f"Unknown evidence_id: {ref}")
    if not state['report']['evidence_refs']:
        raise EvidenceRefError("Report must cite at least one evidence")
```

契约测试锁定：空引用 → `report:` 节点直接 `return END`，不写结论。宁可无结论，不给编造的。

### 7.3 批量并行 Supervisor（D61）

```python
# diagnosis/graph/batch.py
supervisor = Supervisor(graph)
results = await supervisor.arun(alerts, max_parallel=10)
```

- `Send` 扇出：5 案 scripted（每次模型调用注入 50ms）串行 1609ms，批量 472ms —— **3.4× 加速**
- 每案独立 session：互不影响，单案 failed 只记 failed 不拖垮整批
- >10 案直接拒绝（防资源耗尽）
- 结果按 `alert_id` 排序

### 7.4 评估管线

`diagnosis/eval/runner.py`：

```
scripted 模式    → 固定 ForcedModelCompleter（同图每次调用返回预设值）
                   证明 harness 流程通，不代表模型质量
deepseek 模式   → 真实 DEEPSEEK_API_KEY，跑 20 case，输出 JSON 报告
compare 模式     → 同 case 双跑 chat vs reasoner，输出 delta
```

JSON 报告字段：命中率 / 陷阱命中率 / 平均工具数 / 平均 token / p95 / 每 case 详细 diff。

**首跑暴露的问题**：4/20 case 因「6 次工具后无法收尾」降级。修复：第 7 次起仍请求工具 → 直接 fallback，不再走 reflect→report 回环。

---

## 8. 部署

### 本地演示（无真实 LLM）

```bash
cd apps/api
# 方式 A：scripted harness 自检 20 case
uv run python -m diagnosis.eval.runner --mode scripted

# 方式 B：真实 API key 二跑（需要 DEEPSEEK_API_KEY）
export DEEPSEEK_API_KEY=sk-xxx
uv run python -m diagnosis.eval.runner --mode deepseek
```

### Docker compose

项目②和①共用同一套 api + postgres + redis 服务，单独前端。无额外 compose 配置。

### Langfuse

```bash
export LANGFUSE_HOST=https://selfhosted.langfuse.com
export LANGFUSE_PUBLIC_KEY=lfpk-xxx
export LANGFUSE_SECRET_KEY=lfsk-xxx
```

未配置时 `diagnosis/tracing.py` 降级为 no-op，`trace_id` 留空而不是造假 id。契约测试覆盖两种模式。

---

## 9. 测试策略

| 层级 | 手段 | 范围 | 数字 |
|---|---|---|---|
| mock 数据 | `test_diagnosis_mock.py` | 固定种子两次执行一致、幂等 | 通过 |
| 剧本证据链 | `test_diagnosis_evidence.py` | 20 剧本证据 100% 可取、56/56 工具调用 ok、4 多节点剧本同属一交换机/机架 | 20/20 |
| 工具层 | `test_diagnosis_tools.py` | 在线/离线节点、日志截断、not_found/invalid_args/timeout | 6 条用例，p95 7.0ms |
| LangGraph 图 | `test_diagnosis_graph.py` | 节点顺序、证据入 state、迭代计数、预算耗尽、护栏触发、降级逻辑 | 累计 24 条 |
| 流式落库 | `test_diagnosis_stream.py` | 6 节点先写库再推帧、终态回放、断连回收 | 8 条 |
| 评估 harness | `test_diagnosis_eval.py` | 20/20、陷阱 5/5、平均工具数 2.8、p95 40ms | 真实命中率待 API key |
| 批量并行 | `test_diagnosis_batch.py` | 5 案 3.4× 加速、单案异常隔离 | 5 条 |
| Langfuse 契约 | `test_diagnosis_tracing.py` | 未配置 → no-op；配置后 → 1 根 span + 每步子 span | 9 条 |
| API | `test_diagnosis_api.py` | 创建告警 201、开案 201、重复开案 409、断连回收 | 通过 |

---

## 10. 已知边界与扩展点

| 方向 | 现状 | 扩展点 |
|---|---|---|
| 真实模型验收 | D60 待 API key | 跑一遍 `--mode deepseek`，命中率 >70% 才算过 |
| 真实监控源 | mock 机队 | 工具层换 adapter：node.py 接 Prometheus、logs.py 接 ELK |
| 告警聚合抑制 | 无 | 在 `diagnosis_service.open_run` 前加 dedupe 层，同集群同根因 5min 内合并 |
| 自动修复 | execute_fix 不给模型 | 安全边界，明确不做；如需接工单系统走后端 handler，不改图 |
| 批量评估 | 5 案上限 | `Supervisor(max_parallel=N)` 参数化，不影响图定义 |
