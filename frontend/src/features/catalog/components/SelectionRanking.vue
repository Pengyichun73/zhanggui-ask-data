<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import CountUpNumber from '../../../components/ui/CountUpNumber.vue'
import AnimatedGraphic from '../../../components/ui/AnimatedGraphic.vue'
import { PlatformApiError } from '../../../services/api'
import { rankCatalogSelection } from '../../../services/catalog'
import { useSlidingIndicator } from '../../../services/sliding-indicator'
import { rankSelection, selectionConditions, type PlanRequirement } from '../selection-plans'
import {
  specLabel,
  type CatalogDetail,
  type CatalogSpecification,
  type SelectionRankCheck,
  type SelectionRankItem,
  type SelectionRankMethod,
} from '../types'

const props = defineProps<{ requirements: PlanRequirement[]; details: CatalogDetail[] }>()
const emit = defineEmits<{
  openEvidence: [sku: CatalogDetail, spec: CatalogSpecification]
  rankingUpdated: [payload: { results: Record<SelectionRankMethod, SelectionRankItem[]>; offline: boolean }]
}>()

const methods = { equal: '等权', weighted: '加权', topsis: 'TOPSIS' } as const
const methodOrder: SelectionRankMethod[] = ['equal', 'weighted', 'topsis']
const method = ref<SelectionRankMethod>('weighted')
const viewMode = ref<'compare' | 'single'>('compare')
const expandedCompareSku = ref<string | null>(null)

const methodGroup = ref<HTMLElement>()
const methodIndicator = useSlidingIndicator(methodGroup, 'button[aria-pressed="true"]', [method, viewMode])

const retry = ref(0)
const busy = ref(false)
const error = ref('')
const availableOffline = ref(false)
const local = ref(false)
const remoteByMethod = ref<Record<SelectionRankMethod, SelectionRankItem[]>>({
  equal: [],
  weighted: [],
  topsis: [],
})

const conditions = computed(() => selectionConditions(props.requirements))
const candidates = computed(() =>
  props.details.filter(detail => conditions.value.every(item => item.categoryId === detail.category_id)),
)

const baseRequest = computed(() => ({
  sku_ids: candidates.value.map(detail => detail.sku_id),
  requirements: conditions.value.map(({ priority, text, weight, condition }) => ({
    priority: priority as SelectionRankCheck['priority'],
    text,
    weight: weight ?? 1,
    condition,
  })),
}))

function computeLocal(m: SelectionRankMethod): SelectionRankItem[] {
  return rankSelection(conditions.value, candidates.value, m).map(row => ({
    sku_id: row.detail.sku_id,
    brand: row.detail.brand,
    model_code: row.detail.model_code,
    eligible: row.eligible,
    score: row.score,
    evidence_coverage: row.coverage,
    reason: row.eligible ? '' : '硬条件未通过或待核对',
    checks: row.checks.map(({ item, verdict, spec }) => ({
      text: item.text,
      priority: item.priority as SelectionRankCheck['priority'],
      weight: item.weight ?? 1,
      attribute_id: item.condition!.attribute_id,
      verdict: (({ 满足: 'match', 不满足: 'mismatch', 待核对: 'unknown' } as const)[verdict] ?? 'unknown') as SelectionRankCheck['verdict'],
      evidence: {
        label: spec?.label ?? null,
        source_title: spec?.source_title ?? null,
        page_start: spec?.page_start ?? null,
        value: spec?.value ?? null,
      },
    })),
  }))
}

const effectiveByMethod = computed<Record<SelectionRankMethod, SelectionRankItem[]>>(() => {
  if (local.value) {
    return {
      equal: computeLocal('equal'),
      weighted: computeLocal('weighted'),
      topsis: computeLocal('topsis'),
    }
  }
  return remoteByMethod.value
})

