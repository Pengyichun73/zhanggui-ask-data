<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { catalogCopilotEnabled } from '../copilot-store'
import SelectionPlans from './SelectionPlans.vue'
import { useCatalogRead } from '../useCatalogRead'
import { exportSelection, readSelectionDetails } from '../selection-export'
import { acceptCurrentDetail, editSelection, loadSelection, removeSelection, selection } from '../selection-store'
import { decisionFacts, factsFingerprint, type DecisionFact } from '../decision-facts'
import { specLabel, type CatalogDetail } from '../types'

const exporting = ref(false)
const error = ref('')
const acknowledgements = ref<string[]>([])
const accepting = ref(false)
const askRemoveId = ref('')
let exportController: AbortController | undefined

onMounted(() => loadSelection())

const key = computed(() => (selection.items.length && selection.persistence !== 'conflict' ? selection.items.map(item => item.skuId).join(',') : null))
const read = useCatalogRead(async signal => {
  const list = await readSelectionDetails(selection.items.map(item => item.skuId), signal)
  const values = await Promise.all(list.map(async detail => {
    const items = await decisionFacts(detail)
    return { id: detail.sku_id, items, fingerprint: await factsFingerprint(items) }
  }))
  signal.throwIfAborted()
  return {
    details: list,
    facts: Object.fromEntries(values.map(row => [row.id, row.items])) as Record<string, DecisionFact[]>,
    fingerprints: Object.fromEntries(values.map(row => [row.id, row.fingerprint])) as Record<string, string>,
  }
}, () => key.value)

const details = computed(() => new Map((read.data.value?.details ?? []).map(item => [item.sku_id, item])))
const facts = computed(() => read.data.value?.facts ?? {})
const fingerprints = computed(() => read.data.value?.fingerprints ?? {})
watch(read.data, () => { acknowledgements.value = [] })
const emit = defineEmits<{ consult: [ids: string[]] }>()
const checked = ref<string[]>([])
watch(key, () => { checked.value = checked.value.filter(id => selection.items.some(item => item.skuId === id)) })

const checkedCategory = computed(() => details.value.get(checked.value[0] ?? '')?.category_id)
const canConsult = computed(() => checked.value.length >= 2 && checked.value.length <= 4 && !!checkedCategory.value && checked.value.every(id => details.value.get(id)?.category_id === checkedCategory.value))

function changed(id: string) {
  const item = selection.items.find(value => value.skuId === id)
  return !!item && !!details.value.get(id) && item.fingerprint !== fingerprints.value[id]
}

const readiness = computed(() => {
  const total = selection.items.length
  const capPct = Math.min(100, Math.max(total ? 4 : 0, Math.round((total / 50) * 100)))
  const synced = selection.items.filter(item => !changed(item.skuId) && !!details.value.get(item.skuId)).length
  const verifyPct = total ? Math.round((synced / total) * 100) : 100
  const totalQty = selection.items.reduce((sum, item) => sum + item.quantity, 0)
  return { total, capPct, synced, verifyPct, totalQty }
})

const reviewItems = computed(() => selection.items.flatMap(item => {
  if (!item.factIndex || !changed(item.skuId)) return []
  const prior = item.factIndex
  const current = new Map(facts.value[item.skuId]?.map(fact => [fact.key, fact]))
  return [...new Set([...Object.keys(prior), ...current.keys()])].flatMap(factKey => {
    const fact = current.get(factKey)
    if (fact?.digest === prior[factKey]) return []
    return [{ id: item.skuId, token: JSON.stringify([item.skuId, factKey, fact?.digest]), label: `${item.model} · ${fact ? fact.label + ' · ' + fact.summary : '已移除：' + factKey}` }]
  })
}))

const allDriftAcknowledged = computed(() => reviewItems.value.length > 0 && reviewItems.value.every(item => acknowledgements.value.includes(item.token)))

async function accept(detail: CatalogDetail) {
  if (accepting.value || exporting.value) return
  if (reviewItems.value.some(item => item.id === detail.sku_id && !acknowledgements.value.includes(item.token))) {
    error.value = '请先逐项核对变更的选型依据。'
    return
  }
  accepting.value = true
  error.value = ''
  try { await acceptCurrentDetail(detail) }
  catch (failure) { error.value = failure instanceof Error ? failure.message : '未更新清单。' }
  finally { accepting.value = false }
}

