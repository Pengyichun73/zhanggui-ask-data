<script setup lang="ts">
import { computed } from 'vue'
import { cn } from '../../lib/utils'

const props = withDefaults(
  defineProps<{
    class?: string
    duration?: number
    borderWidth?: number
    colorFrom?: string
    colorTo?: string
    delay?: number
    active?: boolean
  }>(),
  {
    class: '',
    duration: 8,
    borderWidth: 1.5,
    colorFrom: '#A4661B',
    colorTo: '#2A5C8F',
    delay: 0,
    active: true,
  },
)

const beamStyle = computed(() => ({
  '--beam-duration': `${props.duration}s`,
  '--beam-delay': `${props.delay}s`,
  '--beam-width': `${props.borderWidth}px`,
  '--beam-from': props.colorFrom,
  '--beam-to': props.colorTo,
}))
</script>

<template>
  <span
    v-if="active"
    aria-hidden="true"
    :class="cn('atelier-border-beam pointer-events-none absolute inset-0 rounded-[inherit]', props.class)"
    :style="beamStyle"
  />
</template>

<style scoped>
.atelier-border-beam {
  padding: var(--beam-width, 1.5px);
  background: conic-gradient(
    from var(--beam-angle, 0deg),
    transparent 0deg 260deg,
    var(--beam-from, #a4661b) 300deg,
    var(--beam-to, #2a5c8f) 338deg,
    transparent 360deg
  );
  -webkit-mask:
    linear-gradient(#fff 0 0) content-box,
    linear-gradient(#fff 0 0);
  -webkit-mask-composite: xor;
  mask:
    linear-gradient(#fff 0 0) content-box,
    linear-gradient(#fff 0 0);
  mask-composite: exclude;
  animation: atelier-border-beam var(--beam-duration, 8s) linear var(--beam-delay, 0s) infinite;
  opacity: 0.9;
  z-index: 2;
}
</style>
