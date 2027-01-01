<script setup lang="ts">
import { computed, ref } from 'vue'
import type { Citation } from '../../types'
import { citationKey } from '../../services/citations'
import Icon from '../Icon.vue'

const props = defineProps<{
  citations: Citation[]
  originRunId?: string | null
  selectedCitationId?: string
  selectedCitationKey?: string
}>()

const emit = defineEmits<{
  citation: [citation: Citation]
  preview: [citation: Citation]
}>()

const expanded = ref(false)
const channelLabels: Record<string, string> = {
  hybrid: '混合重排',
  dense: '语义向量',
  bm25: '关键词 BM25',
  parent_child: '上下文扩展',
}

const visibleCitations = computed(() =>
  expanded.value || props.citations.length <= 3 ? props.citations : props.citations.slice(0, 3),
)

function pageLabel(c: Citation) {
  if (!c.pageStart) return ''
  return c.pageEnd && c.pageEnd > c.pageStart ? `P.${c.pageStart}-${c.pageEnd}` : `P.${c.pageStart}`
}

function rankOf(c: Citation, idx: number) {
  return c.rerankRank ?? c.sourceNumber ?? idx + 1
}

function isSelected(c: Citation) {
  if (props.selectedCitationKey) return citationKey(c) === props.selectedCitationKey
  return props.selectedCitationId === c.id
}

function scorePct(score?: number) {
  if (typeof score !== 'number' || !Number.isFinite(score)) return null
  const clamped = Math.max(0, Math.min(1, score))
  return Math.round(clamped * 100)
}
</script>

<template>
  <section v-if="citations.length" class="reranked-deck" aria-label="重排知识来源与溯源证据">
    <header class="deck-header">
      <div class="deck-title-group">
        <Icon name="book-open" :size="15" />
        <strong>重排原始知识来源</strong>
        <span class="deck-count tabular">{{ citations.length }} 条</span>
      </div>
      <span class="deck-hint">按交叉编码器相关性排序，支持直达原件页图与框选高亮</span>
    </header>

    <div class="deck-list">
      <article
        v-for="(item, idx) in visibleCitations"
        :key="`${citationKey(item)}:${idx}`"
        :class="['deck-card', { 'is-selected': isSelected(item), 'is-top': rankOf(item, idx) === 1 }]"
      >
        <div class="deck-card-head">
          <span :class="['rank-badge tabular', { 'is-top': rankOf(item, idx) === 1 }]">#{{ rankOf(item, idx) }}</span>
          <strong class="deck-doc-title" :title="item.title">{{ item.title }}</strong>
          <span v-if="item.retrievalChannel" class="channel-chip">{{ channelLabels[item.retrievalChannel] ?? item.retrievalChannel }}</span>
          <span v-if="pageLabel(item)" class="page-chip tabular">{{ pageLabel(item) }}</span>
        </div>

        <div v-if="scorePct(item.rerankScore) !== null" class="score-row">
          <span class="score-label">精排相关度</span>
          <div class="score-track" aria-hidden="true">
            <div class="score-fill" :style="{ width: `${scorePct(item.rerankScore)}%` }"></div>
          </div>
          <span class="score-val tabular">{{ scorePct(item.rerankScore) }}%</span>
        </div>

        <p class="deck-excerpt">{{ item.text }}</p>

        <div class="deck-actions">
          <button
            type="button"
            class="deck-btn secondary"
            @click="emit('citation', { ...item, originRunId: originRunId ?? undefined })"
          >
            侧栏看原文
          </button>
          <button
            type="button"
            :class="['deck-btn', item.hasBbox || item.skuId ? 'primary' : 'secondary']"
            @click="emit('preview', { ...item, originRunId: originRunId ?? undefined })"
          >
            {{ item.hasBbox ? '原件页面与框选预览 ↗' : '原件页面预览 ↗' }}
          </button>
        </div>
      </article>
    </div>

    <button
      v-if="citations.length > 3"
      type="button"
      class="deck-toggle"
      @click="expanded = !expanded"
    >
      {{ expanded ? '收起多余来源' : `展开全部 ${citations.length} 条重排来源` }}
    </button>
  </section>
