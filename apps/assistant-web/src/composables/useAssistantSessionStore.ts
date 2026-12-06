import { computed, reactive, ref, watch } from 'vue'
import type { ChatMessage } from '@/types/chat'
import { useAssistantStream } from './useAssistantStream'
import {
  type SessionRecord,
  loadActiveSessionId,
  loadSessions,
  saveActiveSessionId,
  saveSessions,
  titleFromFirstUserMessage,
} from '@/lib/storage'

let seq = 0
function newId(): string {
  seq += 1
  return `sess-${Date.now().toString(36)}-${seq}`
}

export function useAssistantSessionStore() {
  const sessions = ref<SessionRecord[]>([])
  const activeId = ref<string | null>(null)

  // Each session gets its own stream instance
  const streams = new Map<string, ReturnType<typeof useAssistantStream>>()

  // Bootstrap from localStorage
  function bootstrap(): void {
    sessions.value = loadSessions()
    const savedActive = loadActiveSessionId()
    if (savedActive && sessions.value.some((s) => s.id === savedActive)) {
      activeId.value = savedActive
      // Warm up the stream for the active session with saved messages
      const stream = useAssistantStream()
      stream.messages.value = [...activeSession.value!.messages]
      streams.set(savedActive, stream)
    }
  }

  const activeSession = computed(() =>
    sessions.value.find((s) => s.id === activeId.value) ?? null,
  )

  const activeStream = computed(() => {
    if (!activeId.value) return null
    return streams.get(activeId.value) ?? null
  })

  const streaming = computed(() => activeStream.value?.streaming.value ?? false)

  function createSession(prompt?: string): string {
    const id = newId()
    const newSession: SessionRecord = {
      id,
      title: prompt ? (prompt.trim().slice(0, 20) + (prompt.trim().length > 20 ? '…' : '')) : '新对话',
      updatedAt: Date.now(),
      messages: [],
    }
    sessions.value.unshift(newSession)
    activeId.value = id
    streams.set(id, useAssistantStream())
    persistAll()
    return id
  }

  function switchTo(id: string): void {
    if (!sessions.value.some((s) => s.id === id)) return
    activeId.value = id
    // Ensure a stream exists with the saved messages loaded
    if (!streams.has(id)) {
      const stream = useAssistantStream()
      stream.messages.value = [...sessions.value.find((s) => s.id === id)!.messages]
      streams.set(id, stream)
    } else {
      // When switching, replace stream messages with saved ones
      const stream = streams.get(id)!
      stream.messages.value = [...sessions.value.find((s) => s.id === id)!.messages]
    }
    saveActiveSessionId(id)
  }

  function deleteSession(id: string): void {
    sessions.value = sessions.value.filter((s) => s.id !== id)
    streams.delete(id)
    if (activeId.value === id) {
      activeId.value = sessions.value[0]?.id ?? null
      if (activeId.value) switchTo(activeId.value)
    }
    saveActiveSessionId(activeId.value)
    persistAll()
  }

  function persistActiveFromStream(): void {
    if (!activeSession.value || !activeStream.value) return
    const messages = activeStream.value.messages.value
    // Remove streaming/pending user messages (empty content) from persistence
    const cleanMessages: ChatMessage[] = messages.map((m) => ({ ...m }))
    const idx = sessions.value.findIndex((s) => s.id === activeSession.value!.id)
    if (idx === -1) return
    sessions.value[idx] = {
      ...sessions.value[idx],
      messages: cleanMessages,
      title: titleFromFirstUserMessage(cleanMessages),
      updatedAt: Date.now(),
    }
    saveSessions(sessions.value)
  }

  function persistAll(): void {
    saveSessions(sessions.value)
    saveActiveSessionId(activeId.value)
  }

  // Watch the active stream's messages — persist whenever they change
  watch(
    () => activeStream.value?.messages.value.slice() ?? [],
    () => persistActiveFromStream(),
    { deep: true },
  )

  // Watch activeId change to persist the new active id
  watch(activeId, (newId) => {
    saveActiveSessionId(newId)
  })

  bootstrap()

  return {
    sessions,
    activeId,
    activeSession,
    activeStream,
    streaming,
    createSession,
    switchTo,
    deleteSession,
  }
}
