# 项目② 集群故障诊断 Agent · 开发计划（逐日任务分解）

> 版本：v1.0 ｜ 2026-11-17
> 依据：`docs/项目②需求文档_集群故障诊断Agent.md`（PRD v1.0）+ `三项目执行计划_1012.md`
> 排期口径：单人力，1 天 = 1 个工作日（5 天/周），接项目①之后，共 **D41–D65**（W9–W13）
> 里程碑：M5(W9–W10) / M6(W11–W12) / M7(W13)

---

## 0. 总览

| 里程碑 | 周次 | 天次 | 覆盖模块 | 验收（DoD 汇总） |
|---|---|---|---|---|
| M5 数据与工具层 | W9–W10 | D41–D50 | F1、F2 | 20 剧本经工具层跑通；工具单测覆盖率 ≥ 85% |
| M6 单案诊断 Agent | W11–W12 | D51–D60 | F3、F4、F5、F8(单案) | SSE 流式诊断 + 根因报告；命中率 > 70% |
| M7 并行多案 + 复核回流 | W13 | D61–D65 | F6、F7、F8(批量/评估) | 5 条关联告警得出网络分区；评估含人工复核数字 |

**当前进度（截至 2026-11-23）**

| 阶段 | 状态 | 实际交付 |
|---|---|---|
| M5（D41–D50） | ✅ 已验收 | 20 剧本 / 5 个只读工具 / LLM 层 / 预算 / 告警与开案 API；工具 p95 最高 7.0ms |
| D51–D53 | ✅ 已完成 | `plan→call_tool→observe` 骨架、`reflect`/`report` 强制引用 `evidence_id`、四道循环护栏 + 规则降级报告 |
| D54 | ✅ 已完成 | 步骤落库 + `GET /diagnosis/{id}/stream`；终态回放、断连收尾；前端 `useDiagnosisEvents` 复用共享 `lib/api/sse.ts` |
| D55 | ✅ 已完成 | `GET /diagnosis` 列表（筛选/分页/告警摘要）+ `/diagnosis` 列表页 + `/diagnosis/[id]` 时间线与报告区 |
| D56 | ✅ 已完成 | Langfuse 接入（配置驱动，未配置即 no-op）；`trace_id` 落库 + 报告页深链；自托管实例实测待 Docker |
| D57 | ✅ 已完成 | 评估脚本 + JSON 报告（命中率/陷阱/平均工具数/token/p95）；scripted 自检 20/20；**首跑暴露 4/20 因预算不足无法收尾，已改为第 7 次只允许收尾**；真实命中率待 API key |
| D58 | ✅ 已完成 | chat vs reasoner 对比管线：`compare_models.py` 同集双跑、两侧摘要 + delta + 逐 case 差异；scripted 双跑 delta 全 0；真实对比待 API key |
| D59 | ✅ 已完成 | prompt v2：陷阱判别规则写进 system/reflect/report，`PROMPT_VERSION` 入评估报告；契约测试锁定关键句；真实二跑待 API key |
| D60 | ⏸ 待 key | M6 验收：命中率 > 70%、单案 p95 ≤ 60s（需真实模型二跑，当前无 API key） |
| D61 | ✅ 已完成 | Supervisor + `Send` 并行展开（上限 10）、每案独立 session、join 汇总；5 案串行 1609ms → 批量 472ms（3.4 倍） |
| **D62** | 👉 **下一个** | join 上做关联分析（同交换机/同机架聚合 → 网络分区） |
| D63–D65 | 待开工 | 人工复核 API + 表单 → 评估合并 → M7 收口 |

- 代码现状：pytest **289 passed / 94.09%**，`ruff` 全过；前端 19 条路由 build 通过（详见 `docs/metrics.md`）。
- 逐日产出与证据见 **§7 已完成记录（D41–D61，D60 待 key）**。
- 与计划的偏差（已落地）：迁移编号为 `0009_diagnosis`（计划写 0010）；测试按项目①惯例平铺在 `tests/test_diagnosis_*.py`，未建 `tests/diagnosis/` 子包；D54 把项目①的 SSE 传输抽成共享 `sse.ts`，作业流与诊断流共用鉴权/重连/帧解析。
- 后续环境依赖：真实二跑与 D60 验收需要 `DEEPSEEK_API_KEY`（`--mode deepseek`），无 key 时只能跑 scripted 自检；Langfuse 自托管实例实测待 Docker（代码侧已接好，未配置时按 no-op 降级，不影响诊断）。

