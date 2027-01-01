<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import type { Mode } from '../../types'
import { modeLabels } from '../../platform'
import { formatTokenCount } from '../../services/token-budget'
import { useExternalMcp } from '../../services/external-mcp'
import MotionPopover from '../ui/MotionPopover.vue'
import Icon from '../Icon.vue'

export interface SessionRailItem {
  id: string
  title: string
  pinned: boolean
  updatedAt: number
  mode: Mode
  remote: boolean
  messageCount?: number
  tokenCount?: number
}

export interface SessionRailGroup {
  label: string
  items: SessionRailItem[]
}

const props = defineProps<{
  groups: SessionRailGroup[]
  activeId: string
  open: boolean
  covered: boolean
  isNarrow: boolean
  width: number
  isResizing: boolean
  search: string
  pinnedOnly: boolean
  loading: boolean
  hasMore: boolean
  error: string
  changeError: string
  modifying: boolean
  openActionMenuId: string
  renamingId: string
  renameDraft: string
}>()

const emit = defineEmits<{
  create: []
  more: []
  toggleFilter: []
  select: [id: string]
  collapse: []
  'update:search': [value: string]
  'update:openActionMenuId': [value: string]
  'update:renameDraft': [value: string]
  togglePin: [id: string]
  startRename: [id: string, title: string]
  commitRename: [id: string]
  cancelRename: []
  requestDelete: [id: string]
  openMcpImport: []
}>()

const mcp = useExternalMcp()
const searchInput = ref<HTMLInputElement>()
const list = ref<HTMLElement>()

function focusAction(id: string) {
  if (!props.open || props.covered || !list.value) return
  const trigger = Array.from(list.value.querySelectorAll<HTMLButtonElement>('.ws-more-btn'))
    .find(button => button.dataset.sessionId === id)
  ;(trigger ?? searchInput.value)?.focus()
}

// 置顶后会话可能换组，保留已移到其他控件的焦点。
watch(() => props.groups, async () => {
  const current = document.activeElement
  if (!(current instanceof HTMLButtonElement) || !list.value?.contains(current)) return
  const id = current.dataset.sessionId
  if (!id) return
  await nextTick()
  if (!current.isConnected && document.activeElement === document.body) focusAction(id)
})
watch(() => props.renamingId, (id, previous) => {
  if (!props.open) return
  if (id) {
    const field = list.value?.querySelector<HTMLInputElement>('.ws-rename-box input')
    field?.focus()
    field?.select()
  } else if (previous && (!document.activeElement || document.activeElement === document.body || list.value?.contains(document.activeElement))) {
    focusAction(previous)
  }
}, { flush: 'post' })
watch(() => props.openActionMenuId, id => {
  if (id && props.open) list.value?.querySelector<HTMLButtonElement>('.ws-more-btn[aria-expanded="true"] + .ws-action-popover button')?.focus()
}, { flush: 'post' })

function renameKey(event: KeyboardEvent, id: string) {
  if (event.isComposing || event.keyCode === 229 || !['Enter', 'Escape'].includes(event.key)) return
  event.preventDefault()
  event.stopPropagation()
  if (event.key === 'Enter') emit('commitRename', id)
  else emit('cancelRename')
}

function leaveActions(event: FocusEvent, id: string) {
  if (props.openActionMenuId !== id || !(event.relatedTarget instanceof Node)) return
  if (!(event.currentTarget as HTMLElement).contains(event.relatedTarget)) emit('update:openActionMenuId', '')
}

const modeIcon = (mode: Mode) => {
  if (mode === 'knowledge') return 'book-open'
  if (mode === 'analytics') return 'chart-column'
  if (mode === 'service') return 'headset'
  return 'layout-dashboard'
}

const railStyle = computed(() => {
  if (props.isNarrow) return undefined
  return { width: props.open ? `${props.width}px` : '0px' }
})
</script>

