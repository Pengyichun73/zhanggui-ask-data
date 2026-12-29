<script setup lang="ts">
import MotionPopover from './ui/MotionPopover.vue'
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import {
  activeRun,
  attach,
  cancelLabel,
  cancelRun,
  caseActionsLocked,
  caseCommandPending,
  caseSessionReadOnly,
  latestCompletedBackendRun,
  modeLabels,
  pendingInput,
  send,
  serviceCases,
  session,
  sessionRecovery,
} from '../platform'
import { PlatformApi } from '../services/api'
import { resolveBaseUrl } from '../services/analytics'
import type { Mode } from '../types'
import Icon from './Icon.vue'
import AppSelect from './AppSelect.vue'

const suggestionApi = new PlatformApi(resolveBaseUrl())

withDefaults(defineProps<{ showModePicker?: boolean }>(), { showModePicker: true })
const picker = ref<HTMLInputElement>()
const showTemplates = ref(false)
const templateTrigger = ref<HTMLButtonElement>()
async function toggleTemplates() {
  showTemplates.value = !showTemplates.value
  if (!showTemplates.value) return
  await nextTick()
  templateTrigger.value?.closest('.composer-inner')?.querySelector<HTMLElement>('.template-item')?.focus()
}
function closeTemplates(event: KeyboardEvent) {
  if (!showTemplates.value || event.defaultPrevented || event.isComposing) return
  event.stopPropagation()
  showTemplates.value = false
  templateTrigger.value?.focus({ preventScroll: true })
}
const modes = Object.keys(modeLabels) as Mode[]

const defaultQuickPrompts = [
  '统计近 30 天各地区销售总额',
  '对比热门工控型号核心规格',
  '查询本人最近订单的物流状态',
]

const ghostPrompt = ref('')
const dynamicFollowUps = ref<string[]>([])
const typingCompletion = ref('')
const isComposingText = ref(false)
let pollTimer: number | undefined
let pollAbort: AbortController | undefined
let autoTimer: number | undefined
let autoAbort: AbortController | undefined

const currentCompletedRunId = computed(() => {
  const run = latestCompletedBackendRun.value
  return run ? (run.backendRunId ?? run.id) : null
})

const quickPrompts = computed(() =>
  dynamicFollowUps.value.length ? dynamicFollowUps.value : defaultQuickPrompts,
)

const showIdleGhost = computed(
  () =>
    !session.value.draft &&
    !activeRun.value &&
    !locked.value &&
    !caseSessionReadOnly.value &&
    !pendingInput.value &&
    !!ghostPrompt.value,
)

const showTypingGhost = computed(
  () =>
    !!session.value.draft &&
    !session.value.draft.includes('\n') &&
    !activeRun.value &&
    !locked.value &&
    !isComposingText.value &&
    !!typingCompletion.value,
)

function stopSuggestionPoll() {
  if (pollTimer !== undefined) {
    window.clearTimeout(pollTimer)
    pollTimer = undefined
  }
  pollAbort?.abort()
  pollAbort = undefined
}

function stopAutocomplete() {
  if (autoTimer !== undefined) {
    window.clearTimeout(autoTimer)
    autoTimer = undefined
  }
  autoAbort?.abort()
  autoAbort = undefined
}

async function fetchTurnSuggestions(runId: string, attempt = 0) {
  stopSuggestionPoll()
  const controller = new AbortController()
  pollAbort = controller
  try {
    const res = await suggestionApi.getRunSuggestions(runId, controller.signal)
    if (controller.signal.aborted || currentCompletedRunId.value !== runId) return
    if (res.status === 'ready') {
      ghostPrompt.value = (res.ghost_prompt ?? res.follow_ups?.[0] ?? '').trim()
      dynamicFollowUps.value = Array.isArray(res.follow_ups) ? res.follow_ups.slice(0, 3) : []
      return
    }
    if (res.status === 'pending' && attempt < 4) {
      const delays = [1200, 2200, 3200, 4500]
      pollTimer = window.setTimeout(() => void fetchTurnSuggestions(runId, attempt + 1), delays[attempt] ?? 3500)
    }
  } catch {
    // Silent fallback: prefill is strictly best-effort and never disrupts main chat.
  }
}

watch(
  [() => session.value.id, currentCompletedRunId],
  ([, runId]) => {
    stopSuggestionPoll()
    stopAutocomplete()
    ghostPrompt.value = ''
    dynamicFollowUps.value = []
    typingCompletion.value = ''
    if (runId) {
      void fetchTurnSuggestions(runId, 0)
    }
  },
  { immediate: true },
)

