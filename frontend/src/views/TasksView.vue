<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { cancelRun, cancelLabel, modeLabels, navigate, runStatusClass, runStatusLabel, send, state } from '../platform'
import { copilot, restoreCatalogThread, stopCatalogObservation } from '../features/catalog/copilot-store'
import type { Citation, Run } from '../types'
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
const taskPage = ref(1)
const taskPageSize = ref(10)
const taskTotalPages = computed(() => Math.max(1, Math.ceil(runs.value.length / taskPageSize.value)))
const pagedRuns = computed(() => {
  const safePage = Math.min(taskPage.value, taskTotalPages.value)
  const start = (safePage - 1) * taskPageSize.value
  return runs.value.slice(start, start + taskPageSize.value)
})
watch([category, statusTab, keyword, taskPageSize], () => { taskPage.value = 1 })
watch(taskTotalPages, max => { if (taskPage.value > max) taskPage.value = max })
const run = computed(() => allRuns.value.find(item => item.id === props.runId))
function sourceLabel(source: string | undefined, detail = false): string {
  if (source === 'demo') return detail ? '演示内容' : '演示记录'
  if (source === 'backend') return detail ? '后端执行' : '后端任务'
  return '本地会话记录'
}
function statusBadgeTone(item: Run): string {
  const cls = runStatusClass(item)
  if (cls === 'completed') return 'completed'
  if (['running', 'queued', 'waiting_input', 'cancelling'].includes(cls)) return 'running'
  if (cls === 'interrupted') return 'warning'
  if (cls === 'failed') return 'failed'
  return 'neutral'
}
onMounted(() => { void restoreCatalogThread() })
onBeforeUnmount(stopCatalogObservation)
</script>

