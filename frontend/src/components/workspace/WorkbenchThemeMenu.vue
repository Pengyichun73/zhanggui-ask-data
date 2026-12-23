<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { currentTheme, selectTheme, themeNotice, themes } from '../../services/theme'
import { claimOverlay, releaseOverlay } from '../../services/overlays'
const overlay = Symbol('theme')
const opened = ref(false)
const root = ref<HTMLElement>()
const trigger = ref<HTMLButtonElement>()
const descriptions = ['清晰白蓝基线 · 默认', '纯黑阶梯 · 细边高光', '沉稳冷灰 · 靛蓝', '青黛深黑 · 翠绿', '米霜暖纸 · 深琥珀']
function close() { opened.value = false; releaseOverlay(overlay) }
async function toggle() { if (opened.value) { close(); return }; claimOverlay(overlay, close); opened.value = true; await nextTick(); root.value?.querySelector<HTMLElement>('[aria-checked="true"]')?.focus() }
function choose(value: string) { selectTheme(value); close(); trigger.value?.focus() }
function outside(event: PointerEvent) { if (event.target instanceof Node && !root.value?.contains(event.target)) close() }
function keyboard(event: KeyboardEvent) {
  if (!opened.value) return
  if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); close(); trigger.value?.focus(); return }
  if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) return
  const options = Array.from(root.value?.querySelectorAll<HTMLButtonElement>('[role="menuitemradio"]') ?? [])
  const index = options.indexOf(document.activeElement as HTMLButtonElement)
  event.preventDefault()
  options[event.key === 'Home' ? 0 : event.key === 'End' ? options.length - 1 : (index + (event.key === 'ArrowDown' ? 1 : -1) + options.length) % options.length]?.focus()
}
onMounted(() => document.addEventListener('pointerdown', outside))
onBeforeUnmount(() => { document.removeEventListener('pointerdown', outside); close() })
</script>
<template>
  <div ref="root" class="theme-menu-wrap" @focusout="event => { if (!root?.contains(event.relatedTarget as Node)) close() }" @keydown="keyboard">
    <button ref="trigger" class="icon-btn tactile" type="button" aria-haspopup="menu" :aria-expanded="opened" aria-controls="workbench-themes" aria-label="切换工作台配色" @click="toggle"><span class="swatch-dot" aria-hidden="true"></span><span class="btn-label">{{ themes.find(theme => theme.id === currentTheme)?.label }}</span></button>
    <div v-if="opened" id="workbench-themes" class="theme-popover" role="menu" aria-label="选择工作台配色"><div class="theme-popover-head"><span>工作台色调方案</span><span>默认白蓝 · 可自选</span></div><button v-for="(theme, index) in themes" :key="theme.id" type="button" class="theme-option tactile" role="menuitemradio" :aria-checked="currentTheme === theme.id" @click="choose(theme.id)"><span class="theme-opt-text"><strong>{{ theme.label }}</strong><small>{{ descriptions[index] }}</small></span><span class="theme-chips" :data-palette="theme.id" aria-hidden="true"><i></i><i></i><i></i></span></button></div><span v-if="themeNotice" class="sr-only" role="status">{{ themeNotice }}</span>
  </div>
</template>
