<script setup lang="ts">
import MotionModal from './MotionModal.vue'

defineProps<{ open: boolean; labelledBy: string; side?: 'left' | 'right' }>()
defineEmits<{ close: [] }>()
</script>

<template>
  <MotionModal :open="open" :labelled-by="labelledBy" :side="side ?? 'right'" @close="$emit('close')">
    <slot />
  </MotionModal>
</template>
