<script setup lang="ts">
import MotionPopover from '../ui/MotionPopover.vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { currentTheme, selectTheme, themeNotice, themes } from '../../services/theme'
import { claimOverlay, releaseOverlay } from '../../services/overlays'

const overlay = Symbol('theme')
const opened = ref(false)
const root = ref<HTMLElement>()
const trigger = ref<HTMLButtonElement>()
const descriptions = ['清晰白蓝基线 · 默认', '纯黑阶梯 · 细边高光', '沉稳冷灰 · 靛蓝', '青黛深黑 · 翠绿', '米霜暖纸 · 深琥珀']
const currentLabel = computed(() => themes.find(theme => theme.id === currentTheme.value)?.label ?? '清晰白蓝')

function close() {
  opened.value = false
  releaseOverlay(overlay)
}
async function toggle() {
  if (opened.value) {
    close()
    return
  }
  claimOverlay(overlay, close)
  opened.value = true
  await nextTick()
  root.value?.querySelector<HTMLElement>('[aria-checked="true"]')?.focus()
}
function choose(value: string) {
  selectTheme(value)
  close()
  trigger.value?.focus()
}
function outside(event: PointerEvent) {
  if (event.target instanceof Node && !root.value?.contains(event.target)) close()
}
function keyboard(event: KeyboardEvent) {
  if (!opened.value) return
  if (event.key === 'Escape') {
    event.preventDefault()
    event.stopPropagation()
    close()
    trigger.value?.focus()
    return
  }
  if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) return
  const options = Array.from(root.value?.querySelectorAll<HTMLButtonElement>('[role="menuitemradio"]') ?? [])
  const index = options.indexOf(document.activeElement as HTMLButtonElement)
  event.preventDefault()
  options[event.key === 'Home' ? 0 : event.key === 'End' ? options.length - 1 : (index + (event.key === 'ArrowDown' ? 1 : -1) + options.length) % options.length]?.focus()
}
onMounted(() => document.addEventListener('pointerdown', outside))
onBeforeUnmount(() => {
  document.removeEventListener('pointerdown', outside)
  close()
})
</script>

<template>
  <div ref="root" class="theme-menu-wrap v2-theme-wrap" @focusout="event => { if (!root?.contains(event.relatedTarget as Node)) close() }" @keydown="keyboard">
    <button
      ref="trigger"
      class="v2-tool-btn icon-only tactile"
      type="button"
      aria-haspopup="menu"
      :aria-expanded="opened"
      aria-controls="workbench-themes"
      :title="`切换工作台配色（当前：${currentLabel}）`"
      :aria-label="`切换工作台配色（当前：${currentLabel}）`"
      @click="toggle"
    >
      <span class="v2-swatch-dot" aria-hidden="true"></span>
    </button>
    <MotionPopover :open="opened" id="workbench-themes" class="v2-theme-popover" role="menu" aria-label="选择工作台配色">
      <div class="v2-theme-head"><span>工作台配色</span><span>点击切换</span></div>
      <button
        v-for="(theme, index) in themes"
        :key="theme.id"
        type="button"
        :class="['v2-theme-opt', 'tactile', { 'is-selected': currentTheme === theme.id }]"
        role="menuitemradio"
        :aria-checked="currentTheme === theme.id"
        @click="choose(theme.id)"
      >
        <span class="theme-opt-text">
          <strong>{{ theme.label }}</strong>
          <small>{{ descriptions[index] }}</small>
        </span>
        <span class="theme-chips" :data-palette="theme.id" aria-hidden="true"><i></i><i></i><i></i></span>
      </button>
    </MotionPopover>
    <span v-if="themeNotice" class="sr-only" role="status">{{ themeNotice }}</span>
  </div>
</template>

<style scoped>
.v2-theme-wrap {
  position: relative;
  flex-shrink: 0;
}
.v2-tool-btn {
  height: 34px;
  padding: 0 10px;
  border-radius: 8px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-secondary);
  font-size: 12.5px;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  cursor: pointer;
  white-space: nowrap;
  flex-shrink: 0;
  transition: background-color var(--duration-release) var(--ease-tactile), border-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), box-shadow var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.v2-tool-btn:hover {
  background: var(--color-surface-subtle);
  border-color: var(--color-secondary);
  color: var(--color-text);
}
.v2-tool-btn.icon-only {
  width: 34px;
  padding: 0;
}
.v2-swatch-dot {
  width: 12px;
  height: 12px;
  border-radius: 50%;
  background: linear-gradient(135deg, var(--color-primary) 50%, var(--color-selected) 50%);
  border: 1px solid color-mix(in srgb, var(--color-shadow) 22%, transparent);
  flex-shrink: 0;
}
.v2-theme-wrap :deep(.v2-theme-popover) {
  position: absolute;
  top: calc(100% + 8px);
  right: 0;
  z-index: 80;
  width: 224px;
  padding: 8px;
  background: var(--color-surface);
  border: 1px solid var(--color-border-strong);
  border-radius: 12px;
  box-shadow: 0 10px 24px -6px color-mix(in srgb, var(--color-shadow) 12%, transparent), 0 2px 6px color-mix(in srgb, var(--color-shadow) 5%, transparent);
  display: grid;
  gap: 4px;
}
.v2-theme-head {
  display: flex;
  justify-content: space-between;
  padding: 4px 8px 6px;
  font-size: 11px;
  color: var(--color-muted);
  border-bottom: 1px solid var(--color-border);
}
.v2-theme-opt {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  width: 100%;
  padding: 7px 8px;
  border-radius: 6px;
  border: 1px solid transparent;
  background: transparent;
  cursor: pointer;
  text-align: left;
  font-family: inherit;
}
.v2-theme-opt:hover {
  background: var(--color-surface-subtle);
}
.v2-theme-opt.is-selected {
  background: var(--color-selected);
  border-color: var(--color-primary-border);
}
.v2-theme-opt strong {
  display: block;
  font-size: 12.5px;
  color: var(--color-text);
}
.v2-theme-opt small {
  display: block;
  font-size: 11px;
  color: var(--color-muted);
}
</style>
