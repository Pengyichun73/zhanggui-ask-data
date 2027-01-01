<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { candidate, pendingRequirements, readPlan, savePlan, type Plan } from '../selection-plans'
import { changedFacts, factsFingerprint } from '../decision-facts'
import { readSelectionDetails } from '../selection-export'
import { useCatalogRead } from '../useCatalogRead'
import { preparePurchasedSupport } from '../../../platform'
import AppSelect from '../../../components/AppSelect.vue'
import SelectionRanking from './SelectionRanking.vue'
import type { PurchaseChoice } from '../../../services/commerce-operations'
import CheckoutAvailability from '../../../components/commerce/CheckoutAvailability.vue'
import SandboxOrderModal from './SandboxOrderModal.vue'

const props = defineProps<{ id: string }>()
const plan = shallowRef<Plan | null>(null)
const error = ref('')

try {
  plan.value = readPlan(props.id)
} catch (failure) {
  error.value = failure instanceof Error ? failure.message : '读取本机方案失败。'
}

const reason = ref(plan.value?.reason ?? '')
const chosen = ref(plan.value?.chosen ?? '')
const busy = ref(false)
const checked = ref<string[]>([])
const checkoutEntry = ref<InstanceType<typeof CheckoutAvailability>>()
const purchaseChoice = shallowRef<PurchaseChoice>()
const savedFingerprint = ref('')
const preparing = ref(false)
const orderModalOpen = ref(false)
const controller = new AbortController()
onBeforeUnmount(() => controller.abort())

async function inspect(signal: AbortSignal) {
  const original = plan.value!
  const details = await readSelectionDetails(original.candidates.map(item => item.skuId), signal)
  return Promise.all(details.map(async (detail, index) => {
    const old = original.candidates[index]!
    const current = await candidate(detail, old)
    return {
      current,
      detail,
      changes: changedFacts(old.facts, current.facts).map(diff => ({
        ...diff,
        token: JSON.stringify([old.skuId, diff.key, diff.after?.digest ?? null]),
      })),
    }
  }))
}

const read = useCatalogRead(inspect, () => plan.value?.id ?? null)
watch(read.data, () => { checked.value = [] }, { flush: 'sync' })

const pending = computed(() =>
  read.data.value?.some(row => row.changes.some(change => !checked.value.includes(change.token))),
)
const chosenRow = computed(() => read.data.value?.find(row => row.current.skuId === chosen.value))
const chosenChangesConfirmed = computed(
  () => !!chosenRow.value && chosenRow.value.changes.every(change => checked.value.includes(change.token)),
)
const savedChosenCandidate = computed(() =>
  plan.value?.candidates.find(item => item.skuId === plan.value?.chosen),
)
const savedDetail = computed(() => read.data.value?.find(row => row.current.skuId === plan.value?.chosen)?.detail)

async function openCheckout(choice?: PurchaseChoice) {
  const saved = savedChosenCandidate.value
  if (!saved || preparing.value || busy.value) return
  preparing.value = true
  try {
    savedFingerprint.value = await factsFingerprint(saved.facts)
    if (controller.signal.aborted) return
    purchaseChoice.value = choice
    orderModalOpen.value = true
  } catch {
    error.value = '暂时无法核对原方案的选型依据，请重试。'
  } finally {
    preparing.value = false
  }
}

function openPurchasedSupport() {
  if (!chosenChangesConfirmed.value || !chosenRow.value) return
  preparePurchasedSupport(chosenRow.value.current.skuId, chosenRow.value.current.model)
}

