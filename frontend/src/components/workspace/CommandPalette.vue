<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { currentTheme, selectTheme, themes } from '../../services/theme'
import { claimOverlay, releaseOverlay } from '../../services/overlays'
import { createSession } from '../../platform'
import { useWorkspaceSearch } from '../../composables/useWorkspaceSearch'
import MotionModal from '../ui/MotionModal.vue'
import Icon from '../Icon.vue'

import { scopedStorageKey } from '../../services/storage-scope'
import { loadWorkspaceHub, workspaceHub } from '../../services/workspace-hub'
import { loginCheck } from '../../services/auth'
import { catalogEnabled } from '../../features/catalog/features'

const props = defineProps<{ links: { title: string; path: string }[]; disabled?: boolean }>()
const openState = ref(false)
const surface = ref<HTMLElement>()
const input = ref<HTMLInputElement>()
const query = ref('')
const active = ref(0)
const overlay = Symbol('commands')
let returnFocus: HTMLElement | null = null

type CommandItem = {
  id: string
  label: string
  group: string
  subtitle?: string
  shortcut?: string
  run: () => void
}

const commands = computed<CommandItem[]>(() => [
  {
    id: 'action-new-session',
    label: '新建 AI 对话会话',
    group: '快捷动作',
    subtitle: '立即创建空白工作台会话并聚焦提问框',
    shortcut: 'N',
    run: () => {
      createSession()
      window.location.hash = `/workspace?focus=prompt&request=${Date.now()}`
    },
  },
  {
    id: 'action-toggle-dark',
    label: currentTheme.value === 'dark' ? '切换至瓷白湖青' : '切换至深色工程',
    group: '快捷动作',
    subtitle: '一键切换默认浅色与深色主题',
    shortcut: 'T',
    run: () => selectTheme(currentTheme.value === 'dark' ? 'light' : 'dark'),
  },
  ...props.links.map(link => ({
    id: link.path,
    label: link.title,
    group: '页面导航',
    run: () => {
      window.location.hash = link.path
    },
  })),
  ...themes.map(theme => ({
    id: `theme-${theme.id}`,
    label: `切换配色：${theme.label}`,
    group: '主题配色',
    run: () => selectTheme(theme.id),
  })),
])

const { sections, searching, failed, issues, retry } = useWorkspaceSearch(query, openState, () => props.links)
const results = computed<CommandItem[]>(() => {
  const found = new Map<string, CommandItem>()
  for (const section of sections.value) {
    for (const hit of section.hits) {
      const id = section.group === 'actions' ? hit.path : 'remote-' + hit.path
      found.set(id, {
        id, group: section.label, label: hit.label, subtitle: hit.subtitle,
        run: () => { window.location.hash = hit.path },
      })
    }
  }
  return [...found.values()]
})
const recent = ref<string[]>([])
const recentKey = () => scopedStorageKey('zhanggui.recent-pages.v1')

const pinnedCommands = computed<CommandItem[]>(() =>
  workspaceHub.pinned.map(pin => ({
    id: `pinned-${pin.id}`,
    label: pin.label,
    group: '置顶常用模板',
    subtitle: pin.prompt,
    run: () => {
      window.location.hash = `/workspace?focus=prompt&request=${Date.now()}`
      window.setTimeout(() => {
        window.dispatchEvent(new CustomEvent('workspace:fill-prompt', { detail: { prompt: pin.prompt } }))
      }, 60)
    },
  })),
)

const recentEntityCommands = computed<CommandItem[]>(() =>
  workspaceHub.recent
    .filter(item => item.kind !== 'page' && (item.kind !== 'sku' || catalogEnabled))
    .map(item => ({
      id: `recent-${item.kind}-${item.id}`,
      label: item.label,
      group: '最近访问实体',
      subtitle: item.subtitle ?? (item.kind === 'sku' ? '商品 SKU' : '知识文档'),
      run: () => {
        window.location.hash = item.path
      },
    })),
)

