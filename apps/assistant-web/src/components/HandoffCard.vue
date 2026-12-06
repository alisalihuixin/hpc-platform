<script setup lang="ts">
import { ref } from 'vue'
import type { HandoffInfo } from '@shared/protocol'

const props = defineProps<{
  reason: string
  handoff: HandoffInfo
}>()

const status = ref<'idle' | 'submitting' | 'done'>('idle')
const ticketId = ref('')

async function createTicket(): Promise<void> {
  if (status.value !== 'idle') return
  status.value = 'submitting'
  await new Promise((resolve) => setTimeout(resolve, 700))
  const date = new Date().toISOString().slice(0, 10).replace(/-/g, '')
  const serial = String(Math.floor(Math.random() * 900) + 100)
  ticketId.value = `${props.handoff.ticketPrefix}-${date}-${serial}`
  status.value = 'done'
}
</script>

<template>
  <section class="handoff">
    <div class="handoff-head">
      <span class="handoff-icon" aria-hidden="true">!</span>
      <div>
        <h4>本次不作答，已准备转人工</h4>
        <p class="handoff-reason">{{ reason }}</p>
      </div>
    </div>

    <div class="handoff-meta">
      <span>转接队列：{{ handoff.queue }}</span>
      <span>响应时效：{{ handoff.eta }}</span>
    </div>

    <div v-if="status === 'done'" class="handoff-ticket">
      已创建工单 <strong>{{ ticketId }}</strong>
      ，请留意人工坐席的回复。
    </div>
    <button v-else type="button" class="handoff-action" :disabled="status === 'submitting'" @click="createTicket">
      {{ status === 'submitting' ? '正在创建工单…' : '转人工处理' }}
    </button>
  </section>
</template>
