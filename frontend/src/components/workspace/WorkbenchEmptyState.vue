<script setup lang="ts">
import Icon from '../Icon.vue'

withDefaults(defineProps<{
  icon?: string
  title: string
  description: string
  actionLabel?: string
  actionHref?: string
}>(), { icon: 'file-text' })
</script>

<template>
  <div class="workbench-empty-state">
    <span class="workbench-empty-icon"><Icon :name="icon" :size="22" /></span>
    <div class="workbench-empty-copy">
      <h3>{{ title }}</h3>
      <p>{{ description }}</p>
    </div>
    <a v-if="actionLabel && actionHref" class="button secondary" :href="actionHref">{{ actionLabel }} <Icon name="chevron-right" :size="15" /></a>
  </div>
</template>
