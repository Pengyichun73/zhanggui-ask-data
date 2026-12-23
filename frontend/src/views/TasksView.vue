<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { cancelRun, cancelLabel, modeLabels, navigate, runStatusClass, runStatusLabel, send, state } from '../platform'
import { copilot, restoreCatalogThread, stopCatalogObservation } from '../features/catalog/copilot-store'
import type { Citation } from '../types'
import Icon from '../components/Icon.vue'
import ResultBlocks from '../components/ResultBlocks.vue'
import RunSteps from '../components/RunSteps.vue'
import WorkbenchEmptyState from '../components/workspace/WorkbenchEmptyState.vue'
import RunDecisionSummary from '../components/RunDecisionSummary.vue'

const props = defineProps<{ runId?: string; selectedCitationId?: string; selectedCitationKey?: string }>()
defineEmits<{ citation: [citation: Citation] }>()
const category = ref('all')
const statusTab = ref<'all' | 'active' | 'completed' | 'attention'>('all')
const keyword = ref('')
const catalogRuns = computed(() => Object.values(copilot.runs))
const allRuns = computed(() => {
  const known = new Set(state.runs.map(item => item.id))
  return [...state.runs, ...catalogRuns.value.filter(item => !known.has(item.id))]
})
const volumeStats = computed(() => ({
  total: allRuns.value.length,
  active: allRuns.value.filter(r => ['queued', 'running', 'waiting_input', 'cancelling'].includes(r.status)).length,
  completed: allRuns.value.filter(r => r.status === 'completed').length,
  attention: allRuns.value.filter(r => ['failed', 'interrupted', 'cancelled'].includes(r.status)).length,
}))
const runs = computed(() => allRuns.value.filter(run => {
  const catOk = category.value === 'all' || (category.value === 'documents' ? run.mode === 'document' : run.mode !== 'document')
  const stOk = statusTab.value === 'all'
    || (statusTab.value === 'active' && ['queued', 'running', 'waiting_input', 'cancelling'].includes(run.status))
    || (statusTab.value === 'completed' && run.status === 'completed')
    || (statusTab.value === 'attention' && ['failed', 'interrupted', 'cancelled'].includes(run.status))
  const kwOk = !keyword.value.trim() || run.title.toLowerCase().includes(keyword.value.trim().toLowerCase())
  return catOk && stOk && kwOk
}))
const run = computed(() => allRuns.value.find(item => item.id === props.runId))
function sourceLabel(source: string | undefined, detail = false): string {
  if (source === 'demo') return detail ? '演示内容' : '演示记录'
  if (source === 'backend') return detail ? '后端执行' : '后端任务'
  return '本地会话记录'
}
onMounted(() => { void restoreCatalogThread() })
onBeforeUnmount(stopCatalogObservation)
</script>