watch(
  [baseRequest, retry],
  ([request], _, cleanup) => {
    remoteByMethod.value = { equal: [], weighted: [], topsis: [] }
    busy.value = availableOffline.value = local.value = false
    error.value = ''
    if (!request.sku_ids.length || !request.requirements.length) {
      emit('rankingUpdated', { results: { equal: [], weighted: [], topsis: [] }, offline: false })
      return
    }
    if (request.sku_ids.length > 50 || request.requirements.length > 24) {
      error.value = '单次最多核对 50 款商品、24 条条件，请缩小范围。'
      return
    }
    busy.value = true
    const controller = new AbortController()
    const timer = window.setTimeout(async () => {
      try {
        const [equalRes, weightedRes, topsisRes] = await Promise.all(
          methodOrder.map(m => rankCatalogSelection({ ...request, method: m }, controller.signal)),
        )
        if (!controller.signal.aborted) {
          remoteByMethod.value = {
            equal: equalRes.items,
            weighted: weightedRes.items,
            topsis: topsisRes.items,
          }
          emit('rankingUpdated', { results: remoteByMethod.value, offline: false })
        }
      } catch (failure) {
        if (controller.signal.aborted) return
        availableOffline.value =
          failure instanceof TypeError ||
          (failure instanceof PlatformApiError &&
            failure.code !== 'CATALOG_RESPONSE_INVALID' &&
            ([404, 405, 408].includes(failure.status) || failure.status >= 500))
        error.value = failure instanceof PlatformApiError ? failure.message : '无法取得服务端排序。'
      } finally {
        if (!controller.signal.aborted) busy.value = false
      }
    }, 240)
    cleanup(() => {
      clearTimeout(timer)
      controller.abort()
    })
  },
  { immediate: true, deep: true },
)

watch(local, isLocal => {
  if (isLocal) {
    emit('rankingUpdated', { results: effectiveByMethod.value, offline: true })
  }
})

function enrichRow(row: SelectionRankItem) {
  const detail = candidates.value.find(item => item.sku_id === row.sku_id)
  const checks = row.checks.map(check => {
    const excluded = check.priority === 'excluded'
    const unknown = check.verdict === 'unknown'
    const passed = excluded ? check.verdict === 'mismatch' : check.verdict === 'match'
    const evidence = check.evidence
    const spec = unknown
      ? undefined
      : detail?.specifications.find(
          item =>
            item.id === check.attribute_id &&
            item.evidence_origin === 'published_document' &&
            item.evidence_status === 'verified' &&
            item.quality === 'known' &&
            item.value === evidence.value &&
            item.source_title === evidence.source_title &&
            item.page_start === evidence.page_start,
        )
    return {
      ...check,
      spec,
      unknown,
      passed,
      label: unknown ? '待核对' : excluded ? (passed ? '未命中排除项' : '命中排除项') : passed ? '满足' : '不满足',
    }
  })
  return { ...row, detail, checks, pending: checks.some(check => check.unknown) }
}

const rows = computed(() => (effectiveByMethod.value[method.value] ?? []).map(enrichRow))

const compareRows = computed(() => {
  const eqList = effectiveByMethod.value.equal ?? []
  const wtList = effectiveByMethod.value.weighted ?? []
  const tpList = effectiveByMethod.value.topsis ?? []
  const primary = wtList.length ? wtList : eqList.length ? eqList : tpList
  const indexMap = (list: SelectionRankItem[]) => new Map(list.map((item, idx) => [item.sku_id, { rank: idx + 1, item }]))
  const eqMap = indexMap(eqList)
  const wtMap = indexMap(wtList)
  const tpMap = indexMap(tpList)
  return primary.map(base => {
    const enriched = enrichRow(base)
    const eq = eqMap.get(base.sku_id)
    const wt = wtMap.get(base.sku_id)
    const tp = tpMap.get(base.sku_id)
    return {
      ...enriched,
      equalRank: eq?.rank ?? null,
      equalScore: eq?.item.score ?? 0,
      weightedRank: wt?.rank ?? null,
      weightedScore: wt?.item.score ?? 0,
      topsisRank: tp?.rank ?? null,
      topsisScore: tp?.item.score ?? 0,
      wtDelta: eq && wt ? eq.rank - wt.rank : 0,
      tpDelta: eq && tp ? eq.rank - tp.rank : 0,
    }
  })
})

const eligibleCount = computed(() => compareRows.value.filter(r => r.eligible).length)

