<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { cn } from '../../lib/utils'

const props = withDefaults(
  defineProps<{
    containerRef: HTMLElement | null | undefined
    fromRef: HTMLElement | null | undefined
    toRef: HTMLElement | null | undefined
    class?: string
    curvature?: number
    reverse?: boolean
    duration?: number
    delay?: number
    pathColor?: string
    pathWidth?: number
    pathOpacity?: number
    gradientStartColor?: string
    gradientStopColor?: string
    startXOffset?: number
    startYOffset?: number
    endXOffset?: number
    endYOffset?: number
  }>(),
  {
    class: '',
    curvature: 0,
    reverse: false,
    duration: 3.6,
    delay: 0,
    pathColor: 'var(--color-border-strong)',
    pathWidth: 1.75,
    pathOpacity: 0.45,
    gradientStartColor: 'var(--color-warning)',
    gradientStopColor: 'var(--color-info)',
    startXOffset: 0,
    startYOffset: 0,
    endXOffset: 0,
    endYOffset: 0,
  },
)

const id = `beam-${Math.random().toString(36).slice(2, 10)}`
const pathD = ref('')
const svgWidth = ref(0)
const svgHeight = ref(0)

function updatePath() {
  const container = props.containerRef
  const fromEl = props.fromRef
  const toEl = props.toRef
  if (!container || !fromEl || !toEl) return

  const containerRect = container.getBoundingClientRect()
  if (!containerRect.width || !containerRect.height) return

  const rectA = fromEl.getBoundingClientRect()
  const rectB = toEl.getBoundingClientRect()

  svgWidth.value = containerRect.width
  svgHeight.value = containerRect.height

  const startX = rectA.left - containerRect.left + rectA.width / 2 + props.startXOffset
  const startY = rectA.top - containerRect.top + rectA.height / 2 + props.startYOffset
  const endX = rectB.left - containerRect.left + rectB.width / 2 + props.endXOffset
  const endY = rectB.top - containerRect.top + rectB.height / 2 + props.endYOffset

  const controlX = (startX + endX) / 2
  const controlY = (startY + endY) / 2 - props.curvature

  pathD.value = `M ${startX.toFixed(1)},${startY.toFixed(1)} Q ${controlX.toFixed(1)},${controlY.toFixed(1)} ${endX.toFixed(1)},${endY.toFixed(1)}`
}

let resizeObserver: ResizeObserver | null = null

function bindObserver() {
  resizeObserver?.disconnect()
  if (!props.containerRef || typeof ResizeObserver === 'undefined') return
  resizeObserver = new ResizeObserver(() => updatePath())
  resizeObserver.observe(props.containerRef)
  if (props.fromRef) resizeObserver.observe(props.fromRef)
  if (props.toRef) resizeObserver.observe(props.toRef)
  updatePath()
}

watch(
  () => [props.containerRef, props.fromRef, props.toRef, props.curvature] as const,
  () => {
    bindObserver()
  },
  { flush: 'post' },
)

onMounted(() => {
  bindObserver()
  window.addEventListener('resize', updatePath, { passive: true })
})

onBeforeUnmount(() => {
  resizeObserver?.disconnect()
  window.removeEventListener('resize', updatePath)
})
</script>

<template>
  <svg
    v-if="svgWidth > 0 && svgHeight > 0 && pathD"
    fill="none"
    :width="svgWidth"
    :height="svgHeight"
    :viewBox="`0 0 ${svgWidth} ${svgHeight}`"
    :class="cn('pointer-events-none absolute left-0 top-0 transform-gpu stroke-2', props.class)"
    aria-hidden="true"
  >
    <path
      :d="pathD"
      :stroke="pathColor"
      :stroke-width="pathWidth"
      :stroke-opacity="pathOpacity"
      stroke-linecap="round"
    />
    <path
      :d="pathD"
      :stroke="`url(#${id})`"
      :stroke-width="pathWidth + 0.5"
      stroke-opacity="1"
      stroke-linecap="round"
      class="atelier-animated-beam-path"
      :style="{
        strokeDasharray: '28 92',
        animation: `atelier-beam-flow ${duration}s cubic-bezier(0.16, 1, 0.3, 1) ${delay}s infinite ${reverse ? 'reverse' : 'normal'}`,
      }"
    />
    <defs>
      <linearGradient :id="id" gradientUnits="userSpaceOnUse" x1="0%" y1="0%" x2="100%" y2="0%">
        <stop offset="0%" :stop-color="gradientStartColor" stop-opacity="0" />
        <stop offset="25%" :stop-color="gradientStartColor" />
        <stop offset="75%" :stop-color="gradientStopColor" />
        <stop offset="100%" :stop-color="gradientStopColor" stop-opacity="0" />
      </linearGradient>
    </defs>
  </svg>
</template>

<style scoped>
@media (prefers-reduced-motion: reduce) {
  .atelier-animated-beam-path { display: none; }
}
</style>
