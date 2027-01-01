<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useCatalogRead } from '../useCatalogRead'
import { readSelectionDetails } from '../selection-export'
import { compareSemanticTags, compareSpecifications } from '../comparison'
import { comparisonHref, selection } from '../selection-store'
import { catalogClient, catalogMediaUrl, type ComparisonAnalysis } from '../../../services/catalog'
import { specLabel, type CatalogDetail, type CatalogSku, type CatalogSpecification } from '../types'
import { createSession, navigate, prepare } from '../../../platform'
import { prefersReducedMotion } from '../../../services/motion'
import SelectionButtons from './SelectionButtons.vue'
import RequirementComparison from './RequirementComparison.vue'
import EvidencePreviewModal from './EvidencePreviewModal.vue'

const props = defineProps<{ ids: string[] }>()
const filterMode = ref<'all' | 'different' | 'gaps'>('all')
const highlightDiff = ref(true)
const compactHeader = ref(false)
const tableWrapRef = ref<HTMLElement | null>(null)
const brokenThumbs = ref<Record<string, boolean>>({})
const scenario = ref('')
const analyzing = ref(false)
const analysisError = ref('')
const analysis = ref<ComparisonAnalysis | null>(null)
let analysisRequest: AbortController | undefined

function updateCompactHeader() {
  const wrap = tableWrapRef.value
  if (!wrap) {
    compactHeader.value = false
    return
  }
  const scrolledInside = wrap.scrollTop > 20
  const rect = wrap.getBoundingClientRect()
  const scrolledPage = rect.top < 72 && rect.bottom > 160
  compactHeader.value = scrolledInside || scrolledPage
}

onMounted(() => {
  window.addEventListener('scroll', updateCompactHeader, { passive: true })
  updateCompactHeader()
})

onBeforeUnmount(() => {
  analysisRequest?.abort()
  window.removeEventListener('scroll', updateCompactHeader)
  for (const timer of removeTimers.values()) window.clearTimeout(timer)
  removeTimers.clear()
})

function thumbUrl(path: string | null | undefined): string {
  return path ? catalogMediaUrl(path) : ''
}

function markThumbBroken(skuId: string) {
  brokenThumbs.value = { ...brokenThumbs.value, [skuId]: true }
}
const exportNotice = ref('')

const quickScenarios = [
  '工业现场连续运行，优先关注核心性能与稳定性差异',
  '预算敏感且便于维护，需要梳理关键差异与缺失参数风险',
  '对比各型号已发布资料的差异点，列出需要人工复核的缺口',
]

const read = useCatalogRead(
  signal => readSelectionDetails(props.ids, signal),
  () => (props.ids.length >= 1 ? props.ids.join(',') : null),
)
const metricsRead = useCatalogRead(
  signal => catalogClient.comparisonMetrics(props.ids, signal),
  () => (props.ids.length >= 2 ? `metrics:${props.ids.join(',')}` : null),
)

const cachedDetails = ref<Record<string, CatalogDetail>>({})
const removingIds = ref<string[]>([])
const removeTimers = new Map<string, number>()

watch(
  () => read.data.value,
  items => {
    if (!items?.length) return
    const next = { ...cachedDetails.value }
    for (const item of items) next[item.sku_id] = item
    cachedDetails.value = next
  },
  { immediate: true },
)

const activeItems = computed<CatalogDetail[]>(() => {
  if (read.data.value?.length && read.data.value.length === props.ids.length) {
    const byId = new Map(read.data.value.map(item => [item.sku_id, item]))
    const ordered = props.ids.map(id => byId.get(id)).filter((v): v is CatalogDetail => Boolean(v))
    if (ordered.length === props.ids.length) return ordered
  }
  const fromCache = props.ids
    .map(id => cachedDetails.value[id])
    .filter((v): v is CatalogDetail => Boolean(v))
  return fromCache.length === props.ids.length ? fromCache : (read.data.value ?? [])
})

const showLoadingSkeleton = computed(() => read.loading.value && activeItems.value.length === 0)

const singleItem = computed<CatalogDetail | null>(() => (props.ids.length === 1 ? activeItems.value[0] ?? null : null))

const singleSpecStats = computed(() => {
  const specs = singleItem.value?.specifications ?? []
  const verified = specs.filter(s => s.quality === 'known' && s.evidence_status === 'verified' && s.evidence_origin === 'published_document').length
  const contextual = specs.filter(s => s.quality === 'known' && !(s.evidence_status === 'verified' && s.evidence_origin === 'published_document')).length
  const unknown = specs.filter(s => s.quality === 'unknown').length
  const notApplicable = specs.filter(s => s.quality === 'not_applicable').length
  const applicable = verified + contextual + unknown
  const verifiedPct = applicable ? Math.round((verified / applicable) * 100) : 0
  const knownPct = applicable ? Math.round(((verified + contextual) / applicable) * 100) : 0
  return { verified, contextual, unknown, notApplicable, applicable, total: specs.length, verifiedPct, knownPct }
})

const sortedSingleSpecs = computed<CatalogSpecification[]>(() => {
  const specs = [...(singleItem.value?.specifications ?? [])]
  const rank = (s: CatalogSpecification) => {
    if (s.quality === 'known' && s.evidence_status === 'verified') return 0
    if (s.quality === 'known') return 1
    if (s.quality === 'unknown') return 2
    return 3
  }
  return specs.sort((a, b) => rank(a) - rank(b) || a.display_order - b.display_order)
})

const singlePeerRead = useCatalogRead(
  signal =>
    catalogClient.list(
      {
        q: '',
        category_id: singleItem.value!.category_id,
        domain: null,
        brand: null,
        brands: [],
        doc_status: 'all',
        limit: 6,
        offset: 0,
        sort: 'completeness_desc',
        filters: [],
      },
      signal,
    ),
  () => (singleItem.value ? `single-peers:${singleItem.value.category_id}:${singleItem.value.sku_id}` : null),
)

const singlePeers = computed<CatalogSku[]>(() => {
  const currentId = singleItem.value?.sku_id
  return (singlePeerRead.data.value?.items ?? []).filter(item => item.sku_id !== currentId).slice(0, 4)
})

const evidenceModal = ref<{ open: boolean; skuId: string; spec: CatalogSpecification | null; allSpecs: CatalogSpecification[] }>({
  open: false,
  skuId: '',
  spec: null,
  allSpecs: [],
})

function openEvidence(sku: CatalogDetail, spec: CatalogSpecification) {
  evidenceModal.value = {
    open: true,
    skuId: sku.sku_id,
    spec,
    allSpecs: sku.specifications,
  }
}

function selectEvidenceSpec(attributeId: string) {
  const found = evidenceModal.value.allSpecs.find(s => s.id === attributeId) ?? null
  if (found) evidenceModal.value = { ...evidenceModal.value, spec: found }
}

function specEvidenceMeta(spec: CatalogSpecification): { label: string; cls: string } {
  if (spec.quality === 'not_applicable') return { label: '不适用', cls: 'is-na' }
  if (spec.quality === 'unknown') return { label: '待核对', cls: 'is-unknown' }
  if (spec.evidence_status === 'verified' && spec.evidence_origin === 'published_document') {
    return { label: '已核验原件', cls: 'is-verified' }
  }
  if (spec.evidence_origin === 'description_excerpt') return { label: '简介摘录', cls: 'is-contextual' }
  return { label: '目录登记', cls: 'is-contextual' }
}

function addPeerToCompare(peerId: string) {
  if (props.ids.includes(peerId) || props.ids.length >= 4) return
  const nextIds = [...props.ids, peerId]
  selection.compareIds = nextIds
  window.location.hash = comparisonHref(nextIds).slice(1)
}

const comparison = computed(() => compareSpecifications(activeItems.value))
const tagComparison = computed(() => compareSemanticTags(activeItems.value))

const rowStats = computed(() => {
  const all = comparison.value.rows
  const diff = all.filter(r => r.status === 'different').length
  const gaps = all.filter(r => r.status === 'incomplete' || r.status === 'incomparable').length
  return { total: all.length, diff, gaps }
})

