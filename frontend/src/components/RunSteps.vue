<script setup lang="ts">
import { computed } from 'vue'
import type { Run, Step } from '../types'
import { runStatusClass, runStatusLabel } from '../platform'
import { queueWaitLabel, runActivityLabel } from '../services/run-events'
import Icon from './Icon.vue'

const props = defineProps<{ run: Run; expanded?: boolean }>()
const active = computed(() => ['running', 'queued', 'cancelling'].includes(props.run.status))
const measuredSteps = computed(() => props.run.steps.filter(step => typeof step.durationMs === 'number' && Number.isFinite(step.durationMs) && step.durationMs >= 0))
const measuredTotal = computed(() => measuredSteps.value.reduce((total, step) => total + (step.durationMs ?? 0), 0))
const unmeasuredCount = computed(() => props.run.steps.length - measuredSteps.value.length)
function durationLabel(value: number | undefined): string {
  if (typeof value !== 'number' || !Number.isFinite(value) || value < 0) return '未记录耗时'
  if (value < 1000) return `${Math.round(value)} ms`
  return `${(value / 1000).toFixed(2)} 秒`
}
function barWidth(value: number | undefined): string {
  if (typeof value !== 'number' || !Number.isFinite(value) || value < 0 || measuredTotal.value <= 0) return '0%'
  return `${Math.max(6, value / measuredTotal.value * 100)}%`
}
function stepLabel(step: Step): string {
  if (step.status === 'completed') return '完成'
  if (step.status === 'failed') return '失败'
  if (step.status === 'running') return active.value ? (props.run.source === 'demo' ? '演示执行中' : '执行中') : '最后记录为执行中'
  return active.value ? '待执行' : '记录为待执行'
}
</script>

<template>
  <details class="run-steps" :open="expanded || active || ['failed', 'interrupted'].includes(run.status)">
    <summary><span class="step-summary" aria-live="polite" aria-atomic="true"><span :class="['status-dot', runStatusClass(run)]" aria-hidden="true"></span>{{ runStatusLabel(run) }}<span v-if="active" class="muted small">{{ runActivityLabel(run) }}</span><span v-if="queueWaitLabel(run.queueWaitMs)" class="muted small">{{ queueWaitLabel(run.queueWaitMs) }}</span><span v-if="run.steps.length" class="muted small">已记录 {{ run.steps.length }} 步 · 完成 {{ run.steps.filter(step => step.status === 'completed').length }} 步</span><span v-else class="muted small">未提供步骤记录</span></span><Icon name="chevron-right" :size="16" /></summary>
    <ol v-if="run.steps.length"><li v-for="(step, index) in run.steps" :key="step.id ? `step:${step.id}` : `title:${step.title}:${index}`" :class="[step.status, { 'is-recorded': !active && step.status === 'running' }]"><span class="step-index" aria-hidden="true"><Icon v-if="step.status === 'completed'" name="check" :size="14" /><template v-else>{{ String(index + 1).padStart(2, '0') }}</template></span><span class="step-title">{{ step.title }}</span><small>{{ stepLabel(step) }} · {{ durationLabel(step.durationMs) }}</small></li></ol>
    <section v-if="measuredSteps.length" class="run-waterfall" aria-label="执行步骤耗时分布">
      <div class="run-waterfall-heading"><span>耗时分布</span><small>仅展示服务端实际记录的步骤耗时</small></div>
      <div v-for="(step, index) in run.steps" :key="`waterfall:${step.id ?? step.title}:${index}`" class="run-waterfall-row">
        <span class="run-waterfall-label">{{ step.title }}</span>
        <span class="run-waterfall-track"><span v-if="step.durationMs !== undefined" class="run-waterfall-bar" :class="step.status" :style="{ width: barWidth(step.durationMs) }"></span><span v-else class="run-waterfall-unavailable">未记录</span></span>
        <small>{{ durationLabel(step.durationMs) }}</small>
      </div>
      <p v-if="unmeasuredCount" class="run-waterfall-note">{{ unmeasuredCount }} 步没有服务端耗时字段，未估算其宽度。</p>
    </section>
    <p v-if="!run.steps.length" class="steps-empty">本次未提供执行步骤，不据此推断执行进度。</p>
    <p v-if="run.error && ['failed', 'interrupted'].includes(run.status)" class="steps-error" role="alert">{{ run.error }}</p>
  </details>
</template>
