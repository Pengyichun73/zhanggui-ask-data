<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { catalogClient } from '../../../services/catalog'
import { useCatalogRead } from '../useCatalogRead'
import { candidate, listPlans, pendingRequirements, planRequirements, savePlan, type Plan, type PlanRequirement } from '../selection-plans'
import { selection } from '../selection-store'
import { factsFingerprint } from '../decision-facts'
import { confirmedRequirements } from '../requirement-selection'
import { readSelectionDetails } from '../selection-export'
import type { CatalogDetail, CatalogSpecification, SelectionRankItem, SelectionRankMethod } from '../types'
import AppSelect from '../../../components/AppSelect.vue'
import SelectionConditionBuilder from './SelectionConditionBuilder.vue'
import SelectionRanking from './SelectionRanking.vue'

export interface SelectionRankingAuditSnapshot {
  categoryId: string
  categoryName: string
  requirements: PlanRequirement[]
  results: Record<SelectionRankMethod, SelectionRankItem[]>
  offline: boolean
}

const props = defineProps<{ details: CatalogDetail[] }>()
const emit = defineEmits<{
  openEvidence: [sku: CatalogDetail, spec: CatalogSpecification]
  auditContextChange: [snapshot: SelectionRankingAuditSnapshot]
}>()

const plans = ref<Plan[]>([])
const error = ref('')
const purpose = ref('')
const reason = ref('')
const chosen = ref('')
const busy = ref(false)
const controller = new AbortController()

const categoriesRead = useCatalogRead(
  signal => catalogClient.categories(signal),
  () => (props.details.length ? 'selection-plans:categories' : null),
)

const activeCategoryId = ref('')
const customRequirements = ref<PlanRequirement[]>([])
const initializedFromConfirmed = ref(false)
const rankingState = ref<{ results: Record<SelectionRankMethod, SelectionRankItem[]>; offline: boolean }>({
  results: { equal: [], weighted: [], topsis: [] },
  offline: false,
})

watch(
  () => props.details,
  details => {
    if (!details.length) {
      activeCategoryId.value = ''
      return
    }
    const counts = new Map<string, number>()
    for (const d of details) counts.set(d.category_id, (counts.get(d.category_id) ?? 0) + 1)
    if (!activeCategoryId.value || !counts.has(activeCategoryId.value)) {
      const confirmedCat = confirmedRequirements.value?.categoryId
      if (confirmedCat && counts.has(confirmedCat)) {
        activeCategoryId.value = confirmedCat
      } else {
        activeCategoryId.value = [...counts.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] ?? ''
      }
    }
    if (!initializedFromConfirmed.value) {
      const inherited = planRequirements(details).map(item => ({
        ...item,
        weight: item.priority === 'preferred' ? 3 : 1,
      }))
      if (inherited.length) {
        customRequirements.value = inherited
        initializedFromConfirmed.value = true
      }
    }
  },
  { immediate: true },
)

const activeRequirements = computed(() =>
  customRequirements.value.filter(item => item.categoryId === activeCategoryId.value),
)

const activeCategoryName = computed(
  () => props.details.find(d => d.category_id === activeCategoryId.value)?.category_name ?? '',
)

function emitAuditSnapshot() {
  emit('auditContextChange', {
    categoryId: activeCategoryId.value,
    categoryName: activeCategoryName.value,
    requirements: activeRequirements.value,
    results: rankingState.value.results,
    offline: rankingState.value.offline,
  })
}

watch([activeCategoryId, activeRequirements], emitAuditSnapshot, { immediate: true, deep: true })

function onRankingUpdated(payload: { results: Record<SelectionRankMethod, SelectionRankItem[]>; offline: boolean }) {
  rankingState.value = payload
  emitAuditSnapshot()
}

function refresh() {
  try {
    const result = listPlans()
    plans.value = result.plans
    if (result.unreadable) error.value = `有 ${result.unreadable} 份本机方案无法读取。`
  } catch {
    error.value = '当前浏览器无法读取方案存储。'
  }
}

onMounted(() => {
  refresh()
  window.addEventListener('storage', refresh)
})
onBeforeUnmount(() => {
  controller.abort()
  window.removeEventListener('storage', refresh)
})

