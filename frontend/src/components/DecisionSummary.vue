<script setup lang="ts">
import type { DecisionSummary } from '../services/decision-summary'
defineProps<{ summary: DecisionSummary }>()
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
function duration(value: number) { return `${(value / 1000).toFixed(2)} 秒` }
</script>

<template>
  <details class="trace-card">
    <summary class="trace-summary">
      <span class="trace-summary-left">
        <span :class="['status-dot', summary.state === 'returned' ? 'completed' : 'waiting_input']" aria-hidden="true"></span>
        <span>思考路径与检索来源</span>
      </span>
      <span class="trace-pills">
        <span class="badge info">{{ routes[summary.route] }}</span>
        <span class="badge">{{ summary.evidence_count }} 组证据</span>
        <span v-if="summary.metrics" class="badge">{{ duration(summary.metrics.execution_ms) }}</span>
        <span :class="['badge', summary.state === 'returned' ? 'success' : 'warning']">{{ states[summary.state] }}</span>
      </span>
    </summary>

    <div class="trace-detail">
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

      <template v-if="summary.metrics">
        <dl class="decision-metrics">
          <div><dt>能力执行耗时</dt><dd>{{ duration(summary.metrics.execution_ms) }}</dd></div>
          <div><dt>知识模型首段</dt><dd>{{ summary.metrics.knowledge_ttft_ms === null ? '未取得观测值' : duration(summary.metrics.knowledge_ttft_ms) }}</dd></div>
          <div><dt>模型调用次数</dt><dd>{{ summary.metrics.model_calls }}</dd></div>
          <div><dt>已上报 Token</dt><dd>{{ summary.metrics.total_tokens === null ? '未上报' : summary.metrics.total_tokens }}<template v-if="!summary.metrics.usage_complete">（用量不完整）</template></dd></div>
        </dl>
      </template>
      <p class="muted small">本摘要说明本次处理路径与来源，供结果核对参考。</p>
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
@media (max-width: 720px) {
  .decision-grid { grid-template-columns: 1fr; }
}
</style>
