<script setup lang="ts">
import { computed, useId } from 'vue'

export type AnimatedGraphicName =
  | 'spinner'
  | 'doc-scan'
  | 'check-success'
  | 'doc-empty'
  | 'card-glow'
  | 'rank-bars'

const props = withDefaults(
  defineProps<{
    name: AnimatedGraphicName
    size?: number | string
    class?: string
  }>(),
  {
    size: 48,
    class: '',
  },
)

const uid = useId()
const ringGradId = computed(() => `ag-ring-${uid}`)
const hoverGlowId = computed(() => `ag-glow-${uid}`)
const blurFilterId = computed(() => `ag-blur-${uid}`)

const pxSize = computed(() => (typeof props.size === 'number' ? `${props.size}px` : props.size))
</script>

<template>
  <!-- 1. Orbital Spinner (gemini-svg 1) -->
  <svg
    v-if="name === 'spinner'"
    xmlns="http://www.w3.org/2000/svg"
    viewBox="0 0 120 120"
    :width="pxSize"
    :height="pxSize"
    :class="['ag-svg ag-spinner', props.class]"
    aria-hidden="true"
  >
    <defs>
      <linearGradient :id="ringGradId" x1="0%" y1="0%" x2="100%" y2="100%">
        <stop offset="0%" stop-color="var(--color-info)" />
        <stop offset="50%" stop-color="var(--color-success)" />
        <stop offset="100%" stop-color="var(--color-warning)" />
      </linearGradient>
    </defs>
    <circle cx="60" cy="60" r="36" class="ag-base-ring" />
    <g class="ag-spin-container">
      <circle cx="60" cy="60" r="36" :stroke="`url(#${ringGradId})`" class="ag-active-arc" />
    </g>
    <g class="ag-orbit-dot">
      <circle cx="60" cy="24" r="3.5" fill="var(--color-success)" />
    </g>
    <g class="ag-orbit-dot ag-orbit-2">
      <circle cx="60" cy="24" r="2.5" fill="var(--color-info)" />
    </g>
    <g class="ag-orbit-dot ag-orbit-3">
      <circle cx="60" cy="24" r="2" fill="var(--color-warning)" />
    </g>
  </svg>

  <!-- 2. Document Scan & Extraction (gemini-svg 2) -->
  <svg
    v-else-if="name === 'doc-scan'"
    xmlns="http://www.w3.org/2000/svg"
    viewBox="0 0 120 120"
    :width="pxSize"
    :height="pxSize"
    :class="['ag-svg ag-doc-scan', props.class]"
    aria-hidden="true"
  >
    <path d="M 42,32 L 68,32 L 78,42 L 78,88 L 42,88 Z" class="ag-doc-body" />
    <path d="M 68,32 L 68,42 L 78,42" stroke="var(--color-info)" stroke-width="2" fill="none" stroke-linejoin="round" />
    <line x1="50" y1="52" x2="70" y2="52" stroke="var(--color-border-strong)" stroke-width="1.8" stroke-linecap="round" />
    <line x1="50" y1="62" x2="64" y2="62" stroke="var(--color-border-strong)" stroke-width="1.8" stroke-linecap="round" />
    <line x1="50" y1="72" x2="60" y2="72" stroke="var(--color-border-strong)" stroke-width="1.8" stroke-linecap="round" />
    <path d="M 52,62 L 65,72 L 82,50" class="ag-data-line" />
    <circle cx="52" cy="62" r="2.5" class="ag-node-blink ag-delay-0" />
    <circle cx="65" cy="72" r="2.5" class="ag-node-blink ag-delay-1" />
    <circle cx="82" cy="50" r="3.2" class="ag-node-blink ag-delay-2" />
  </svg>

  <!-- 3. Verified Checkmark + Ripple (gemini-svg 3) -->
  <svg
    v-else-if="name === 'check-success'"
    xmlns="http://www.w3.org/2000/svg"
    viewBox="0 0 100 100"
    :width="pxSize"
    :height="pxSize"
    :class="['ag-svg ag-check-success', props.class]"
    aria-hidden="true"
  >
    <circle cx="50" cy="50" r="32" class="ag-ripple-ring" />
    <circle cx="50" cy="50" r="26" class="ag-circle-base" />
    <path d="M 38,50 L 46,58 L 62,42" class="ag-check-path" />
  </svg>

  <!-- 4. Breathing Empty Document (gemini-svg 4) -->
  <svg
    v-else-if="name === 'doc-empty'"
    xmlns="http://www.w3.org/2000/svg"
    viewBox="0 0 100 100"
    :width="pxSize"
    :height="pxSize"
    :class="['ag-svg ag-doc-empty', props.class]"
    aria-hidden="true"
  >
    <path d="M 36,30 L 56,30 L 64,38 L 64,74 L 36,74 Z" class="ag-doc-stroke" />
    <path d="M 56,30 L 56,38 L 64,38" stroke="var(--color-text-muted)" stroke-width="1.8" fill="none" />
    <line x1="42" y1="48" x2="58" y2="48" stroke="var(--color-border-strong)" stroke-width="1.8" stroke-linecap="round" />
    <line x1="42" y1="56" x2="52" y2="56" stroke="var(--color-border-strong)" stroke-width="1.8" stroke-linecap="round" />
    <line x1="42" y1="64" x2="50" y2="64" stroke="var(--color-border-strong)" stroke-width="1.8" stroke-linecap="round" />
    <circle cx="66" cy="34" r="5" class="ag-hint-dot-outer" />
    <circle cx="66" cy="34" r="3" class="ag-hint-dot" />
  </svg>

  <!-- 5. Luminous Card Hover Glow Frame (gemini-svg 5) -->
  <svg
    v-else-if="name === 'card-glow'"
    xmlns="http://www.w3.org/2000/svg"
    viewBox="0 0 300 300"
    preserveAspectRatio="none"
    :class="['ag-svg ag-card-glow', props.class]"
    aria-hidden="true"
  >
    <defs>
      <linearGradient :id="hoverGlowId" x1="0%" y1="0%" x2="100%" y2="100%">
        <stop offset="0%" stop-color="var(--color-info)" stop-opacity="0.72" />
        <stop offset="45%" stop-color="var(--color-success)" stop-opacity="0.72" />
        <stop offset="78%" stop-color="var(--color-warning)" stop-opacity="0.72" />
        <stop offset="100%" stop-color="var(--color-info)" stop-opacity="0.72" />
      </linearGradient>
      <filter :id="blurFilterId" x="-20%" y="-20%" width="140%" height="140%">
        <feGaussianBlur stdDeviation="5" result="blur" />
      </filter>
    </defs>
    <rect x="4" y="4" width="292" height="292" rx="16" :stroke="`url(#${hoverGlowId})`" :filter="`url(#${blurFilterId})`" class="ag-glow-blur" />
    <rect x="4" y="4" width="292" height="292" rx="16" :stroke="`url(#${hoverGlowId})`" class="ag-glow-rect" />
  </svg>

  <!-- 6. Multi-Criteria Ranking Bars Rising (gemini-svg 6) -->
  <svg
    v-else-if="name === 'rank-bars'"
    xmlns="http://www.w3.org/2000/svg"
    viewBox="0 0 160 120"
    :width="pxSize"
    :height="pxSize"
    :class="['ag-svg ag-rank-bars', props.class]"
    aria-hidden="true"
  >
    <g transform="translate(15, 20)">
      <line x1="15" y1="20" x2="115" y2="20" class="ag-rank-bar ag-rank-1" />
      <circle cx="123" cy="20" r="2.5" fill="var(--color-success)" class="ag-dot-match ag-delay-0" />
      <line x1="15" y1="36" x2="100" y2="36" class="ag-rank-bar ag-rank-2" />
      <circle cx="108" cy="36" r="2.2" fill="var(--color-info)" class="ag-dot-match ag-delay-r2" />
      <line x1="15" y1="52" x2="85" y2="52" class="ag-rank-bar ag-rank-3" />
      <circle cx="93" cy="52" r="2" fill="var(--color-warning)" class="ag-dot-match ag-delay-r3" />
      <line x1="15" y1="68" x2="70" y2="68" class="ag-rank-bar ag-rank-4" />
      <circle cx="78" cy="68" r="1.8" fill="var(--color-primary)" class="ag-dot-match ag-delay-r4" />
    </g>
  </svg>
