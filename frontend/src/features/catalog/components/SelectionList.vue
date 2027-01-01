<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { catalogCopilotEnabled } from '../copilot-store'
import SelectionPlans, { type SelectionRankingAuditSnapshot } from './SelectionPlans.vue'
import EvidencePreviewModal from './EvidencePreviewModal.vue'
import type { PurchaseChoice } from '../../../services/commerce-operations'
import CheckoutAvailability from '../../../components/commerce/CheckoutAvailability.vue'
import SandboxOrderModal, { type SelectionCheckoutSnapshot } from './SandboxOrderModal.vue'
import type { SandboxOrderDetail } from '../../../services/commerce'
import { useCatalogRead } from '../useCatalogRead'
import { exportSelection, exportSelectionAuditReport, readSelectionDetails } from '../selection-export'
import { acceptCurrentDetail, checkSelectionStorage, editSelection, loadSelection, removeSelection, removeSelections, selection } from '../selection-store'
import { decisionFacts, factsFingerprint, type DecisionFact } from '../decision-facts'
import { specLabel, type CatalogDetail, type CatalogSpecification } from '../types'

const exporting = ref(false)
const exportingReport = ref(false)
const reportNotice = ref('')
const error = ref('')
const acknowledgements = ref<string[]>([])
const accepting = ref(false)
const auditContext = ref<SelectionRankingAuditSnapshot | null>(null)
const evidenceModal = ref<{ open: boolean; skuId: string; spec: CatalogSpecification | null; allSpecs: CatalogSpecification[] }>({
  open: false,
  skuId: '',
  spec: null,
  allSpecs: [],
})
const checkoutEntry = ref<InstanceType<typeof CheckoutAvailability>>()
const purchaseChoice = shallowRef<PurchaseChoice>()
const orderModalOpen = ref(false)
const allIds = computed(() => selection.items.map(item => item.skuId))
// 用户首次调整前跟随整份清单。手动全选或清空也固定本次范围。
const chosenIds = ref<string[] | null>(null)
const purchaseIds = computed<string[]>({
  get: () => chosenIds.value ?? allIds.value,
  set: ids => { chosenIds.value = [...ids] },
})
const invalidQuantities = ref(new Map<string, string>())
watch(allIds, ids => {
  if (chosenIds.value) chosenIds.value = chosenIds.value.filter(id => ids.includes(id))
  for (const id of invalidQuantities.value.keys()) if (!ids.includes(id)) invalidQuantities.value.delete(id)
}, { flush: 'sync' })

const orderDraftItems = computed(() =>
  selection.items.filter(item => purchaseIds.value.includes(item.skuId)).map(item => {
    const detail = details.value.get(item.skuId)
    return {
      skuId: item.skuId,
      name: detail?.name ?? item.name,
      modelCode: detail?.model_code ?? item.model,
      brand: detail?.brand ?? '',
      quantity: item.quantity,
      evidenceFingerprint: item.fingerprint,
    }
  }),
)

const checkoutSnapshot = computed<SelectionCheckoutSnapshot[]>(() => selection.items
  .filter(item => purchaseIds.value.includes(item.skuId))
  .map(item => ({ skuId: item.skuId, quantity: item.quantity, note: item.note, version: item.version, fingerprint: item.fingerprint })))

const purchaseQuantity = computed(() => orderDraftItems.value.reduce((sum, item) => sum + item.quantity, 0))
let exportController: AbortController | undefined

onMounted(() => loadSelection())

const key = computed(() =>
  selection.items.length && selection.persistence !== 'conflict'
    ? selection.items.map(item => item.skuId).join(',')
    : null,
)

const read = useCatalogRead(async signal => {
  const details = await readSelectionDetails(selection.items.map(item => item.skuId), signal)
  const values = await Promise.all(details.map(async detail => {
    const items = await decisionFacts(detail)
    return { id: detail.sku_id, items, fingerprint: await factsFingerprint(items) }
  }))
  signal.throwIfAborted()
  return { details, facts: Object.fromEntries(values.map(row => [row.id, row.items])),
    fingerprints: Object.fromEntries(values.map(row => [row.id, row.fingerprint])) }
}, () => key.value ? `selection:${key.value}` : null, { cache: 'no-store' })

const facts = computed<Record<string, DecisionFact[]>>(() => read.data.value?.facts ?? {})
const fingerprints = computed<Record<string, string>>(() => read.data.value?.fingerprints ?? {})
const models = computed(() => read.data.value?.details ?? [])
watch(read.data, () => { acknowledgements.value = [] }, { flush: 'sync' })

const details = computed(() => new Map(models.value.map(item => [item.sku_id, item])))
const totalQuantity = computed(() => selection.items.reduce((sum, item) => sum + item.quantity, 0))
const persistenceLabel = computed(() => {
  if (selection.persistence === 'saved') return '已保存在本机浏览器'
  if (selection.persistence === 'unavailable') return '仅保存在页面内存'
  if (selection.persistence === 'conflict') return '存在跨标签冲突'
  return '正在读取本机记录'
})
const persistenceClass = computed(() => {
  if (selection.persistence === 'saved') return 'is-ok'
  if (selection.persistence === 'conflict') return 'is-error'
  return 'is-warn'
})
const emit = defineEmits<{ consult: [ids: string[]] }>()
const checked = ref<string[]>([])