const topCandidate = computed(() => compareRows.value.find(r => r.eligible) ?? null)

const hardViolations = computed(() =>
  compareRows.value
    .reduce(
      (sum, row) =>
        sum +
        row.checks.filter(
          c => !c.unknown && ((c.priority === 'required' && !c.passed) || (c.priority === 'excluded' && !c.passed)),
        ).length,
      0,
    ),
)

const unknownChecksCount = computed(() =>
  compareRows.value.reduce((sum, row) => sum + row.checks.filter(c => c.unknown).length, 0),
)

function meterTier(value: number): 'low' | 'mid' | 'high' {
  return value < 0.4 ? 'low' : value < 0.8 ? 'mid' : 'high'
}

function deltaLabel(delta: number): string {
  if (delta > 0) return `↑${delta}`
  if (delta < 0) return `↓${Math.abs(delta)}`
  return '—'
}
</script>

<template>
  <section v-if="conditions.length" class="selection-ranking-card" aria-label="RQ3 多属性受控选型排序">
    <header class="ranking-head">
      <div class="flex items-center gap-3">
        <AnimatedGraphic name="rank-bars" :size="48" class="shrink-0" />
        <div>
          <span class="ranking-eyebrow">RQ3 MULTI-ATTRIBUTE RANKING · EQUAL / WEIGHTED / TOPSIS</span>
          <h3>受控多属性排序结果</h3>
        </div>
      </div>

      <div class="ranking-head-controls">
        <div class="view-mode-seg" role="group" aria-label="切换排序视图">
          <button
            type="button"
            :class="{ active: viewMode === 'compare' }"
            :aria-pressed="viewMode === 'compare'"
            @click="viewMode = 'compare'"
          >
            三算法并排对照
          </button>
          <button
            type="button"
            :class="{ active: viewMode === 'single' }"
            :aria-pressed="viewMode === 'single'"
            @click="viewMode = 'single'"
          >
            单算法详情
          </button>
        </div>

        <div v-if="viewMode === 'single'" ref="methodGroup" class="has-sliding-indicator method-seg" role="group" aria-label="偏好算法">
          <span
            class="sliding-indicator rank-method-indicator"
            :class="{ 'is-animated': methodIndicator.animated.value }"
            :style="methodIndicator.style.value"
            aria-hidden="true"
          ></span>
          <button
            v-for="(label, key) in methods"
            :key="key"
            type="button"
            :aria-pressed="method === key"
            @click="method = key"
          >
            {{ label }}
          </button>
        </div>
      </div>
    </header>

    <div class="audit-kpi-strip" role="status">
      <template v-if="!candidates.length">
        <span class="audit-pill is-warn">当前所选品类下暂无候选商品</span>
      </template>
      <template v-else-if="busy">
        <span class="audit-pill is-info inline-flex items-center gap-2">
          <AnimatedGraphic name="rank-bars" :size="24" />
          <span>正在并行计算 Equal / Weighted / TOPSIS（{{ candidates.length }} 款候选）…</span>
        </span>
      </template>
      <template v-else-if="error && !local">
        <span class="audit-pill is-danger">{{ error }}</span>
        <button v-if="availableOffline" type="button" class="btn-small" @click="local = true">使用本机保守估算</button>
        <button type="button" class="btn-small" @click="retry++">重试服务端排序</button>
      </template>
      <template v-else>
        <span class="audit-pill" :class="hardViolations ? 'is-danger' : 'is-ok'">硬约束未通过 <CountUpNumber :value="hardViolations" /> 次</span>
        <span class="audit-pill is-info">入选 <CountUpNumber :value="eligibleCount" /> / {{ compareRows.length }} 款</span>
        <span class="audit-pill is-neutral">未知属性保守不计分（待核对 <CountUpNumber :value="unknownChecksCount" /> 项）</span>
        <span v-if="local" class="audit-pill is-warn">本机离线保守估算 · 与服务端同口径</span>
      </template>
    </div>

    <div
      v-if="topCandidate && !busy"
      class="relative mb-3.5 overflow-hidden rounded-2xl border border-border-strong bg-surface p-4 shadow-sm"
      aria-label="当前 Top-1 推荐商品"
    >
      <div class="relative z-10 flex flex-wrap items-center justify-between gap-3">
        <div class="min-w-0">
          <div class="flex flex-wrap items-center gap-2">
            <span class="inline-flex items-center rounded-full bg-success-bg px-2.5 py-0.5 text-[11px] font-semibold text-success">
              Top-1 推荐优选
            </span>
            <strong class="font-sans text-base font-semibold text-text">
              {{ topCandidate.brand }} {{ topCandidate.model_code }}
            </strong>
            <span v-if="topCandidate.detail" class="truncate text-xs text-secondary">{{ topCandidate.detail.name }}</span>
          </div>
          <p class="mt-1 text-xs text-secondary">
            加权得分 <strong class="font-mono text-text">{{ (topCandidate.weightedScore * 100).toFixed(1) }}%</strong> ·
            TOPSIS <strong class="font-mono text-text">{{ (topCandidate.topsisScore * 100).toFixed(1) }}%</strong> ·
            证据覆盖率 <strong class="font-mono text-text">{{ (topCandidate.evidence_coverage * 100).toFixed(0) }}%</strong>
          </p>
        </div>
        <a
          :href="`#/catalog/sku/${encodeURIComponent(topCandidate.sku_id)}`"
          class="inline-flex items-center gap-1 rounded-xl border border-border-strong bg-primary px-3.5 py-1.5 text-xs font-semibold text-on-primary transition-colors hover:bg-primary-hover"
        >
          查看商品与证据 →
        </a>
      </div>
    </div>

    <div v-if="viewMode === 'compare' && compareRows.length" class="compare-matrix-wrap" :aria-busy="busy" role="region" aria-label="三种排序算法对比表，可横向滚动" tabindex="0">
      <table class="compare-matrix">
        <thead>
          <tr>
            <th>候选型号与硬约束状态</th>
            <th>等权 (Equal)</th>
            <th>加权 (Weighted)</th>
            <th>TOPSIS (理想解)</th>
            <th>证据覆盖率</th>
            <th>核验明细</th>
          </tr>
        </thead>
        <tbody>
          <template v-for="row in compareRows" :key="row.sku_id">
            <tr :class="{ 'is-ineligible': !row.eligible }">
              <td class="col-sku">
                <div class="sku-cell-head">
                  <strong>{{ row.brand }} {{ row.model_code }}</strong>
                  <span :class="['status-pill', row.pending ? 'is-warn' : row.eligible ? 'is-ok' : 'is-danger']">
                    {{ row.eligible ? '入选' : '未入选' }}{{ row.pending ? ' · 存在待核对项' : '' }}
                  </span>
                </div>
                <small v-if="row.detail" class="sku-subname">{{ row.detail.name }}</small>
                <small v-if="!row.eligible && row.reason" class="sku-reason">{{ row.reason }}</small>
              </td>
              <td class="col-algo">
                <div class="algo-cell">
                  <span class="rank-badge">#{{ row.equalRank ?? '-' }}</span>
                  <strong>{{ (row.equalScore * 100).toFixed(1) }}%</strong>
                </div>
                <span class="mini-track"><span :class="['mini-fill', `tier-${meterTier(row.equalScore)}`]" :style="{ width: `${Math.min(100, Math.max(0, row.equalScore * 100))}%` }"></span></span>
              </td>
              <td class="col-algo">
                <div class="algo-cell">
                  <span class="rank-badge is-primary">#{{ row.weightedRank ?? '-' }}</span>
                  <strong>{{ (row.weightedScore * 100).toFixed(1) }}%</strong>
                  <span :class="['delta-tag', row.wtDelta > 0 ? 'is-up' : row.wtDelta < 0 ? 'is-down' : 'is-flat']">
                    {{ deltaLabel(row.wtDelta) }}
                  </span>
                </div>
                <span class="mini-track"><span :class="['mini-fill', `tier-${meterTier(row.weightedScore)}`]" :style="{ width: `${Math.min(100, Math.max(0, row.weightedScore * 100))}%` }"></span></span>
              </td>
              <td class="col-algo">
                <div class="algo-cell">
                  <span class="rank-badge is-topsis">#{{ row.topsisRank ?? '-' }}</span>
                  <strong>{{ (row.topsisScore * 100).toFixed(1) }}%</strong>
                  <span :class="['delta-tag', row.tpDelta > 0 ? 'is-up' : row.tpDelta < 0 ? 'is-down' : 'is-flat']">
                    {{ deltaLabel(row.tpDelta) }}
                  </span>
                </div>
                <span class="mini-track"><span :class="['mini-fill', `tier-${meterTier(row.topsisScore)}`]" :style="{ width: `${Math.min(100, Math.max(0, row.topsisScore * 100))}%` }"></span></span>
              </td>
              <td class="col-cov">
                <span class="rank-meter">
                  <span class="rank-meter-track" role="progressbar" :aria-valuenow="Math.round(row.evidence_coverage * 100)" aria-valuemin="0" aria-valuemax="100">
                    <span :class="['rank-meter-fill', `tier-${meterTier(row.evidence_coverage)}`]" :style="{ transform: `scaleX(${Math.min(1, Math.max(0, row.evidence_coverage))})` }"></span>
                  </span>
                  <span class="rank-meter-val">{{ (row.evidence_coverage * 100).toFixed(1) }}%</span>
                </span>
              </td>
              <td class="col-action">
                <button
                  type="button"
                  class="btn-expand-checks"
                  @click="expandedCompareSku = expandedCompareSku === row.sku_id ? null : row.sku_id"
                >
                  {{ expandedCompareSku === row.sku_id ? '收起依据' : `核验明细 (${row.checks.length})` }}
                </button>
              </td>
            </tr>
            <tr v-if="expandedCompareSku === row.sku_id" class="checks-expand-row">
              <td colspan="6">
                <div class="checks-detail-grid">
                  <article v-for="(check, index) in row.checks" :key="index" class="check-detail-card">
                    <div class="check-card-top">
                      <span :class="['status-pill', check.unknown ? 'is-warn' : check.passed ? 'is-ok' : 'is-danger']">{{ check.label }}</span>
                      <span class="check-priority">{{ check.priority === 'required' ? '必需' : check.priority === 'excluded' ? '排除' : '偏好' }}</span>
                      <strong>{{ check.text }}</strong>
                      <button
                        v-if="row.detail && check.spec"
                        type="button"
                        class="btn-ev-link"
                        @click="emit('openEvidence', row.detail, check.spec)"
                      >
                        原件框选核验 ↗
                      </button>
                    </div>
                    <p v-if="!check.unknown" class="check-meta">
                      {{ check.spec ? specLabel(check.spec) : check.evidence.value ?? '未返回取值' }} · {{ check.evidence.source_title || '未返回来源' }}
                      <span v-if="check.evidence.page_start"> · 第 {{ check.evidence.page_start }} 页</span>
                    </p>
                    <p v-else class="check-meta">当前未检索到已发布原件中的核验参数，按保守策略记为待核对且不计分。</p>
                    <blockquote v-if="check.spec?.source_excerpt">{{ check.spec.source_excerpt }}</blockquote>
                  </article>
                </div>
              </td>
            </tr>
          </template>
        </tbody>
      </table>
    </div>
    <p v-if="viewMode === 'compare' && compareRows.length" class="matrix-scroll-hint">窄屏可横向滚动查看完整算法对照，候选型号与核验明细仍保持同一行。</p>

    <div v-else-if="viewMode === 'single'" class="selection-ranking" :aria-busy="busy">
      <details v-for="(row, idx) in rows" :key="row.sku_id">
        <summary>
          <span class="rank-badge">#{{ idx + 1 }}</span>
          <strong>{{ row.brand }} {{ row.model_code }}</strong>
          <span :class="['status-pill', row.pending ? 'is-warn' : row.eligible ? 'is-ok' : 'is-danger']">
            {{ row.eligible ? '入选' : '未入选' }}{{ row.pending ? ' · 存在待核对项' : '' }}
          </span>
          <span v-for="(value, label) in { 偏好得分: row.score, 证据覆盖: row.evidence_coverage }" :key="label" class="rank-meter">
            <span>{{ label }}</span>
            <span
              class="rank-meter-track"
              role="progressbar"
              :aria-label="`${label} ${(value * 100).toFixed(1)}%`"
              :aria-valuenow="Math.round(Math.min(1, Math.max(0, value)) * 100)"
              aria-valuemin="0"
              aria-valuemax="100"
            >
              <span :class="['rank-meter-fill', `tier-${meterTier(value)}`]" :style="{ transform: `scaleX(${Math.min(1, Math.max(0, value))})` }"></span>
            </span>
            <span class="rank-meter-val">{{ (value * 100).toFixed(1) }}%</span>
          </span>
        </summary>
        <p v-if="!row.eligible">{{ row.reason }}</p>
        <article v-for="(check, index) in row.checks" :key="index">
          <div class="check-card-top">
            <span :class="['status-pill', check.unknown ? 'is-warn' : check.passed ? 'is-ok' : 'is-danger']">{{ check.label }}</span>
            <span>{{ check.priority === 'required' ? '必需' : check.priority === 'excluded' ? '排除' : '偏好' }} · {{ check.text }}</span>
            <button
              v-if="row.detail && check.spec"
              type="button"
              class="btn-ev-link"
              @click="emit('openEvidence', row.detail, check.spec)"
            >
              原件框选核验 ↗
            </button>
          </div>
          <p v-if="!check.unknown">
            {{ check.spec ? specLabel(check.spec) : check.evidence.value ?? '未返回取值' }} · {{ check.evidence.source_title || '未返回来源' }}
            <span v-if="check.evidence.page_start"> · 第 {{ check.evidence.page_start }} 页</span>
          </p>
          <blockquote v-if="check.spec?.source_excerpt">{{ check.spec.source_excerpt }}</blockquote>
        </article>
      </details>
    </div>
  </section>