watch(
  () => session.value.draft,
  draft => {
    typingCompletion.value = ''
    stopAutocomplete()
    if (isComposingText.value || locked.value || activeRun.value) return
    const trimmed = draft.trim()
    if (trimmed.length < 2 || draft.includes('\n') || trimmed.length > 180) return
    const mode = (['auto', 'knowledge', 'analytics', 'service'].includes(session.value.mode)
      ? session.value.mode
      : 'auto') as 'auto' | 'knowledge' | 'analytics' | 'service'
    const runId = currentCompletedRunId.value
    autoTimer = window.setTimeout(async () => {
      const controller = new AbortController()
      autoAbort = controller
      try {
        const res = await suggestionApi.autocompleteWorkspaceInput(
          { last_run_id: runId, mode, prefix: draft },
          controller.signal,
        )
        if (controller.signal.aborted || session.value.draft !== draft) return
        typingCompletion.value = (res.completion ?? '').trim()
      } catch {
        // Silent best-effort autocomplete
      }
    }, 180)
  },
)

onBeforeUnmount(() => {
  stopSuggestionPoll()
  stopAutocomplete()
})

function reportTelemetry(eventType: 'accept_ghost_tab' | 'accept_typing_tab' | 'click_followup') {
  void suggestionApi
    .sendWorkspaceTelemetry([{ event_type: eventType, run_id: currentCompletedRunId.value }])
    .catch(() => {})
}

const templatePrompts = [
  { tag: '知识溯源', text: '根据设备操作手册，列出冷启动前必须检查的供电与网络规范' },
  { tag: '经营问数', text: '统计本季度各大区出货量与退货率趋势，并标注异常区域' },
  { tag: '智能选型', text: '对比 2 款高并发双屏收银机的接口、功耗与质保政策差异' },
  { tag: '订单售后', text: '查询本人最近订单的签收时间，并核验是否符合 15 天换新条件' },
]

const locked = computed(
  () =>
    caseSessionReadOnly.value ||
    !!caseCommandPending[session.value.id] ||
    (!!serviceCases[session.value.id] && ['loading', 'error'].includes(sessionRecovery[session.value.id]?.status ?? '')),
)

function applyQuickPrompt(text: string, isDynamic = false) {
  if (locked.value || activeRun.value) return
  session.value.draft = text
  typingCompletion.value = ''
  showTemplates.value = false
  if (isDynamic) reportTelemetry('click_followup')
  document.getElementById('task-input')?.focus()
}
function acceptGhostPrefill() {
  if (showIdleGhost.value) {
    session.value.draft = ghostPrompt.value
    reportTelemetry('accept_ghost_tab')
    return true
  }
  if (showTypingGhost.value) {
    session.value.draft = `${session.value.draft}${typingCompletion.value}`
    typingCompletion.value = ''
    reportTelemetry('accept_typing_tab')
    return true
  }
  return false
}
function onFiles(event: Event) {
  attach((event.target as HTMLInputElement).files)
  ;(event.target as HTMLInputElement).value = ''
}
function onInputKeydown(event: KeyboardEvent) {
  if (event.isComposing || event.keyCode === 229) return
  if (event.key === 'Tab' && !event.shiftKey && !event.ctrlKey && !event.altKey && !event.metaKey) {
    if (acceptGhostPrefill()) {
      event.preventDefault()
    }
    return
  }
  if (event.key === 'Escape' && typingCompletion.value) {
    typingCompletion.value = ''
    stopAutocomplete()
    return
  }
  if (
    event.key !== 'Enter' ||
    event.shiftKey ||
    event.ctrlKey ||
    event.altKey ||
    event.metaKey
  ) {
    return
  }
  event.preventDefault()
  void send()
}
</script>

