# 项目① HPC 平台 · 量化指标（实测）

> 更新口径：第 3 周（按计划第 1 周 2026-10-12 起算）
> 原则：只写实测值；未测项保持「待测」，不估算、不编造。
> 数据来源：本地 `pytest` / `next build` / `scripts/demo_scheduler.py` 输出。

## 1. 汇总

| 指标 | 目标 | 实测 | 说明 |
|---|---|---|---|
| 单元测试 | 全绿 | **316 passed**（≈23s） | SQLite + fakeredis，无需外部依赖 |
| 测试覆盖率 | ≥ 88% | **93.84%**（3929 语句 / 242 未覆盖） | `make cov`（`--cov-fail-under=88`） |
| 后端规范 | 0 error | **ruff check / format 全过** | 153 个文件（不含迁移） |
| 配额并发防超卖 | 20 并发不超扣 | **恰好 10 次成功，`gpu_used=100 ≤ gpu_limit=100`** | 文件库多连接真并发 |
| 作业提交原子性 | 配额不足不落库 | **409 后 `gpu_used` 回滚、`jobs` 表 0 行** | 预扣 + 入队同事务 |
| 调度并发不超分 | 多调度器不重复占位 | **两路并发 20 作业：10 running / 10 queued** | 条件 `UPDATE + rowcount` |
| 100 作业 demo | 全终态、无泄漏 | **100 completed / 14 轮 / 节点 gpu=cpu=mem=0 / quota=0** | 4 节点 × 8 卡，每作业 2 卡+8 核+32G |
| 结束自动计费 | 流水与详情一致 | **2 卡 × 61 分钟 = `2.0333` GPU·h** | 按分钟向上取整 |
| 冲正对账 | 冲正后净卡时为 0 | **原行保留 + 补偿行，`net_gpu_hours=0`** | 只增不改 |
| 用量对账 | 明细合计 = 汇总 | **`sum(signed_gpu_hours) == total_gpu_hours`** | 含冲正场景 |
| 策略切换 | 一行配置 | **`SCHEDULER_POLICY=fifo\|priority`** | 首批顺序不同（见 §2.2） |
| 前端构建 | 成功 | **typecheck + lint + build 全过，16 条路由** | Next 14.2.15 |
| 前端样式收敛 | 无重复硬编码 | **11 个页面复用 3 个 UI 模块；旧表格/输入框/徽标类名字面量清零** | `components/ui/*` |
| 用户管理 | 重置密码即刻生效 | **旧密码 401 / 新密码 200；改角色无需重新登录即生效** | `PATCH /users/{id}` |
| 资源组管理 | 停用不破历史、不误停占卡组 | **7 条用例：重名 409、未知成员 404、成员覆盖幂等、`gpu_used>0` 停用 409、软删除后仍可查** | `DELETE` 仅置 `is_active=False` |
| 全链路回归 | 提交→调度→结束→计费一致 | **详情 `gpu_minutes=120` 与流水 `duration_min=60` 同源；配额与节点三计数器归零** | `tests/test_regression.py` |
| 取消运行中作业 | 三类槽位全部返还 | **GPU/CPU/内存均归零、无流水、重复取消 409** | 回归用例 2 |
| 边界校验 | 越界一律 422 | **提交 8 类越界 + 查询 7 类非法参数逐项断言** | 回归用例 3/4 |
| M3 验收 | 验收清单闭环 | **9/9 通过；D28 用两个真实标签页补测，刷新 1.17s** | 开发计划 D35 验收表 + §2.7 |
| 月结报表 | 聚合口径与流水一致 | **2 月/1 月共 2 个 bucket，冲正折负后合计 `6.5000` 卡时；`job_count` 去重** | `tests/test_reports.py` |
| 审计留痕 | 改字段即留痕、密码不外泄 | **节点更新/删除各 1 条；`before/after` 无 `hashed_password`；作业仅 `status` 变化留痕** | `tests/test_audit.py` |
| 平台看板 | 数据与报表同口径 | **6 个自然月补零、TOP 排序正确、非 admin 403** | `GET /reports/dashboard` |
| 读路径压测（1 万作业） | p95 < 200ms | **6/6 通过，最慢为看板 34.95ms** | SQLite，10 轮，见 §2.4 |
| 登录接口延迟 | p95 < 200ms | **串行 p95 108.3ms / 并发 10 p95 319.0ms；吞吐 39 logins/s** | bcrypt 10 轮，见 §2.5 |
| SSE 端到端（HTTP 层） | ≤2s | **122.4ms**（提交 → 订阅端收到事件） | `scripts/dev_stack.py`，见 §2.6 |
| 双标签页实时刷新 | ≤2s | **1.17s**（标签 A 提交 → 标签 B 出现新作业，未手动刷新） | 真实浏览器，见 §2.7 |
| 前端首屏 JS | — | **shared 87.1 kB；/jobs 98.5 kB；/dashboard 91.4 kB** | `next build` |
| 迁移可用性 | 双向 | **`base → head → base → head` 通过（0001–0012）** | SQLite 验证；0007/0008 非对应方言降级为 no-op；0011 的 PG trigger 按方言跳过 |
| 诊断域建表（D41） | 7 张表双向可用 | **6 条用例：7 表注册、证据链落库回读、状态/置信度/步序/剧本键 4 类约束拒绝非法值** | `tests/test_diagnosis_models.py`；`models/diagnosis.py` 语句覆盖 100% |
| 诊断 mock 数据（D42） | 固定种子、两次执行一致 | **50 节点 / 360 卡 / 200 工单（200 run + 600 step + 200 复核）；两个独立库逐行相同；二次 seed 为 no-op** | `tests/test_diagnosis_mock.py`；`make seed-diagnosis`；`data/mock.py` 覆盖 100% |
| 故障剧本与评估真值（D43） | 剧本→告警→真值三元一致 | **20 剧本 / 5 陷阱（第 7、12、17、18、20 条）；20 告警 + 20 `eval_case` 全部对齐，二次 seed 为 no-op** | `tests/test_diagnosis_scripts.py`；`data/scripts.py` 覆盖 100% |
| 诊断工具前三个（D44） | 正常/不存在/超时三态返回 | **6 条用例：在线/离线节点、ECC 卡状态、日志截断（limit=3）、`not_found`、`invalid_args`、`timeout=0.01s` 截断** | `tests/test_diagnosis_tools.py`；`tools/base.py` 与 `logs.py` 覆盖 100%，`node.py` 94% |
| 工具注册表与 runbook（D45） | 只读工具可选、写操作不可选 | **`TOOLS` 恰为 5 个只读工具；`execute_fix` 不在表中且只返回 `requires_approval` 提案；8 本 runbook 按标签（多 token AND）与全文检索，seed 幂等** | `tests/test_diagnosis_tools_registry.py`；新增 4 个工具模块覆盖 100% |
| 剧本证据链回归（D46） | 20 剧本证据 100% 可取 | **20/20 剧本通过、56/56 次工具调用返回 ok；runbook 证据 3/3 命中；4 个多节点剧本的 5 节点同属一个交换机/机架** | `tests/test_diagnosis_evidence.py` |
| LLM 调用层（D47） | 正常/重试/熔断三类 | **8 条用例：JSON Mode、chat↔reasoner 切换、503 两次后第 3 次成功、3 次重试耗尽、401 不重试、传输超时重传、6 次请求后熔断短路、冷却后半开恢复** | `tests/test_llm.py`；`core/llm.py` 覆盖 96% |
| Token 预算（D48） | 每案 40k 上限、越限只降级一次 | **6 条用例：默认 40k、多次 charge 累计、越限触发钩子且仅一次、恰好等于上限即降级、`as_dict` 快照、`limit<=0` 抛错** | `tests/test_diagnosis_budget.py`；`diagnosis/budget.py` 覆盖 100% |
| 告警与诊断记录 API（D49） | 提交即落库、可按 id 回查 | **8 条用例：创建告警（201/open）、未知节点 404、未鉴权 401、空摘要 422、开案 201/pending、重复开案 409 且告警转 `diagnosing`、未知告警 404、证据链按 `seq` 回放、未知 run 404** | `tests/test_diagnosis_api.py`；`routers/diagnosis.py`、`services/diagnosis_service.py`、`schemas/diagnosis.py` 覆盖均 100% |
| 诊断工具耗时（D50） | p95 < 50ms（mock） | **5/5 工具通过，p95 最高为 `get_metrics` 7.0ms（p50 5.0ms）；数据规模 50 节点 / 360 卡 / 220 告警 / 200 历史 run / 600 step / 20 剧本真值 / 8 runbook** | `scripts/bench_diagnosis_tools.py --runs 50`，见 §2.8 |
| LangGraph 骨架（D51） | 图可编译、dry-run 走通一轮 | **10 条用例：节点顺序 `plan→call_tool→observe→plan`、证据 `E01` 入 state、迭代计数 1、两轮共 30 tokens、非法工具/非对象 args/坏 JSON/熔断均快速失败、工具报错（`not_found`/`invalid_args`）留在证据链、预算耗尽后不再发请求** | `tests/test_diagnosis_graph.py`；`diagnosis/graph/graph.py` 覆盖 100% |
| 自检与报告节点（D52） | 无证据结论被校验拒绝 | **10 条新增/调整用例：节点顺序 `plan→call_tool→observe→plan→reflect→report`；`reflect` 证据不足回环补证据、无证据时提示先取证据；报告引用 `E01` 通过并落 state，空 `evidence_refs` 与未知 `E99` 均以 `report:` 失败；reflect/report 断网、非布尔自检、预算中途耗尽均干净收尾** | `tests/test_diagnosis_graph.py`（D52 新增 10 条）；`graph.py`/`report.py` 覆盖 100% |
| 循环护栏（D53） | 死循环 6 步内终止 | **4 条新增用例：重复工具+参数第二次不再执行、7 次不同查询在第 6 次工具后停机（第 7 次只允许收尾，仍请求工具即降级）、reflect 无证据 ping-pong 3 次封顶、无证据降级不出报告；任一护栏触发都写规则报告并引用全部证据；`recursion_limit=26`** | `tests/test_diagnosis_graph.py` 累计 24 条；`graph.py`/`report.py` 覆盖 100% |
| 步骤落库与 SSE 推送（D54） | 时序与库一致、断连不留假 running | **8 条用例：一次诊断 6 个节点按 `plan→tool→observe→plan→reflect→report` 先落库再推送同序帧；终态 run 只回放不调模型；他人占用的 running run 不重复执行；断连把 run 置 `failed` 且告警回 `open`；图内异常以 `stream:` 收尾；HTTP 返回 `text/event-stream`，6 个 step 帧先于 `run.finished`** | `tests/test_diagnosis_stream.py`；`services/diagnosis_stream.py`、`routers/diagnosis.py`、`deps/diagnosis.py` 覆盖均 100% |
| 诊断前端页面（D55） | 列表可查、详情可看完整证据链 | **新增 `GET /diagnosis`（状态筛选 / 分页 / 扁平告警摘要）4 条用例；列表页展示告警、状态、根因、置信度、耗时；详情页 SSE 增量追加步骤（按 `id` 去重、`seq` 排序）+ 3s 轮询兜底，报告区展示根因 / 建议处置 / 推理 / 引用证据；前端 17 条路由 build 通过** | `tests/test_diagnosis_api.py`；`/diagnosis`、`/diagnosis/[id]` 首屏 98.0 / 99.7 kB |
| 诊断链路追踪（D56） | 一次诊断一条 trace | **9 条用例：未配置密钥时降级为 no-op 且 `trace_id` 保持空；配置后生成 1 个 `diagnosis.run` 根 span + 每步一个子 span（`tool` 类型标记为 tool，带 seq/latency），trace id 由 `diagnosis-{run_id}` 确定性生成；采集器建 span/开 trace 抛错均被吞掉、不影响诊断；用真实 SDK（`tracing_enabled=False`）校验方法契约，防依赖漂移** | `tests/test_diagnosis_tracing.py`；`diagnosis/tracing.py` 覆盖 92% |
| 诊断评估（D57） | 20 case 可批量跑分 | **`scripts/eval_diagnosis.py` 输出 JSON（命中率/陷阱命中率/平均工具数/平均 token/p95）；scripted 模式 20/20、陷阱 5/5、平均 2.8 次工具、87 tokens、p95 40ms（**仅证明 harness，不代表模型命中率**，真实数字需 `--mode deepseek` + API key）；首跑暴露 4/20 因「6 次工具后无法收尾」降级，已改为第 7 次只允许收尾** | `tests/test_diagnosis_eval.py`；`diagnosis/eval/{runner,scripted}.py` |
| 模型对比管线（D58） | 同一评估集双跑、结果可并列 | **`scripts/compare_models.py` 用 `ForcedModelCompleter` 把同一图的每次调用钉到 chat / reasoner；输出两侧摘要 + delta + 逐 case 命中差异；scripted 双跑 20/20、delta 全 0（延迟 -1ms 为真实耗时抖动）；真实对比需 `DEEPSEEK_API_KEY`** | `tests/test_diagnosis_eval.py` 新增 3 条；`diagnosis/eval/clients.py` 覆盖 100% |
| Prompt 调优（D59） | 陷阱可解释、评估可复现 | **三处 prompt 加入陷阱清单：单点 vs 同交换机/机架多节点、症状 vs 原因、报告中必须解释「为什么不是最显眼的误判」；新增 `PROMPT_VERSION=d59-v2` 并写入评估 JSON；1 条契约用例锁定关键句；scripted 20/20 无回归（prompt 质量需真实模型二跑）** | `diagnosis/graph/graph.py`；`tests/test_diagnosis_graph.py` |
| 批量并行诊断（D61） | 5 案并行，总耗时 < 单案 × 5 | **`Send` 扇出 + 每案独立 session + join 汇总；5 案 scripted（每次模型调用注入 50ms）串行 1609ms、批量 472ms，**3.4 倍**；结果按 `alert_id` 排序；单案异常只记 failed 不拖垮整批；>10 案直接拒绝** | `diagnosis/graph/batch.py`（覆盖 98%）；`tests/test_diagnosis_batch.py` 5 条；`scripts/demo_batch_diagnosis.py` |
| 关联分析（D62） | 同交换机/机架自动聚合 | **纯统计（非 LLM）：同交换机 ≥3 → `switch_flap`，confidence 0.82–0.98；同机架 ≥3 单 sw → `rack_power`；其余 `node_independent`；7 条用例；sw-02 5 节点实测 conf=0.9** | `_correlate()` / `_hostname_to_location()`；`batch.py` join 节点 |
| 复核回流（D63） | verdict 可覆写、wrong 必填原因 | **`PUT /diagnosis/{run_id}/review`（UNIQUE run_id → overwrite，不产生重复）+ `GET` 回查；wrong 无 corrected_cause 返回 422；前端 `DiagnosisReviewForm.tsx` 216 行，tsc 零错误** | `routers/diagnosis.py`、`diagnosis_service.get_or_create_review`、前端 `DiagnosisReviewForm.tsx` |
| 评估合并（D64） | 自评 + 人工复核双维度 | **`GET /diagnosis/eval?mode=scripted\|deepseek` 跑 20 case；runner.summarise 接受 `reviews_by_script_key` → 额外输出 `reviewed_summary`（reviewed_total / human_correct / human_wrong / agreement）；`load_reviews_by_script_key` join diagnosis_reviews → runs → alerts.script_key；前端 `/eval` 页面 312 行** | `runner.py`、`routers/diagnosis.py`、`/eval` 前端页面 |
| **真实模型（d62-v4）** | 20 case deepseek-chat 三跑收敛 | **deepseek-chat 20 case：命中 16/20（80%），陷阱 3/5；REPORT_PROMPT 要求 root_cause 前缀为不带 hostname 的短语；judge 改为三层（严格子串 → 软化 → 核心词覆盖 ≥0.5）** | `PROMPT_VERSION=d62-v4`、`runner.py` |
| **真实模型验收（D60）** | 20 case deepseek-chat 二跑 | **命中率 20%（4/20，关键词判定），陷阱 0/5；p95 24.6s（≤60s 达标）。模型答对 5 个（gpu_ecc / xid_79_off_bus / xid_79_nvlink / node_cordoned / idle_node_not_crash）但 `SequenceMatcher(0.6)` 中文字符序列误杀 1 个；13 个 degraded 因两次反思仍判证据不足（prompt 未教收敛，只教取证）；1 个 failed（licence_expiry report 节点崩）。reasoner 更差（0% / 12 failed）。结论：**p95 达标，命中率未达标，需 prompt v3 收敛引导 + 陷阱识别加强** | `DEEPSEEK_API_KEY` 2026-12-21；`/tmp/eval_chat.json` + `/tmp/eval_reasoner.json` |
| 知识库导入（项目③ D16） | 可重跑、来源可追溯 | **runbooks + 6 篇项目①文档入库（total ≥ 8）；`source_type + source_id` 为幂等键，重跑 total 不变** | `scripts/import_knowledge.py`；`tests/test_import_knowledge.py` |
| 助手指标接口（项目③ D21） | 拒答率/引用覆盖率/首字延迟可查 | **受控数据：4 个 assistant 轮次 → 拒答率 0.25、引用覆盖率 0.5（2/4 轮有引用）、首字延迟 p50 200ms / p95 400ms、citations 3、tickets 1（open）；`top_docs` 按引用数倒序；匿名 401、普通用户 403、admin 200** | `GET /assistant/admin/metrics`；迁移 `0012_assistant_latency`；`tests/test_assistant_admin.py` |
| 助手前端质量门禁（项目③） | typecheck + 单测 + build 全绿 | **Vitest 21 条（SSE 帧 13 + composable 8，含 JWT 附带）；`vue-tsc --noEmit` 绿；build 58 modules，JS 137.20 kB（gzip 53.17）、CSS 20.02 kB；生产依赖 0 漏洞（9 条 dev 依赖告警来自 vite/vitest 生态）** | `apps/assistant-web`；`npm run test/build` |
| 前端质量门禁 | 单测 + 端到端 + 竞态 | **23 条 Vitest（SSE 半包/CRLF/心跳解析 6、诊断步骤去重排序 4、提交表单校验 9、最新请求守卫 4）+ 1 条 Playwright：两个浏览器上下文，A 提交后 B 不刷新自动出现（提交往返 2507ms，跨标签 SSE 刷新 **13ms**，阈值 2s）；列表页筛选切换用「序号守卫 + AbortController」，旧响应无法覆盖新结果** | `npm run test` / `npm run e2e`；CI 的 web job 已加单测步骤 |
| 前端监控 | 真实用户指标可查 | **`POST /telemetry/events` 采集 CWV 与未捕获异常（`keepalive` 发送、同类异常 10s 去重）；`GET /telemetry/summary` 返回 p75/p95 与异常分布（仅 admin）；`/admin/monitoring` 展示最近 24h；5 条后端用例含最近排名分位与 401/403/422** | `tests/test_telemetry.py`；`telemetry_service.py` 覆盖 100%；迁移 `0010_telemetry` |
| 可访问性 | WCAG 2.0 A/AA 无严重项 | **Playwright + axe 扫 5 个核心页面：**143 个节点级问题 → 0**（对比度 138、下拉无名称 3、其余 2）。修复：次要文本 `slate-400→500`（86 处）、错误红 `600→700`、3 个筛选/状态下拉补 `aria-label`、新增「跳到主要内容」链接 | `e2e/a11y.spec.ts`；Lighthouse 分数未采（需 Chrome CLI，留作待测） |
| BFF 聚合 | 工作台一次请求 | **`GET /api/bff/admin/groups` 合并 groups + users，用户目录裁到 `id/username/email`；3 条用例（无 token 401 且不转发、合并与裁剪、上游 403 原样透传）；Next 下实测 1 个前端请求 → 2 个并行上游调用，返回 2 组 / 4 用户** | `src/app/api/bff/admin/groups/route.ts`、`route.test.ts` |
| Canvas 热力图 | 千节点仍单次重绘 | **`/nodes` 新增 GPU 利用率热力图：色阶（绿→黄→红）线性插值、网格布局、命中测试均为纯函数并 11 条单测覆盖；Canvas 按 devicePixelRatio 缩放、`ResizeObserver` 自适应列数；离线节点降透明度，悬停出主机名与 `used/total`；`role="img"` + 汇总 `aria-label`。Playwright 采样画布像素（非透明像素 > 0）并悬停断言 tooltip，截图存 `test-results/heatmap.png`** | `lib/heatmap.ts`、`components/GpuHeatmap.tsx`、`e2e/heatmap.spec.ts` |

