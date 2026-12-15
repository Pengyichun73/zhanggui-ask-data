<script setup lang="ts">
import { computed } from 'vue'
import type { Run, Step } from '../types'
import { statusLabels } from '../platform'
import { queueWaitLabel, runActivityLabel } from '../services/run-events'
import Icon from './Icon.vue'

const props = defineProps<{ run: Run; expanded?: boolean }>()
const active = computed(() => ['running', 'queued', 'cancelling'].includes(props.run.status))
function stepLabel(step: Step): string {
  if (step.status === 'completed') return '完成'
  if (step.status === 'failed') return '失败'
  if (step.status === 'running') return active.value ? (props.run.source === 'demo' ? '演示执行中' : '执行中') : '最后记录为执行中'
  return active.value ? '待执行' : '记录为待执行'
}
</script>

<template>
  <details class="run-steps" :open="expanded || active">
    <summary><span class="step-summary" aria-live="polite" aria-atomic="true"><span :class="['status-dot', run.status]" aria-hidden="true"></span>{{ statusLabels[run.status] }}<span v-if="active" class="muted small">{{ runActivityLabel(run) }}</span><span v-if="queueWaitLabel(run.queueWaitMs)" class="muted small">{{ queueWaitLabel(run.queueWaitMs) }}</span><span v-if="run.steps.length" class="muted small">已记录 {{ run.steps.length }} 步 · 完成 {{ run.steps.filter(step => step.status === 'completed').length }} 步</span><span v-else class="muted small">未提供步骤记录</span></span><Icon name="chevron-right" :size="16" /></summary>
    <ol v-if="run.steps.length"><li v-for="(step, index) in run.steps" :key="step.id ? `step:${step.id}` : `title:${step.title}:${index}`" :class="[step.status, { 'is-recorded': !active && step.status === 'running' }]"><span class="step-index" aria-hidden="true"><Icon v-if="step.status === 'completed'" name="check" :size="14" /><template v-else>{{ String(index + 1).padStart(2, '0') }}</template></span><span class="step-title">{{ step.title }}</span><small>{{ stepLabel(step) }}</small></li></ol>
    <p v-else class="steps-empty">本次未提供执行步骤，不据此推断执行进度。</p>
  </details>
</template>