watch(key, () => {
  checked.value = checked.value.filter(id => selection.items.some(item => item.skuId === id))
})

const checkedCategory = computed(() => details.value.get(checked.value[0] ?? '')?.category_id)
const canConsult = computed(
  () =>
    checked.value.length >= 2 &&
    checked.value.length <= 4 &&
    !!checkedCategory.value &&
    checked.value.every(id => details.value.get(id)?.category_id === checkedCategory.value),
)

function changed(id: string) {
  const item = selection.items.find(value => value.skuId === id)
  return !!item && !!details.value.get(id) && item.fingerprint !== fingerprints.value[id]
}

async function accept(detail: CatalogDetail) {
  if (accepting.value || exporting.value) return
  if (reviewItems.value.some(item => item.id === detail.sku_id && !acknowledgements.value.includes(item.token))) {
    error.value = '请先逐项核对变更的选型依据。'
    return
  }
  accepting.value = true
  try {
    await acceptCurrentDetail(detail)
  } catch (failure) {
    error.value = failure instanceof Error ? failure.message : '未更新清单。'
  } finally {
    accepting.value = false
  }
}

const reviewItems = computed(() =>
  selection.items.flatMap(item => {
    if (!item.factIndex || !changed(item.skuId)) return []
    const prior = item.factIndex
    const current = new Map(facts.value[item.skuId]?.map(fact => [fact.key, fact]))
    return [...new Set([...Object.keys(prior), ...current.keys()])].flatMap(k => {
      const fact = current.get(k)
      if (fact?.digest === prior[k]) return []
      return [{
        id: item.skuId,
        token: JSON.stringify([item.skuId, k, fact?.digest]),
        label: `${item.model} · ${fact ? `${fact.label} · ${fact.summary}` : `已移除：${k}`}`,
      }]
    })
  }),
)

const checkoutNotice = computed(() => {
  if (selection.persistence === 'conflict') return '请先重新载入本机清单。'
  if (!orderDraftItems.value.length) return '请先选择要下单的商品。'
  if (purchaseIds.value.some(id => invalidQuantities.value.has(id))) return '请先修正所选商品数量。'
  if (read.loading.value || accepting.value) return '正在核对选型依据。'
  if (read.error.value || allIds.value.some(id => !details.value.has(id))) return '请先重新读取清单商品。'
  if (reviewItems.value.length || allIds.value.some(changed)) return '请先核对清单中的全部变更并更新目录版本。'
  return ''
})
function openCheckout(choice?: PurchaseChoice) {
  if (checkoutNotice.value || !checkSelectionStorage()) return
  purchaseChoice.value = choice
  orderModalOpen.value = true
}
function closeCheckout() {
  orderModalOpen.value = false
  purchaseChoice.value = undefined
}

function handleOrderCreated(payload: { order: SandboxOrderDetail; removeRequested: boolean; selectionRevision?: number; selectionSnapshot?: SelectionCheckoutSnapshot[] }) {
  if (!payload.removeRequested) return
  if (selection.persistence !== 'saved' || payload.selectionRevision !== selection.revision || !checkSelectionStorage()) {
    selection.notice = '订单已创建，但本机清单已变化或无法保存，请核对后手动整理。'
    return
  }
  const purchased = new Map(payload.order.items.map(item => [item.catalog_sku_id, item.quantity]))
  const removable = (payload.selectionSnapshot ?? []).filter(snapshot => {
    const current = selection.items.find(item => item.skuId === snapshot.skuId)
    return current && current.quantity === snapshot.quantity && current.note === snapshot.note
      && current.version === snapshot.version && current.fingerprint === snapshot.fingerprint
      && purchased.get(snapshot.skuId) === snapshot.quantity
  })
  const removed = removeSelections(removable.map(item => item.skuId))
  selection.notice = removed && removable.length
    ? `订单已创建，已从本机清单移除 ${removable.length} 个本次购买且未发生变化的商品。`
    : '订单已创建，但清单内容已变化，请核对本机清单。'
}
watch(() => selection.revision, closeCheckout, { flush: 'sync' })
watch(read.data, data => {
  if (data && checkoutNotice.value) closeCheckout()
})

async function download() {
  if (exporting.value || exportingReport.value || accepting.value) return
  exporting.value = true
  error.value = ''
  reportNotice.value = ''
  exportController = new AbortController()
  try {
    await exportSelection(selection.items, exportController.signal)
  } catch (failure) {
    if (!exportController.signal.aborted) {
      error.value = failure instanceof Error ? failure.message : '导出失败，未生成文件。'
    }
  } finally {
    exporting.value = false
  }
}

async function downloadAuditReport() {
  if (exporting.value || exportingReport.value || accepting.value) return
  exportingReport.value = true
  error.value = ''
  reportNotice.value = ''
  exportController = new AbortController()
  try {
    await exportSelectionAuditReport(selection.items, auditContext.value, exportController.signal)
    reportNotice.value = '已导出含三算法排名对照、硬约束核验与原件指纹的 Markdown 选型决策审计报告。'
  } catch (failure) {
    if (!exportController.signal.aborted) {
      error.value = failure instanceof Error ? failure.message : '审计报告导出失败，未生成文件。'
    }
  } finally {
    exportingReport.value = false
  }
}