</template>

<style scoped>
.selection-ranking-card {
  padding: 18px 20px;
  border-radius: 14px;
  border: 1px solid var(--color-border);
  background: var(--color-surface);
  display: grid;
  gap: 14px;
}
.ranking-head {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-end;
  gap: 12px;
}
.ranking-eyebrow {
  display: block;
  font-size: 10.5px;
  font-weight: 700;
  letter-spacing: 0.08em;
  color: var(--color-primary);
  margin-bottom: 3px;
}
.ranking-head h3 { margin: 0; font-size: 16px; color: var(--color-text); }
.ranking-head-controls { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }

.view-mode-seg {
  display: inline-flex;
  padding: 3px;
  border-radius: 10px;
  border: 1px solid var(--color-border);
  background: var(--color-surface-subtle);
}
.view-mode-seg button {
  border: 0;
  background: transparent;
  padding: 6px 12px;
  border-radius: 7px;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--color-secondary);
  cursor: pointer;
}
.view-mode-seg button.active {
  background: var(--color-surface);
  color: var(--color-primary-hover);
  box-shadow: var(--shadow-card);
}

.method-seg {
  position: relative;
  display: inline-flex;
  padding: 3px;
  border-radius: 10px;
  border: 1px solid var(--color-border);
  background: var(--color-surface-subtle);
}
.method-seg button {
  position: relative;
  z-index: 1;
  border: 1px solid transparent;
  background: transparent;
  padding: 6px 12px;
  border-radius: 7px;
  font-size: 12.5px;
  color: var(--color-secondary);
  cursor: pointer;
}
.method-seg button[aria-pressed='true'] { color: var(--color-primary-hover); font-weight: 600; }