<template>
  <aside
    :class="['ws-session-rail', { 'is-collapsed': !open, 'is-floating': isNarrow, 'is-resizing': isResizing }]"
    :style="railStyle"
    :inert="!open || covered"
    aria-label="会话历史侧边栏"
  >
    <div class="ws-rail-inner">
      <div class="ws-rail-head">
        <div class="ws-rail-top-row">
          <button type="button" class="ws-new-btn" @click="emit('create')">
            <span class="ws-new-plus" aria-hidden="true">＋</span>
            <span>新建会话</span>
          </button>
          <button
            type="button"
            class="ws-rail-icon-btn"
            title="收起会话栏 ["
            aria-label="收起会话栏"
            @click="emit('collapse')"
          >
            <Icon name="arrow-left" :size="15" />
          </button>
        </div>
        <div class="ws-search-box">
          <Icon name="search" :size="14" class="ws-search-icon" />
          <input
            ref="searchInput"
            aria-label="搜索历史会话"
            :value="search"
            type="text"
            placeholder="搜索历史会话…"
            autocomplete="off"
            @input="emit('update:search', ($event.target as HTMLInputElement).value)"
          />
          <button
            v-if="search"
            type="button"
            class="ws-search-clear"
            aria-label="清空搜索"
            @click="emit('update:search', ''); searchInput?.focus()"
          >
            <Icon name="x" :size="12" />
          </button>
        </div>
      </div>

      <div ref="list" class="ws-rail-list">
        <button type="button" class="ws-btn ws-btn-sm" :aria-pressed="pinnedOnly" @click="emit('toggleFilter')">
          {{ pinnedOnly ? '显示全部' : '只看置顶' }}
        </button>
        <div v-for="group in groups" :key="group.label" class="ws-rail-group">
          <div class="ws-rail-group-head">
            <span class="ws-rail-group-label">{{ group.label }}</span>
            <span class="ws-rail-group-count mono">{{ group.items.length }}</span>
          </div>
          <div
            v-for="item in group.items"
            :key="item.id"
            :class="['session-card', { 'is-active': item.id === activeId }]"
          >
            <template v-if="renamingId === item.id">
              <div class="ws-search-box ws-rename-box">
                <input
                  :value="renameDraft"
                  type="text"
                  maxlength="120"
                  aria-label="会话标题"
                  @input="emit('update:renameDraft', ($event.target as HTMLInputElement).value)"
                  @keydown="renameKey($event, item.id)"
                  :disabled="modifying"
                />
              </div>
              <div>
                <p v-if="changeError" role="alert">{{ changeError }}</p>
                <button class="ws-btn ws-btn-sm" :disabled="modifying" @click="emit('commitRename', item.id)">保存</button>
                <button class="ws-btn ws-btn-sm" :disabled="modifying" @click="emit('cancelRename')">取消</button>
              </div>
            </template>
            <template v-else>
              <button type="button" class="session-card-main" :aria-current="item.id === activeId ? 'true' : undefined" @click="emit('select', item.id)">
                <span :class="['session-mode-icon', `is-${item.mode}`]" :title="modeLabels[item.mode]">
                  <Icon :name="modeIcon(item.mode)" :size="13" />
                </span>
                <span class="session-card-body">
                  <span class="session-card-line">
                    <span class="session-card-title">{{ item.title }}</span>
                    <span v-if="item.id === activeId" class="session-pin-badge">当前</span>
                    <span v-if="item.pinned" class="session-pin-badge">置顶</span>
                  </span>
                  <span class="session-card-meta mono">
                    <span>{{ modeLabels[item.mode] }}</span>
                    <span v-if="item.messageCount !== undefined"> · {{ item.messageCount }} 条</span>
                    <span v-if="item.tokenCount"> · {{ formatTokenCount(item.tokenCount) }} tok</span>
                  </span>
                </span>
              </button>
              <div v-if="item.remote" class="ws-session-menu-wrap" @focusout="leaveActions($event, item.id)">
                <button
                  type="button"
                  class="ws-more-btn"
                  :data-session-id="item.id"
                  :aria-label="`会话操作：${item.title}`"
                  :aria-expanded="openActionMenuId === item.id"
                  @click.stop="emit('update:openActionMenuId', openActionMenuId === item.id ? '' : item.id)"
                >
                  ⋮
                </button>
                <MotionPopover :open="openActionMenuId === item.id" class="ws-action-popover">
                  <button type="button" @click="focusAction(item.id); emit('togglePin', item.id)">
                    {{ item.pinned ? '取消置顶' : '置顶会话' }}
                  </button>
                  <button type="button" @click="emit('startRename', item.id, item.title)">重命名</button>
                  <button type="button" class="is-danger" @click="focusAction(item.id); emit('requestDelete', item.id)">删除会话</button>
                </MotionPopover>
              </div>
            </template>
          </div>
        </div>
        <p v-if="loading" role="status" class="ws-empty-hint">正在读取历史…</p>
        <p v-else-if="error" class="ws-empty-hint" role="alert">{{ error }}</p>
        <p v-else-if="!groups.some(group => group.items.some(item => item.remote))" class="ws-empty-hint">
          {{ search || pinnedOnly ? '未找到匹配的历史会话' : '暂无已保存会话' }}
        </p>
        <button v-if="!loading && (hasMore || error)" class="ws-btn" type="button" @click="emit('more')">{{ error ? '重读历史' : '加载更多' }}</button>
      </div>

      <div class="ws-rail-footer">
        <div class="ws-mcp-card">
          <a class="ws-mcp-card-link" href="#/mcp?tab=external">
            <div class="ws-mcp-card-top">
              <span class="ws-mcp-dot" :class="{ 'is-live': mcp.healthyCount.value > 0 }" aria-hidden="true"></span>
              <strong>个人 HTTP MCP</strong>
              <span class="ws-mcp-lock">已加密</span>
            </div>
            <div class="ws-mcp-card-sub mono">
              <span>{{ mcp.servers.value.length }} 服务 · {{ mcp.approvedToolCount.value }} 工具</span>
              <span class="ws-mcp-arrow">资源库 →</span>
            </div>
          </a>
          <button
            type="button"
            class="ws-mcp-add-btn"
            title="快速导入个人 HTTP MCP JSON"
            aria-label="快速导入个人 HTTP MCP"
            @click="emit('openMcpImport')"
          >
            ＋
          </button>
        </div>
      </div>
    </div>
  </aside>
