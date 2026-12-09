<script setup lang="ts">
import type { CatalogBlock } from '../../features/catalog/copilot-contract'
import { applyStorefrontAction, canApplyAction, storefrontUi } from '../../features/catalog/ui-actions'
import '../../features/catalog/copilot.css'
import ProductVisual from '../../features/catalog/components/ProductVisual.vue'
defineProps<{ block: CatalogBlock; originRunId?: string | null; displayFrozen?: boolean }>()
</script>
<template>
  <section v-if="block.type === 'product_cards'" class="copilot-product-cards" aria-label="本次目录型号">
    <article v-for="item in block.items" :key="item.skuId" class="copilot-product-card">
      <div class="cover"><ProductVisual v-if="item.coverStatus !== 'loading'" :path="item.coverUrl ?? null" :name="item.name" :category-id="item.categoryId" :category-name="item.name" /><span v-else role="status">加载图片…</span></div>
      <div><h3>{{ item.name }}</h3><p>{{ item.brand }} · {{ item.modelCode }}</p>
      <ul><li v-for="(spec, index) in item.specificationSummary" :key="index">{{ spec }}</li></ul>
      <small>目录版本 {{ item.catalogVersion }} · {{ item.documentCount }} 条资料关联记录，适用性需单独核对</small></div>
    </article>
  </section>
  <section v-else class="copilot-ui-action">
    <p>{{ block.fallbackText }}</p>
    <button type="button" class="button secondary" :disabled="displayFrozen || !canApplyAction(block, originRunId)" @click="applyStorefrontAction(block, originRunId)">
      {{ storefrontUi.actions[block.actionId] === 'pending' ? '正在核对…' : storefrontUi.actions[block.actionId] === 'applied' ? '已更新视图' : storefrontUi.actions[block.actionId] === 'rejected' ? '建议未执行' : '确认查看' }}
    </button>
    <small v-if="!canApplyAction(block, originRunId) && !storefrontUi.actions[block.actionId]">仅本页新完成且上下文未变的建议可确认；历史记录不会自动执行。</small>
  </section>
</template>
<style scoped>
.copilot-product-card { display: grid; grid-template-columns: 64px minmax(0,1fr); gap: 10px; }
.cover { width: 64px; height: 64px; overflow: hidden; background: var(--bg-subtle); }
.cover :deep(.card-visual) { height: 100%; width: 100%; min-height: 0; }
.cover :deep(.blueprint-caption), .cover :deep(.image-retry) { display: none; }
@media (prefers-reduced-motion: no-preference) { .cover :deep(img) { transition: opacity 140ms ease-out; } }
</style>
