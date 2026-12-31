<script setup lang="ts">
defineProps<{ width: number; minimum: number; maximum: number }>()
defineEmits<{ resize: [event: PointerEvent]; keyboard: [event: KeyboardEvent]; reset: [] }>()
</script>

<template>
  <div class="resize-handle" role="separator" tabindex="0" aria-label="调整 AI 助手宽度，左右键调整，Home 恢复，End 最宽，拖拽时 Esc 取消" :aria-valuetext="`${width} 像素`" aria-orientation="vertical" aria-controls="catalog-copilot" :aria-valuenow="width" :aria-valuemin="minimum" :aria-valuemax="maximum" @pointerdown="$emit('resize', $event)" @keydown="$emit('keyboard', $event)" @dblclick="$emit('reset')"></div>
</template>

<style scoped>
.resize-handle { touch-action: none; }
@media (pointer: coarse) {
  .resize-handle::after { border-inline: 6px solid transparent; background-clip: content-box; box-sizing: content-box; margin-left: -6px; }
}
</style>