function toggleAllDrift() {
  if (allDriftAcknowledged.value) acknowledgements.value = []
  else acknowledgements.value = reviewItems.value.map(item => item.token)
}

async function acceptAllDrifted() {
  if (accepting.value || exporting.value || !allDriftAcknowledged.value) return
  const driftedDetails = selection.items
    .filter(item => changed(item.skuId))
    .map(item => details.value.get(item.skuId))
    .filter((d): d is CatalogDetail => !!d)
  if (!driftedDetails.length) return
  accepting.value = true
  error.value = ''
  try {
    for (const detail of driftedDetails) {
      await acceptCurrentDetail(detail)
    }
    acknowledgements.value = []
  } catch (failure) {
    error.value = failure instanceof Error ? failure.message : '未更新清单。'
  } finally {
    accepting.value = false
  }
}

async function download() {
  if (exporting.value || accepting.value) return
  if (selection.persistence === 'conflict') {
    error.value = '检测到跨标签页清单冲突，请先重新载入本机记录。'
    return
  }
  if (reviewItems.value.length > 0) {
    error.value = '存在未核对的目录变更，请先完成上方指纹核对后再导出。'
    return
  }
  exporting.value = true
  error.value = ''
  exportController = new AbortController()
  try { await exportSelection(selection.items, exportController.signal) }
  catch (failure) { if (!exportController.signal.aborted) error.value = failure instanceof Error ? failure.message : '导出失败，未生成文件。' }
  finally { exporting.value = false }
}

function quantity(id: string, event: Event) {
  const item = selection.items.find(value => value.skuId === id)
  if (!item || !(event.target instanceof HTMLInputElement)) return
  const value = Number(event.target.value)
  if (!Number.isSafeInteger(value) || value < 1 || value > 999) {
    event.target.value = String(item.quantity)
    error.value = '数量需为1至999的整数；无效修改未保存，已恢复原数量。'
    return
  }
  editSelection(id, value, item.note)
}

function stepQuantity(id: string, step: number) {
  const item = selection.items.find(value => value.skuId === id)
  if (item && item.quantity + step >= 1 && item.quantity + step <= 999) editSelection(id, item.quantity + step, item.note)
}

function note(id: string, event: Event) {
  const item = selection.items.find(value => value.skuId === id)
  if (item && event.target instanceof HTMLTextAreaElement) editSelection(id, item.quantity, event.target.value)
}

function confirmRemove(skuId: string) {
  removeSelection(skuId)
  askRemoveId.value = ''
}

onBeforeUnmount(() => exportController?.abort())
</script>

