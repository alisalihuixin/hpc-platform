import { afterEach, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'
import { useAssistantStream } from '@/composables/useAssistantStream'
import type { StreamEvent } from '@shared/protocol'

function encodeFrame(eventType: string, data: Record<string, unknown>): string {
  return `event: ${eventType}\ndata: ${JSON.stringify(data)}\n\n`
}

/**
 * Build a MockResponse with a real ReadableStream that we can push frames into,
 * or a mocked failing response. The returned stream starts closed-by-default
 * and callers push frames synchronously when they want.
 */
interface MockResponse {
  response: Response
  enqueueFrame: (frame: string) => void
  close: () => void
}

function makeStream(): MockResponse {
  let controller: ReadableStreamDefaultController<Uint8Array> | null = null
  const stream = new ReadableStream<Uint8Array>({
    start(c) {
      controller = c
    },
  })
  // Let start() run synchronously in V8 so controller is set
  if (!controller) {
    throw new Error('ReadableStream did not call start synchronously')
  }
  const enqueueFrame = (frame: string) => {
    controller!.enqueue(new TextEncoder().encode(frame))
  }
  const close = () => {
    controller!.close()
  }
  return { response: new Response(stream, { status: 200 }), enqueueFrame, close }
}

let currentMock: MockResponse | null = null

function mockFetchSuccess(): void {
  globalThis.fetch = vi.fn(async () => {
    currentMock = makeStream()
    return currentMock.response
  }) as typeof fetch
}

function mockFetchFailure(status: number): void {
  globalThis.fetch = vi.fn(async () => new Response('boom', { status })) as typeof fetch
}

async function drain(): Promise<void> {
  // Let all microtasks flush
  await Promise.resolve()
  await nextTick()
}

afterEach(() => {
  vi.restoreAllMocks()
  currentMock = null
  localStorage.clear()
})

describe('useAssistantStream', () => {
  it('adds a user message immediately on send()', async () => {
    mockFetchSuccess()
    const { messages, send } = useAssistantStream()
    const sendPromise = send('你好')

    // Give fetch a tick to set up the mock stream
    await drain()

    // User + assistant (streaming) messages should exist
    expect(messages.value).toHaveLength(2)
    expect(messages.value[0].role).toBe('user')
    expect(messages.value[0].content).toBe('你好')
    expect(messages.value[1].status).toBe('streaming')

    // Push events
    currentMock!.enqueueFrame(encodeFrame('meta', { type: 'meta', messageId: 'msg-1', scenario: 'test' }))
    currentMock!.enqueueFrame(encodeFrame('delta', { type: 'delta', text: 'ok' }))
    currentMock!.enqueueFrame(encodeFrame('done', { type: 'done', stats: { elapsedMs: 10, chars: 2 } }))
    currentMock!.close()

    await sendPromise
    await drain()

    expect(messages.value[1].status).toBe('done')
    expect(messages.value[1].content).toBe('ok')
  })

  it('accumulates citation events', async () => {
    mockFetchSuccess()
    const { messages, send } = useAssistantStream()
    const sendPromise = send('队列怎么样')
    await drain()

    currentMock!.enqueueFrame(
      encodeFrame('citation', {
        type: 'citation',
        citation: { docId: 'scheduling', anchor: 'p-3', title: '调度', snippet: '排队时长', score: 0.78 },
      }),
    )
    currentMock!.enqueueFrame(
      encodeFrame('citation', {
        type: 'citation',
        citation: { docId: 'billing', anchor: 'p-1', title: '计费', snippet: '卡时', score: 0.81 },
      }),
    )
    currentMock!.enqueueFrame(encodeFrame('done', { type: 'done', stats: { elapsedMs: 10, chars: 0 } }))
    currentMock!.close()

    await sendPromise
    await drain()

    const assistant = messages.value[1]
    expect(assistant.citations).toHaveLength(2)
    expect(assistant.citations[0].docId).toBe('scheduling')
    expect(assistant.citations[1].docId).toBe('billing')
  })

  it('captures refusal events', async () => {
    mockFetchSuccess()
    const { messages, send } = useAssistantStream()
    const sendPromise = send('能保证')
    await drain()

    currentMock!.enqueueFrame(
      encodeFrame('refusal', {
        type: 'refusal',
        reason: '超界',
        handoff: { queue: '运维', eta: '5分钟', ticketPrefix: 'HD' },
      }),
    )
    currentMock!.enqueueFrame(encodeFrame('done', { type: 'done', stats: { elapsedMs: 10, chars: 0 } }))
    currentMock!.close()

    await sendPromise
    await drain()

    const assistant = messages.value[1]
    expect(assistant.status).toBe('done')
    expect(assistant.refusal?.reason).toBe('超界')
    expect(assistant.refusal?.handoff.queue).toBe('运维')
  })

  it('abort() leaves partial content and marks status aborted', async () => {
    mockFetchSuccess()
    const { messages, send, abort } = useAssistantStream()
    const sendPromise = send('打断我')
    await drain()

    // Push first delta
    currentMock!.enqueueFrame(encodeFrame('delta', { type: 'delta', text: '中' }))
    await drain()
    currentMock!.enqueueFrame(encodeFrame('delta', { type: 'delta', text: '途' }))
    await drain()

    // Now abort — the stream doesn't need to close; AbortController handles it
    abort()

    await sendPromise
    await drain()

    const assistant = messages.value[1]
    expect(assistant.status).toBe('aborted')
    // Whatever content arrived before abort is preserved
    expect(assistant.content.length).toBeGreaterThan(0)
    expect(assistant.content).toContain('中')
    expect(assistant.content).toContain('途')
    expect(assistant.notice).toBe('已中断生成，以上为已输出内容')
  })

  it('marks status as error when fetch fails with non-200', async () => {
    mockFetchFailure(503)
    const { messages, send } = useAssistantStream()
    await send('炸一下')
    await drain()

    const assistant = messages.value[1]
    expect(assistant.status).toBe('error')
    expect(assistant.notice).toMatch(/503|服务返回/)
  })

  it('blocks new send() while streaming is true', async () => {
    mockFetchSuccess()
    const { messages, send, streaming } = useAssistantStream()
    const firstPromise = send('第一个')
    await drain()

    // Now streaming should be true. Second send should be a no-op (returns immediately).
    expect(streaming.value).toBe(true)
    const secondPromise = send('第二个')
    await secondPromise
    // Second send should still be blocked because it checked streaming === true before calling fetch
    expect(messages.value.length).toBe(2) // user1 + assistant1

    // Resolve first stream
    currentMock!.enqueueFrame(encodeFrame('delta', { type: 'delta', text: 'ok' }))
    currentMock!.enqueueFrame(encodeFrame('done', { type: 'done', stats: { elapsedMs: 5, chars: 2 } }))
    currentMock!.close()
    await firstPromise
    await drain()

    expect(streaming.value).toBe(false)
  })

  it('reset() clears all messages', async () => {
    mockFetchSuccess()
    const { messages, send, reset } = useAssistantStream()
    const p = send('hi')
    await drain()
    currentMock!.enqueueFrame(encodeFrame('delta', { type: 'delta', text: 'x' }))
    currentMock!.enqueueFrame(encodeFrame('done', { type: 'done', stats: { elapsedMs: 5, chars: 1 } }))
    currentMock!.close()
    await p
    await drain()

    expect(messages.value).toHaveLength(2)
    reset()
    await drain()
    expect(messages.value).toHaveLength(0)
  })

  it('sends the stored JWT as a bearer header', async () => {
    localStorage.setItem('hpc_assistant_token', 'tkn-1')
    let init: RequestInit | undefined
    globalThis.fetch = vi.fn(async (_url: string, options?: RequestInit) => {
      init = options
      const stream = new ReadableStream<Uint8Array>({
        start(controller) {
          controller.close()
        },
      })
      return new Response(stream, { status: 200 })
    }) as unknown as typeof fetch

    const { send } = useAssistantStream()
    await send('排队原因')

    const headers = init?.headers as Record<string, string>
    expect(headers.Authorization).toBe('Bearer tkn-1')
  })
})