function skuEvidenceStats(detail: CatalogDetail) {
  const specs = detail.specifications
  const verified = specs.filter(s => s.quality === 'known' && s.evidence_status === 'verified').length
  const contextual = specs.filter(s => s.quality === 'known' && s.evidence_status !== 'verified').length
  const unknown = specs.filter(s => s.quality === 'unknown').length
  const notApplicable = specs.filter(s => s.quality === 'not_applicable').length
  const applicable = verified + contextual + unknown
  const verifiedPct = applicable ? Math.round((verified / applicable) * 100) : 0
  const knownPct = applicable ? Math.round(((verified + contextual) / applicable) * 100) : 0
  return { verified, contextual, unknown, notApplicable, applicable, verifiedPct, knownPct }
}

function specTier(spec: CatalogSpecification): { label: string; cls: string } {
  if (spec.quality === 'not_applicable') return { label: '不适用', cls: 'is-na' }
  if (spec.quality === 'unknown') return { label: '待核对', cls: 'is-unknown' }
  if (spec.evidence_status === 'verified' || spec.evidence_origin === 'published_document') {
    return { label: '已核验原件', cls: 'is-verified' }
  }
  if (spec.evidence_origin === 'description_excerpt') return { label: '简介摘录', cls: 'is-contextual' }
  return { label: '目录登记', cls: 'is-contextual' }
}

function openEvidence(sku: CatalogDetail, spec: CatalogSpecification) {
  evidenceModal.value = { open: true, skuId: sku.sku_id, spec, allSpecs: sku.specifications }
}

function selectEvidenceSpec(attributeId: string) {
  const found = evidenceModal.value.allSpecs.find(s => s.id === attributeId) ?? null
  if (found) evidenceModal.value = { ...evidenceModal.value, spec: found }
}

function quantity(id: string, event: Event) {
  const item = selection.items.find(value => value.skuId === id)
  if (!item || !(event.target instanceof HTMLInputElement)) return
  const raw = event.target.value
  const value = Number(raw)
  if (!/^[0-9]+$/.test(raw) || value < 1 || value > 999) {
    invalidQuantities.value.set(id, raw)
    return
  }
  invalidQuantities.value.delete(id)
  editSelection(id, value, item.note)
}

function stepQuantity(id: string, step: number) {
  const item = selection.items.find(value => value.skuId === id)
  if (item && item.quantity + step >= 1 && item.quantity + step <= 999) {
    invalidQuantities.value.delete(id)
    editSelection(id, item.quantity + step, item.note)
  }
}

function note(id: string, event: Event) {
  const item = selection.items.find(value => value.skuId === id)
  if (item && event.target instanceof HTMLTextAreaElement) {
    editSelection(id, item.quantity, event.target.value)
  }
}

onBeforeUnmount(() => exportController?.abort())
</script>