async function revise() {
  const original = plan.value
  if (!original || busy.value || !read.data.value || pending.value) return
  busy.value = true
  error.value = ''
  try {
    const latest = await inspect(controller.signal)
    controller.signal.throwIfAborted()
    const latestChanges = new Set(latest.flatMap(row => row.changes.map(change => change.token)))
    if (latestChanges.size !== checked.value.length || checked.value.some(token => !latestChanges.has(token))) {
      await read.refresh()
      throw new Error('核对期间资料再次变化，请确认最新差异。')
    }
    const id = savePlan({
      ...original,
      parent: original.id,
      chosen: chosen.value,
      reason: reason.value.trim(),
      candidates: latest.map(row => row.current),
      pending: pendingRequirements(original.requirements, latest.map(row => row.detail)),
    }, latest.map(row => row.detail))
    window.location.hash = `/catalog/selection?plan=${id}`
  } catch (failure) {
    if (!controller.signal.aborted) {
      error.value = failure instanceof Error ? failure.message : '无法保存新版。'
    }
  } finally {
    busy.value = false
  }
}

const priorityLabel: Record<string, string> = {
  required: '必需',
  excluded: '排除',
  preferred: '偏好',
  review: '待核对',
}
</script>

<template>
  <div class="plan-page">
    <div class="plan-topbar">
      <a class="back-link" href="#/catalog/selection">← 返回清单和已保存方案</a>
      <a v-if="plan?.parent" class="parent-link" :href="`#/catalog/selection?plan=${plan.parent}`">
        查看上一版快照 ↗
      </a>
    </div>

    <div v-if="error" class="alert-box" role="alert">{{ error }}</div>

    <template v-if="plan">
      <header class="plan-hero">
        <div>
          <span class="plan-eyebrow">保存时的选型快照</span>
          <h1>{{ plan.purpose }}</h1>
          <p class="plan-date">保存于本机 · {{ new Date(plan.date).toLocaleString() }}</p>
        </div>
        <div class="plan-hero-actions">
          <CheckoutAvailability ref="checkoutEntry" :disabled="!savedChosenCandidate || preparing || busy" @open="openCheckout" />
          <a class="btn-outline" :href="`#/catalog/sku/${encodeURIComponent(plan.chosen)}`">
            查看选定型号资料 ↗
          </a>
        </div>
      </header>

      <section class="plan-card">
        <div class="card-head">
          <div>
            <h2>保存时的选择与依据</h2>
            <p class="card-sub">以下为保存时的历史快照，不代表当前目录资料。重新核对不会覆盖旧方案，确认后将另存新版。</p>
          </div>
        </div>

        <div class="chosen-highlight">
          <div class="chosen-meta">
            <span class="chosen-tag">当时选定型号</span>
            <strong>{{ savedChosenCandidate?.model ?? plan.chosen }}</strong>
          </div>
          <p class="chosen-reason">{{ plan.reason }}</p>
        </div>

        <div v-if="plan.pending.length" class="pending-banner" role="status">
          <strong>保存时仍有 {{ plan.pending.length }} 项选型条件待核对</strong>
          <ul>
            <li v-for="(text, index) in plan.pending" :key="index">{{ text }}</li>
          </ul>
        </div>

        <div v-if="plan.requirements.length" class="req-block">
          <h3>原始选型条件</h3>
          <ul class="req-pills">
            <li v-for="(row, index) in plan.requirements" :key="index" class="req-pill" :class="`p-${row.priority}`">
              <span class="req-badge">{{ priorityLabel[row.priority] ?? row.priority }}</span>
              <span>{{ row.text }}</span>
            </li>
          </ul>
        </div>

        <div class="candidate-snapshots">
          <h3>候选型号快照（{{ plan.candidates.length }}）</h3>
          <details v-for="item in plan.candidates" :key="item.skuId" class="snapshot-accordion">
            <summary>
              <strong>{{ item.model }}</strong>
              <span>{{ item.quantity }} 件 · 目录 v{{ item.version }}</span>
            </summary>
            <div class="snapshot-body">
              <p v-if="item.note" class="snapshot-note">备注：{{ item.note }}</p>
              <ul class="fact-list">
                <li v-for="fact in item.facts" :key="fact.key">
                  <span>{{ fact.label }}</span>
                  <strong>{{ fact.summary }}</strong>
                </li>
              </ul>
            </div>
          </details>
        </div>
      </section>

      <section class="plan-card">
        <div class="card-head">
          <div>
            <h2>按当前目录资料续办</h2>
            <p class="card-sub">将候选型号与当前最新目录逐项比对，确认差异后可另存为新版方案。</p>
          </div>
          <button class="btn-outline" type="button" :disabled="busy || read.loading.value" @click="read.refresh">
            重新核对资料
          </button>
        </div>

        <p v-if="read.loading.value" class="loading-note" role="status">正在核对当前目录…</p>
        <p v-if="read.error.value" class="alert-box" role="alert">{{ read.error.value.message }}。上方仍完整保留历史快照。</p>

        <fieldset v-if="read.data.value" class="revise-fieldset" :disabled="busy">
          <SelectionRanking :requirements="plan.requirements" :details="read.data.value.map(row => row.detail)" />
          <div class="diff-models">
            <div v-for="row in read.data.value" :key="row.current.skuId" class="diff-model-box">
              <div class="diff-model-head">
                <strong>{{ row.current.model }}</strong>
                <span class="diff-status" :class="row.changes.length ? 'is-changed' : 'is-clean'">
                  {{ row.changes.length ? `${row.changes.length} 项依据有变化` : '选型依据一致' }}
                </span>
              </div>

              <div v-if="row.changes.length" class="diff-checks">
                <label v-for="diff in row.changes" :key="diff.key" class="diff-check-item">
                  <input v-model="checked" type="checkbox" :value="diff.token" />
                  <span>
                    已核对 <strong>{{ diff.after?.label ?? diff.before?.label }}</strong>：
                    <del>{{ diff.before?.summary ?? '未登记' }}</del>
                    →
                    <ins>{{ diff.after?.summary ?? '已移除' }}</ins>
                    <small v-if="diff.before && diff.after && diff.before.summary === diff.after.summary">（依据或定义有更新）</small>
                  </span>
                </label>
                <a class="diff-sku-link" :href="`#/catalog/sku/${encodeURIComponent(row.current.skuId)}`">
                  查看当前规格及出处 ↗
                </a>
              </div>
            </div>
          </div>

          <div class="revise-form-grid">
            <label class="form-field">
              <span>新版选定型号</span>
              <AppSelect
                v-model="chosen"
                aria-label="续办方案的选定型号"
                :options="read.data.value.map(row => ({ value: row.current.skuId, label: row.current.model }))"
              />
            </label>
            <label class="form-field">
              <span>选择理由</span>
              <textarea v-model="reason" maxlength="2000" rows="3" placeholder="记录本次续办的选型理由…" />
            </label>
          </div>

          <div class="revise-actions">
            <button class="btn-primary" type="button" :disabled="pending || !reason.trim()" @click="revise">
              保存为新版方案
            </button>
          </div>
        </fieldset>
      </section>

      <section class="plan-card support-card">
        <div class="card-head">
          <div>
            <h2>继续处理已购设备</h2>
            <p class="card-sub">
              点击后将新建独立服务会话并预填只读查询问题，由你确认后手动发送。系统严格按本人授权客户与订单核验，不以演示 SKU 映射认定实物型号。
            </p>
          </div>
          <button
            class="btn-outline"
            type="button"
            :disabled="!chosenChangesConfirmed || busy || read.loading.value"
            @click="openPurchasedSupport"
          >
            查询已购设备服务
          </button>
        </div>
        <p v-if="chosenRow?.changes.length && !chosenChangesConfirmed" class="hint-warn">
          选定型号的依据发生变化，请先在上方逐项勾选核对当前资料后再发起查询。
        </p>
        <p v-else-if="!read.data.value" class="hint-muted">
          读取当前型号资料后即可继续。历史方案仍保留，不会用旧资料替代当前信息。
        </p>
      </section>
    </template>

    <SandboxOrderModal
      v-if="plan && savedChosenCandidate"
      :open="orderModalOpen"
      :purchase-choice="purchaseChoice"
      source-type="selection_plan"
      :source-plan-id="plan.id"
      :items="[{
        skuId: plan.chosen,
        name: savedDetail?.name ?? savedChosenCandidate.model,
        modelCode: savedDetail?.model_code ?? plan.chosen,
        brand: savedDetail?.brand ?? '',
        quantity: savedChosenCandidate.quantity,
        evidenceFingerprint: savedFingerprint,
      }]"
      @close="orderModalOpen = false; purchaseChoice = undefined"
      @closed="checkoutEntry?.focus()"
    />
  </div>