const rows = computed(() => {
  const all = comparison.value.rows
  if (filterMode.value === 'different') return all.filter(r => r.status === 'different')
  if (filterMode.value === 'gaps') return all.filter(r => r.status === 'incomplete' || r.status === 'incomparable')
  return all
})

function skuCompleteness(specs: { quality: string }[]) {
  const applicable = specs.filter(s => s.quality !== 'not_applicable')
  if (!applicable.length) return { known: 0, total: 0, percent: 0 }
  const known = applicable.filter(s => s.quality === 'known').length
  return { known, total: applicable.length, percent: Math.round((known / applicable.length) * 100) }
}

watch(
  () => props.ids.join(','),
  () => {
    analysisRequest?.abort()
    analysisRequest = undefined
    analyzing.value = false
    analysis.value = null
    analysisError.value = ''
    exportNotice.value = ''
  },
)

function isRemoving(id: string): boolean {
  return removingIds.value.includes(id)
}

function remove(id: string) {
  if (removingIds.value.includes(id)) return
  const applyRemoval = () => {
    removingIds.value = removingIds.value.filter(value => value !== id)
    removeTimers.delete(id)
    const ids = props.ids.filter(value => value !== id)
    selection.compareIds = ids
    window.location.hash = comparisonHref(ids).slice(1)
  }
  if (prefersReducedMotion()) {
    applyRemoval()
    return
  }
  removingIds.value = [...removingIds.value, id]
  const timer = window.setTimeout(applyRemoval, 210)
  removeTimers.set(id, timer)
}

async function runAnalysis(customScenario?: string) {
  const text = (customScenario ?? scenario.value).trim()
  if (!text || analyzing.value || props.ids.length < 2) return
  scenario.value = text
  analyzing.value = true
  analysisError.value = ''
  analysis.value = null
  const request = new AbortController()
  analysisRequest = request
  try {
    const result = await catalogClient.analyzeComparison([...props.ids], text, request.signal)
    if (!request.signal.aborted) analysis.value = result
  } catch (failure) {
    if (!request.signal.aborted) analysisError.value = failure instanceof Error ? failure.message : '受控选型解读请求未完成，请稍后重试。'
  } finally {
    if (analysisRequest === request) { analyzing.value = false; analysisRequest = undefined }
  }
}

function sendToWorkbench() {
  if (!activeItems.value.length) return
  if (singleItem.value) {
    const item = singleItem.value
    const prompt = `请结合已发布资料，为我梳理型号 ${item.brand} ${item.model_code}（${item.name}）的核心技术规格、适用场景与待核对缺口，并标注来源页码。`
    createSession()
    prepare('auto', prompt)
    navigate('/workspace')
    return
  }
  const modelList = activeItems.value.map(item => `${item.brand} ${item.model_code}`).join('、')
  const diffLabels = comparison.value.rows
    .filter(r => r.status === 'different')
    .slice(0, 5)
    .map(r => r.label)
    .join('、')
  const prompt = scenario.value.trim()
    ? `请结合已发布手册，针对场景「${scenario.value.trim()}」对比分析型号 ${modelList}${diffLabels ? `（重点差异项：${diffLabels}）` : ''}，并标注来源页码。`
    : `请结合已发布手册，帮我对比分析型号 ${modelList}${diffLabels ? `（重点差异项：${diffLabels}）` : ''} 的适用场景与注意事项，并标注来源页码。`
  createSession()
  prepare('auto', prompt)
  navigate('/workspace')
}

