import type { IncomingMessage, ServerResponse } from 'node:http'
import type { Plugin } from 'vite'
import { findDoc, findParagraph } from '../shared/corpus'
import type { AssistantRequest, HandoffInfo, StreamEvent } from '../shared/protocol'

type Step =
  | { kind: 'citation'; docId: string; anchor: string }
  | { kind: 'text'; text: string }

interface Refusal {
  reason: string
  handoff: HandoffInfo
}

interface Scenario {
  id: string
  steps?: Step[]
  refusal?: Refusal
}

const OUT_OF_SCOPE: Refusal = {
  reason:
    '该问题超出当前知识库范围（目前仅覆盖调度、计费、账号配额三类平台文档）。为避免给出未经证实的结论，本次不作答。',
  handoff: {
    queue: '超算中心一线运维坐席',
    eta: '工作日 5 分钟内响应',
    ticketPrefix: 'HD',
  },
}

const GUARANTEE: Refusal = {
  reason:
    '涉及作业完成时间的承诺超出助手权限。排队时长受集群负载影响，助手无法保证具体完成时间，因此不给出确定性结论。',
  handoff: {
    queue: '资源调度值班工程师',
    eta: '工作时间 10 分钟内响应',
    ticketPrefix: 'SCH',
  },
}

const SCENARIOS: Scenario[] = [
  {
    id: 'scheduling-wait',
    steps: [
      { kind: 'citation', docId: 'scheduling', anchor: 'p-3' },
      { kind: 'citation', docId: 'scheduling', anchor: 'p-2' },
      {
        kind: 'text',
        text:
          '结合平台调度规则，训练任务排队久通常是三类因素叠加造成的：\n\n' +
          '1. 目标卡型在该时段没有空闲卡。A100-80G 在 09:00–18:00 的平均排队为 2–6 小时，夜间通常 30 分钟内可起 [1]。\n' +
          '2. 所属资源组的剩余配额不足。调度器按组配额余量排序分配，配额紧张的组会持续排在后面 [1]。\n' +
          '3. 队列优先级差异。同一用户在同一队列的并发作业上限为 4 个，超出部分只能排队；long 队列不支持抢占 [2]。\n\n' +
          '建议：不紧急的实验改到夜间提交，或切换到 V100 队列；如果必须白天使用 A100，建议先与管理员确认组配额余量。',
      },
    ],
  },
  {
    id: 'billing',
    steps: [
      { kind: 'citation', docId: 'billing', anchor: 'p-1' },
      { kind: 'citation', docId: 'billing', anchor: 'p-2' },
      { kind: 'citation', docId: 'billing', anchor: 'p-3' },
      {
        kind: 'text',
        text:
          '平台按 GPU 卡时计费：1 卡时 = 1 张卡 × 1 小时，系统按分钟采集用量，不足 1 分钟按 1 分钟计 [1]。\n\n' +
          '费率在作业开始运行时锁定，后续调价不影响已开始的作业。以标准价为例：A100-80G 为 12 元/卡时，V100-32G 为 6 元/卡时；教育合作组按 7 折结算 [2]。\n\n' +
          '作业取消或异常终止时，已消耗部分照常计费，未消耗的预留用量以冲正流水返还组配额；配额用尽后新作业直接拒绝，不会产生欠费 [3]。',
      },
    ],
  },
  {
    id: 'quota',
    steps: [
      { kind: 'citation', docId: 'account', anchor: 'p-2' },
      { kind: 'citation', docId: 'account', anchor: 'p-3' },
      {
        kind: 'text',
        text:
          '资源组配额按卡型设置 GPU 上限，组内成员共享。提交作业时系统在数据库事务内原子预扣配额，配额不足会直接拒绝，因此不会出现超卖 [1]。\n\n' +
          '管理员调整配额后立即生效，但不会终止正在运行的作业；降配后已运行作业仍占用原配额直到结束 [2]。作业进入终态后 30 秒内释放配额与节点槽位。',
      },
    ],
  },
  { id: 'guarantee', refusal: GUARANTEE },
  { id: 'out-of-scope', refusal: OUT_OF_SCOPE },
]

function resolveScenario(prompt: string): Scenario {
  if (/保证|一定(能|跑)|承诺|肯定能/.test(prompt)) return SCENARIOS[3]
  if (/排队|调度|等待|抢不到|起不来/.test(prompt)) return SCENARIOS[0]
  if (/计费|计费规则|卡时|费用|账单|扣费|多少钱/.test(prompt)) return SCENARIOS[1]
  if (/配额|超卖|资源组|上限/.test(prompt)) return SCENARIOS[2]
  return SCENARIOS[4]
}

