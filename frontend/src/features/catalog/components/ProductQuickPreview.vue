<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { catalogClient } from '../../../services/catalog'
import { useCatalogRead } from '../useCatalogRead'
import { specLabel } from '../types'
import ProductGallery from './ProductGallery.vue'
const props = defineProps<{ skuId: string; detailHref: string }>()
const emit = defineEmits<{ close: [] }>()
const dialog = ref<HTMLDialogElement>()
const detail = useCatalogRead(signal => catalogClient.detail(props.skuId, signal), () => props.skuId)
let trigger: HTMLElement | null = null
onMounted(() => {
  trigger = document.activeElement instanceof HTMLElement ? document.activeElement : null
  dialog.value?.showModal()
})
onBeforeUnmount(() => { dialog.value?.close(); if (trigger?.isConnected) trigger.focus({ preventScroll: true }) })
function backdrop(event: MouseEvent) {
  if (event.target !== dialog.value) return
  const bounds = dialog.value.getBoundingClientRect()
  if (event.clientX < bounds.left || event.clientX > bounds.right || event.clientY < bounds.top || event.clientY > bounds.bottom) emit('close')
}
</script>
<template>
  <dialog ref="dialog" class="catalog-quick-preview" aria-labelledby="catalog-preview-heading" @cancel.prevent="emit('close')" @click="backdrop">
    <header><h2 id="catalog-preview-heading">快速规格预览</h2><button type="button" class="btn-secondary" autofocus aria-label="关闭商品预览" @click="emit('close')">关闭 ×</button></header>
    <div v-if="detail.loading.value" class="catalog-read-skeleton" role="status">正在读取商品详情…</div>
    <section v-else-if="detail.error.value" class="catalog-read-state" role="alert"><p>{{ detail.error.value.message }}</p><button class="btn-secondary" type="button" @click="detail.refresh">重新读取</button></section>
    <template v-else-if="detail.data.value">
      <ProductGallery :path="detail.data.value.image_path" :images="detail.data.value.images" :name="detail.data.value.name" :category-id="detail.data.value.category_id" :category-name="detail.data.value.category_name" />
      <h3>{{ detail.data.value.name }}</h3><p class="card-model">{{ detail.data.value.model_code }}</p>
      <p class="catalog-reading-note">{{ detail.data.value.description }}</p>
      <dl class="spec-list"><div v-for="item in detail.data.value.specifications" :key="item.id" class="spec-row"><dt>{{ item.label }}</dt><dd :title="specLabel(item)">{{ specLabel(item) }}</dd></div></dl>
      <p v-if="!detail.data.value.specifications.length" class="catalog-reading-note">暂未登记规格，请查看完整详情和资料。</p>
      <a class="btn-primary" :href="detailHref" @click="emit('close')">查看完整详情</a>
    </template>
  </dialog>
</template>