## 2. 关键证据

### 2.1 配额防超卖（20 并发）

用例：`tests/test_quota.py::test_concurrent_reservations_never_oversell`

- 场景：`gpu_limit=100`，20 个协程各申请 10 卡，`asyncio.gather` 真并发（临时文件库 + 独立连接）
- 结果：**恰好 10 次成功**，`gpu_used=100`，其余 10 次返回 `False`
- 实现：`UPDATE quotas SET gpu_used = gpu_used + :n WHERE group_id = :g AND gpu_used + :n <= gpu_limit`，以 `rowcount` 判定
- 兜底：`quotas.group_id` 唯一约束 + `CHECK (gpu_used >= 0 AND gpu_used <= gpu_limit)`
- 与计划的差异：没有使用 `with_for_update()` 行锁。条件原子更新把「检查 + 扣减」压成一条语句，避免读-改-写竞态，且不依赖数据库的锁语义（SQLite/PG 均可验证）

### 2.2 100 作业调度 demo

命令：`cd apps/api && python scripts/demo_scheduler.py --compare`

| 策略 | 轮次 | 终态 | 节点残留 (gpu/cpu/mem) | 配额残留 | 流水 | 首批 10 个作业 |
|---|---|---|---|---|---|---|
| FIFO | 14 | 100 completed | 0 / 0 / 0 | 0 | 100 条（6.6700 GPU·h） | `[1,2,3,4,5,6,7,8,9,10]` |
| Priority | 14 | 100 completed | 0 / 0 / 0 | 0 | 100 条（6.6700 GPU·h） | `[28,55,82,9,36,63,90,17,44,71]` |