</template>

<style scoped>
.ws-session-rail {
  flex-shrink: 0;
  height: 100%;
  background: var(--color-surface);
  border-right: 1px solid var(--color-border);
  overflow: hidden;
  transition: width 220ms var(--ease-panel), border-color 180ms ease;
}
.ws-session-rail.is-resizing {
  transition: none;
}
.ws-session-rail.is-collapsed {
  border-right-color: transparent;
}
.ws-session-rail.is-floating {
  width: min(292px, 88vw);
  position: absolute;
  top: 0;
  bottom: 0;
  left: 0;
  z-index: 30;
  box-shadow: 0 16px 36px -8px color-mix(in srgb, var(--color-shadow) 18%, transparent);
  transition: transform var(--duration-panel) var(--ease-panel), opacity var(--duration-micro);
}
.ws-session-rail.is-floating.is-collapsed {
  transform: translateX(-100%);
  opacity: 0;
  pointer-events: none;
}

.ws-rail-inner {
  width: 100%;
  height: 100%;
  min-width: 216px;
  display: flex;
  flex-direction: column;
}

.ws-rail-head {
  padding: 12px 12px 10px;
  display: grid;
  gap: 9px;
  border-bottom: 1px solid var(--color-border);
  flex-shrink: 0;
}
.ws-rail-top-row {
  display: flex;
  align-items: center;
  gap: 6px;
}
.ws-new-btn {
  flex: 1;
  height: 34px;
  padding: 0 12px;
  border-radius: 9px;
  border: 1px solid var(--color-primary);
  background: var(--color-primary);
  color: var(--color-on-primary);
  font-size: 13px;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  cursor: pointer;
  box-shadow: var(--shadow-btn-primary);
  transition: background-color 140ms ease, transform 120ms ease, box-shadow 140ms ease;
}
.ws-new-btn:hover {
  background: var(--color-primary-hover);
  box-shadow: var(--shadow-btn-primary-hover);
}
.ws-new-plus {
  font-size: 15px;
  line-height: 1;
}
.ws-rail-icon-btn {
  width: 34px;
  height: 34px;
  border-radius: 9px;
  border: 1px solid var(--color-border);
  background: var(--color-surface-subtle);
  color: var(--color-secondary);
  display: grid;
  place-items: center;
  cursor: pointer;
  flex-shrink: 0;
  transition: background-color 140ms ease, color 140ms ease, border-color 140ms ease;
}
.ws-rail-icon-btn:hover {
  background: var(--color-selected);
  border-color: var(--color-primary-border);
  color: var(--color-primary);
}