<template>
  <div class="composer-dock">
    <div class="composer-inner" @keydown.esc="closeTemplates">
      <div v-if="!session.draft && !activeRun && !locked" class="quick-pills" aria-label="快捷追问">
        <button
          v-for="prompt in quickPrompts"
          :key="prompt"
          type="button"
          class="quick-pill"
          :class="{ 'is-dynamic': dynamicFollowUps.length > 0 }"
          @click="applyQuickPrompt(prompt, dynamicFollowUps.length > 0)"
        >
          {{ prompt }}
        </button>
      </div>

      <MotionPopover origin="bottom" :open="showTemplates && !locked && !activeRun" class="template-drawer" role="region" aria-label="快捷提问模板">
        <button
          v-for="item in templatePrompts"
          :key="item.text"
          type="button"
          class="template-item"
          @click="applyQuickPrompt(item.text)"
        >
          <span class="template-tag">{{ item.tag }}</span>
          <span class="template-text">{{ item.text }}</span>
        </button>
      </MotionPopover>

      <form class="composer-box" @submit.prevent="send()">
        <div v-if="session.attachments.length" class="attachments">
          <span v-for="file in session.attachments" :key="file.id" class="attachment">
            <Icon name="file-text" :size="14" />
            <span>{{ file.name }}</span>
            <button
              type="button"
              :aria-label="`移除附件 ${file.name}`"
              @click="session.attachments = session.attachments.filter(item => item.id !== file.id)"
            >
              <Icon name="x" :size="13" />
            </button>
          </span>
        </div>

        <label class="sr-only" for="task-input">任务描述</label>
        <div class="composer-input-wrap">
          <div v-if="showIdleGhost" class="ghost-overlay" aria-hidden="true">
            <span class="ghost-text">{{ ghostPrompt }}</span>
            <kbd class="ghost-tab-badge">Tab 采纳</kbd>
          </div>
          <div v-else-if="showTypingGhost" class="ghost-overlay ghost-overlay-typing" aria-hidden="true">
            <span class="ghost-mirror">{{ session.draft }}</span><span class="ghost-text">{{ typingCompletion }}</span>
            <kbd class="ghost-tab-badge">Tab</kbd>
          </div>
          <textarea
            id="task-input"
            v-model="session.draft"
            rows="2"
            :disabled="locked"
            aria-describedby="composer-note"
            :placeholder="
              showIdleGhost
                ? ''
                : caseSessionReadOnly
                  ? '当前问题已结束，新问题请新建会话'
                  : pendingInput?.question ?? '输入问题，自动协同知识库、经营问数与只读订单服务…'
            "
            @compositionstart="isComposingText = true; typingCompletion = ''"
            @compositionend="isComposingText = false"
            @keydown="onInputKeydown"
          ></textarea>
        </div>

        <div class="composer-bar">
          <div class="composer-tools">
            <button class="tool-btn" type="button" :disabled="locked" @click="picker?.click()">
              <Icon name="paperclip" :size="14" />
              <span>登记附件</span>
            </button>
            <button
              class="tool-btn"
              type="button"
              :class="{ 'is-active': showTemplates }"
              ref="templateTrigger"
              :aria-expanded="showTemplates && !locked && !activeRun"
              :disabled="locked || !!activeRun"
              @click="toggleTemplates"
            >
              <Icon name="list-checks" :size="14" />
              <span>快捷模板</span>
            </button>
            <AppSelect
              v-if="showModePicker"
              v-model="session.mode"
              aria-label="本次任务模式"
              size="sm"
              :disabled="!!activeRun || !!pendingInput || !!serviceCases[session.id]"
              :options="modes.map(mode => ({ value: mode, label: modeLabels[mode] }))"
            />
            <span v-else class="route-pill">自动路由</span>
          </div>

          <button
            v-if="activeRun"
            class="button secondary"
            type="button"
            :disabled="['requesting', 'accepted'].includes(activeRun.cancelControl ?? '')"
            @click="cancelRun(activeRun)"
          >
            {{ cancelLabel(activeRun) }}
          </button>
          <button
            v-else
            class="button primary composer-send-btn"
            type="submit"
            :disabled="locked || (!!serviceCases[session.id] && caseActionsLocked) || !session.draft.trim()"
          >
            <span>发送</span>
            <Icon name="arrow-up" :size="14" />
          </button>
        </div>
      </form>

      <input ref="picker" class="sr-only" type="file" multiple accept=".pdf,.md,.txt,.docx,.xlsx,.xls" @change="onFiles" />
      <p id="composer-note" class="composer-foot">
        <template v-if="showIdleGhost || showTypingGhost">Tab 采纳预选 · </template>Enter 发送 · Shift + Enter 换行 · 仅基于已授权资料与只读业务数据作答
      </p>
      <p v-if="activeRun?.displayFrozen" class="composer-foot" role="status">
        {{ activeRun.note ?? '已停止本地显示，正在确认后端停止状态。' }}
      </p>
    </div>
  </div>
</template>

