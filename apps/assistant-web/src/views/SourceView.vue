<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { findDoc } from '@shared/corpus'

const route = useRoute()

const doc = computed(() => findDoc(String(route.params.id)))
const activeAnchor = computed(() => route.hash.replace('#', ''))

onMounted(() => {
  if (!activeAnchor.value) return
  const target = document.querySelector(`[data-anchor="${activeAnchor.value}"]`)
  target?.scrollIntoView({ block: 'center' })
})
</script>

<template>
  <main class="source-page">
    <div class="source-doc">
      <nav class="breadcrumb">
        <RouterLink to="/">智能问答</RouterLink>
        <span>/</span>
        <span>原文库</span>
        <template v-if="doc">
          <span>/</span>
          <span>{{ doc.category }}</span>
        </template>
      </nav>

      <template v-if="doc">
        <header class="source-head">
          <span class="sheet-category">{{ doc.category }}</span>
          <h1>{{ doc.title }}</h1>
          <p class="source-meta">
            更新于 {{ doc.updatedAt }} · 共 {{ doc.paragraphs.length }} 节
            <template v-if="activeAnchor">· 已定位到 {{ activeAnchor }}</template>
          </p>
        </header>

        <article class="source-body">
          <section
            v-for="paragraph in doc.paragraphs"
            :key="paragraph.anchor"
            :data-anchor="paragraph.anchor"
            class="source-paragraph"
            :class="{ 'is-active': paragraph.anchor === activeAnchor }"
          >
            <h2>{{ paragraph.heading }}</h2>
            <p>{{ paragraph.text }}</p>
          </section>
        </article>

        <footer class="source-foot">
          <RouterLink class="primary-link" to="/">← 返回智能问答</RouterLink>
        </footer>
      </template>

      <section v-else class="source-missing">
        <h1>未找到这篇文档</h1>
        <p>链接可能已失效，请回到问答页从引用卡片重新进入。</p>
        <RouterLink class="primary-link" to="/">← 返回智能问答</RouterLink>
      </section>
    </div>
  </main>
</template>
