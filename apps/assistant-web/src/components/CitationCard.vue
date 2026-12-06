<script setup lang="ts">
import type { CitationMeta } from '@shared/protocol'

defineProps<{
  citation: CitationMeta
  index: number
}>()

const emit = defineEmits<{
  select: [citation: CitationMeta]
}>()
</script>

<template>
  <button type="button" class="citation-card" @click="emit('select', citation)">
    <span class="citation-top">
      <span class="citation-index">[{{ index + 1 }}]</span>
      <span class="citation-score">{{ Math.round(citation.score * 100) }}% 匹配</span>
    </span>
    <span class="citation-title">{{ citation.title }}</span>
    <span class="citation-snippet">{{ citation.snippet }}</span>
    <span class="citation-link">查看原文 →</span>
  </button>
</template>
