import type { StreamEvent } from '@shared/protocol'

const KNOWN_EVENTS = new Set<StreamEvent['type']>([
  'meta',
  'citation',
  'delta',
  'refusal',
  'done',
  'error',
])

export interface SseParser {
  push(chunk: string): void
  flush(): void
}

/**
 * 增量解析 text/event-stream 帧。
 * 处理跨 chunk 断帧、CRLF、多行 data 与注释行（: ping）。
 */
export function createSseParser(onEvent: (event: StreamEvent) => void): SseParser {
  let buffer = ''
  let eventName = 'message'
  let dataLines: string[] = []

  const dispatch = () => {
    if (dataLines.length === 0) return
    const type = eventName as StreamEvent['type']
    if (!KNOWN_EVENTS.has(type)) {
      eventName = 'message'
      dataLines = []
      return
    }
    try {
      onEvent(JSON.parse(dataLines.join('\n')) as StreamEvent)
    } catch {
      // 单帧解析失败不应中断整条流，忽略继续读后续帧
    }
    eventName = 'message'
    dataLines = []
  }

  const processLine = (line: string) => {
    if (line === '') {
      dispatch()
      return
    }
    if (line.startsWith(':')) return

    const colon = line.indexOf(':')
    const field = colon === -1 ? line : line.slice(0, colon)
    let value = colon === -1 ? '' : line.slice(colon + 1)
    if (value.startsWith(' ')) value = value.slice(1)

    if (field === 'event') {
      eventName = value
    } else if (field === 'data') {
      dataLines.push(value)
    }
  }

  return {
    push(chunk: string) {
      buffer += chunk
      let newline = buffer.indexOf('\n')
      while (newline !== -1) {
        let line = buffer.slice(0, newline)
        buffer = buffer.slice(newline + 1)
        if (line.endsWith('\r')) line = line.slice(0, -1)
        processLine(line)
        newline = buffer.indexOf('\n')
      }
    },
    flush() {
      if (buffer) {
        processLine(buffer.replace(/\r$/, ''))
        buffer = ''
      }
      processLine('')
    },
  }
}
