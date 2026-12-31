<script setup lang="ts">
import { computed } from 'vue'
import Icon from '../Icon.vue'
import AnimatedGraphic from '../ui/AnimatedGraphic.vue'

const props = withDefaults(defineProps<{
  icon?: string
  tone?: 'neutral' | 'error' | 'warning'
  title: string
  description: string
  actionLabel?: string
  actionHref?: string
}>(), { tone: 'neutral' })

const resolvedIcon = computed(() => {
  if (props.icon) return props.icon
  if (props.tone === 'error') return 'x'
  if (props.tone === 'warning') return 'list-checks'
  return 'file-text'
})
</script>

<template>
  <div :class="['workbench-empty-state', `tone-${tone}`]" :role="tone === 'error' ? 'alert' : undefined">
    <span class="workbench-empty-icon" aria-hidden="true">
      <AnimatedGraphic v-if="tone === 'neutral'" name="doc-empty" :size="52" />
      <Icon v-else :name="resolvedIcon" :size="22" />
    </span>
    <div class="workbench-empty-copy">
      <h3>{{ title }}</h3>
      <p>{{ description }}</p>
    </div>
    <div v-if="(actionLabel && actionHref) || $slots.default" class="workbench-empty-actions">
      <slot />
      <a v-if="actionLabel && actionHref" class="button secondary" :href="actionHref">{{ actionLabel }} <Icon name="chevron-right" :size="15" /></a>
    </div>
  </div>
</template>
