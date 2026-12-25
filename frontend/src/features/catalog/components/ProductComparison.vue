<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useCatalogRead } from '../useCatalogRead'
import { readSelectionDetails } from '../selection-export'
import { compareSpecifications } from '../comparison'
import { comparisonHref, selection } from '../selection-store'
import { catalogClient, type ComparisonAnalysis } from '../../../services/catalog'
import { createSession, navigate, prepare } from '../../../platform'
import SelectionButtons from './SelectionButtons.vue'
import RequirementComparison from './RequirementComparison.vue'

const props = defineProps<{ ids: string[] }>()
const onlyDifferences = ref(false)
const scenario = ref('')
const analyzing = ref(false)
const analysisError = ref('')
const analysis = ref<ComparisonAnalysis | null>(null)
const exportDone = ref(false)
const exportNotice = ref('')
let exportTimer: number | undefined

const quickScenarios = [
  '工业现场连续运行，优先关注核心性能与稳定性差异',
  '预算敏感且便于维护，需要梳理关键差异与缺失参数风险',
  '对比各型号已发布资料的差异点，列出需要人工复核的缺口',
]

const read = useCatalogRead(signal => readSelectionDetails(props.ids, signal), () => props.ids.length >= 2 ? props.ids.join(',') : null)
const metricsRead = useCatalogRead(
  signal => catalogClient.comparisonMetrics(props.ids, signal),
  () => props.ids.length >= 2 ? `metrics:${props.ids.join(',')}` : null,
)
const comparison = computed(() => compareSpecifications(read.data.value ?? []))
const rows = computed(() => comparison.value.rows.filter(row => !onlyDifferences.value || row.status !== 'same'))
const diffStats = computed(() => {
  const total = comparison.value.rows.length
  const diff = comparison.value.rows.filter(row => row.status !== 'same').length
  const pct = total ? Math.round((diff / total) * 100) : 0
  return { total, diff, pct }
})

watch(() => props.ids.join(','), () => {
  analysis.value = null
  analysisError.value = ''
  exportNotice.value = ''
  exportDone.value = false
})

function remove(id: string) {
  const ids = props.ids.filter(value => value !== id)
  selection.compareIds = ids
  window.location.hash = comparisonHref(ids).slice(1)
}

async function runAnalysis(customScenario?: string) {
  const text = (customScenario ?? scenario.value).trim()
  if (!text || analyzing.value || props.ids.length < 2) return
  scenario.value = text
  analyzing.value = true
  analysisError.value = ''
  try {
    analysis.value = await catalogClient.analyzeComparison(props.ids, text)
  } catch (failure) {
    analysisError.value = failure instanceof Error ? failure.message : '受控选型解读请求未完成，请稍后重试。'
  } finally {
    analyzing.value = false
  }
}

function sendToWorkbench() {
  if (!read.data.value?.length) return
  const modelList = read.data.value.map(item => `${item.brand} ${item.model_code}`).join('、')
  const diffLabels = comparison.value.rows.filter(r => r.status === 'different').slice(0, 5).map(r => r.label).join('、')
  const prompt = scenario.value.trim()
    ? `请结合已发布手册，针对场景「${scenario.value.trim()}」对比分析型号 ${modelList}${diffLabels ? `（重点差异项：${diffLabels}）` : ''}，并标注来源页码。`
    : `请结合已发布手册，帮我对比分析型号 ${modelList}${diffLabels ? `（重点差异项：${diffLabels}）` : ''} 的适用场景与注意事项，并标注来源页码。`
  createSession()
  prepare('auto', prompt)
  navigate('/workspace')
}

function exportMarkdown() {
  if (!read.data.value?.length) return
  const models = read.data.value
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
    exportDone.value = true
    window.clearTimeout(exportTimer)
    exportTimer = window.setTimeout(() => { exportDone.value = false }, 1600)
  } finally {
    link.remove()
    window.setTimeout(() => URL.revokeObjectURL(url), 1000)
  }
}

onBeforeUnmount(() => window.clearTimeout(exportTimer))
</script>