</template>

<style scoped>
.ag-svg {
  display: inline-block;
  flex-shrink: 0;
  vertical-align: middle;
}

/* 1. Spinner */
@keyframes ag-spin {
  0% { transform: rotate(0deg); }
  100% { transform: rotate(360deg); }
}
.ag-base-ring {
  stroke: var(--color-border-strong);
  stroke-width: 2.5;
  fill: none;
  opacity: 0.55;
}
.ag-spin-container {
  transform-origin: 60px 60px;
  animation: ag-spin 2.2s cubic-bezier(0.4, 0.1, 0.3, 0.9) infinite;
}
.ag-active-arc {
  stroke-width: 3.5;
  stroke-linecap: round;
  fill: none;
  stroke-dasharray: 60, 160;
}
.ag-orbit-dot {
  transform-origin: 60px 60px;
  animation: ag-spin 1.8s linear infinite;
}
.ag-orbit-2 { animation-duration: 2.4s; animation-delay: -0.8s; }
.ag-orbit-3 { animation-duration: 3s; animation-delay: -1.5s; }

/* 2. Document Scan */
@keyframes ag-doc-pulse {
  0%, 100% { opacity: 0.38; transform: scale(0.96); }
  50% { opacity: 0.92; transform: scale(1.02); }
}
@keyframes ag-draw-line {
  0% { stroke-dashoffset: 80; }
  100% { stroke-dashoffset: 0; }
}
@keyframes ag-blink-dot {
  0%, 100% { transform: scale(0.8); opacity: 0.4; }
  50% { transform: scale(1.2); opacity: 1; }
}
.ag-doc-body {
  stroke: var(--color-info);
  stroke-width: 2.2;
  fill: none;
  stroke-linejoin: round;
  stroke-linecap: round;
  transform-origin: 60px 60px;
  animation: ag-doc-pulse 3s ease-in-out infinite;
}
.ag-data-line {
  stroke: var(--color-success);
  stroke-width: 2;
  stroke-linecap: round;
  fill: none;
  stroke-dasharray: 40;
  animation: ag-draw-line 2.5s cubic-bezier(0.4, 0, 0.2, 1) infinite;
}
.ag-node-blink {
  fill: var(--color-success);
  transform-box: fill-box;
  transform-origin: center;
  animation: ag-blink-dot 1.5s ease-in-out infinite;
}
.ag-delay-0 { animation-delay: 0s; }
.ag-delay-1 { animation-delay: 0.5s; }
.ag-delay-2 { animation-delay: 1s; }

