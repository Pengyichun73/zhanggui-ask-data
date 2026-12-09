<script setup lang="ts">
import Icon from '../Icon.vue'
defineEmits<{ open: [event: MouseEvent] }>()
</script>

<template>
  <div class="copilot-rail" aria-label="已收起的伴随助手"><button type="button" class="icon-btn tactile" aria-label="展开伴随助手" aria-controls="catalog-copilot" :aria-expanded="false" @click="$emit('open', $event)"><Icon name="book-open" :size="18" /></button><span class="rail-label" aria-hidden="true">AI 选型助手</span></div>
</template>
