import type { CitationMeta, HandoffInfo, StreamStats } from '@shared/protocol'

export type MessageStatus = 'streaming' | 'done' | 'aborted' | 'error'

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  status: MessageStatus
  citations: CitationMeta[]
  refusal?: {
    reason: string
    handoff: HandoffInfo
  }
  remoteId?: string
  scenario?: string
  stats?: StreamStats
  elapsedMs?: number
  notice?: string
}