const matches = computed<CommandItem[]>(() => {
  const term = query.value.trim().toLowerCase()
  if (term) {
    const localHits = [
      ...pinnedCommands.value,
      ...recentEntityCommands.value,
      ...commands.value,
    ].filter(item => `${item.group} ${item.label} ${item.subtitle ?? ''}`.toLowerCase().includes(term))
    const ids = new Set(results.value.map(item => item.id))
    return [...results.value, ...localHits.filter(item => !ids.has(item.id))]
  }
  const visited = recent.value.flatMap(id =>
    commands.value.filter(item => item.id.split('?')[0] === id && item.group === '页面导航'),
  )
  return [
    ...pinnedCommands.value,
    ...recentEntityCommands.value,
    ...visited.map(item => ({ ...item, group: '最近访问' })),
    ...commands.value.filter(item => !visited.includes(item)),
  ]
})

watch(matches, (items, previous) => {
  const selected = previous[active.value]
  if (selected) active.value = items.findIndex(item => item.id === selected.id)
  else if (!previous.length && items.length) active.value = 0
}, { flush: 'sync' })
watch(query, () => { active.value = 0 }, { flush: 'sync' })
watch(() => loginCheck.refreshing, checking => { if (checking) close(false) })

function highlightParts(label: string): { text: string; hit: boolean }[] {
  const needle = query.value.trim()
  if (!needle) return [{ text: label, hit: false }]
  const lowerLabel = label.toLowerCase()
  const lowerNeedle = needle.toLowerCase()
  const parts: { text: string; hit: boolean }[] = []
  let cursor = 0
  let found = lowerLabel.indexOf(lowerNeedle, cursor)
  while (found >= 0) {
    if (found > cursor) parts.push({ text: label.slice(cursor, found), hit: false })
    parts.push({ text: label.slice(found, found + needle.length), hit: true })
    cursor = found + needle.length
    found = lowerLabel.indexOf(lowerNeedle, cursor)
  }
  if (cursor < label.length) parts.push({ text: label.slice(cursor), hit: false })
  return parts
}

function groupIcon(group: string) {
  if (group === '商品 SKU') return 'search'
  if (group === '知识文档' || group === '最近访问实体') return 'book-open'
  if (group === '历史会话' || group === '置顶常用模板') return 'list-checks'
  if (group === '快捷动作') return 'layout-dashboard'
  return 'chevron-right'
}

function close(restoreFocus = true) {
  if (!openState.value) return
  openState.value = false
  query.value = ''
  releaseOverlay(overlay)
  if (restoreFocus) {
    const target = returnFocus
    returnFocus = null
    void nextTick(() => target?.focus({ preventScroll: true }))
  }
}

async function open() {
  if (props.disabled || openState.value || loginCheck.refreshing) return
  returnFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
  claimOverlay(overlay, () => close(false))
  query.value = ''
  active.value = 0
  recent.value = readRecent()
  loadWorkspaceHub(true)
  openState.value = true
  await nextTick()
  input.value?.focus()
}

function readRecent(): string[] {
  try {
    const stored = JSON.parse(localStorage.getItem(recentKey()) ?? '[]')
    return Array.isArray(stored) ? [...new Set(stored.filter(item => typeof item === 'string'))].slice(0, 5) : []
  } catch {
    return []
  }
}

function recordVisit() {
  const path = window.location.hash.slice(1).split('?')[0]
  if (!path || !props.links.some(link => link.path.split('?')[0] === path)) return
  try {
    localStorage.setItem(recentKey(), JSON.stringify([path, ...readRecent().filter(item => item !== path)].slice(0, 5)))
  } catch {}
}

function execute(index: number) {
  const command = matches.value[index]
  if (!command) return
  close()
  command.run()
}