function exportMarkdown() {
  if (!activeItems.value.length) return
  const models = activeItems.value
  const lines = [
    '# 可信选型对比单',
    '',
    `对比型号：${models.map(m => `${m.brand} ${m.model_code} (${m.sku_id})`).join(' / ')}`,
    '',
  ]
  if (analysis.value) {
    lines.push(`## 受控 AI 场景解读（场景：${analysis.value.scenario}）`, '', analysis.value.summary, '')
    if (analysis.value.key_differences.length) {
      lines.push('### 关键差异解读')
      for (const item of analysis.value.key_differences) lines.push(`- **${item.spec}**：${item.explanation}`)
      lines.push('')
    }
    if (analysis.value.missing_gaps.length) {
      lines.push('### 资料缺口待核对')
      for (const gap of analysis.value.missing_gaps) lines.push(`- ${gap}`)
      lines.push('')
    }
  }
  lines.push('## 确定性规格对比表', '')
  lines.push(`| 规格项 | 状态 | ${models.map(m => m.model_code).join(' | ')} |`)
  lines.push(`| --- | --- | ${models.map(() => '---').join(' | ')} |`)
  for (const row of comparison.value.rows) {
    lines.push(`| ${row.label} | ${row.statusLabel} | ${row.values.map(v => v.text).join(' | ')} |`)
  }
  const blob = new Blob([lines.join('\n')], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `selection-compare-${models.map(m => m.model_code).join('_')}.md`
  document.body.appendChild(link)
  try {
    link.click()
    exportNotice.value = '已导出带来源摘要的 Markdown 选型对比单。'
  } finally {
    link.remove()
    window.setTimeout(() => URL.revokeObjectURL(url), 1000)
  }
}
</script>

<template>
  <div class="compare-page">
    <header class="compare-hero">
      <div class="hero-left">
        <h1>规格对比</h1>
        <p class="hero-subtitle">先核对已登记的规格差异，再按需结合场景分析。最多比较 4 个同类商品。</p>
        <div v-if="activeItems.length && !comparison.reason" class="hero-kpis">
          <span class="kpi-chip">对比 <strong>{{ activeItems.length }}</strong> 款型号</span>
          <span class="kpi-chip is-diff">差异项 <strong>{{ rowStats.diff }}</strong> 项</span>
          <span v-if="rowStats.gaps > 0" class="kpi-chip is-gap">缺口待核 <strong>{{ rowStats.gaps }}</strong> 项</span>
        </div>
        <div v-else-if="singleItem" class="hero-kpis">
          <span class="kpi-chip is-diff">单品预备对比 <strong>1 / 4</strong></span>
          <span class="kpi-chip is-ok">已核验原件 <strong>{{ singleSpecStats.verified }}</strong> 项</span>
          <span v-if="singleSpecStats.contextual > 0" class="kpi-chip">目录/简介参考 <strong>{{ singleSpecStats.contextual }}</strong> 项</span>
          <span v-if="singleSpecStats.unknown > 0" class="kpi-chip is-gap">待核对 <strong>{{ singleSpecStats.unknown }}</strong> 项</span>
          <span class="kpi-chip">关联资料 <strong>{{ singleItem.document_count }}</strong> 份</span>
        </div>
      </div>

      <div class="hero-actions">
        <button
          v-if="(activeItems.length && !comparison.reason) || singleItem"
          class="btn-primary"
          type="button"
          @click="sendToWorkbench"
        >
          {{ singleItem ? '带入 AI 工作台单品追问' : '带入 AI 工作台追问' }}
        </button>
        <button
          v-if="activeItems.length && !comparison.reason"
          class="btn-secondary"
          type="button"
          @click="exportMarkdown"
        >
          导出对比单 (.md)
        </button>
        <a class="btn-secondary" href="#/catalog">← 返回目录</a>
      </div>
    </header>

    <p v-if="exportNotice" class="export-toast" role="status">{{ exportNotice }}</p>

    <Transition name="cmp-stage" mode="out-in">
    <section v-if="ids.length === 0" key="empty" class="compare-empty-state">
      <h2>还没有选择对比型号</h2>
      <p>请选择 1 至 4 条目录记录；单品可先预览核心参数，选满 2–4 款后开启横向差异对比。</p>
      <a class="btn-secondary" href="#/catalog">前往目录挑选中意型号</a>
    </section>

    <div v-else-if="showLoadingSkeleton" key="loading" class="catalog-read-skeleton detail" role="status" aria-label="正在读取所选型号"></div>

    <section v-else-if="read.error.value && !activeItems.length" key="error" class="compare-empty-state" role="alert">
      <h2>对比资料暂不可读取</h2>
      <p>{{ read.error.value.message }}</p>
      <button type="button" class="btn-secondary" @click="read.refresh">重新读取</button>
    </section>

    <section v-else-if="singleItem" key="single" class="single-compare-stage" aria-label="单品对比预备台">
      <div class="single-main-col">
        <article :class="['single-item-card', { 'is-removing-card': isRemoving(singleItem.sku_id) }]">
          <div class="single-card-top">
            <span class="model-brand">{{ singleItem.brand }} · {{ singleItem.category_name }}</span>
            <button
              type="button"
              class="model-remove-btn"
              :aria-label="`移出对比：${singleItem.model_code}`"
              @click="remove(singleItem.sku_id)"
            >×</button>
          </div>
          <div class="single-card-body">
            <div class="single-thumb">
              <img
                v-if="thumbUrl(singleItem.image_path) && !brokenThumbs[singleItem.sku_id]"
                :src="thumbUrl(singleItem.image_path)"
                :alt="singleItem.name"
                @error="markThumbBroken(singleItem.sku_id)"
              />
              <span v-else class="single-thumb-fallback">{{ singleItem.brand.slice(0, 2) }}</span>
            </div>
            <div class="single-info">
              <h2>{{ singleItem.name }}</h2>
              <p class="single-meta">
                <code>{{ singleItem.model_code }}</code>
                <span>· v{{ singleItem.catalog_version }}</span>
                <span>· 关联资料 {{ singleItem.document_count }} 份</span>
              </p>
              <p class="single-desc">{{ singleItem.description }}</p>

              <div class="single-evidence-meter" aria-label="规格证据完备度">
                <div class="single-meter-head">
                  <span>规格证据健康度（有效项 {{ singleSpecStats.applicable }}）</span>
                  <strong>原件已核验 {{ singleSpecStats.verifiedPct }}% · 已知覆盖 {{ singleSpecStats.knownPct }}%</strong>
                </div>
                <div class="single-meter-bar" role="img" :aria-label="`原件已核验 ${singleSpecStats.verified} 项，目录参考 ${singleSpecStats.contextual} 项，待核对 ${singleSpecStats.unknown} 项`">
                  <span
                    class="seg-verified"
                    :style="{ width: `${singleSpecStats.applicable ? (singleSpecStats.verified / singleSpecStats.applicable) * 100 : 0}%` }"
                  ></span>
                  <span
                    class="seg-contextual"
                    :style="{ width: `${singleSpecStats.applicable ? (singleSpecStats.contextual / singleSpecStats.applicable) * 100 : 0}%` }"
                  ></span>
                </div>
                <div class="single-meter-legend">
                  <span><i class="dot is-verified"></i>已核验原件 {{ singleSpecStats.verified }}</span>
                  <span><i class="dot is-contextual"></i>目录/简介参考 {{ singleSpecStats.contextual }}</span>
                  <span><i class="dot is-unknown"></i>待核对 {{ singleSpecStats.unknown }}</span>
                  <span v-if="singleSpecStats.notApplicable"><i class="dot is-na"></i>不适用 {{ singleSpecStats.notApplicable }}</span>
                </div>
              </div>

              <div v-if="singleItem.semantic_tags?.length" class="tags-pill-list">
                <span
                  v-for="tag in singleItem.semantic_tags"
                  :key="tag.tag_key"
                  :class="['cmp-tag-pill', `is-${tag.tag_group}`]"
                >{{ tag.display_label }}</span>
              </div>

              <div class="single-actions">
                <a class="btn-secondary" :href="`#/catalog/sku/${encodeURIComponent(singleItem.sku_id)}`">查看完整详情 ↗</a>
                <SelectionButtons :sku-id="singleItem.sku_id" />
                <button type="button" class="btn-secondary" @click="remove(singleItem.sku_id)">移出对比栏</button>
              </div>
            </div>
          </div>
        </article>

        <section class="single-specs-card" aria-label="单品核心规格与证据速览">
          <div class="single-specs-head">
            <div>
              <h3>单品规格与依据速览</h3>
              <p>已锁定 1 款型号的基准参数，点击任意已登记规格可直达双栏原件 / 简介高亮核验；未知属性绝不按满足处理。</p>
            </div>
            <span class="mode-badge is-info">共 {{ sortedSingleSpecs.length }} 项属性</span>
          </div>
          <div v-if="sortedSingleSpecs.length" class="single-specs-list">
            <div v-for="spec in sortedSingleSpecs" :key="spec.id" class="single-spec-row">
              <div class="single-spec-label">
                <span>{{ spec.label }}</span>
                <span :class="['ev-tier-pill', specEvidenceMeta(spec).cls]">{{ specEvidenceMeta(spec).label }}</span>
              </div>
              <div class="single-spec-value" :class="{ 'is-unknown': spec.quality !== 'known' }">
                <strong>{{ specLabel(spec) }}</strong>
                <small v-if="spec.source_title">{{ spec.source_title }}<template v-if="spec.page_start"> · P{{ spec.page_start }}</template></small>
              </div>
              <div class="single-spec-action">
                <button
                  v-if="spec.quality === 'known'"
                  type="button"
                  class="btn-small"
                  @click="openEvidence(singleItem, spec)"
                >
                  查看依据 ↗
                </button>
                <span v-else class="no-source">{{ spec.quality === 'not_applicable' ? '不适用' : '暂无依据' }}</span>
              </div>
            </div>
          </div>
          <p v-else class="compare-empty-note">当前商品暂未登记结构化规格属性。</p>
        </section>
      </div>

      <aside class="single-invite-slot" aria-label="同品类快捷加入对比">
        <div class="invite-head">
          <span class="invite-eyebrow">QUICK COMPARE · SAME CATEGORY</span>
          <h3>再挑 1–3 款同品类型号开启横向对比</h3>
          <p>当前已锁定 1 款基准型号（暂不展示差异矩阵），下方仅展示同品类 <strong>{{ singleItem.category_name }}</strong> 的真实目录型号，点击即可直接加入对比。</p>
        </div>

        <div v-if="singlePeerRead.loading.value" class="peer-loading">正在检索同品类真实型号…</div>
        <div v-else-if="singlePeers.length" class="peer-pick-list">
          <div v-for="peer in singlePeers" :key="peer.sku_id" class="peer-pick-card">
            <div class="peer-pick-info">
              <span class="peer-brand">{{ peer.brand }}</span>
              <strong>{{ peer.name }}</strong>
              <span class="peer-meta">
                <code>{{ peer.model_code }}</code>
                <span>· 已登记 {{ skuCompleteness(peer.specifications).known }}/{{ skuCompleteness(peer.specifications).total }} 项</span>
              </span>
            </div>
            <button type="button" class="btn-peer-add" @click="addPeerToCompare(peer.sku_id)">
              + 加入对比
            </button>
          </div>
        </div>
        <p v-else class="peer-empty">当前品类暂无其他已登记型号，可前往全目录浏览其他品类。</p>

        <div class="invite-foot">
          <a class="btn-primary" :href="`#/catalog?category_id=${encodeURIComponent(singleItem.category_id)}`">浏览同品类全部型号 →</a>
          <a class="btn-secondary" href="#/catalog">返回全部目录</a>
        </div>
        <small>严格基于真实商品目录，不使用占位商品自动补齐。</small>
      </aside>
    </section>

    <div v-else-if="activeItems.length" key="multi" class="comparison-sections">
      <section v-if="comparison.reason" class="compare-empty-state">
        <h2>暂不能生成规格对比</h2>
        <p>{{ comparison.reason }}</p>
      </section>

      <TransitionGroup name="cmp-flip" tag="div" class="model-cards-grid">
        <article
          v-for="item in activeItems"
          :key="item.sku_id"
          :class="['model-summary-card', { 'is-removing-card': isRemoving(item.sku_id) }]"
        >
          <div class="model-card-top">
            <span class="model-brand">{{ item.brand }}</span>
            <button
              type="button"
              class="model-remove-btn"
              :aria-label="`移出本次对比：${item.model_code}`"
              @click="remove(item.sku_id)"
            >
              ×
            </button>
          </div>

          <a class="model-link" :href="`#/catalog/sku/${encodeURIComponent(item.sku_id)}`">
            <strong>{{ item.name }}</strong>
            <code>{{ item.model_code }}</code>
          </a>

          <div class="model-meta-strip">
            <span>目录 v{{ item.catalog_version }}</span>
            <span>{{ item.document_count }} 份归档资料</span>
            <span>完整度 {{ skuCompleteness(item.specifications).percent }}%</span>
          </div>

          <div class="model-progress" aria-hidden="true">
            <span :style="{ width: `${skuCompleteness(item.specifications).percent}%` }"></span>
          </div>

          <div class="model-card-foot">
            <SelectionButtons :sku-id="item.sku_id" />
          </div>
        </article>
      </TransitionGroup>

      <section v-if="comparison.rows.length" class="compare-table-panel" aria-label="商品横向规格对比">
        <div class="table-head-bar">
          <div class="table-head-left">
            <strong class="table-title">横向规格参数对比（{{ rows.length }} / {{ rowStats.total }} 项）</strong>
            <label class="diff-toggle-chip">
              <input v-model="highlightDiff" type="checkbox" />
              <span>突出差异行 ({{ rowStats.diff }})</span>
            </label>
          </div>

          <div class="table-head-right">
            <div class="filter-seg" role="group" aria-label="规格过滤模式">
              <button type="button" :class="{ active: filterMode === 'all' }" @click="filterMode = 'all'">
                全部 ({{ rowStats.total }})
              </button>
              <button type="button" :class="{ active: filterMode === 'different' }" @click="filterMode = 'different'">
                仅差异 ({{ rowStats.diff }})
              </button>
              <button type="button" :class="{ active: filterMode === 'gaps' }" @click="filterMode = 'gaps'">
                缺口待核 ({{ rowStats.gaps }})
              </button>
            </div>
            <button type="button" class="btn-small" @click="read.refresh">刷新目录</button>
          </div>
        </div>

        <div ref="tableWrapRef" class="compare-table-wrap" :class="{ 'is-compact-head': compactHeader, 'is-highlight-diff': highlightDiff }" role="region" aria-label="商品规格对比表，可横向滚动" tabindex="0" @scroll.passive="updateCompactHeader">
          <table class="compare-table">
            <caption class="sr-only">仅使用厂商资料整理的同类规格，不给出优劣或兼容性保证</caption>
            <thead>
              <tr>
                <th scope="col" class="sticky-corner">规格项</th>
                <th
                  v-for="item in activeItems"
                  :key="item.sku_id"
                  scope="col"
                  :class="{ 'is-removing-col': isRemoving(item.sku_id) }"
                >
                  <div class="th-sku-head">
                    <span class="th-thumb" aria-hidden="true">
                      <img
                        v-if="thumbUrl(item.image_path) && !brokenThumbs[item.sku_id]"
                        :src="thumbUrl(item.image_path)"
                        :alt="item.name"
                        loading="lazy"
                        decoding="async"
                        @error="markThumbBroken(item.sku_id)"
                      />
                      <span v-else class="th-thumb-fallback">{{ (item.brand || item.name).slice(0, 1) }}</span>
                    </span>
                    <div class="th-sku-text">
                      <div class="th-name" :title="item.name">{{ item.name }}</div>
                      <div class="th-meta">{{ item.brand }} · <code>{{ item.model_code }}</code></div>
                    </div>
                  </div>
                </th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="row in rows"
                :key="row.id"
                :class="{
                  'is-diff': row.status === 'different',
                  'is-gap': row.status === 'incomplete' || row.status === 'incomparable',
                }"
              >
                <th scope="row" class="sticky-col">
                  <div class="row-label-wrap">
                    <span>{{ row.label }}</span>
                    <span v-if="row.status === 'different'" class="row-badge is-diff">差异</span>
                    <span v-else-if="row.status !== 'same'" class="row-badge is-gap">{{ row.statusLabel }}</span>
                  </div>
                </th>
                <td
                  v-for="(value, index) in row.values"
                  :key="activeItems[index]?.sku_id ?? index"
                  :class="{ 'is-removing-col': activeItems[index] ? isRemoving(activeItems[index]!.sku_id) : false }"
                >
                  <div class="cell-val" :class="{ 'is-unknown': value.missing || value.text === '未提供' || value.text === '暂无可核实数据' }">{{ value.text }}</div>
                  <details v-if="value.spec?.source_title" class="source-details">
                    <summary>
                      <span>来源依据</span>
                      <small v-if="value.spec.page_start">P.{{ value.spec.page_start }}</small>
                    </summary>
                    <div class="source-popover-body">
                      <p class="source-doc-title">
                        {{ value.spec.source_title }}
                        <span v-if="value.spec.page_start">
                          · 第 {{ value.spec.page_start }}<template v-if="value.spec.page_end && value.spec.page_end !== value.spec.page_start">–{{ value.spec.page_end }}</template> 页
                        </span>
                      </p>
                      <blockquote v-if="value.spec.source_excerpt">{{ value.spec.source_excerpt }}</blockquote>
                      <a
                        v-if="value.spec.source_url"
                        :href="value.spec.source_url"
                        target="_blank"
                        rel="noopener noreferrer"
                      >
                        厂商出处核验 ↗
                      </a>
                    </div>
                  </details>
                  <small v-else-if="!value.missing" class="no-source">暂无确定来源</small>
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <p class="compare-scroll-hint">焦点进入表格后可用横向滚动查看全部型号，参数名和型号标题会保持可识别。</p>
        <p v-if="!rows.length" class="compare-empty-note">当前过滤条件下没有可展示的规格项；未展示差异不代表产品完全等同或可互换。</p>
      </section>

      <section v-if="tagComparison.hasAny" class="compare-tags-panel" aria-label="共同场景与特性标签对比">
        <div class="tags-panel-head">
          <strong>共同场景与特性标签</strong>
          <span class="tags-panel-sub">基于受控语义标签自动归并，与上方硬参数矩阵分离展示</span>
        </div>
        <div v-if="tagComparison.common.length" class="tags-row">
          <span class="tags-row-label">共同拥有</span>
          <div class="tags-pill-list">
            <span v-for="t in tagComparison.common" :key="t.tag_key" :class="['cmp-tag-pill', `is-${t.tag_group}`]">
              {{ t.display_label }}
            </span>
          </div>
        </div>
        <div v-for="skuEntry in tagComparison.bySku" :key="skuEntry.sku_id" class="tags-row">
          <span class="tags-row-label">{{ skuEntry.name }} 独有</span>
          <div v-if="skuEntry.unique.length" class="tags-pill-list">
            <span v-for="t in skuEntry.unique" :key="t.tag_key" :class="['cmp-tag-pill', `is-${t.tag_group}`]">
              {{ t.display_label }}
            </span>
          </div>
          <span v-else class="tags-none">无独有标签</span>
        </div>
      </section>

      <section v-if="!comparison.reason && comparison.rows.length" class="compare-card compare-ai-card" aria-labelledby="compare-ai-heading">
        <div class="card-head"><div><h2 id="compare-ai-heading">结合场景分析</h2><p class="card-sub">在已登记规格差异的基础上，结合可取得的手册证据分析。未知参数保持未知，模型失败不会影响规格表。</p></div><span v-if="analysis" class="mode-badge" :class="analysis.mode === 'grounded_llm' ? 'is-info' : 'is-warn'">{{ analysis.mode === 'grounded_llm' ? 'RAG 溯源解读' : analysis.mode === 'deterministic_fallback' ? '确定性摘要' : '无可用对齐项' }}</span></div>
        <div class="quick-pills"><button v-for="item in quickScenarios" :key="item" type="button" class="quick-pill" :disabled="analyzing" @click="scenario = item">{{ item }}</button></div>
        <form class="ai-form" @submit.prevent="runAnalysis()"><input v-model="scenario" type="text" maxlength="500" :disabled="analyzing" placeholder="填写使用场景和关注的规格。示例按钮只填入场景。" aria-label="选型使用场景" /><button class="btn-primary" type="submit" :disabled="analyzing || scenario.trim().length < 2">{{ analyzing ? '正在基于手册分析…' : '结合场景分析' }}</button></form>
        <p v-if="analysisError" class="ai-error" role="alert">{{ analysisError }}</p>
        <div v-if="analysis" class="ai-result">
          <div class="insight-box"><span class="insight-eyebrow">场景分析结论</span><p>本次分析场景：{{ analysis.scenario }}</p><p class="insight-text">{{ analysis.summary }}</p></div>
          <div v-if="analysis.key_differences.length" class="diff-cards"><article v-for="(item, index) in analysis.key_differences" :key="index" class="diff-card-item"><strong>{{ item.spec }}</strong><p>{{ item.explanation }}</p></article></div>
          <div v-if="analysis.missing_gaps.length" class="gaps-box"><strong>资料缺口与待核对项</strong><ul><li v-for="(gap, index) in analysis.missing_gaps" :key="index">{{ gap }}</li></ul></div>
          <div v-if="analysis.citations.length" class="citations-bar"><span class="citations-label">资料依据：</span><span v-for="(citation, index) in analysis.citations" :key="index" class="citation-pill">{{ citation.model_code }} · {{ citation.source_title }}<template v-if="citation.page_start"> P.{{ citation.page_start }}<template v-if="citation.page_end && citation.page_end !== citation.page_start">–{{ citation.page_end }}</template></template></span></div>
          <p class="disclaimer-note">{{ analysis.disclaimer }}</p>
        </div>
      </section>
      <RequirementComparison :models="activeItems" />

      <section v-if="!comparison.reason" class="compare-card compare-metrics-card" aria-labelledby="compare-metrics-heading">
        <div class="card-head">
          <div>
            <h2 id="compare-metrics-heading">真实经营表现参考（只读数仓 · 非金额汇总）</h2>
            <p class="card-sub">{{ metricsRead.data.value?.scope_note ?? '仅展示非金额类脱敏汇总；无历史记录时明确显示暂无样本，不补零。' }}</p>
          </div>
          <span class="mode-badge">近 90 天口径</span>
        </div>

        <p v-if="metricsRead.loading.value" class="card-sub" role="status">正在读取只读经营参考…</p>
        <div v-else-if="metricsRead.data.value" class="metrics-grid">
          <article v-for="item in metricsRead.data.value.items" :key="item.sku_id" class="metric-tile">
            <div class="metric-top">
              <strong>{{ item.brand }} {{ item.model_code }}</strong>
              <span class="mode-badge" :class="item.sample_available ? 'is-ok' : ''">
                {{ item.sample_available ? '有样本' : '暂无样本' }}
              </span>
            </div>
            <template v-if="item.sample_available">
              <dl class="metric-nums">
                <div><dt>关联订单笔数</dt><dd>{{ item.order_count }}</dd></div>
                <div><dt>累计件数</dt><dd>{{ item.total_quantity }}</dd></div>
              </dl>
            </template>
            <p v-else class="metric-note">{{ item.note }}</p>
          </article>
        </div>
      </section>
    </div>
    </Transition>

    <EvidencePreviewModal
      :open="evidenceModal.open"
      :sku-id="evidenceModal.skuId"
      :spec="evidenceModal.spec"
      :all-specs="evidenceModal.allSpecs"
      @close="evidenceModal.open = false"
      @select-spec="selectEvidenceSpec"
      @consult-manual="sendToWorkbench"
    />
  </div>
