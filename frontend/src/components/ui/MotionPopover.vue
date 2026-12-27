<script setup lang="ts">
import { computed } from 'vue'
import { AnimatePresence, m } from 'motion-v'
import { popoverMotion } from '../../services/motion'

defineOptions({ inheritAttrs: false })
const props = defineProps<{ open: boolean; origin?: 'top' | 'bottom' }>()
const preset = computed(() => popoverMotion(props.origin))
function disableLeavingMenu(element: Element) {
  element.setAttribute('inert', '')
}
</script>

<template>
  <AnimatePresence mode="wait" @before-leave="disableLeavingMenu">
    <m.div v-if="open" key="popover" v-bind="{ ...$attrs, ...preset }" :style="{ transformOrigin: origin ?? 'top' }">
      <slot />
    </m.div>
  </AnimatePresence>
</template>