</template>

<style scoped>
.reranked-deck {
  margin-top: 12px;
  padding: 12px;
  border: 1px solid var(--color-border);
  border-radius: 10px;
  background: var(--color-surface-subtle);
  display: grid;
  gap: 10px;
}
.deck-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 6px 12px;
}
.deck-title-group {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  color: var(--color-text);
}
.deck-count {
  font-size: 11px;
  font-weight: 600;
  color: var(--color-primary);
  background: var(--color-selected);
  border-radius: 999px;
  padding: 1px 7px;
}
.deck-hint {
  font-size: 11.5px;
  color: var(--color-secondary);
}
.deck-list {
  display: grid;
  gap: 8px;
}
.deck-card {
  border: 1px solid var(--color-border);
  border-radius: 8px;
  background: var(--color-surface);
  padding: 10px 12px;
  display: grid;
  gap: 7px;
  transition: border-color 0.16s ease, box-shadow 0.16s ease;
}
.deck-card:hover {
  border-color: color-mix(in srgb, var(--color-primary) 45%, var(--color-border));
}
.deck-card.is-selected {
  border-color: var(--color-primary);
  box-shadow: 0 0 0 2px color-mix(in srgb, var(--color-primary) 16%, transparent);
}
.deck-card-head {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}
.rank-badge {
  font-size: 11px;
  font-weight: 700;
  padding: 1px 6px;
  border-radius: 4px;
  background: var(--color-surface-subtle);
  color: var(--color-secondary);
  border: 1px solid var(--color-border);
}
.rank-badge.is-top {
  background: var(--color-success-bg);
  color: var(--color-success);
  border-color: var(--color-success-border);
}
.deck-doc-title {
  flex: 1;
  min-width: 140px;
  font-size: 13px;
  color: var(--color-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.channel-chip {
  font-size: 11px;
  color: var(--color-primary);
  background: var(--color-selected);
  border: 1px solid var(--color-primary-border);
  border-radius: 999px;
  padding: 1px 7px;
  white-space: nowrap;
}
.page-chip {
  font-size: 11px;
  font-weight: 600;
  color: var(--color-warning);
  background: var(--color-warning-bg);
  border: 1px solid var(--color-warning-border);
  border-radius: 4px;
  padding: 1px 6px;
  white-space: nowrap;
}
.score-row {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 11px;
  color: var(--color-secondary);
}
.score-track {
  flex: 1;
  max-width: 160px;
  height: 5px;
  border-radius: 999px;
  background: var(--color-border);
  overflow: hidden;
}
.score-fill {
  height: 100%;
  border-radius: 999px;
  background: var(--color-primary);
}
.score-val {
  font-weight: 600;
  color: var(--color-text);
}
.deck-excerpt {
  margin: 0;
  font-size: 12.5px;
  line-height: 1.55;
  color: var(--color-secondary);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.deck-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}
.deck-btn {
  height: 28px;
  padding: 0 10px;
  border-radius: 6px;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  border: 1px solid var(--color-border);
}
.deck-btn.secondary {
  background: var(--color-surface);
  color: var(--color-text);
}
.deck-btn.secondary:hover {
  border-color: var(--color-primary);
  color: var(--color-primary);
}
.deck-btn.primary {
  background: var(--color-primary);
  border-color: var(--color-primary);
  color: var(--color-on-primary);
}
.deck-btn.primary:hover {
  filter: brightness(0.95);
}
.deck-toggle {
  justify-self: center;
  border: 1px solid var(--color-border);
  background: var(--color-surface);
  color: var(--color-primary);
  border-radius: 999px;
  font-size: 12px;
  font-weight: 500;
  padding: 4px 14px;
  cursor: pointer;
}
.tabular { font-variant-numeric: tabular-nums; }
</style>
