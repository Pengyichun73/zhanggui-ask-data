<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from 'vue'
import { claimOverlay, releaseOverlay } from '../services/overlays'
import MotionPopover from './ui/MotionPopover.vue'

export type AppSelectOption = { value: string; label: string; description?: string; disabled?: boolean }
const props = withDefaults(defineProps<{
  modelValue: string
  options: AppSelectOption[]
  placeholder?: string
  disabled?: boolean
  required?: boolean
  size?: 'sm' | 'md'
  ariaLabel?: string
}>(), { placeholder: '请选择', disabled: false, required: false, size: 'md', ariaLabel: '请选择' })
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()
const open = ref(false)
const openingUpward = ref(false)
const overlay = Symbol('select')
const active = ref(-1)
const root = ref<HTMLElement | null>(null)
const button = ref<HTMLButtonElement | null>(null)
const menu = ref<HTMLElement | null>(null)
const menuStyle = ref<Record<string, string>>({})
const menuId = `app-select-${useId()}`
const current = computed(() => props.options.find(option => option.value === props.modelValue))
const enabled = computed(() => props.options.map((option, index) => option.disabled ? -1 : index).filter(index => index >= 0))
function outside(event: PointerEvent) { if (root.value && !root.value.contains(event.target as Node)) closeMenu() }
function positionMenu() {
  const anchor = button.value?.getBoundingClientRect()
  if (!anchor) return
  const gap = 6
  const width = Math.min(Math.max(anchor.width, 148), Math.max(0, window.innerWidth - 24))
  const viewport = window.visualViewport
  const top = viewport?.offsetTop ?? 0
  const heightAvailable = viewport?.height ?? window.innerHeight
  const maxHeight = Math.min(280, heightAvailable - 24)
  const below = top + heightAvailable - anchor.bottom - 12
  const above = anchor.top - top - 12
  const upward = below < Math.min(180, menu.value?.scrollHeight ?? 180) && above > below
  openingUpward.value = upward
  const height = Math.min(maxHeight, upward ? above : below)
  menuStyle.value = {
    left: `${Math.max(12, Math.min(anchor.left, window.innerWidth - width - 12))}px`,
    width: `${width}px`,
    maxHeight: `${Math.max(32, height - gap)}px`,
    top: upward ? 'auto' : `${anchor.bottom + gap}px`,
    bottom: upward ? `${window.innerHeight - anchor.top + gap}px` : 'auto',
  }
}
function reposition() { positionMenu() }
function focusLeft(event: FocusEvent) {
  if (!(event.relatedTarget instanceof Node) || !root.value?.contains(event.relatedTarget)) closeMenu()
}
function closeMenu(returnFocus = false) {
  open.value = false
  releaseOverlay(overlay)
  document.removeEventListener('pointerdown', outside, true)
  window.removeEventListener('resize', reposition)
  window.visualViewport?.removeEventListener('resize', reposition)
  window.removeEventListener('scroll', reposition, true)
  if (returnFocus) button.value?.focus()
}
function openMenu() {
  if (props.disabled) return
  claimOverlay(overlay, closeMenu)
  open.value = true
  const selected = props.options.findIndex(option => option.value === props.modelValue && !option.disabled)
  active.value = selected >= 0 ? selected : enabled.value[0] ?? -1
  void nextTick(() => {
    if (!open.value) return
    positionMenu()
    menu.value?.querySelector<HTMLElement>(`#${CSS.escape(`${menuId}-option-${active.value}`)}`)?.scrollIntoView({ block: 'nearest' })
    document.addEventListener('pointerdown', outside, true)
    window.addEventListener('resize', reposition)
    window.visualViewport?.addEventListener('resize', reposition)
    window.addEventListener('scroll', reposition, true)
  })
}
function choose(option: AppSelectOption) {
  if (option.disabled) return
  emit('update:modelValue', option.value)
  closeMenu(true)
}
function move(step: number) {
  if (!open.value) { openMenu(); return }
  const list = enabled.value
  if (!list.length) return
  const currentIndex = list.indexOf(active.value)
  active.value = list[(currentIndex + step + list.length) % list.length]!
  void nextTick(() => menu.value?.querySelector<HTMLElement>(`#${CSS.escape(`${menuId}-option-${active.value}`)}`)?.scrollIntoView({ block: 'nearest' }))
}
function keydown(event: KeyboardEvent) {
  if (event.key === 'Tab') { closeMenu(); return }
  if (event.key === 'ArrowDown') { event.preventDefault(); move(1) }
  else if (event.key === 'ArrowUp') { event.preventDefault(); move(-1) }
  else if (event.key === 'Home' && open.value) { event.preventDefault(); active.value = enabled.value[0] ?? -1 }
  else if (event.key === 'End' && open.value) { event.preventDefault(); active.value = enabled.value.at(-1) ?? -1 }
  else if ((event.key === 'Enter' || event.key === ' ') && open.value) { event.preventDefault(); const option = props.options[active.value]; if (option) choose(option) }
  else if (event.key === 'Escape' && open.value) { event.preventDefault(); event.stopPropagation(); closeMenu(true) }
}
watch(() => active.value, value => {
  if (!open.value || value < 0) return
  void nextTick(() => menu.value?.querySelector<HTMLElement>(`#${CSS.escape(`${menuId}-option-${value}`)}`)?.scrollIntoView({ block: 'nearest' }))
})
watch(() => props.disabled, disabled => { if (disabled) closeMenu() })
watch(() => props.options, () => {
  if (!open.value) return
  if (!enabled.value.includes(active.value)) active.value = enabled.value[0] ?? -1
  void nextTick(positionMenu)
}, { deep: true })
onBeforeUnmount(() => closeMenu())
</script>

<template>
  <div ref="root" class="app-select" :class="[`app-select--${size}`, { 'is-open': open }]" @focusout="focusLeft">
    <button ref="button" type="button" class="app-select__trigger" role="combobox" :aria-label="ariaLabel" :aria-expanded="open" :aria-controls="menuId" :aria-activedescendant="open && active >= 0 ? `${menuId}-option-${active}` : undefined" aria-haspopup="listbox" :aria-disabled="disabled" :disabled="disabled" :aria-required="required" @click="open ? closeMenu() : openMenu()" @keydown="keydown">
      <span class="app-select__label">{{ current?.label ?? placeholder }}</span>
      <svg class="app-select__chevron" width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <path d="M4 6l4 4 4-4" />
      </svg>
    </button>
    <MotionPopover :open="open" :origin="openingUpward ? 'bottom' : 'top'" class="app-select__menu" :style="menuStyle">
      <div :id="menuId" ref="menu" class="app-select__list" role="listbox" :aria-label="ariaLabel">
        <button v-for="(option, index) in options" :id="`${menuId}-option-${index}`" :key="option.value" type="button" role="option" tabindex="-1" class="app-select__option" :class="{ 'is-active': active === index, 'is-selected': option.value === modelValue }" :aria-selected="option.value === modelValue" :disabled="option.disabled" @mousedown.prevent @keydown="keydown" @mouseenter="active = index" @click="choose(option)">
          <span class="app-select__option-text"><strong>{{ option.label }}</strong><small v-if="option.description">{{ option.description }}</small></span>
          <svg v-if="option.value === modelValue" class="app-select__check" width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path d="M3.5 8.5 6.5 11.5 12.5 4.5" />
          </svg>
        </button>
      </div>
    </MotionPopover>
  </div>
</template>