.audit-kpi-strip { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.audit-pill {
  padding: 4px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.audit-pill.is-ok { background: var(--color-success-bg); border: 1px solid var(--color-success-border); color: var(--color-success); }
.audit-pill.is-info { background: var(--color-selected); border: 1px solid var(--color-primary-border); color: var(--color-primary-hover); }
.audit-pill.is-warn { background: var(--color-warning-bg); border: 1px solid var(--color-warning-border); color: var(--color-warning); }
.audit-pill.is-danger { background: var(--color-danger-bg); border: 1px solid var(--color-danger-border); color: var(--color-danger); }
.audit-pill.is-neutral { background: var(--color-surface-subtle); border: 1px solid var(--color-border); color: var(--color-secondary); }

.compare-matrix-wrap { overflow-x: auto; border: 1px solid var(--color-border); border-radius: 12px; }
.compare-matrix { width: 100%; min-width: 760px; border-collapse: collapse; font-size: 13px; font-variant-numeric: tabular-nums; }
.compare-matrix th,
.compare-matrix td { padding: 12px 14px; border-bottom: 1px solid var(--color-border); text-align: left; vertical-align: middle; }
.compare-matrix thead th {
  background: var(--color-surface-subtle);
  font-size: 12px;
  font-weight: 700;
  color: var(--color-secondary);
}
.compare-matrix tbody tr.is-ineligible td { background: color-mix(in srgb, var(--color-danger-bg) 35%, var(--color-surface)); }
.col-sku { min-width: 210px; }
.sku-cell-head { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.sku-subname { display: block; margin-top: 2px; font-size: var(--font-auxiliary); color: var(--color-secondary); }
.sku-reason { display: block; margin-top: 3px; font-size: var(--font-auxiliary); color: var(--color-danger); }

.col-algo { min-width: 130px; }
.algo-cell { display: flex; align-items: center; gap: 6px; margin-bottom: 5px; }
.rank-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 24px;
  padding: 1px 6px;
  border-radius: 6px;
  font-size: var(--font-auxiliary);
  font-weight: 700;
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
  color: var(--color-secondary);
}
.rank-badge.is-primary { background: var(--color-selected); border-color: var(--color-primary-border); color: var(--color-primary-hover); }
.rank-badge.is-topsis { background: var(--color-success-bg); border-color: var(--color-success-border); color: var(--color-success); }
.delta-tag { font-size: 11px; font-weight: 700; padding: 0 5px; border-radius: 999px; }
.delta-tag.is-up { background: var(--color-success-bg); color: var(--color-success); }
.delta-tag.is-down { background: var(--color-warning-bg); color: var(--color-warning); }
.delta-tag.is-flat { color: var(--color-muted); }

.mini-track { display: block; width: 100%; height: 5px; border-radius: 999px; background: var(--meter-track); overflow: hidden; }
.mini-fill { display: block; height: 100%; border-radius: 999px; background: var(--color-primary); transition: width 0.24s ease; }
.mini-fill.tier-low { background: var(--meter-low); }
.mini-fill.tier-mid { background: var(--meter-mid); }
.mini-fill.tier-high { background: var(--meter-high); }

.status-pill { padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 600; }
.status-pill.is-ok { background: var(--color-success-bg); color: var(--color-success); border: 1px solid var(--color-success-border); }
.status-pill.is-warn { background: var(--color-warning-bg); color: var(--color-warning); border: 1px solid var(--color-warning-border); }
.status-pill.is-danger { background: var(--color-danger-bg); color: var(--color-danger); border: 1px solid var(--color-danger-border); }

.btn-expand-checks,
.btn-ev-link,
.btn-small {
  padding: 5px 10px;
  border-radius: 8px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-primary-hover);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}
.btn-expand-checks:hover,
.btn-ev-link:hover,
.btn-small:hover {
  border-color: var(--color-primary-border);
  background: var(--color-selected);
}

.checks-expand-row td { background: var(--color-surface-subtle); padding: 14px; }
.checks-detail-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 300px), 1fr)); gap: 10px; }
.check-detail-card {
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--color-border);
  background: var(--color-surface);
  display: grid;
  gap: 6px;
}
.check-card-top { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; font-size: 12.5px; }
.check-priority { font-size: var(--font-auxiliary); color: var(--color-secondary); font-weight: 600; }
.check-meta { margin: 0; font-size: 12px; color: var(--color-secondary); }
.check-detail-card blockquote {
  margin: 0;
  padding: 6px 10px;
  border-left: 3px solid var(--color-primary);
  background: var(--color-surface-subtle);
  font-size: 12px;
  color: var(--color-secondary);
  line-height: 1.5;
}
</style>