</template>

<style scoped>
.plan-page { max-width: 1040px; width: 100%; margin: 0 auto; display: grid; grid-template-columns: minmax(0, 1fr); overflow-wrap: anywhere; gap: 16px; padding-bottom: 32px; }
.plan-topbar { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; }
.plan-hero-actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.back-link, .parent-link { font-size: 13px; font-weight: 600; color: var(--color-primary); text-decoration: none; }
.back-link:hover, .parent-link:hover { text-decoration: underline; }

.alert-box { padding: 12px 16px; border-radius: 10px; background: var(--color-danger-bg); border: 1px solid var(--color-danger-border); color: var(--color-danger); font-size: 13px; margin: 0; }

.plan-hero {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-end;
  gap: 16px;
  padding: 20px 24px;
  border-radius: 16px;
  border: 1px solid var(--color-border);
  background: linear-gradient(180deg, var(--color-surface) 0%, var(--color-surface-subtle) 100%);
}
.plan-eyebrow { display: block; font-size: var(--font-auxiliary); font-weight: 600; color: var(--color-primary); margin-bottom: 4px; }
.plan-hero h1 { margin: 0 0 4px; font-size: var(--font-heading); line-height: var(--line-heading); color: var(--color-text); }
.plan-date { margin: 0; font-size: 12.5px; color: var(--color-secondary); font-variant-numeric: tabular-nums; }

