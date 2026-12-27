<script setup lang="ts">
import { computed } from 'vue'
import type { Run, Step } from '../types'
import { runStatusClass, runStatusLabel } from '../platform'
import { queueWaitLabel, runActivityLabel } from '../services/run-events'

const props = defineProps<{ run: Run; expanded?: boolean }>()
const active = computed(() => ['running', 'queued', 'cancelling'].includes(props.run.status))
const completedCount = computed(() => props.run.steps.filter(step => step.status === 'completed').length)

function durationLabel(value: number | undefined): string {
  if (typeof value !== 'number' || !Number.isFinite(value) || value < 0) return ''
  if (value < 1000) return `${Math.round(value)}ms`
  return `${(value / 1000).toFixed(2)}s`
}
function stepClass(step: Step): string {
  if (step.status === 'completed') return 'is-done'
  if (step.status === 'failed') return 'is-failed'
  if (step.status === 'running') return 'is-running'
  return ''
}
</script>

<template>
  <details class="trace-card" :open="expanded || active || ['failed', 'interrupted'].includes(run.status)">
    <summary class="trace-summary">
      <span class="trace-summary-left" aria-live="polite" aria-atomic="true">
        <span :class="['status-dot', runStatusClass(run)]" aria-hidden="true"></span>
        <span>{{ runStatusLabel(run) }}</span>
        <span v-if="active" class="trace-sub">{{ runActivityLabel(run) }}</span>
        <span v-if="queueWaitLabel(run.queueWaitMs)" class="trace-sub">{{ queueWaitLabel(run.queueWaitMs) }}</span>
      </span>
      <span class="trace-pills">
        <span v-if="run.steps.length" class="badge">{{ completedCount }}/{{ run.steps.length }} 步</span>
        <span v-else class="badge">无步骤记录</span>
      </span>
    </summary>

    <div class="trace-detail">
      <div v-if="run.steps.length" class="trace-steps">
        <template v-for="(step, index) in run.steps" :key="step.id ? `step:${step.id}` : `title:${step.title}:${index}`">
          <span :class="['step-chip', stepClass(step)]">
            <span aria-hidden="true">{{ step.status === 'completed' ? '✓' : step.status === 'failed' ? '✕' : '•' }}</span>
            <span>{{ step.title }}</span>
            <small v-if="durationLabel(step.durationMs)">{{ durationLabel(step.durationMs) }}</small>
          </span>
          <span v-if="index < run.steps.length - 1" class="step-sep" aria-hidden="true">→</span>
        </template>
      </div>
      <p v-else class="trace-empty">本次未提供执行步骤，不据此推断执行进度。</p>
      <p v-if="run.error && ['failed', 'interrupted'].includes(run.status)" class="trace-error" role="alert">{{ run.error }}</p>
    </div>
  </details>
</template>

<style scoped>
.trace-card {
  border: 1px solid var(--color-border);
  border-radius: 8px;
  background: var(--color-surface);
  overflow: hidden;
}
.trace-summary {
  list-style: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding: 9px 12px;
  cursor: pointer;
  user-select: none;
  background: var(--color-surface-subtle);
}
.trace-summary::after {
  content: '';
  width: 7px;
  height: 7px;
  margin: 0 4px 3px;
  border-inline-end: 1.5px solid currentColor;
  border-bottom: 1.5px solid currentColor;
  transform: rotate(45deg);
  transition: transform var(--duration-micro) var(--ease-panel);
}
.trace-card[open] .trace-summary::after { transform: rotate(225deg); }
.trace-pills { margin-inline-start: auto; }
.trace-summary::-webkit-details-marker { display: none; }
.trace-summary-left {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--color-text);
}
.trace-sub {
  font-size: 12px;
  font-weight: 400;
  color: var(--color-secondary);
}
.trace-pills {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.trace-detail {
  padding: 11px 14px;
  border-top: 1px solid var(--color-border);
  display: grid;
  gap: 8px;
  background: var(--color-surface);
}
.trace-steps {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.step-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 9px;
  border-radius: 6px;
  border: 1px solid var(--color-border);
  background: var(--color-surface-subtle);
  color: var(--color-secondary);
  font-size: 11.5px;
  font-weight: 500;
}
.step-chip.is-done {
  border-color: var(--color-success-border);
  background: var(--color-success-bg);
  color: var(--color-success);
}
.step-chip.is-running {
  border-color: var(--color-primary-border);
  background: var(--color-selected);
  color: var(--color-primary-hover);
}
.step-chip.is-failed {
  border-color: var(--color-danger-border);
  background: var(--color-danger-bg);
  color: var(--color-danger);
}
.step-chip small {
  font-family: var(--font-mono);
  opacity: 0.85;
}
.step-sep {
  color: var(--color-secondary);
  font-size: 11px;
}
.trace-empty {
  margin: 0;
  font-size: 12px;
  color: var(--color-secondary);
}
.trace-error {
  margin: 0;
  padding: 8px 10px;
  border-radius: 6px;
  background: var(--color-danger-bg);
  border: 1px solid var(--color-danger-border);
  color: var(--color-danger);
  font-size: 12px;
}
</style>