<template>
  <section class="page-view tasks-shell">
    <div v-if="!runId" class="list-stack">
      <div class="page-heading">
        <div>
          <span class="task-eyebrow">任务与结果</span>
          <h1>每一步执行，都可以回看</h1>
          <p>查看当前浏览器已记录的任务与结果，来源以各条记录标识为准。</p>
        </div>
        <span class="task-badge neutral">本地会话记录</span>
      </div>

      <section class="v2-volume-grid" aria-label="任务总量概览">
        <button type="button" :class="['v2-volume-card', { active: statusTab === 'all' }]" @click="statusTab = 'all'">
          <span>全部任务</span>
          <strong>{{ volumeStats.total }}</strong>
        </button>
        <button type="button" :class="['v2-volume-card', { active: statusTab === 'active' }]" @click="statusTab = 'active'">
          <span>处理中 / 待补充</span>
          <strong>{{ volumeStats.active }}</strong>
        </button>
        <button type="button" :class="['v2-volume-card', { active: statusTab === 'completed' }]" @click="statusTab = 'completed'">
          <span>已完成</span>
          <strong>{{ volumeStats.completed }}</strong>
        </button>
        <button type="button" :class="['v2-volume-card', { active: statusTab === 'attention' }]" @click="statusTab = 'attention'">
          <span>异常 / 已取消</span>
          <strong>{{ volumeStats.attention }}</strong>
        </button>
      </section>

      <div class="v2-filter-bar">
        <div class="tabs" role="tablist" aria-label="任务类型筛选">
          <button
            v-for="item in [{ id: 'all', label: '全部类型' }, { id: 'conversations', label: '对话任务' }, { id: 'documents', label: '文档处理' }]"
            :key="item.id"
            type="button"
            :class="{ selected: category === item.id }"
            @click="category = item.id"
          >
            {{ item.label }}
          </button>
        </div>
        <div class="input-box">
          <Icon name="search" :size="15" class="search-icon" />
          <input v-model="keyword" type="search" placeholder="按任务标题筛选…" aria-label="按任务标题筛选" />
        </div>
      </div>

      <div v-if="runs.length" class="task-panel table-card">
        <div class="table-scroll" tabindex="0" role="region" aria-label="本地任务记录表格，可横向滚动">
          <table class="task-table">
            <thead>
              <tr>
                <th>任务名称</th>
                <th>类型</th>
                <th>状态</th>
                <th>创建时间</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in pagedRuns" :key="item.id">
                <td>
                  <button type="button" class="task-title-btn" @click="navigate(`/tasks/${item.id}`)">{{ item.title }}</button>
                  <small class="stage-label">
                    {{ sourceLabel(item.source) }}<template v-if="!item.sessionId && item.source === 'demo'"> · {{ item.mode === 'document' ? '独立文档任务' : '状态展示示例' }}</template>
                  </small>
                </td>
                <td>{{ item.mode === 'document' ? '文档处理' : modeLabels[item.mode] }}</td>
                <td>
                  <span :class="['task-badge', statusBadgeTone(item)]">
                    <span class="status-dot" aria-hidden="true"></span>
                    <span>{{ runStatusLabel(item) }}</span>
                  </span>
                </td>
                <td class="mono muted-cell">{{ item.createdAt }}</td>
                <td>
                  <button type="button" class="task-btn task-btn-text" @click="navigate(`/tasks/${item.id}`)">
                    {{ item.status === 'interrupted' ? '核对指引 →' : '查看详情 →' }}
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <nav class="task-pagination" aria-label="任务记录分页">
          <span class="muted-small">共 {{ runs.length }} 条任务 · 第 {{ taskPage }} / {{ taskTotalPages }} 页</span>
          <div class="task-page-controls">
            <select v-model.number="taskPageSize" class="task-page-size" aria-label="每页显示条数">
              <option :value="10">10 条/页</option>
              <option :value="20">20 条/页</option>
              <option :value="50">50 条/页</option>
            </select>
            <button type="button" class="task-btn" :disabled="taskPage <= 1" @click="taskPage -= 1">上一页</button>
            <button type="button" class="task-btn" :disabled="taskPage >= taskTotalPages" @click="taskPage += 1">下一页</button>
          </div>
        </nav>
      </div>

      <div v-else class="task-panel empty-panel">
        <WorkbenchEmptyState
          icon="list-checks"
          title="当前分类还没有任务记录"
          description="任务记录来自当前浏览器会话。完成一次知识问答、智能问数或客服只读查询后，结果会出现在这里。"
          action-label="回到工作台"
          action-href="#/workspace"
        />
      </div>

      <p class="muted-small">本页不是全量服务端审计记录。业务结果不确定时先核对，不提供通用重跑；演示记录不代表真实业务执行。</p>
    </div>

    <div v-else-if="run" class="detail-stack">
      <div>
        <button type="button" class="task-btn" @click="navigate('/tasks')">
          <Icon name="arrow-left" :size="15" />
          <span>返回任务记录</span>
        </button>
      </div>

      <div class="page-heading">
        <div>
          <span class="task-eyebrow">任务详情 · {{ sourceLabel(run.source, true) }}</span>
          <h1>{{ run.title }}</h1>
          <p>{{ run.createdAt }} · {{ run.mode === 'document' ? '独立文档任务' : modeLabels[run.mode] }}</p>
        </div>
        <span :class="['task-badge', statusBadgeTone(run)]">
          <span class="status-dot" aria-hidden="true"></span>
          <span>{{ runStatusLabel(run) }}</span>
        </span>
      </div>

      <div class="inline-actions">
        <button v-if="run.sessionId" type="button" class="task-btn" @click="navigate(`/sessions/${run.sessionId}`)">查看关联会话</button>
        <button
          v-if="['queued', 'running', 'cancelling'].includes(run.status)"
          type="button"
          class="task-btn"
          :disabled="['requesting', 'accepted'].includes(run.cancelControl ?? '')"
          @click="cancelRun(run)"
        >
          {{ cancelLabel(run) }}
        </button>
        <button
          v-if="run.status === 'failed' && ['analytics', 'knowledge', 'auto'].includes(run.mode)"
          type="button"
          class="task-btn task-btn-primary"
          @click="send(run.title, run.mode === 'document' ? 'auto' : run.mode)"
        >
          重新提交只读查询
        </button>
      </div>

      <p v-if="run.note" class="muted-small" role="status">{{ run.note }}</p>

      <RunDecisionSummary :run="run" />

      <p
        v-if="!run.decisionSummary && run.source === 'backend' && ['completed', 'waiting_input'].includes(run.status) && !run.readDenied && !run.displayFrozen"
        class="muted-small"
      >
        本记录没有可展示的决策摘要，以已保存结果和实际来源为准。
      </p>

      <div v-if="run.error" class="alert-panel danger" role="alert">
        <h2>未取得结果</h2>
        <p>{{ run.error }}</p>
      </div>

      <div v-if="run.status === 'interrupted'" class="alert-panel warning" role="status">
        <h2>需核对业务结果</h2>
        <p>{{ run.note || '服务端连接中断，尚未确认最终回执。' }}</p>
        <p class="muted-small">请按业务标识核对当前结果，不自动重试或回滚。</p>
      </div>

      <div v-if="run.status === 'cancelled'" class="task-panel cancel-panel">
        <h2>{{ run.source === 'demo' ? '演示任务已取消' : '任务已取消' }}</h2>
        <p>{{ run.source === 'demo' ? '取消发生在模拟步骤边界；没有真实外部操作被执行或回滚。' : '取消的是平台任务，不代表业务操作已撤销或回滚；业务结果以实际返回为准。' }}</p>
      </div>

      <section v-if="run.blocks.length" class="task-panel result-panel">
        <ResultBlocks
          :blocks="run.blocks"
          :origin-run-id="run.source === 'backend' ? run.backendRunId : undefined"
          :selected-citation-id="selectedCitationId"
          :selected-citation-key="selectedCitationKey"
          :streaming="run.status === 'running'"
          :display-frozen="!!run.displayFrozen || !!run.readDenied || run.status === 'cancelling'"
          @citation="$emit('citation', $event)"
        />
      </section>

      <div v-if="run.steps.length || run.source === 'backend'" class="steps-wrap">
        <RunSteps :run="run" :expanded="run.status === 'failed' || run.status === 'interrupted'" />
      </div>
    </div>

    <div v-else class="task-panel empty-panel">
      <div class="empty-icon" aria-hidden="true"><Icon name="list-checks" :size="20" /></div>
      <h2>没有找到这个任务</h2>
      <p>请从任务记录重新选择。</p>
      <button type="button" class="task-btn" @click="navigate('/tasks')">返回任务记录</button>
    </div>
  </section>