.plan-card { padding: 20px 22px; background: var(--color-surface); border: 1px solid var(--color-border); border-radius: 14px; display: grid; grid-template-columns: minmax(0, 1fr); gap: 16px; }
.card-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; gap: 12px; }
.card-head h2 { margin: 0 0 4px; font-size: 16.5px; font-weight: 700; color: var(--color-text); }
.card-sub { margin: 0; font-size: 12.5px; color: var(--color-secondary); line-height: 1.55; }

.chosen-highlight { padding: 14px 16px; border-left: 4px solid var(--color-primary-hover); border-radius: 0 10px 10px 0; background: var(--color-selected); display: grid; gap: 6px; }
.chosen-meta { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.chosen-tag { padding: 2px 8px; border-radius: 999px; background: var(--color-primary-hover); color: var(--color-on-primary); font-size: 11px; font-weight: 600; }
.chosen-meta strong { font-size: 15px; color: var(--color-text); }
.chosen-reason { margin: 0; font-size: 13.5px; color: var(--color-secondary); line-height: 1.6; }

.pending-banner { padding: 12px 14px; border-radius: 10px; background: var(--color-warning-bg); border: 1px solid var(--color-warning-border); color: var(--color-warning); font-size: 13px; }
.pending-banner ul { margin: 6px 0 0; padding-left: 18px; display: grid; gap: 4px; }

.req-block h3, .candidate-snapshots h3 { margin: 0 0 8px; font-size: 13.5px; color: var(--color-secondary); }
.req-pills { list-style: none; margin: 0; padding: 0; display: flex; flex-wrap: wrap; gap: 8px; }
.req-pill { display: inline-flex; align-items: center; gap: 6px; padding: 5px 10px; border-radius: 8px; font-size: 12.5px; background: var(--color-surface-subtle); border: 1px solid var(--color-border); color: var(--color-secondary); }
.req-badge { padding: 1px 6px; border-radius: 999px; font-size: 11px; font-weight: 600; }
.req-pill.p-required .req-badge { background: var(--color-selected); color: var(--color-primary-hover); }
.req-pill.p-preferred .req-badge { background: var(--color-success-bg); color: var(--color-success); }
.req-pill.p-review .req-badge { background: var(--color-warning-bg); color: var(--color-warning); }

.candidate-snapshots { display: grid; gap: 8px; }
.snapshot-accordion { border: 1px solid var(--color-border); border-radius: 10px; overflow: hidden; }
.snapshot-accordion summary { display: flex; justify-content: space-between; padding: 11px 14px; background: var(--color-surface-subtle); font-size: 13px; cursor: pointer; }
.snapshot-accordion summary span { color: var(--color-secondary); font-variant-numeric: tabular-nums; }
.snapshot-body { padding: 12px 14px; display: grid; gap: 8px; }
.snapshot-note { margin: 0; font-size: 12.5px; color: var(--color-secondary); }
.fact-list { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 220px), 1fr)); gap: 6px; }
.fact-list li { padding: 6px 10px; border-radius: 8px; background: var(--color-surface-subtle); font-size: 12px; display: flex; justify-content: space-between; gap: 8px; }
.fact-list span { color: var(--color-secondary); }
.fact-list strong { color: var(--color-text); }

