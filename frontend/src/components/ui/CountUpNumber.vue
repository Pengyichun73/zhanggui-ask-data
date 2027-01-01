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
const motionPreference = window.matchMedia('(prefers-reduced-motion: reduce)')
let raf = 0
function finishAnimation() {
  if (raf) cancelAnimationFrame(raf)
  raf = 0
  display.value = props.value
}
motionPreference.addEventListener('change', finishAnimation)

function animateTo(target: number) {
  if (raf) cancelAnimationFrame(raf)
  if (!Number.isFinite(target) || !Number.isFinite(display.value) || prefersReducedMotion() || props.duration <= 0) {
    finishAnimation()
    return
  }
  const start = display.value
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
  motionPreference.removeEventListener('change', finishAnimation)
  if (raf) cancelAnimationFrame(raf)
})

function formatted(value: number): string {
  if (!Number.isFinite(value)) return '—'
  return value.toLocaleString('zh-CN', {
    minimumFractionDigits: props.decimals,
    maximumFractionDigits: props.decimals,
  })
}
</script>

<template>
  <span class="tabular">
    <span aria-hidden="true">{{ prefix }}{{ formatted(display) }}{{ suffix }}</span>
    <span class="sr-only">{{ prefix }}{{ formatted(value) }}{{ suffix }}</span>
  </span>
</template>