</template>

<style scoped>
.tasks-shell {
  max-width: 1200px;
  width: 100%;
  margin: 0 auto;
  display: grid;
  gap: 16px;
}

.list-stack,
.detail-stack {
  display: grid;
  gap: 16px;
}

.task-panel {
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 12px;
  box-shadow: none;
}

.task-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 34px;
  padding: 0 13px;
  border-radius: 8px;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #0f172a;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease;
}
.task-btn:hover:not(:disabled) {
  background: #f1f5f9;
  border-color: #94a3b8;
}
.task-btn-primary {
  background: #2563eb;
  border-color: #2563eb;
  color: #ffffff;
  font-weight: 600;
}
.task-btn-primary:hover:not(:disabled) {
  background: #1d4ed8;
  border-color: #1d4ed8;
}
.task-btn-text {
  border-color: transparent;
  background: transparent;
  color: #2563eb;
  padding: 0 6px;
  height: 28px;
}
.task-btn-text:hover:not(:disabled) {
  background: #eff6ff;
}
.task-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.task-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.45;
  border: 1px solid transparent;
  white-space: nowrap;
}
.status-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
}
.task-badge.completed { background: #ecfdf5; color: #047857; border-color: #a7f3d0; }
.task-badge.running { background: #eff6ff; color: #2563eb; border-color: #bfdbfe; }
.task-badge.warning { background: #fffbeb; color: #92400e; border-color: #fde68a; }
.task-badge.failed { background: #fef2f2; color: #b91c1c; border-color: #fecaca; }
.task-badge.neutral { background: #f1f5f9; color: #475569; border-color: rgba(15, 23, 42, 0.09); }

.page-heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}
.task-eyebrow {
  display: inline-block;
  font-size: 12px;
  font-weight: 600;
  color: #2563eb;
}
.page-heading h1 {
  margin: 4px 0 4px;
  font-size: 21px;
  font-weight: 700;
  letter-spacing: -0.015em;
  color: #0f172a;
}
.page-heading p {
  margin: 0;
  font-size: 13.5px;
  color: #475569;
}

.v2-volume-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}
.v2-volume-card {
  text-align: left;
  padding: 15px 18px;
  border-radius: 12px;
  border: 1px solid rgba(15, 23, 42, 0.09);
  background: #ffffff;
  display: grid;
  gap: 6px;
  box-shadow: none;
  cursor: pointer;
  transition: border-color 140ms ease, background-color 140ms ease;
}
.v2-volume-card:hover {
  border-color: #cbd5e1;
  background: #f8fafc;
  box-shadow: none;
}
.v2-volume-card.active {
  border-color: #2563eb;
  background: #eff6ff;
}
.v2-volume-card span {
  font-size: 12.5px;
  color: #475569;
  font-weight: 500;
}
.v2-volume-card.active span {
  color: #2563eb;
}
.v2-volume-card strong {
  font-size: 24px;
  font-weight: 700;
  color: #0f172a;
  font-variant-numeric: tabular-nums;
  line-height: 1.15;
}
.v2-volume-card.active strong {
  color: #1d4ed8;
}

.v2-filter-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.tabs {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px;
  background: #f1f5f9;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 8px;
}
.tabs button {
  border: 1px solid transparent;
  background: transparent;
  color: #475569;
  font-size: 13px;
  font-weight: 500;
  padding: 5px 12px;
  border-radius: 6px;
  cursor: pointer;
}
.tabs button:hover {
  color: #0f172a;
}
.tabs button.selected {
  background: #ffffff;
  color: #2563eb;
  border-color: rgba(15, 23, 42, 0.09);
  font-weight: 600;
}

.input-box {
  display: flex;
  align-items: center;
  gap: 8px;
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  padding: 0 11px;
  min-width: 260px;
  transition: border-color 140ms ease, box-shadow 140ms ease;
}
.input-box:focus-within {
  border-color: #2563eb;
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12);
}
.search-icon {
  color: #64748b;
  flex-shrink: 0;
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
  padding: 7px 0;
}
.input-box input:focus,
.input-box input:focus-visible {
  border: 0;
  outline: none;
  box-shadow: none;
}

.table-card {
  overflow: hidden;
}
.table-scroll {
  width: 100%;
  overflow-x: auto;
}
.task-table {
  width: 100%;
  border-collapse: collapse;
  min-width: 700px;
  font-size: 13.5px;
}
.task-table thead th {
  text-align: left;
  padding: 11px 16px;
  background: #f8fafc;
  color: #475569;
  font-weight: 600;
  font-size: 12px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.09);
  white-space: nowrap;
}
.task-table tbody td {
  padding: 13px 16px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.09);
  vertical-align: middle;
  color: #0f172a;
}
.task-table tbody tr:last-child td {
  border-bottom: 0;
}
.task-table tbody tr:hover td {
  background: #f8fafc;
}
.task-title-btn {
  display: block;
  text-align: left;
  border: 0;
  background: transparent;
  padding: 0;
  font-size: 13.5px;
  font-weight: 600;
  color: #0f172a;
  cursor: pointer;
  line-height: 1.4;
}
.task-title-btn:hover {
  color: #2563eb;
}
.stage-label {
  display: block;
  margin-top: 2px;
  font-size: 12px;
  color: #64748b;
}
.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 12.5px;
  font-variant-numeric: tabular-nums;
}
.muted-cell {
  color: #64748b;
  white-space: nowrap;
}

