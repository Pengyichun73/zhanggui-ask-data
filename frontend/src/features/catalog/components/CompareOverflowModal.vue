<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import MotionModal from '../../../components/ui/MotionModal.vue'
import { catalogClient, catalogMediaUrl } from '../../../services/catalog'
import {
  closeCompareOverflow,
  confirmCompareOverflow,
  removeComparison,
  selection,
} from '../selection-store'
import type { CatalogDetail } from '../types'

const details = ref<Record<string, CatalogDetail>>({})
const loading = ref(false)
let detailController: AbortController | undefined

function handleRemoveCard(skuId: string) {
  removeComparison(skuId)
}

const currentItems = computed(() =>
  selection.compareIds.map(id => ({
    skuId: id,
    detail: details.value[id] ?? null,
  })),
)

const pendingDetail = computed(() => {
  const id = selection.compareOverflow.pendingSkuId
  return id ? details.value[id] ?? null : null
})

const canConfirm = computed(() =>
  Boolean(selection.compareOverflow.pendingSkuId && selection.compareIds.length < 4),
)

watch(
  () => selection.compareOverflow.open,
  async open => {
    detailController?.abort()
    detailController = undefined
    if (!open) return
    const ids = [...selection.compareIds]
    if (selection.compareOverflow.pendingSkuId && !ids.includes(selection.compareOverflow.pendingSkuId)) {
      ids.push(selection.compareOverflow.pendingSkuId)
    }
    const missing = ids.filter(id => !details.value[id])
    if (!missing.length) return
    loading.value = true
    const controller = detailController = new AbortController()
    try {
      const results = await Promise.allSettled(
        missing.map(id => catalogClient.detail(id, controller.signal)),
      )
      const next = { ...details.value }
      results.forEach((res, idx) => {
        if (res.status === 'fulfilled') next[missing[idx]!] = res.value
      })
      details.value = next
    } finally {
      if (detailController === controller) {
        detailController = undefined
        loading.value = false
      }
    }
  },
)
onBeforeUnmount(() => detailController?.abort())
</script>

<template>
  <Teleport to="body">
    <MotionModal
      :open="selection.compareOverflow.open"
      wide
      labelled-by="compare-overflow-title"
      @close="closeCompareOverflow"
    >
      <div class="co-modal">
        <header class="co-header">
          <div>
            <div class="co-title-row">
              <h2 id="compare-overflow-title">对比栏已满（最多 4 款商品）</h2>
              <span :class="['co-cap-badge', selection.compareIds.length >= 4 ? 'is-full' : 'is-ready']">
                当前 {{ selection.compareIds.length }} / 4
              </span>
            </div>
            <p class="co-sub">点击下方商品长方形卡牌右上角的 <strong>×</strong> 移出 1 款或多款，卡牌将随数量动态切换布局。</p>
          </div>
          <button type="button" class="co-close-btn" aria-label="关闭弹窗" @click="closeCompareOverflow">✕</button>
        </header>

        <div v-if="selection.compareOverflow.pendingSkuId" class="co-pending-bar">
          <span class="co-pending-tag">待加入新商品</span>
          <strong>{{ pendingDetail?.name ?? selection.compareOverflow.pendingSkuId }}</strong>
          <span v-if="pendingDetail?.model_code" class="co-pending-code mono">{{ pendingDetail.model_code }}</span>
        </div>

        <div v-if="loading && !Object.keys(details).length" class="co-loading">正在读取已选商品信息…</div>

        <div v-else-if="!currentItems.length" class="co-empty">
          <strong>已全部移出</strong>
          <p>当前对比栏为空，点击下方按钮即可直接加入新商品。</p>
        </div>

        <TransitionGroup
          v-else
          name="co-flow"
          tag="div"
          :class="['co-grid', `co-count-${currentItems.length}`]"
        >
          <article
            v-for="item in currentItems"
            :key="item.skuId"
            class="co-card"
          >
            <button
              type="button"
              class="co-remove-btn"
              data-no-tap-feedback
              :aria-label="`移出对比：${item.detail?.name ?? item.skuId}`"
              @pointerdown.stop
              @click.stop.prevent="handleRemoveCard(item.skuId)"
            >
              ×
            </button>
            <div class="co-thumb">
              <img
                v-if="item.detail?.image_path"
                :src="catalogMediaUrl(item.detail.image_path)"
                :alt="item.detail.name"
              />
              <span v-else class="co-thumb-fallback">{{ (item.detail?.brand ?? 'SK').slice(0, 2) }}</span>
            </div>
            <div class="co-card-info">
              <div class="co-meta-row">
                <span class="co-brand">{{ item.detail?.brand ?? '目录商品' }}</span>
                <span v-if="item.detail?.category_name" class="co-cat">{{ item.detail.category_name }}</span>
                <span v-if="item.detail?.catalog_version" class="co-ver mono">v{{ item.detail.catalog_version }}</span>
              </div>
              <strong class="co-name">{{ item.detail?.name ?? item.skuId }}</strong>
              <code class="co-code mono">{{ item.detail?.model_code ?? item.skuId }}</code>
            </div>
          </article>
        </TransitionGroup>

        <footer class="co-footer">
          <span class="co-hint">
            {{ canConfirm ? '已腾出空位，可以加入新商品。' : '请至少点击 × 移出 1 款商品后再加入。' }}
          </span>
          <div class="co-footer-btns">
            <button type="button" class="co-btn-secondary" @click="closeCompareOverflow">取消</button>
            <button
              type="button"
              class="co-btn-secondary"
              :disabled="!canConfirm"
              @click="confirmCompareOverflow(false)"
            >
              仅加入
            </button>
            <button
              type="button"
              class="co-btn-primary"
              :disabled="!canConfirm"
              @click="confirmCompareOverflow(true)"
            >
              加入并前往对比 ↗
            </button>
          </div>
        </footer>
      </div>
    </MotionModal>
  </Teleport>
