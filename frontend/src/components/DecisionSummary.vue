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
  <details class="panel decision-summary">
    <summary>处理依据 · {{ routes[summary.route] }} · {{ states[summary.state] }}</summary>
    <dl>
      <div><dt>本次目标</dt><dd>{{ summary.goals.join('、') || '未保存明确目标，请核对当前问题' }}</dd></div>
      <div v-if="summary.outcomes?.length"><dt>逐项目标结果</dt><dd><ul><li v-for="item in summary.outcomes" :key="item.goal">{{ item.goal }}：{{ outcomeStates[item.status] }} · {{ item.evidence_count }} 组证据<template v-if="item.processing_path"> · {{ processingPaths[item.processing_path] }}</template></li></ul></dd></div>
      <div><dt>证据范围</dt><dd>{{ summary.evidence_scope }}</dd></div>
      <div><dt>回答方式</dt><dd>{{ answerKinds[summary.answer_kind] }}</dd></div>
      <div><dt>执行路径</dt><dd>{{ processingPaths[summary.processing_path] }}</dd></div>
    </dl>
    <ul v-if="summary.rules.length"><li v-for="rule in summary.rules" :key="rule">{{ rule }}</li></ul>
    <ul v-if="summary.sources.length" aria-label="实际引用的资料与物理页码">
      <li v-for="(source, index) in summary.sources" :key="index">{{ source.title }}<template v-if="source.page_start !== null"> · PDF 物理页 {{ source.page_start }}<template v-if="source.page_end !== source.page_start">–{{ source.page_end }}</template></template><template v-else> · 页码未记录</template></li>
    </ul>
    <p v-else class="muted">未记录手册引用；订单事实或目录规格仍以本次结果中的来源为准。</p>
    <p v-if="summary.evidence_count > summary.sources.length" class="muted">共 {{ summary.evidence_count }} 组引用范围，此处展示前 {{ summary.sources.length }} 组。</p>
    <ul v-if="summary.fallback.reasons.length" aria-label="兜底原因"><li v-for="reason in summary.fallback.reasons" :key="reason">{{ reason }}</li></ul>
    <ul v-if="summary.limitations.length" aria-label="待核对事项"><li v-for="item in summary.limitations" :key="item">{{ item }}</li></ul>
    <template v-if="summary.metrics">
      <dl class="decision-metrics">
        <div><dt>能力执行耗时</dt><dd>{{ duration(summary.metrics.execution_ms) }}</dd></div>
        <div><dt>知识模型首段</dt><dd>{{ summary.metrics.knowledge_ttft_ms === null ? '未取得观测值' : duration(summary.metrics.knowledge_ttft_ms) }}</dd></div>
        <div><dt>模型调用次数</dt><dd>{{ summary.metrics.model_calls }}</dd></div>
        <div><dt>已上报 Token</dt><dd>{{ summary.metrics.total_tokens === null ? '未上报' : summary.metrics.total_tokens }}<template v-if="!summary.metrics.usage_complete">（用量不完整）</template></dd></div>
      </dl>
      <p class="muted small">能力耗时不含排队与结果落库；知识首段从该次流式模型调用起计，不代表浏览器首屏时间。未登记模型价格，不估算费用。</p>
    </template>
    <p v-else class="muted small">旧记录没有耗时或用量观测，不补算。</p>
    <p class="muted small">本摘要说明本次处理路径与来源，不是模型内部思考，也不代表答案质量已验收或用户问题已解决。</p>
  </details>
</template>

<style scoped>
.decision-summary { margin-block: var(--space-12); padding: var(--space-12); border: 1px solid var(--border); border-radius: var(--r-md); background: var(--bg-surface); color: var(--ink-primary); min-width: 0; overflow-wrap: anywhere; }
summary { cursor: pointer; font-weight: var(--weight-medium); }
dl { display: grid; gap: var(--space-12); }
dl > div { min-width: 0; }
dt { color: var(--ink-muted); font-size: var(--font-auxiliary); line-height: var(--line-auxiliary); }
dd { margin: 0; font-variant-numeric: tabular-nums; }
.decision-metrics { grid-template-columns: repeat(auto-fit, minmax(min(100%, 160px), 1fr)); }
ul { padding-inline-start: var(--space-20); }
</style>
