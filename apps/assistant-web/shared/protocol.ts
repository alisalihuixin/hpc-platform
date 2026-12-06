/**
 * 前端与 mock 流式服务共用的 SSE 协议。
 * 真实后端接入时只需保持这些事件形状不变。
 */

export interface CitationMeta {
  /** 文档 id，对应原文库中的一篇文档 */
  docId: string
  /** 段落锚点，用于跳转原文后定位高亮 */
  anchor: string
  /** 文档标题 */
  title: string
  /** 命中的段落摘要 */
  snippet: string
  /** 检索相似度，仅用于展示 */
  score: number
}

export interface HandoffInfo {
  /** 转接的人工队列 */
  queue: string
  /** 预期响应时长 */
  eta: string
  /** 工单号前缀 */
  ticketPrefix: string
}

export interface StreamStats {
  elapsedMs: number
  chars: number
}

export type StreamEvent =
  | { type: 'meta'; messageId: string; scenario: string }
  | { type: 'citation'; citation: CitationMeta }
  | { type: 'delta'; text: string }
  | { type: 'refusal'; reason: string; handoff: HandoffInfo }
  | { type: 'done'; stats: StreamStats }
  | { type: 'error'; message: string }

export interface AssistantRequest {
  prompt: string
}
