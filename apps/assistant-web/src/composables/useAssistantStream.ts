import { reactive, ref } from 'vue'
import type { StreamEvent } from '@shared/protocol'
import { createSseParser } from '@/lib/sse-frames'
import type { ChatMessage } from '@/types/chat'
import { API, authHeaders } from '@/shared/config'

let sequence = 0

function nextId(prefix: string): string {
  sequence += 1
  return `${prefix}-${sequence}`
}

function applyEvent(message: ChatMessage, event: StreamEvent): void {
  switch (event.type) {
    case 'meta':
      message.remoteId = event.messageId
      message.scenario = event.scenario
      break
    case 'citation':
      if (
        !message.citations.some(
          (item) => item.docId === event.citation.docId && item.anchor === event.citation.anchor,
        )
      ) {
        message.citations.push(event.citation)
      }
      break
    case 'delta':
      message.content += event.text
      break
    case 'refusal':
      message.refusal = { reason: event.reason, handoff: event.handoff }
      break
    case 'done':
      message.stats = event.stats
      message.status = 'done'
      break
    case 'error':
      message.status = 'error'
      message.notice = event.message
      break
  }
}

function waitForAbort(signal: AbortSignal): Promise<never> {
  return new Promise((_, reject) => {
    if (signal.aborted) {
      reject(new DOMException('The operation was aborted.', 'AbortError'))
      return
    }
    signal.addEventListener('abort', () => reject(new DOMException('The operation was aborted.', 'AbortError')), {
      once: true,
    })
  })
}

export function useAssistantStream() {
  const messages = ref<ChatMessage[]>([])
  const streaming = ref(false)
  let controller: AbortController | null = null

  async function send(prompt: string): Promise<void> {
    const text = prompt.trim()
    if (!text || streaming.value) return

    messages.value.push({
      id: nextId('user'),
      role: 'user',
      content: text,
      status: 'done',
      citations: [],
    })

    const assistant = reactive<ChatMessage>({
      id: nextId('assistant'),
      role: 'assistant',
      content: '',
      status: 'streaming',
      citations: [],
    })
    messages.value.push(assistant)

    streaming.value = true
    const startedAt = performance.now()
    const activeController = new AbortController()
    controller = activeController

    try {
      const response = await fetch(API.stream, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...authHeaders() },
        body: JSON.stringify({ prompt: text }),
        signal: activeController.signal,
      })
      if (!response.ok) throw new Error(`服务返回 ${response.status}`)
      if (!response.body) throw new Error('当前浏览器不支持流式响应')

      const reader = response.body.getReader()
      const decoder = new TextDecoder()
      const parser = createSseParser((event) => applyEvent(assistant, event))

      while (true) {
        const { done, value } = await Promise.race([
          reader.read(),
          waitForAbort(activeController.signal),
        ])
        if (done) break
        parser.push(decoder.decode(value, { stream: true }))
      }
      parser.push(decoder.decode())
      parser.flush()

      if (assistant.status === 'streaming') assistant.status = 'done'
    } catch (error) {
      if (error instanceof DOMException && error.name === 'AbortError') {
        assistant.status = 'aborted'
        assistant.notice = '已中断生成，以上为已输出内容'
      } else {
        assistant.status = 'error'
        assistant.notice = error instanceof Error ? error.message : '连接中断，请稍后重试'
      }
    } finally {
      assistant.elapsedMs = Math.round(performance.now() - startedAt)
      streaming.value = false
      controller = null
    }
  }

  function abort(): void {
    controller?.abort()
  }

  function reset(): void {
    abort()
    messages.value = []
  }

  return { messages, streaming, send, abort, reset }
}