</template>

<style scoped>
.single-compare-stage {
  display: grid;
  grid-template-columns: minmax(0, 1.55fr) minmax(260px, 1fr);
  gap: 18px;
  align-items: stretch;
}
.single-item-card {
  border: 1px solid var(--color-border);
  border-radius: 14px;
  background: var(--color-surface);
  padding: 20px 22px;
  box-shadow: var(--shadow-card);
  display: grid;
  gap: 14px;
}
.single-card-top { display: flex; justify-content: space-between; align-items: center; }
.single-card-body { display: grid; grid-template-columns: 160px minmax(0, 1fr); gap: 18px; align-items: center; }
.single-thumb {
  width: 160px;
  height: 120px;
  border-radius: 12px;
  border: 1px solid var(--color-border);
  background: var(--color-surface-subtle);
  display: grid;
  place-items: center;
  overflow: hidden;
}
.single-thumb img { width: 100%; height: 100%; object-fit: contain; padding: 8px; }
.single-thumb-fallback { font-size: 22px; font-weight: 700; color: var(--color-primary); }
.single-info { display: grid; gap: 8px; min-width: 0; }
.single-info h2 { margin: 0; font-size: 19px; color: var(--color-text); }
.single-meta { margin: 0; font-size: 13px; color: var(--color-secondary); display: flex; flex-wrap: wrap; gap: 6px; }
.single-desc { margin: 0; font-size: 13px; color: var(--color-secondary); line-height: 1.65; display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
.single-actions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 4px; }
.single-invite-slot {
  border: 1px dashed var(--color-primary-border);
  border-radius: 16px;
  background: linear-gradient(180deg, var(--color-selected) 0%, var(--color-surface) 100%);
  padding: 20px;
  display: grid;
  align-content: start;
  gap: 14px;
}
.single-main-col { display: grid; gap: 16px; min-width: 0; }
.invite-head { display: grid; gap: 6px; }
.invite-eyebrow { font-size: 10.5px; font-weight: 700; letter-spacing: 0.08em; color: var(--color-primary); }
.single-invite-slot h3 { margin: 0; font-size: 16px; color: var(--color-text); }
.single-invite-slot p { margin: 0; font-size: 12.5px; color: var(--color-secondary); line-height: 1.6; }
.single-invite-slot small { font-size: 11.5px; color: var(--color-muted); }
.peer-loading, .peer-empty { font-size: 12.5px; color: var(--color-secondary); padding: 12px; border-radius: 10px; background: var(--color-surface); border: 1px solid var(--color-border); }
.peer-pick-list { display: grid; gap: 8px; }
.peer-pick-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 10px;
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  transition: border-color 0.16s ease, box-shadow 0.16s ease;
}
.peer-pick-card:hover { border-color: var(--color-primary-border); box-shadow: 0 2px 10px -4px color-mix(in srgb, var(--color-primary) 24%, transparent); }
.peer-pick-info { display: grid; gap: 2px; min-width: 0; }
.peer-brand { font-size: 11px; font-weight: 600; color: var(--color-primary); }
.peer-pick-info strong { font-size: 13px; color: var(--color-text); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.peer-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 5px; font-size: 11.5px; color: var(--color-secondary); }
.peer-meta code { padding: 1px 5px; border-radius: 4px; background: var(--color-surface-subtle); font-size: 11px; }
.btn-peer-add {
  flex: none;
  padding: 6px 10px;
  border-radius: 8px;
  border: 1px solid var(--color-primary-border);
  background: var(--color-selected);
  color: var(--color-primary-hover);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}