<template>
  <div class="selection-page">
    <header class="view-header">
      <div>
        <span class="sel-eyebrow">LOCAL SELECTION LIST · VERSION VERIFIED</span>
        <h1>选型清单 · {{ selection.items.length }} / 50</h1>
        <p class="view-subtitle">
          {{ selection.persistence === 'saved' ? '保存在当前浏览器' : '当前为内存或待核对记录' }} · 导出 CSV 前自动核对目录指纹与资料依据（非正式订单）
        </p>
      </div>
      <div class="inline-actions">
        <a class="sel-btn" href="#/catalog/compare">← 返回规格对比</a>
        <button
          type="button"
          class="sel-btn sel-btn-primary"
          :disabled="exporting || !selection.items.length || selection.persistence === 'conflict'"
          @click="download"
        >
          <span v-if="exporting" class="spinner" aria-hidden="true"></span>
          <span>{{ exporting ? '正在重新核对目录…' : '核对并导出 CSV' }}</span>
        </button>
      </div>
    </header>

    <!-- Capacity & Fingerprint Verification Readiness Ribbon -->
    <section class="sel-panel readiness-bar" aria-label="清单容量与核对进度">
      <div class="readiness-stat">
        <span>本机清单容量</span>
        <strong class="mono">{{ readiness.total }} / 50 项</strong>
        <div class="progress-track"><div class="progress-fill" :style="{ width: `${readiness.capPct}%` }"></div></div>
      </div>
      <div class="readiness-stat">
        <span>目录指纹核对进度</span>
        <strong class="mono">{{ readiness.synced }} / {{ readiness.total }} 已同步最新</strong>
        <div class="progress-track">
          <div
            :class="['progress-fill', readiness.verifyPct === 100 ? 'is-green' : 'is-amber']"
            :style="{ width: `${readiness.verifyPct}%` }"
          ></div>
        </div>
      </div>
      <div class="readiness-stat">
        <span>拟采总数量</span>
        <strong class="mono">{{ readiness.totalQty }} 件</strong>
        <small class="muted-small">
          {{ selection.persistence === 'conflict' ? '检测到跨标签页冲突，请重载' : '跨标签页冲突检测已启用' }}
        </small>
      </div>
    </section>

    <section v-if="selection.persistence === 'conflict' || selection.persistence === 'unavailable'" class="sel-alert warning" role="status">
      <p>{{ selection.notice }}</p>
      <button type="button" class="sel-btn sel-btn-sm" @click="loadSelection(true)">重新载入本机记录</button>
    </section>

    <p v-if="error" class="sel-alert danger" role="alert">{{ error }}</p>

    <!-- Fingerprint Drift Review Banner -->
    <section v-if="reviewItems.length" class="drift-banner" aria-label="目录指纹变更核对">
      <div class="drift-head">
        <div>
          <strong>检测到目录资料已更新，请逐项勾选核对后再导出</strong>
          <p>系统保留了加入时的目录指纹快照，逐项勾选确认后即可同步至当前目录版本。</p>
        </div>
        <div class="inline-actions">
          <button type="button" class="sel-btn sel-btn-sm" @click="toggleAllDrift">
            {{ allDriftAcknowledged ? '取消全选' : '全选核对' }}
          </button>
          <span class="sel-badge warning mono">已核对 {{ acknowledgements.length }} / {{ reviewItems.length }} 项</span>
        </div>
      </div>
      <div class="drift-checks">
        <label v-for="item in reviewItems" :key="item.token" class="drift-check-row">
          <input v-model="acknowledgements" type="checkbox" :value="item.token" />
          <span>{{ item.label }}</span>
        </label>
      </div>
      <div>
        <button
          type="button"
          class="sel-btn sel-btn-primary sel-btn-sm"
          :disabled="!allDriftAcknowledged || accepting || selection.persistence === 'conflict'"
          @click="acceptAllDrifted"
        >
          <span v-if="accepting" class="spinner" aria-hidden="true"></span>
          <span>{{ accepting ? '同步指纹中…' : '已核对，使用当前目录版本' }}</span>
        </button>
      </div>
    </section>

    <!-- Batch Select to Compare Bar -->
    <section v-if="catalogCopilotEnabled && (read.data.value?.details.length ?? 0) >= 2" class="sel-panel consult-strip">
      <div class="consult-strip-left">
        <strong>快捷发起横向对比：</strong>
        <span class="muted-small">
          已勾选 {{ checked.length }} / 4 个型号{{ canConsult ? '，可直接跳转规格对比' : '（需勾选 2 至 4 个同品类型号）' }}
        </span>
      </div>
      <button
        type="button"
        class="sel-btn sel-btn-primary sel-btn-sm"
        :disabled="!canConsult"
        @click="canConsult && emit('consult', [...checked])"
      >
        打开规格对比并咨询 →
      </button>
    </section>

    <SelectionPlans :details="read.data.value?.details ?? []" />

    <section v-if="!selection.items.length" class="sel-panel state-panel">
      <h2>清单暂无型号</h2>
      <p>从商品目录或规格对比页添加型号，再调整采购数量与项目备注。</p>
      <a class="sel-btn sel-btn-primary" href="#/catalog">前往商品目录</a>
    </section>

    <p v-else-if="read.loading.value" class="muted-small" role="status">正在读取当前目录资料，原清单数量和备注保持不变…</p>

    <section v-if="read.error.value" class="sel-alert danger" role="alert">
      <p>{{ read.error.value.message }}；未使用历史规格替代。</p>
      <button type="button" class="sel-btn sel-btn-sm" @click="read.refresh">重新读取目录</button>
    </section>

    <!-- BOM Item Cards -->
    <div v-if="selection.items.length" class="bom-list">
      <article v-for="item in selection.items" :key="item.skuId" :class="['sel-panel', 'bom-card', { 'has-drift': changed(item.skuId) }]">
        <div class="bom-info">
          <div class="bom-title-row">
            <input
              v-if="catalogCopilotEnabled && details.get(item.skuId)"
              v-model="checked"
              type="checkbox"
              class="bom-pick-cb"
              :value="item.skuId"
              :disabled="!checked.includes(item.skuId) && (checked.length >= 4 || (!!checkedCategory && checkedCategory !== details.get(item.skuId)?.category_id))"
              :aria-label="`勾选 ${item.name} 参与对比`"
            />
            <a class="bom-name" :href="`#/catalog/sku/${item.skuId}`">{{ item.name }}</a>
            <span v-if="changed(item.skuId)" class="sel-badge warning">
              目录已更新 v{{ item.version }} → v{{ details.get(item.skuId)?.catalog_version }}
            </span>
            <span v-else-if="details.get(item.skuId)" class="sel-badge success">
              版本已同步 v{{ details.get(item.skuId)!.catalog_version }}
            </span>
          </div>

          <div class="mono muted-small bom-sub">
            {{ item.model }} · 加入时目录版本 v{{ item.version }}
          </div>

          <template v-if="details.get(item.skuId)">
            <details class="excerpt-fold bom-sub">
              <summary>查看当前规格与依据（{{ details.get(item.skuId)!.specifications.length }} 项）</summary>
              <div class="spec-mini-list">
                <p v-for="spec in details.get(item.skuId)!.specifications" :key="spec.id">
                  <strong>{{ spec.label }}：</strong>{{ specLabel(spec) }}
                  <small class="muted-small"> {{ spec.source_title ?? '暂无确定来源' }}</small>
                </p>
                <p class="muted-small">{{ details.get(item.skuId)!.source_note }}</p>
              </div>
            </details>

            <div v-if="changed(item.skuId)" class="bom-sub">
              <button
                type="button"
                class="sel-btn sel-btn-sm"
                :disabled="selection.persistence === 'conflict' || accepting"
                @click="accept(details.get(item.skuId)!)"
              >
                单独接受当前版本
              </button>
            </div>
          </template>
          <small v-else class="muted-small bom-sub">当前目录待核对，不以清单名称证明型号仍可读取。</small>
        </div>

        <div class="bom-qty-col">
          <span class="bom-col-label">采购数量</span>
          <fieldset class="qty-stepper" :disabled="selection.persistence === 'conflict' || exporting">
            <legend class="sr-only">{{ item.model }}数量</legend>
            <button type="button" :disabled="item.quantity <= 1" aria-label="减少数量" @click="stepQuantity(item.skuId, -1)">−</button>
            <input type="number" :value="item.quantity" min="1" max="999" step="1" aria-label="数量，1至999" @change="quantity(item.skuId, $event)" />
            <button type="button" :disabled="item.quantity >= 999" aria-label="增加数量" @click="stepQuantity(item.skuId, 1)">+</button>
          </fieldset>
        </div>

        <div class="note-box">
          <label class="sr-only" :for="`note-${item.skuId}`">{{ item.model }}备注</label>
          <textarea
            :id="`note-${item.skuId}`"
            :value="item.note"
            maxlength="500"
            rows="2"
            placeholder="填写项目或门店选型备注…"
            :disabled="selection.persistence === 'conflict' || exporting"
            @input="note(item.skuId, $event)"
          ></textarea>
          <span class="mono note-counter">{{ item.note.length }} / 500</span>
        </div>

        <div class="bom-actions-col">
          <button
            v-if="askRemoveId === item.skuId"
            type="button"
            class="sel-btn sel-btn-sm sel-btn-danger"
            :disabled="selection.persistence === 'conflict' || exporting"
            @click="confirmRemove(item.skuId)"
          >
            确认移除
          </button>
          <button
            v-else
            type="button"
            class="sel-btn sel-btn-sm"
            :disabled="selection.persistence === 'conflict' || exporting"
            @click="askRemoveId = item.skuId"
          >
            移除
          </button>
        </div>
      </article>
    </div>
  </div>