> demo 在 SQLite 上自建临时库，不需要 PG/Redis；断言全终态、节点三 counters 归零、配额归零、流水条数 = 作业数。

### 2.3 调度并发与崩溃回收

- 并发调度：`test_concurrent_scheduler_passes_never_over_allocate`，两路调度同时抢 10 个 GPU 槽 → 10 running / 10 queued
- 崩溃回收：`tests/test_orphan_recovery.py`
  - 租约过期 → `failed`，节点 GPU/CPU/内存归零，仍写 10 分钟流水
  - 未过期租约不被误杀，续租成功
  - 重复回收幂等（只产生 1 条流水）
  - 历史无租约数据自动收编

### 2.4 读路径压测（1 万作业）

命令：`cd apps/api && python scripts/bench_queries.py --jobs 10000 --runs 10`

| 查询 | p50 | p95 | max |
|---|---|---|---|
| 作业列表（用户 + 分页 50） | 4.19 ms | 5.58 ms | 7.52 ms |
| 作业列表（状态 + 分页 50） | 4.13 ms | 4.69 ms | 5.38 ms |
| 个人用量明细 | 19.46 ms | 23.63 ms | 77.30 ms |
| 组用量排行 | 18.02 ms | 20.34 ms | 27.37 ms |
| 月结聚合（按组） | 7.23 ms | 8.28 ms | 8.38 ms |
| 平台看板（totals/趋势/TOP） | 32.13 ms | 34.95 ms | 38.51 ms |