<template>
  <div class="compare-page">
    <header class="view-header">
      <div>
        <span class="cmp-eyebrow">SPECIFICATION COMPARISON · GROUNDED RAG</span>
        <h1>可信选型决策台 · 规格对比</h1>
        <p class="view-subtitle">确定性规格底座 + 受控 RAG 手册解读 + 只读经营参考 · 最多 4 个同类型号</p>
      </div>
      <div class="inline-actions">
        <button v-if="read.data.value?.length && !comparison.reason" class="cmp-btn cmp-btn-primary" type="button" @click="sendToWorkbench">
          带入 AI 工作台追问
        </button>
        <button
          v-if="read.data.value?.length && !comparison.reason"
          :class="['cmp-btn', { 'cmp-btn-success': exportDone }]"
          type="button"
          @click="exportMarkdown"
        >
          {{ exportDone ? '已导出对比单 (.md) ✓' : '导出对比单 (.md)' }}
        </button>
        <a class="cmp-btn" href="#/catalog/selection">前往选型清单 →</a>
        <a class="cmp-btn" href="#/catalog">返回目录</a>
      </div>
    </header>

    <p v-if="exportNotice" class="muted-small" role="status">{{ exportNotice }}</p>

    <section v-if="ids.length < 2" class="cmp-panel state-panel">
      <h2>还需要同类型号</h2>
      <p>请选择 2 至 4 条同类目录记录；不会用占位商品补齐。</p>
      <a class="cmp-btn" href="#/catalog">返回目录</a>
    </section>

    <div v-else-if="read.loading.value" class="cmp-panel state-panel" role="status" aria-label="正在并行读取所选型号">
      <div class="loading-head"><span class="spinner" aria-hidden="true"></span> 正在并行读取所选型号规格与资料…</div>
      <div class="skeleton-line" style="width: 72%"></div>
      <div class="skeleton-line" style="width: 48%"></div>
    </div>

    <section v-else-if="read.error.value" class="cmp-panel state-panel state-danger" role="alert">
      <h2>对比资料暂不可读取</h2>
      <p>{{ read.error.value.message }}</p>
      <button type="button" class="cmp-btn" @click="read.refresh">重新读取</button>
    </section>

    <template v-else-if="read.data.value">
      <section v-if="comparison.reason" class="cmp-panel state-panel state-warning">
        <h2>暂不能生成规格对比</h2>
        <p>{{ comparison.reason }}</p>
      </section>

      <!-- Selected Models Card Grid -->
      <section class="compare-models-grid" aria-label="已选对比型号">
        <article v-for="item in read.data.value" :key="item.sku_id" class="cmp-panel compare-model-card">
          <div class="model-card-top">
            <span class="cmp-badge info">{{ item.brand }}</span>
            <span class="mono muted-small">目录版本 v{{ item.catalog_version }} · {{ item.document_count }} 份资料</span>
          </div>
          <div class="model-card-main">
            <a class="model-name-link" :href="`#/catalog/sku/${item.sku_id}`">{{ item.name }}</a>
            <div class="mono muted-small">{{ item.model_code }}</div>
          </div>
          <div class="model-card-foot">
            <SelectionButtons :sku-id="item.sku_id" />
            <button type="button" class="cmp-btn cmp-btn-sm" @click="remove(item.sku_id)">移出对比</button>
          </div>
        </article>
      </section>

      <!-- Controlled AI Scenario Analysis Card -->
      <section v-if="!comparison.reason && comparison.rows.length" class="cmp-panel ai-card" aria-labelledby="compare-ai-heading">
        <div class="ai-card-head">
          <div>
            <h2 id="compare-ai-heading">受控 AI 场景选型解读</h2>
            <p class="muted-small">严格基于下方确定性差异项与已发布手册证据作答；缺失参数显式提示、绝不编造。</p>
          </div>
          <span v-if="analysis" :class="['cmp-badge', analysis.mode === 'grounded_llm' ? 'info' : 'warning']">
            {{ analysis.mode === 'grounded_llm' ? 'RAG 溯源解读' : analysis.mode === 'deterministic_fallback' ? '确定性摘要兜底' : '无可用对齐项' }}
          </span>
          <span v-else class="cmp-badge info">RAG 溯源解读</span>
        </div>

        <div class="quick-pills">
          <button v-for="item in quickScenarios" :key="item" type="button" class="quick-pill" :disabled="analyzing" @click="runAnalysis(item)">
            {{ item }}
          </button>
        </div>

        <form class="ai-form" @submit.prevent="runAnalysis()">
          <div class="input-box">
            <input
              v-model="scenario"
              type="text"
              maxlength="500"
              :disabled="analyzing"
              placeholder="输入使用场景或关注重点，例如：户外低温连续工作，优先看防护等级与功耗…"
              aria-label="选型使用场景"
            />
          </div>
          <button class="cmp-btn cmp-btn-primary" type="submit" :disabled="analyzing || scenario.trim().length < 2">
            <span v-if="analyzing" class="spinner" aria-hidden="true"></span>
            <span>{{ analyzing ? '正在基于手册解读…' : '生成受控解读' }}</span>
          </button>
        </form>

        <div v-if="analyzing" class="ai-skeleton" role="status">
          <div class="loading-head"><span class="spinner" aria-hidden="true"></span> 正在检索已发布手册并对齐差异项…</div>
          <div class="skeleton-line" style="width: 88%"></div>
          <div class="skeleton-line" style="width: 64%"></div>
        </div>

        <p v-if="analysisError" class="ai-error" role="alert">{{ analysisError }}</p>

        <div v-if="analysis && !analyzing" class="ai-result">
          <div class="insight-banner">
            <span class="insight-eyebrow">场景选型结论</span>
            <p class="insight-text">{{ analysis.summary }}</p>
          </div>

          <div v-if="analysis.key_differences.length" class="diff-cards-grid">
            <article v-for="(item, idx) in analysis.key_differences" :key="idx" class="diff-card">
              <strong>{{ item.spec }}</strong>
              <p>{{ item.explanation }}</p>
            </article>
          </div>

          <div v-if="analysis.missing_gaps.length" class="gaps-box">
            <strong>资料缺口与待核对项（模型未作推断）</strong>
            <ul>
              <li v-for="(gap, idx) in analysis.missing_gaps" :key="idx">{{ gap }}</li>
            </ul>
          </div>

          <div v-if="analysis.citations.length" class="citations-row">
            <span class="muted-small">溯源依据：</span>
            <span v-for="(c, idx) in analysis.citations" :key="idx" class="cmp-badge">
              {{ c.model_code }} · {{ c.source_title }}<template v-if="c.page_start"> P.{{ c.page_start }}<template v-if="c.page_end && c.page_end !== c.page_start">–{{ c.page_end }}</template></template>
            </span>
          </div>

          <p class="muted-small">{{ analysis.disclaimer }}</p>
        </div>
      </section>

      <RequirementComparison :models="read.data.value" />

      <!-- Deterministic Spec Comparison Matrix -->
      <section v-if="comparison.rows.length" class="cmp-panel matrix-panel" aria-label="商品横向规格对比">
        <div class="matrix-head">
          <div class="matrix-head-left">
            <strong>横向规格参数对比（{{ rows.length }} / {{ comparison.rows.length }} 项）</strong>
            <span class="cmp-badge info">差异项蓝底高亮</span>
            <div class="diff-meter">
              <span>差异占比 <strong class="mono">{{ diffStats.pct }}%</strong></span>
              <div class="progress-track"><div class="progress-fill" :style="{ width: `${diffStats.pct}%` }"></div></div>
            </div>
          </div>
          <div class="matrix-head-right">
            <label class="switch-label">
              <input v-model="onlyDifferences" type="checkbox" />
              <span>仅显示差异项</span>
            </label>
            <button type="button" class="cmp-btn cmp-btn-sm" @click="read.refresh">刷新目录</button>
          </div>
        </div>

        <div class="matrix-scroll" role="region" aria-label="商品规格对比表，可横向滚动" tabindex="0">
          <table class="matrix-table">
            <caption class="sr-only">仅使用厂商资料整理的同类规格，不给出优劣或兼容性保证</caption>
            <thead>
              <tr>
                <th scope="col">规格项</th>
                <th v-for="item in read.data.value" :key="item.sku_id" scope="col">
                  <div class="th-name">{{ item.name }}</div>
                  <div class="th-meta mono">{{ item.brand }} · {{ item.model_code }}</div>
                </th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in rows" :key="row.id" :class="{ 'is-diff': row.status === 'different', 'is-partial': !row.isCommon }">
                <th scope="row">
                  <div class="row-label-cell">
                    <span>{{ row.label }}</span>
                    <span v-if="row.isCommon && row.status === 'different'" class="cmp-badge info sm">共同 · 差异</span>
                    <span v-else-if="row.isCommon && row.status === 'same'" class="cmp-badge success sm">共同 · 一致</span>
                    <span v-else-if="!row.isCommon" class="cmp-badge warning sm">部分拥有</span>
                    <span v-else class="cmp-badge sm">{{ row.statusLabel }}</span>
                  </div>
                </th>
                <td v-for="(value, index) in row.values" :key="index" :class="{ 'is-missing-cell': value.missing }">
                  <template v-if="value.missing">
                    <span class="missing-attr-hint">{{ value.text }}</span>
                  </template>
                  <template v-else>
                    <div class="cell-val">{{ value.text }}</div>
                    <details v-if="value.spec?.source_title" class="excerpt-fold">
                      <summary>资料依据 · {{ value.spec.source_title }}<template v-if="value.spec.page_start"> P.{{ value.spec.page_start }}<template v-if="value.spec.page_end && value.spec.page_end !== value.spec.page_start">–{{ value.spec.page_end }}</template></template></summary>
                      <blockquote>{{ value.spec.source_excerpt }}</blockquote>
                      <a v-if="value.spec.source_url" :href="value.spec.source_url" target="_blank" rel="noopener noreferrer">厂商出处 ↗</a>
                    </details>
                    <small v-else class="muted-small">AI 属性抽取</small>
                  </template>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-if="!rows.length" class="matrix-empty-note">当前没有不同或未确认的规格；这不代表产品完全等同或可以互换。</p>
      </section>

      <!-- Real Business Metrics Reference -->
      <section v-if="!comparison.reason" class="cmp-panel ai-card" aria-labelledby="compare-metrics-heading">
        <div class="ai-card-head">
          <div>
            <h2 id="compare-metrics-heading">真实经营表现参考（只读数仓 · 非金额汇总）</h2>
            <p class="muted-small">{{ metricsRead.data.value?.scope_note ?? '仅展示非金额类脱敏汇总；无历史记录时明确显示暂无样本，不补零。' }}</p>
          </div>
          <span class="cmp-badge">近 90 天口径</span>
        </div>
        <p v-if="metricsRead.loading.value" class="muted-small" role="status">正在读取只读经营参考…</p>
        <div v-else-if="metricsRead.data.value" class="metrics-grid">
          <article v-for="item in metricsRead.data.value.items" :key="item.sku_id" class="metric-tile">
            <div class="metric-tile-top">
              <strong>{{ item.brand }} {{ item.model_code }}</strong>
              <span :class="['cmp-badge', item.sample_available ? 'success' : '']">{{ item.sample_available ? '有样本' : '暂无样本' }}</span>
            </div>
            <dl v-if="item.sample_available" class="metric-nums">
              <div><dt>关联订单笔数</dt><dd class="mono">{{ item.order_count }}</dd></div>
              <div><dt>累计件数</dt><dd class="mono">{{ item.total_quantity }}</dd></div>
            </dl>
            <p v-else class="muted-small">{{ item.note }}</p>
          </article>
        </div>
      </section>
    </template>
  </div>
