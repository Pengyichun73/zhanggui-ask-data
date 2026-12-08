<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { CatalogQuery } from '../types'
import { catalogHref } from '../catalog-query'
const props = defineProps<{ query: CatalogQuery; total: number; returned: number }>()
const current = computed(() => Math.floor(props.query.offset / props.query.limit) + 1)
const maximum = computed(() => Math.max(1, Math.ceil(props.total / props.query.limit)))
const target = ref(current.value)
const error = ref('')
watch(current, value => { target.value = value; error.value = '' })
function href(offset: number) { return catalogHref({ ...props.query, offset }) }
function jump() {
  error.value = ''
  if (!Number.isSafeInteger(target.value) || target.value < 1 || target.value > maximum.value || (target.value - 1) * props.query.limit > 1000000) { error.value = '页码超出当前结果或可读取范围。'; return }
  window.location.hash = href((target.value - 1) * props.query.limit).slice(1)
}
function pageSize(event: Event) {
  if (!(event.target instanceof HTMLSelectElement)) return
  window.location.hash = catalogHref({ ...props.query, offset: 0, limit: Number(event.target.value) }).slice(1)
}
</script>
<template>
  <nav class="catalog-pagination" aria-label="商品目录分页"><span>当前 {{ returned ? query.offset + 1 : 0 }}–{{ returned ? query.offset + returned : 0 }} / {{ total }} 个型号</span><a v-if="query.offset > 0" :href="href(Math.max(0, query.offset - query.limit))">上一页</a><span v-else aria-disabled="true">上一页</span><form class="catalog-page-jump" @submit.prevent="jump"><label>第 <input v-model.number="target" type="number" min="1" :max="maximum" step="1" aria-label="目标页码" /> / {{ maximum }} 页</label><button class="catalog-text-button" type="submit">跳转</button></form><a v-if="query.offset + query.limit < total && query.offset + query.limit <= 1000000" :href="href(query.offset + query.limit)">下一页</a><span v-else aria-disabled="true">下一页</span><label>每页 <select :value="query.limit" @change="pageSize"><option v-if="![6, 9, 12, 24].includes(query.limit)" :value="query.limit">{{ query.limit }}（沿用）</option><option v-for="size in [6, 9, 12, 24]" :key="size" :value="size">{{ size }}</option></select></label><p v-if="error" class="catalog-read-error" role="alert">{{ error }}</p></nav>
</template>