/* 3. Check Success */
@keyframes ag-pop-in {
  0% { transform: scale(0.6); opacity: 0; }
  60% { transform: scale(1.06); opacity: 1; }
  100% { transform: scale(1); opacity: 1; }
}
@keyframes ag-draw-check {
  0% { stroke-dashoffset: 35; }
  100% { stroke-dashoffset: 0; }
}
@keyframes ag-ripple {
  0% { transform: scale(0.9); opacity: 0.65; }
  100% { transform: scale(1.3); opacity: 0; }
}
.ag-circle-base {
  fill: var(--color-success-bg);
  stroke: var(--color-success);
  stroke-width: 2.5;
  transform-origin: 50px 50px;
  animation: ag-pop-in 0.5s cubic-bezier(0.175, 0.885, 0.32, 1.275) forwards;
}
.ag-check-path {
  stroke: var(--color-success);
  stroke-width: 3.5;
  stroke-linecap: round;
  stroke-linejoin: round;
  fill: none;
  stroke-dasharray: 35;
  stroke-dashoffset: 35;
  animation: ag-draw-check 0.4s ease-out 0.28s forwards;
}
.ag-ripple-ring {
  stroke: var(--color-success);
  stroke-width: 1.5;
  fill: none;
  transform-origin: 50px 50px;
  animation: ag-ripple 0.8s ease-out 0.35s forwards;
}

