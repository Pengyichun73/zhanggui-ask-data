<script setup lang="ts">
import MotionPopover from './ui/MotionPopover.vue'
import BorderBeam from './ui/BorderBeam.vue'
import { estimateSessionTokenBudget, formatTokenCount } from '../services/token-budget'
import { useExternalMcp } from '../services/external-mcp'
import { createSession } from '../platform'
import { isPromptPinned, loadWorkspaceHub, togglePinPromptTemplate, workspaceHub } from '../services/workspace-hub'

const emit = defineEmits<{ openMcpImport: [] }>()
const mcp = useExternalMcp()
const showMcpMenu = ref(false)
const mcpTrigger = ref<HTMLButtonElement>()
const inputFocused = ref(false)
const tokenBudget = computed(() => estimateSessionTokenBudget(session.value))
const tokenOverLimit = computed(() => tokenBudget.value.level === 'exceeded')
const tokenFillWidth = computed(() => `${Math.min(100, Math.max(2, tokenBudget.value.percent))}%`)

function insertMcpPrompt(toolName: string, serverName: string) {
  const snippet = `请调用外接工具 ${toolName}（来源：${serverName}）协助查询：`
  session.value.draft = session.value.draft ? `${session.value.draft.trim()}\n${snippet}` : snippet
  showMcpMenu.value = false
  document.getElementById('task-input')?.focus()
}

function toggleMcpMenu() {
  if (showMcpMenu.value) return closeMcpMenu()
  showTemplates.value = false
  showMcpMenu.value = true
  if (!mcp.loaded.value && !mcp.loading.value) void mcp.refreshAll()
  void nextTick(() => {
    if (showMcpMenu.value) document.getElementById('composer-mcp-popover')?.querySelector<HTMLElement>('button:not(:disabled), a')?.focus()
  })
}
function closeMcpMenu(restoreFocus = true) {
  if (!showMcpMenu.value) return
  showMcpMenu.value = false
  if (restoreFocus) mcpTrigger.value?.focus({ preventScroll: true })
}
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  abandonInput,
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
  serverSessionId,
} from '../platform'
import { PlatformApi } from '../services/api'
import { resolveBaseUrl } from '../services/analytics'
import type { Mode } from '../types'
import { promptsForMode } from '../services/workspace-prompts'
import Icon from './Icon.vue'
import AppSelect from './AppSelect.vue'

const suggestionApi = new PlatformApi(resolveBaseUrl())

withDefaults(defineProps<{ showModePicker?: boolean }>(), { showModePicker: true })
const picker = ref<HTMLInputElement>()
const showTemplates = ref(false)
const templateTrigger = ref<HTMLButtonElement>()
async function toggleTemplates() {
  closeMcpMenu(false)
  showTemplates.value = !showTemplates.value
  if (!showTemplates.value) return
  await nextTick()
  templateTrigger.value?.closest('.composer-inner')?.querySelector<HTMLElement>('.template-item')?.focus()
}
function dismissMenu(event: KeyboardEvent) {
  if (event.defaultPrevented || event.isComposing || event.keyCode === 229 || isComposingText.value) return
  if (!showTemplates.value && !showMcpMenu.value) return
  event.preventDefault()
  event.stopPropagation()
  if (showMcpMenu.value) return closeMcpMenu()
  showTemplates.value = false
  templateTrigger.value?.focus({ preventScroll: true })
}

function leaveMcpMenu(event: FocusEvent) {
  if (event.relatedTarget instanceof Node && !(event.currentTarget as HTMLElement).contains(event.relatedTarget)) closeMcpMenu(false)
}
const modes = Object.keys(modeLabels) as Mode[]

const templatePrompts = computed(() => promptsForMode(session.value.mode))
const ghostPrompt = ref('')
const dynamicFollowUps = ref<string[]>([])
const typingCompletion = ref('')
const isComposingText = ref(false)
let pollTimer: number | undefined
let pollAbort: AbortController | undefined
let autoTimer: number | undefined
let autoAbort: AbortController | undefined

const locked = computed(
  () =>
    caseSessionReadOnly.value ||
    !!caseCommandPending[session.value.id] ||
    (!!serviceCases[session.value.id] && ['loading', 'error'].includes(sessionRecovery[session.value.id]?.status ?? '')),
)

