<script setup lang="ts">
import { computed } from 'vue'
import type { CitationMeta } from '@shared/protocol'
import CitationCard from '@/components/CitationCard.vue'
import HandoffCard from '@/components/HandoffCard.vue'
import type { ChatMessage } from '@/types/chat'

const props = defineProps<{
  message: ChatMessage
}>()

const emit = defineEmits<{
  openSource: [citation: CitationMeta]
}>()

interface InlineSegment {
  kind: 'text' | 'cite'
  text?: string
  index?: number
}

const isAssistant = computed(() => props.message.role === 'assistant')

const segments = computed<InlineSegment[]>(() => {
  const content = props.message.content
  const result: InlineSegment[] = []
  const pattern = /\[(\d+)\]/g
  let cursor = 0
  let match: RegExpExecArray | null

  while ((match = pattern.exec(content)) !== null) {
    if (match.index > cursor) {
      result.push({ kind: 'text', text: content.slice(cursor, match.index) })
    }
    result.push({ kind: 'cite', index: Number(match[1]) - 1 })
    cursor = match.index + match[0].length
  }
  if (cursor < content.length) {
    result.push({ kind: 'text', text: content.slice(cursor) })
  }
  return result
})

const elapsed = computed(() => {
  const milliseconds = props.message.elapsedMs ?? props.message.stats?.elapsedMs ?? 0
  return (milliseconds / 1000).toFixed(1)
})

function citationAt(index?: number): CitationMeta | undefined {
  if (index === undefined) return undefined
  return props.message.citations[index]
}

function openByIndex(index?: number): void {
  const citation = citationAt(index)
  if (citation) emit('openSource', citation)
}
</script>

<template>
  <article class="message" :class="message.role">
    <div class="avatar" :class="message.role">{{ isAssistant ? 'AI' : '我' }}</div>

    <div class="message-body">
      <div class="message-head">
        <span class="role-name">{{ isAssistant ? '智能助手' : '我' }}</span>
        <span v-if="isAssistant && message.status === 'streaming'" class="streaming-flag">
          <i aria-hidden="true"></i>检索与生成中
        </span>
        <span v-else-if="isAssistant && message.refusal" class="refusal-flag">已拒答</span>
        <span v-else-if="isAssistant && message.citations.length" class="trace-flag">引用可溯源</span>
      </div>

      <div class="bubble">
        <p v-if="!message.content && message.status === 'streaming'" class="thinking" aria-label="正在生成">
          <span></span><span></span><span></span>
        </p>

        <p v-else class="answer">
          <template v-for="(segment, index) in segments" :key="index">
            <button
              v-if="segment.kind === 'cite' && citationAt(segment.index)"
              type="button"
              class="inline-cite"
              @click="openByIndex(segment.index)"
            >
              {{ (segment.index ?? 0) + 1 }}
            </button>
            <template v-else>{{ segment.text }}</template>
          </template>
          <span v-if="message.status === 'streaming'" class="caret" aria-hidden="true"></span>
        </p>

        <HandoffCard
          v-if="message.refusal"
          :reason="message.refusal.reason"
          :handoff="message.refusal.handoff"
        />

        <div v-if="message.citations.length" class="citation-grid">
          <CitationCard
            v-for="(citation, index) in message.citations"
            :key="citation.docId + citation.anchor"
            :citation="citation"
            :index="index"
            @select="emit('openSource', citation)"
          />
        </div>
      </div>

      <p v-if="message.notice" class="status-note" :class="message.status">{{ message.notice }}</p>
      <p v-else-if="isAssistant && message.status === 'done'" class="status-note done">
        完成于 {{ elapsed }}s
        <template v-if="message.stats">· {{ message.stats.chars }} 字</template>
        <template v-if="message.citations.length">· {{ message.citations.length }} 条来源</template>
      </p>
    </div>
  </article>
</template>
