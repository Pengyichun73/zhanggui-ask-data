<script setup lang="ts">
import { computed } from 'vue'
import type { Citation } from '../types'
import type { DecisionSummary, EvidenceAssessment, EvidenceCoverageRow } from '../services/decision-summary'

const props = defineProps<{
  summary?: DecisionSummary
  evidenceAssessment?: EvidenceAssessment
  evidenceAssessments?: Record<string, EvidenceAssessment>
  citations?: Citation[]
}>()
const emit = defineEmits<{ citation: [citation: Citation] }>()

const routes: Record<DecisionSummary['route'], string> = { catalog: '目录咨询', knowledge: '知识问答', analytics: '经营问数', service: '只读客服', auto: '统一服务', unknown: '未记录' }
const states: Record<DecisionSummary['state'], string> = { needs_input: '待补充信息', needs_review: '存在待核对项', returned: '已返回结果' }
const outcomeStates: Record<NonNullable<DecisionSummary['outcomes']>[number]['status'], string> = {
  succeeded: '已完成', awaiting_input: '待补充', not_found: '未找到', insufficient_evidence: '依据不足', unavailable: '无权限或不可用', failed: '失败',
}
const answerKinds: Record<DecisionSummary['answer_kind'], string> = {
  model: '模型生成', extractive_fallback: '授权资料摘录（非完整模型答复）', mixed: '模型与资料摘录混合', unrecorded: '未记录或不适用',
}
const processingPaths: Record<DecisionSummary['processing_path'], string> = {
  model: '模型参与', deterministic: '确定性查询', extractive: '授权资料摘录', mixed: '混合路径', unrecorded: '未记录或不适用',
}
const assessmentStatuses: Record<string, string> = {
  supported: '证据充分',
  partially_supported: '部分支持',
  insufficient: '证据不足',
  withheld: '已拦截',
  conflict: '存在冲突',
}
const rowStatuses: Record<EvidenceCoverageRow['status'], { label: string; tone: string }> = {
  supported: { label: '已支持', tone: 'success' },
  conflict: { label: '冲突', tone: 'danger' },
  missing: { label: '缺失', tone: 'warning' },
}

const assessmentGroups = computed(() => {
  const groups: { key: string; label?: string; assessment: EvidenceAssessment }[] = []
  if (props.evidenceAssessment && props.evidenceAssessment.coverage_matrix.length) {
    groups.push({ key: 'primary', label: props.evidenceAssessment.model_code, assessment: props.evidenceAssessment })
  }
  if (props.evidenceAssessments) {
    for (const [key, assessment] of Object.entries(props.evidenceAssessments)) {
      if (!assessment.coverage_matrix.length) continue
      groups.push({ key, label: assessment.model_code ?? key, assessment })
    }
  }
  return groups
})

function formatPct(value: number | null): string {
  return value === null ? '未返回' : `${Math.round(value * 100)}%`
}

function meterTier(value: number): 'low' | 'mid' | 'high' {
  return value < 0.4 ? 'low' : value < 0.8 ? 'mid' : 'high'
}

function resolveCitation(refNumber: number, assessment: EvidenceAssessment): Citation | undefined {
  const list = props.citations ?? []
  const sources = assessment.sources?.filter(source => source.number === refNumber)
  const source = sources?.[0]
  const matches = list.filter(item => {
    if (!sources) return assessment === props.evidenceAssessment && item.sourceNumber === refNumber
    return sources.length === 1 && source?.document_id === item.documentId && !!source.chunk_id
      && source.chunk_id === item.id && (!source.revision_id || source.revision_id === item.revisionId)
      && (source.page == null || source.page === item.pageStart)
  })
  return matches.length === 1 ? matches[0] : undefined
}

function openReference(refNumber: number, assessment: EvidenceAssessment) {
  const target = resolveCitation(refNumber, assessment)
  if (target) emit('citation', target)
}

function duration(value: number) { return `${(value / 1000).toFixed(2)} 秒` }
</script>