.btn-peer-add:hover { background: var(--color-primary-hover); color: var(--color-on-primary); border-color: var(--color-primary-hover); }
.invite-foot { display: flex; flex-wrap: wrap; gap: 8px; }

.single-evidence-meter { display: grid; gap: 6px; padding: 10px 12px; border-radius: 10px; background: var(--color-surface-subtle); border: 1px solid var(--color-border); }
.single-meter-head { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 6px; font-size: 12px; color: var(--color-secondary); font-variant-numeric: tabular-nums; }
.single-meter-head strong { color: var(--color-text); }
.single-meter-bar { display: flex; height: 7px; border-radius: 999px; background: var(--color-border); overflow: hidden; }
.single-meter-bar .seg-verified { background: var(--color-success); transition: width 0.25s ease; }
.single-meter-bar .seg-contextual { background: var(--color-primary); opacity: 0.72; transition: width 0.25s ease; }
.single-meter-legend { display: flex; flex-wrap: wrap; gap: 10px; font-size: 11.5px; color: var(--color-secondary); font-variant-numeric: tabular-nums; }
.single-meter-legend .dot { display: inline-block; width: 7px; height: 7px; border-radius: 50%; margin-right: 4px; vertical-align: middle; }
.single-meter-legend .dot.is-verified { background: var(--color-success); }
.single-meter-legend .dot.is-contextual { background: var(--color-primary); }
.single-meter-legend .dot.is-unknown { background: var(--color-warning); }
.single-meter-legend .dot.is-na { background: var(--color-border-strong); }

