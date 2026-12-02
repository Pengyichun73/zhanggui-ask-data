<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{ name: string; size?: number }>()
const icons = import.meta.glob('../assets/icons/*.svg', { query: '?raw', import: 'default', eager: true }) as Record<string, string>
const source = computed(() => icons[`../assets/icons/${props.name}.svg`] ?? icons['../assets/icons/file-text.svg'])
</script>

<template>
  <span class="icon" :style="{ width: `${size ?? 20}px`, height: `${size ?? 20}px` }" aria-hidden="true" v-html="source"></span>
</template>
