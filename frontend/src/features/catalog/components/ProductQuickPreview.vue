<script setup lang="ts">
import { computed } from 'vue'
import { catalogClient } from '../../../services/catalog'
import { useCatalogRead } from '../useCatalogRead'
import { specLabel } from '../types'
import { selection, toggleComparison } from '../selection-store'
import ProductGallery from './ProductGallery.vue'

const props = defineProps<{ skuId: string; detailHref: string }>()
const emit = defineEmits<{ close: []; ask: [skuId: string] }>()
const detail = useCatalogRead(signal => catalogClient.detail(props.skuId, signal), () => `detail:${props.skuId}`)
const isCompared = computed(() => selection.compareIds.includes(props.skuId))
function handleAsk() {
  emit('close')
  emit('ask', props.skuId)
}
</script>
<template>
  <section class="quick-preview-dialog">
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

        <div v-if="detail.data.value.semantic_tags?.length" class="modal-semantic-tags" aria-label="受控语义标签">
          <span
            v-for="tag in detail.data.value.semantic_tags"
            :key="tag.tag_key"
            :class="['modal-sem-pill', `is-${tag.tag_group}`]"
            :title="tag.source_excerpt || tag.display_label"
          >
            {{ tag.display_label }}
          </span>
        </div>

        <dl v-if="detail.data.value.specifications.length" class="modal-spec-list">
          <div
            v-for="item in (detail.data.value.specifications.some(s => s.quality === 'known') ? detail.data.value.specifications.filter(s => s.quality === 'known') : detail.data.value.specifications.slice(0, 6))"
            :key="item.id"
            class="modal-spec-row"
          >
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
  </section>
</template>
<style scoped>
.quick-preview-dialog {
  display: grid;
  grid-template-rows: auto minmax(0, 1fr) auto;
  height: 100%;
  color: var(--color-text);
}
.modal-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 18px;
  border-bottom: 1px solid var(--color-border);
  background: var(--color-surface-subtle);
}
.modal-title {
  font-size: 15px;
  font-weight: 700;
  color: var(--color-text);
}
.modal-close-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  border-radius: 6px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-secondary);
  font-size: 12px;
  cursor: pointer;
}
.modal-close-btn:hover {
  border-color: var(--color-primary-border);
  background: var(--color-selected);
  color: var(--color-primary);
}

.modal-body {
  padding: 18px;
  display: grid;
  gap: 14px;
  align-content: start;
  overflow-y: auto;
}
.modal-badges {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.modal-gallery {
  border: 1px solid var(--color-border);
  border-radius: 8px;
  overflow: hidden;
  background: var(--color-surface-subtle);
}
.modal-semantic-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.modal-sem-pill {
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 600;
  border: 1px solid var(--color-border);
  background: var(--color-surface-subtle);
  color: var(--color-secondary);
}
.modal-sem-pill.is-feature { background: var(--color-selected); border-color: var(--color-primary-border); color: var(--color-primary-hover); }
.modal-sem-pill.is-scene { background: var(--color-success-bg); border-color: var(--color-success-border); color: var(--color-success); }
.modal-sem-pill.is-accessory { background: var(--color-warning-bg); border-color: var(--color-warning-border); color: var(--color-warning); }
.modal-desc {
  margin: 0;
  font-size: 13px;
  line-height: 1.6;
  color: var(--color-secondary);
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
  border-bottom: 1px dashed color-mix(in srgb, var(--color-shadow) 6%, transparent);
}
.modal-spec-row:last-child {
  border-bottom: 0;
}
.modal-spec-row dt {
  color: var(--color-secondary);
  flex-shrink: 0;
}
.modal-spec-row dd {
  margin: 0;
  color: var(--color-text);
  font-weight: 500;
  font-variant-numeric: tabular-nums;
  text-align: right;
}
.modal-spec-row dd.is-unknown {
  color: var(--color-secondary);
  font-weight: 400;
}

.modal-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 12px 18px;
  border-top: 1px solid var(--color-border);
  background: var(--color-surface-subtle);
}
.modal-detail-link {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--color-primary);
  text-decoration: none;
}
.modal-detail-link:hover {
  color: var(--color-primary-hover);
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
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-secondary);
  font-weight: 500;
}
.modal-btn-outline:hover {
  border-color: var(--color-primary-border);
  background: var(--color-selected);
  color: var(--color-primary);
}
.modal-btn-primary {
  border: 1px solid var(--color-primary);
  background: var(--color-primary);
  color: var(--color-on-primary);
  font-weight: 600;
}
.modal-btn-primary:hover {
  background: var(--color-primary-hover);
  border-color: var(--color-primary-hover);
}
</style>
