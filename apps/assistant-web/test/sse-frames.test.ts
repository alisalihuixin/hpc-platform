import { describe, expect, it } from 'vitest'
import { createSseParser } from '@/lib/sse-frames'
import type { StreamEvent } from '@shared/protocol'

function encodeFrame(eventType: string, data: Record<string, unknown>): string {
  return `event: ${eventType}\ndata: ${JSON.stringify(data)}\n\n`
}

describe('createSseParser', () => {
  it('parses a simple event frame', () => {
    const events: StreamEvent[] = []
    const parser = createSseParser((event) => events.push(event))

    parser.push(
      encodeFrame('delta', { type: 'delta', text: 'hello' }) +
        encodeFrame('done', { type: 'done', stats: { elapsedMs: 100, chars: 5 } }),
    )
    parser.flush()

    expect(events).toHaveLength(2)
    expect(events[0]).toEqual({ type: 'delta', text: 'hello' })
    expect(events[1]).toEqual({ type: 'done', stats: { elapsedMs: 100, chars: 5 } })
  })

  it('ignores unknown SSE event types (fallback "message" is not whitelisted)', () => {
    const events: StreamEvent[] = []
    const parser = createSseParser((event) => events.push(event))

    // event: ping is not in our whitelist → silently dropped
    parser.push('event: ping\ndata: {"type":"delta","text":"xx"}\n\n')
    parser.flush()

    expect(events).toEqual([])
  })

  it('handles CRLF line endings', () => {
    const events: StreamEvent[] = []
    const parser = createSseParser((event) => events.push(event))

    parser.push('event: meta\r\ndata: {"type":"meta","messageId":"x","scenario":"y"}\r\n\r\n')
    parser.flush()

    expect(events).toHaveLength(1)
    expect(events[0].type).toBe('meta')
  })

  it('handles comments (: ping) gracefully', () => {
    const events: StreamEvent[] = []
    const parser = createSseParser((event) => events.push(event))

    parser.push(': keep-alive\n')
    parser.push(': another comment\n')
    parser.push(encodeFrame('delta', { type: 'delta', text: 'go' }))
    parser.flush()

    expect(events).toHaveLength(1)
    expect(events[0]).toEqual({ type: 'delta', text: 'go' })
  })

  it('strips exactly one leading space from the data value (SSE spec)', () => {
    const events: StreamEvent[] = []
    const parser = createSseParser((event) => events.push(event))

    // `data: {"type":"delta"...}` — single leading space after colon is stripped
    parser.push('event: delta\ndata: {"type":"delta","text":"hello"}\n\n')
    parser.flush()

    expect(events).toHaveLength(1)
    // JSON.parse sees exactly `{"type":"delta","text":"hello"}` → text === "hello"
    expect(events[0]).toEqual({ type: 'delta', text: 'hello' })
  })

  it('survives JSON.parse errors in a frame without dying', () => {
    const events: StreamEvent[] = []
    const parser = createSseParser((event) => events.push(event))

    parser.push('event: delta\ndata: {not valid json\n\n')
    parser.push(encodeFrame('done', { type: 'done', stats: { elapsedMs: 1, chars: 0 } }))
    parser.flush()

    expect(events).toHaveLength(1)
    expect(events[0].type).toBe('done')
  })

  it('emits a frame where data="" (no colon after data) as JSON null → ignored', () => {
    const events: StreamEvent[] = []
    const parser = createSseParser((event) => events.push(event))

    // First frame: event + data with no colon → value = '' → JSON.parse('') fails → ignored
    // Second frame: proper event → parses fine
    parser.push('event: delta\ndata\n\nevent: done\ndata: {"type":"done","stats":{}}\n\n')
    parser.flush()

    expect(events).toHaveLength(1)
    expect(events[0].type).toBe('done')
  })

  it('joins multiple data lines with newline within the same frame', () => {
    const events: StreamEvent[] = []
    const parser = createSseParser((event) => events.push(event))

    // Two data lines in one frame (no blank line between them) — joined by \n
    parser.push('event: citation\ndata: {"type":"citation","citation":{"docId":"a"\ndata: "title":"Doc"}}\n\n')
    parser.flush()

    // The raw joined value is: {"type":"citation","citation":{"docId":"a"\n"title":"Doc"}}
    // This is NOT valid JSON → JSON.parse fails → ignored
    expect(events).toHaveLength(0)
  })

  describe('cross-chunk splitting', () => {
    const scenario = encodeFrame('citation', {
      type: 'citation',
      citation: {
        docId: 'scheduling',
        anchor: 'p-3',
        title: '调度办法',
        snippet: '排队时长主要受三方面影响',
        score: 0.78,
      },
    })

    it('decodes when frame is split right before the closing blank line', () => {
      const events: StreamEvent[] = []
      const parser = createSseParser((event) => events.push(event))

      const mid = scenario.length - 2
      parser.push(scenario.slice(0, mid))
      parser.push(scenario.slice(mid))
      parser.flush()

      expect(events).toHaveLength(1)
      expect((events[0] as { type: 'citation'; citation: { docId: string } }).citation.docId).toBe('scheduling')
    })

    it('decodes when split in the middle of the JSON payload', () => {
      const events: StreamEvent[] = []
      const parser = createSseParser((event) => events.push(event))

      const mid = Math.floor(scenario.length / 2)
      parser.push(scenario.slice(0, mid))
      parser.push(scenario.slice(mid))
      parser.flush()

      expect(events).toHaveLength(1)
      expect(events[0].type).toBe('citation')
    })

    it('decodes with 3-byte chunks (simulating small network reads)', () => {
      const events: StreamEvent[] = []
      const parser = createSseParser((event) => events.push(event))

      for (let i = 0; i < scenario.length; i += 3) {
        parser.push(scenario.slice(i, i + 3))
      }
      parser.flush()

      expect(events).toHaveLength(1)
      expect(events[0].type).toBe('citation')
    })

    it('handles CRLF frames split at arbitrary boundaries', () => {
      const events: StreamEvent[] = []
      const parser = createSseParser((event) => events.push(event))

      const crlfFrame = scenario.replace(/\n/g, '\r\n')
      const mid = Math.floor(crlfFrame.length * 0.4)
      parser.push(crlfFrame.slice(0, mid))
      parser.push(crlfFrame.slice(mid))
      parser.flush()

      expect(events).toHaveLength(1)
      expect(events[0].type).toBe('citation')
    })
  })

  it('resets event name after dispatch so consecutive frames parse independently', () => {
    const events: StreamEvent[] = []
    const parser = createSseParser((event) => events.push(event))

    parser.push(
      encodeFrame('citation', {
        type: 'citation',
        citation: { docId: 'a', anchor: 'p-1', title: '', snippet: '', score: 0.5 },
      }) +
        encodeFrame('delta', { type: 'delta', text: 'hi' }) +
        encodeFrame('done', { type: 'done', stats: { elapsedMs: 10, chars: 2 } }),
    )
    parser.flush()

    expect(events.map((e) => e.type)).toEqual(['citation', 'delta', 'done'])
  })
})