</template>

<style scoped>
.compare-page {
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
.cmp-eyebrow {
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

.cmp-panel {
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 12px;
  box-shadow: none;
}

.cmp-btn {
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
  transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease, transform 90ms ease;
}
.cmp-btn:hover:not(:disabled) {
  background: #f8fafc;
  border-color: #94a3b8;
}
.cmp-btn:active:not(:disabled) {
  transform: scale(0.98);
}
.cmp-btn:disabled {
  opacity: 0.48;
  cursor: not-allowed;
}
.cmp-btn-primary {
  background: #2563eb;
  border-color: #2563eb;
  color: #ffffff;
  font-weight: 600;
}
.cmp-btn-primary:hover:not(:disabled) {
  background: #1d4ed8;
  border-color: #1d4ed8;
}
.cmp-btn-success {
  background: #f0fdf4;
  border-color: #bbf7d0;
  color: #15803d;
  font-weight: 600;
}
.cmp-btn-sm {
  height: 29px;
  padding: 0 10px;
  font-size: 12px;
}

.cmp-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  border: 1px solid rgba(15, 23, 42, 0.09);
  background: #f1f5f9;
  color: #475569;
  white-space: nowrap;
}
.cmp-badge.sm { font-size: 11px; padding: 1px 7px; }
.cmp-badge.info { background: #eff6ff; color: #1d4ed8; border-color: #bfdbfe; }
.cmp-badge.success { background: #f0fdf4; color: #15803d; border-color: #bbf7d0; }
.cmp-badge.warning { background: #fffbeb; color: #92400e; border-color: #fde68a; }

.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-variant-numeric: tabular-nums;
}
.muted-small {
  margin: 0;
  font-size: 12px;
  color: #64748b;
}

.state-panel {
  padding: 28px 24px;
  text-align: center;
  display: grid;
  gap: 10px;
  justify-items: center;
}
.state-panel h2 { margin: 0; font-size: 16px; color: #0f172a; }
.state-panel p { margin: 0; font-size: 13px; color: #64748b; }
.state-danger { background: #fef2f2; border-color: #fecaca; }
.state-danger h2, .state-danger p { color: #b91c1c; }
.state-warning { background: #fffbeb; border-color: #fde68a; }
.state-warning h2, .state-warning p { color: #92400e; }

/* Selected Models Grid */
.compare-models-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 12px;
}
.compare-model-card {
  padding: 16px 18px;
  display: grid;
  gap: 10px;
  transition: border-color 150ms ease;
}
.compare-model-card:hover {
  border-color: #bfdbfe;
}
.model-card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.model-card-main {
  display: grid;
  gap: 3px;
}
.model-name-link {
  font-size: 15px;
  font-weight: 700;
  color: #0f172a;
  text-decoration: none;
}
.model-name-link:hover {
  color: #2563eb;
}
.model-card-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-top: 8px;
  border-top: 1px solid rgba(15, 23, 42, 0.09);
  flex-wrap: wrap;
}

/* Controlled AI Card */
.ai-card {
  padding: 18px 20px;
  display: grid;
  gap: 14px;
}
.ai-card-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.ai-card-head h2 {
  margin: 0;
  font-size: 15.5px;
  font-weight: 700;
  color: #0f172a;
}
.quick-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.quick-pill {
  padding: 6px 12px;
  border-radius: 999px;
  border: 1px solid #cbd5e1;
  background: #f8fafc;
  color: #475569;
  font-size: 12px;
  cursor: pointer;
  transition: all 140ms ease;
}
.quick-pill:hover:not(:disabled) {
  border-color: #2563eb;
  color: #1d4ed8;
  background: #eff6ff;
}
.quick-pill:disabled { opacity: 0.45; cursor: not-allowed; }

.ai-form {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
}
.input-box {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: 1;
  min-width: 260px;
  height: 38px;
  padding: 0 12px;
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  transition: border-color 150ms ease, box-shadow 150ms ease;
}
.input-box:focus-within {
  border-color: #2563eb;
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12);
}
.input-box input {
  width: 100%;
  min-width: 0;
  border: 0;
  outline: none;
  box-shadow: none;
  background: transparent;
  font-size: 13px;
  color: #0f172a;
}
.input-box input:focus,
.input-box input:focus-visible {
  border: 0;
  outline: none;
  box-shadow: none;
}

.ai-skeleton {
  display: grid;
  gap: 8px;
}
.loading-head {
  font-size: 12.5px;
  color: #1d4ed8;
  font-weight: 600;
  display: flex;
  align-items: center;
  gap: 8px;
}
.ai-error {
  margin: 0;
  padding: 10px 12px;
  border-radius: 8px;
  background: #fef2f2;
  border: 1px solid #fecaca;
  color: #b91c1c;
  font-size: 13px;
}
.ai-result {
  display: grid;
  gap: 12px;
}
.insight-banner {
  padding: 13px 16px;
  border-radius: 8px;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  border-left: 4px solid #2563eb;
  display: grid;
  gap: 4px;
}
.insight-eyebrow {
  font-size: 11px;
  font-weight: 700;
  color: #1d4ed8;
  letter-spacing: 0.04em;
}
.insight-text {
  margin: 0;
  font-size: 13px;
  line-height: 1.6;
  color: #0f172a;
}
.diff-cards-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}
.diff-card {
  padding: 12px 14px;
  border-radius: 8px;
  background: #f8fafc;
  border: 1px solid rgba(15, 23, 42, 0.09);
  display: grid;
  gap: 4px;
  font-size: 12.5px;
}
.diff-card strong { color: #0f172a; }
.diff-card p { margin: 0; color: #475569; line-height: 1.5; }

.gaps-box {
  padding: 12px 14px;
  border-radius: 8px;
  background: #fffbeb;
  border: 1px solid #fde68a;
  color: #92400e;
  font-size: 12.5px;
  display: grid;
  gap: 6px;
}
.gaps-box ul { margin: 0; padding-left: 18px; display: grid; gap: 3px; }
.citations-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

/* Spec Matrix Table with Sticky First Column */
.matrix-panel {
  overflow: hidden;
}
.matrix-head {
  padding: 14px 18px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.09);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.matrix-head-left,
.matrix-head-right {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.matrix-head-left > strong {
  font-size: 14.5px;
  color: #0f172a;
}
.diff-meter {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: #64748b;
}
.diff-meter strong { color: #1d4ed8; }
.progress-track {
  width: 76px;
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
.switch-label {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  font-size: 12.5px;
  font-weight: 600;
  color: #0f172a;
  cursor: pointer;
  user-select: none;
}
.switch-label input {
  accent-color: #2563eb;
  width: 15px;
  height: 15px;
}

.matrix-scroll {
  overflow-x: auto;
}
.matrix-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}
.matrix-table th,
.matrix-table td {
  padding: 12px 16px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.09);
  text-align: left;
  vertical-align: top;
}
.matrix-table thead th {
  background: #f1f5f9;
  color: #475569;
  font-size: 12px;
  font-weight: 600;
}
.th-name { color: #0f172a; font-weight: 600; }
.th-meta { font-weight: 400; color: #64748b; margin-top: 2px; font-size: 11.5px; }
.matrix-table tbody th {
  position: sticky;
  left: 0;
  z-index: 2;
  background: #ffffff;
  font-weight: 600;
  color: #0f172a;
  min-width: 170px;
  border-right: 1px solid rgba(15, 23, 42, 0.09);
}
.matrix-table tbody tr.is-diff td { background: #eff6ff; }
.matrix-table tbody tr.is-diff th { background: #e8f1ff; }
.matrix-table tbody tr.is-partial th { background: #f8fafc; }
.matrix-table tbody td.is-missing-cell { background: #fafafa; }
.missing-attr-hint {
  display: inline-block;
  font-size: 12px;
  color: #94a3b8;
  background: #f1f5f9;
  border: 1px dashed #cbd5e1;
  border-radius: 6px;
  padding: 3px 8px;
}
.matrix-table tbody tr:last-child th,
.matrix-table tbody tr:last-child td { border-bottom: 0; }

.row-label-cell {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.cell-val {
  font-weight: 500;
  color: #0f172a;
}
.excerpt-fold {
  margin-top: 6px;
  font-size: 11.5px;
  color: #64748b;
}
.excerpt-fold summary {
  cursor: pointer;
  color: #2563eb;
  font-weight: 500;
}
.excerpt-fold blockquote {
  margin: 6px 0 4px;
  padding: 6px 10px;
  border-left: 2px solid #bfdbfe;
  background: #ffffff;
  border-radius: 0 4px 4px 0;
  color: #475569;
}
.excerpt-fold a {
  color: #2563eb;
  text-decoration: none;
}
.matrix-empty-note {
  margin: 0;
  padding: 14px 18px;
  font-size: 12.5px;
  color: #64748b;
}

/* Metrics Reference */
.metrics-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 220px), 1fr));
  gap: 12px;
}
.metric-tile {
  padding: 14px;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 8px;
  background: #f8fafc;
  display: grid;
  gap: 8px;
}
.metric-tile-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 13px;
  color: #0f172a;
}
.metric-nums {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
  margin: 0;
}
.metric-nums dt { font-size: 11.5px; color: #64748b; }
.metric-nums dd { margin: 2px 0 0; font-size: 20px; font-weight: 700; color: #0f172a; }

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
@keyframes shimmer {
  0% { background-position: -240px 0; }
  100% { background-position: 240px 0; }
}
.skeleton-line {
  height: 14px;
  border-radius: 4px;
  background: linear-gradient(90deg, #f1f5f9 25%, #e2e8f0 50%, #f1f5f9 75%);
  background-size: 480px 100%;
  animation: shimmer 1.15s infinite linear;
}

@media (max-width: 1020px) {
  .diff-cards-grid { grid-template-columns: 1fr; }
}
</style>
