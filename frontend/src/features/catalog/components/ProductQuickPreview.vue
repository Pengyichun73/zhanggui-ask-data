<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { catalogClient } from '../../../services/catalog'
import { useCatalogRead } from '../useCatalogRead'
import { specLabel } from '../types'
import { selection, toggleComparison } from '../selection-store'
import ProductGallery from './ProductGallery.vue'

const props = defineProps<{ skuId: string; detailHref: string }>()
const emit = defineEmits<{ close: []; ask: [skuId: string] }>()
const dialog = ref<HTMLDialogElement>()
const detail = useCatalogRead(signal => catalogClient.detail(props.skuId, signal), () => `detail:${props.skuId}`)
const isCompared = computed(() => selection.compareIds.includes(props.skuId))
let trigger: HTMLElement | null = null

onMounted(() => {
  trigger = document.activeElement instanceof HTMLElement ? document.activeElement : null
  dialog.value?.showModal()
})
onBeforeUnmount(() => {
  dialog.value?.close()
  if (trigger?.isConnected) trigger.focus({ preventScroll: true })
})
function backdrop(event: MouseEvent) {
  if (event.target !== dialog.value) return
  const bounds = dialog.value.getBoundingClientRect()
  if (event.clientX < bounds.left || event.clientX > bounds.right || event.clientY < bounds.top || event.clientY > bounds.bottom) emit('close')
}
function handleAsk() {
  emit('close')
  emit('ask', props.skuId)
}
</script>
<template>
  <dialog ref="dialog" class="quick-preview-dialog" aria-labelledby="catalog-preview-heading" @cancel.prevent="emit('close')" @click="backdrop">
    <header class="modal-head">
      <strong id="catalog-preview-heading" class="modal-title">
        <template v-if="detail.data.value">{{ detail.data.value.name }}（{{ detail.data.value.model_code }}）</template>
        <template v-else>商品快速预览</template>
      </strong>
      <button type="button" class="modal-close-btn" autofocus aria-label="关闭商品预览" @click="emit('close')">✕</button>
    </header>

    <div class="modal-body">
      <div v-if="detail.loading.value" class="catalog-read-skeleton" role="status">正在读取商品详情…</div>
      <section v-else-if="detail.error.value" class="catalog-read-state" role="alert">
        <p>{{ detail.error.value.message }}</p>
        <button class="modal-btn-outline" type="button" @click="detail.refresh">重新读取</button>
      </section>
      <template v-else-if="detail.data.value">
        <div class="modal-badges">
          <span class="badge info">{{ detail.data.value.category_name }}</span>
          <span class="badge">{{ detail.data.value.brand }}</span>
          <span :class="['badge', detail.data.value.document_count > 0 ? 'success' : '']">{{ detail.data.value.document_count }} 份关联资料</span>
        </div>

        <div class="modal-gallery">
          <ProductGallery
            :path="detail.data.value.image_path"
            :images="detail.data.value.images"
            :name="detail.data.value.name"
            :category-id="detail.data.value.category_id"
            :category-name="detail.data.value.category_name"
          />
        </div>

        <p v-if="detail.data.value.description" class="modal-desc">{{ detail.data.value.description }}</p>

        <dl v-if="detail.data.value.specifications.length" class="modal-spec-list">
          <div v-for="item in detail.data.value.specifications" :key="item.id" class="modal-spec-row">
            <dt>{{ item.label }}</dt>
            <dd :class="{ 'is-unknown': item.quality === 'unknown' }" :title="specLabel(item)">{{ specLabel(item) }}</dd>
          </div>
        </dl>
        <p v-else class="modal-desc">暂未登记规格，请查看完整详情和资料。</p>
      </template>
    </div>

    <footer class="modal-foot">
      <a class="modal-detail-link" :href="detailHref" @click="emit('close')">查看完整详情 →</a>
      <div class="modal-foot-actions">
        <button type="button" class="modal-btn-outline" @click="handleAsk">问 AI 助手</button>
        <button type="button" class="modal-btn-primary" @click="toggleComparison(skuId)">
          {{ isCompared ? '移出对比' : '加入对比' }}
        </button>
      </div>
    </footer>
  </dialog>
</template>
<style scoped>
.quick-preview-dialog {
  width: min(560px, calc(100vw - 24px));
  max-height: min(760px, calc(100dvh - 32px));
  padding: 0;
  border: 1px solid #cbd5e1;
  border-radius: 12px;
  background: #ffffff;
  color: #0f172a;
  box-shadow: 0 12px 32px rgba(15, 23, 42, 0.14);
  overflow: hidden;
  margin: auto;
}
.quick-preview-dialog::backdrop {
  background: rgba(15, 23, 42, 0.36);
}

.modal-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 18px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.09);
  background: #f8fafc;
}
.modal-title {
  font-size: 15px;
  font-weight: 700;
  color: #0f172a;
}
.modal-close-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  border-radius: 6px;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #475569;
  font-size: 12px;
  cursor: pointer;
}
.modal-close-btn:hover {
  border-color: #bfdbfe;
  background: #eff6ff;
  color: #2563eb;
}

.modal-body {
  padding: 18px;
  display: grid;
  gap: 14px;
  max-height: calc(min(760px, 100dvh - 32px) - 116px);
  overflow-y: auto;
}
.modal-badges {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.modal-gallery {
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 8px;
  overflow: hidden;
  background: #f8fafc;
}
.modal-desc {
  margin: 0;
  font-size: 13px;
  line-height: 1.6;
  color: #475569;
}
.modal-spec-list {
  margin: 0;
  display: grid;
  gap: 5px;
}
.modal-spec-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  font-size: 12.5px;
  padding: 5px 0;
  border-bottom: 1px dashed rgba(15, 23, 42, 0.06);
}
.modal-spec-row:last-child {
  border-bottom: 0;
}
.modal-spec-row dt {
  color: #64748b;
  flex-shrink: 0;
}
.modal-spec-row dd {
  margin: 0;
  color: #0f172a;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
  text-align: right;
}
.modal-spec-row dd.is-unknown {
  color: #94a3b8;
  font-weight: 400;
}

.modal-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 12px 18px;
  border-top: 1px solid rgba(15, 23, 42, 0.09);
  background: #f8fafc;
}
.modal-detail-link {
  font-size: 12.5px;
  font-weight: 600;
  color: #2563eb;
  text-decoration: none;
}
.modal-detail-link:hover {
  color: #1d4ed8;
}
.modal-foot-actions {
  display: flex;
  gap: 8px;
}
.modal-btn-outline,
.modal-btn-primary {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 34px;
  padding: 0 12px;
  border-radius: 8px;
  font-size: 13px;
  cursor: pointer;
}
.modal-btn-outline {
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #475569;
  font-weight: 500;
}
.modal-btn-outline:hover {
  border-color: #bfdbfe;
  background: #eff6ff;
  color: #2563eb;
}
.modal-btn-primary {
  border: 1px solid #2563eb;
  background: #2563eb;
  color: #ffffff;
  font-weight: 600;
}
.modal-btn-primary:hover {
  background: #1d4ed8;
  border-color: #1d4ed8;
}
</style>
