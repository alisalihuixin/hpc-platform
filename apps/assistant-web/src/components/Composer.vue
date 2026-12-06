<script setup lang="ts">
import { ref } from 'vue'

const props = defineProps<{
  streaming: boolean
}>()

const emit = defineEmits<{
  send: [prompt: string]
  abort: []
}>()

const draft = ref('')
const textarea = ref<HTMLTextAreaElement | null>(null)

function resize(): void {
  const element = textarea.value
  if (!element) return
  element.style.height = 'auto'
  element.style.height = `${Math.min(element.scrollHeight, 160)}px`
}

function submit(): void {
  if (props.streaming) return
  const text = draft.value.trim()
  if (!text) return
  emit('send', text)
  draft.value = ''
  resize()
}

function onKeydown(event: KeyboardEvent): void {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault()
    submit()
  }
}
</script>

<template>
  <div class="composer">
    <div class="composer-box">
      <textarea
        ref="textarea"
        v-model="draft"
        rows="1"
        placeholder="问调度、计费、配额相关的问题，回车发送"
        @input="resize"
        @keydown="onKeydown"
      ></textarea>

      <div class="composer-foot">
        <span class="hint">Enter 发送 · Shift + Enter 换行 · 生成中可随时中断</span>
        <button v-if="streaming" type="button" class="abort-btn" @click="emit('abort')">
          中断生成
        </button>
        <button v-else type="button" class="send-btn" :disabled="!draft.trim()" @click="submit">
          发送
        </button>
      </div>
    </div>
  </div>
</template>