const canSubmit = computed(() => !locked.value && !activeRun.value && !tokenOverLimit.value
  && !pendingInput.value?.service?.options.length && !(pendingInput.value && caseActionsLocked.value)
  && !(serviceCases[session.value.id] && caseActionsLocked.value) && !!session.value.draft.trim())
function submitDraft() {
  if (canSubmit.value && !isComposingText.value) void send()
}
const suggestionEnabled = computed(() => !locked.value && !activeRun.value && !pendingInput.value
  && !['loading', 'error'].includes(sessionRecovery[session.value.id]?.status ?? ''))
watch(() => session.value.id, () => {
  closeMcpMenu(false)
  showTemplates.value = false
})
watch(suggestionEnabled, enabled => {
  if (!enabled) showTemplates.value = false
})
const currentCompletedRunId = computed(() =>
  suggestionEnabled.value ? latestCompletedBackendRun.value?.backendRunId ?? null : null,
)

const canShowGhost = computed(() => suggestionEnabled.value && inputFocused.value && !isComposingText.value)
const showIdleGhost = computed(() => canShowGhost.value && !session.value.draft && !!ghostPrompt.value)
const showTypingGhost = computed(() => canShowGhost.value && !!session.value.draft
  && !session.value.draft.includes('\n') && !!typingCompletion.value)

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
    if (controller.signal.aborted || currentCompletedRunId.value !== runId || res.run_id !== runId) return
    if (res.status === 'ready') {
      const values = Array.isArray(res.follow_ups) ? res.follow_ups : []
      dynamicFollowUps.value = [...new Set(values.filter(item => typeof item === 'string').map(item => item.trim()).filter(Boolean))].slice(0, 3)
      ghostPrompt.value = (typeof res.ghost_prompt === 'string' && res.ghost_prompt.trim()) || dynamicFollowUps.value[0] || ''
      return
    }
    if (res.status === 'pending' && attempt < 4) {
      const delays = [1200, 2200, 3200, 4500]
      pollTimer = window.setTimeout(() => void fetchTurnSuggestions(runId, attempt + 1), delays[attempt] ?? 3500)
    }
  } catch {
    if (!controller.signal.aborted && currentCompletedRunId.value === runId) {
      ghostPrompt.value = ''
      dynamicFollowUps.value = []
    }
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
  { immediate: true, flush: 'sync' },
)

watch(
  [() => session.value.id, () => session.value.mode, () => session.value.draft, canShowGhost,
    currentCompletedRunId, () => serverSessionId(session.value.id)],
  ([localId, mode, draft, enabled, runId, sessionId], _, cleanup) => {
    typingCompletion.value = ''
    stopAutocomplete()
    const trimmed = draft.trim()
    if (!enabled || trimmed.length < 2 || draft.includes('\n') || trimmed.length > 180) return
    cleanup(stopAutocomplete)
    autoTimer = window.setTimeout(async () => {
      const controller = new AbortController()
      autoAbort = controller
      try {
        const res = await suggestionApi.autocompleteWorkspaceInput(
          { session_id: sessionId, last_run_id: runId, mode, prefix: draft }, controller.signal,
        )
        if (controller.signal.aborted || session.value.id !== localId || session.value.draft !== draft
          || !canShowGhost.value || currentCompletedRunId.value !== runId) return
        typingCompletion.value = typeof res.completion === 'string' ? res.completion.trimEnd() : ''
      } catch {
        // 补全失败不影响输入与发送。
      }
    }, 180)
  },
  { flush: 'sync' },
)

function lastUserPrompt(): string {
  const messages = session.value.messages
  for (let index = messages.length - 1; index >= 0; index--) {
    const message = messages[index]
    if (message?.role !== 'user') continue
    const text = message.blocks
      .map(block => ('text' in block && typeof block.text === 'string' ? block.text : ''))
      .join('\n')
      .trim()
    if (text) return text
  }
  return ''
}

function onFillPrompt(event: Event) {
  const detail = (event as CustomEvent<{ prompt?: string }>).detail
  if (typeof detail?.prompt === 'string' && detail.prompt.trim()) {
    applyQuickPrompt(detail.prompt.trim())
  }
}

onMounted(() => {
  loadWorkspaceHub()
  window.addEventListener('workspace:fill-prompt', onFillPrompt)
})

