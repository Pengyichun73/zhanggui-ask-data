<script setup lang="ts">
import { ref, watch } from 'vue'
import { catalogClient } from '../services/catalog'
import { useCatalogRead } from '../features/catalog/useCatalogRead'
import { parseCatalogQuery } from '../features/catalog/catalog-query'

const props = defineProps<{ modelValue: string; disabled?: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()
const keyword = ref('')
const search = ref('')
const query = () => parseCatalogQuery(new URLSearchParams({ q: search.value }))
const results = useCatalogRead(signal => catalogClient.list(query(), signal), () => search.value ? `product-picker:${search.value}` : null)
const selected = useCatalogRead(signal => catalogClient.detail(props.modelValue, signal), () => props.modelValue ? `product-picker-detail:${props.modelValue}` : null)
watch(() => props.modelValue, () => { search.value = '' })
</script>

<template>
  <section class="product-picker" aria-label="关联商品选择">
    <p v-if="modelValue && selected.data.value"><strong>已选商品：{{ selected.data.value.name }}</strong><br>{{ selected.data.value.brand }} · {{ selected.data.value.model_code }}<br><small>商品标识：{{ modelValue }}</small></p>
    <p v-else-if="modelValue" role="status">{{ selected.loading.value ? '正在读取所选商品…' : '所选商品详情未取得，请重新读取或重新选择。' }} <small>{{ modelValue }}</small><button type="button" :disabled="disabled" @click="selected.refresh">重新读取</button></p>
    <button v-if="modelValue" class="text-button" type="button" :disabled="disabled" @click="emit('update:modelValue', '')">移除所选商品</button>
    <label>按商品名称、品牌或完整型号查找<input v-model="keyword" type="search" maxlength="200" :disabled="disabled" @keydown.enter.prevent="search = keyword.trim()" /></label>
    <button class="button secondary" type="button" :disabled="disabled || !keyword.trim() || results.loading.value" @click="search = keyword.trim(); results.refresh()">查找商品</button>
    <p v-if="results.loading.value" role="status">正在查找…</p>
    <p v-else-if="results.error.value" role="alert">{{ results.error.value.message }}</p>
    <template v-else-if="results.data.value && search">
      <p v-if="!results.data.value.items.length">没有匹配的商品，请修改搜索条件。</p>
      <p v-else>显示前 {{ results.data.value.items.length }} 条匹配结果；可输入完整型号缩小范围。</p>
      <ul><li v-for="item in results.data.value.items" :key="item.sku_id"><button class="text-button" type="button" :disabled="disabled" @click="emit('update:modelValue', item.sku_id)">{{ item.name }} · {{ item.brand }} {{ item.model_code }}</button></li></ul>
    </template>
  </section>
</template>

<style scoped>
.product-picker { display: grid; gap: 8px; padding: 16px; border: 1px solid var(--color-border); border-radius: 8px; background: var(--color-surface); }
label { display: grid; gap: 8px; }
p { margin: 0; }
input { width: 100%; box-sizing: border-box; }
ul { margin: 0; padding-left: 20px; }
</style>