/* 4. Empty Document */
@keyframes ag-breathe {
  0%, 100% { opacity: 0.45; transform: scale(1); }
  50% { opacity: 0.78; transform: scale(1.02); }
}
@keyframes ag-hint-pulse {
  0%, 100% { transform: scale(0.9); opacity: 0.5; }
  50% { transform: scale(1.15); opacity: 0.9; }
}
.ag-doc-stroke {
  stroke: var(--color-text-muted);
  stroke-width: 2;
  fill: none;
  stroke-linejoin: round;
  transform-origin: 50px 50px;
  animation: ag-breathe 2.5s ease-in-out infinite;
}
.ag-hint-dot {
  fill: var(--color-warning);
  transform-origin: 66px 34px;
  animation: ag-hint-pulse 2s ease-in-out infinite;
}
.ag-hint-dot-outer {
  stroke: var(--color-warning);
  stroke-width: 1;
  fill: none;
  transform-origin: 66px 34px;
  animation: ag-hint-pulse 2s ease-in-out infinite;
  animation-delay: 0.3s;
}

/* 5. Card Hover Glow Frame */
@keyframes ag-dash-move {
  0% { stroke-dashoffset: 1200; }
  100% { stroke-dashoffset: 0; }
}
@keyframes ag-breathe-glow {
  0%, 100% { opacity: 0.35; }
  50% { opacity: 0.7; }
}
.ag-card-glow {
  position: absolute;
  inset: -2px;
  width: calc(100% + 4px);
  height: calc(100% + 4px);
  pointer-events: none;
  z-index: 2;
  opacity: 0;
  transition: opacity 220ms ease;
}
.ag-glow-rect {
  fill: none;
  stroke-width: 3;
  stroke-linecap: round;
  stroke-dasharray: 200, 400;
  animation: ag-dash-move 4.5s linear infinite;
  animation-play-state: paused;
}
.ag-glow-blur {
  fill: none;
  stroke-width: 8;
  stroke-linecap: round;
  stroke-dasharray: 250, 350;
  animation: ag-dash-move 4.5s linear infinite, ag-breathe-glow 2.5s ease-in-out infinite;
  animation-play-state: paused;
}

:global(.feature-card:hover) .ag-glow-rect,
:global(.feature-card:focus-within) .ag-glow-rect,
:global(.feature-card:hover) .ag-glow-blur,
:global(.feature-card:focus-within) .ag-glow-blur {
  animation-play-state: running;
}

/* 6. Ranking Bars */
@keyframes ag-bar-rise {
  0% { transform: translateY(15px); opacity: 0.3; }
  35%, 65% { transform: translateY(0px); opacity: 1; }
  100% { transform: translateY(15px); opacity: 0.3; }
}
@keyframes ag-bar-pulse {
  0%, 100% { opacity: 0.5; }
  50% { opacity: 0.95; }
}
.ag-rank-bar {
  stroke-linecap: round;
  animation: ag-bar-rise 4.5s cubic-bezier(0.25, 1, 0.5, 1) infinite;
  opacity: 0.3;
}
.ag-rank-1 { stroke: var(--color-success); stroke-width: 4.5; animation-delay: 0s; }
.ag-rank-2 { stroke: var(--color-info); stroke-width: 4.5; animation-delay: 0.3s; }
.ag-rank-3 { stroke: var(--color-warning); stroke-width: 4.5; animation-delay: 0.6s; }
.ag-rank-4 { stroke: var(--color-primary); stroke-width: 4.5; animation-delay: 0.9s; }
.ag-dot-match {
  animation: ag-bar-pulse 2s ease-in-out infinite;
}
.ag-delay-r2 { animation-delay: 0.3s; }
.ag-delay-r3 { animation-delay: 0.6s; }
.ag-delay-r4 { animation-delay: 0.9s; }

@media (prefers-reduced-motion: reduce) {
  .ag-spin-container,
  .ag-orbit-dot,
  .ag-doc-body,
  .ag-data-line,
  .ag-node-blink,
  .ag-circle-base,
  .ag-check-path,
  .ag-ripple-ring,
  .ag-doc-stroke,
  .ag-hint-dot,
  .ag-hint-dot-outer,
  .ag-glow-rect,
  .ag-glow-blur,
  .ag-rank-bar,
  .ag-dot-match {
    animation: none !important;
  }
  .ag-check-path {
    stroke-dashoffset: 0;
  }
  .ag-rank-bar {
    opacity: 0.9;
  }
}
</style>
