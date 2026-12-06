<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { API } from '@/shared/config'

interface Doc {
  id: number
  doc_id: string
  title: string
  body: string
  tags: string
  created_at: string
}

interface DocCreateForm {
  source_type: string
  source_id: string
  doc_id: string
  title: string
  body: string
  tags: string
}

const docs = ref<Doc[]>([])
const loading = ref(false)
const formOpen = ref(false)
const form = ref<DocCreateForm>({
  title: '', doc_id: '', body: '', tags: '', source_type: 'manual', source_id: 'manual',
})
const editingId = ref<string | null>(null)

const token = localStorage.getItem('hpc_admin_token') ?? ''
const headers: Record<string, string> = token ? { Authorization: `Bearer ${token}` } : {}

async function load() {
  loading.value = true
  try {
    const r = await fetch(API.docs, { headers })
    docs.value = r.ok ? await r.json() : []
  } finally {
    loading.value = false
  }
}

function openNew() {
  editingId.value = null
  form.value = { title: '', doc_id: '', body: '', tags: '', source_type: 'manual', source_id: 'manual' }
  formOpen.value = true
}

function openEdit(d: Doc) {
  editingId.value = d.doc_id
  form.value = {
    doc_id: d.doc_id, title: d.title, body: d.body, tags: d.tags,
    source_type: 'manual', source_id: 'manual',
  }
  formOpen.value = true
}

async function save() {
  if (!form.value.doc_id || !form.value.title || !form.value.body) return
  if (editingId.value) {
    await fetch(API.adminDoc(editingId.value), {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json', ...headers },
      body: JSON.stringify({ title: form.value.title, body: form.value.body, tags: form.value.tags }),
    })
  } else {
    await fetch(API.adminDocs, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...headers },
      body: JSON.stringify(form.value),
    })
  }
  formOpen.value = false
  await load()
}

async function remove(docId: string) {
  if (!confirm(`删除文档 ${docId}？引用它的 citation 也会被清掉。`)) return
  await fetch(API.adminDoc(docId), { method: 'DELETE', headers })
  await load()
}

onMounted(load)
</script>

<template>
  <main class="admin-page">
    <div class="admin-header">
      <h1>知识库管理</h1>
      <p v-if="!token" class="hint">未登录 admin — 后端写接口会返回 403。本地开发直接用 Vite mock 或给浏览器 localStorage 写 hpc_admin_token 即可。</p>
      <button class="primary-btn" @click="openNew">+ 新建原文</button>
    </div>

    <section v-if="loading" class="hint">加载中…</section>

    <section v-else-if="docs.length === 0" class="hint">还没有原文。点「新建原文」添加第一篇。</section>

    <table v-else class="admin-table">
      <thead>
        <tr><th>doc_id</th><th>标题</th><th>标签</th><th>段落</th><th>创建</th><th></th></tr>
      </thead>
      <tbody>
        <tr v-for="d in docs" :key="d.id">
          <td><code>{{ d.doc_id }}</code></td>
          <td>{{ d.title }}</td>
          <td><span class="tags">{{ d.tags }}</span></td>
          <td>{{ d.body.split(/\n\s*\n/).filter(Boolean).length }}</td>
          <td>{{ d.created_at.slice(0, 10) }}</td>
          <td>
            <button class="link-btn" @click="openEdit(d)">编辑</button>
            <button class="link-btn danger" @click="remove(d.doc_id)">删除</button>
          </td>
        </tr>
      </tbody>
    </table>

    <Teleport to="body">
      <Transition name="sheet">
        <div v-if="formOpen" class="modal-root">
          <div class="modal-backdrop" @click="formOpen = false"></div>
          <aside class="modal">
            <header class="modal-head">
              <h2>{{ editingId ? '编辑原文' : '新建原文' }}</h2>
              <button class="sheet-close" @click="formOpen = false">×</button>
            </header>
            <div class="modal-body">
              <label>doc_id
                <input v-model="form.doc_id" :disabled="!!editingId" placeholder="scheduling" />
              </label>
              <label>source_type
                <input v-model="form.source_type" :disabled="!!editingId" placeholder="runbook / manual / project1_doc" />
              </label>
              <label>title
                <input v-model="form.title" placeholder="调度队列说明" />
              </label>
              <label>tags（逗号分隔）
                <input v-model="form.tags" placeholder="scheduling,队列" />
              </label>
              <label>正文（段落用空行分隔）
                <textarea v-model="form.body" rows="10" placeholder="第一段。\n\n第二段。"></textarea>
              </label>
            </div>
            <footer class="modal-foot">
              <button class="primary-btn" @click="save">保存</button>
              <button class="ghost-btn" @click="formOpen = false">取消</button>
            </footer>
          </aside>
        </div>
      </Transition>
    </Teleport>
  </main>
</template>

<style scoped>
.admin-page { padding: 24px; max-width: 1100px; margin: 0 auto; }
.admin-header { display: flex; align-items: baseline; gap: 16px; margin-bottom: 20px; }
.admin-header h1 { margin: 0; font-size: 22px; }
.hint { color: #7a7a7a; font-size: 13px; margin: 12px 0; }
.primary-btn {
  background: #2b6cb0; color: #fff; border: 0; padding: 8px 16px; border-radius: 6px;
  cursor: pointer; font-size: 14px;
}
.primary-btn:hover { background: #1e4e8c; }
.ghost-btn {
  background: transparent; border: 1px solid #d0d0d0; padding: 8px 16px;
  border-radius: 6px; cursor: pointer; font-size: 14px;
}
.admin-table { width: 100%; border-collapse: collapse; font-size: 14px; }
.admin-table th, .admin-table td { padding: 10px 12px; text-align: left; border-bottom: 1px solid #eee; }
.admin-table th { background: #fafafa; font-weight: 600; }
.admin-table code { background: #f1f5f9; padding: 2px 6px; border-radius: 4px; font-size: 12px; }
.tags { color: #7a7a7a; font-size: 12px; }
.link-btn {
  background: none; border: 0; color: #2b6cb0; cursor: pointer; padding: 4px 8px;
}
.link-btn.danger { color: #c53030; }

.modal-root { position: fixed; inset: 0; z-index: 1000; }
.modal-backdrop { position: absolute; inset: 0; background: rgba(0,0,0,0.3); }
.modal {
  position: absolute; right: 0; top: 0; bottom: 0; width: 480px;
  background: #fff; box-shadow: -4px 0 20px rgba(0,0,0,0.15);
  display: flex; flex-direction: column;
}
.modal-head, .modal-foot { padding: 16px 20px; border-bottom: 1px solid #eee; }
.modal-foot { border-top: 1px solid #eee; border-bottom: 0; display: flex; gap: 10px; justify-content: flex-end; }
.modal-body { padding: 16px 20px; overflow-y: auto; flex: 1; }
.modal label { display: block; margin-bottom: 14px; font-size: 13px; color: #333; }
.modal input, .modal textarea {
  width: 100%; box-sizing: border-box; margin-top: 4px; padding: 8px 10px;
  border: 1px solid #d0d0d0; border-radius: 6px; font: inherit; resize: vertical;
}
.modal textarea { min-height: 140px; font-family: inherit; }
.sheet-close {
  background: none; border: 0; font-size: 22px; cursor: pointer; float: right;
}
</style>