<style scoped>
.composer-dock {
  flex-shrink: 0;
  padding: 8px 24px 16px;
  background: var(--color-surface);
  border-top: 1px solid var(--color-border);
}
.composer-inner {
  width: 100%;
  max-width: 840px;
  margin: 0 auto;
  display: grid;
  gap: 8px;
}
.quick-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.quick-pill {
  padding: 4px 11px;
  border-radius: var(--radius-pill, 999px);
  border: 1px solid var(--color-border-strong);
  background: var(--color-canvas);
  color: var(--color-secondary);
  font-size: 12px;
  cursor: pointer;
  transition: border-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), background-color var(--duration-release) var(--ease-tactile), box-shadow var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.quick-pill:hover {
  border-color: var(--color-primary-border);
  background: var(--color-selected);
  color: var(--color-primary);
}
.quick-pill.is-dynamic {
  border-color: var(--color-primary-border);
  background: color-mix(in srgb, var(--color-selected) 65%, var(--color-surface));
  color: var(--color-primary-hover);
}
.composer-input-wrap {
  position: relative;
  width: 100%;
}
.ghost-overlay {
  position: absolute;
  inset: 0;
  pointer-events: none;
  display: flex;
  align-items: flex-start;
  gap: 8px;
  font-family: inherit;
  font-size: 14px;
  line-height: 1.55;
  overflow: hidden;
  white-space: pre-wrap;
  word-break: break-word;
}
.ghost-overlay-typing {
  display: block;
}
.ghost-mirror {
  visibility: hidden;
}
.ghost-text {
  color: var(--color-muted);
  opacity: 0.72;
}
.ghost-tab-badge {
  flex-shrink: 0;
  margin-left: 4px;
  padding: 1px 6px;
  border-radius: 5px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-canvas);
  color: var(--color-muted);
  font-family: var(--font-mono, monospace);
  font-size: 11px;
  line-height: 1.5;
  vertical-align: middle;
}

.composer-inner :deep(.template-drawer) {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px;
  padding: 8px;
  border-radius: var(--radius-card, 8px);
  background: var(--color-canvas);
  border: 1px solid var(--color-border);
}
.template-item {
  text-align: left;
  padding: 7px 10px;
  border-radius: var(--radius-chip, 6px);
  border: 1px solid var(--color-border);
  background: var(--color-surface);
  display: flex;
  align-items: baseline;
  gap: 7px;
  cursor: pointer;
  transition: border-color var(--duration-release) var(--ease-tactile), background-color var(--duration-release) var(--ease-tactile), box-shadow var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.template-item:hover {
  border-color: var(--color-primary-border);
  background: var(--color-selected);
}
.template-tag {
  font-size: 10.5px;
  font-weight: 700;
  color: var(--color-primary);
  white-space: nowrap;
}
.template-text {
  font-size: 12px;
  color: var(--color-text);
  line-height: 1.4;
}

.composer-box {
  background: var(--color-surface);
  border: 1px solid var(--color-border-strong);
  border-radius: 14px;
  padding: 12px 14px 10px;
  display: grid;
  gap: 8px;
  box-shadow: var(--shadow-card), var(--rim-light);
  transition: border-color 140ms ease, box-shadow 140ms ease;
}
.composer-box:hover {
  border-color: var(--color-secondary);
}
.composer-box:focus-within {
  border-color: var(--color-primary);
  box-shadow: var(--shadow-floating), 0 0 0 3px color-mix(in srgb, var(--color-primary) 12%, transparent);
}
.attachments {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.attachment {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 8px;
  border-radius: var(--radius-chip, 6px);
  background: var(--color-selected);
  border: 1px solid var(--color-primary-border);
  color: var(--color-primary-hover);
  font-size: 12px;
}
.attachment button {
  border: 0;
  background: transparent;
  color: inherit;
  cursor: pointer;
  display: inline-flex;
  padding: 0;
}

.composer-box textarea {
  width: 100%;
  min-height: 46px;
  max-height: 140px;
  resize: none;
  border: 0;
  outline: none;
  box-shadow: none;
  background: transparent;
  color: var(--color-text);
  font-size: 14px;
  line-height: 1.55;
  padding: 0;
}
.composer-box textarea::placeholder {
  color: var(--color-secondary);
}

.composer-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.composer-tools {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  flex-wrap: wrap;
}
.tool-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 9px;
  border-radius: var(--radius-chip, 6px);
  border: 1px solid var(--color-border);
  background: var(--color-canvas);
  color: var(--color-secondary);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color var(--duration-release) var(--ease-tactile), border-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), box-shadow var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.tool-btn:hover:not(:disabled),
.tool-btn.is-active {
  background: var(--color-selected);
  border-color: var(--color-primary-border);
  color: var(--color-primary);
}
.tool-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.route-pill {
  padding: 2px 8px;
  border-radius: var(--radius-pill, 999px);
  background: var(--color-selected);
  border: 1px solid var(--color-primary-border);
  color: var(--color-primary);
  font-size: 11px;
  font-weight: 600;
}
.composer-send-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}
.composer-foot {
  margin: 0;
  font-size: 11.5px;
  color: var(--color-muted);
  text-align: center;
}

@media (max-width: 720px) {
  .composer-dock {
    padding: 8px 14px 14px;
  }
  .composer-inner :deep(.template-drawer) {
    grid-template-columns: 1fr;
  }
}
</style>
