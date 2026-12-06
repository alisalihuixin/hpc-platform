<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { API } from '@/shared/config'

interface TicketOut {
  id: number
  session_id: number
  user_id: number | null
  scenario: string | null
  reason: string
  queue: string
  eta: string
  ticket_prefix: string
  resolved: boolean
  resolved_at: string | null
  created_at: string
}

const tickets = ref<TicketOut[]>([])
const loading = ref(false)
const filter = ref<'all' | 'open' | 'resolved'>('open')

const token = localStorage.getItem('hpc_admin_token') ?? ''
const headers: Record<string, string> = token ? { Authorization: `Bearer ${token}` } : {}

const visible = computed(() => {
  if (filter.value === 'all') return tickets.value
  return tickets.value.filter((t) => (filter.value === 'resolved' ? t.resolved : !t.resolved))
})

const stats = computed(() => ({
  total: tickets.value.length,
  open: tickets.value.filter((t) => !t.resolved).length,
  resolved: tickets.value.filter((t) => t.resolved).length,
}))

async function load() {
  loading.value = true
  try {
    const r = await fetch(`${API.base}/api/v1/assistant/admin/tickets`, { headers })
    tickets.value = r.ok ? await r.json() : []
  } finally {
    loading.value = false
  }
}

async function resolve(id: number) {
  await fetch(`${API.base}/api/v1/assistant/admin/tickets/${id}/resolve`, {
    method: 'POST', headers,
  })
  await load()
}

onMounted(load)
</script>

<template>
  <main class="admin-page">
    <div class="admin-header">
      <h1>拒答工单</h1>
      <p class="hint">列出所有因知识库边界拒答并转人工的会话。</p>
    </div>

    <div class="admin-stats">
      <span><strong>{{ stats.open }}</strong> 待处理</span>
      <span><strong>{{ stats.resolved }}</strong> 已解决</span>
      <span><strong>{{ stats.total }}</strong> 总计</span>
    </div>

    <div class="filter-row">
      <button :class="{ active: filter === 'open' }" class="tab" @click="filter = 'open'">待处理</button>
      <button :class="{ active: filter === 'resolved' }" class="tab" @click="filter = 'resolved'">已解决</button>
      <button :class="{ active: filter === 'all' }" class="tab" @click="filter = 'all'">全部</button>
    </div>

    <section v-if="loading" class="hint">加载中…</section>
    <section v-else-if="visible.length === 0" class="hint">当前没有工单。</section>

    <div v-else class="ticket-list">
      <article v-for="t in visible" :key="t.id" class="ticket-card" :class="{ resolved: t.resolved }">
        <header class="ticket-head">
          <span class="ticket-status" :class="t.resolved ? 'ok' : 'open'">
            {{ t.resolved ? '已解决' : '待处理' }}
          </span>
          <span class="ticket-queue">{{ t.queue }}</span>
          <time>{{ t.created_at.slice(0, 16).replace('T', ' ') }}</time>
        </header>
        <p class="ticket-reason">{{ t.reason }}</p>
        <footer class="ticket-foot">
          <span>队列 ETA {{ t.eta }}</span>
          <span v-if="t.scenario" class="scenario-tag">scenario: {{ t.scenario }}</span>
          <button
            v-if="!t.resolved"
            class="link-btn ok"
            @click="resolve(t.id)"
          >标记已解决</button>
        </footer>
      </article>
    </div>
  </main>
</template>

<style scoped>
.admin-page { padding: 24px; max-width: 960px; margin: 0 auto; }
.admin-header { margin-bottom: 16px; }
.admin-header h1 { margin: 0; font-size: 22px; }
.hint { color: #7a7a7a; font-size: 13px; margin: 8px 0; }
.admin-stats { display: flex; gap: 20px; font-size: 14px; color: #333; margin-bottom: 16px; }
.admin-stats strong { color: #2b6cb0; font-size: 18px; margin-right: 4px; }
.filter-row { margin-bottom: 16px; }
.tab {
  background: transparent; border: 1px solid #d0d0d0; padding: 6px 14px;
  border-radius: 20px; margin-right: 8px; cursor: pointer; font-size: 13px;
}
.tab.active { background: #2b6cb0; color: #fff; border-color: #2b6cb0; }
.ticket-list { display: flex; flex-direction: column; gap: 10px; }
.ticket-card {
  border: 1px solid #e4e4e4; border-radius: 8px; padding: 14px 18px;
  background: #fff;
}
.ticket-card.resolved { background: #f8f9fa; opacity: 0.75; }
.ticket-head { display: flex; gap: 12px; align-items: center; margin-bottom: 6px; font-size: 12px; color: #7a7a7a; }
.ticket-status {
  padding: 2px 8px; border-radius: 4px; font-size: 11px; font-weight: 600;
}
.ticket-status.open { background: #fef3c7; color: #92400e; }
.ticket-status.ok { background: #d1fae5; color: #065f46; }
.ticket-queue { font-weight: 500; color: #333; }
.ticket-reason { margin: 6px 0 10px; font-size: 14px; line-height: 1.5; color: #222; }
.ticket-foot {
  display: flex; gap: 12px; align-items: center; font-size: 12px; color: #7a7a7a;
  justify-content: space-between;
}
.scenario-tag {
  background: #f1f5f9; padding: 2px 8px; border-radius: 4px; font-family: ui-monospace, monospace;
}
.link-btn { background: none; border: 0; cursor: pointer; font-size: 13px; padding: 2px 8px; }
.link-btn.ok { color: #065f46; }
.link-btn.ok:hover { text-decoration: underline; }
</style>