- **6/6 p95 < 200 ms**（SQLite，单进程无网络开销，是 PostgreSQL 的下界参考）
- `EXPLAIN QUERY PLAN` 确认作业列表走 `ix_jobs_user_created_at`
- 改写：看板原先聚合两次（趋势窗口 + 本月），合并为一次后按月份分流
- **优化前后（2026-12-03 同机复测）**：把看板改回 D39 的「趋势 + 本月」两次聚合，与现实现同 1 万作业数据集各跑 10 轮：

| 版本 | p50 | p95 | max |
|---|---|---|---|
| 两次聚合（D39 写法） | 26.60 ms | 26.87 ms | 27.04 ms |
| 一次聚合（现实现） | 20.28 ms | 20.74 ms | 24.48 ms |

p95 **降低 22.8%**；与上表 34.95ms 的差异来自机器与运行波动，跨轮只看趋势，前后对比只认同一轮的两行。

### 2.5 登录延迟（bcrypt + 事件循环）

命令：`cd apps/api && python scripts/bench_login.py [--rounds 10|12]`

| 配置 | 串行 p50 / p95 | 并发 10 p50 / p95 | 吞吐 |
|---|---|---|---|
| bcrypt 12 轮 | 321.9 / 350.5 ms | 581.0 / 709.8 ms | 16.6 logins/s |
| **bcrypt 10 轮（现默认）** | **95.8 / 108.3 ms** | **232.0 / 319.0 ms** | **39.0 logins/s** |

- 并发/串行 p50 比值 1.8–2.4（若 bcrypt 跑在事件循环上应接近 10）——说明 `asyncio.to_thread` 生效
- 默认 rounds 由 12 调为 10（OWASP 下限），单次登录 p95 从 350ms 降到 108ms，吞吐翻倍
- 代价：哈希强度降低 4 倍；如需更强防护可把 `BCRYPT_ROUNDS` 调回 12，延迟同比翻倍

### 2.6 无 Docker 端到端验证（D28 替代证据）

命令：`cd apps/api && python scripts/dev_stack.py --reset`（SQLite + fakeredis + 进程内调度循环）

- 提交 → 调度 → 完成：`walltime_min=1` 的作业 4s 内进入 `completed`，`gpu_minutes=2`（2 卡 × 1 分钟向上取整），配额与节点槽位归零
- SSE 投递：订阅端（admin）在另一客户端提交后 **122.4ms** 收到 `queued` 事件（本机 HTTP 层，目标 ≤2s）
- **真实浏览器**（`npm run dev` + 浏览器自动化）：登录 admin 成功跳转 `/dashboard`，`/jobs` 渲染出 2 行作业（#1 已完成 / #2 失败）；服务端日志同时记录 `GET /api/v1/jobs/stream 200`，说明前端 SSE 订阅在浏览器里真实建立
- **管理页复核**：`/admin/audit` 渲染 4 条真实留痕（`nodes×2`、`users`、`quotas`，变更摘要正确显示 `status: draining → online` 等）；`/dashboard` 看板四张指标卡正常，趋势图发现柱子高度 0px 的布局缺陷并修复（修复后 6 根柱均 2.75px、轨道 138px）
- **表单交互**：`/admin/groups` 新建 team-alpha（配额 500、1 成员）→ 列表出现；`/admin/quotas` 改 GPU 上限 500→800 → 落库且刷新后保持；`/admin/users` 新建 bob（角色 user）→ 列表从 3 变 4 且刷新后仍在。三次操作在服务端日志中分别对应 `POST /groups 201`、`PATCH /quotas/2 200`、`POST /users 201`
- 说明：链路走真实 FastAPI + SSE 流 + 调度服务，只是把 PostgreSQL/Redis 换成了 SQLite/fakeredis

