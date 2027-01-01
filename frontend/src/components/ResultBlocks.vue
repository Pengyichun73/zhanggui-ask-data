<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { copy } from '../platform'
import type { Block, Citation } from '../types'
import { citationKey } from '../services/citations'
import { normalizeResultBlocks } from '../services/result-contract'
import Icon from './Icon.vue'
import TextBlock from './blocks/TextBlock.vue'
import TableBlock from './blocks/TableBlock.vue'
import SqlBlock from './blocks/SqlBlock.vue'
import CitationBlock from './blocks/CitationBlock.vue'
import ArtifactBlock from './blocks/ArtifactBlock.vue'
import OptionsBlock from './blocks/OptionsBlock.vue'
import AnalyticsResult from './AnalyticsResult.vue'
import CatalogBlock from './blocks/CatalogBlock.vue'
import FigureGalleryBlock from './blocks/FigureGalleryBlock.vue'
import RerankedSourceDeck from './blocks/RerankedSourceDeck.vue'
import { figureReferences, orderFigureBlocks } from '../services/figures'

const props = defineProps<{ blocks: Block[]; selectedCitationId?: string; selectedCitationKey?: string; originRunId?: string | null; streaming?: boolean; displayFrozen?: boolean }>()
const emit = defineEmits<{ citation: [citation: Citation]; preview: [citation: Citation] }>()
const copied = ref(false)
let copyTimer: number | undefined
onBeforeUnmount(() => { if (copyTimer) window.clearTimeout(copyTimer) })
function showCitation(citation: Citation) { emit('citation', { ...citation, originRunId: props.originRunId ?? undefined }) }
function showPreview(citation: Citation) { emit('preview', { ...citation, originRunId: props.originRunId ?? undefined }) }
const normalized = computed(() => normalizeResultBlocks(props.blocks))
const displayBlocks = computed<Block[]>(previous => {
  const figures = normalized.value.flatMap(block => block.type === 'figure_gallery' ? block.figures : [])
  return normalized.value.map((block, index) => {
    if (block.type !== 'text' || !figures.length) return block
    const text = figureReferences(block.text, figures)
    const cached = previous?.[index]
    if (block.deliveryState === 'completed' && block.id && block.deliveryVersion && cached?.type === 'text'
      && cached.id === block.id && cached.deliveryVersion === block.deliveryVersion && cached.text === text
      && cached.deliveryState === 'completed' && cached.citations === block.citations) return cached
    return { ...block, text }
  })
})
const renderedBlocks = computed(() => orderFigureBlocks(displayBlocks.value.filter(block => !['chart', 'metric', 'citation'].includes(block.type)
  && (block.type !== 'figure_gallery' || (!props.displayFrozen && (block.figures.length > 0 || block.status === 'loading' || block.status === 'fallback'))))))
function figureOffset(index: number) {
  return renderedBlocks.value.slice(0, index).reduce((total, block) => total + (block.type === 'figure_gallery' ? block.figures.length : 0), 0)
}
const extensionIndex = computed(() => renderedBlocks.value.findIndex(block => block.type === 'unsupported'))
const presentations = computed(() => {
  const grouped = new Map<string, { metrics: Extract<Block, { type: 'metric' }>[]; charts: Extract<Block, { type: 'chart' }>[] }>()
  for (const block of displayBlocks.value) {
    if (block.type !== 'metric' && block.type !== 'chart') continue
    const group = grouped.get(block.tableId) ?? { metrics: [], charts: [] }
    if (block.type === 'metric' && !group.metrics.some(item => item.columnKey === block.columnKey)) group.metrics.push(block)
    if (block.type === 'chart' && !group.charts.some(item => item.series[0]?.columnKey === block.series[0]?.columnKey)) group.charts.push(block)
    grouped.set(block.tableId, group)
  }
  return grouped
})
const citations = computed<Citation[]>(previous => {
  const next = displayBlocks.value.flatMap(block => block.type === 'citation' ? [block.citation] : [])
  return previous && next.length === previous.length && next.every((item, index) => item === previous[index]) ? previous : next
})
const sourceBlocks = computed(() => displayBlocks.value.flatMap(block => block.type === 'citation' ? [block] : []).map((block, index) => ({ block,
  number: Number.isSafeInteger(block.citation.sourceNumber) && block.citation.sourceNumber! > 0 ? block.citation.sourceNumber! : index + 1,
  key: `${citationKey(block.citation)}:${index}`,
})))
const keyedBlocks = computed(() => {
  const identities = renderedBlocks.value.map(block => {
    if (block.id) return `block:${block.id}`
    if (block.type === 'table' && block.id) return `table:${block.id}`
    if (block.type === 'options') return block.target.kind === 'input'
      ? `input:${block.target.interactionId}:${block.target.interactionVersion}`
      : `action:${block.target.actionId}:${block.target.serviceVersion}`
    return undefined
  })
  const counts = new Map<string, number>()
  for (const id of identities) if (id) counts.set(id, (counts.get(id) ?? 0) + 1)
  return renderedBlocks.value.map((block, index) => {
    return { block, index,
      key: identities[index] && counts.get(identities[index]!) === 1 ? identities[index]! : `position:${block.type}:${index}` }
  })
})
const canCopy = computed(() => displayBlocks.value.some(block =>
  (block.type === 'text' && block.text) || block.type === 'table' || block.type === 'citation'
  || (block.type === 'figure_gallery' && block.figures.length)))
