<script setup lang="ts">
import { computed, defineAsyncComponent, defineComponent, h, ref, type AsyncComponentLoader } from 'vue'
import PageLoadState from './PageLoadState.vue'

defineOptions({ inheritAttrs: false })
const props = defineProps<{ loader: AsyncComponentLoader }>()
const attempt = ref(0)
const loadingComponent = defineComponent({
  inheritAttrs: false,
  setup: () => () => h(PageLoadState),
})
const errorComponent = defineComponent({
  inheritAttrs: false,
  setup: () => () => h(PageLoadState, { failed: true, onRetry: () => { attempt.value++ } }),
})
const page = computed(() => {
  void attempt.value
  return defineAsyncComponent({ loader: props.loader, loadingComponent, errorComponent, delay: 0, suspensible: false })
})
</script>

<template>
  <component :is="page" v-bind="$attrs" />
</template>
