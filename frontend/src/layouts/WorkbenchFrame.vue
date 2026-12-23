<script setup lang="ts">
import { onMounted, ref } from 'vue'
import TopNavigation from '../components/workspace/TopNavigation.vue'

const props = withDefaults(defineProps<{
  sessionLayout?: boolean
  contentInert?: boolean
  opened?: boolean
  modal?: boolean
  assistantAvailable?: boolean
}>(), { sessionLayout: false, contentInert: false, opened: false, modal: false, assistantAvailable: false })
const emit = defineEmits<{ toggle: [event: MouseEvent]; root: [element: HTMLElement] }>()
const element = ref<HTMLElement>()
onMounted(() => { if (element.value) emit('root', element.value) })
function focusMain() {
  document.getElementById(props.sessionLayout ? 'main-content' : 'catalog-main')?.focus({ preventScroll: true })
}
</script>

<template>
  <div ref="element" :class="sessionLayout ? 'app-shell workspace' : 'workspace'">
    <button class="workbench-skip" type="button" :inert="modal || contentInert" @click="focusMain">跳至主要内容</button>
    <div v-if="sessionLayout" class="main-shell" :inert="contentInert">
      <div class="nav-wrap">
        <TopNavigation class="workbench-shared-header" :assistant-available="assistantAvailable" :opened="opened" :modal="modal" @toggle="emit('toggle', $event)">
          <template #leading><slot name="header-leading" /></template>
          <template #actions><slot name="header-actions" /></template>
        </TopNavigation>
      </div>
      <div v-if="$slots.toolbar" class="workbench-toolbar"><slot name="toolbar" /></div>
      <slot />
    </div>
    <template v-else>
      <div class="nav-wrap">
        <TopNavigation :assistant-available="assistantAvailable" :opened="opened" :modal="modal" @toggle="emit('toggle', $event)">
          <template #leading><slot name="header-leading" /></template>
          <template #session><slot name="session" /></template>
          <template #actions><slot name="header-actions" /></template>
        </TopNavigation>
      </div>
      <slot />
    </template>
    <slot name="reference" />
  </div>
</template>

<style scoped>
.workbench-skip { position: fixed; top: var(--space-8); left: var(--space-8); z-index: var(--z-toast); padding: var(--space-8) var(--space-16); color: var(--color-text); background: var(--color-surface); border: 1px solid var(--color-primary); border-radius: var(--radius-control); transform: translateY(-180%); }
.workbench-skip:focus-visible { transform: none; }
</style>
