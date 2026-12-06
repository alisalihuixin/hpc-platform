import type { ChatMessage } from '@/types/chat'

export interface SessionRecord {
  id: string
  title: string
  updatedAt: number
  messages: ChatMessage[]
}

const STORAGE_KEY = 'assistant-v1:sessions'
const ACTIVE_KEY = 'assistant-v1:active-session-id'
const MAX_ENTRIES = 50
const MAX_CHARS_PER_SESSION = 200_000

export function loadSessions(): SessionRecord[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw) as SessionRecord[]
    return parsed.sort((a, b) => b.updatedAt - a.updatedAt)
  } catch {
    return []
  }
}

export function saveSessions(sessions: SessionRecord[]): void {
  try {
    // Trim to MAX_ENTRIES newest
    const trimmed = sessions.slice(0, MAX_ENTRIES)
    localStorage.setItem(STORAGE_KEY, JSON.stringify(trimmed))
  } catch (error) {
    // Quota exceeded or serialization failure — drop oldest entries and retry once
    if (error instanceof DOMException && error.name === 'QuotaExceededError') {
      const trimmed = sessions.slice(0, Math.max(10, Math.floor(MAX_ENTRIES / 2)))
      try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(trimmed))
      } catch {
        // Last resort: wipe entirely so the app can still start
        localStorage.removeItem(STORAGE_KEY)
      }
    }
  }
}

export function loadActiveSessionId(): string | null {
  return localStorage.getItem(ACTIVE_KEY)
}

export function saveActiveSessionId(id: string | null): void {
  if (id) {
    localStorage.setItem(ACTIVE_KEY, id)
  } else {
    localStorage.removeItem(ACTIVE_KEY)
  }
}

export function totalChars(session: SessionRecord): number {
  return session.messages.reduce((acc, m) => acc + m.content.length, 0)
}

export function titleFromFirstUserMessage(messages: ChatMessage[]): string {
  const firstUser = messages.find((m) => m.role === 'user')
  if (!firstUser) return '新对话'
  const trimmed = firstUser.content.trim()
  return trimmed.length > 20 ? `${trimmed.slice(0, 20)}…` : trimmed || '新对话'
}
