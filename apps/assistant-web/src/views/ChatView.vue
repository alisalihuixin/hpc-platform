<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import type { CitationMeta } from '@shared/protocol'
import ChatMessage from '@/components/ChatMessage.vue'
import Composer from '@/components/Composer.vue'
import SessionSidebar from '@/components/SessionSidebar.vue'
import SourceSheet from '@/components/SourceSheet.vue'
import { useAssistantSessionStore } from '@/composables/useAssistantSessionStore'

const store = useAssistantSessionStore()

const listRef = ref<HTMLElement | null>(null)
const activeCitation = ref<CitationMeta | null>(null)
const sheetOpen = ref(false)

const messages = computed(() => store.activeStream.value?.messages.value ?? [])
const streaming = computed(() => store.streaming.value)

const suggestions = [
  { tag: '调度', question: '训练任务排队很久是什么原因？' },
  { tag: '计费', question: 'GPU 卡时怎么计费？' },
  { tag: '配额', question: '资源组配额会被超卖吗？' },
  { tag: '边界', question: '能保证我的作业明天一定跑完吗？' },
]

const isEmpty = computed(() => messages.value.length === 0)
const noSession = computed(() => store.sessions.value.length === 0)

// On first load with no sessions, auto-create one
if (noSession.value) {
  store.createSession()
}

function handleSend(prompt: string): void {
  // Make sure we have an active stream
  if (!store.activeId.value || !store.activeStream.value) {
    store.createSession(prompt)
    // After creating, activeStream should be ready synchronously
  }
  const stream = store.activeStream.value
  if (!stream) return
  void stream.send(prompt).then(scrollToBottom).catch(() => scrollToBottom())
}

function openSource(citation: CitationMeta): void {
  activeCitation.value = citation
  sheetOpen.value = true
}

function closeSheet(): void {
  sheetOpen.value = false
}

function handleReset(): void {
  const stream = store.activeStream.value
  if (!stream) return
  stream.reset()
}

function handleAbort(): void {
  const stream = store.activeStream.value
  if (!stream) return
  stream.abort()
}

let frame = 0
function scrollToBottom(): void {
  cancelAnimationFrame(frame)
  frame = requestAnimationFrame(() => {
    const element = listRef.value
    if (element) element.scrollTop = element.scrollHeight
  })
}

watch(
  () => [messages.value.length, messages.value.at(-1)?.content, messages.value.at(-1)?.status],
  scrollToBottom,
)

onBeforeUnmount(() => {
  handleAbort()
  cancelAnimationFrame(frame)
})
</script>

<template>
  <main class="chat-page">
    <SessionSidebar
      :sessions="store.sessions.value"
      :active-id="store.activeId.value"
      @create="store.createSession()"
      @switch="store.switchTo($event)"
      @delete="store.deleteSession($event)"
    />

    <section class="chat-column">
      <div ref="listRef" class="message-list">
        <section v-if="noSession || isEmpty" class="intro">
          <p class="eyebrow">HPC KNOWLEDGE ASSISTANT</p>
          <h1>把超算中心的规章制度，变成可追问的答案</h1>
          <p class="lede">
            回答逐字流式返回，生成中可随时中断；每条结论都带来源卡片，点击即可定位原文段落；
            超出知识库范围时明确拒答并转人工。
          </p>

          <ul class="capability-list">
            <li><strong>流式</strong><span>SSE 增量渲染</span></li>
            <li><strong>可溯源</strong><span>引用卡片定位原文</span></li>
            <li><strong>有边界</strong><span>拒答并转人工</span></li>
          </ul>
        </section>

        <div v-if="isEmpty && !noSession" class="empty-state">
          <p class="empty-title">可以这样问</p>
          <div class="suggestion-grid">
            <button
              v-for="suggestion in suggestions"
              :key="suggestion.question"
              type="button"
              class="suggestion"
              @click="handleSend(suggestion.question)"
            >
              <span class="suggestion-tag">{{ suggestion.tag }}</span>
              <span>{{ suggestion.question }}</span>
            </button>
          </div>
        </div>

        <ChatMessage
          v-for="message in messages"
          :key="message.id"
          :message="message"
          @open-source="openSource"
        />
      </div>

      <div v-if="!isEmpty" class="chat-toolbar">
        <button type="button" class="ghost-btn" @click="handleReset">清空对话</button>
      </div>

      <Composer
        :streaming="streaming"
        @send="handleSend"
        @abort="handleAbort"
      />
    </section>

    <SourceSheet :open="sheetOpen" :citation="activeCitation" @close="closeSheet" />
  </main>
</template>
