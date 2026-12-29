<script setup lang="ts">
import type { Block, Citation } from '../../types'
import { computed } from 'vue'
import { citationKey, citationPages } from '../../services/citations'
import Icon from '../Icon.vue'

const props = defineProps<{ block: Extract<Block, { type: 'citation' }>; index: number; selectedCitationId?: string; selectedCitationKey?: string; originRunId?: string | null }>()
defineEmits<{ citation: [citation: Citation] }>()
const selected = computed(() => props.selectedCitationKey ? props.selectedCitationKey === citationKey(props.block.citation) : props.selectedCitationId === props.block.citation.id)
</script>

<template>
  <button type="button" :class="['citation-chip', { selected }]" :data-citation-key="citationKey(block.citation)" :aria-pressed="selected" :aria-expanded="selected" aria-controls="source-preview" :aria-label="`查看来源 ${index}：${block.citation.title}，${citationPages(block.citation)}`" :title="`${block.citation.title} · ${citationPages(block.citation)}`" @click="$emit('citation', { ...block.citation, originRunId: originRunId ?? undefined })"><span class="citation-chip-face"><Icon name="file-text" :size="14" /><span>{{ index }}</span></span></button>
</template>
