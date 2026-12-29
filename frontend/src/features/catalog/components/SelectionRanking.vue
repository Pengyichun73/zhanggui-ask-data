<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { PlatformApiError } from '../../../services/api'
import { rankCatalogSelection } from '../../../services/catalog'
import { useSlidingIndicator } from '../../../services/sliding-indicator'
import { rankSelection, selectionConditions, type PlanRequirement } from '../selection-plans'
import { specLabel, type CatalogDetail, type SelectionRankMethod, type SelectionRankItem, type SelectionRankCheck } from '../types'

const props = defineProps<{ requirements: PlanRequirement[]; details: CatalogDetail[] }>()
const methods = { equal: '等权', weighted: '加权', topsis: 'TOPSIS' } as const
const method = ref<SelectionRankMethod>('weighted')
const methodGroup = ref<HTMLElement>()
const methodIndicator = useSlidingIndicator(methodGroup, 'button[aria-pressed="true"]', [method])
const retry = ref(0)
const busy = ref(false)
const error = ref('')
const availableOffline = ref(false)
const local = ref(false)
const remote = ref<SelectionRankItem[]>([])
const conditions = computed(() => selectionConditions(props.requirements))
const candidates = computed(() => props.details.filter(detail => conditions.value.every(item => item.categoryId === detail.category_id)))
const payload = computed(() => ({
  method: method.value,
  sku_ids: candidates.value.map(detail => detail.sku_id),
  requirements: conditions.value.map(({ priority, text, weight, condition }) => ({
    priority: priority as SelectionRankCheck['priority'], text, weight: weight ?? 1, condition,
  })),
}))
watch([payload, retry], ([request], _, cleanup) => {
  remote.value = []
  busy.value = availableOffline.value = local.value = false
  error.value = ''
  if (!request.sku_ids.length || !request.requirements.length) return
  if (request.sku_ids.length > 50 || request.requirements.length > 24) {
    error.value = '单次最多核对 50 款商品、24 条条件，请缩小范围。'
    return
  }
  busy.value = true
  const controller = new AbortController()
  const timer = window.setTimeout(async () => {
    try {
      const result = await rankCatalogSelection(request, controller.signal)
      if (!controller.signal.aborted) remote.value = result.items
    } catch (failure) {
      if (controller.signal.aborted) return
      availableOffline.value = failure instanceof TypeError || (failure instanceof PlatformApiError && failure.code !== 'CATALOG_RESPONSE_INVALID' &&
        ([404, 405, 408].includes(failure.status) || failure.status >= 500))
      error.value = failure instanceof PlatformApiError ? failure.message : '无法取得服务端排序。'
    } finally {
      if (!controller.signal.aborted) busy.value = false
    }
  }, 280)
  cleanup(() => { clearTimeout(timer); controller.abort() })
}, { immediate: true, deep: true })

const rows = computed(() => {
  const fallback = local.value ? rankSelection(conditions.value, candidates.value, method.value) : []
  const items = local.value ? fallback.map(row => ({
    sku_id: row.detail.sku_id, brand: row.detail.brand, model_code: row.detail.model_code,
    eligible: row.eligible, score: row.score, evidence_coverage: row.coverage,
    reason: row.eligible ? '' : '硬条件未通过或待核对',
    checks: row.checks.map(({ item, verdict, spec }) => ({
      text: item.text, priority: item.priority, attribute_id: item.condition!.attribute_id,
      verdict: ({ 满足: 'match', 不满足: 'mismatch', 待核对: 'unknown' } as const)[verdict],
      evidence: { source_title: spec?.source_title, page_start: spec?.page_start, value: spec?.value },
    })),
  })) : remote.value
  return items.map(row => {
    const detail = candidates.value.find(item => item.sku_id === row.sku_id)
    const checks = row.checks.map(check => {
      const excluded = check.priority === 'excluded'
      const unknown = check.verdict === 'unknown'
      const passed = excluded ? check.verdict === 'mismatch' : check.verdict === 'match'
      const evidence = check.evidence
      const spec = unknown ? undefined : detail?.specifications.find(item => item.id === check.attribute_id
        && item.evidence_origin === 'published_document' && item.evidence_status === 'verified' && item.quality === 'known'
        && item.value === evidence.value && item.source_title === evidence.source_title && item.page_start === evidence.page_start)
      return { ...check, spec, unknown, passed, label: unknown ? '待核对' : excluded ? (passed ? '未命中排除项' : '命中排除项') : passed ? '满足' : '不满足' }
    })
    return { ...row, checks, pending: checks.some(check => check.priority === 'excluded' && check.unknown) }
  })
})