async function copyAnswer() {
  const blocks = displayBlocks.value
  const content = blocks.map(block => {
    if (block.type === 'text') return block.text
    if (block.type === 'table') return [block.columns.map(column => column.label).join('\t'), ...block.rows.map(row => block.columns.map(column => row[column.key] ?? '').join('\t'))].join('\n')
    if (block.type === 'citation') return `[来源] ${block.citation.title} / ${block.citation.section}`
    if (block.type === 'figure_gallery') return block.figures.map(figure => `[图示 · P.${figure.page}] ${figure.caption}`).join('\n')
    return ''
  }).filter(Boolean).join('\n\n')
  if (!content) return
  copied.value = false
  if (!await copy(content) || blocks !== displayBlocks.value) return
  copied.value = true
  if (copyTimer) window.clearTimeout(copyTimer)
  copyTimer = window.setTimeout(() => { copied.value = false }, 1800)
}
</script>

<template>
  <div class="result-blocks">
    <template v-for="{ block, index, key } in keyedBlocks" :key="key">
      <TextBlock v-if="block.type === 'text'" :block="block" :citations="citations" :selected-citation-id="selectedCitationId" :selected-citation-key="selectedCitationKey" :streaming="streaming" :display-frozen="displayFrozen" @citation="showCitation" />
      <FigureGalleryBlock v-else-if="block.type === 'figure_gallery'" :block="block" :origin-run-id="originRunId" :number-offset="figureOffset(index)" />
      <AnalyticsResult v-else-if="block.type === 'table' && block.dataset && presentations.has(block.id ?? '')" :table="block" :metrics="presentations.get(block.id ?? '')?.metrics ?? []" :charts="presentations.get(block.id ?? '')?.charts ?? []" />
      <TableBlock v-else-if="block.type === 'table'" :block="block" />
      <SqlBlock v-else-if="block.type === 'sql'" :block="block" />
      <ArtifactBlock v-else-if="block.type === 'artifact'" :block="block" />
      <OptionsBlock v-else-if="block.type === 'options'" :block="block" />
      <CatalogBlock v-else-if="block.type === 'product_cards' || block.type === 'ui_action'" :block="block" :origin-run-id="originRunId" :display-frozen="displayFrozen" />
      <p v-else-if="index === extensionIndex" class="muted small">扩展展示暂不可用，请查看本次查询保留的 SQL、表格或其他结果。</p>
    </template>
    <div v-if="sourceBlocks.length" class="citation-strip" role="group" aria-label="回答来源，点击图标预览原文"><span class="citation-strip-label">来源</span><CitationBlock v-for="source in sourceBlocks" :key="source.key" :block="source.block" :index="source.number" :origin-run-id="originRunId" :selected-citation-id="selectedCitationId" :selected-citation-key="selectedCitationKey" @citation="showCitation" /></div>
    <RerankedSourceDeck
      v-if="citations.length"
      :citations="citations"
      :origin-run-id="originRunId"
      :selected-citation-id="selectedCitationId"
      :selected-citation-key="selectedCitationKey"
      @citation="showCitation"
      @preview="showPreview"
    />
    <button v-if="canCopy" type="button" :class="['text-button', 'copy-answer', { 'is-copied': copied }]" @click="copyAnswer"><Icon :name="copied ? 'check' : 'file-text'" :size="15" /><span>{{ copied ? '已复制回答' : '复制回答' }}</span></button>
  </div>
</template>