<template>
  <div class="selection-page">
    <header class="selection-hero">
      <div class="hero-copy">
        <div class="hero-title-row">
          <h1>选型清单</h1>
          <span class="hero-count-pill">{{ selection.items.length }} / 50 款 · 共 {{ totalQuantity }} 件</span>
          <span class="persist-badge" :class="persistenceClass" role="status">
            {{ persistenceLabel }}
          </span>
        </div>
        <p class="hero-sub">清单保存在本机。核对订单时仅发送所选商品编号、数量和选型依据指纹。</p>
      </div>
      <div class="hero-actions">
        <a class="btn-outline" href="#/catalog">继续挑选型号</a>
        <button
          type="button"
          class="btn-outline"
          :disabled="exportingReport || exporting || !selection.items.length || selection.persistence === 'conflict'"
          @click="downloadAuditReport"
        >
          {{ exportingReport ? '正在生成审计报告…' : '导出决策审计报告 (.md)' }}
        </button>
        <button
          type="button"
          class="btn-primary"
          :disabled="exporting || exportingReport || !selection.items.length || selection.persistence === 'conflict'"
          @click="download"
        >
          {{ exporting ? '正在重新核对目录…' : '核对并导出 CSV' }}
        </button>
      </div>
    </header>

    <div v-if="reportNotice" class="state-banner is-ok" role="status">
      <span>{{ reportNotice }}</span>
    </div>

    <section
      v-if="selection.persistence === 'conflict' || selection.persistence === 'unavailable'"
      class="state-banner is-warn"
      role="status"
    >
      <p>{{ selection.notice }}</p>
      <button type="button" class="btn-outline" @click="invalidQuantities.clear(); loadSelection(true)">重新载入本机记录</button>
    </section>

    <div v-if="error" class="state-banner is-error" role="alert">
      <span>{{ error }}</span>
    </div>

    <SelectionPlans
      :details="models"
      @open-evidence="openEvidence"
      @audit-context-change="auditContext = $event"
    />

    <fieldset v-if="reviewItems.length" class="review-alert-card">
      <div class="review-alert-head">
        <legend>检测到 {{ reviewItems.length }} 项选型依据变更，请核对后再更新版本</legend>
        <div class="review-alert-actions">
          <span class="review-progress-pill">已核对 {{ acknowledgements.length }} / {{ reviewItems.length }}</span>
          <button
            type="button"
            class="review-select-all-btn"
            @click="acknowledgements = acknowledgements.length === reviewItems.length ? [] : reviewItems.map(i => i.token)"
          >
            {{ acknowledgements.length === reviewItems.length ? '取消全选' : '一键全选核对' }}
          </button>
        </div>
      </div>
      <div class="review-check-grid">
        <label v-for="item in reviewItems" :key="item.token" class="review-check-row" :class="{ checked: acknowledgements.includes(item.token) }">
          <input v-model="acknowledgements" type="checkbox" :value="item.token" />
          <span>{{ item.label }}</span>
        </label>
      </div>
    </fieldset>

    <details v-if="catalogCopilotEnabled && models.length >= 2" class="consult-card">
      <summary>
        <span>选择 2 至 4 个同类型号一起对比并咨询 AI</span>
        <span class="summary-pill">已选 {{ checked.length }}</span>
      </summary>
      <div class="consult-body">
        <div class="pick-pills">
          <label
            v-for="model in models"
            :key="model.sku_id"
            class="pick-pill"
            :class="{
              selected: checked.includes(model.sku_id),
              disabled: !checked.includes(model.sku_id) && (checked.length >= 4 || (!!checkedCategory && checkedCategory !== model.category_id)),
            }"
          >
            <input
              v-model="checked"
              type="checkbox"
              :value="model.sku_id"
              :disabled="!checked.includes(model.sku_id) && (checked.length >= 4 || (!!checkedCategory && checkedCategory !== model.category_id))"
            />
            <span>{{ model.brand }} · {{ model.model_code }}</span>
          </label>
        </div>
        <button class="btn-primary" type="button" :disabled="!canConsult" @click="canConsult && emit('consult', [...checked])">
          打开对比并咨询
        </button>
      </div>
    </details>

    <section class="purchase-scope" aria-label="本次下单范围">
      <div>
        <strong>本次下单 · 已选 {{ orderDraftItems.length }} / {{ selection.items.length }} 款</strong>
        <span v-if="!purchaseIds.some(id => invalidQuantities.has(id))"> · 共 {{ purchaseQuantity }} 件</span>
        <p v-if="checkoutNotice" role="status">{{ checkoutNotice }}</p>
      </div>
      <div class="hero-actions">
        <button class="btn-outline" type="button" :disabled="!allIds.length" @click="purchaseIds = allIds">全选</button>
        <button class="btn-outline" type="button" :disabled="!purchaseIds.length" @click="purchaseIds = []">清空选择</button>
        <CheckoutAvailability ref="checkoutEntry" :label="'核对订单（' + orderDraftItems.length + '）'"
          :disabled="!!checkoutNotice" @open="openCheckout" />
      </div>
    </section>

    <section v-if="!selection.items.length" class="empty-card">
      <h2>选型清单暂无型号</h2>
      <p>从商品目录、详情页或横向对比区加入型号，即可在此统一管理数量、备注与方案快照。</p>
      <a class="btn-primary" href="#/catalog">前往商品目录</a>
    </section>

    <div v-else-if="read.loading.value" class="loading-bar" role="status">
      正在核对当前目录资料，原清单数量与备注保持不变…
    </div>

    <section v-if="read.error.value" class="state-banner is-error" role="alert">
      <p>{{ read.error.value.message }}；未使用历史规格替代。</p>
      <button type="button" class="btn-outline" @click="read.refresh">重新读取目录</button>
    </section>

    <section v-if="selection.items.length" class="bom-list" aria-label="选型清单明细">
      <article
        v-for="item in selection.items"
        :key="item.skuId"
        class="bom-item-card"
        :class="{ 'has-change': changed(item.skuId) }"
      >
        <div class="bom-main">
          <div class="bom-head">
            <div class="bom-titles">
              <label class="purchase-pick">
                <input v-model="purchaseIds" type="checkbox" :value="item.skuId" :aria-label="item.model + ' 本次下单'" />
                本次下单
              </label>
              <h2>{{ item.name }}</h2>
              <a class="bom-model-link" :href="`#/catalog/sku/${encodeURIComponent(item.skuId)}`">{{ item.model }}</a>
            </div>
            <div class="bom-badges">
              <span class="ver-badge">
                加入时 v{{ item.version }}
                <template v-if="details.get(item.skuId)"> → 当前 v{{ details.get(item.skuId)!.catalog_version }}</template>
              </span>
              <span v-if="details.get(item.skuId)" class="meta-badge">
                {{ details.get(item.skuId)!.legacy_links.some(link => link.demo_mapping) ? '历史 SKU 演示映射' : '厂商资料整理' }}
              </span>
            </div>
          </div>

          <template v-if="details.get(item.skuId)">
            <div v-if="changed(item.skuId)" class="change-strip">
              <span>目录资料已变化，核对后方可导出。</span>
              <button
                type="button"
                class="btn-accept"
                :disabled="selection.persistence === 'conflict' || accepting"
                @click="accept(details.get(item.skuId)!)"
              >
                已核对，更新至当前目录版本
              </button>
            </div>

            <div class="bom-evidence-strip" aria-label="RQ2 证据完备度">
              <div class="bom-ev-head">
                <span>RQ2 规格证据覆盖</span>
                <strong>
                  原件核验 {{ skuEvidenceStats(details.get(item.skuId)!).verifiedPct }}% · 已知覆盖 {{ skuEvidenceStats(details.get(item.skuId)!).knownPct }}%
                </strong>
              </div>
              <div class="bom-ev-bar">
                <span
                  class="seg-verified"
                  :style="{
                    width: `${skuEvidenceStats(details.get(item.skuId)!).applicable ? (skuEvidenceStats(details.get(item.skuId)!).verified / skuEvidenceStats(details.get(item.skuId)!).applicable) * 100 : 0}%`,
                  }"
                ></span>
                <span
                  class="seg-contextual"
                  :style="{
                    width: `${skuEvidenceStats(details.get(item.skuId)!).applicable ? (skuEvidenceStats(details.get(item.skuId)!).contextual / skuEvidenceStats(details.get(item.skuId)!).applicable) * 100 : 0}%`,
                  }"
                ></span>
              </div>
              <div class="bom-ev-legend">
                <span><i class="dot is-verified"></i>已核验原件 {{ skuEvidenceStats(details.get(item.skuId)!).verified }}</span>
                <span><i class="dot is-contextual"></i>目录/简介 {{ skuEvidenceStats(details.get(item.skuId)!).contextual }}</span>
                <span><i class="dot is-unknown"></i>待核对 {{ skuEvidenceStats(details.get(item.skuId)!).unknown }}</span>
                <span v-if="skuEvidenceStats(details.get(item.skuId)!).notApplicable">
                  <i class="dot is-na"></i>不适用 {{ skuEvidenceStats(details.get(item.skuId)!).notApplicable }}
                </span>
              </div>
            </div>

            <details class="spec-drawer">
              <summary>展开当前规格与资料依据（{{ details.get(item.skuId)!.specifications.length }} 项 · 点击参数可直达原件预览）</summary>
              <div class="spec-mini-grid">
                <div v-for="spec in details.get(item.skuId)!.specifications" :key="spec.id" class="spec-mini-row">
                  <div class="spec-mini-top">
                    <span class="spec-k">{{ spec.label }}</span>
                    <span :class="['ev-tier-pill', specTier(spec).cls]">{{ specTier(spec).label }}</span>
                  </div>
                  <strong class="spec-v">{{ specLabel(spec) }}</strong>
                  <div class="spec-mini-foot">
                    <small class="spec-s">{{ spec.source_title ?? '暂无确定来源' }}<template v-if="spec.page_start"> · P{{ spec.page_start }}</template></small>
                    <button
                      v-if="spec.quality === 'known'"
                      type="button"
                      class="btn-spec-preview"
                      @click="openEvidence(details.get(item.skuId)!, spec)"
                    >
                      查看依据 ↗
                    </button>
                  </div>
                </div>
              </div>
              <p class="spec-note">{{ details.get(item.skuId)!.source_note }}</p>
            </details>
          </template>
          <p v-else class="pending-note">当前目录待核对，不以清单名称证明型号仍可读取。</p>
        </div>

        <div class="bom-controls">
          <fieldset class="qty-stepper" :disabled="selection.persistence === 'conflict' || exporting">
            <legend class="sr-only">{{ item.model }} 数量</legend>
            <button type="button" :disabled="item.quantity <= 1" aria-label="减少数量" @click="stepQuantity(item.skuId, -1)">−</button>
            <input
              type="text"
              inputmode="numeric"
              :value="invalidQuantities.get(item.skuId) ?? item.quantity"
              :aria-invalid="invalidQuantities.has(item.skuId)"
              :aria-label="item.model + ' 数量，1 至 999'"
              @change="quantity(item.skuId, $event)"
            />
            <button type="button" :disabled="item.quantity >= 999" aria-label="增加数量" @click="stepQuantity(item.skuId, 1)">+</button>
          </fieldset>

          <p v-if="invalidQuantities.has(item.skuId)" role="alert" class="quantity-error">
            数量需为 1 至 999 的整数。无效修改未保存，如不购买请取消勾选。
          </p>
          <label class="note-wrap">
            <span class="sr-only">{{ item.model }} 备注</span>
            <textarea
              class="bom-note-input"
              :value="item.note"
              maxlength="500"
              rows="2"
              placeholder="添加选型备注（如安装环境、接口要求）…"
              :disabled="selection.persistence === 'conflict' || exporting"
              @change="note(item.skuId, $event)"
            ></textarea>
          </label>

          <button
            type="button"
            class="btn-remove"
            :disabled="selection.persistence === 'conflict' || exporting"
            @click="removeSelection(item.skuId)"
          >
            移除
          </button>
        </div>
      </article>
    </section>

    <EvidencePreviewModal
      :open="evidenceModal.open"
      :sku-id="evidenceModal.skuId"
      :spec="evidenceModal.spec"
      :all-specs="evidenceModal.allSpecs"
      @close="evidenceModal.open = false"
      @select-spec="selectEvidenceSpec"
    />

    <SandboxOrderModal
      :open="orderModalOpen"
      :purchase-choice="purchaseChoice"
      source-type="selection_list"
      :items="orderDraftItems"
      @close="closeCheckout"
      :selection-revision="selection.revision"
      :selection-snapshot="checkoutSnapshot"
      @created="handleOrderCreated"
      @closed="checkoutEntry?.focus()"
    />
  </div>