</template>

<style scoped>
.co-modal {
  padding: 22px 24px;
  display: grid;
  gap: 16px;
  background: var(--color-surface);
}
.co-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
}
.co-title-row { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }
.co-title-row h2 { margin: 0; font-size: 18px; font-weight: 700; color: var(--color-text); }
.co-cap-badge { font-size: 12px; font-weight: 700; padding: 2px 10px; border-radius: 999px; }
.co-cap-badge.is-full { background: var(--color-danger-bg); color: var(--color-danger); border: 1px solid var(--color-danger-border); }
.co-cap-badge.is-ready { background: var(--color-success-bg); color: var(--color-success); border: 1px solid var(--color-success-border); }
.co-sub { margin: 5px 0 0; font-size: 13px; color: var(--color-secondary); }
.co-close-btn {
  width: 32px;
  height: 32px;
  border-radius: 8px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-secondary);
  cursor: pointer;
}
.co-pending-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 10px 14px;
  border-radius: 10px;
  border: 1px solid var(--color-primary-border);
  background: var(--color-selected);
  font-size: 13px;
}
.co-pending-tag {
  font-size: 11px;
  font-weight: 700;
  color: var(--color-on-primary);
  background: var(--color-primary);
  border-radius: 999px;
  padding: 2px 8px;
}
.co-pending-code { font-size: 12px; color: var(--color-secondary); }