function meterTier(value: number): 'low' | 'mid' | 'high' {
  return value < 0.4 ? 'low' : value < 0.8 ? 'mid' : 'high'
}
</script>

<template>
  <section v-if="conditions.length" class="selection-ranking" aria-label="清单匹配结果">
    <header>
      <h3>清单匹配</h3>
      <div ref="methodGroup" class="has-sliding-indicator" role="group" aria-label="偏好算法">
        <span
          class="sliding-indicator rank-method-indicator"
          :class="{ 'is-animated': methodIndicator.animated.value }"
          :style="methodIndicator.style.value"
          aria-hidden="true"
        ></span>
        <button v-for="(label, key) in methods" :key="key" type="button" :aria-pressed="method === key" @click="method = key">{{ label }}</button>
      </div>
    </header>
    <p role="status">
      <template v-if="!candidates.length">当前清单中没有同类商品。</template>
      <template v-else-if="busy">正在重新核对 {{ candidates.length }} 款商品…</template>
      <template v-else-if="local">本机估算 · 排除项未知时暂缓入选，TOPSIS 计算方式与服务端有差异。</template>
      <template v-else-if="error">{{ error }}</template>
      <template v-else>服务端入选 {{ rows.filter(row => row.eligible).length }} / {{ rows.length }} 款 · 未知项不加分，保存时再次核对硬条件。</template>
    </p>
    <div v-if="error">
      <button v-if="availableOffline && !local" type="button" class="btn-secondary" @click="local = true">使用本机估算</button>
      <button type="button" class="catalog-text-button" @click="retry++">重试服务端排序</button>
    </div>
    <div :aria-busy="busy">
      <details v-for="row in rows" :key="row.sku_id">
        <summary>
          <strong>{{ row.brand }} {{ row.model_code }}</strong>
          <span :class="['badge', row.pending ? 'warning' : row.eligible ? 'success' : 'danger']">{{ row.eligible ? '入选' : '未入选' }}{{ row.pending ? ' · 排除项待核对' : '' }}</span>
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
              <span
                :class="['rank-meter-fill', `tier-${meterTier(value)}` ]"
                :style="{ transform: `scaleX(${Math.min(1, Math.max(0, value))})` }"
              ></span>
            </span>
            <span class="rank-meter-val">{{ (value * 100).toFixed(1) }}%</span>
          </span>
        </summary>
        <p v-if="!row.eligible">{{ row.reason }}</p>
        <article v-for="(check, index) in row.checks" :key="index">
          <span :class="['badge', check.unknown ? 'warning' : check.passed ? 'success' : '']">{{ check.label }}</span>
          {{ check.priority === 'required' ? '必需' : check.priority === 'excluded' ? '排除' : '偏好' }} · {{ check.text }}
          <p v-if="!check.unknown">{{ check.spec ? specLabel(check.spec) : check.evidence.value ?? '未返回取值' }} · {{ check.evidence.source_title || '未返回来源' }}
            <span v-if="check.evidence.page_start"> · 第 {{ check.evidence.page_start }} 页</span></p>
          <blockquote v-if="check.spec?.source_excerpt">{{ check.spec.source_excerpt }}</blockquote>
        </article>
      </details>
    </div>
  </section>
</template>
