<script setup lang="ts">
import MotionModal from './MotionModal.vue'

defineProps<{ open: boolean; labelledBy: string; side?: 'left' | 'right'; busy?: boolean }>()
defineEmits<{ close: []; closed: [] }>()
</script>

<template>
  <MotionModal :open="open" :labelled-by="labelledBy" :side="side ?? 'right'" :busy="busy" @close="$emit('close')" @closed="$emit('closed')">
    <slot />
  </MotionModal>
</template>
