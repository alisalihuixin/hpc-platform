<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { fetchSourceDoc, findDocSync, type SourceDoc } from '@/shared/source-client'
import type { CitationMeta } from '@shared/protocol'

const props = defineProps<{
  open: boolean
  citation: CitationMeta | null
}>()

const emit = defineEmits<{
  close: []
}>()

// Always resolve sync first (static corpus or memo) so the sheet renders immediately.
// If backend returns a fresher doc, the sheet re-renders with it.
const doc = ref<SourceDoc | undefined>(undefined)
const bodyRef = ref<HTMLElement | null>(null)

watch(
  () => [props.open, props.citation?.docId],
  async ([open]) => {
    if (!open || !props.citation) {
      doc.value = undefined
      return
    }
    const staticFallback = findDocSync(props.citation.docId)
    doc.value = staticFallback
    // Kick off async fetch — overwrites memo + doc.value when ready.
    const fresh = await fetchSourceDoc(props.citation.docId)
    if (fresh && doc.value !== fresh) doc.value = fresh
    // Scroll to anchor after render
    await nextTick()
    const anchor = props.citation?.anchor
    if (!anchor) return
    const target = bodyRef.value?.querySelector(`[data-anchor="${anchor}"]`)
    target?.scrollIntoView({ block: 'center', behavior: 'smooth' })
  },
)

function onKeydown(event: KeyboardEvent): void {
  if (event.key === 'Escape' && props.open) emit('close')
}

onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
</script>

<template>
  <Teleport to="body">
    <Transition name="sheet">
      <div v-if="open && citation && doc" class="sheet-root">
        <div class="sheet-backdrop" @click="emit('close')"></div>

        <aside class="sheet" role="dialog" aria-modal="true" aria-label="来源原文">
          <header class="sheet-head">
            <span class="sheet-category">{{ doc.category }}</span>
            <h3>{{ doc.title }}</h3>
            <button type="button" class="sheet-close" aria-label="关闭" @click="emit('close')">
              ×
            </button>
          </header>

          <div class="sheet-meta">
            <span>更新于 {{ doc.updatedAt }}</span>
            <span>命中段落 {{ citation.anchor }}</span>
            <span>相似度 {{ Math.round(citation.score * 100) }}%</span>
          </div>

          <div ref="bodyRef" class="sheet-body">
            <p class="sheet-hint">回答中的结论来自以下段落，已为你高亮：</p>
            <article
              v-for="paragraph in doc.paragraphs"
              :key="paragraph.anchor"
              :data-anchor="paragraph.anchor"
              class="source-paragraph"
              :class="{ 'is-active': paragraph.anchor === citation.anchor }"
            >
              <h4>{{ paragraph.heading }}</h4>
              <p>{{ paragraph.text }}</p>
            </article>
          </div>

          <footer class="sheet-foot">
            <RouterLink
              class="primary-link"
              :to="`/sources/${doc.id}#${citation.anchor}`"
              @click="emit('close')"
            >
              打开原文页 →
            </RouterLink>
          </footer>
        </aside>
      </div>
    </Transition>
  </Teleport>
</template>