</template>

<style scoped>
.selection-page { max-width: 1120px; width: 100%; margin: 0 auto; display: grid; grid-template-columns: minmax(0, 1fr); overflow-wrap: anywhere; gap: 16px; padding-bottom: 32px; }

.selection-hero {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-end;
  gap: 16px;
  padding: 20px 24px;
  border-radius: 16px;
  border: 1px solid var(--color-border);
  background: var(--color-surface);
}
.hero-title-row { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; }
.hero-title-row h1 { margin: 0; font-size: var(--font-heading); line-height: var(--line-heading); font-weight: 650; color: var(--color-text); }
.hero-count-pill { padding: 3px 10px; border-radius: 999px; background: var(--color-selected); border: 1px solid var(--color-primary-border); color: var(--color-primary-hover); font-size: 12px; font-weight: 600; font-variant-numeric: tabular-nums; }
.persist-badge { padding: 3px 9px; border-radius: 999px; font-size: 11.5px; font-weight: 600; }
.persist-badge.is-ok { background: var(--color-success-bg); color: var(--color-success); }
.persist-badge.is-warn { background: var(--color-warning-bg); color: var(--color-warning); }
.persist-badge.is-error { background: var(--color-danger-bg); color: var(--color-danger); }
.hero-sub { margin: 6px 0 0; font-size: 13px; color: var(--color-secondary); }
.hero-actions { display: flex; gap: 10px; flex-wrap: wrap; }
.purchase-scope { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; padding: 16px; background: var(--color-surface); border: 1px solid var(--color-border); border-radius: 14px; font-variant-numeric: tabular-nums; }
.purchase-scope p { color: var(--color-warning); font-size: 13px; margin: 4px 0 0; }
.purchase-scope button, .purchase-pick { min-height: 44px; }
.purchase-pick { display: inline-flex; gap: 8px; align-items: center; font-weight: 600; font-size: 13px; cursor: pointer; }
.purchase-pick input { accent-color: var(--color-primary); width: 18px; height: 18px; }
.quantity-error { margin: 0; color: var(--color-danger); font-size: 13px; }

