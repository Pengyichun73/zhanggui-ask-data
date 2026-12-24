<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { CatalogQuery } from '../types'
import { catalogHref } from '../catalog-query'
import AppSelect from '../../../components/AppSelect.vue'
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
const pageSizes = [9, 12, 18, 24, 36]
function pageSize(value: string) { window.location.hash = catalogHref({ ...props.query, offset: 0, limit: Number(value) }).slice(1) }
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
        <AppSelect :model-value="String(query.limit)" :options="pageSizes.map(size => ({ value: String(size), label: `${size} 条` })).concat(!pageSizes.includes(query.limit) ? [{ value: String(query.limit), label: `${query.limit}（沿用）` }] : [])" aria-label="每页商品数量" size="sm" @update:model-value="pageSize" />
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
  color: #64748b;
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
.page-btns {
  display: flex;
  align-items: center;
  gap: 6px;
}
.pg-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 30px;
  height: 30px;
  padding: 0 10px;
  border-radius: 6px;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #475569;
  font-size: 12px;
  font-weight: 500;
  text-decoration: none;
  cursor: pointer;
  transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease;
}
.pg-btn:hover:not(:disabled) {
  border-color: #bfdbfe;
  background: #eff6ff;
  color: #2563eb;
}
.pg-btn.is-current {
  background: #2563eb;
  border-color: #2563eb;
  color: #ffffff;
  font-weight: 600;
}
.pg-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.pg-ellipsis {
  color: #94a3b8;
  padding: 0 2px;
}
.page-size-wrap {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
}
.page-size-wrap :deep(.app-select) {
  min-width: 84px;
}
.page-jump {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
}
.page-jump input {
  width: 56px;
  height: 30px;
  padding: 0 8px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  background: #ffffff;
  color: #0f172a;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  outline: none;
}
.page-jump input:focus {
  border-color: #2563eb;
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12);
}
.page-error {
  flex-basis: 100%;
  margin: 0;
  color: #b91c1c;
  font-size: 12px;
}
</style>
