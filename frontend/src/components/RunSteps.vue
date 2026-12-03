<script setup lang="ts">
import type { Run } from '../types'
import { statusLabels } from '../platform'
import Icon from './Icon.vue'

defineProps<{ run: Run; expanded?: boolean }>()
</script>

<template>
  <details class="run-steps" :open="expanded || ['running', 'queued', 'cancelling'].includes(run.status)">
    <summary><span class="step-summary"><span :class="['status-dot', run.status]"></span>{{ statusLabels[run.status] }}<span class="muted small">{{ run.steps.filter(step => step.status === 'completed').length }} / {{ run.steps.length }} 步</span></span><Icon name="chevron-right" :size="16" /></summary>
    <ol><li v-for="(step, index) in run.steps" :key="step.title" :class="step.status"><span class="step-index"><Icon v-if="step.status === 'completed'" name="check" :size="14" /><template v-else>{{ String(index + 1).padStart(2, '0') }}</template></span><span>{{ step.title }}</span><small>{{ step.status === 'completed' ? '完成' : step.status === 'failed' ? '失败' : step.status === 'running' ? (run.source === 'demo' ? '演示执行中' : '执行中') : '待执行' }}</small></li></ol>
  </details>
</template>