.single-specs-card { padding: 18px 20px; border-radius: 14px; border: 1px solid var(--color-border); background: var(--color-surface); display: grid; gap: 12px; }
.single-specs-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; gap: 10px; }
.single-specs-head h3 { margin: 0; font-size: 15.5px; color: var(--color-text); }
.single-specs-head p { margin: 4px 0 0; font-size: 12.5px; color: var(--color-secondary); }
.single-specs-list { display: grid; gap: 6px; }
.single-spec-row {
  display: grid;
  grid-template-columns: minmax(150px, 210px) minmax(0, 1fr) auto;
  align-items: center;
  gap: 12px;
  padding: 10px 12px;
  border-radius: 10px;
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
}
.single-spec-label { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; font-size: 13px; font-weight: 600; color: var(--color-text); }
.ev-tier-pill { padding: 1px 7px; border-radius: 999px; font-size: 10.5px; font-weight: 600; }
.ev-tier-pill.is-verified { background: var(--color-success-bg); color: var(--color-success); border: 1px solid var(--color-success-border); }
.ev-tier-pill.is-contextual { background: var(--color-selected); color: var(--color-primary-hover); border: 1px solid var(--color-primary-border); }
.ev-tier-pill.is-unknown { background: var(--color-warning-bg); color: var(--color-warning); border: 1px solid var(--color-warning-border); }
.ev-tier-pill.is-na { background: var(--color-surface); color: var(--color-muted); border: 1px solid var(--color-border); }
.single-spec-value { display: grid; gap: 2px; min-width: 0; font-size: 13px; color: var(--color-text); }
.single-spec-value.is-unknown strong { color: var(--color-secondary); font-weight: 400; }
.single-spec-value small { font-size: 11.5px; color: var(--color-secondary); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.single-spec-action { display: flex; justify-content: flex-end; }
.kpi-chip.is-ok { background: var(--color-success-bg); color: var(--color-success); border: 1px solid var(--color-success-border); }
@media (max-width: 920px) {
  .single-compare-stage, .single-card-body, .single-spec-row { grid-template-columns: 1fr; }
  .single-spec-action { justify-content: flex-start; }
}
.comparison-sections { display: flex; flex-direction: column; gap: 24px; }
@media (max-width: 720px) {
  .compare-table { min-width: 640px; }
  .compare-table thead th:not(.sticky-corner), .compare-table tbody td { min-width: 144px; }
  .compare-table tbody th.sticky-col { width: 104px; min-width: 104px; max-width: 112px; padding-inline: 10px; }
  .compare-scroll-hint { margin-inline: 10px; }
}
.compare-page { max-width: 1280px; width: 100%; margin: 0 auto; display: grid; gap: 18px; padding-bottom: 32px; }

.compare-hero {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-end;
  gap: 16px;
  padding: 20px 24px;
  border-radius: 16px;
  border: 1px solid var(--color-border);
  background: radial-gradient(circle at 90% 15%, color-mix(in srgb, var(--color-primary) 8%, transparent), transparent 40%), linear-gradient(180deg, var(--color-surface) 0%, var(--color-surface-subtle) 100%);
}
.hero-eyebrow { display: block; font-size: 11px; font-weight: 700; letter-spacing: 0.08em; color: var(--color-primary); margin-bottom: 4px; }
.compare-hero h1 { margin: 0 0 4px; font-size: 22px; font-weight: 700; color: var(--color-text); letter-spacing: -0.02em; }
.hero-subtitle { margin: 0; font-size: 13px; color: var(--color-secondary); }
.hero-kpis { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
.kpi-chip { padding: 3px 10px; border-radius: 999px; font-size: 12px; background: var(--color-surface-subtle); color: var(--color-secondary); font-variant-numeric: tabular-nums; }
.kpi-chip.is-diff { background: var(--color-selected); color: var(--color-primary-hover); border: 1px solid var(--color-primary-border); }
.kpi-chip.is-gap { background: var(--color-warning-bg); color: var(--color-warning); border: 1px solid var(--color-warning-border); }
.hero-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }

.btn-primary { padding: 9px 15px; border: 0; border-radius: 9px; background: var(--color-primary-hover); color: var(--color-on-primary); font-size: 13px; font-weight: 600; cursor: pointer; }
.btn-primary:hover:not(:disabled) { background: var(--color-primary-hover); }
.btn-primary:disabled { opacity: 0.5; cursor: not-allowed; }
.btn-secondary { display: inline-flex; align-items: center; padding: 8px 14px; border: 1px solid var(--color-border-strong); border-radius: 9px; background: var(--color-surface); color: var(--color-secondary); font-size: 13px; font-weight: 600; text-decoration: none; cursor: pointer; }
.btn-secondary:hover { border-color: var(--color-primary-border); color: var(--color-primary-hover); background: var(--color-surface-subtle); }
.btn-small { padding: 5px 10px; border: 1px solid var(--color-border-strong); border-radius: 8px; background: var(--color-surface); color: var(--color-secondary); font-size: 12px; font-weight: 500; cursor: pointer; }

.export-toast { margin: 0; padding: 10px 14px; border-radius: 10px; background: var(--color-success-bg); border: 1px solid var(--color-success-border); color: var(--color-success); font-size: 13px; font-weight: 500; }
.compare-empty-state { padding: 36px 24px; text-align: center; background: var(--color-surface); border: 1px dashed var(--color-border-strong); border-radius: 16px; display: grid; justify-items: center; gap: 8px; }
.compare-empty-state h2 { margin: 0; font-size: 16px; color: var(--color-text); }
.compare-empty-state p { margin: 0 0 6px; font-size: 13px; color: var(--color-secondary); }

.model-cards-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); gap: 14px; }
.model-summary-card { padding: 14px 16px; background: var(--color-surface); border: 1px solid var(--color-border); border-radius: 14px; display: flex; flex-direction: column; gap: 10px; }
.model-card-top { display: flex; justify-content: space-between; align-items: center; }
.model-brand { font-size: 12px; font-weight: 600; color: var(--color-secondary); }
.model-remove-btn { width: 24px; height: 24px; border: 1px solid var(--color-border); border-radius: 6px; background: var(--color-surface-subtle); color: var(--color-secondary); cursor: pointer; font-size: 14px; line-height: 1; }
.model-remove-btn:hover { border-color: var(--color-danger-border); background: var(--color-danger-bg); color: var(--color-danger); }
.model-link { display: flex; flex-direction: column; gap: 4px; text-decoration: none; color: var(--color-text); }
.model-link strong { font-size: 15px; line-height: 1.35; }
.model-link:hover strong { color: var(--color-primary); }
.model-link code { align-self: flex-start; padding: 2px 7px; border-radius: 5px; background: var(--color-surface-subtle); color: var(--color-secondary); font-size: 11.5px; }
.model-meta-strip { display: flex; flex-wrap: wrap; gap: 8px; font-size: 11.5px; color: var(--color-secondary); font-variant-numeric: tabular-nums; }
.model-progress { height: 4px; border-radius: 999px; background: var(--color-border); overflow: hidden; }
.model-progress span { display: block; height: 100%; background: linear-gradient(90deg, var(--color-primary), var(--color-success)); }
.model-card-foot { margin-top: auto; padding-top: 6px; border-top: 1px solid var(--color-surface-subtle); }