</template>

<style scoped>
.selection-page {
  max-width: 1320px;
  width: 100%;
  margin: 0 auto;
  display: grid;
  gap: 18px;
}

.view-header {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}
.sel-eyebrow {
  display: inline-flex;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: #2563eb;
  margin-bottom: 4px;
}
.view-header h1 {
  margin: 0;
  font-size: 22px;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: #0f172a;
}
.view-subtitle {
  margin: 4px 0 0;
  font-size: 13px;
  color: #475569;
}
.inline-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.sel-panel {
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 12px;
  box-shadow: none;
}

.sel-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 34px;
  padding: 0 13px;
  border-radius: 6px;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #0f172a;
  font-size: 13px;
  font-weight: 500;
  text-decoration: none;
  white-space: nowrap;
  cursor: pointer;
  transition: background-color 140ms ease, border-color 140ms ease, transform 90ms ease;
}
.sel-btn:hover:not(:disabled) {
  background: #f8fafc;
  border-color: #94a3b8;
}
.sel-btn:active:not(:disabled) {
  transform: scale(0.98);
}
.sel-btn:disabled {
  opacity: 0.48;
  cursor: not-allowed;
}
.sel-btn-primary {
  background: #2563eb;
  border-color: #2563eb;
  color: #ffffff;
  font-weight: 600;
}
.sel-btn-primary:hover:not(:disabled) {
  background: #1d4ed8;
  border-color: #1d4ed8;
}
.sel-btn-danger {
  background: #fef2f2;
  border-color: #fecaca;
  color: #b91c1c;
  font-weight: 600;
}
.sel-btn-sm {
  height: 29px;
  padding: 0 10px;
  font-size: 12px;
}