.btn-primary { display: inline-flex; align-items: center; justify-content: center; padding: 9px 16px; border: 0; border-radius: 9px; background: var(--color-primary-hover); color: var(--color-on-primary); font-size: 13px; font-weight: 600; text-decoration: none; cursor: pointer; }
.btn-primary:hover:not(:disabled) { background: var(--color-primary-hover); }
.btn-primary:disabled { opacity: 0.5; cursor: not-allowed; }
.btn-outline { display: inline-flex; align-items: center; padding: 8px 14px; border: 1px solid var(--color-border-strong); border-radius: 9px; background: var(--color-surface); color: var(--color-secondary); font-size: 13px; font-weight: 600; text-decoration: none; cursor: pointer; }
.btn-outline:hover { border-color: var(--color-primary-border); color: var(--color-primary-hover); background: var(--color-surface-subtle); }

.state-banner { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; padding: 12px 16px; border-radius: 12px; font-size: 13px; }
.state-banner p { margin: 0; }
.state-banner.is-warn { background: var(--color-warning-bg); border: 1px solid var(--color-warning-border); color: var(--color-warning); }
.state-banner.is-error { background: var(--color-danger-bg); border: 1px solid var(--color-danger-border); color: var(--color-danger); }
.state-banner.is-ok { background: var(--color-success-bg); border: 1px solid var(--color-success-border); color: var(--color-success); }

.bom-evidence-strip {
  display: grid;
  gap: 6px;
  padding: 9px 12px;
  border-radius: 10px;
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
}
.bom-ev-head { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 6px; font-size: 12px; color: var(--color-secondary); font-variant-numeric: tabular-nums; }
.bom-ev-head strong { color: var(--color-text); }
.bom-ev-bar { display: flex; height: 6px; border-radius: 999px; background: var(--color-border); overflow: hidden; }
.bom-ev-bar .seg-verified { background: var(--color-success); transition: width 0.25s ease; }
.bom-ev-bar .seg-contextual { background: var(--color-primary); opacity: 0.72; transition: width 0.25s ease; }
.bom-ev-legend { display: flex; flex-wrap: wrap; gap: 10px; font-size: 11.5px; color: var(--color-secondary); font-variant-numeric: tabular-nums; }
.bom-ev-legend .dot { display: inline-block; width: 7px; height: 7px; border-radius: 50%; margin-right: 4px; vertical-align: middle; }
.bom-ev-legend .dot.is-verified { background: var(--color-success); }
.bom-ev-legend .dot.is-contextual { background: var(--color-primary); }
.bom-ev-legend .dot.is-unknown { background: var(--color-warning); }
.bom-ev-legend .dot.is-na { background: var(--color-border-strong); }