<template>
  <section class="page-view">
    <template v-if="!runId">
      <div class="page-heading"><div><span class="eyebrow plain">任务与结果</span><h1>每一步执行，都可以回看</h1><p>查看当前浏览器已记录的任务与结果，来源以各条记录标识为准。</p></div><span class="badge">本地会话记录</span></div>
      <section class="v2-volume-grid" aria-label="任务总量概览">
        <button type="button" :class="['v2-volume-card', { active: statusTab === 'all' }]" @click="statusTab = 'all'"><span>全部任务</span><strong>{{ volumeStats.total }}</strong></button>
        <button type="button" :class="['v2-volume-card', { active: statusTab === 'active' }]" @click="statusTab = 'active'"><span>处理中 / 待补充</span><strong>{{ volumeStats.active }}</strong></button>
        <button type="button" :class="['v2-volume-card', { active: statusTab === 'completed' }]" @click="statusTab = 'completed'"><span>已完成</span><strong>{{ volumeStats.completed }}</strong></button>
        <button type="button" :class="['v2-volume-card', { active: statusTab === 'attention' }]" @click="statusTab = 'attention'"><span>异常 / 已取消</span><strong>{{ volumeStats.attention }}</strong></button>
      </section>
      <div class="v2-filter-bar">
        <div class="tabs"><button v-for="item in [{ id: 'all', label: '全部类型' }, { id: 'conversations', label: '对话任务' }, { id: 'documents', label: '文档处理' }]" :key="item.id" :class="{ selected: category === item.id }" @click="category = item.id">{{ item.label }}</button></div>
        <input v-model="keyword" type="search" class="v2-search-input" placeholder="按任务标题筛选…" aria-label="按任务标题筛选" />
      </div>
      <div v-if="runs.length" class="panel management-table-panel"><div class="table-scroll management-table-scroll" tabindex="0" role="region" aria-label="本地任务记录表格，可横向滚动"><table class="task-table"><thead><tr><th>任务名称</th><th>类型</th><th>状态</th><th>创建时间</th><th>操作</th></tr></thead><tbody><tr v-for="item in runs" :key="item.id"><td><button class="task-title" @click="navigate(`/tasks/${item.id}`)">{{ item.title }}</button><small class="stage-label">{{ sourceLabel(item.source) }}<template v-if="!item.sessionId && item.source === 'demo'"> · {{ item.mode === 'document' ? '独立文档任务' : '状态展示示例' }}</template></small></td><td>{{ item.mode === 'document' ? '文档处理' : modeLabels[item.mode] }}</td><td><span :class="['badge', runStatusClass(item)]"><span :class="['status-dot', runStatusClass(item)]"></span>{{ runStatusLabel(item) }}</span></td><td class="muted small">{{ item.createdAt }}</td><td><button class="text-button" @click="navigate(`/tasks/${item.id}`)">{{ item.status === 'interrupted' ? '核对指引' : '查看详情' }} <Icon name="chevron-right" :size="14" /></button></td></tr></tbody></table></div></div><div v-else class="panel task-empty-panel"><WorkbenchEmptyState icon="list-checks" title="当前分类还没有任务记录" description="任务记录来自当前浏览器会话。完成一次知识问答、智能问数或客服只读查询后，结果会出现在这里。" action-label="回到工作台" action-href="#/workspace" /></div><p class="page-footnote">本页不是全量服务端审计记录。业务结果不确定时先核对，不提供通用重跑；演示记录不代表真实业务执行。</p>
    </template>
    <template v-else-if="run">
      <button class="text-button back-link" @click="navigate('/tasks')"><Icon name="arrow-left" :size="16" />返回任务记录</button>
      <div class="page-heading"><div><span class="eyebrow plain">任务详情 · {{ sourceLabel(run.source, true) }}</span><h1>{{ run.title }}</h1><p>{{ run.createdAt }} · {{ run.mode === 'document' ? '独立文档任务' : modeLabels[run.mode] }}</p></div><span :class="['badge', runStatusClass(run)]">{{ runStatusLabel(run) }}</span></div>
      <div class="inline-actions task-actions"><button v-if="run.sessionId" class="button secondary" @click="navigate(`/sessions/${run.sessionId}`)">查看关联会话</button><button v-if="['queued', 'running', 'cancelling'].includes(run.status)" class="button secondary" :disabled="['requesting', 'accepted'].includes(run.cancelControl ?? '')" @click="cancelRun(run)">{{ cancelLabel(run) }}</button><button v-if="run.status === 'failed' && ['analytics', 'knowledge', 'auto'].includes(run.mode)" class="button secondary" @click="send(run.title, run.mode === 'document' ? 'auto' : run.mode)">重新提交只读查询</button></div>
      <p v-if="run.note" class="muted small" role="status">{{ run.note }}</p>
      <RunDecisionSummary :run="run" />
      <p v-if="!run.decisionSummary && run.source === 'backend' && ['completed', 'waiting_input'].includes(run.status) && !run.readDenied && !run.displayFrozen" class="muted small">本记录没有可展示的决策摘要，以已保存结果和实际来源为准。</p>
      <div v-if="run.error" class="panel error-panel"><h2>未取得结果</h2><p>{{ run.error }}</p></div>
      <div v-if="run.status === 'interrupted'" class="panel warning-panel"><h2>需核对业务结果</h2><p>{{ run.note }}</p><p class="muted small">请按业务标识核对当前结果，不自动重试或回滚。</p></div>
      <div v-if="run.status === 'cancelled'" class="panel"><h2>{{ run.source === 'demo' ? '演示任务已取消' : '任务已取消' }}</h2><p class="muted">{{ run.source === 'demo' ? '取消发生在模拟步骤边界；没有真实外部操作被执行或回滚。' : '取消的是平台任务，不代表业务操作已撤销或回滚；业务结果以实际返回为准。' }}</p></div>
      <div v-if="run.blocks.length" class="panel"><ResultBlocks :blocks="run.blocks" :origin-run-id="run.source === 'backend' ? run.backendRunId : undefined" :selected-citation-id="selectedCitationId" :selected-citation-key="selectedCitationKey" :streaming="run.status === 'running'" :display-frozen="!!run.displayFrozen || !!run.readDenied || run.status === 'cancelling'" @citation="$emit('citation', $event)" /></div>
      <RunSteps v-if="run.steps.length || run.source === 'backend'" :run="run" :expanded="run.status === 'failed' || run.status === 'interrupted'" />
    </template>
    <div v-else class="empty-state"><h1>没有找到这个任务</h1><p>请从任务记录重新选择。</p><button class="button secondary" @click="navigate('/tasks')">返回任务记录</button></div>
  </section>
</template>