.ws-search-box {
  display: flex;
  align-items: center;
  gap: 6px;
  height: 32px;
  padding: 0 9px;
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
  border-radius: 8px;
  transition: border-color 150ms ease, box-shadow 150ms ease, background-color 150ms ease;
}
.ws-search-box:focus-within {
  background: var(--color-surface);
  border-color: var(--color-primary);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--color-primary) 12%, transparent);
}
.ws-search-icon {
  color: var(--color-muted);
  flex-shrink: 0;
}
.ws-search-box input {
  flex: 1;
  min-width: 0;
  border: 0;
  outline: none;
  box-shadow: none;
  background: transparent;
  font-size: 12.5px;
  color: var(--color-text);
}
.ws-search-clear {
  width: 18px;
  height: 18px;
  border: 0;
  border-radius: 50%;
  background: transparent;
  color: var(--color-muted);
  display: grid;
  place-items: center;
  cursor: pointer;
}
.ws-search-clear:hover {
  background: var(--color-border);
  color: var(--color-text);
}

.ws-rail-list {
  grid-template-columns: minmax(0, 1fr);
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 10px 8px;
  display: grid;
  gap: 14px;
  align-content: start;
}
.ws-rail-group {
  grid-template-columns: minmax(0, 1fr);
  display: grid;
  gap: 4px;
}
.ws-rail-group-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 8px 2px;
}
.ws-rail-group-label {
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.02em;
  color: var(--color-muted);
}
.ws-rail-group-count {
  font-size: 10.5px;
  color: var(--color-muted);
  background: var(--color-surface-subtle);
  padding: 0 6px;
  border-radius: 999px;
}

.session-card {
  position: relative;
  display: flex;
  align-items: center;
  gap: 4px;
  border-radius: 10px;
  border: 1px solid transparent;
  padding: 2px 4px 2px 2px;
  transition: background-color 130ms ease, border-color 130ms ease, box-shadow 130ms ease;
}
.session-card::before {
  content: '';
  position: absolute;
  left: -1px;
  top: 8px;
  bottom: 8px;
  width: 3px;
  border-radius: 999px;
  background: var(--color-primary);
  opacity: 0;
  transform: scaleY(0.4);
  transition: opacity 150ms ease, transform 180ms var(--ease-tactile);
}
.session-card:hover {
  background: var(--color-surface-subtle);
}
.session-card.is-active {
  background: var(--color-selected);
  border-color: var(--color-primary-border);
  box-shadow: 0 1px 2px color-mix(in srgb, var(--color-primary) 10%, transparent);
}
.session-card.is-active::before {
  opacity: 1;
  transform: scaleY(1);
}

