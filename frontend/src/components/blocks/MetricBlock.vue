<script setup lang="ts">
import { computed } from 'vue'
import type { AnalyticsDataset, Block } from '../../types'

const props = defineProps<{ dataset: AnalyticsDataset; block: Extract<Block, { type: 'metric' }> }>()
const column = computed(() => props.dataset.columns.find(column => column.key === props.block.columnKey))
const value = computed(() => props.dataset.rows[props.block.rowIndex]?.[props.block.columnKey] ?? null)
const precision = computed(() => column.value?.precision === 'approximate' ? '近似值' : column.value?.dataType === 'integer' ? '精确整数' : '精确数值')
</script>

<template>
  <article v-if="column && value !== null" class="bi-metric">
    <h3>{{ column.label }}</h3>
    <p class="bi-metric-value">{{ value }}</p>
    <div class="bi-metric-meta"><span class="badge">{{ column.unit ? `单位：${column.unit}` : '单位未确认' }}</span><span class="badge">{{ precision }}</span></div>
  </article>
</template>