function refreshSuggestions() {
  stopSuggestionPoll()
  stopAutocomplete()
  ghostPrompt.value = typingCompletion.value = ''
  dynamicFollowUps.value = []
  const id = currentCompletedRunId.value
  if (id && !document.hidden) void fetchTurnSuggestions(id)
}
document.addEventListener('visibilitychange', refreshSuggestions)
window.addEventListener('zhanggui:knowledge-changed', refreshSuggestions)

onBeforeUnmount(() => {
  document.removeEventListener('visibilitychange', refreshSuggestions)
  window.removeEventListener('zhanggui:knowledge-changed', refreshSuggestions)
  window.removeEventListener('workspace:fill-prompt', onFillPrompt)
  stopSuggestionPoll()
  stopAutocomplete()
})

function reportTelemetry(eventType: 'accept_ghost_tab' | 'accept_typing_tab' | 'click_followup') {
  void suggestionApi
    .sendWorkspaceTelemetry([{ event_type: eventType, run_id: currentCompletedRunId.value }])
    .catch(() => {})
}

function applyQuickPrompt(text: string, isDynamic = false) {
  if (!suggestionEnabled.value) return
  session.value.draft = session.value.draft.trim() ? session.value.draft.trimEnd() + '\n' + text : text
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
  if (event.isComposing || isComposingText.value || event.keyCode === 229) return
  if (
    event.key === 'ArrowUp' && suggestionEnabled.value &&
    !session.value.draft &&
    !event.shiftKey &&
    !event.ctrlKey &&
    !event.altKey &&
    !event.metaKey
  ) {
    const previous = lastUserPrompt()
    if (previous) {
      event.preventDefault()
      session.value.draft = previous
      void nextTick(() => {
        const field = document.getElementById('task-input') as HTMLTextAreaElement | null
        if (field) {
          field.focus()
          field.setSelectionRange(previous.length, previous.length)
        }
      })
    }
    return
  }
  if (event.key === 'Tab' && !event.shiftKey && !event.ctrlKey && !event.altKey && !event.metaKey) {
    const field = event.currentTarget as HTMLTextAreaElement
    if (field.selectionStart === field.selectionEnd && field.selectionEnd === field.value.length && acceptGhostPrefill()) {
      event.preventDefault()
    }
    return
  }
  if (event.key === 'Escape') {
    if (showTemplates.value || showMcpMenu.value) return dismissMenu(event)
    if (ghostPrompt.value || typingCompletion.value) {
      event.stopPropagation()
      ghostPrompt.value = ''
      typingCompletion.value = ''
      stopAutocomplete()
      return
    }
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
  submitDraft()
}
</script>

<template>
  <div class="composer-dock">
    <div class="composer-inner" @keydown.esc="dismissMenu">
      <div v-if="tokenOverLimit" class="token-limit-banner" role="alert">
        <span>当前会话已达到 {{ formatTokenCount(tokenBudget.totalTokens) }} / 36K Token 上限，请精简输入或新建会话继续。</span>
        <button type="button" class="token-reset-btn" @click="createSession()">新建会话</button>
      </div>
      <div v-if="!session.draft && suggestionEnabled && dynamicFollowUps.length" class="quick-pills" aria-label="快捷追问">
        <button
          v-for="prompt in dynamicFollowUps"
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
        <div
          v-for="pin in workspaceHub.pinned"
          :key="pin.id"
          class="template-row"
        >
          <button
            type="button"
            class="template-item is-pinned"
            @click="applyQuickPrompt(pin.prompt)"
          >
            <span class="template-tag">置顶</span>
            <span class="template-text">{{ pin.prompt }}</span>
          </button>
          <button
            type="button"
            class="template-pin-btn is-pinned"
            aria-label="取消置顶模板"
            title="取消置顶"
            @click.stop="togglePinPromptTemplate(pin.label, pin.prompt)"
          >
            ★
          </button>
        </div>
        <div
          v-for="item in templatePrompts"
          :key="item.text"
          class="template-row"
        >
          <button
            type="button"
            class="template-item"
            @click="applyQuickPrompt(item.text)"
          >
            <span class="template-tag">{{ item.tag }}</span>
            <span class="template-text">{{ item.text }}</span>
          </button>
          <button
            type="button"
            class="template-pin-btn"
            :class="{ 'is-pinned': isPromptPinned(item.text) }"
            :aria-label="isPromptPinned(item.text) ? '取消置顶此模板' : '置顶此模板到工作台'"
            :title="isPromptPinned(item.text) ? '已置顶' : '置顶到工作台'"
            @click.stop="togglePinPromptTemplate(item.tag, item.text)"
          >
            {{ isPromptPinned(item.text) ? '★' : '☆' }}
          </button>
        </div>
      </MotionPopover>

      <div v-if="pendingInput?.backend && !serviceCases[session.id]" class="quick-pills">
        <button type="button" class="quick-pill" :disabled="caseActionsLocked" @click="abandonInput">放弃本次补充</button>
      </div>
      <form class="composer-box relative" @submit.prevent="submitDraft">
        <BorderBeam :active="!!activeRun || inputFocused" :duration="activeRun ? 4.5 : 9" :border-width="1.5" />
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
            @focus="inputFocused = true"
            @blur="inputFocused = false"
            @compositionstart="isComposingText = true"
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
              :disabled="!suggestionEnabled"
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
              :disabled="!!activeRun || !!pendingInput || !!serviceCases[session.id] || !!serverSessionId(session.id)"
              :options="modes.map(mode => ({ value: mode, label: modeLabels[mode] }))"
            />
            <span v-else class="route-pill">自动路由</span>
            <div class="mcp-tool-wrap" @focusout="leaveMcpMenu">
              <button
                class="tool-btn"
                type="button"
                ref="mcpTrigger"
                :class="{ 'is-active': showMcpMenu }"
                :aria-expanded="showMcpMenu"
                aria-controls="composer-mcp-popover"
                @click="toggleMcpMenu"
              >
                <span class="mcp-mini-dot" :class="{ 'is-live': mcp.approvedToolCount.value > 0 }" aria-hidden="true"></span>
                <span>个人 MCP{{ mcp.approvedToolCount.value ? ` · ${mcp.approvedToolCount.value}` : '' }}</span>
              </button>
              <MotionPopover id="composer-mcp-popover" origin="bottom" :open="showMcpMenu" class="mcp-popover" role="region" aria-label="个人 HTTP MCP 工具">
                <div class="mcp-pop-head">
                  <strong>个人 HTTP MCP</strong>
                  <span class="mcp-pop-lock">密钥已加密</span>
                </div>
                <p v-if="mcp.loading.value" class="mcp-pop-empty" role="status">正在读取个人工具…</p>
                <p v-else-if="mcp.error.value" class="mcp-pop-empty" role="alert">
                  个人工具读取失败。<button type="button" class="mcp-pop-link" @click="mcp.refreshAll()">重新读取</button>
                </p>
                <p v-else-if="!mcp.visibleTools.value.length" class="mcp-pop-empty">
                  暂无可显示的工具，可导入 HTTP JSON 或前往资源库管理。
                </p>
                <button
                  v-for="tool in mcp.visibleTools.value.slice(0, 8)"
                  :key="tool.name"
                  type="button"
                  class="mcp-pop-item"
                  @click="insertMcpPrompt(tool.name, tool.server)"
                >
                  <span class="mcp-pop-tool">{{ tool.name }}</span>
                  <span class="mcp-pop-server">{{ tool.server }}</span>
                </button>
                <div class="mcp-pop-actions">
                  <button type="button" class="mcp-pop-link" @click="closeMcpMenu(); emit('openMcpImport')">＋ 添加 HTTP MCP</button>
                  <a class="mcp-pop-link" href="#/mcp?tab=external" @click="closeMcpMenu(false)">资源库 ↗</a>
                </div>
              </MotionPopover>
            </div>
          </div>

          <div class="composer-right-actions">
            <div
              class="token-meter"
              :class="`is-${tokenBudget.level}`"
              :title="`上下文容量：${tokenBudget.totalTokens.toLocaleString('en-US')} / 36,000 tokens（含历史消息与当前草稿）`"
            >
              <span class="token-meter-track" aria-hidden="true">
                <span class="token-meter-fill" :style="{ width: tokenFillWidth }"></span>
              </span>
              <span class="token-meter-text mono">{{ formatTokenCount(tokenBudget.totalTokens) }} / 36K</span>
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
              :disabled="!canSubmit"
            >
              <span>发送</span>
              <Icon name="arrow-up" :size="14" />
            </button>
          </div>
        </div>
      </form>

      <input ref="picker" class="sr-only" type="file" multiple accept=".pdf,.md,.txt,.docx,.xlsx,.xls" @change="onFiles" />
      <p id="composer-note" class="composer-foot">
        <template v-if="showIdleGhost || showTypingGhost">Tab 采纳预选 · </template><template v-else-if="!session.draft && session.messages.length && suggestionEnabled">↑ 回填上条提问 · </template>Enter 发送 · Shift + Enter 换行 · 仅基于已授权资料与只读业务数据作答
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
  padding: 6px clamp(14px, 2.5vw, 32px) calc(14px + env(safe-area-inset-bottom, 0px));
  background: transparent;
  border-top: 0;
  pointer-events: none;
}
.composer-inner {
  container-type: inline-size;
  grid-template-columns: minmax(0, 1fr);
  width: 100%;
  max-width: min(100%, 940px);
  margin: 0 auto;
  display: grid;
  gap: 8px;
  pointer-events: none;
}
.composer-inner > * {
  pointer-events: auto;
}
.token-limit-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 12px;
  border-radius: 10px;
  background: color-mix(in srgb, var(--color-danger-bg) 92%, transparent);
  backdrop-filter: blur(12px);
  border: 1px solid var(--color-danger-border);
  color: var(--color-danger);
  font-size: 12px;
  font-weight: 500;
}
.token-reset-btn {
  padding: 3px 10px;
  border-radius: 6px;
  border: 1px solid var(--color-danger-border);
  background: var(--color-surface);
  color: var(--color-danger);
  font-size: 11.5px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
}
.composer-right-actions {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  flex-shrink: 0;
}
.token-meter {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 8px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--color-surface-subtle) 85%, transparent);
  border: 1px solid var(--color-border);
  font-size: 11px;
  color: var(--color-muted);
}
.token-meter-track {
  width: 42px;
  height: 4px;
  border-radius: 999px;
  background: var(--color-border);
  overflow: hidden;
}
.token-meter-fill {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: var(--color-primary);
  transition: width 180ms ease, background-color 180ms ease;
}
.token-meter.is-warn { color: var(--color-warning); border-color: var(--color-warning-border); }
.token-meter.is-warn .token-meter-fill { background: var(--color-warning); }
.token-meter.is-critical,
.token-meter.is-exceeded { color: var(--color-danger); border-color: var(--color-danger-border); background: var(--color-danger-bg); }
.token-meter.is-critical .token-meter-fill,
.token-meter.is-exceeded .token-meter-fill { background: var(--color-danger); }

