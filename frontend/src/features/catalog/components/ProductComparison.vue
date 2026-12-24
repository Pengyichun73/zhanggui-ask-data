<script setup lang="ts">
import { computed, ref, watch } from 'vue'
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
const exportNotice = ref('')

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

watch(() => props.ids.join(','), () => {
  analysis.value = null
  analysisError.value = ''
  exportNotice.value = ''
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
    `# 可信选型对比单`,
    ``,
    `对比型号：${models.map(m => `${m.brand} ${m.model_code} (${m.sku_id})`).join(' / ')}`,
    ``,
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
  lines.push(`## 确定性规格对比表`, ``)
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
  <div class="view-header">
    <div>
      <h1>可信选型决策台 · 规格对比</h1>
      <p class="view-subtitle">确定性规格底座 + 受控 RAG 手册解读 + 只读经营参考 · 最多 4 个同类型号</p>
    </div>
    <div class="inline-actions wrap">
      <button v-if="read.data.value?.length && !comparison.reason" class="button primary" type="button" @click="sendToWorkbench">带入 AI 工作台追问</button>
      <button v-if="read.data.value?.length && !comparison.reason" class="button secondary" type="button" @click="exportMarkdown">导出对比单 (.md)</button>
      <a class="button secondary" href="#/catalog">返回目录</a>
    </div>
  </div>

  <p v-if="exportNotice" class="muted small" role="status">{{ exportNotice }}</p>

  <section v-if="ids.length < 2" class="catalog-read-state">
    <h2>还需要同类型号</h2>
    <p>请选择 2 至 4 条同类目录记录；不会用占位商品补齐。</p>
    <a class="button secondary" href="#/catalog">返回目录</a>
  </section>
  <div v-else-if="read.loading.value" class="catalog-read-skeleton detail" role="status" aria-label="正在并行读取所选型号"></div>
  <section v-else-if="read.error.value" class="catalog-read-state" role="alert">
    <h2>对比资料暂不可读取</h2>
    <p>{{ read.error.value.message }}</p>
    <button type="button" class="button secondary" @click="read.refresh">重新读取</button>
  </section>
  <template v-else-if="read.data.value">
    <section v-if="comparison.reason" class="catalog-read-state">
      <h2>暂不能生成规格对比</h2>
      <p>{{ comparison.reason }}</p>
    </section>

    <div class="selection-models">
      <article v-for="item in read.data.value" :key="item.sku_id">
        <a :href="`#/catalog/sku/${item.sku_id}`">{{ item.brand }} · {{ item.model_code }}</a>
        <p class="muted small">目录版本 {{ item.catalog_version }} · {{ item.document_count }} 份关联资料</p>
        <SelectionButtons :sku-id="item.sku_id" />
        <button type="button" class="catalog-text-button" @click="remove(item.sku_id)">移出本次对比</button>
      </article>
    </div>

    <section v-if="!comparison.reason && comparison.rows.length" class="panel compare-ai-card" aria-labelledby="compare-ai-heading">
      <div class="compare-ai-head">
        <div>
          <h2 id="compare-ai-heading">受控 AI 场景选型解读</h2>
          <p class="muted small">严格基于下方确定性差异项与已发布手册证据作答；缺失参数显式提示、绝不编造。</p>
        </div>
        <span v-if="analysis" :class="['badge', analysis.mode === 'grounded_llm' ? 'info' : 'warning']">
          {{ analysis.mode === 'grounded_llm' ? 'RAG 溯源解读' : analysis.mode === 'deterministic_fallback' ? '确定性摘要兜底' : '无可用对齐项' }}
        </span>
      </div>

      <div class="compare-quick-pills">
        <button v-for="item in quickScenarios" :key="item" type="button" class="composer-quick-pill" :disabled="analyzing" @click="runAnalysis(item)">{{ item }}</button>
      </div>

      <form class="compare-ai-form" @submit.prevent="runAnalysis()">
        <input v-model="scenario" type="text" maxlength="500" :disabled="analyzing" placeholder="输入使用场景或关注重点，例如：户外低温连续工作，优先看防护等级与功耗…" aria-label="选型使用场景" />
        <button class="button primary" type="submit" :disabled="analyzing || scenario.trim().length < 2">
          {{ analyzing ? '正在基于手册解读…' : '生成受控解读' }}
        </button>
      </form>

      <p v-if="analysisError" class="compare-ai-error" role="alert">{{ analysisError }}</p>

      <div v-if="analysis" class="compare-ai-result">
        <div class="bi-insight-card">
          <span class="bi-insight-eyebrow">场景选型结论</span>
          <p class="bi-insight-text">{{ analysis.summary }}</p>
        </div>

        <div v-if="analysis.key_differences.length" class="compare-diff-cards">
          <article v-for="(item, idx) in analysis.key_differences" :key="idx" class="compare-diff-item">
            <strong>{{ item.spec }}</strong>
            <p>{{ item.explanation }}</p>
          </article>
        </div>

        <div v-if="analysis.missing_gaps.length" class="compare-gaps-box">
          <strong>资料缺口与待核对项（模型未作推断）</strong>
          <ul>
            <li v-for="(gap, idx) in analysis.missing_gaps" :key="idx">{{ gap }}</li>
          </ul>
        </div>

        <div v-if="analysis.citations.length" class="compare-citations">
          <span class="muted small">溯源依据：</span>
          <span v-for="(c, idx) in analysis.citations" :key="idx" class="badge">
            {{ c.model_code }} · {{ c.source_title }}<template v-if="c.page_start"> P.{{ c.page_start }}<template v-if="c.page_end && c.page_end !== c.page_start">–{{ c.page_end }}</template></template>
          </span>
        </div>

        <p class="muted small">{{ analysis.disclaimer }}</p>
      </div>
    </section>

    <RequirementComparison :models="read.data.value" />

    <template v-if="comparison.rows.length">
      <section class="compare-panel" aria-label="商品横向规格对比">
        <div class="compare-head">
          <div class="compare-head-left">
            <a class="compare-back-btn" href="#/catalog">← 返回商品目录</a>
            <strong class="compare-head-title">横向规格参数对比（{{ rows.length }} / {{ comparison.rows.length }} 项）</strong>
            <span class="badge info">差异项蓝底高亮</span>
          </div>
          <div class="compare-head-right">
            <label class="only-diff-toggle">
              <input v-model="onlyDifferences" type="checkbox" />
              <span>仅显示差异项</span>
            </label>
            <button type="button" class="compare-back-btn" @click="read.refresh">刷新目录</button>
          </div>
        </div>
        <div class="compare-table-wrap" role="region" aria-label="商品规格对比表，可横向滚动" tabindex="0">
          <table class="compare-table">
            <caption class="sr-only">仅使用厂商资料整理的同类规格，不给出优劣或兼容性保证</caption>
            <thead>
              <tr>
                <th scope="col">规格项</th>
                <th v-for="item in read.data.value" :key="item.sku_id" scope="col">
                  <div class="th-name">{{ item.name }}</div>
                  <div class="th-meta">{{ item.brand }} · {{ item.model_code }}</div>
                </th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in rows" :key="row.id" :class="{ 'is-diff': row.status !== 'same' }">
                <th scope="row">
                  <span>{{ row.label }}</span>
                  <span v-if="row.status === 'different'" class="badge info diff-pill">差异</span>
                  <span v-else-if="row.status !== 'same'" :class="['comparison-status', row.status]">{{ row.statusLabel }}</span>
                </th>
                <td v-for="(value, index) in row.values" :key="index">
                  <span class="cell-val">{{ value.text }}</span>
                  <details v-if="value.spec?.source_title" class="excerpt-details">
                    <summary>资料依据</summary>
                    <p>{{ value.spec.source_title }}<span v-if="value.spec.page_start"> · PDF 第 {{ value.spec.page_start }}<template v-if="value.spec.page_end && value.spec.page_end !== value.spec.page_start">–{{ value.spec.page_end }}</template> 页</span></p>
                    <blockquote>{{ value.spec.source_excerpt }}</blockquote>
                    <a v-if="value.spec.source_url" :href="value.spec.source_url" target="_blank" rel="noopener noreferrer">厂商出处 ↗</a>
                  </details>
                  <small v-else class="muted">暂无确定来源</small>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-if="!rows.length" class="compare-empty-note">当前没有不同或未确认的规格；这不代表产品完全等同或可以互换。</p>
      </section>
    </template>

    <section v-if="!comparison.reason" class="panel compare-metrics-card" aria-labelledby="compare-metrics-heading">
      <div class="compare-ai-head">
        <div>
          <h2 id="compare-metrics-heading">真实经营表现参考（只读数仓 · 非金额汇总）</h2>
          <p class="muted small">{{ metricsRead.data.value?.scope_note ?? '仅展示非金额类脱敏汇总；无历史记录时明确显示暂无样本，不补零。' }}</p>
        </div>
        <span class="badge">近 90 天口径</span>
      </div>
      <p v-if="metricsRead.loading.value" class="muted small" role="status">正在读取只读经营参考…</p>
      <div v-else-if="metricsRead.data.value" class="compare-metrics-grid">
        <article v-for="item in metricsRead.data.value.items" :key="item.sku_id" class="compare-metric-tile">
          <div class="compare-metric-top">
            <strong>{{ item.brand }} {{ item.model_code }}</strong>
            <span :class="['badge', item.sample_available ? 'success' : '']">{{ item.sample_available ? '有样本' : '暂无样本' }}</span>
          </div>
          <template v-if="item.sample_available">
            <dl class="compare-metric-nums">
              <div><dt>关联订单笔数</dt><dd>{{ item.order_count }}</dd></div>
              <div><dt>累计件数</dt><dd>{{ item.total_quantity }}</dd></div>
            </dl>
          </template>
          <p v-else class="muted small">{{ item.note }}</p>
        </article>
      </div>
    </section>
  </template>
</template>

<style scoped>
.compare-ai-card, .compare-table-card, .compare-metrics-card { padding: 20px; display: grid; gap: 14px; margin-bottom: 16px; }
.compare-ai-head { display: flex; flex-wrap: wrap; align-items: flex-start; justify-content: space-between; gap: 10px; }
.compare-ai-head h2 { margin: 0; font-size: 16px; color: #0f172a; }
.compare-ai-head p { margin: 4px 0 0; }
.compare-quick-pills { display: flex; flex-wrap: wrap; gap: 8px; }
.compare-ai-form { display: flex; gap: 10px; flex-wrap: wrap; }
.compare-ai-form input { flex: 1 1 280px; min-width: 0; height: 40px; padding: 0 12px; border: 1px solid #cbd5e1; border-radius: 8px; background: #ffffff; color: #0f172a; font-size: 13.5px; }
.compare-ai-form input:focus { outline: none; border-color: #2563eb; box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12); }
.compare-ai-error { margin: 0; padding: 10px 12px; border-radius: 8px; background: #fef2f2; border: 1px solid #fecaca; color: #b91c1c; font-size: 13px; }
.compare-ai-result { display: grid; gap: 12px; }
.compare-diff-cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 240px), 1fr)); gap: 10px; }
.compare-diff-item { padding: 12px 14px; border: 1px solid rgba(15, 23, 42, 0.09); border-radius: 8px; background: #f8fafc; display: grid; gap: 4px; }
.compare-diff-item strong { font-size: 13px; color: #0f172a; }
.compare-diff-item p { margin: 0; font-size: 12.5px; color: #475569; line-height: 1.55; }
.compare-gaps-box { padding: 12px 14px; border-radius: 8px; background: #fffbeb; border: 1px solid #fde68a; color: #92400e; font-size: 12.5px; display: grid; gap: 6px; }
.compare-gaps-box ul { margin: 0; padding-left: 18px; display: grid; gap: 4px; }
.compare-citations { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.compare-toolbar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; }
.compare-toolbar p { margin: 2px 0 0; }
.compare-metrics-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 220px), 1fr)); gap: 12px; }
.compare-metric-tile { padding: 14px; border: 1px solid rgba(15, 23, 42, 0.09); border-radius: 8px; background: #f8fafc; display: grid; gap: 8px; }
.compare-metric-top { display: flex; align-items: center; justify-content: space-between; gap: 8px; font-size: 13px; color: #0f172a; }
.compare-metric-nums { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin: 0; }
.compare-metric-nums dt { font-size: 11.5px; color: #64748b; }
.compare-metric-nums dd { margin: 2px 0 0; font-size: 20px; font-weight: 700; color: #0f172a; font-variant-numeric: tabular-nums; }
.compare-panel {
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 12px;
  overflow: hidden;
  margin-bottom: 16px;
}
.compare-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 14px 18px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.09);
  background: #f8fafc;
}
.compare-head-left,
.compare-head-right {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.compare-head-title {
  font-size: 15px;
  color: #0f172a;
}
.compare-back-btn {
  display: inline-flex;
  align-items: center;
  height: 30px;
  padding: 0 10px;
  border-radius: 6px;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #475569;
  font-size: 12px;
  font-weight: 500;
  text-decoration: none;
  cursor: pointer;
}
.compare-back-btn:hover {
  border-color: #bfdbfe;
  background: #eff6ff;
  color: #2563eb;
}
.only-diff-toggle {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  color: #475569;
  cursor: pointer;
}
.compare-table-wrap {
  overflow-x: auto;
}
.compare-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}
.compare-table th,
.compare-table td {
  padding: 12px 16px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.09);
  text-align: left;
  vertical-align: top;
}
.compare-table thead th {
  background: #ffffff;
  font-weight: 600;
  color: #0f172a;
}
.th-name {
  font-size: 13.5px;
  font-weight: 600;
  color: #0f172a;
}
.th-meta {
  font-size: 11.5px;
  color: #64748b;
  font-weight: 500;
  margin-top: 2px;
}
.compare-table tbody th {
  width: 184px;
  color: #475569;
  font-weight: 600;
  background: #f8fafc;
}
.compare-table th:first-child {
  position: sticky;
  left: 0;
  z-index: 1;
  border-right: 1px solid rgba(15, 23, 42, 0.09);
}
.compare-table tbody tr.is-diff th,
.compare-table tbody tr.is-diff td {
  background: #eff6ff;
}
.diff-pill {
  margin-left: 6px;
  font-size: 10.5px;
  padding: 1px 6px;
}
.cell-val {
  font-variant-numeric: tabular-nums;
  color: #0f172a;
}
.compare-empty-note {
  margin: 0;
  padding: 16px 18px;
  font-size: 13px;
  color: #64748b;
}
.compare-table .comparison-status { display: inline-block; margin-left: 6px; padding: 1px 7px; border-radius: 999px; font-size: 10.5px; font-weight: 600; background: #f1f5f9; color: #475569; }
.compare-table .comparison-status.incomplete,
.compare-table .comparison-status.incomparable { background: #fffbeb; color: #92400e; border: 1px solid #fde68a; }
</style>