function keyboard(event: KeyboardEvent) {
  if (event.isComposing || event.repeat) return
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
    if (document.querySelector('dialog[open]') && !openState.value) return
    event.preventDefault()
    if (openState.value) close()
    else void open()
  }
}

function move(event: KeyboardEvent) {
  if (!['ArrowDown', 'ArrowUp', 'Home', 'End', 'Enter'].includes(event.key) || event.isComposing) return
  event.preventDefault()
  if (event.key === 'Enter') {
    execute(active.value)
    return
  }
  if (event.key === 'Home' || (active.value < 0 && event.key === 'ArrowDown')) active.value = 0
  else if (event.key === 'End' || active.value < 0) active.value = Math.max(0, matches.value.length - 1)
  else active.value = (active.value + (event.key === 'ArrowDown' ? 1 : -1) + matches.value.length) % Math.max(1, matches.value.length)
  scrollActive()
}

function scrollActive() {
  void nextTick(() =>
    surface.value?.querySelector<HTMLElement>(`#command-${active.value}`)?.scrollIntoView({ block: 'nearest' }),
  )
}

const retireResults = () => close(false)

onMounted(() => {
  window.addEventListener('zhanggui:round-changed', retireResults)
  recordVisit()
  window.addEventListener('hashchange', recordVisit)
  window.addEventListener('keydown', keyboard)
  window.addEventListener('workspace:search', open)
})

onBeforeUnmount(() => {
  window.removeEventListener('zhanggui:round-changed', retireResults)
  window.removeEventListener('hashchange', recordVisit)
  window.removeEventListener('keydown', keyboard)
  window.removeEventListener('workspace:search', open)
  close(false)
})
</script>