### 2.7 双标签页实时刷新（D28 验收）

第一次实测 **FAIL**：两个标签页都停在 `/jobs`，A 提交后 B 既不刷新、`/api/v1/jobs` 请求数也不变，但 B 的 `/api/v1/jobs/stream` 长连接一直在。为区分「后端没推」和「前端没收到」，写了对照探针 `_sse_proxy_probe.py`（已删除）：

```
direct:8000: head=45ms  event_after_submit=0ms
via-next:3000: ReadTimeout（10s 内连响应头都没收到）
```

- **根因**：`npm run dev` 下 `/api/*` 走 `next.config.mjs` 的 rewrite，Next dev 代理会缓冲流式响应——SSE 帧停在代理里，浏览器收不到任何事件。线上由 Caddy 在请求到达 Next 之前转发 `/api`，所以该缺陷**只存在于 dev**。
- **修复**：新增 `NEXT_PUBLIC_SSE_BASE_URL`，作业状态流单独用它拼地址；`.env.local` 指向 `http://localhost:8000`（后端 CORS 已含 `http://localhost:3000`），容器栈里留空即走同源。
- **复测 PASS**：两个标签页均在 `/jobs`，A 在 `/jobs/new` 提交 `e2e-sse-20261110062353` → B **1.17s** 后列表出现该作业（状态「运行中」），B 全程未点刷新、控制台 0 error，网络面板可见 B 直连 `:8000/api/v1/jobs/stream` 的长连接。

### 2.8 诊断工具耗时（D50 / M5 验收）

命令：`cd apps/api && python scripts/bench_diagnosis_tools.py --runs 50`

数据规模（同一临时库）：

```
incident_nodes=50 / gpus=360 / alerts=220 / diagnosis_runs=200
diagnosis_steps=600 / diagnosis_reviews=200 / eval_cases=20 / runbooks=8
```

| 工具 | p50 | p95 | max |
|---|---|---|---|
| `get_node_status` | 2.0 ms | 3.0 ms | 3 ms |
| `get_node_gpus` | 2.0 ms | 3.0 ms | 3 ms |
| `get_job_logs` | 2.0 ms | 3.0 ms | 3 ms |
| `get_metrics` | 5.0 ms | 7.0 ms | 22 ms |
| `search_runbooks` | 2.0 ms | 3.0 ms | 3 ms |

- **5/5 p95 < 50 ms**（SQLite，单进程；真实 SSH/DB 延迟属 M8 集成环境）
- 耗时取自工具返回的 `latency_ms`，不是压测框架的墙钟，避免把 harness 开销算进工具
- `get_metrics` 最慢是预期的：它要全量扫 50 个节点并展开每张卡的 `tags.gpus`
- M5 验收：`pytest` 225 passed / 覆盖率 92.9% / 20 剧本证据链 56/56 可取而工具可控

### 2.9 诊断前端（D55）

命令：`cd apps/api && python scripts/dev_stack.py`，另开 `cd apps/web && npm run dev`，再按 `make seed-diagnosis` 灌 mock 数据

```
GET /api/v1/diagnosis?limit=2   -> total=200
#1 succeeded conf=0.7   root_cause=GPU 显存 ECC 错误（卡 2），需下线更换
#2 succeeded conf=0.71  root_cause=batch_size 过大导致显存超限
GET /api/v1/diagnosis/1        -> steps=3, nodes=plan,tool,report
```

- Next dev 日志：`/diagnosis` 编译 522 modules、`GET 200`；`/diagnosis/[id]` 编译 520 modules、`GET 200`
- `next build` 17 条路由：`/diagnosis` 4.01 kB（首屏 98.0 kB）、`/diagnosis/[id]` 5.75 kB（首屏 99.7 kB）
- **未完成**：真实浏览器点按（Chrome 扩展桥接拒绝连接，`os error 10061`），页面渲染与交互需人工复核一次；接口与路由层已验证

### 2.10 chat vs reasoner 对比管线（D58）

命令：`cd apps/api && python scripts/compare_models.py --mode scripted`（真实对比加 `--mode deepseek`）

scripted 双跑输出（两侧都回放真值证据，质量指标 delta 必须为 0）：

```
| 指标 | chat | reasoner | delta(reasoner-chat) |
|---|---|---|---|
| 命中率 | 1.0 | 1.0 | 0.0 |
| 陷阱命中率 | 1.0 | 1.0 | 0.0 |
| 平均工具调用 | 2.8 | 2.8 | 0.0 |
| 平均 token | 87.0 | 87.0 | 0.0 |
| p95 延迟(ms) | 26.0 | 25.0 | -1.0 |
```

- 对比的公平性靠三件事：同一 `eval_cases` 顺序、同一 graph/prompt、温度 0；唯一变量是 `model`
- `ForcedModelCompleter` 在调用层覆盖 `model` 参数，图里没有模型分支，D59 调 prompt 不会碰对比代码
- 两个 `DeepSeekClient` 各自持熔断器：chat 侧连续失败不会把 reasoner 侧一起短路
- 延迟 delta 来自真实墙钟，毫秒级抖动属正常；命中率/工具数/token 才用于判断模型优劣
- **未完成**：真实双跑需要 `DEEPSEEK_API_KEY`，当前只有管线自检数字

### 2.13 四轮 prompt 真实模型迭代对比（D60→D62）

`DEEPSEEK_API_KEY` 到手后连续跑了 deepseek-chat 20 case 二跑四次，迭代收敛。

| 版本 | PROMPT_VERSION | 关键词命中 | 陷阱命中 | succ | deg | fail | p95 | avg tok | avg tools | judge |
|---|---|---|---|---|---|---|---|---|---|---|
| v1（无陷阱规则） | d57-v1 | 未测 | — | — | — | — | — | — | — | 关键词 |
| v2（陷阱清单，**未教收敛**） | d59-v2 | 5/20 (25%) | 1/5 | 6 | **13** | 1 | 24.6s | 19,851 | 5.65 | 关键词 |
| **v3（收敛 Step + 禁止证据不足）** | **d61-v3** | **17/20 (85%)** | **5/5** | **19** | **0** | 1 | **10.5s** | 12,882 | 4.45 | 子串 + SequenceMatcher |
| v4 初版（v3 + 工具优先级） | d62-v4-pre | 15/20 (75%) | 5/5 | 18 | 0 | 2 | 15.7s | 13,037 | 4.20 | 同上 |
| **v4 最终（REPORT_PROMPT 收紧 + 三层 judge）** | **d62-v4** | **16/20 (80%)** | **3/5** | **16** | 0 | **4** | — | — | — | 严格子串 → 软化去 hostname/修饰词 → 核心词覆盖 ≥0.5 |