**与项目①的复用（开工前确认）**

| 复用项 | 来源 | 用途 |
|---|---|---|
| monorepo 骨架 / Makefile / CI | 项目① | 直接加目录，不新建仓库 |
| JWT + RBAC 依赖 | `apps/api/app/deps/auth.py` | 诊断接口鉴权，加 `diagnosis` 权限点 |
| SSE 客户端与 hook | `apps/web/src/lib/api/job-events.ts`、`useJobEvents` | 诊断过程推送 |
| 前端布局 / 表格 / 徽标 / 提示组件 | `apps/web/src/components` | 诊断列表与报告页 |
| `core/config` / `db` / `workers` 模式 | 项目① | LLM key、迁移、后台评估任务 |
| 审计触发器 | `db/audit_triggers.py` | 复核标注写审计 |

---

## 1. M5：数据与工具层（D41–D50）

| Day | 任务 | 产出物 | 完成标志 |
|---|---|---|---|
| D41 | 骨架：`app/diagnosis/{data,tools,graph,eval}`；依赖 `langgraph` / `langfuse` / `faker`；迁移 `0010_diagnosis` | 6 张表迁移 upgrade/downgrade 双向可用 | `alembic upgrade head` 成功 |
| D42 | mock 数据：50 节点（交换机/机架/GPU/心跳）、GPU 每卡状态、日志样本、200 条历史工单，固定种子 | `app/diagnosis/data/mock.py` + `make seed-diagnosis` | 两次执行数据完全一致（快照比对） |
| D43 | 20 个故障剧本（含 5 陷阱）与评估集字段（真值/应查证据/陷阱说明） | `app/diagnosis/data/scripts.py` + 单测 | 剧本→告警→真值三者一致，20/20 |
| D44 | 工具 1–3：`get_node_status` / `get_job_logs` / `get_node_gpus`，统一超时 10s 与结构化错误 | `app/diagnosis/tools/*.py` | 单测覆盖正常/不存在/超时三类返回 |
| D45 | 工具 4–6：`get_metrics`（window ≤180）/ `search_runbooks` / `execute_fix`（仅建议、不入工具表） | 工具注册表 `TOOLS` | `execute_fix` 不在模型可选列表中（断言） |
| D46 | 工具层回归：20 剧本按「应查证据」依次调用，断言每条证据可取到 | `tests/diagnosis/test_tools_scripts.py` | 20/20 通过 |
| D47 | DeepSeek 调用层：chat/reasoner 切换、JSON Mode、重试与超时、token 计量 | `app/core/llm.py` | 假客户端单测：正常/重试/熔断 |
| D48 | 成本与预算：每案 token 累计、40k 上限、超限降级钩子 | `app/diagnosis/budget.py` | 单测：累计与降级触发 |
| D49 | 告警与诊断记录 API：`POST /alerts`、`POST /diagnosis`、`GET /diagnosis/{id}`（落库） | `routers/diagnosis.py` | HTTP 用例：提交→记录可查 |
| D50 | M5 验收：`pytest` 全绿；工具耗时与数据规模写入 `metrics.md` | 验收记录 | 工具 p95 < 50ms（mock） |

## 2. M6：单案诊断 Agent（D51–D60）