.revise-fieldset { border: 0; margin: 0; padding: 0; display: grid; gap: 16px; }
.diff-models { display: grid; gap: 10px; }
.diff-model-box { padding: 12px 14px; border: 1px solid var(--color-border); border-radius: 10px; background: var(--color-surface-subtle); display: grid; gap: 8px; }
.diff-model-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.diff-status { padding: 2px 8px; border-radius: 999px; font-size: 11.5px; font-weight: 600; }
.diff-status.is-clean { background: var(--color-success-bg); color: var(--color-success); }
.diff-status.is-changed { background: var(--color-warning-bg); color: var(--color-warning); }
.diff-checks { display: grid; gap: 6px; }
.diff-check-item { display: flex; align-items: flex-start; gap: 8px; font-size: 12.5px; color: var(--color-secondary); cursor: pointer; }
.diff-check-item del { background: var(--color-danger-bg); color: var(--color-danger); padding: 1px 5px; border-radius: 4px; }
.diff-check-item ins { background: var(--color-success-bg); color: var(--color-success); padding: 1px 5px; border-radius: 4px; text-decoration: none; font-weight: 600; }
.diff-sku-link { font-size: 12px; font-weight: 600; color: var(--color-primary); text-decoration: none; justify-self: start; }

.revise-form-grid { display: grid; gap: 12px; }
.form-field { display: grid; gap: 6px; font-size: 13px; font-weight: 600; color: var(--color-secondary); }
.form-field textarea { width: 100%; box-sizing: border-box; padding: 10px 12px; border: 1px solid var(--color-border-strong); border-radius: 9px; font-size: 13px; color: var(--color-text); }
.revise-actions { display: flex; justify-content: flex-end; }

.btn-primary { padding: 9px 16px; border: 0; border-radius: 9px; background: var(--color-primary-hover); color: var(--color-on-primary); font-size: 13px; font-weight: 600; cursor: pointer; }
.btn-primary:hover:not(:disabled) { background: var(--color-primary-hover); }
.btn-primary:disabled { opacity: 0.5; cursor: not-allowed; }
.btn-outline { display: inline-flex; align-items: center; padding: 8px 14px; border: 1px solid var(--color-border-strong); border-radius: 9px; background: var(--color-surface); color: var(--color-secondary); font-size: 13px; font-weight: 600; text-decoration: none; cursor: pointer; }
.btn-outline:hover:not(:disabled) { border-color: var(--color-primary-border); color: var(--color-primary-hover); }
.btn-outline:disabled { opacity: 0.5; cursor: not-allowed; }

.loading-note { margin: 0; font-size: 13px; color: var(--color-primary); }
.hint-warn { margin: 0; font-size: 12.5px; color: var(--color-warning); }
.hint-muted { margin: 0; font-size: 12.5px; color: var(--color-secondary); }
@container catalog-canvas (max-width: 640px) {
  .plan-hero, .plan-card { padding: 14px; min-width: 0; }
  .plan-hero-actions, .revise-actions { width: 100%; flex-wrap: wrap; }
  .btn-outline { min-height: 44px; height: auto; white-space: normal; }
  .fact-list li { flex-wrap: wrap; font-size: var(--font-auxiliary); }
}
</style>