.mcp-tool-wrap { position: relative; }
.mcp-mini-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--color-disabled);
}
.mcp-mini-dot.is-live { background: var(--color-success); }
.mcp-tool-wrap :deep(.mcp-popover) {
  position: absolute;
  bottom: calc(100% + 8px);
  left: 0;
  z-index: 30;
  width: 280px;
  max-width: calc(100cqi - 32px);
  max-height: min(400px, 48dvh);
  overflow-y: auto;
  overscroll-behavior: contain;
  overflow-wrap: anywhere;
  padding: 10px;
  border-radius: 12px;
  background: color-mix(in srgb, var(--color-surface) 95%, transparent);
  backdrop-filter: blur(16px);
  border: 1px solid var(--color-border-strong);
  box-shadow: var(--shadow-floating);
  display: grid;
  gap: 6px;
}
.mcp-pop-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12px;
  color: var(--color-text);
}
.mcp-pop-lock {
  font-size: 10px;
  font-weight: 600;
  color: var(--color-success);
  background: var(--color-success-bg);
  border: 1px solid var(--color-success-border);
  padding: 1px 6px;
  border-radius: 999px;
}
.mcp-pop-empty {
  margin: 4px 0;
  font-size: 11.5px;
  color: var(--color-muted);
  line-height: 1.5;
}
.mcp-pop-item {
  width: 100%;
  padding: 7px 8px;
  border-radius: 7px;
  border: 1px solid var(--color-border);
  background: var(--color-surface-subtle);
  text-align: left;
  display: grid;
  gap: 2px;
  cursor: pointer;
}
.mcp-pop-item:hover { border-color: var(--color-primary-border); background: var(--color-selected); }
.mcp-pop-tool { font-family: var(--font-mono); font-size: 11.5px; font-weight: 600; color: var(--color-text); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.mcp-pop-server { font-size: 10.5px; color: var(--color-muted); }
.mcp-pop-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-top: 6px;
  border-top: 1px solid var(--color-border);
}
.mcp-pop-link {
  border: 0;
  background: transparent;
  padding: 2px 4px;
  font-size: 11.5px;
  font-weight: 600;
  color: var(--color-primary);
  text-decoration: none;
  cursor: pointer;
}
.mcp-pop-link:hover { text-decoration: underline; }
.mono { font-family: var(--font-mono); font-variant-numeric: tabular-nums; }
.quick-pills {
  max-height: 16dvh;
  overflow-y: auto;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.quick-pill {
  overflow-wrap: anywhere;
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
  max-height: 30dvh;
  overflow-y: auto;
  overscroll-behavior: contain;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px;
  padding: 8px;
  border-radius: var(--radius-card, 8px);
  background: var(--color-canvas);
  border: 1px solid var(--color-border);
}
.template-item {
  flex: 1;
  min-width: 0;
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
.template-row {
  display: flex;
  align-items: stretch;
  gap: 4px;
  min-width: 0;
}
.template-item.is-pinned {
  border-color: var(--color-primary-border);
  background: color-mix(in srgb, var(--color-selected) 55%, var(--color-surface));
}
.template-pin-btn {
  width: 28px;
  flex-shrink: 0;
  border-radius: var(--radius-chip, 6px);
  border: 1px solid var(--color-border);
  background: var(--color-surface);
  color: var(--color-text-muted);
  font-size: 13px;
  cursor: pointer;
  transition: color var(--duration-micro) var(--ease-micro), border-color var(--duration-micro) var(--ease-micro), background-color var(--duration-micro) var(--ease-micro);
}
.template-pin-btn:hover,
.template-pin-btn.is-pinned {
  color: var(--color-primary);
  border-color: var(--color-primary-border);
  background: var(--color-selected);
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
  grid-template-columns: minmax(0, 1fr);
  background: color-mix(in srgb, var(--color-surface) 88%, transparent);
  backdrop-filter: blur(18px);
  -webkit-backdrop-filter: blur(18px);
  border: 1px solid color-mix(in srgb, var(--color-border-strong) 84%, transparent);
  border-radius: 18px;
  padding: 12px 15px 10px;
  display: grid;
  gap: 8px;
  box-shadow: var(--shadow-floating), var(--rim-light);
  transition: border-color 140ms ease, box-shadow 140ms ease, background-color 140ms ease;
}
.composer-box:hover {
  border-color: var(--color-secondary);
}
.composer-box:focus-within {
  border-color: var(--color-primary);
  box-shadow: var(--shadow-floating), 0 0 0 3px color-mix(in srgb, var(--color-primary) 12%, transparent);
}
.attachments {
  max-height: 18dvh;
  overflow-y: auto;
  overflow-wrap: anywhere;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.attachment {
  max-width: 100%;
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
  flex-wrap: wrap;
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
  margin: 0 auto;
  padding: 2px 10px;
  width: fit-content;
  max-width: 100%;
  border-radius: 999px;
  background: color-mix(in srgb, var(--color-canvas) 62%, transparent);
  backdrop-filter: blur(8px);
  font-size: 11px;
  color: var(--color-muted);
  text-align: center;
}

@container (max-width: 680px) {
  .composer-right-actions { margin-left: auto; flex-wrap: wrap; max-width: 100%; }
  .composer-box textarea, .ghost-overlay { font-size: 16px; }
  .mcp-tool-wrap { position: static; }
  .mcp-tool-wrap :deep(.mcp-popover) {
    bottom: calc(100% + 4px);
    left: 0;
    width: 100%;
    max-width: none;
    max-height: 38dvh;
  }
}
@container (max-height: 500px) {
  .mcp-tool-wrap :deep(.mcp-popover) {
    position: static;
    width: 100%;
    max-height: 45cqh;
    margin-top: 4px;
  }
  .mcp-tool-wrap:has(.mcp-popover) { width: 100%; }
  .composer-inner :deep(.template-drawer) { max-height: 35cqh; }
}
@media (max-width: 720px) {
  .composer-dock {
    padding: 8px 14px calc(14px + env(safe-area-inset-bottom, 0px));
  }
  .composer-inner :deep(.template-drawer) {
    grid-template-columns: 1fr;
  }
}
</style>