| Day | 任务 | 产出物 | 完成标志 |
|---|---|---|---|
| D51 | LangGraph 骨架：`DiagnosticState` + `plan` / `call_tool` / `observe` 节点 + 条件边 | `app/diagnosis/graph/graph.py` | 图可编译，dry-run 走通一轮 |
| D52 | `reflect` + `report` 节点；报告结论强制引用 `evidence_id` | 报告 schema | 无证据结论被校验拒绝（单测） |
| D53 | 循环护栏：`max_iterations=6`、`recursion_limit`、工具+参数去重、预算递减、降级规则结论 | 护栏单测 | 构造死循环场景，6 步内终止 |
| D54 | 步骤落库 + SSE 推送（`/diagnosis/{id}/stream`）；复用项目① SSE 客户端 | `stream` 端点 + `useDiagnosisEvents` | curl 可逐步收到 plan/tool/reflect/report |
| D55 | 前端：`/diagnosis` 列表 + `/diagnosis/[id]` 时间线（工具卡片：名称/入参/返回/耗时）+ 报告区 | 页面 2 个 | 手动触发一次能看到完整时间线 |
| D56 | Langfuse self-hosted compose 接入，`trace_id` 落库并可从报告页跳转 | compose + 配置 | 一次诊断在 Langfuse 可见全链路 |
| D57 | 评估脚本首跑：20 case → 命中率/平均步数/token/p95 | `scripts/eval_diagnosis.py` + 基线数据 | 输出 JSON 报告，基线入 `metrics.md` |
| D58 | chat vs reasoner 对比；逐条分析陷阱 case 失败原因 | 对比表 | 两组数字并列记录 |
| D59 | 针对 badcase 调 prompt / 工具选择策略，二跑评估 | 改动 + 二跑数据 | 命中率较基线提升（记录前后） |
| D60 | M6 验收：命中率 > 70%；单案 p95 ≤ 60s；`metrics.md` 更新 | 验收记录 | 演示：陷阱 case 完整推理链 |

> D51–D59、D61 已完成，逐日产出与证据见 §7；D60 待 API key，D62 起待开工。

## 3. M7：并行多案 + 复核回流（D61–D65）

| Day | 任务 | 产出物 | 完成标志 |
|---|---|---|---|
| D61 | Supervisor 节点 + `Send` API 并行展开子图（批量上限 10） | `graph/batch.py` | 5 个告警并行执行，总耗时 < 单案 × 5 |
| D62 | join 汇总 + 关联分析 prompt（同交换机/同机架聚合） | 汇总节点 | 灌入同交换机 5 条告警，输出「网络分区」 |
| D63 | 复核：`POST /diagnosis/{id}/review` + 报告页表单（根因正确/错误 + 正确根因）；`diagnosis_reviews` 表已随 0009 建好并有 seed 数据 | API + 表单 | 复核写入后报告页显示复核状态 |
| D64 | 评估合并人工标注重算命中率；`/eval` 页展示三列（自评/复核后/reasoner） | 评估脚本升级 + 页面 | 两个命中率数字同时可见 |
| D65 | M7 收口：README（架构图/ADR/量化数据）、批量演示、D41–D65 回填 | 文档 | 一次 5 条关联告警演示通过 |

> 未开工。D63 的 `diagnosis_reviews` 表与唯一约束已在 D41 建好（mock 亦灌了 200 条历史复核），当天只需补 API 与表单。

---

## 4. 每日 DoD

1. 代码可运行，新增路径有对应测试（工具/图节点/接口至少一层）
2. `ruff check` / `ruff format --check` / `pytest` 全绿
3. 当天产生的新数字（耗时/命中率/token）写进 `docs/metrics.md`
4. 当天提交，commit message 说明「为什么」

## 5. 风险与缓冲

| 风险 | 影响 | 应对 |
|---|---|---|
| LLM 输出不稳定导致评估波动 | 命中率不可比 | 固定 prompt 版本号 + 温度 0 + 种子；对比只用同一评估集 |
| 陷阱 case 命中率上不去 | M6 验收卡住 | 优先保证「排除路径可解释」；必要时把陷阱 case 拆成独立指标 |
| LangGraph 版本 API 变动 | 骨架返工 | 锁定版本；图逻辑集中在 `graph/` 单层，节点函数可独立测 |
| Langfuse self-hosted 资源占用 | 本机跑不动 | 失败则降级为本地 JSON trace，接口不变 |
| 无 API key / 断网 | 演示失败 | 规则降级路径（D53）必须能独立出报告 |
| 时间超支 | 拖累项目③ | 砍 `reasoner` 对比（D58）与批量上限（保持 5 条） |

## 6. 面试埋点（每个里程碑口头过一遍）

- **M5**：mock 为什么要固定种子（可复现的评估前提）；工具为什么用 Pydantic 约束（模型幻觉出非法参数时在边界拦截）；`execute_fix` 为什么不给模型（安全边界）
- **M6**：LangGraph vs Chain（循环/分支/步数上限）；防死循环与烧钱的四道闸；证据链如何防幻觉；评估为什么要陷阱 case
- **M7**：`Send` 并行与 join 汇总；为什么关联诊断是单 Agent 做不到的（多 Agent 存在价值的实证）；人工复核如何修正自评偏差