.empty-panel {
  padding: 40px 24px;
  text-align: center;
  display: grid;
  justify-items: center;
  gap: 10px;
}
.empty-icon {
  width: 44px;
  height: 44px;
  border-radius: 12px;
  background: #f1f5f9;
  border: 1px solid rgba(15, 23, 42, 0.09);
  color: #475569;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.empty-panel h2 {
  margin: 4px 0 0;
  font-size: 15.5px;
  font-weight: 600;
  color: #0f172a;
}
.empty-panel p {
  margin: 0;
  max-width: 440px;
  font-size: 13px;
  color: #475569;
}

.inline-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.alert-panel {
  padding: 15px 18px;
  border-radius: 12px;
  display: grid;
  gap: 4px;
}
.alert-panel h2 {
  margin: 0;
  font-size: 14.5px;
  font-weight: 600;
}
.alert-panel p {
  margin: 0;
  font-size: 13px;
}
.alert-panel.danger {
  background: #fef2f2;
  border: 1px solid #fecaca;
  border-left: 4px solid #dc2626;
  color: #7f1d1d;
}
.alert-panel.warning {
  background: #fffbeb;
  border: 1px solid #fde68a;
  border-left: 4px solid #d97706;
  color: #78350f;
}

.cancel-panel {
  padding: 15px 18px;
  display: grid;
  gap: 4px;
}
.cancel-panel h2 {
  margin: 0;
  font-size: 14.5px;
  font-weight: 600;
  color: #0f172a;
}
.cancel-panel p {
  margin: 0;
  font-size: 13px;
  color: #475569;
}

.result-panel {
  padding: 18px 20px;
  min-width: 0;
}
.steps-wrap {
  min-width: 0;
}

.muted-small {
  font-size: 12px;
  color: #64748b;
  margin: 0;
}

@media (max-width: 900px) {
  .v2-volume-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 720px) {
  .input-box {
    min-width: 100%;
  }
}
.task-pagination {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 12px 16px;
  border-top: 1px solid rgba(15, 23, 42, 0.09);
  background: #f8fafc;
}
.task-page-controls {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
.task-page-size {
  height: 32px;
  padding: 0 8px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  background: #ffffff;
  color: #0f172a;
  font-size: 12.5px;
}
</style>