.sel-badge {
  display: inline-flex;
  align-items: center;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 600;
  border: 1px solid rgba(15, 23, 42, 0.09);
  background: #f1f5f9;
  color: #475569;
  white-space: nowrap;
}
.sel-badge.success { background: #f0fdf4; color: #15803d; border-color: #bbf7d0; }
.sel-badge.warning { background: #fffbeb; color: #92400e; border-color: #fde68a; }

.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-variant-numeric: tabular-nums;
}
.muted-small {
  font-size: 12px;
  color: #64748b;
}

/* Readiness Bar */
.readiness-bar {
  padding: 15px 18px;
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
}
.readiness-stat {
  display: grid;
  gap: 6px;
}
.readiness-stat span {
  font-size: 12px;
  color: #64748b;
  font-weight: 500;
}
.readiness-stat strong {
  font-size: 18px;
  color: #0f172a;
}
.progress-track {
  height: 6px;
  border-radius: 999px;
  background: #f1f5f9;
  overflow: hidden;
}
.progress-fill {
  height: 100%;
  border-radius: 999px;
  background: #2563eb;
  transition: width 360ms cubic-bezier(0.16, 1, 0.3, 1);
}
.progress-fill.is-green { background: #16a34a; }
.progress-fill.is-amber { background: #d97706; }

/* Alerts & Drift Banner */
.sel-alert {
  margin: 0;
  padding: 12px 16px;
  border-radius: 8px;
  font-size: 13px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.sel-alert p { margin: 0; }
.sel-alert.warning { background: #fffbeb; border: 1px solid #fde68a; color: #92400e; }
.sel-alert.danger { background: #fef2f2; border: 1px solid #fecaca; color: #b91c1c; }

.drift-banner {
  padding: 16px 18px;
  border-radius: 12px;
  background: #fffbeb;
  border: 1px solid #fde68a;
  display: grid;
  gap: 12px;
}
.drift-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.drift-head strong { font-size: 14px; color: #92400e; }
.drift-head p { margin: 3px 0 0; font-size: 12.5px; color: #92400e; }
.drift-checks { display: grid; gap: 6px; }
.drift-check-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  border-radius: 6px;
  background: rgba(255, 255, 255, 0.82);
  border: 1px solid #fde68a;
  font-size: 12.5px;
  color: #0f172a;
  cursor: pointer;
}
.drift-check-row input { accent-color: #2563eb; }

/* Consult Strip */
.consult-strip {
  padding: 13px 18px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.consult-strip-left {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 13px;
}

.state-panel {
  padding: 32px 24px;
  text-align: center;
  display: grid;
  gap: 8px;
  justify-items: center;
}
.state-panel h2 { margin: 0; font-size: 16px; color: #0f172a; }
.state-panel p { margin: 0; font-size: 13px; color: #64748b; }

/* BOM List & Cards */
.bom-list {
  display: grid;
  gap: 12px;
}
.bom-card {
  padding: 16px 18px;
  display: grid;
  grid-template-columns: minmax(0, 1.4fr) auto minmax(220px, 1fr) auto;
  gap: 16px;
  align-items: start;
  transition: border-color 150ms ease;
}
.bom-card:hover { border-color: #bfdbfe; }
.bom-card.has-drift { border-color: #f59e0b; }

.bom-info { display: grid; gap: 6px; }
.bom-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.bom-pick-cb {
  accent-color: #2563eb;
  width: 15px;
  height: 15px;
  flex-shrink: 0;
}
.bom-name {
  font-size: 14.5px;
  font-weight: 700;
  color: #0f172a;
  text-decoration: none;
}
.bom-name:hover { color: #2563eb; }
.bom-sub { padding-left: 23px; }

.excerpt-fold { font-size: 12px; color: #64748b; }
.excerpt-fold summary { cursor: pointer; color: #2563eb; font-weight: 500; }
.spec-mini-list {
  margin-top: 6px;
  padding: 8px 10px;
  border-left: 2px solid #bfdbfe;
  background: #f8fafc;
  border-radius: 0 6px 6px 0;
  display: grid;
  gap: 4px;
}
.spec-mini-list p { margin: 0; font-size: 12px; color: #475569; }

.bom-qty-col { display: grid; gap: 4px; }
.bom-col-label { font-size: 11.5px; color: #64748b; font-weight: 600; }
.qty-stepper {
  margin: 0;
  padding: 0;
  display: inline-flex;
  align-items: center;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  overflow: hidden;
  background: #ffffff;
}
.qty-stepper button {
  width: 30px;
  height: 32px;
  border: 0;
  background: #f8fafc;
  color: #0f172a;
  font-size: 15px;
  font-weight: 600;
  cursor: pointer;
}
.qty-stepper button:hover:not(:disabled) { background: #f1f5f9; }
.qty-stepper button:disabled { opacity: 0.4; cursor: not-allowed; }
.qty-stepper input {
  width: 48px;
  height: 32px;
  border: 0;
  border-left: 1px solid rgba(15, 23, 42, 0.09);
  border-right: 1px solid rgba(15, 23, 42, 0.09);
  text-align: center;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 13px;
  font-weight: 600;
  outline: none;
  box-shadow: none;
}

.note-box {
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  background: #ffffff;
  padding: 7px 10px;
  display: grid;
  gap: 4px;
  transition: border-color 150ms ease, box-shadow 150ms ease;
}
.note-box:focus-within {
  border-color: #2563eb;
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12);
}
.note-box textarea {
  width: 100%;
  border: 0;
  outline: none;
  box-shadow: none;
  resize: none;
  background: transparent;
  font-size: 12.5px;
  color: #0f172a;
  line-height: 1.45;
}
.note-box textarea:focus,
.note-box textarea:focus-visible {
  border: 0;
  outline: none;
  box-shadow: none;
}
.note-counter {
  font-size: 11px;
  color: #64748b;
  text-align: right;
}

@keyframes spin { to { transform: rotate(360deg); } }
.spinner {
  width: 13px;
  height: 13px;
  border-radius: 50%;
  border: 2px solid currentColor;
  border-top-color: transparent;
  animation: spin 0.7s linear infinite;
  display: inline-block;
}

@media (max-width: 1020px) {
  .bom-card,
  .readiness-bar { grid-template-columns: 1fr; }
  .bom-sub { padding-left: 0; }
}
</style>