.spec-mini-top { display: flex; justify-content: space-between; align-items: center; gap: 6px; }
.spec-mini-foot { display: flex; justify-content: space-between; align-items: center; gap: 6px; margin-top: 2px; }
.ev-tier-pill { padding: 1px 6px; border-radius: 999px; font-size: 10px; font-weight: 600; flex: none; }
.ev-tier-pill.is-verified { background: var(--color-success-bg); color: var(--color-success); border: 1px solid var(--color-success-border); }
.ev-tier-pill.is-contextual { background: var(--color-selected); color: var(--color-primary-hover); border: 1px solid var(--color-primary-border); }
.ev-tier-pill.is-unknown { background: var(--color-warning-bg); color: var(--color-warning); border: 1px solid var(--color-warning-border); }
.ev-tier-pill.is-na { background: var(--color-surface); color: var(--color-muted); border: 1px solid var(--color-border); }
.btn-spec-preview {
  flex: none;
  padding: 2px 7px;
  border-radius: 6px;
  border: 1px solid var(--color-primary-border);
  background: var(--color-surface);
  color: var(--color-primary-hover);
  font-size: 11px;
  font-weight: 600;
  cursor: pointer;
}
.btn-spec-preview:hover { background: var(--color-selected); }

.review-alert-card { margin: 0; padding: 14px 18px; border: 1px solid var(--color-warning-border); border-radius: 12px; background: var(--color-warning-bg); display: grid; gap: 8px; }
.review-alert-card legend { font-size: 13px; font-weight: 700; color: var(--color-warning); padding: 0 4px; }
.review-check-row { display: flex; align-items: flex-start; gap: 8px; font-size: 13px; color: var(--color-warning); cursor: pointer; }

.consult-card { background: var(--color-surface); border: 1px solid var(--color-border); border-radius: 14px; overflow: hidden; }
.consult-card summary { display: flex; justify-content: space-between; align-items: center; padding: 14px 18px; font-size: 14px; font-weight: 600; color: var(--color-text); cursor: pointer; background: var(--color-surface-subtle); }
.summary-pill { padding: 2px 9px; border-radius: 999px; background: var(--color-selected); color: var(--color-primary-hover); font-size: 12px; }
.consult-body { padding: 16px 18px; display: flex; flex-direction: column; gap: 12px; align-items: flex-start; }
.pick-pills { display: flex; flex-wrap: wrap; gap: 8px; }
.pick-pill { display: inline-flex; align-items: center; gap: 6px; padding: 6px 12px; border: 1px solid var(--color-border-strong); border-radius: 999px; background: var(--color-surface); font-size: 12.5px; color: var(--color-secondary); cursor: pointer; }
.pick-pill.selected { border-color: var(--color-primary); background: var(--color-selected); color: var(--color-primary-hover); font-weight: 600; }
.pick-pill.disabled { opacity: 0.45; cursor: not-allowed; }

.empty-card { padding: 48px 24px; text-align: center; background: var(--color-surface); border: 1px dashed var(--color-border-strong); border-radius: 16px; display: grid; justify-items: center; gap: 10px; }
.empty-card h2 { margin: 0; font-size: 17px; color: var(--color-text); }
.empty-card p { margin: 0 0 6px; font-size: 13px; color: var(--color-secondary); }
.loading-bar { padding: 12px 16px; border-radius: 10px; background: var(--color-selected); color: var(--color-primary-hover); font-size: 13px; }

.bom-list { display: grid; gap: 12px; }
.bom-item-card { display: grid; grid-template-columns: minmax(0, 1fr) 320px; gap: 18px; padding: 18px 20px; background: var(--color-surface); border: 1px solid var(--color-border); border-radius: 14px; }
.bom-item-card.has-change { border-color: var(--color-warning); background: var(--color-warning-bg); }
.bom-main { min-width: 0; display: flex; flex-direction: column; gap: 10px; }
.bom-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; gap: 8px; }
.bom-titles { display: flex; align-items: baseline; flex-wrap: wrap; gap: 10px; }
.bom-titles h2 { margin: 0; font-size: 16px; font-weight: 700; color: var(--color-text); }
.bom-model-link { font-family: var(--font-mono); font-size: 12px; padding: 2px 7px; border-radius: 5px; background: var(--color-surface-subtle); color: var(--color-primary); text-decoration: none; }
.bom-model-link:hover { background: var(--color-selected); }
.bom-badges { display: flex; gap: 6px; flex-wrap: wrap; }
.ver-badge, .meta-badge { padding: 2px 8px; border-radius: 999px; font-size: 11.5px; background: var(--color-surface-subtle); color: var(--color-secondary); font-variant-numeric: tabular-nums; }
.meta-badge.is-order-link { background: var(--color-success-bg); border: 1px solid var(--color-success-border); color: var(--color-success); font-weight: 600; text-decoration: none; }
.change-strip { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; padding: 8px 12px; border-radius: 8px; background: var(--color-warning-bg); border: 1px solid var(--color-warning-border); font-size: 12.5px; color: var(--color-warning); }
.btn-accept { padding: 5px 10px; border: 0; border-radius: 6px; background: var(--color-warning); color: var(--color-on-primary); font-size: 12px; font-weight: 600; cursor: pointer; }
.spec-drawer summary { font-size: 12.5px; font-weight: 600; color: var(--color-primary); cursor: pointer; }
.spec-mini-grid { margin-top: 8px; display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 6px; }
.spec-mini-row { padding: 6px 10px; border-radius: 8px; background: var(--color-surface-subtle); border: 1px solid var(--color-surface-subtle); display: flex; flex-direction: column; gap: 2px; font-size: 12px; }
.spec-k { color: var(--color-secondary); }
.spec-v { color: var(--color-text); font-variant-numeric: tabular-nums; }
.spec-s { color: var(--color-secondary); font-size: 11px; }
.spec-note, .pending-note { margin: 6px 0 0; font-size: 12px; color: var(--color-secondary); }