.session-card-main {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 6px 7px 8px;
  border: 0;
  background: transparent;
  text-align: left;
  cursor: pointer;
}
.session-mode-icon {
  width: 24px;
  height: 24px;
  border-radius: 7px;
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
  color: var(--color-secondary);
  display: grid;
  place-items: center;
  flex-shrink: 0;
}
.session-card.is-active .session-mode-icon {
  background: var(--color-surface);
  border-color: var(--color-primary-border);
  color: var(--color-primary);
}
.session-card-body {
  flex: 1;
  min-width: 0;
  display: grid;
  gap: 2px;
}
.session-card-line {
  display: flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
}
.session-card-title {
  flex: 1;
  min-width: 0;
  font-size: 14px;
  font-weight: 500;
  color: var(--color-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.session-card.is-active .session-card-title {
  color: var(--color-primary-hover);
  font-weight: 600;
}
.session-pin-badge {
  font-size: 10px;
  font-weight: 600;
  color: var(--color-primary);
  background: color-mix(in srgb, var(--color-primary) 10%, transparent);
  padding: 0 5px;
  border-radius: 4px;
  flex-shrink: 0;
}
.session-card-meta {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  color: var(--color-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.ws-session-menu-wrap {
  position: relative;
  flex-shrink: 0;
}
.ws-more-btn {
  width: 34px;
  height: 34px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--color-secondary);
  cursor: pointer;
  opacity: 0.75;
  transition: opacity 120ms ease, background-color 120ms ease;
}
.session-card:hover .ws-more-btn,
.session-card.is-active .ws-more-btn,
.ws-more-btn:focus-visible {
  opacity: 1;
}
.ws-more-btn:hover {
  background: var(--color-border);
  color: var(--color-text);
}
.ws-session-menu-wrap :deep(.ws-action-popover) {
  position: absolute;
  top: calc(100% + 4px);
  right: 0;
  z-index: 40;
  min-width: 112px;
  padding: 4px;
  background: var(--color-surface);
  border: 1px solid var(--color-border-strong);
  border-radius: 8px;
  box-shadow: 0 10px 24px -6px color-mix(in srgb, var(--color-shadow) 14%, transparent);
  display: grid;
  gap: 2px;
}
.ws-action-popover button {
  padding: 6px 8px;
  border: 0;
  border-radius: 5px;
  background: transparent;
  color: var(--color-text);
  font-size: 12px;
  text-align: left;
  cursor: pointer;
}
.ws-action-popover button:hover {
  background: var(--color-surface-subtle);
}
.ws-action-popover button.is-danger {
  color: var(--color-danger);
}
.ws-action-popover button.is-danger:hover {
  background: var(--color-danger-bg);
}
.ws-rename-box {
  flex: 1;
  min-width: 0;
}
.session-card:has(.ws-rename-box) {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  padding: 6px;
}
@media (pointer: coarse) {
  .ws-more-btn, .ws-mcp-add-btn, .ws-rail-icon-btn, .ws-action-popover button, .ws-new-btn {
    min-width: 44px;
    min-height: 44px;
  }
  .ws-search-box { height: 44px; }
  .ws-search-box input { font-size: 16px; }
}
.ws-empty-hint {
  padding: 20px 12px;
  font-size: 12px;
  color: var(--color-muted);
  text-align: center;
  margin: 0;
}

/* Bottom Personal HTTP MCP Resource Library Entry */
.ws-rail-footer {
  flex-shrink: 0;
  padding: 10px 10px calc(10px + env(safe-area-inset-bottom, 0px));
  border-top: 1px solid var(--color-border);
  background: var(--color-surface);
}
.ws-mcp-card {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 9px 10px;
  border-radius: 10px;
  border: 1px solid var(--color-border);
  background: linear-gradient(135deg, var(--color-selected) 0%, var(--color-surface-subtle) 100%);
  transition: border-color 140ms ease, box-shadow 140ms ease;
}
.ws-mcp-card:hover {
  border-color: var(--color-primary-border);
  box-shadow: 0 3px 10px -4px color-mix(in srgb, var(--color-primary) 22%, transparent);
}
.ws-mcp-card-link {
  flex: 1;
  min-width: 0;
  text-decoration: none;
  display: grid;
  gap: 3px;
}
.ws-mcp-card-top {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  color: var(--color-text);
}
.ws-mcp-card-top strong {
  font-weight: 600;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.ws-mcp-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--color-disabled);
  flex-shrink: 0;
}
.ws-mcp-dot.is-live {
  background: var(--color-success);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--color-success) 18%, transparent);
}
.ws-mcp-lock {
  font-size: 10px;
  font-weight: 600;
  color: var(--color-success);
  background: var(--color-success-bg);
  border: 1px solid var(--color-success-border);
  padding: 0 5px;
  border-radius: 999px;
  flex-shrink: 0;
}
.ws-mcp-card-sub {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  font-size: 10.5px;
  color: var(--color-muted);
}
.ws-mcp-arrow {
  color: var(--color-primary);
  font-weight: 600;
  font-family: var(--font-sans);
}
.ws-mcp-add-btn {
  width: 26px;
  height: 26px;
  border-radius: 7px;
  border: 1px solid var(--color-primary-border);
  background: var(--color-surface);
  color: var(--color-primary);
  font-size: 15px;
  font-weight: 600;
  line-height: 1;
  display: grid;
  place-items: center;
  cursor: pointer;
  flex-shrink: 0;
  transition: background-color 140ms ease, color 140ms ease;
}
.ws-mcp-add-btn:hover {
  background: var(--color-primary);
  color: var(--color-on-primary);
}
.mono {
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
}
</style>