function scoreFor(docId: string, anchor: string): number {
  let seed = 0
  for (const char of `${docId}:${anchor}`) seed = (seed * 31 + char.charCodeAt(0)) % 97
  return Math.round((0.72 + seed / 400) * 100) / 100
}

function writeEvent(res: ServerResponse, event: StreamEvent): void {
  if (res.writableEnded) return
  res.write(`event: ${event.type}\ndata: ${JSON.stringify(event)}\n\n`)
}

function readBody(req: IncomingMessage): Promise<string> {
  return new Promise((resolve, reject) => {
    let body = ''
    req.setEncoding('utf8')
    req.on('data', (chunk: string) => {
      body += chunk
      if (body.length > 1_000_000) {
        reject(new Error('payload too large'))
        req.destroy()
      }
    })
    req.on('end', () => resolve(body))
    req.on('error', reject)
  })
}

function splitText(text: string, size = 4): string[] {
  const chunks: string[] = []
  for (let index = 0; index < text.length; index += size) {
    chunks.push(text.slice(index, index + size))
  }
  return chunks
}

async function runScenario(
  res: ServerResponse,
  scenario: Scenario,
  isCancelled: () => boolean,
): Promise<void> {
  const startedAt = Date.now()
  const wait = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms))
  let chars = 0

  if (scenario.refusal) {
    await wait(650)
    if (isCancelled()) return
    writeEvent(res, {
      type: 'refusal',
      reason: scenario.refusal.reason,
      handoff: scenario.refusal.handoff,
    })
  }

  for (const step of scenario.steps ?? []) {
    if (isCancelled()) return
    if (step.kind === 'citation') {
      await wait(420)
      if (isCancelled()) return
      const doc = findDoc(step.docId)
      const paragraph = findParagraph(step.docId, step.anchor)
      if (!doc || !paragraph) continue
      writeEvent(res, {
        type: 'citation',
        citation: {
          docId: doc.id,
          anchor: paragraph.anchor,
          title: doc.title,
          snippet: paragraph.text.slice(0, 96) + (paragraph.text.length > 96 ? '…' : ''),
          score: scoreFor(doc.id, paragraph.anchor),
        },
      })
      continue
    }

    for (const chunk of splitText(step.text)) {
      await wait(32)
      if (isCancelled()) return
      chars += chunk.length
      writeEvent(res, { type: 'delta', text: chunk })
    }
  }

  if (isCancelled()) return
  writeEvent(res, { type: 'done', stats: { elapsedMs: Date.now() - startedAt, chars } })
}

async function handle(req: IncomingMessage, res: ServerResponse): Promise<void> {
  if (req.method !== 'POST') {
    res.statusCode = 405
    res.setHeader('Allow', 'POST')
    res.end('Method Not Allowed')
    return
  }

  let payload: AssistantRequest
  try {
    payload = JSON.parse(await readBody(req)) as AssistantRequest
  } catch {
    res.statusCode = 400
    res.setHeader('Content-Type', 'application/json; charset=utf-8')
    res.end(JSON.stringify({ detail: '请求体不是合法 JSON' }))
    return
  }

  const prompt = typeof payload.prompt === 'string' ? payload.prompt.trim() : ''
  if (!prompt) {
    res.statusCode = 400
    res.setHeader('Content-Type', 'application/json; charset=utf-8')
    res.end(JSON.stringify({ detail: 'prompt 不能为空' }))
    return
  }

  const scenario = resolveScenario(prompt)
  let cancelled = false
  res.on('close', () => {
    cancelled = true
  })

  res.statusCode = 200
  res.setHeader('Content-Type', 'text/event-stream; charset=utf-8')
  res.setHeader('Cache-Control', 'no-cache, no-transform')
  res.setHeader('Connection', 'keep-alive')
  res.setHeader('X-Accel-Buffering', 'no')
  res.flushHeaders()

  writeEvent(res, {
    type: 'meta',
    messageId: `msg-${Date.now().toString(36)}`,
    scenario: scenario.id,
  })

  try {
    await runScenario(res, scenario, () => cancelled)
  } finally {
    if (!res.writableEnded) res.end()
  }
}

export function assistantMock(): Plugin {
  const handler = (req: IncomingMessage, res: ServerResponse) => {
    void handle(req, res)
  }
  return {
    name: 'hpc-assistant-mock',
    configureServer(server) {
      server.middlewares.use('/api/v1/assistant/stream', handler)
    },
    configurePreviewServer(server) {
      server.middlewares.use('/api/v1/assistant/stream', handler)
    },
  }
}
