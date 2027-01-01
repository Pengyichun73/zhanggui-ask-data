<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import type { Run, Step } from '../types'
import { runStatusClass, runStatusLabel } from '../platform'
import { queueWaitLabel, runActivityLabel } from '../services/run-events'

const props = defineProps<{ run: Run; expanded?: boolean }>()
const active = computed(() => ['running', 'queued', 'cancelling'].includes(props.run.status))
const liveElapsedMs = ref(0)
let elapsedTimer: number | undefined

function stopElapsedTimer() {
  if (elapsedTimer !== undefined) {
    window.clearInterval(elapsedTimer)
    elapsedTimer = undefined
  }
}

watch(
  [() => props.run.id, active],
  ([, isRunning]) => {
    stopElapsedTimer()
    liveElapsedMs.value = 0
    if (isRunning) {
      const startedAt = Date.now()
      elapsedTimer = window.setInterval(() => {
        liveElapsedMs.value = Math.max(0, Date.now() - startedAt)
      }, 1000)
    }
  },
  { immediate: true },
)

onBeforeUnmount(stopElapsedTimer)

const completedCount = computed(() => props.run.steps.filter(step => step.status === 'completed').length)
// 并行步骤可能重叠，执行总时长仅使用服务端实测值。
const totalDurationMs = computed(() => props.run.decisionSummary?.metrics?.execution_ms)
const lastCompletedTitle = computed(() => {
  if (props.run.status === 'waiting_input') return ''
  for (let i = props.run.steps.length - 1; i >= 0; i--) {
    if (props.run.steps[i]?.status === 'completed') return props.run.steps[i]!.title
  }
  return ''
})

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
      <span class="trace-summary-left">
        <span :class="['status-dot', runStatusClass(run), { 'is-pulsing': active }]" aria-hidden="true"></span>
        <span aria-live="polite" aria-atomic="true">{{ runStatusLabel(run) }}</span>
        <span v-if="active" class="trace-sub">{{ runActivityLabel(run) }}</span>
        <span v-else-if="lastCompletedTitle" class="trace-sub trace-summary-line">{{ lastCompletedTitle }}</span>
        <span v-if="queueWaitLabel(run.queueWaitMs)" class="trace-sub">{{ queueWaitLabel(run.queueWaitMs) }}</span>
      </span>
      <span class="trace-pills">
        <span v-if="active && liveElapsedMs > 0" class="trace-duration is-live" role="timer" aria-live="off">本页已等待 {{ Math.floor(liveElapsedMs / 1000) }} 秒</span>
        <span v-else-if="!active && durationLabel(totalDurationMs)" class="trace-duration">执行 {{ durationLabel(totalDurationMs) }}</span>
        <span v-else-if="!active && run.source === 'backend'" class="trace-duration">执行耗时未记录</span>
        <span v-if="run.steps.length" class="badge">{{ completedCount }}/{{ run.steps.length }} 步</span>
        <span v-else class="badge">无步骤记录</span>
      </span>
    </summary>

    <div class="trace-detail">
      <p v-if="run.source === 'backend' && run.status !== 'queued' && !queueWaitLabel(run.queueWaitMs)" class="trace-empty">排队时长未记录</p>
      <ol v-if="run.steps.length" class="trace-timeline">
        <li
          v-for="(step, index) in run.steps"
          :key="step.id ? `step:${step.id}` : `title:${step.title}:${index}`"
          :class="['timeline-row', { 'is-waiting': run.status === 'waiting_input' && step.status === 'running' },
            step.status !== 'running' || active ? stepClass(step) : '']"
        >
          <span class="timeline-rail" aria-hidden="true">
            <span class="timeline-node">{{ step.status === 'completed' ? '✓' : step.status === 'failed' ? '✕' : '' }}</span>
          </span>
          <span class="timeline-title">{{ step.title }}</span>
          <span v-if="durationLabel(step.durationMs)" class="timeline-duration">{{ durationLabel(step.durationMs) }}</span>
        </li>
      </ol>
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
  flex-wrap: wrap;
  overflow-wrap: anywhere;
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--color-text);
}
.trace-sub {
  font-size: 12px;
  font-weight: 400;
  color: var(--color-secondary);
}
.trace-summary-line {
  max-width: 240px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--color-muted);
}
.trace-duration {
  font-family: var(--font-mono);
  font-size: 11.5px;
  color: var(--color-muted);
  font-variant-numeric: tabular-nums;
}
.trace-duration.is-live {
  color: var(--color-primary);
  font-weight: 600;
}
.status-dot.is-pulsing {
  animation: step-node-pulse 1.6s ease-in-out infinite;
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
.trace-timeline {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 0;
}
.timeline-row {
  position: relative;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 5px 0;
  font-size: 12.5px;
  color: var(--color-secondary);
  transition: color var(--duration-micro) var(--ease-micro);
}
.timeline-rail {
  position: relative;
  width: 18px;
  height: 18px;
  display: grid;
  place-items: center;
  flex-shrink: 0;
}
.timeline-row:not(:last-child) .timeline-rail::after {
  content: '';
  position: absolute;
  top: 18px;
  bottom: -10px;
  left: 50%;
  width: 1.5px;
  transform: translateX(-50%);
  background: var(--color-border);
}
.timeline-row.is-done:not(:last-child) .timeline-rail::after {
  background: var(--color-success-border);
}
.timeline-node {
  width: 16px;
  height: 16px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  font-size: 10px;
  font-weight: 700;
  border: 1.5px solid var(--color-border-strong);
  background: var(--color-surface-subtle);
  color: var(--color-muted);
  transition: border-color var(--duration-micro) var(--ease-micro), background-color var(--duration-micro) var(--ease-micro), color var(--duration-micro) var(--ease-micro);
}
.timeline-row.is-done .timeline-node {
  border-color: var(--color-success-border);
  background: var(--color-success-bg);
  color: var(--color-success);
}
.timeline-row.is-running .timeline-node {
  border-color: var(--color-primary);
  background: var(--color-selected);
  animation: step-node-pulse 1.5s ease-in-out infinite;
}
.timeline-row.is-running .timeline-node::after {
  content: '';
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--color-primary);
}
.timeline-row.is-failed .timeline-node {
  border-color: var(--color-danger-border);
  background: var(--color-danger-bg);
  color: var(--color-danger);
}
.timeline-title {
  overflow-wrap: anywhere;
  flex: 1;
  min-width: 0;
  overflow-wrap: anywhere;
}
.timeline-row.is-running .timeline-title {
  color: var(--color-text);
  font-weight: 600;
}
.timeline-row.is-failed .timeline-title {
  color: var(--color-danger);
}
.timeline-duration {
  font-family: var(--font-mono);
  font-size: 11.5px;
  color: var(--color-muted);
  font-variant-numeric: tabular-nums;
  flex-shrink: 0;
}
@keyframes step-node-pulse {
  0%, 100% { box-shadow: 0 0 0 0 var(--color-primary-halo); }
  50% { box-shadow: 0 0 0 5px transparent; }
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
@media (prefers-reduced-motion: reduce) {
  .status-dot.is-pulsing, .timeline-row.is-running .timeline-node { animation: none; }
  .trace-summary::after { transition: none; }
}
</style>