---

## 7. 已完成记录（D41–D61，D60 待 key）

> 口径：产出 / 证据 / 偏差与遗留；数字以 `docs/metrics.md` 为准，不在此重复长表格。

### D41 · 诊断域与工程骨架 —— 已完成
- **产出**：`app/diagnosis/{data,tools,graph,eval}` 四个子包；依赖 `langgraph` / `langfuse` / `faker`；迁移 `0009_diagnosis`
- **证据**：`tests/test_diagnosis_models.py` 6 条用例（7 表注册、证据链回读、状态/置信度/步序/剧本键 4 类 CHECK 拒绝非法值）；`models/diagnosis.py` 覆盖 100%

### D42 · 可复现 mock 数据 —— 已完成
- **产出**：`data/mock.py`（种子 20261117，50 节点 / 360 卡 / 200 工单 = 200 run + 600 step + 200 复核）、`make seed-diagnosis`
- **证据**：两个独立库逐行一致；二次执行 no-op

### D43 · 故障剧本与评估真值 —— 已完成
- **产出**：`data/scripts.py`，20 剧本含 5 个陷阱（第 7/12/17/18/20 条），剧本 → 告警 → `eval_case` 三元对齐；seed 后 220 告警 / 20 真值
- **证据**：`tests/test_diagnosis_scripts.py`

### D44 · 工具 1–3 —— 已完成
- **产出**：`get_node_status` / `get_node_gpus` / `get_job_logs`，统一超时与结构化错误
- **证据**：6 条用例覆盖在线/离线节点、ECC 卡、日志截断、`not_found`、`invalid_args`、超时

### D45 · 工具 4–5 与注册表 —— 已完成
- **产出**：`get_metrics`（window ≤180）、`search_runbooks`（多 token AND + 全文）、`TOOLS` 5 个只读工具；`execute_fix` 只返回 `requires_approval` 提案且不入表
- **证据**：`tests/test_diagnosis_tools_registry.py`；8 本 runbook seed 幂等

### D46 · 剧本证据链回归 —— 已完成
- **证据**：20/20 剧本通过、56/56 次工具调用 `ok`；4 个多节点剧本的 5 节点同属一个交换机/机架

### D47 · DeepSeek 调用层 —— 已完成
- **产出**：`core/llm.py` —— chat↔reasoner、JSON Mode、有界重试、传输超时重传、熔断与冷却后半开
- **证据**：8 条用例；覆盖 96%

### D48 · Token 预算 —— 已完成
- **产出**：`diagnosis/budget.py`，默认 40k、越限只触发一次降级
- **证据**：6 条用例；覆盖 100%

### D49 · 告警与开案 API —— 已完成
- **产出**：`POST /alerts`、`POST /diagnosis`（同一告警重复开案 409）、`GET /diagnosis/{id}`（步骤按 `seq` 回放）
- **证据**：8 条 HTTP 用例；路由/服务/schema 覆盖 100%

### D50 · M5 验收 —— 已完成
- **证据**：`scripts/bench_diagnosis_tools.py --runs 50` 5/5 工具 p95 < 50ms（最慢 `get_metrics` 7.0ms）；当日 pytest 225 passed / 92.9%

### D51 · LangGraph 骨架 —— 已完成
- **产出**：`DiagnosticState` + `plan` / `call_tool` / `observe` 与条件边；工具表、LLM、预算全部注入，可离线编译
- **证据**：10 条用例（节点顺序、`E01` 入 state、两轮 30 tokens、非法工具/坏 JSON/熔断快速失败）

### D52 · reflect + report —— 已完成
- **产出**：自检回环；`validate_report` 要求 `evidence_refs` 非空且 id 必须存在，空引用 / 未知 `E99` 以 `report:` 失败
- **证据**：10 条新增用例；`graph.py` / `report.py` 覆盖 100%

### D53 · 循环护栏 + 降级报告 —— 已完成
- **产出**：`MAX_ITERATIONS=6`、`recursion_limit=26`、工具+参数去重、预算降级；`fallback` 生成 0 置信度规则报告，无证据则不出报告
- **证据**：4 条新用例；`test_diagnosis_graph.py` 累计 24 条
- **D57 后修正**：6 次工具用完时不再直接降级，而是追加一次「必须收尾」的提示再问模型；若仍请求工具则拒绝并降级。工具执行上限仍是 6，多出的第 7 次只允许给结论

