<script setup lang="ts">
import { computed, useAttrs } from 'vue'
import { AnimatePresence, m } from 'motion-v'
import { popoverMotion } from '../../services/motion'

defineOptions({ inheritAttrs: false })
const props = defineProps<{ open: boolean; origin?: 'top' | 'bottom' }>()
const attrs = useAttrs()
const preset = computed(() => popoverMotion(props.origin))
const contentStyle = computed(() => ({
  ...(attrs.style && typeof attrs.style === 'object' ? attrs.style as Record<string, string> : {}),
  transformOrigin: props.origin ?? 'top',
}))
function disableLeavingMenu(element: Element) {
  element.setAttribute('inert', '')
}
</script>

<template>
  <AnimatePresence mode="wait" @before-leave="disableLeavingMenu">
    <m.div v-if="open" key="popover" v-bind="{ ...$attrs, ...preset }" :style="contentStyle">
      <slot />
    </m.div>
  </AnimatePresence>
</template>
