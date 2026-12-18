<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref } from 'vue'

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
const active = ref(-1)
const root = ref<HTMLElement | null>(null)
const button = ref<HTMLButtonElement | null>(null)
const current = computed(() => props.options.find(option => option.value === props.modelValue))
const enabled = computed(() => props.options.map((option, index) => option.disabled ? -1 : index).filter(index => index >= 0))
function outside(event: PointerEvent) { if (root.value && !root.value.contains(event.target as Node)) closeMenu() }
function closeMenu(returnFocus = false) {
  open.value = false
  document.removeEventListener('pointerdown', outside, true)
  if (returnFocus) button.value?.focus()
}
function openMenu() {
  if (props.disabled) return
  open.value = true
  active.value = Math.max(0, props.options.findIndex(option => option.value === props.modelValue))
  void nextTick(() => document.addEventListener('pointerdown', outside, true))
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
}
function keydown(event: KeyboardEvent) {
  if (event.key === 'ArrowDown') { event.preventDefault(); move(1) }
  else if (event.key === 'ArrowUp') { event.preventDefault(); move(-1) }
  else if ((event.key === 'Enter' || event.key === ' ') && open.value) { event.preventDefault(); const option = props.options[active.value]; if (option) choose(option) }
  else if (event.key === 'Escape') { event.preventDefault(); closeMenu(true) }
}
onBeforeUnmount(() => document.removeEventListener('pointerdown', outside, true))
</script>

<template>
  <div ref="root" class="app-select" :class="[`app-select--${size}`, { 'is-open': open }]">
    <button ref="button" type="button" class="app-select__trigger" role="combobox" :aria-label="ariaLabel" :aria-expanded="open" aria-haspopup="listbox" :aria-disabled="disabled" :disabled="disabled" :aria-required="required" @click="open ? closeMenu() : openMenu()" @keydown="keydown">
      <span>{{ current?.label ?? placeholder }}</span><span class="app-select__chevron" aria-hidden="true">⌄</span>
    </button>
    <Transition name="select-pop">
      <div v-if="open" class="app-select__menu" role="listbox" :aria-label="ariaLabel">
        <button v-for="(option, index) in options" :key="option.value" type="button" role="option" class="app-select__option" :class="{ 'is-active': active === index, 'is-selected': option.value === modelValue }" :aria-selected="option.value === modelValue" :disabled="option.disabled" @mouseenter="active = index" @click="choose(option)">
          <span><strong>{{ option.label }}</strong><small v-if="option.description">{{ option.description }}</small></span><span v-if="option.value === modelValue" aria-hidden="true">✓</span>
        </button>
      </div>
    </Transition>
  </div>
</template>