/* Dynamic count-based rectangular card layouts */
.co-grid {
  display: grid;
  gap: 14px;
  position: relative;
}
.co-count-4 {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
.co-count-3 {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
.co-count-3 .co-card:nth-child(3) {
  grid-column: 1 / -1;
  width: min(100%, 540px);
  justify-self: center;
}
.co-count-2 {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
.co-count-2 .co-card {
  min-height: 118px;
}
.co-count-1 {
  grid-template-columns: minmax(0, 560px);
  justify-content: center;
}
.co-count-1 .co-card {
  min-height: 126px;
}

.co-card {
  position: relative;
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 16px 42px 16px 16px;
  border: 1px solid var(--color-border);
  border-radius: 14px;
  background: var(--color-surface);
  box-shadow: 0 3px 12px -4px color-mix(in srgb, var(--color-shadow) 8%, transparent);
  transition: transform 0.28s ease, box-shadow 0.2s ease, border-color 0.2s ease;
}
.co-card:hover {
  border-color: var(--color-primary-border);
  box-shadow: 0 8px 20px -6px color-mix(in srgb, var(--color-link) calc(0.16 * 100%), transparent);
}
.co-remove-btn {
  position: absolute;
  top: 10px;
  right: 10px;
  z-index: 5;
  width: 30px;
  height: 30px;
  border-radius: 999px;
  border: 1px solid var(--color-danger-border);
  background: var(--color-danger-bg);
  color: var(--color-danger);
  font-size: 16px;
  line-height: 1;
  font-weight: 700;
  display: grid;
  place-items: center;
  cursor: pointer;
  pointer-events: auto;
  transition: transform 0.16s cubic-bezier(0.22, 1, 0.36, 1), background-color 0.16s ease, color 0.16s ease, border-color 0.16s ease;
}
.co-remove-btn:hover { color: var(--color-danger); border-color: var(--color-danger); background: var(--color-danger-bg); }
.co-remove-btn:active { transform: scale(0.92); }
.co-thumb {
  width: 78px;
  height: 60px;
  border-radius: 10px;
  border: 1px solid var(--color-border);
  background: var(--color-surface-subtle);
  display: grid;
  place-items: center;
  overflow: hidden;
  flex-shrink: 0;
}
.co-thumb img { width: 100%; height: 100%; object-fit: contain; padding: 4px; }
.co-thumb-fallback { font-size: 13px; font-weight: 700; color: var(--color-primary); }
.co-card-info { display: grid; gap: 4px; min-width: 0; }
.co-meta-row { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; font-size: 11.5px; }
.co-brand { font-weight: 700; color: var(--color-primary); }
.co-cat { color: var(--color-secondary); }
.co-ver { padding: 1px 6px; border-radius: 4px; background: var(--color-surface-subtle); color: var(--color-secondary); border: 1px solid var(--color-border); }
.co-name { font-size: 14.5px; color: var(--color-text); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.co-code { font-size: 12px; color: var(--color-secondary); }

.co-flow-move {
  transition: transform 0.32s cubic-bezier(0.22, 1, 0.36, 1);
}
.co-flow-enter-active {
  transition: opacity 0.24s cubic-bezier(0.16, 1, 0.3, 1), transform 0.28s cubic-bezier(0.16, 1, 0.3, 1);
}
.co-flow-leave-active {
  position: absolute;
  pointer-events: none;
  z-index: 0;
  transition: opacity 0.2s cubic-bezier(0.55, 0, 1, 0.45), transform 0.22s cubic-bezier(0.55, 0, 1, 0.45);
}
.co-flow-enter-from,
.co-flow-leave-to {
  opacity: 0;
  transform: scale(0.9) translateY(-4px);
}

.co-loading, .co-empty {
  padding: 32px 16px;
  text-align: center;
  border: 1px dashed var(--color-border-strong);
  border-radius: 12px;
  color: var(--color-secondary);
}
.co-empty p { margin: 6px 0 0; font-size: 13px; }
.co-footer {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--color-border);
}
.co-hint { font-size: 12.5px; color: var(--color-secondary); }
.co-footer-btns { display: flex; flex-wrap: wrap; gap: 8px; }
.co-btn-primary, .co-btn-secondary {
  height: 36px;
  padding: 0 14px;
  border-radius: 8px;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}
.co-btn-primary {
  border: 0;
  color: var(--color-on-primary);
  background: var(--color-primary);
}
.co-btn-primary:disabled, .co-btn-secondary:disabled { opacity: 0.45; cursor: not-allowed; }
.co-btn-secondary { border: 1px solid var(--color-border-strong); background: var(--color-surface); color: var(--color-text); }
.mono { font-family: var(--font-mono); font-variant-numeric: tabular-nums; }
@media (max-width: 680px) {
  .co-count-4, .co-count-3, .co-count-2 { grid-template-columns: minmax(0, 1fr); }
  .co-footer-btns { width: 100%; }
  .co-footer-btns button { min-height: 44px; height: auto; flex: 1 1 140px; white-space: normal; }
  .co-pending-bar, .co-card { overflow-wrap: anywhere; }
  .co-count-3 .co-card:nth-child(3) { grid-column: auto; width: 100%; }
}
</style>
