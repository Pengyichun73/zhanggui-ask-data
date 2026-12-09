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
function pageSize(event: Event) {
  if (!(event.target instanceof HTMLSelectElement)) return
  window.location.hash = catalogHref({ ...props.query, offset: 0, limit: Number(event.target.value) }).slice(1)
}
</script>
<template>
  <nav class="pagination-bar" aria-label="商品目录分页"><span class="tabular">显示第 {{ returned ? query.offset + 1 : 0 }}–{{ returned ? query.offset + returned : 0 }} 条，共 {{ total }} 款型号</span><div class="page-controls"><a v-if="query.offset > 0" class="page-btn tactile" :href="href(Math.max(0, query.offset - query.limit))">上一页</a><button v-else class="page-btn tactile" type="button" disabled>上一页</button><template v-for="(number, index) in pages" :key="number"><span v-if="index && number > pages[index - 1]! + 1" aria-hidden="true">…</span><a v-if="(number - 1) * query.limit <= 1000000" :class="['page-btn', 'tactile', { 'is-current': current === number }]" :aria-current="current === number ? 'page' : undefined" :href="href((number - 1) * query.limit)">{{ number }}</a></template><a v-if="query.offset + query.limit < total && query.offset + query.limit <= 1000000" class="page-btn tactile" :href="href(query.offset + query.limit)">下一页</a><button v-else class="page-btn tactile" type="button" disabled>下一页</button></div><label class="page-size-wrap">每页 <select class="page-size-select" :value="query.limit" @change="pageSize"><option v-if="![6, 9, 12, 24].includes(query.limit)" :value="query.limit">{{ query.limit }}（沿用）</option><option v-for="size in [6, 9, 12, 24]" :key="size" :value="size">{{ size }} 条</option></select></label><form class="catalog-page-jump" @submit.prevent="jump"><label>第 <input v-model.number="target" type="number" min="1" :max="maximum" step="1" aria-label="目标页码" /> / {{ maximum }} 页</label><button class="reset-link tactile" type="submit">跳转</button></form><p v-if="error" class="catalog-read-error" role="alert">{{ error }}</p></nav>
</template>
