<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { currentTheme, selectTheme, themes } from '../../services/theme'
import { claimOverlay, releaseOverlay } from '../../services/overlays'
import { createSession } from '../../platform'
import { comparisonHref } from '../../features/catalog/selection-store'
import { catalogClient } from '../../services/catalog'
import MotionModal from '../ui/MotionModal.vue'
import Icon from '../Icon.vue'

import { scopedStorageKey } from '../../services/storage-scope'
import { resolveBaseUrl } from '../../services/analytics'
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
    label: currentTheme.value === 'dark' ? '切换至日间暖白模式' : '切换至夜间深棕模式',
    group: '快捷动作',
    subtitle: '一键切换 Warm Commerce Atelier 明暗画廊主题',
    shortcut: 'T',
    run: () => selectTheme(currentTheme.value === 'dark' ? 'light' : 'dark'),
  },
  ...(catalogEnabled
    ? [
        {
          id: 'action-compare',
          label: '打开规格对比台',
          group: '快捷动作',
          subtitle: '查看已加入的 1–4 款商品逐项规格与证据溯源',
          run: () => {
            window.location.hash = comparisonHref().slice(1)
          },
        },
        {
          id: 'action-selection',
          label: '进入智能商品选型',
          group: '快捷动作',
          subtitle: '运行 Equal / Weighted / TOPSIS 多准则排序',
          run: () => {
            window.location.hash = '/catalog/selection'
          },
        },
      ]
    : []),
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

const results = ref<CommandItem[]>([])
const searching = ref(false)
const failure = ref('')
const recent = ref<string[]>([])
const recentKey = () => scopedStorageKey('zhanggui.recent-pages.v1')

const matches = computed<CommandItem[]>(() => {
  const term = query.value.trim().toLowerCase()
  if (term) {
    const localHits = commands.value.filter(item =>
      `${item.group} ${item.label} ${item.subtitle ?? ''}`.toLowerCase().includes(term),
    )
    return [...results.value, ...localHits]
  }
  const visited = recent.value.flatMap(id =>
    commands.value.filter(item => item.id.split('?')[0] === id && item.group === '页面导航'),
  )
  return [
    ...visited.map(item => ({ ...item, group: '最近访问' })),
    ...commands.value.filter(item => !visited.includes(item)),
  ]
})

