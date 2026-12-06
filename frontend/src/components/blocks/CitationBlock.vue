<script setup lang="ts">
import type { Block, Citation } from '../../types'
import { computed } from 'vue'
import { citationKey, citationPages } from '../../services/citations'
import Icon from '../Icon.vue'
import OriginalAccess from '../OriginalAccess.vue'

const props = defineProps<{ block: Extract<Block, { type: 'citation' }>; index: number; selectedCitationId?: string; selectedCitationKey?: string; originRunId?: string | null }>()
defineEmits<{ citation: [citation: Citation] }>()
const selected = computed(() => props.selectedCitationKey ? props.selectedCitationKey === citationKey(props.block.citation) : props.selectedCitationId === props.block.citation.id)
</script>

<template>
  <section class="citation-source" aria-label="回答来源">
    <button :class="['citation-card', { selected }]" :aria-pressed="selected" @click="$emit('citation', block.citation)"><span class="citation-number">{{ index }}</span><span><strong>来源：{{ block.citation.title }}</strong><small>{{ block.citation.section ? `${block.citation.section} · ` : '' }}{{ citationPages(block.citation) }} · 查看来源</small></span><Icon name="chevron-right" :size="18" /></button>
    <OriginalAccess v-if="originRunId" :citation="{ ...block.citation, originRunId }" />
  </section>
</template>