.bom-controls { display: flex; flex-direction: column; gap: 10px; border-left: 1px solid var(--color-surface-subtle); padding-left: 18px; }
.qty-stepper { display: inline-flex; align-items: center; border: 1px solid var(--color-border-strong); border-radius: 8px; overflow: hidden; margin: 0; padding: 0; align-self: flex-start; background: var(--color-surface); }
.qty-stepper button { width: 32px; height: 32px; border: 0; background: var(--color-surface-subtle); color: var(--color-text); font-size: 16px; cursor: pointer; }
.qty-stepper button:hover:not(:disabled) { background: var(--color-border); }
.qty-stepper input { width: 54px; height: 32px; border: 0; border-inline: 1px solid var(--color-border); text-align: center; font-size: 13px; font-weight: 600; font-variant-numeric: tabular-nums; color: var(--color-text); }
.note-wrap { display: block; }
.bom-note-input { width: 100%; box-sizing: border-box; padding: 8px 10px; border: 1px solid var(--color-border-strong); border-radius: 8px; font-size: 12.5px; color: var(--color-text); resize: vertical; }
.bom-note-input:focus { outline: none; border-color: var(--color-primary); box-shadow: 0 0 0 3px color-mix(in srgb, var(--color-primary) 14%, transparent); }
.btn-remove { align-self: flex-end; border: 0; background: transparent; color: var(--color-secondary); font-size: 12.5px; font-weight: 600; cursor: pointer; padding: 4px 8px; border-radius: 6px; }
.btn-remove:hover:not(:disabled) { background: var(--color-danger-bg); color: var(--color-danger); }

.review-alert-card {
  border: 1px solid var(--color-warning-border);
  background: var(--color-warning-bg);
  border-radius: 12px;
  padding: 14px 16px;
  margin: 0;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.review-alert-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.review-alert-head legend {
  font-size: 13.5px;
  font-weight: 700;
  color: var(--color-warning);
  padding: 0;
}
.review-alert-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.review-progress-pill {
  font-size: 12px;
  font-weight: 600;
  color: var(--color-warning);
  background: var(--color-warning-bg);
  padding: 2px 9px;
  border-radius: 999px;
  font-variant-numeric: tabular-nums;
}
.review-select-all-btn {
  padding: 4px 10px;
  border-radius: 7px;
  border: 1px solid var(--color-warning);
  background: var(--color-surface);
  color: var(--color-warning);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}
.review-select-all-btn:hover {
  background: var(--color-warning-bg);
}
.review-check-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: 8px;
  max-height: 240px;
  overflow-y: auto;
  padding-right: 4px;
}
.review-check-row {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 7px 10px;
  border-radius: 8px;
  border: 1px solid var(--color-warning-border);
  background: var(--color-surface);
  font-size: 12px;
  line-height: 1.45;
  color: var(--color-secondary);
  cursor: pointer;
  transition: border-color 140ms ease, background-color 140ms ease;
}
.review-check-row.checked {
  border-color: var(--color-success-border);
  background: var(--color-success-bg);
  color: var(--color-success);
}
.review-check-row input {
  margin-top: 2px;
  flex-shrink: 0;
}

@container catalog-canvas (max-width: 860px) {
  .bom-item-card { grid-template-columns: 1fr; }
  .bom-controls { border-left: 0; border-top: 1px solid var(--color-surface-subtle); padding-left: 0; padding-top: 12px; }
}
@container catalog-canvas (max-width: 560px) {
  .selection-hero { padding: 16px; }
  .selection-hero .hero-actions, .purchase-scope .hero-actions { width: 100%; }
  .selection-hero .hero-actions > *, .purchase-scope .hero-actions > * { flex: 1 1 100%; }
  .purchase-scope { align-items: stretch; }
  .purchase-scope > div { min-width: 0; }
  .bom-item-card { padding: 16px; }
  .bom-titles { align-items: flex-start; }
  .bom-controls { gap: 12px; }
  .btn-remove { align-self: flex-start; }
}
</style>