<template>
  <details v-if="summary || assessmentGroups.length" class="trace-card">
    <summary class="trace-summary">
      <span class="trace-summary-left">
        <span v-if="summary" :class="['status-dot', summary.state === 'returned' ? 'completed' : 'waiting_input']" aria-hidden="true"></span>
        <span>{{ summary ? '思考路径与检索来源' : '证据覆盖矩阵' }}</span>
      </span>
      <span v-if="summary" class="trace-pills">
        <span class="badge info">{{ routes[summary.route] }}</span>
        <span class="badge">{{ summary.evidence_count }} 组证据</span>
        <span v-if="summary.metrics" class="badge">{{ duration(summary.metrics.execution_ms) }}</span>
        <span :class="['badge', summary.state === 'returned' ? 'success' : 'warning']">{{ states[summary.state] }}</span>
      </span>
    </summary>

    <div class="trace-detail">
      <template v-if="summary">
      <dl class="decision-grid">
        <div><dt>本次目标</dt><dd>{{ summary.goals.join('、') || '未保存明确目标，请核对当前问题' }}</dd></div>
        <div><dt>证据范围</dt><dd>{{ summary.evidence_scope }}</dd></div>
        <div><dt>回答方式</dt><dd>{{ answerKinds[summary.answer_kind] }}</dd></div>
        <div><dt>执行路径</dt><dd>{{ processingPaths[summary.processing_path] }}</dd></div>
        <div v-if="summary.outcomes?.length" class="decision-wide">
          <dt>逐项目标结果</dt>
          <dd>
            <ul>
              <li v-for="item in summary.outcomes" :key="item.goal">{{ item.goal }}：{{ outcomeStates[item.status] }} · {{ item.evidence_count }} 组证据<template v-if="item.processing_path"> · {{ processingPaths[item.processing_path] }}</template></li>
            </ul>
          </dd>
        </div>
      </dl>

      <ul v-if="summary.rules.length"><li v-for="rule in summary.rules" :key="rule">{{ rule }}</li></ul>
      <ul v-if="summary.sources.length" aria-label="实际引用的资料与物理页码">
        <li v-for="(source, index) in summary.sources" :key="index">{{ source.title }}<template v-if="source.page_start !== null"> · PDF 物理页 {{ source.page_start }}<template v-if="source.page_end !== source.page_start">–{{ source.page_end }}</template></template><template v-else> · 页码未记录</template></li>
      </ul>
      <p v-else class="muted small">未记录手册引用；订单事实或目录规格仍以本次结果中的来源为准。</p>
      <p v-if="summary.evidence_count > summary.sources.length" class="muted small">共 {{ summary.evidence_count }} 组引用范围，此处展示前 {{ summary.sources.length }} 组。</p>
      <ul v-if="summary.fallback.reasons.length" aria-label="兜底原因"><li v-for="reason in summary.fallback.reasons" :key="reason">{{ reason }}</li></ul>
      <ul v-if="summary.limitations.length" aria-label="待核对事项"><li v-for="item in summary.limitations" :key="item">{{ item }}</li></ul>

      </template>
      <section v-if="assessmentGroups.length" class="coverage-matrix-section" aria-label="证据覆盖矩阵">
        <div class="coverage-matrix-head">
          <span class="coverage-matrix-title">证据覆盖矩阵</span>
          <span class="muted small">基于确定性引用核验，不推断未定位事实</span>
        </div>
        <div v-for="group in assessmentGroups" :key="group.key" class="coverage-group">
          <div class="coverage-group-meta">
            <span v-if="group.label" class="coverage-model">{{ group.label }}</span>
            <span class="badge">{{ assessmentStatuses[group.assessment.status] ?? group.assessment.status }}</span>
            <span class="coverage-stat">加权覆盖率 <strong>{{ formatPct(group.assessment.weighted_coverage) }}</strong></span>
            <span v-if="group.assessment.coverage !== null" class="coverage-stat muted">基础覆盖 {{ formatPct(group.assessment.coverage) }}</span>
          </div>
          <div
            v-if="group.assessment.weighted_coverage !== null"
            class="coverage-bar-track"
            role="progressbar"
            :aria-valuenow="Math.round(group.assessment.weighted_coverage * 100)"
            aria-valuemin="0"
            aria-valuemax="100"
            :aria-label="`加权证据覆盖率 ${formatPct(group.assessment.weighted_coverage)}`"
          >
            <div
              :class="['coverage-bar-fill', `tier-${meterTier(group.assessment.weighted_coverage)}`]"
              :style="{ transform: `scaleX(${Math.min(1, Math.max(0, group.assessment.weighted_coverage))})` }"
            ></div>
          </div>
          <div class="coverage-table-scroll">
            <table class="coverage-table">
              <thead>
                <tr>
                  <th>核验事实</th>
                  <th>状态</th>
                  <th>引用出处</th>
                  <th>核验说明</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(row, idx) in group.assessment.coverage_matrix" :key="`${group.key}-${idx}`">
                  <td class="coverage-fact">{{ row.fact }}</td>
                  <td>
                    <span :class="['badge', rowStatuses[row.status].tone]">{{ rowStatuses[row.status].label }}</span>
                  </td>
                  <td>
                    <div v-if="row.references.length" class="coverage-ref-pills">
                      <template v-for="refNum in row.references" :key="refNum">
                        <button
                          v-if="resolveCitation(refNum, group.assessment)"
                          type="button"
                          class="coverage-ref-pill is-interactive"
                          :title="`查看引用 [${refNum}] 原文出处`"
                          @click="openReference(refNum, group.assessment)"
                        >[{{ refNum }}]</button>
                        <span v-else class="coverage-ref-pill">[{{ refNum }}]</span>
                      </template>
                    </div>
                    <span v-else class="muted small">无引用</span>
                  </td>
                  <td class="coverage-reason">{{ row.reason }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </section>

      <template v-if="summary?.metrics">
        <dl class="decision-metrics">
          <div><dt>能力执行耗时</dt><dd>{{ duration(summary.metrics.execution_ms) }}</dd></div>
          <div><dt>知识模型首段</dt><dd>{{ summary.metrics.knowledge_ttft_ms === null ? '未取得观测值' : duration(summary.metrics.knowledge_ttft_ms) }}</dd></div>
          <div><dt>模型调用次数</dt><dd>{{ summary.metrics.model_calls }}</dd></div>
          <div><dt>已上报 Token</dt><dd>{{ summary.metrics.total_tokens === null ? '未上报' : summary.metrics.total_tokens }}<template v-if="!summary.metrics.usage_complete">（用量不完整）</template></dd></div>
        </dl>
      </template>
      <p v-if="summary" class="muted small">本摘要说明本次处理路径与来源，供结果核对参考。</p>
    </div>
  </details>
</template>

<style scoped>
.trace-card {
  border: 1px solid var(--color-border);
  border-radius: 8px;
  background: var(--color-surface);
  overflow: hidden;
  min-width: 0;
  overflow-wrap: anywhere;
}
.trace-summary {
  list-style: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding: 9px 12px;
  cursor: pointer;
  user-select: none;
  background: var(--color-surface-subtle);
}
.trace-summary::-webkit-details-marker { display: none; }
.trace-summary-left {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--color-text);
}
.trace-pills {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.trace-detail {
  padding: 12px 14px;
  border-top: 1px solid var(--color-border);
  display: grid;
  gap: 10px;
  background: var(--color-surface);
}
.decision-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px 16px;
  margin: 0;
  font-size: 12px;
}
.decision-wide { grid-column: 1 / -1; }
dt { color: var(--color-secondary); margin-bottom: 2px; font-size: 12px; }
dd { margin: 0; color: var(--color-text); font-weight: 500; font-variant-numeric: tabular-nums; }
.decision-metrics {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 140px), 1fr));
  gap: 10px;
  padding: 10px 12px;
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
  border-radius: 8px;
  margin: 0;
}
ul { margin: 0; padding-inline-start: 18px; font-size: 12px; color: var(--color-secondary); }
.coverage-matrix-section, .coverage-group, .trace-detail { min-width: 0; grid-template-columns: minmax(0, 1fr); }
.coverage-matrix-section {
  display: grid;
  gap: 10px;
  padding: 10px 12px;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  background: var(--color-surface-subtle);
}
.coverage-matrix-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}
.coverage-matrix-title {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--color-text);
}
.coverage-group {
  display: grid;
  gap: 8px;
}
.coverage-group + .coverage-group {
  padding-top: 8px;
  border-top: 1px solid var(--color-border);
}
.coverage-group-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 12px;
}
.coverage-model {
  font-weight: 600;
  color: var(--color-text);
}
.coverage-stat {
  font-variant-numeric: tabular-nums;
  color: var(--color-text);
}
.coverage-bar-track {
  height: 6px;
  border-radius: 999px;
  background: var(--meter-track);
  overflow: hidden;
}
.coverage-bar-fill {
  height: 100%;
  width: 100%;
  transform-origin: left center;
  background: var(--color-primary);
  transition: transform var(--duration-release) var(--ease-tactile), background-color var(--duration-release) var(--ease-tactile);
}
.coverage-bar-fill.tier-low { background: var(--meter-low); }
.coverage-bar-fill.tier-mid { background: var(--meter-mid); }
.coverage-bar-fill.tier-high { background: var(--meter-high); }
@media (prefers-reduced-motion: reduce) {
  .coverage-bar-fill { transition: none; }
}
.coverage-table-scroll {
  overflow-x: auto;
  max-width: 100%;
}
.coverage-table {
  width: 100%;
  min-width: 420px;
  border-collapse: collapse;
  font-size: 12px;
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: 6px;
}
.coverage-table th,
.coverage-table td {
  padding: 7px 10px;
  text-align: left;
  vertical-align: top;
  border-bottom: 1px solid var(--color-border);
}
.coverage-table th {
  position: sticky;
  top: 0;
  z-index: 1;
  background: var(--color-table-header-glass);
  backdrop-filter: blur(var(--blur-overlay));
  -webkit-backdrop-filter: blur(var(--blur-overlay));
  box-shadow: inset 0 -1px 0 var(--color-border), var(--rim-light);
  color: var(--color-secondary);
  font-weight: 600;
  white-space: nowrap;
}
.coverage-table tbody tr:last-child td {
  border-bottom: 0;
}
.coverage-fact {
  font-weight: 500;
  color: var(--color-text);
}
.coverage-reason {
  color: var(--color-secondary);
}
.coverage-ref-pills {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-wrap: wrap;
}
.coverage-ref-pill {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 26px;
  height: 22px;
  padding: 0 6px;
  border-radius: 999px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface-subtle);
  color: var(--color-secondary);
  font-size: 11px;
  font-variant-numeric: tabular-nums;
  line-height: 1;
}
.coverage-ref-pill.is-interactive {
  cursor: pointer;
  color: var(--color-primary);
  border-color: var(--color-primary-border);
  background: var(--color-selected);
  transition: background-color var(--duration-release) var(--ease-tactile), border-color var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.coverage-ref-pill.is-interactive:hover {
  background: var(--color-primary);
  color: var(--color-on-primary, #ffffff);
  border-color: var(--color-primary);
}
@media (max-width: 720px) {
  .decision-grid { grid-template-columns: 1fr; }
}
</style>