watch(query, (value, _, cleanup) => {
  const term = value.trim()
  results.value = []
  active.value = 0
  failure.value = ''
  searching.value = !!term
  if (!term) return
  const controller = new AbortController()
  const timer = window.setTimeout(async () => {
    const found: CommandItem[] = []
    let hadWorkspaceSearch = false
    try {
      const response = await fetch(
        `${resolveBaseUrl()}/api/v1/workspace/search?q=${encodeURIComponent(term)}&limit=5`,
        { credentials: 'include', signal: controller.signal },
      )
      if (response.ok) {
        hadWorkspaceSearch = true
        const data = await response.json()
        if (controller.signal.aborted) return
        const groups = { products: '商品 SKU', documents: '知识文档', sessions: '历史会话' }
        for (const [key, group] of Object.entries(groups)) {
          if (key === 'products' && !catalogEnabled) continue
          const rows = Array.isArray(data[key]) ? data[key] : []
          for (const item of rows) {
            if (typeof item?.title !== 'string' || typeof item.route !== 'string') continue
            const path = item.route.replace(/^#/, '').replace(/^\/catalog\/products\//, '/catalog/sku/')
            if (!/^\/(?:catalog\/sku\/|knowledge\/documents\/|workspace\?session=)[\w.-]+$/.test(path)) continue
            found.push({
              id: `remote-${path}`,
              label: item.title,
              group,
              subtitle: typeof item.subtitle === 'string' ? item.subtitle : '',
              run: () => {
                window.location.hash = path
              },
            })
          }
        }
      }
    } catch {
      // fall through to catalog fallback
    }

    const hasProducts = found.some(item => item.group === '商品 SKU')
    if (catalogEnabled && !hasProducts && !controller.signal.aborted) {
      try {
        const page = await catalogClient.list(
          {
            q: term,
            domain: null,
            category_id: null,
            brand: null,
            brands: [],
            doc_status: 'all',
            filters: [],
            sort: 'name_asc',
            limit: 5,
            offset: 0,
          },
          controller.signal,
        )
        if (!controller.signal.aborted) {
          for (const sku of page.items) {
            found.unshift({
              id: `sku-${sku.sku_id}`,
              label: `${sku.brand} ${sku.model_code} · ${sku.name}`,
              group: '商品 SKU',
              subtitle: `${sku.category_name} · ${sku.document_count} 份资料 · 已登记 ${sku.specifications.filter(s => s.quality === 'known').length} 项规格`,
              run: () => {
                window.location.hash = `/catalog/sku/${encodeURIComponent(sku.sku_id)}`
              },
            })
          }
        }
      } catch {
        if (!hadWorkspaceSearch && !controller.signal.aborted) {
          failure.value = '跨模块检索暂不可用，仍可使用页面导航与快捷动作。'
        }
      }
    }

    if (!controller.signal.aborted) {
      results.value = found
      searching.value = false
    }
  }, 220)
  cleanup(() => {
    clearTimeout(timer)
    controller.abort()
  })
})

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
  if (group === '知识文档') return 'book-open'
  if (group === '历史会话') return 'list-checks'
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
  if (props.disabled || openState.value) return
  returnFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
  claimOverlay(overlay, () => close(false))
  query.value = ''
  active.value = 0
  recent.value = readRecent()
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
  if (event.key === 'Home') active.value = 0
  else if (event.key === 'End') active.value = Math.max(0, matches.value.length - 1)
  else active.value = (active.value + (event.key === 'ArrowDown' ? 1 : -1) + matches.value.length) % Math.max(1, matches.value.length)
  scrollActive()
}

function scrollActive() {
  void nextTick(() =>
    surface.value?.querySelector<HTMLElement>(`#command-${active.value}`)?.scrollIntoView({ block: 'nearest' }),
  )
}

onMounted(() => {
  recordVisit()
  window.addEventListener('hashchange', recordVisit)
  window.addEventListener('keydown', keyboard)
  window.addEventListener('workspace:search', open)
})

onBeforeUnmount(() => {
  window.removeEventListener('hashchange', recordVisit)
  window.removeEventListener('keydown', keyboard)
  window.removeEventListener('workspace:search', open)
  close(false)
})
</script>

<template>
  <button
    class="inline-flex h-8 items-center gap-2 rounded-full border border-border-strong bg-surface px-2.5 text-xs font-medium text-secondary shadow-xs transition-all hover:border-primary/40 hover:bg-surface-subtle hover:text-text"
    type="button"
    aria-label="打开全局命令面板（Ctrl 或 Command 加 K）"
    :disabled="disabled"
    @click="open"
  >
    <Icon name="search" :size="13" />
    <span class="hidden lg:inline">快速搜索…</span>
    <kbd class="rounded border border-border bg-surface-subtle px-1.5 py-0.5 font-mono text-[10px] font-semibold text-secondary">⌘K</kbd>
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
          aria-label="搜索商品 SKU、知识文档、会话、页面或快捷动作"
          aria-controls="workbench-command-results"
          :aria-expanded="true"
          :aria-activedescendant="matches[active] ? `command-${active}` : undefined"
          placeholder="搜索商品型号、知识文档、页面导航或快捷动作…"
          class="min-w-0 flex-1 border-0 bg-transparent text-sm text-text outline-none placeholder:text-secondary/70"
          @input="active = 0"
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
              'flex w-full items-center gap-3 rounded-xl px-3 py-2 text-left text-sm transition-colors',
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

        <p v-if="!matches.length && !searching && !failure" class="px-3 py-8 text-center text-xs text-secondary" role="status">
          没有匹配的命令或商品，请换个关键词试试。
        </p>
        <p v-if="failure" class="px-3 py-2 text-xs text-warning" role="status">{{ failure }}</p>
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
