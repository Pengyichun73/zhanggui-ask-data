<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { selectTheme, themes } from '../../services/theme'
import { claimOverlay, releaseOverlay } from '../../services/overlays'
import MotionModal from '../ui/MotionModal.vue'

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
const commands = computed(() => [
  ...props.links.map(link => ({ id: link.path, label: link.title, group: '页面', run: () => { window.location.hash = link.path } })),
  { id: 'ai-prompt', label: '直接提问 AI', group: '工作台', run: () => { window.location.hash = `/workspace?focus=prompt&request=${Date.now()}` } },
  ...themes.map(theme => ({ id: theme.id, label: theme.label, group: '配色', run: () => selectTheme(theme.id) })),
])
type Command = (typeof commands.value)[number] & { subtitle?: string }
const results = ref<Command[]>([])
const searching = ref(false)
const failure = ref('')
const recent = ref<string[]>([])
const recentKey = () => scopedStorageKey('zhanggui.recent-pages.v1')
const matches = computed<Command[]>(() => {
  const term = query.value.trim().toLowerCase()
  if (term) return [...commands.value.filter(item => `${item.group} ${item.label}`.toLowerCase().includes(term)), ...results.value]
  const visited = recent.value.flatMap(id => commands.value.filter(item => item.id.split('?')[0] === id && item.group === '页面'))
  return [...visited.map(item => ({ ...item, group: '最近访问' })), ...commands.value.filter(item => !visited.includes(item))]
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
    try {
      const response = await fetch(`${resolveBaseUrl()}/api/v1/workspace/search?q=${encodeURIComponent(term)}&limit=5`, { credentials: 'include', signal: controller.signal })
      if (!response.ok) throw new Error()
      const data = await response.json()
      if (controller.signal.aborted) return
      const groups = { products: '商品', documents: '知识文档', sessions: '历史会话' }
      const found: Command[] = []
      for (const [key, group] of Object.entries(groups)) {
        if (key === 'products' && !catalogEnabled) continue
        for (const item of data[key]) {
          if (typeof item?.title !== 'string' || typeof item.route !== 'string') continue
          const path = item.route.replace(/^#/, '').replace(/^\/catalog\/products\//, '/catalog/sku/')
          if (!/^\/(?:catalog\/sku\/|knowledge\/documents\/|workspace\?session=)[\w.-]+$/.test(path)) continue
          found.push({ id: path, label: item.title, group, subtitle: typeof item.subtitle === 'string' ? item.subtitle : '',
            run: () => { window.location.hash = path } })
        }
      }
      results.value = found
    } catch {
      if (!controller.signal.aborted) failure.value = '跨模块检索暂不可用，仍可使用页面和配色命令。'
    } finally {
      if (!controller.signal.aborted) searching.value = false
    }
  }, 250)
  cleanup(() => { clearTimeout(timer); controller.abort() })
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
  query.value = ''; active.value = 0
  recent.value = readRecent()
  openState.value = true
  await nextTick(); input.value?.focus()
}
function readRecent(): string[] {
  try {
    const stored = JSON.parse(localStorage.getItem(recentKey()) ?? '[]')
    return Array.isArray(stored) ? [...new Set(stored.filter(item => typeof item === 'string'))].slice(0, 5) : []
  } catch { return [] }
}
function recordVisit() {
  const path = window.location.hash.slice(1).split('?')[0]
  if (!path || !props.links.some(link => link.path.split('?')[0] === path)) return
  try { localStorage.setItem(recentKey(), JSON.stringify([path, ...readRecent().filter(item => item !== path)].slice(0, 5))) } catch {}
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
    event.preventDefault(); if (openState.value) close(); else void open()
  }
}
function move(event: KeyboardEvent) {
  if (!['ArrowDown', 'ArrowUp', 'Home', 'End', 'Enter'].includes(event.key) || event.isComposing) return
  event.preventDefault()
  if (event.key === 'Enter') { execute(active.value); return }
  if (event.key === 'Home') active.value = 0
  else if (event.key === 'End') active.value = Math.max(0, matches.value.length - 1)
  else active.value = (active.value + (event.key === 'ArrowDown' ? 1 : -1) + matches.value.length) % Math.max(1, matches.value.length)
  scrollActive()
}
function scrollActive() {
  void nextTick(() => surface.value?.querySelector<HTMLElement>(`#command-${active.value}`)?.scrollIntoView({ block: 'nearest' }))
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
  <button class="icon-btn tactile command-trigger" type="button" aria-label="打开快捷命令（Ctrl 或 Command 加 K）" :disabled="disabled" @click="open"><span aria-hidden="true">⌘K</span></button>
  <MotionModal :open="openState" labelled-by="command-palette-title" @close="close()">
    <div ref="surface" class="command-surface">
      <h2 id="command-palette-title" class="sr-only">快捷命令</h2>
      <div class="command-search"><input ref="input" v-model="query" role="combobox" aria-label="搜索商品、文档、会话、页面或配色" aria-controls="workbench-command-results" :aria-expanded="true" :aria-activedescendant="matches[active] ? `command-${active}` : undefined" placeholder="搜索商品、文档、会话或命令…" @input="active = 0" @keydown="move" /><button type="button" class="icon-btn" aria-label="关闭快捷命令" @click="close()">Esc</button></div>
      <div id="workbench-command-results" class="command-results" role="listbox" :aria-busy="searching" aria-label="可用命令">
        <template v-for="(item, index) in matches" :key="item.id">
          <div v-if="index === 0 || matches[index - 1]?.group !== item.group" class="command-group-label" aria-hidden="true">{{ item.group }}</div>
          <button :id="`command-${index}`" type="button" role="option" :aria-selected="active === index" @pointermove="active = index" @click="execute(index)">
            <span><template v-for="(part, partIndex) in highlightParts(item.label)" :key="partIndex"><mark v-if="part.hit" class="command-mark">{{ part.text }}</mark><template v-else>{{ part.text }}</template></template><small v-if="item.subtitle" class="command-subtitle">{{ item.subtitle }}</small></span>
            <small>{{ item.group }}</small>
          </button>
        </template>
        <p v-if="!matches.length && !searching && !failure" role="status">没有匹配命令，请换个关键词。</p>
      </div>
      <p v-if="searching || failure" class="command-group-label" role="status">{{ searching ? '检索中…' : failure }}</p>
      <div class="command-footer" aria-hidden="true">
        <span><kbd>↑</kbd><kbd>↓</kbd> 选择</span>
        <span><kbd>Enter</kbd> 打开</span>
        <span><kbd>Esc</kbd> 关闭</span>
        <span>工作台 <kbd>[</kbd> 会话 <kbd>]</kbd> 资料 <kbd>/</kbd> 提问</span>
      </div>
    </div>
  </MotionModal>
</template>
<style scoped>
.command-results [role="option"] > span { min-width: 0; overflow-wrap: anywhere; text-align: left; }
.command-subtitle { display: block; margin-top: 3px; color: var(--color-secondary); }
</style>