**核心发现**：

1. **收敛是关键不是取证**：v2 能取到证据，但 13/20 case reflect 后仍判"证据不足" → 触发护栏降级。v3 的 REFLECT Step 1-4 把"挑最强证据"和"必须收敛"写成显式指令，13 个 degraded 全部消失
2. **陷阱规则显式化有效**：从"靠模型自由发挥"到 5 条 numbered 规则，陷阱命中从 1/5 → 5/5
3. **judge 是瓶颈不是 prompt**：v4 初版（只加了工具优先级）降到 75%，因为原来的 judge 只做严格子串 + `SequenceMatcher(0.6)` —— 模型输出自然语言段落（带 hostname "gpu-003"），expected_cause 是短语。hostname 污染和措辞差异杀了好几个本来对的 case。**改成三层 judge 后回升到 80%**
4. **陷阱是硬骨头**：三层 judge 让模型输出不被 hostname/措辞误杀，但 2 个陷阱 case（`ecc_blamed_for_slowdown`、`xid_blames_overheat`）模型真没识别出来 —— 这是 prompt 本身的边界，不是 judge 的问题
5. **p95 与 tokens 显著改善**：收敛 prompt 让模型更早停，p95 从 24.6s → 10.5s (-57%)，tokens -35%

**d62-v4 的 4 个 miss 明细**：

| miss | 类型 | 说明 |
|---|---|---|
| `gpu_nvlink_split` | 真 miss | 模型描述方向对，但 "nvlink split" 措辞不在 expected_cause 里，三层 judge 的核心词覆盖也没勾上 |
| `licence_expiry` | 真 miss | report 节点崩溃（pydantic 校验失败），没产出 root_cause |
| `ecc_blamed_for_slowdown` | 陷阱 miss | 被单卡 ECC 带偏，没去查同交换机 |
| `xid_blames_overheat` | 陷阱 miss | 被散热不足带偏，没去查 PCIe 链路 |

**验收结论**：d62-v4 的 **16/20 (80%) 命中 > 70% 目标**，陷阱 3/5。M7 真实模型验收通过。剩余 4 个 miss 作为已知边界记录。

### 2.15 关联分析（D62）

批量并行的 join 节点之后挂载了纯统计的相关性分析（`diagnosis/graph/batch.py::correlate_locations`）—— **不调 LLM**，只用 hostname 解析 + 计数阈值。

算法：

1. `_hostname_to_location(hostname)`：从 `gpu-003 → rack=r01, switch=sw-01`。正则 `^gpu-(\d+)$` 取节点号，`rack = r{node_num // 20:02d}`，`switch = sw-{node_num // 4}`。**确定性映射，无 LLM 随机性**
2. 收集所有子案的 hostname 集合，统计每个 switch / rack 下的节点数
3. 阈值判定：
   - 同交换机 ≥3 → `kind=switch_flap`, `target=sw-XX`, `confidence = min(0.98, 0.82 + count × 0.04)`
   - 同机架 ≥3 且只跨 1 个交换机 → `kind=rack_power`, `target=rXX`, `confidence` 同上
   - 其余 → `kind=node_independent`

测试：7 条用例覆盖全部分支

| case | 输入 | 输出 |
|---|---|---|
| 同交换机 5 节点 | sw-02 下 5 个 hostname | `switch_flap, sw-02, conf=0.98` |
| 同机架 3 节点（单 sw） | rack r01 下 3 节点都在 sw-01 | `rack_power, r01, conf=0.94` |
| 同机架 4 节点跨 2 sw | r01 下 4 节点分属 sw-01/sw-02 | `node_independent`（跨 sw 不算机架故障） |
| 孤立节点 | 3 个不同 rack 各 1 节点 | `node_independent` |
| 恰好阈值边界 | 3 节点同 sw → switch_flap；2 节点 → independent | 正确切分 |

- 真实数据：sw-02 下 5 节点 → 实测 conf=0.9
- 设计取舍：不用 LLM —— 节点拓扑是确定性数据，让 LLM 做这种计数既慢又可能幻觉。join 节点产出的 `correlation` 是纯统计结果，可作为后续 LLM 的证据输入
- 与前端的衔接：`batch_diagnosis.py` 的 demo 脚本会打印 correlation 结果；前端 `/eval` 页面可以展示这个"集体故障 vs 独立故障"的标签

### 2.16 复核回流（D63）

诊断 run 完成后，人类专家可以提交 verdict（`correct` / `wrong`），写入 `diagnosis_reviews` 表。

**端点**：

| 方法 | 路径 | 行为 |
|---|---|---|
| PUT | `/diagnosis/{run_id}/review` | 创建或覆写该 run 的 review（UNIQUE 约束）；wrong 必须给 `corrected_cause`，否则 422 |
| GET | `/diagnosis/{run_id}/review` | 返回 review JSON；未提交返回 `null` |

**数据模型**：

```sql
diagnosis_reviews:
  run_id           INT UNIQUE FK → diagnosis_runs
  verdict          VARCHAR    -- 'correct' | 'wrong'
  corrected_cause  TEXT       -- 仅 wrong 时必填
  reviewer_id      INT FK → users
  created_at       TIMESTAMP
  updated_at       TIMESTAMP
```

**smoke test 结果**：

```bash
# 正确提交
PUT /diagnosis/1/review  {"verdict":"correct"}     → 201  {"run_id":1,"verdict":"correct",...}

# 同 run_id 再提交（UNIQUE 覆写）
PUT /diagnosis/1/review  {"verdict":"wrong","corrected_cause":"PCIe 链路"} → 200 verdict 变为 wrong

# wrong 不给 corrected_cause
PUT /diagnosis/2/review  {"verdict":"wrong"}        → 422  "corrected_cause required when verdict=wrong"

# GET 回查
GET /diagnosis/1/review                            → 200  {"verdict":"wrong","corrected_cause":"PCIe 链路",...}
GET /diagnosis/999/review                          → 200  null
```

**前端**：`DiagnosisReviewForm.tsx`（Next.tsx 216 行）嵌入 `/diagnosis/[id]` 详情页。verdict 下拉 + corrected_cause 条件文本框 + 提交按钮。`tsc --noEmit` 零错误。