<template>
  <button
    class="inline-flex size-11 shrink-0 items-center justify-center gap-2 rounded-lg text-sm font-medium text-secondary hover:bg-surface-subtle hover:text-text xl:w-auto xl:px-3"
    type="button"
    aria-label="打开全局命令面板（Ctrl 或 Command 加 K）"
    :disabled="disabled"
    @click="open"
  >
    <Icon name="search" :size="17" />
    <span class="hidden xl:inline">搜索</span>
    <kbd class="hidden rounded border border-border bg-surface-subtle px-1.5 font-mono text-xs xl:inline">Ctrl / ⌘ K</kbd>
  </button>

  <MotionModal :open="openState" labelled-by="command-palette-title" @close="close()">
    <div
      ref="surface"
      class="w-[min(600px,92vw)] overflow-hidden rounded-2xl border border-border-strong bg-surface/95 shadow-2xl backdrop-blur-xl"
    >
      <h2 id="command-palette-title" class="sr-only">全局快捷命令面板</h2>

      <!-- Search Input Header -->
      <div class="flex items-center gap-2.5 border-b border-border px-4 py-3">
        <Icon name="search" :size="16" class="shrink-0 text-secondary" />
        <input
          ref="input"
          v-model="query"
          role="combobox"
          aria-label="搜索商品、资料、会话、任务、本人订单或功能"
          aria-controls="workbench-command-results"
          :aria-expanded="true"
          :aria-activedescendant="matches[active] ? `command-${active}` : undefined"
          placeholder="搜索商品、会话、任务、订单或功能…"
          class="min-w-0 flex-1 border-0 bg-transparent text-sm text-text outline-none placeholder:text-secondary/70"
          maxlength="80"
          @keydown="move"
        />
        <span v-if="searching" class="text-[11px] text-secondary">检索中…</span>
        <button
          type="button"
          class="rounded-md border border-border bg-surface-subtle px-2 py-0.5 font-mono text-[11px] text-secondary hover:text-text"
          aria-label="关闭命令面板"
          @click="close()"
        >
          Esc
        </button>
      </div>

      <!-- Command List -->
      <div
        id="workbench-command-results"
        class="max-h-[min(420px,62vh)] overflow-y-auto overscroll-contain p-2"
        role="listbox"
        :aria-busy="searching"
        aria-label="可用命令与检索结果"
      >
        <template v-for="(item, index) in matches" :key="item.id">
          <div
            v-if="index === 0 || matches[index - 1]?.group !== item.group"
            class="px-2.5 pb-1 pt-2.5 text-[11px] font-semibold tracking-wider text-secondary/80 first:pt-1"
            aria-hidden="true"
          >
            {{ item.group }}
          </div>
          <button
            :id="`command-${index}`"
            type="button"
            role="option"
            :aria-selected="active === index"
            :class="[
              'flex min-h-11 w-full items-center gap-3 rounded-xl px-3 py-2 text-left text-sm transition-colors',
              active === index
                ? 'bg-selected text-text ring-1 ring-inset ring-border-strong'
                : 'text-text/90 hover:bg-surface-subtle',
            ]"
            @pointermove="active = index"
            @click="execute(index)"
          >
            <span
              :class="[
                'grid h-7 w-7 shrink-0 place-items-center rounded-lg border transition-colors',
                active === index
                  ? 'border-border-strong bg-surface text-primary'
                  : 'border-border bg-surface-subtle text-secondary',
              ]"
            >
              <Icon :name="groupIcon(item.group)" :size="13" />
            </span>
            <span class="min-w-0 flex-1">
              <span class="block truncate font-medium">
                <template v-for="(part, partIndex) in highlightParts(item.label)" :key="partIndex">
                  <mark v-if="part.hit" class="rounded bg-warning-bg px-0.5 text-text">{{ part.text }}</mark>
                  <template v-else>{{ part.text }}</template>
                </template>
              </span>
              <small v-if="item.subtitle" class="mt-0.5 block truncate text-xs text-secondary">{{ item.subtitle }}</small>
            </span>
            <kbd
              v-if="item.shortcut"
              class="shrink-0 rounded border border-border bg-surface-subtle px-1.5 py-0.5 font-mono text-[10px] text-secondary"
            >
              {{ item.shortcut }}
            </kbd>
            <span v-else class="shrink-0 text-[11px] text-secondary/75">{{ item.group }}</span>
          </button>
        </template>

        <p v-if="!matches.length && !searching && !issues.length" class="px-3 py-8 text-center text-xs text-secondary" role="status">
          没有匹配结果，请换个关键词试试。
        </p>
      </div>
      <div v-if="issues.length" class="border-t border-border px-3 py-2 text-xs text-secondary">
        <p role="status">{{ failed ? '搜索服务暂不可用，仍可使用本地导航。' : '部分来源暂不可用，可单独重试。' }}</p>
        <div class="flex flex-wrap gap-x-3">
          <button v-for="item in issues" :key="item.group" type="button"
            class="min-h-11 text-primary" @click="retry(item.group)">
            {{ item.label }} · {{ item.missing ?? (item.status === 'partial' ? '部分可用' : '暂不可用') }} · 重试
          </button>
        </div>
      </div>

      <!-- Footer Hints -->
      <div
        class="flex flex-wrap items-center justify-between gap-2 border-t border-border bg-surface-subtle/70 px-4 py-2 text-[11px] text-secondary"
        aria-hidden="true"
      >
        <div class="flex items-center gap-3">
          <span><kbd class="rounded border border-border bg-surface px-1 font-mono">↑↓</kbd> 选择</span>
          <span><kbd class="rounded border border-border bg-surface px-1 font-mono">Enter</kbd> 执行</span>
          <span><kbd class="rounded border border-border bg-surface px-1 font-mono">Esc</kbd> 关闭</span>
        </div>
        <span>工作台 <kbd class="rounded border border-border bg-surface px-1 font-mono">[</kbd> 会话 · <kbd class="rounded border border-border bg-surface px-1 font-mono">]</kbd> 资料</span>
      </div>
    </div>
  </MotionModal>
</template>
