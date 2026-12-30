<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'
import { prefersReducedMotion } from '../../services/motion'

const props = withDefaults(
  defineProps<{
    value: number
    decimals?: number
    prefix?: string
    suffix?: string
    duration?: number
  }>(),
  {
    decimals: 0,
    prefix: '',
    suffix: '',
    duration: 520,
  },
)

const display = ref<number>(props.value)
let raf = 0

function animateTo(target: number) {
  if (raf) cancelAnimationFrame(raf)
  if (!Number.isFinite(target) || prefersReducedMotion() || props.duration <= 0) {
    display.value = target
    return
  }
  const start = Number.isFinite(display.value) ? display.value : 0
  if (Math.abs(target - start) < 0.0001) {
    display.value = target
    return
  }
  const t0 = performance.now()
  const dur = props.duration
  const tick = (now: number) => {
    const progress = Math.min(1, (now - t0) / dur)
    const eased = 1 - (1 - progress) ** 3
    display.value = start + (target - start) * eased
    if (progress < 1) {
      raf = requestAnimationFrame(tick)
    } else {
      display.value = target
      raf = 0
    }
  }
  raf = requestAnimationFrame(tick)
}

watch(
  () => props.value,
  next => animateTo(next),
  { immediate: true },
)

onBeforeUnmount(() => {
  if (raf) cancelAnimationFrame(raf)
})

function formatted(): string {
  if (!Number.isFinite(display.value)) return '0'
  return display.value.toLocaleString('zh-CN', {
    minimumFractionDigits: props.decimals,
    maximumFractionDigits: props.decimals,
  })
}
</script>

<template>
  <span class="tabular">{{ prefix }}{{ formatted() }}{{ suffix }}</span>
</template>
