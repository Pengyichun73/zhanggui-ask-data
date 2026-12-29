<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { copy } from '../../platform'
import Icon from '../Icon.vue'

const props = withDefaults(defineProps<{
  code: string
  language?: string
  ariaLabel?: string
  collapseLines?: number
  compact?: boolean
}>(), {
  language: '',
  ariaLabel: '代码块',
  collapseLines: 14,
  compact: false,
})

const emit = defineEmits<{ copied: [] }>()

const copied = ref(false)
const expanded = ref(false)
let timer: number | undefined

const displayLang = computed(() => {
  const raw = props.language.trim()
  return raw ? raw.toUpperCase() : '代码'
})

const lineCount = computed(() => {
  if (!props.code) return 0
  return props.code.replace(/\r\n/g, '\n').split('\n').length
})

const isCollapsible = computed(() => lineCount.value > props.collapseLines || props.code.length > 900)

async function handleCopy() {
  await copy(props.code)
  copied.value = true
  emit('copied')
  if (timer) window.clearTimeout(timer)
  timer = window.setTimeout(() => { copied.value = false }, 1800)
}

onBeforeUnmount(() => {
  if (timer) window.clearTimeout(timer)
})
</script>

<template>
  <div :class="['prose-code-card', { 'is-compact': compact, 'is-collapsed': isCollapsible && !expanded }]">
    <div class="prose-code-head">
      <span class="prose-code-lang">
        <span>{{ displayLang }}</span>
        <span v-if="lineCount > 1" class="prose-code-lines">{{ lineCount }} 行</span>
      </span>
      <div class="prose-code-actions">
        <button
          v-if="isCollapsible"
          type="button"
          class="prose-code-btn"
          :aria-expanded="expanded"
          @click="expanded = !expanded"
        >
          {{ expanded ? '收起代码' : '展开全部' }}
        </button>
        <button
          type="button"
          :class="['prose-code-btn', { 'is-copied': copied }]"
          @click="handleCopy"
        >
          <Icon v-if="copied" name="check" :size="12" />
          <span>{{ copied ? '已复制' : '复制' }}</span>
        </button>
      </div>
    </div>
    <div class="prose-code-body">
      <pre class="prose-code-pre" tabindex="0" :aria-label="ariaLabel"><code>{{ code }}</code></pre>
      <div v-if="isCollapsible && !expanded" class="prose-code-fade" aria-hidden="true"></div>
    </div>
  </div>
</template>

<style scoped>
.prose-code-card {
  border: 1px solid var(--color-border-strong);
  border-radius: var(--radius-control);
  background: var(--color-code-bg);
  box-shadow: var(--rim-light);
  overflow: hidden;
  margin: 8px 0;
}
.prose-code-card.is-compact {
  margin: 6px 0 0;
}
.prose-code-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 6px 10px 6px 12px;
  background: var(--color-table-header);
  border-bottom: 1px solid var(--color-border);
  font-size: 11.5px;
}
.prose-code-lang {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-family: var(--font-mono);
  font-weight: 600;
  letter-spacing: 0.03em;
  color: var(--color-secondary);
}
.prose-code-lines {
  font-weight: 400;
  color: var(--color-muted);
  font-variant-numeric: tabular-nums;
}
.prose-code-actions {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.prose-code-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  min-height: 26px;
  padding: 2px 9px;
  border: 1px solid var(--color-border-strong);
  border-radius: var(--radius-small);
  background: var(--color-surface);
  color: var(--color-secondary);
  font-size: 11.5px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color var(--duration-release) var(--ease-tactile),
    border-color var(--duration-release) var(--ease-tactile),
    color var(--duration-release) var(--ease-tactile),
    transform var(--duration-release) var(--ease-tactile);
}
.prose-code-btn:hover {
  background: var(--color-surface-subtle);
  color: var(--color-text);
  border-color: var(--color-primary-border);
}
.prose-code-btn:active {
  transition-duration: var(--duration-press);
  transform: scale(var(--press-scale-sm));
}
.prose-code-btn.is-copied {
  background: var(--color-success-bg);
  border-color: var(--color-success-border);
  color: var(--color-success);
}
.prose-code-body {
  position: relative;
}
.prose-code-pre {
  margin: 0;
  padding: 12px 14px;
  overflow: auto;
  font-family: var(--font-mono);
  font-size: 12.5px;
  line-height: 1.6;
  tab-size: 2;
  color: var(--color-text);
  white-space: pre;
  font-variant-numeric: tabular-nums;
  scrollbar-gutter: stable;
}
.prose-code-card.is-collapsed .prose-code-pre {
  max-height: 260px;
  overflow: hidden;
}
.prose-code-fade {
  position: absolute;
  inset: auto 0 0;
  height: 44px;
  pointer-events: none;
  background: linear-gradient(180deg, transparent 0%, var(--color-code-bg) 92%);
}
@media (prefers-reduced-motion: reduce) {
  .prose-code-btn {
    transition: none;
  }
  .prose-code-btn:active {
    transform: none;
  }
}
</style>