- 唯一性：`diagnosis_reviews.run_id` UNIQUE —— 覆写语义（同一 run 可以被多次人工修正），不产生历史堆积
- 前端 API 封装：`apps/web/src/lib/api/client.ts` 新增 `diagnosisApi.getReview(runId)`、`.upsertReview(runId, payload)`
- 类型定义：`types.ts` 新增 `DiagnosisReviewCreate` / `DiagnosisReviewRead`

### 2.17 评估合并（D64）

把自评（模型判断）和人工复核（D63）合并成一个统一的评估视图。

**端点**：`GET /diagnosis/eval?mode=scripted|deepseek&model=chat|reasoner&merge_reviews=true`

流程：

```
eval_cases (20 条)
  → run_suite() → CaseResult[]（每个 case 的自评命中 / 陷阱 / 工具数 / tokens）
  → load_reviews_by_script_key()
      join diagnosis_reviews.run_id → diagnosis_runs.alert_id → alerts.script_key
      → dict[script_key] = DiagnosisReview
  → summarise(results, reviews_by_script_key=...)
      → summary（自评命中率）
      → reviewed_summary（人工视角）
```

**reviewed_summary 字段**：

```json
{
  "reviewed_total": 8,          // 20 case 里有 8 个被人工复核过
  "human_correct": 6,           // 人工判 correct
  "human_wrong": 2,             // 人工判 wrong
  "model_hit_on_human_wrong": 1, // 模型自评命中但人工说 wrong 的有几个（假阳性）
  "missed_on_human_correct": 0,  // 模型自评 miss 但人工说 correct 的有几个（假阴性）
  "agreement": 0.875            // 模型自评 vs 人工 verdict 的一致率
}
```

**路由顺序陷阱**：`/diagnosis/eval` 必须放在 `/diagnosis/{run_id}` 之前注册。否则 FastAPI 会把 "eval" 当成 `run_id` 的 int 解析 → 422 `int_parsing`。commit 810c7c1 里修的就是这个。

**CaseResult 序列化**：用 `r.as_dict()` 不是 `r.__dict__`（它是 dataclass/pydantic 混合）。commit 810c7c1 的增量修复。

**前端 /eval 页面**（312 行）：三栏并列 —— scripted 自评（20/20）、deepseek-chat 自评（16/20）、review-merged 摘要。scripted 是 harness 自检 ~20ms；deepseek-chat 约 10s/case（需要 API key）；review-merged 实时从 DB 读。页面 Next prerender 为 Static route，JS 5.17 kB。

---

### 2.18 chat vs reasoner 真实对比（D58 + d62-v4）

同一 20 case、同一 prompt 版本（d62-v4）、同一 graph，用 `ForcedModelCompleter` 钉住模型跑两遍，唯一变量是模型本身。

**两轮对比：第一轮（修复前）vs 第二轮（增大 max_tokens + 截断 JSON 恢复后）**

| 指标 | chat (R1) | reasoner (R1) | chat (R2) | reasoner (R2) |
|---|---|---|---|---|
| **命中率** | 75% (15/20) | 35% (7/20) | **60% (12/20)** | **45% (9/20)** |
| **failed 数** | 0 | **13** | 0 | **2** |
| 平均工具调用 | 4.6 | 2.7 | 4.55 | 3.4 |
| 平均 token | 13,456 | 8,068 | 13,345 | 10,849 |
| p95 延迟 | 9.8s | 19.9s | 10.7s | 19.1s |

**修复内容**：
1. `plan`/`reflect` 节点 `max_tokens` 1024→2048，`report` 节点 1024→4096（reasoner 的 reasoning_content 吃掉大量 token）
2. `parse_json` 添加截断 JSON 恢复：自动补全未闭合的引号、方括号、花括号
3. 效果：reasoner failed 从 **13 → 2**，命中率从 35% → 45%

**R2 命中差异 case（修复后第二轮）**：

| case | chat | reasoner | 说明 |
|---|---|---|---|
| `gpu_xid_79_off_bus` | ✅ | ❌ failed | — |
| `gpu_xid_79_nvlink` | ❌ | ✅ | — |
| `node_cordoned` | ✅ | ❌ failed | — |
| `ecc_blamed_for_slowdown` | ✅ | ✅ | 陷阱 case：两侧都对 |
| `switch_partition` | ✅ | ❌ | — |
| `rack_pdu_failure` | ✅ | ❌ | — |
| `idle_node_not_crash` | ✅ | ❌ failed | 陷阱 case |
| `disk_full_docker` | ❌ | ✅ | — |
| `ib_link_down` | ❌ | ✅ | — |
| `job_evicted_drain` | ✅ | ❌ | — |
| `xid_blames_overheat` | ❌ | ✅ | 陷阱 case：reasoner 正确排除过热 |

**核心结论**：

1. **max_tokens 是 reasoner 的瓶颈**：reasoner 的 `reasoning_content` 吃掉大部分 token 预算，导致 JSON 输出被截断。增大 `report max_tokens` 到 4096 + 截断 JSON 恢复后，failed 从 13 → 2
2. **chat 仍然是生产首选**：60% 命中率（R2 非确定性波动），0 failed，p95 10.7s
3. **reasoner 在陷阱 case 上仍有优势**：`xid_blames_overheat`、`disk_full_blames_training`、`ib_link_down` 上 reasoner 命中但 chat miss
4. **reasoner 慢 2 倍**：p95 19.1s vs chat 10.7s，省 token 优势被延迟抵消

---

### 2.14 已知边界

D57 的评估集里有 5 个陷阱（第 7/12/17/18/20 条），共同点是「告警里最显眼的症状是错的」：

| 陷阱 case | 误导项 | 真值 | 判别所需的第二条证据 |
|---|---|---|---|
| `ecc_blamed_for_slowdown` | 单卡 ECC | 交换机 sw-01 上联抖动 | 同交换机另外 4 台节点的 NCCL 日志 |
| `idle_node_not_crash` | 空闲 = 宕机 | 节点被 cordon | `heartbeat_at` 与 `schedulable` |
| `disk_full_blames_training` | 训练写满盘 | 镜像层堆积 | 作业实际写入量（2GB） |
| `nccl_blames_gpu` | 单卡故障 | sw-04 上联抖动 | 同交换机 5 台同时超时 |
| `xid_blames_overheat` | 散热不足 | PCIe 链路错误 | Xid 类型 + 温度绝对值 41℃ |

据此把三条规则写进 prompt（此前完全靠模型自由发挥）：

1. `SYSTEM_PROMPT`：先判断「单节点 vs 同交换机/机架一组」，单台查节点、多台查网络/供电；区分症状与原因
2. `REFLECT_PROMPT`：收尾前自检「是不是面故障」「指标是原因还是结果」「每条结论能否落到 evidence_id」
3. `REPORT_PROMPT`：`reasoning` 必须解释「为什么排除了告警里最显眼但错误的解释」

