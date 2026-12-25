<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { catalogClient } from '../../../services/catalog'
import { useCatalogRead } from '../useCatalogRead'
import { parseCatalogQuery } from '../catalog-query'
import { PAGE_SIZE } from '../../../services/pagination'
import { scopedStorageKey } from '../../../services/storage-scope'

defineEmits<{ create: [] }>()
const preferenceKey = scopedStorageKey('zhanggui.management-list-position.v1')
function savedQuery() {
  try { return parseCatalogQuery(new URLSearchParams(sessionStorage.getItem(preferenceKey) ?? '')) }
  catch { return parseCatalogQuery(new URLSearchParams()) }
}
const previous = savedQuery()
const keyword = ref(previous.q)
const category = ref(previous.category_id ?? '')
const brand = ref(previous.brand ?? '')
const offset = ref(previous.offset)
const metadata = useCatalogRead(signal => catalogClient.metadata(null, signal), () => 'managed-product-metadata')
const query = computed(() => parseCatalogQuery(new URLSearchParams({ q: keyword.value, ...(category.value ? {category_id: category.value} : {}), ...(brand.value ? {brand: brand.value} : {}), offset: String(offset.value) })))
const read = useCatalogRead(signal => catalogClient.list(query.value, signal), () => JSON.stringify(query.value))
watch([keyword, category, brand], () => { offset.value = 0 })
watch(query, value => {
  try { sessionStorage.setItem(preferenceKey, new URLSearchParams({q: value.q, ...(value.category_id ? {category_id: value.category_id} : {}), ...(value.brand ? {brand: value.brand} : {}), offset: String(value.offset)}).toString()) } catch {}
})
</script>

<template>
  <section class="managed-product-list">
    <div class="section-heading"><h2>目录商品</h2><button class="button primary" @click="$emit('create')">新建商品</button></div>
    <p>这里维护前台目录商品。历史商品主数据仍在只读业务台账中。</p>
    <div class="managed-product-filters"><label>商品名称或型号<input v-model="keyword" type="search" maxlength="200" /></label><label>类别<select v-model="category"><option value="">全部类别</option><option v-for="item in metadata.data.value?.items" :key="item.id" :value="item.id">{{ item.name }}</option></select></label><label>品牌<select v-model="brand"><option value="">全部品牌</option><option v-for="item in metadata.data.value?.brands" :key="item" :value="item">{{ item }}</option></select></label></div>
    <p v-if="metadata.error.value" role="alert">筛选项读取失败：{{ metadata.error.value.message }} <button class="text-button" @click="metadata.refresh">重新读取</button></p>
    <p v-if="read.loading.value" role="status">正在读取商品…</p>
    <p v-else-if="read.error.value" role="alert">{{ read.error.value.message }} <button class="text-button" @click="read.refresh">重新读取</button></p>
    <template v-else-if="read.data.value">
      <p v-if="!read.data.value.items.length">{{ keyword || category || brand ? '没有匹配的商品。' : '目录中暂无商品。' }} <button v-if="keyword || category || brand" class="text-button" @click="keyword = ''; category = ''; brand = ''">清空筛选</button></p>
      <ul><li v-for="item in read.data.value.items" :key="item.sku_id"><div><strong>{{ item.name }}</strong><p>{{ item.brand }} · {{ item.model_code }} · {{ item.category_name }}</p></div><div class="inline-actions"><a class="button secondary" :href="`#/catalog/manage?sku_id=${encodeURIComponent(item.sku_id)}`">维护商品</a><a :href="`#/catalog/sku/${encodeURIComponent(item.sku_id)}`">查看前台</a></div></li></ul>
      <nav class="inline-actions" aria-label="商品管理分页"><button class="button secondary" :disabled="offset === 0" @click="offset = Math.max(0, offset - PAGE_SIZE)">上一页</button><span>第 {{ Math.floor(offset / PAGE_SIZE) + 1 }} 页 · 每页 {{ PAGE_SIZE }} 条 · 共 {{ read.data.value.total }} 条</span><button class="button secondary" :disabled="offset + PAGE_SIZE >= read.data.value.total" @click="offset += PAGE_SIZE">下一页</button></nav>
    </template>
  </section>
</template>

<style scoped>
.managed-product-list { display: grid; gap: 16px; }
.managed-product-filters { display: flex; flex-wrap: wrap; align-items: end; gap: 16px; }
label { display: grid; gap: 8px; }
ul { list-style: none; padding: 0; margin: 0; }
li { display: flex; justify-content: space-between; align-items: center; gap: 16px; padding: 16px; border-bottom: 1px solid var(--color-border); background: var(--color-surface); }
p { color: var(--color-secondary); margin: 8px 0; }
@media (max-width: 767px) { li { flex-direction: column; align-items: start; } }
</style>
