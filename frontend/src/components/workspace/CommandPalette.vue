<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { selectTheme, themes } from '../../services/theme'
import { claimOverlay, releaseOverlay } from '../../services/overlays'

const props = defineProps<{ links: { title: string; path: string }[]; disabled?: boolean }>()
const dialog = ref<HTMLDialogElement>()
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
const matches = computed(() => commands.value.filter(item => `${item.group} ${item.label}`.toLowerCase().includes(query.value.trim().toLowerCase())))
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
function close(restoreFocus = true) { dialog.value?.close(); releaseOverlay(overlay); if (restoreFocus) returnFocus?.focus({ preventScroll: true }) }
async function open() {
  if (props.disabled || dialog.value?.open) return
  returnFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
  claimOverlay(overlay, () => close(false))
  query.value = ''; active.value = 0
  dialog.value?.showModal()
  await nextTick(); input.value?.focus()
}
function execute(index: number) { const command = matches.value[index]; if (!command) return; close(); command.run() }
function keyboard(event: KeyboardEvent) {
  if (event.isComposing || event.repeat) return
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
    if (document.querySelector('dialog[open]') && !dialog.value?.open) return
    event.preventDefault(); if (dialog.value?.open) close(); else void open()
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
  void nextTick(() => dialog.value?.querySelector<HTMLElement>(`#command-${active.value}`)?.scrollIntoView({ block: 'nearest' }))
}
onMounted(() => window.addEventListener('keydown', keyboard))
onBeforeUnmount(() => { window.removeEventListener('keydown', keyboard); close(false) })
</script>

<template>
  <button class="icon-btn tactile command-trigger" type="button" aria-label="打开快捷命令（Ctrl 或 Command 加 K）" :disabled="disabled" @click="open"><span aria-hidden="true">⌘K</span></button>
  <dialog ref="dialog" class="command-palette" aria-label="快捷命令" @cancel.prevent="() => close()" @click="event => { if (event.target === dialog) close() }">
    <div class="command-surface">
      <div class="command-search"><input ref="input" v-model="query" role="combobox" aria-label="搜索页面或配色" aria-controls="workbench-command-results" :aria-expanded="true" :aria-activedescendant="matches[active] ? `command-${active}` : undefined" placeholder="跳转页面或切换配色…" @input="active = 0" @keydown="move" /><button type="button" class="icon-btn" aria-label="关闭快捷命令" @click="close()">Esc</button></div>
      <div id="workbench-command-results" class="command-results" role="listbox" aria-label="可用命令">
        <template v-for="(item, index) in matches" :key="item.id">
          <div v-if="index === 0 || matches[index - 1]?.group !== item.group" class="command-group-label" aria-hidden="true">{{ item.group }}</div>
          <button :id="`command-${index}`" type="button" role="option" :aria-selected="active === index" @pointermove="active = index" @click="execute(index)">
            <span><template v-for="(part, partIndex) in highlightParts(item.label)" :key="partIndex"><mark v-if="part.hit" class="command-mark">{{ part.text }}</mark><template v-else>{{ part.text }}</template></template></span>
            <small>{{ item.group }}</small>
          </button>
        </template>
        <p v-if="!matches.length" role="status">没有匹配命令，请换个关键词。</p>
      </div>
      <div class="command-footer" aria-hidden="true">
        <span><kbd>↑</kbd><kbd>↓</kbd> 选择</span>
        <span><kbd>Enter</kbd> 打开</span>
        <span><kbd>Esc</kbd> 关闭</span>
      </div>
    </div>
  </dialog>
</template>
