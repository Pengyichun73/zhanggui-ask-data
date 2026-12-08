<script setup lang="ts">
defineProps<{ width: number; minimum: number; maximum: number }>()
defineEmits<{ resize: [event: PointerEvent]; keyboard: [event: KeyboardEvent]; reset: [] }>()
</script>

<template>
  <div class="catalog-resize-handle" role="separator" tabindex="0" aria-label="调整伴随助手宽度，左右键调整，Home恢复，拖拽时Esc取消" aria-orientation="vertical" aria-controls="catalog-copilot" :aria-valuenow="width" :aria-valuemin="minimum" :aria-valuemax="maximum" @pointerdown="$emit('resize', $event)" @keydown="$emit('keyboard', $event)" @dblclick="$emit('reset')"><span></span></div>
</template>