.compare-card { padding: 20px; background: var(--color-surface); border: 1px solid var(--color-border); border-radius: 14px; display: grid; gap: 14px; }
.card-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; gap: 10px; }
.card-head h2 { margin: 0; font-size: 16px; font-weight: 700; color: var(--color-text); }
.card-sub { margin: 4px 0 0; font-size: 12.5px; color: var(--color-secondary); }
.mode-badge { padding: 3px 9px; border-radius: 999px; font-size: 11.5px; font-weight: 600; background: var(--color-surface-subtle); color: var(--color-secondary); }
.mode-badge.is-info { background: var(--color-selected); color: var(--color-primary-hover); border: 1px solid var(--color-primary-border); }
.mode-badge.is-warn { background: var(--color-warning-bg); color: var(--color-warning); border: 1px solid var(--color-warning-border); }
.mode-badge.is-ok { background: var(--color-success-bg); color: var(--color-success); border: 1px solid var(--color-success-border); }

.quick-pills { display: flex; flex-wrap: wrap; gap: 8px; }
.quick-pill { padding: 6px 11px; border: 1px solid var(--color-border); border-radius: 999px; background: var(--color-surface-subtle); color: var(--color-secondary); font-size: 12px; cursor: pointer; }
.quick-pill:hover:not(:disabled) { border-color: var(--color-primary-border); background: var(--color-selected); color: var(--color-primary-hover); }
.ai-form { display: flex; gap: 10px; flex-wrap: wrap; }
.ai-form input { flex: 1 1 280px; min-width: 0; height: 40px; padding: 0 12px; border: 1px solid var(--color-border-strong); border-radius: 9px; font-size: 13.5px; color: var(--color-text); }
.ai-form input:focus { outline: none; border-color: var(--color-primary); box-shadow: 0 0 0 3px color-mix(in srgb, var(--color-primary) 14%, transparent); }
.ai-error { margin: 0; padding: 10px 12px; border-radius: 9px; background: var(--color-danger-bg); border: 1px solid var(--color-danger-border); color: var(--color-danger); font-size: 13px; }
.ai-result { display: grid; gap: 12px; }
.insight-box { padding: 14px 16px; border-left: 4px solid var(--color-primary-hover); border-radius: 0 10px 10px 0; background: linear-gradient(90deg, var(--color-selected) 0%, var(--color-surface-subtle) 100%); }
.insight-eyebrow { display: block; font-size: 11px; font-weight: 700; color: var(--color-primary-hover); margin-bottom: 4px; }
.insight-text { margin: 0; font-size: 13.5px; line-height: 1.65; color: var(--color-text); }
.diff-cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 240px), 1fr)); gap: 10px; }
.diff-card-item { padding: 12px 14px; border: 1px solid var(--color-border); border-radius: 10px; background: var(--color-surface-subtle); }
.diff-card-item strong { display: block; font-size: 13px; color: var(--color-text); margin-bottom: 4px; }
.diff-card-item p { margin: 0; font-size: 12.5px; color: var(--color-secondary); line-height: 1.55; }
.gaps-box { padding: 12px 14px; border-radius: 10px; background: var(--color-warning-bg); border: 1px solid var(--color-warning-border); color: var(--color-warning); font-size: 12.5px; }
.gaps-box ul { margin: 6px 0 0; padding-left: 18px; display: grid; gap: 4px; }
.citations-bar { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.citations-label { font-size: 12px; color: var(--color-secondary); }
.citation-pill { padding: 2px 8px; border-radius: 6px; background: var(--color-surface-subtle); color: var(--color-secondary); font-size: 11.5px; }
.disclaimer-note { margin: 0; font-size: 12px; color: var(--color-secondary); }

.compare-table-panel { background: var(--color-surface); border: 1px solid var(--color-border); border-radius: 14px; overflow: hidden; }
.table-head-bar { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; padding: 14px 18px; background: var(--color-surface-subtle); border-bottom: 1px solid var(--color-border); }
.table-head-left, .table-head-right { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.table-title { font-size: 15px; color: var(--color-text); }
.diff-toggle-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 600;
  background: var(--color-selected);
  color: var(--color-primary-hover);
  border: 1px solid var(--color-primary-border);
  cursor: pointer;
  user-select: none;
}
.diff-toggle-chip input {
  accent-color: var(--color-primary);
  margin: 0;
}
.filter-seg { display: inline-flex; border: 1px solid var(--color-border-strong); border-radius: 8px; overflow: visible; background: var(--color-surface); }
.filter-seg button { border: 0; background: transparent; padding: 5px 10px; font-size: 12px; color: var(--color-secondary); cursor: pointer; font-variant-numeric: tabular-nums; transition: background-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile); }
.filter-seg button:first-child { border-radius: 7px 0 0 7px; }
.filter-seg button:last-child { border-radius: 0 7px 7px 0; }
.filter-seg button.active { background: var(--color-primary-hover); color: var(--color-on-primary); font-weight: 600; }

