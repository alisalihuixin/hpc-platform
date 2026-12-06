<script setup lang="ts">
import { ref } from 'vue'
import type { SessionRecord } from '@/lib/storage'

const props = defineProps<{
  sessions: SessionRecord[]
  activeId: string | null
}>()

const emit = defineEmits<{
  create: []
  switch: [id: string]
  delete: [id: string]
}>()

const confirmDelete = ref<string | null>(null)

function formatDate(ts: number): string {
  const now = Date.now()
  const diff = now - ts
  if (diff < 60_000) return '刚刚'
  if (diff < 3_600_000) return `${Math.floor(diff / 60_000)} 分钟前`
  if (diff < 86_400_000) return `${Math.floor(diff / 3_600_000)} 小时前`
  const date = new Date(ts)
  return `${date.getMonth() + 1}月${date.getDate()}日`
}

function onDelete(id: string): void {
  if (confirmDelete.value === id) {
    emit('delete', id)
    confirmDelete.value = null
  } else {
    confirmDelete.value = id
  }
}
</script>

<template>
  <aside class="sidebar">
    <div class="sidebar-head">
      <p class="sidebar-title">会话</p>
      <button type="button" class="new-session-btn" @click="emit('create')">＋ 新对话</button>
    </div>

    <div class="sidebar-list">
      <button
        v-for="session in props.sessions"
        :key="session.id"
        type="button"
        class="session-item"
        :class="{ active: session.id === props.activeId }"
        @click="emit('switch', session.id)"
      >
        <span class="session-title">{{ session.title }}</span>
        <span class="session-meta">
          <span>{{ session.messages.length }} 条</span>
          <span>{{ formatDate(session.updatedAt) }}</span>
        </span>
        <button
          v-if="confirmDelete === session.id"
          type="button"
          class="session-delete-confirm"
          @click.stop="emit('delete', session.id)"
        >
          确认删除？
        </button>
        <button
          v-else
          type="button"
          class="session-delete"
          title="删除会话"
          @click.stop="onDelete(session.id)"
        >
          ×
        </button>
      </button>

      <p v-if="props.sessions.length === 0" class="sidebar-empty">还没有任何对话</p>
    </div>
  </aside>
</template>