### D54 · 步骤落库 + SSE —— 已完成
- **产出**：`services/diagnosis_stream.py` —— 每个节点先写 `diagnosis_steps` 再推同序帧；终态 run 回放不调模型；断连/图异常收尾为 `failed` 并把告警放回 `open`；`GET /diagnosis/{id}/stream`
- **证据**：8 条用例；`diagnosis_stream.py` 覆盖 100%；前端把项目①的 SSE 抽成共享 `lib/api/sse.ts`

### D55 · 诊断前端 —— 已完成
- **产出**：`GET /diagnosis`（状态筛选 / 分页 / 扁平告警摘要）；`/diagnosis` 列表页与 `/diagnosis/[id]` 时间线 + 报告区；`schema.d.ts` 重生成；导航新增「故障诊断」
- **证据**：4 条新用例；全量 261 passed / 93.82%；前端 17 条路由 build 通过；dev_stack 下列表返回 200 条、详情 3 步
- **遗留**：真实浏览器点按未完成（Chrome 扩展桥接拒绝连接，`os error 10061`），需人工复核一次

### D56 · 诊断链路追踪 —— 已完成（自托管实例实测待 Docker）
- **产出**：`app/diagnosis/tracing.py` —— `Tracer` 协议 + `NullTracer` / `LangfuseTracer`；`build_tracer` 按 `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` 决定是否上报，未配置或客户端建不起来一律降级为 no-op
- **接入点**：`diagnosis_stream` 每落一步同步记一个 span（`tool` 类型标记），收尾时补根 span 输出并 flush；`trace_id` 写入 `diagnosis_runs.trace_id`，报告页按 `NEXT_PUBLIC_LANGFUSE_URL` 渲染深链
- **设计取舍**：Langfuse 只做可观测增强，失败不影响诊断（所有 SDK 调用吞异常）；未配置时 `diagnosis_steps` 本身就是 trace，`trace_id` 保持空而不是造假 id
- **证据**：9 条用例（no-op 降级、设置驱动建客户端、根 span + 6 步子 span 顺序、采集器建 span/开 trace 抛错、真实 SDK 契约、stream 落库 `trace_id`）；`tracing.py` 覆盖 92%；全量 270 passed / 93.82%
- **未验证**：`docker-compose` 增加 Langfuse 服务与真实上报（Docker 未运行），需起实例后补一次「报告页→Langfuse 链路」实测

### D57 · 评估脚本首跑 —— 已完成（harness 自检；真实命中率待 key）
- **产出**：`scripts/eval_diagnosis.py` + `diagnosis/eval/{runner,scripted}.py` —— 逐 case 跑图，输出 JSON（命中率、陷阱命中率、平均工具数、平均 token、p95、错误/跳过数）；判定规则为「归一化包含，否则字符相似度 ≥ 0.6」
- **两种模式**：`--mode deepseek` 用真实模型（需 `DEEPSEEK_API_KEY`，缺失时明确退出）；`--mode scripted` 按每个 case 的 `expected_evidence` 回放，**只证明 harness 正确，不代表模型能力**，报告末尾会打印提示
- **首跑发现**：4/20（其中 3 个陷阱多节点剧本）需要 6 条证据，旧护栏在第 6 次工具后直接降级，导致「证据已付费却拿不到结论」。改为 6 次工具后允许一次强制收尾，工具上限不变
- **证据**：scripted 20/20、陷阱 5/5、平均 2.8 次工具 / 87 tokens / p95 40ms；5 条新用例（判定规则、汇总 p95、20/20 自检、缺失告警跳过）；全量 280 passed / 93.97%