async function create() {
  if (busy.value || selection.persistence === 'conflict') return
  const revision = selection.revision
  const entries = selection.items.map(item => ({ ...item }))
  busy.value = true
  error.value = ''
  try {
    const details = await readSelectionDetails(entries.map(item => item.skuId), controller.signal)
    const candidates = await Promise.all(
      details.map(async (detail, index) => {
        const item = entries[index]!
        const snapshot = await candidate(detail, item)
        if (item.fingerprint !== (await factsFingerprint(snapshot.facts))) {
          throw new Error(`请先在清单核对 ${item.model} 的资料。`)
        }
        return snapshot
      }),
    )
    controller.signal.throwIfAborted()
    if (revision !== selection.revision) throw new Error('保存期间清单发生变化，请重新核对。')
    const requirements = activeRequirements.value.map(item => ({ ...item, weight: item.weight ?? 1 }))
    const id = savePlan(
      {
        parent: null,
        purpose: purpose.value.trim(),
        reason: reason.value.trim(),
        chosen: chosen.value,
        candidates,
        requirements,
        pending: pendingRequirements(requirements, details),
      },
      details,
    )
    window.location.hash = `/catalog/selection?plan=${id}`
  } catch (failure) {
    if (!controller.signal.aborted) error.value = failure instanceof Error ? failure.message : '保存失败。'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section class="selection-workbench-card">
    <div v-if="details.length" class="rq3-stage">
      <SelectionConditionBuilder
        v-model:active-category-id="activeCategoryId"
        v-model:requirements="customRequirements"
        :details="details"
        :categories="categoriesRead.data.value ?? []"
      />
      <p v-if="categoriesRead.error.value" class="catalog-reading-note selection-metadata-warning" role="status">
        品类元数据暂不可读，当前仍按清单商品自身的已登记属性提供条件编辑。<button type="button" class="catalog-text-button" @click="categoriesRead.refresh">重新读取品类元数据</button>
      </p>
      <SelectionRanking
        :requirements="activeRequirements"
        :details="details"
        @open-evidence="(sku, spec) => emit('openEvidence', sku, spec)"
        @ranking-updated="onRankingUpdated"
      />
    </div>

    <section class="saved-plans-box">
      <div class="saved-plans-head">
        <div>
          <h2>本机版本化选型方案</h2>
          <p class="catalog-reading-note">方案只保存在当前浏览器，不是订单。保存时锁定当时的规格证据 SHA-256 指纹与排序条件，后续可复核漂移并另存新版。</p>
        </div>
        <span class="plans-count-pill">已存 {{ plans.length }} 份</span>
      </div>

      <p v-if="!plans.length" class="catalog-reading-note">尚无本机方案；完成上方条件排序与证据核对后，可将当前决策保存为可追溯版本。</p>
      <ul v-else class="saved-plans-list">
        <li v-for="plan in plans" :key="plan.id">
          <a :href="`#/catalog/selection?plan=${plan.id}`">{{ plan.purpose }}</a>
          <span class="plan-date">{{ new Date(plan.date).toLocaleString() }}</span>
        </li>
      </ul>

      <details v-if="details.length" class="save-plan-drawer">
        <summary>将当前清单与排序条件保存为版本化方案</summary>
        <form :aria-busy="busy" @submit.prevent="create">
          <span role="status" class="sr-only">{{ busy ? '正在核对方案资料' : '' }}</span>
          <fieldset class="plan-fields" :disabled="busy">
            <label>
              设备用途
              <textarea v-model="purpose" maxlength="1000" required placeholder="记录本次选型的业务场景与关键指标…" />
            </label>
            <button
              v-if="confirmedRequirements?.description"
              type="button"
              class="catalog-text-button"
              @click="purpose = confirmedRequirements.description"
            >
              填入目录页已确认用途
            </button>
            <label>
              选定型号
              <AppSelect
                v-model="chosen"
                aria-label="选型方案中的型号"
                required
                :options="[
                  { value: '', label: '请选择最终选定型号', disabled: true },
                  ...details.map(item => ({ value: item.sku_id, label: `${item.brand} ${item.model_code} · ${item.name}` })),
                ]"
              />
            </label>
            <label>
              选择理由
              <textarea v-model="reason" maxlength="2000" required placeholder="说明为何在 Equal/Weighted/TOPSIS 排序与证据核对后选择该型号…" />
            </label>
            <ul v-if="activeRequirements.length" class="plan-req-preview">
              <li v-for="(row, index) in activeRequirements" :key="index">
                {{ { required: '必需', excluded: '排除', preferred: `偏好(w=${row.weight ?? 1})`, review: '待核对' }[row.priority] }} · {{ row.text }}
              </li>
            </ul>
            <button
              type="submit"
              :class="['btn-primary', 'tactile', 'btn-loading-wrap', { 'is-loading': busy }]"
              :disabled="!chosen || !purpose.trim() || !reason.trim()"
              :aria-busy="busy || undefined"
            >
              <span class="btn-loading-label">保存方案快照</span>
              <span v-if="busy" class="btn-loading-overlay" aria-hidden="true">
                <span class="btn-spinner"></span>
                <span>核对中…</span>
              </span>
            </button>
          </fieldset>
        </form>
      </details>
      <p v-if="error" class="form-error-hint" role="alert">{{ error }}</p>
    </section>
  </section>
</template>

<style scoped>
.selection-workbench-card { display: grid; gap: 16px; }
.rq3-stage { display: grid; gap: 14px; }
.saved-plans-box {
  padding: 18px 20px;
  border-radius: 14px;
  border: 1px solid var(--color-border);
  background: var(--color-surface);
  box-shadow: var(--shadow-card);
  display: grid;
  gap: 12px;
}
.saved-plans-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; gap: 10px; }
.saved-plans-head h2 { margin: 0 0 4px; font-size: 16px; color: var(--color-text); }
.plans-count-pill {
  padding: 3px 10px;
  border-radius: 999px;
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
  color: var(--color-secondary);
  font-size: 12px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.saved-plans-list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: grid;
  gap: 6px;
}
.saved-plans-list li {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-radius: 9px;
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
  font-size: 13px;
}
.saved-plans-list a { color: var(--color-primary); font-weight: 600; text-decoration: none; }
.saved-plans-list a:hover { text-decoration: underline; }
.plan-date { font-size: 12px; color: var(--color-secondary); font-variant-numeric: tabular-nums; }
.save-plan-drawer summary { font-size: 13.5px; font-weight: 600; color: var(--color-primary); cursor: pointer; }
.plan-req-preview { margin: 6px 0; padding-left: 18px; font-size: 12.5px; color: var(--color-secondary); display: grid; gap: 4px; }
.selection-metadata-warning { color: var(--color-warning); }
</style>