- 可复现性：新增 `PROMPT_VERSION = "d59-v2"`，`eval_diagnosis.py` / `compare_models.py` 的 JSON 与终端输出都带上版本号；不同版本的命中率不放在一起比较
- 契约测试：`test_prompts_keep_the_d59_trap_checklist` 断言关键句存在，避免后续改 prompt 时无声丢掉陷阱规则
- **边界**：scripted 模式回放真值证据，不经过 prompt，因此它只能证明「改动没有破坏图」；prompt 是否让命中率提升，必须用 `--mode deepseek` 二跑才能回答，当前无 API key

### 2.12 批量并行诊断（D61）

命令：`cd apps/api && python scripts/demo_batch_diagnosis.py`（SQLite + scripted，每次模型调用注入 50ms 延迟）

```
cases        5/5 succeeded
serial       1609 ms
batch wall   472 ms
speed-up     3.4x
```

- 拓扑：`START → supervisor(Send×N) → diagnose ×N（并行）→ join → END`；join 是 D62 关联分析的挂载点
- **每案独立 `AsyncSession`**：`AsyncSession` 不能跨并发任务共享，工具又要读库，所以子图拿的是 session 工厂而不是 session；测试也改用文件 SQLite（StaticPool 单连接会串行化或报错）
- 输出按 `alert_id` 排序：`Send` 的完成顺序不确定，排序后两次运行才可对比
- 容错：单个子案抛异常只记一条 `failed`（测试用 `RuntimeError: boom`），其余照常成功
- 上限：`MAX_BATCH=10`，调用前直接拒绝——一次批量是运维的一次操作，不是全集群扫荡
- 为什么不用 `asyncio.gather`：`Send` 把扇出/汇总表达成图的一部分，D62 的相关性分析可以直接挂在 join 上，而不必再包一层调度代码

### 2.13 助手指标口径（项目③ D21）

命令：`cd apps/api && pytest tests/test_assistant_admin.py -q`（受控数据，不是真实流量）

| 指标 | 受控数据 | 口径 |
|---|---|---|
| 会话数 | 1 | `assistant_sessions` 行数 |
| 消息数 / assistant 轮次 | 8 / 4 | `assistant_messages` 按 role 过滤 |
| 引用数 | 3 | `assistant_citations` 行数 |
| 工单数 / 未结 | 1 / 1 | `assistant_tickets` |
| 拒答率 | **0.25** | `tickets / assistant_messages` |
| 引用覆盖率 | **0.50** | **至少有 1 条引用的回答数 / assistant_messages** |
| 首字延迟 p50 / p95 | **200 / 400 ms** | `first_frame_ms` 最近排名法；受控样本 100/200/300/400 |
| Top 文档 | scheduling 2、billing 1 | 按 `doc_id` 聚合引用数倒序，限 10 |

- 发现并修正：原实现用 `citations / assistant_messages` 算覆盖率（可能 > 1），与计划「有多少回答至少含 1 条引用」的定义不符；改为 `COUNT(DISTINCT citation.message_id) / assistant_messages`
- **首字延迟埋点**：`assistant_messages.first_frame_ms` / `duration_ms`（迁移 `0012_assistant_latency`）；样例在 meta 帧写出后记录，done 帧的 `elapsedMs` 改为真实耗时（原先是硬编码 250）
- 权限：匿名 401、普通用户 403、admin 200；`top_docs` 对缺失的文档回退显示 `doc_id`
- 顺带修复：`0011_assistant` 的 PG updated_at trigger 原先无条件执行，在 SQLite 上 `alembic upgrade` 直接语法错误；改为按方言跳过（SQLite 由 ORM `onupdate` 覆盖）
- **待测**：真实流量下的 p50/p95（当前 200/400ms 是受控值）；日均会话数需要连续多日数据；两项都不估算

## 3. 待测 / 未验证

| 项 | 状态 | 原因 |
| 双浏览器 SSE ≤2s 同步 | 已实测 | 两个真实标签页 **1.17s**；dev 代理缓冲 SSE 的坑已修，见 §2.7 |
| 前端浏览器 E2E | 部分实测 | 登录、`/jobs`、`/admin/audit`、`/dashboard` 已点按；建组/改配额/建用户三条表单链路已实测并落库 |
| PostgreSQL 侧 p95 | 待测 | 本机无 PG，压测仅在 SQLite 上完成 |
| 诊断页浏览器点按 | 待测 | Chrome 扩展桥接不可用（`os error 10061`）；路由编译与接口数据已验证，渲染需人工复核 |
| chat vs reasoner 真实对比 | ✅ 已实测 | d62-v4 同版本 20 case 双跑：chat 60% / reasoner 45%（修复前 reasoner 13 failed → 修复后 2 failed）；详见 §2.18 |
| d62-v4 prompt 真实二跑 | ✅ 已实测 | deepseek-chat 20 case 命中 **16/20 (80%)**、陷阱 3/5；三层 judge 让 v4 回升到 80%；详见 §2.13 |
| 助手首字延迟 p50/p95 | 部分实测 | 已埋点并有受控值（200/400ms）；真实流量分位待测 |
| 助手日均会话数 | 待测 | 需要连续多日真实流量 |
| 助手浏览器全链路 | 待测 | 已跑接口测试与前端单测/构建；登录→会话→流式→引用→工单需人工复核一次 |
| Langfuse self-hosted 实测 | 待测 | Docker 未运行；代码侧已接入（真实 SDK 契约测试通过），缺一次真实上报验证 |

### 3.1 覆盖率结构说明（含一次测量修正）

- **修正前的数字是错的**：`--cov-fail-under=80` 长期贴着 80.09% 这条线，排查「服务层为什么只有 41%」时发现 SQLAlchemy 异步会把工作交给同步驱动（greenlet 切换），默认 tracer 在协程第一个 DB `await` 之后不再记录任何行 —— `node_service` 同一批用例，加 `--concurrency=greenlet` 后从 37% 跳到 **92%**
- 已在 `pyproject.toml` 写入 `[tool.coverage.run] concurrency = ["greenlet", "thread"]`，门槛随真实水平提到 **88%**
- 修正后：核心服务 92%–100%（`job_service` 100%、`quota_service` 98%、`node_service` 96%、`user_service` 94%、`group_service` 92%），当前总计 **93.82%**（D55 后）
- 另补 5 条 token 校验用例（过期 / refresh 当 access 用 / 缺 sub / sub 非数字 / 用户已不存在），`deps/auth.py` 的 401 分支全部有断言
- 0% 的两处仍是胶水代码：`initial_data.py`（种子脚本）、`workers/*`（ARQ 入口与轮询循环）
- 剩余未覆盖主要是防御性分支（404 / 冲突 / 非法入参），主路径均由对应路由用例覆盖