### D58 · chat vs reasoner 对比管线 —— 已完成（真实对比待 key）
- **产出**：`scripts/compare_models.py` —— 同一 20 case、同一图、温度 0，只把模型作为变量；输出 JSON（`chat` / `reasoner` 两份摘要 + `delta` + `per_case` 逐条差异）并打印可粘贴的 markdown 对比表
- **实现方式**：`diagnosis/eval/clients.py` 的 `ForcedModelCompleter` 在调用层覆盖 `model` 参数，图里不存在模型分支；`runner.py` 增加 `DELTA_KEYS` / `compare_summaries()` / `run_suite()`；`eval_diagnosis.py` 增加 `--model chat|reasoner`，单模型评估也走同一包装
- **对比口径**：两侧各用一个 `DeepSeekClient`，熔断器互不影响；`delta = reasoner - chat`，只对命中率 / 陷阱命中率 / 工具数 / token / p95 五列求差
- **陷阱失败分析**：脚本单独列出「至少一侧未命中」的陷阱 case，并打出 `expected` 与两侧 `predicted`，供 D59 逐条归因；scripted 模式下陷阱 5/5，暂无真实失败样本
- **证据**：scripted 双跑 20/20、delta 全 0（p95 -1ms 属墙钟抖动）；3 条新用例（强制模型覆盖调用方参数、delta = reasoner - chat、`run_suite` 保持输入顺序）；全量 283 passed / 93.94%
- **未完成**：真实 chat/reasoner 数字需 `DEEPSEEK_API_KEY`（`python scripts/compare_models.py --mode deepseek`），当前只验证了对比管线本身

### D59 · Prompt v2（陷阱判别规则）—— 已完成（真实二跑待 key）
- **问题**：D57 的 5 个陷阱 case 依赖「同组节点对照」「区分症状与原因」，但这些规则只存在于评估集的 `notes` 里，模型 prompt 完全没给；模型靠自由发挥，命中率不可控
- **改动**：`SYSTEM_PROMPT` 加入三条排查原则（单节点 vs 同交换机/机架一组、症状 vs 原因、结论要解释为什么不是最显眼的误判）；`REFLECT_PROMPT` 改成三项自检清单；`REPORT_PROMPT` 要求 `reasoning` 说明误判排除理由
- **可复现性**：新增 `PROMPT_VERSION = "d59-v2"`，`eval_diagnosis.py` 与 `compare_models.py` 的 JSON / 终端都会带上；只有同版本的命中率才可比
- **契约测试**：`test_prompts_keep_the_d59_trap_checklist` 断言关键句仍在，防止后续改 prompt 时静默丢失陷阱规则
- **证据**：scripted 20/20、陷阱 5/5 无回归；全量 284 passed / 94.00%；真实命中率提升需 `--mode deepseek` 二跑，当前无 API key
- **说明**：scripted 回放真值证据、不经过 prompt，因此它不能证明 prompt 变好，只能证明图未被改坏

### D61 · Supervisor 并行多案 —— 已完成
- **产出**：`app/diagnosis/graph/batch.py` —— `StateGraph` 的 map-reduce：supervisor 按告警列表发 `Send`，`diagnose` 子节点跑 D51–D59 单案图，`join` 汇总 `succeeded/degraded/failed`、批量墙钟与「串行会花多久」
- **并发正确性**：子节点拿 session **工厂**、每案各自开 `AsyncSession`（`AsyncSession` 不能跨并发任务共享）；测试改用文件 SQLite，避免 StaticPool 单连接把并行串回去
- **确定性**：`Send` 完成顺序不确定，`run_batch` 返回前按 `alert_id` 排序；单个子案抛异常只写一条 `failed`，不拖垮整批
- **上限**：`MAX_BATCH=10`，`run_batch` 在任何 DB 工作前拒绝超额请求
- **证据**：`scripts/demo_batch_diagnosis.py` 5 案（每次模型调用注入 50ms）串行 **1609ms** → 批量 **472ms（3.4 倍）**，5/5 succeeded；5 条用例（顺序、空批、上限、并发比、单案故障隔离）；`batch.py` 覆盖 98%；全量 289 passed / 94.09%
- **为什么不直接用 `asyncio.gather`**：`Send` 把扇出/汇总变成图的一部分，D62 的相关性分析可以直接挂在 join 上，不需要在服务层再包一层调度

**与计划的偏差（已落地）**

- 迁移编号为 `0009_diagnosis`（计划写作 0010，实际紧接项目① 0008 之后）
- 测试按项目①惯例平铺 `tests/test_diagnosis_*.py`，未建 `tests/diagnosis/` 子包
- D56 先落代码侧接入与离线可测契约；`docker-compose` 的自托管 Langfuse 服务因本机 Docker 不可用而延后，不写未验证的编排配置