.compare-table-wrap { overflow: auto; max-height: 72vh; }
.compare-table { width: 100%; border-collapse: separate; border-spacing: 0; font-size: 13px; }
.compare-table th, .compare-table td { padding: 13px 16px; border-bottom: 1px solid var(--color-border); text-align: left; vertical-align: top; }
.compare-table thead th { position: sticky; top: 0; z-index: 2; background: var(--color-surface); border-bottom: 2px solid var(--color-border-strong); transition: padding 0.2s var(--ease-panel), background-color 0.2s var(--ease-panel), box-shadow 0.2s var(--ease-panel); }
.compare-table thead th.sticky-corner { left: 0; z-index: 3; background: var(--color-surface-subtle); border-right: 1px solid var(--color-border); box-shadow: 4px 0 12px -6px color-mix(in srgb, var(--color-shadow) 14%, transparent); }
.compare-table tbody th.sticky-col { position: sticky; left: 0; z-index: 1; width: 196px; background: var(--color-surface-subtle); border-right: 1px solid var(--color-border); font-weight: 600; color: var(--color-secondary); box-shadow: 4px 0 12px -6px color-mix(in srgb, var(--color-shadow) 14%, transparent); }
.th-sku-head { display: flex; align-items: center; gap: 10px; min-width: 0; }
.th-thumb {
  flex: none;
  width: 0;
  height: 28px;
  border-radius: 7px;
  overflow: hidden;
  border: 1px solid transparent;
  background: var(--color-surface-subtle);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  opacity: 0;
  transform: scale(0.85);
  transition: width 0.2s var(--ease-panel), opacity 0.2s var(--ease-panel), transform 0.2s var(--ease-panel), border-color 0.2s var(--ease-panel);
}
.th-thumb img { width: 100%; height: 100%; object-fit: cover; display: block; }
.th-thumb-fallback { font-size: 11px; font-weight: 700; color: var(--color-primary); }
.th-sku-text { min-width: 0; flex: 1; }
.th-name { font-size: 13.5px; font-weight: 700; color: var(--color-text); transition: font-size 0.2s var(--ease-panel); }
.th-meta { font-size: 11.5px; color: var(--color-secondary); margin-top: 3px; max-height: 24px; opacity: 1; overflow: hidden; transition: max-height 0.2s var(--ease-panel), opacity 0.16s var(--ease-panel), margin-top 0.2s var(--ease-panel); }
.th-meta code { background: var(--color-surface-subtle); padding: 1px 5px; border-radius: 4px; color: var(--color-secondary); }
.compare-table-wrap.is-compact-head .compare-table thead th {
  padding-block: 8px;
  background: var(--color-surface-glass);
  backdrop-filter: blur(10px);
  box-shadow: 0 6px 14px -10px color-mix(in srgb, var(--color-shadow) 26%, transparent);
}
.compare-table-wrap.is-compact-head .th-thumb {
  width: 28px;
  opacity: 1;
  transform: scale(1);
  border-color: var(--color-border);
}
.compare-table-wrap.is-compact-head .th-name {
  font-size: 12.5px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.compare-table-wrap.is-compact-head .th-meta {
  max-height: 0;
  opacity: 0;
  margin-top: 0;
}
.row-label-wrap { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; }
.row-badge { padding: 1px 6px; border-radius: 999px; font-size: 10.5px; font-weight: 600; }
.row-badge.is-diff { background: var(--color-selected); color: var(--color-primary-hover); }
.row-badge.is-gap { background: var(--color-warning-bg); color: var(--color-warning); }
.compare-table-wrap.is-highlight-diff .compare-table tbody tr.is-diff th,
.compare-table-wrap.is-highlight-diff .compare-table tbody tr.is-diff td {
  background: color-mix(in srgb, var(--color-selected) 88%, var(--color-primary) 12%);
}
.compare-table-wrap.is-highlight-diff .compare-table tbody tr.is-diff td .cell-val:not(.is-unknown) {
  color: var(--color-primary-hover);
  font-weight: 700;
}
.compare-table-wrap.is-highlight-diff .compare-table tbody tr.is-diff th.sticky-col {
  box-shadow: inset 4px 0 0 var(--color-primary), 4px 0 12px -6px color-mix(in srgb, var(--color-shadow) 14%, transparent);
}
.compare-table-wrap.is-highlight-diff .compare-table tbody tr:not(.is-diff):not(.is-gap) {
  opacity: 0.86;
}
.compare-table-wrap.is-highlight-diff .compare-table tbody tr:not(.is-diff):not(.is-gap):hover {
  opacity: 1;
}
.compare-table tbody tr.is-gap th, .compare-table tbody tr.is-gap td { background: var(--color-warning-bg); }
.cell-val { font-weight: 600; color: var(--color-text); font-variant-numeric: tabular-nums; margin-bottom: 4px; }
.cell-val.is-unknown { color: var(--color-secondary); font-weight: 400; }
.source-details summary { display: inline-flex; align-items: center; gap: 5px; font-size: 11.5px; font-weight: 600; color: var(--color-primary); cursor: pointer; list-style: none; }
.source-details summary small { padding: 0 5px; border-radius: 4px; background: var(--color-selected); font-variant-numeric: tabular-nums; }
.source-popover-body { margin-top: 6px; padding: 10px 12px; border-radius: var(--radius-control); background: var(--color-surface-elevated); border: 1px solid var(--color-border-strong); box-shadow: var(--shadow-card), var(--rim-light); font-size: 12px; display: grid; gap: 6px; animation: result-block-enter var(--duration-micro) var(--ease-panel); }
.source-doc-title { margin: 0; font-weight: 600; color: var(--color-secondary); }
.source-popover-body blockquote { margin: 0; padding: 6px 8px; border-left: 3px solid var(--color-warning); background: var(--color-warning-bg); color: var(--color-secondary); line-height: 1.5; }
.source-popover-body a { font-weight: 600; color: var(--color-primary); text-decoration: none; }
.no-source { font-size: 11.5px; color: var(--color-secondary); }
.compare-empty-note { margin: 0; padding: 18px; font-size: 13px; color: var(--color-secondary); text-align: center; }
.compare-scroll-hint { margin: 8px 14px 0; font-size: 12px; color: var(--color-secondary); }

.metrics-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 220px), 1fr)); gap: 12px; }
.metric-tile { padding: 14px 16px; border: 1px solid var(--color-border); border-radius: 12px; background: var(--color-surface-subtle); display: grid; gap: 10px; }
.metric-top { display: flex; justify-content: space-between; align-items: center; gap: 8px; font-size: 13px; color: var(--color-text); }
.metric-nums { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin: 0; }
.metric-nums dt { font-size: 11.5px; color: var(--color-secondary); }
.metric-nums dd { margin: 2px 0 0; font-size: 22px; font-weight: 700; color: var(--color-primary-hover); font-variant-numeric: tabular-nums; }
.metric-note { margin: 0; font-size: 12.5px; color: var(--color-secondary); line-height: 1.5; }

.compare-tags-panel { background: var(--color-surface); border: 1px solid var(--color-border); border-radius: 14px; padding: 14px 18px; display: grid; gap: 10px; }
.tags-panel-head { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; flex-wrap: wrap; border-bottom: 1px solid var(--color-surface-subtle); padding-bottom: 8px; }
.tags-panel-head strong { font-size: 14px; color: var(--color-text); }
.tags-panel-sub { font-size: 12px; color: var(--color-secondary); }
.tags-row { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; font-size: 12.5px; }
.tags-row-label { min-width: 120px; font-weight: 600; color: var(--color-secondary); }
.tags-pill-list { display: flex; flex-wrap: wrap; gap: 6px; }
.cmp-tag-pill { padding: 2px 9px; border-radius: 999px; font-size: 11.5px; font-weight: 600; border: 1px solid var(--color-border); background: var(--color-surface-subtle); color: var(--color-secondary); }
.cmp-tag-pill.is-feature { background: var(--color-selected); border-color: var(--color-primary-border); color: var(--color-primary-hover); }
.cmp-tag-pill.is-scene { background: var(--color-success-bg); border-color: var(--color-success-border); color: var(--color-success); }
.cmp-tag-pill.is-accessory { background: var(--color-warning-bg); border-color: var(--color-warning-border); color: var(--color-warning); }
.tags-none { font-size: 12px; color: var(--color-secondary); }

/* Elastic collapse + FLIP smooth reorder on compare item removal */
.model-cards-grid { position: relative; }
.model-summary-card,
.single-item-card {
  transition: transform 0.24s cubic-bezier(0.22, 1, 0.36, 1), opacity 0.2s ease, filter 0.2s ease, box-shadow 0.2s ease;
  will-change: transform, opacity;
}
.model-summary-card.is-removing-card,
.single-item-card.is-removing-card {
  opacity: 0;
  transform: scale(0.9) translateY(-6px);
  filter: blur(1.5px);
  pointer-events: none;
}
.compare-table th.is-removing-col,
.compare-table td.is-removing-col {
  opacity: 0;
  transform: scaleX(0.92);
  transform-origin: center top;
  transition: opacity 0.2s ease, transform 0.22s cubic-bezier(0.22, 1, 0.36, 1);
}
.cmp-flip-move {
  transition: transform 0.34s cubic-bezier(0.22, 1, 0.36, 1);
}
.cmp-flip-enter-active {
  transition: opacity 0.24s cubic-bezier(0.16, 1, 0.3, 1), transform 0.28s cubic-bezier(0.16, 1, 0.3, 1);
}
.cmp-flip-leave-active {
  position: absolute;
  pointer-events: none;
  transition: opacity 0.2s ease, transform 0.24s cubic-bezier(0.55, 0, 1, 0.45);
}
.cmp-flip-enter-from,
.cmp-flip-leave-to {
  opacity: 0;
  transform: scale(0.9) translateY(-6px);
}
.cmp-stage-enter-active,
.cmp-stage-leave-active {
  transition: opacity 0.22s cubic-bezier(0.16, 1, 0.3, 1), transform 0.26s cubic-bezier(0.16, 1, 0.3, 1);
}
.cmp-stage-enter-from {
  opacity: 0;
  transform: translateY(8px) scale(0.985);
}
.cmp-stage-leave-to {
  opacity: 0;
  transform: translateY(-6px) scale(0.985);
}
@media (prefers-reduced-motion: reduce) {
  .model-summary-card,
  .single-item-card,
  .cmp-flip-move,
  .cmp-flip-enter-active,
  .cmp-flip-leave-active,
  .cmp-stage-enter-active,
  .cmp-stage-leave-active {
    transition: none;
  }
}
</style>
