<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { CatalogQuery } from '../types'
import { catalogHref } from '../catalog-query'
const props = defineProps<{ query: CatalogQuery; total: number; returned: number }>()
const current = computed(() => Math.floor(props.query.offset / props.query.limit) + 1)
const maximum = computed(() => Math.max(1, Math.ceil(props.total / props.query.limit)))
const pages = computed(() => [...new Set([1, current.value - 1, current.value, current.value + 1, maximum.value])].filter(value => value >= 1 && value <= maximum.value).sort((first, second) => first - second))
const target = ref(current.value)
const error = ref('')
watch(current, value => { target.value = value; error.value = '' })
function href(offset: number) { return catalogHref({ ...props.query, offset }) }
function jump() {
  error.value = ''
  if (!Number.isSafeInteger(target.value) || target.value < 1 || target.value > maximum.value || (target.value - 1) * props.query.limit > 1000000) { error.value = '页码超出当前结果或可读取范围。'; return }
  window.location.hash = href((target.value - 1) * props.query.limit).slice(1)
}
</script>
<template>
  <nav class="pagination" aria-label="商品目录分页">
    <span class="page-info">显示第 {{ returned ? query.offset + 1 : 0 }}–{{ returned ? query.offset + returned : 0 }} 项，共 {{ total }} 款型号</span>
    <div class="page-right">
      <div class="page-btns">
        <a v-if="query.offset > 0" class="pg-btn" :href="href(Math.max(0, query.offset - query.limit))">上一页</a>
        <button v-else class="pg-btn" type="button" disabled>上一页</button>
        <template v-for="(number, index) in pages" :key="number">
          <span v-if="index && number > pages[index - 1]! + 1" class="pg-ellipsis" aria-hidden="true">…</span>
          <a v-if="(number - 1) * query.limit <= 1000000" :class="['pg-btn', { 'is-current': current === number }]" :aria-current="current === number ? 'page' : undefined" :href="href((number - 1) * query.limit)">{{ number }}</a>
        </template>
        <a v-if="query.offset + query.limit < total && query.offset + query.limit <= 1000000" class="pg-btn" :href="href(query.offset + query.limit)">下一页</a>
        <button v-else class="pg-btn" type="button" disabled>下一页</button>
      </div>
      <label class="page-size-wrap">
        <span>每页</span>
        <span>{{ query.limit }} 条</span>
      </label>
      <form class="page-jump" @submit.prevent="jump">
        <label>第 <input v-model.number="target" type="number" min="1" :max="maximum" step="1" aria-label="目标页码" /> / {{ maximum }} 页</label>
        <button class="pg-btn" type="submit">跳转</button>
      </form>
    </div>
    <p v-if="error" class="page-error" role="alert">{{ error }}</p>
  </nav>
</template>
<style scoped>
.pagination {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding-top: 6px;
  font-size: 13px;
  color: var(--color-secondary);
}
.page-info {
  font-variant-numeric: tabular-nums;
}
.page-right {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
.page-right, .page-btns, .page-jump { min-width: 0; max-width: 100%; flex-wrap: wrap; }
.page-btns {
  display: flex;
  align-items: center;
  gap: 6px;
}
.pg-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 36px;
  min-height: 36px;
  padding: 0 10px;
  border-radius: 6px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-secondary);
  font-size: var(--font-auxiliary);
  font-weight: 500;
  text-decoration: none;
  cursor: pointer;
  transition: background-color var(--duration-release) var(--ease-tactile), border-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), box-shadow var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.pg-btn:hover:not(:disabled) {
  border-color: var(--color-primary-border);
  background: var(--color-selected);
  color: var(--color-primary);
}
.pg-btn.is-current {
  background: var(--color-primary);
  border-color: var(--color-primary);
  color: var(--color-on-primary);
  font-weight: 600;
}
.pg-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.pg-ellipsis {
  color: var(--color-secondary);
  padding: 0 2px;
}
.page-size-wrap {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: var(--font-auxiliary);
}
.page-size-wrap :deep(.app-select) {
  min-width: 84px;
}
.page-jump {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: var(--font-auxiliary);
}
.page-jump input {
  width: 76px;
  height: 36px;
  padding: 0 8px;
  border: 1px solid var(--color-border-strong);
  border-radius: 6px;
  background: var(--color-surface);
  color: var(--color-text);
  font-size: var(--font-auxiliary);
  font-variant-numeric: tabular-nums;
}
.page-jump input:focus {
  border-color: var(--color-primary);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--color-primary) 12%, transparent);
}
.page-error {
  flex-basis: 100%;
  margin: 0;
  color: var(--color-danger);
  font-size: var(--font-auxiliary);
}
@media (pointer: coarse) {
  .pg-btn, .page-jump input { min-width: 44px; min-height: 44px; }
  .page-jump input { font-size: 16px; }
}
</style>
