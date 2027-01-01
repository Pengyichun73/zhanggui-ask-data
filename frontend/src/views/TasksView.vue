<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { cancelRun, cancelLabel, modeLabels, navigate, selectSession, sessionPath, runStatusClass, runStatusLabel, state } from '../platform'
import { useRunHistory } from '../composables/useRunHistory'
import type { Citation, Run } from '../types'
import Icon from '../components/Icon.vue'
import ResultBlocks from '../components/ResultBlocks.vue'
import RunSteps from '../components/RunSteps.vue'
import WorkbenchEmptyState from '../components/workspace/WorkbenchEmptyState.vue'
import RunDecisionSummary from '../components/RunDecisionSummary.vue'

const props = defineProps<{ runId?: string; selectedCitationId?: string; selectedCitationKey?: string }>()
defineEmits<{ citation: [citation: Citation, run?: Run]; preview: [citation: Citation] }>()

const demo = ref(false)
const { filters, page, detail, origin, continuation, canContinue, loading, error, refresh, number, previous, next, cancel, cancelling } = useRunHistory(() => props.runId)
const demos = computed(() => state.runs.filter(item => item.source === 'demo'))
const runs = computed<Run[]>(() => demo.value ? demos.value : (page.value?.items ?? []).map(row => ({
  id: row.run_id, backendRunId: row.run_id, sessionId: row.session_id, title: row.title, source: 'backend' as const,
  createdAt: row.created_at, mode: row.mode, status: row.status, blocks: [], steps: [],
})))
watch(() => props.runId, id => { if (id) demo.value = id.startsWith('local/') }, { immediate: true })
const run = computed(() => props.runId?.startsWith('local/')
  ? demos.value.find(item => 'local/' + item.id === props.runId) : detail.value)
function path(item: Run) { return '/tasks/' + (item.source === 'demo' ? 'local/' : '') + item.id }
function related(item: Run) {
  if (!item.sessionId) return
  if (item.source === 'demo') return selectSession(item.sessionId)
  navigate(sessionPath(item.sessionId) + (origin.value === 'catalog' ? '&run_id=' + encodeURIComponent(item.id) : ''))
}
const statuses = { queued: '排队中', running: '执行中', waiting_input: '待补充', cancelling: '取消中',
  completed: '已完成', failed: '失败', cancelled: '已取消', interrupted: '已中断' }

const hasFilters = computed(() => !!(filters.q || filters.status || filters.mode || filters.origin))
function resultLabel(item: Run) {
  if (item.readDenied) return '不可读取'
  if (item.displayFrozen) return '显示已暂停'
  if (item.blocks.length) return `${item.blocks.length} 块`
  if (item.status === 'queued' || item.status === 'running') return '尚未返回'
  if (item.status === 'cancelling') return '等待确认'
  return '无可展示结果'
}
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


</script>

<template>
  <section class="page-view tasks-shell" data-no-tap-feedback>
    <div v-if="!runId" class="list-stack">
      <header class="page-heading"><h1>任务记录</h1></header>
      <div class="inline-actions">
        <button class="task-btn" :aria-pressed="!demo" @click="demo = false">我的任务{{ page ? ' · ' + page.total : '' }}</button>
        <button class="task-btn" :aria-pressed="demo" @click="demo = true">本机演示 · {{ demos.length }}</button>
      </div>
      <div v-if="!demo" class="history-filters task-panel">
        <input v-model="filters.q" type="search" aria-label="搜索任务" placeholder="搜索提问或任务 ID" />
        <select v-model="filters.mode" aria-label="任务模式"><option value="">全部模式</option><option v-for="(label, key) in modeLabels" :key="key" :value="key">{{ label }}</option></select>
        <select v-model="filters.status" aria-label="任务状态"><option value="">全部状态</option><option v-for="(label, key) in statuses" :key="key" :value="key">{{ label }}</option></select>
        <select v-model="filters.origin" aria-label="任务来源"><option value="">全部来源</option><option value="workspace">工作台</option><option value="catalog">商品咨询</option></select>
        <button class="task-btn" :disabled="loading" @click="refresh">刷新</button>
      </div>
      <p v-if="!demo && (loading || error)" role="status">{{ error || '正在读取任务…' }}</p>
      <div v-if="runs.length" class="task-panel table-card" :aria-busy="!demo && loading">
        <div class="table-scroll" tabindex="0" role="region" aria-label="任务记录">
          <table class="task-table">
            <thead>
              <tr>
                <th scope="col">任务名称</th>
                <th scope="col">类型</th>
                <th scope="col">状态</th>
                <th scope="col">创建时间</th>
                <th scope="col">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in runs" :key="item.id">
                <td>
                  <button type="button" class="task-title-btn" @click="navigate(path(item))">
                    {{ item.title }}
                  </button>
                  <div class="stage-meta">
                    <span :class="['source-chip', item.source === 'backend' ? 'is-backend' : '']">
                      {{ demo ? '本机演示' : page?.items.find(row => row.run_id === item.id)?.origin === 'catalog' ? '商品咨询' : '工作台' }}
                    </span>
                    <span v-if="!item.sessionId && item.source === 'demo'" class="stage-label">
                      {{ item.mode === 'document' ? '独立文档任务' : '状态展示示例' }}
                    </span>
                  </div>
                </td>
                <td>
                  <span class="mode-pill">{{ item.mode === 'document' ? '文档处理' : modeLabels[item.mode] }}</span>
                </td>
                <td>
                  <span :class="['task-badge', statusBadgeTone(item)]">
                    <span :class="['status-dot', { 'is-pulse': statusBadgeTone(item) === 'running' }]" aria-hidden="true"></span>
                    <span>{{ runStatusLabel(item) }}</span>
                  </span>
                </td>
                <td class="mono muted-cell"><time>{{ item.createdAt }}</time></td>
                <td>
                  <button type="button" class="action-pill" @click="navigate(path(item))">
                    {{ item.status === 'interrupted' ? '核对指引 →' : '查看详情 →' }}
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div v-else-if="demo || (!loading && !error)" class="task-panel empty-panel">
        <WorkbenchEmptyState icon="list-checks" :title="demo ? '本机暂无演示记录' : hasFilters ? '没有匹配的任务' : '暂无任务记录'"
          :description="!demo && hasFilters ? '试试更换关键词或放宽筛选条件。' : '可以回到工作台发起查询。'" action-label="回到工作台" action-href="#/workspace" />
      </div>
      <nav v-if="!demo && page" class="inline-actions" aria-label="任务记录分页">
        <button class="task-btn" :disabled="loading || number === 1" @click="previous">上一页</button>
        <span>第 {{ number }} 页 · 共 {{ page.total }} 条</span>
        <button class="task-btn" :disabled="loading || !page.next_cursor" @click="next">下一页</button>
      </nav>
    </div>

    <div v-else-if="run" class="detail-stack">
      <div class="detail-breadcrumb">
        <button type="button" class="task-btn" @click="navigate('/tasks')">
          <Icon name="arrow-left" :size="15" />
          <span>返回任务记录</span>
        </button>
        <span class="crumb-sep" aria-hidden="true">/</span>
        <span class="run-id-tag">{{ run.id }}</span>
      </div>

      <section :class="['task-panel', 'detail-hero', `accent-${statusBadgeTone(run)}`]">
        <div class="page-heading">
          <div class="detail-heading-copy">
            <span class="task-eyebrow">任务详情 · {{ sourceLabel(run.source, true) }}</span>
            <h1>{{ run.title }}</h1>
            <p>{{ run.createdAt }} · {{ run.mode === 'document' ? '独立文档任务' : modeLabels[run.mode] }}</p>
          </div>
          <span :class="['task-badge', statusBadgeTone(run)]">
            <span :class="['status-dot', { 'is-pulse': statusBadgeTone(run) === 'running' }]" aria-hidden="true"></span>
            <span>{{ runStatusLabel(run) }}</span>
          </span>
        </div>

        <div class="detail-meta-strip">
          <div class="meta-cell">
            <span>执行来源</span>
            <strong>{{ demo ? '本机演示' : origin === 'catalog' ? '商品咨询' : origin === 'workspace' ? '工作台' : sourceLabel(run.source, true) }}</strong>
          </div>
          <div class="meta-cell">
            <span>执行模式</span>
            <strong>{{ run.mode === 'document' ? '独立文档任务' : modeLabels[run.mode] }}</strong>
          </div>
          <div class="meta-cell">
            <span>执行步骤</span>
            <strong>{{ run.steps.length ? run.steps.length + ' 步' : '进度未知' }}</strong>
          </div>
          <div class="meta-cell">
            <span>输出结果块</span>
            <strong>{{ resultLabel(run) }}</strong>
          </div>
        </div>

        <div class="inline-actions">
          <button v-if="continuation" type="button" class="task-btn" @click="navigate('/tasks/' + continuation)">查看后续任务</button>
          <button v-if="run.sessionId" type="button" class="task-btn" @click="related(run)">
            {{ canContinue ? '前往补充' : '查看关联会话' }}
          </button>
          <button v-if="['queued', 'running'].includes(run.status)" type="button" class="task-btn task-btn-danger"
            :disabled="cancelling || run.displayFrozen" @click="demo ? cancelRun(run) : cancel()">{{ cancelLabel(run) }}</button>
          <button v-if="!demo" type="button" class="task-btn" @click="refresh">重新读取</button>
        </div>
        <p v-if="error" role="alert">{{ error }}</p>
      </section>

      <div v-if="run.note && run.status !== 'interrupted'" class="note-banner" role="status">
        <span>{{ run.note }}</span>
      </div>

      <RunDecisionSummary :run="run" @citation="$emit('citation', $event, run)" />

      <p
        v-if="!run.decisionSummary && run.source === 'backend' && ['completed', 'waiting_input'].includes(run.status) && !run.readDenied && !run.displayFrozen"
        class="muted-small"
      >
        本记录没有可展示的决策摘要，以已保存结果和实际来源为准。
      </p>

      <div v-if="run.error" class="alert-panel danger" role="alert">
        <h2>{{ run.blocks.length ? '任务返回错误' : '未取得结果' }}</h2>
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

      <section v-if="run.steps.length || run.source === 'backend'" class="steps-wrap">
        <RunSteps :run="run" :expanded="run.status === 'failed' || run.status === 'interrupted'" />
      </section>

      <section v-if="run.blocks.length" class="task-panel result-panel">
        <div class="section-head">
          <h2>执行结果与依据</h2>
          <span class="section-count">{{ run.blocks.length }} 块</span>
        </div>
        <ResultBlocks
          :blocks="run.blocks"
          :origin-run-id="run.source === 'backend' ? run.backendRunId : undefined"
          :selected-citation-id="selectedCitationId"
          :selected-citation-key="selectedCitationKey"
          :streaming="run.status === 'running'"
          :display-frozen="!!run.displayFrozen || !!run.readDenied || run.status === 'cancelling'"
          @preview="!run.displayFrozen && !run.readDenied && run.status !== 'cancelling' && $emit('preview', $event)"
          @citation="$emit('citation', $event, run)"
        />
      </section>

    </div>

    <div v-else class="task-panel empty-panel">
      <div class="empty-icon" aria-hidden="true"><Icon name="list-checks" :size="20" /></div>
      <h2 role="status">{{ loading ? '正在读取任务…' : error || '任务不可访问' }}</h2>
      <button v-if="error" class="task-btn" @click="refresh">重新读取</button>
      <button type="button" class="task-btn" @click="navigate('/tasks')">返回任务记录</button>
    </div>
  </section>
</template>

<style scoped>
.history-filters { display: flex; flex-wrap: wrap; gap: 10px; padding: 16px; }
.history-filters :is(input, select) { min-width: 0; max-width: 100%; background: var(--color-surface); color: var(--color-text); border: 1px solid var(--color-border-strong); border-radius: 8px; padding: 8px; }
.history-filters input { flex: 1 1 14rem; }
.task-btn[aria-pressed="true"] { font-weight: 700; box-shadow: inset 0 -2px currentColor; }

.tasks-shell {
  container: tasks / inline-size;
  grid-template-columns: minmax(0, 1fr);
  overflow-wrap: anywhere;
  max-width: 1200px;
  width: 100%;
  margin: 0 auto;
  display: grid;
  gap: 16px;
}

.list-stack,
.detail-stack {
  grid-template-columns: minmax(0, 1fr);
  display: grid;
  gap: 16px;
}

.task-panel {
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-panel, 12px);
  box-shadow: var(--shadow-card);
}

/* 按钮体系 */
.task-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 34px;
  padding: 0 13px;
  border-radius: var(--radius-control, 8px);
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-text);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color var(--duration-release) var(--ease-tactile), border-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), box-shadow var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.task-btn:hover:not(:disabled) {
  background: var(--color-surface-subtle);
  border-color: var(--color-secondary);
}
.task-btn-sm {
  height: 32px;
  padding: 0 11px;
  font-size: 12.5px;
}
.task-btn-primary {
  background: var(--color-primary);
  border-color: var(--color-primary);
  color: var(--color-on-primary);
  font-weight: 600;
}
.task-btn-primary:hover:not(:disabled) {
  background: var(--color-primary-hover);
  border-color: var(--color-primary-hover);
}
.task-btn-danger {
  border-color: var(--color-danger-border);
  background: var(--color-danger-bg);
  color: var(--color-danger);
  font-weight: 600;
}
.task-btn-danger:hover:not(:disabled) {
  background: var(--color-danger-bg);
  border-color: var(--color-danger-border);
}
.task-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

/* 状态徽章 */
.task-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 10px;
  border-radius: var(--radius-pill, 999px);
  font-size: 12px;
  font-weight: 600;
  line-height: 1.4;
  border: 1px solid transparent;
  white-space: nowrap;
}
.status-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
}
.status-dot.is-pulse {
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--color-primary) 20%, transparent);
}
.task-badge.completed {
  background: var(--color-success-bg);
  color: var(--color-success);
  border-color: var(--color-success-border);
}
.task-badge.running {
  background: var(--color-info-bg);
  color: var(--color-primary);
  border-color: var(--color-info-border);
}
.task-badge.warning {
  background: var(--color-warning-bg);
  color: var(--color-warning);
  border-color: var(--color-warning-border);
}
.task-badge.failed {
  background: var(--color-danger-bg);
  color: var(--color-danger);
  border-color: var(--color-danger-border);
}
.task-badge.neutral {
  background: var(--color-surface-subtle);
  color: var(--color-secondary);
  border-color: var(--color-border);
}

/* 页头 */
.page-heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}
.task-eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 600;
  color: var(--color-primary);
}
.page-heading h1 {
  margin: 4px 0 4px;
  font-size: 26px;
  font-weight: 650;
  color: var(--color-text);
}
.page-heading p {
  margin: 0;
  font-size: 13.5px;
  color: var(--color-secondary);
}

/* 表格 */
.table-card {
  overflow: hidden;
  min-width: 0;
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
.table-scroll:focus-visible { outline-offset: -3px; }
.task-table thead th {
  text-align: left;
  padding: 11px 16px;
  background: var(--color-canvas);
  color: var(--color-secondary);
  font-weight: 600;
  font-size: 12px;
  border-bottom: 1px solid var(--color-border);
  white-space: nowrap;
}
.task-table tbody td {
  padding: 13px 16px;
  border-bottom: 1px solid var(--color-border);
  vertical-align: middle;
  color: var(--color-text);
}
.task-table tbody tr {
  height: 64px;
}
.task-table tbody tr:last-child td {
  border-bottom: 0;
}
.task-table tbody tr:hover td {
  background: var(--color-surface-subtle);
}
.task-title-btn {
  display: block;
  text-align: left;
  border: 0;
  background: transparent;
  padding: 0;
  font-size: 13.5px;
  font-weight: 600;
  color: var(--color-text);
  cursor: pointer;
  line-height: 1.45;
}
.task-title-btn:hover {
  color: var(--color-primary);
}
.stage-meta {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 4px;
  flex-wrap: wrap;
}
.source-chip {
  font-size: 11px;
  font-weight: 500;
  padding: 1px 7px;
  border-radius: 4px;
  background: var(--color-surface-subtle);
  color: var(--color-muted);
}
.source-chip.is-backend {
  background: var(--color-selected);
  color: var(--color-primary);
}
.stage-label {
  font-size: 11.5px;
  color: var(--color-secondary);
}
.mode-pill {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 6px;
  background: var(--color-surface-subtle);
  color: var(--color-secondary);
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
}
.mono {
  font-family: var(--font-mono);
  font-size: 12.5px;
  font-variant-numeric: tabular-nums;
}
.muted-cell {
  color: var(--color-muted);
  white-space: nowrap;
}
.action-pill {
  display: inline-flex;
  align-items: center;
  padding: 4px 10px;
  border-radius: var(--radius-chip, 6px);
  border: 1px solid var(--color-primary-border);
  background: var(--color-selected);
  color: var(--color-primary);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.action-pill:hover {
  background: var(--color-primary);
  color: var(--color-on-primary);
}

/* 详情页 */
.detail-breadcrumb {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.crumb-sep {
  color: var(--color-border-strong);
  font-size: 12px;
}
.run-id-tag {
  font-family: var(--font-mono);
  font-size: 12px;
  color: var(--color-muted);
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  padding: 3px 9px;
  border-radius: 6px;
}

.detail-hero {
  padding: 20px 22px 18px;
  display: grid;
  gap: 16px;
  position: relative;
  overflow: hidden;
}
.detail-hero::before {
  content: '';
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  height: 3px;
  background: var(--color-primary);
}
.detail-hero.accent-completed::before { background: var(--color-success); }
.detail-hero.accent-warning::before { background: var(--color-warning); }
.detail-hero.accent-failed::before { background: var(--color-danger); }

.detail-heading-copy {
  min-width: 0;
  flex: 1;
}

.detail-meta-strip {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  padding-top: 14px;
  border-top: 1px solid var(--color-border);
}
.meta-cell {
  padding: 10px 12px;
  border-radius: 8px;
  background: var(--color-canvas);
  border: 1px solid var(--color-border);
  display: grid;
  gap: 3px;
}
.meta-cell span {
  font-size: 11.5px;
  color: var(--color-muted);
}
.meta-cell strong {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--color-text);
  font-variant-numeric: tabular-nums;
}

.inline-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding-top: 2px;
}

.note-banner {
  padding: 11px 14px;
  border-radius: 10px;
  background: var(--color-canvas);
  border: 1px solid var(--color-border);
  font-size: 13px;
  color: var(--color-secondary);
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
  background: var(--color-danger-bg);
  border: 1px solid var(--color-danger-border);
  border-left: 4px solid var(--color-danger);
  color: var(--color-danger);
}
.alert-panel.warning {
  background: var(--color-warning-bg);
  border: 1px solid var(--color-warning-border);
  border-left: 4px solid var(--color-warning);
  color: var(--color-warning);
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
  color: var(--color-text);
}
.cancel-panel p {
  margin: 0;
  font-size: 13px;
  color: var(--color-secondary);
}

.result-panel {
  grid-template-columns: minmax(0, 1fr);
  padding: 18px 20px;
  min-width: 0;
  display: grid;
  gap: 14px;
}
.section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--color-border);
}
.section-head h2 {
  margin: 0;
  font-size: 14.5px;
  font-weight: 700;
  color: var(--color-text);
}
.section-count {
  font-size: 12px;
  font-weight: 600;
  color: var(--color-muted);
  background: var(--color-surface-subtle);
  padding: 2px 8px;
  border-radius: var(--radius-pill, 999px);
}
.steps-wrap {
  min-width: 0;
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
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
  color: var(--color-secondary);
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.empty-panel h2 {
  margin: 4px 0 0;
  font-size: 15.5px;
  font-weight: 600;
  color: var(--color-text);
}
.empty-panel p {
  margin: 0;
  max-width: 440px;
  font-size: 13px;
  color: var(--color-secondary);
}

.muted-small {
  font-size: 12px;
  color: var(--color-muted);
  margin: 0;
}

@container tasks (max-width: 900px) {
  .detail-meta-strip { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@container tasks (max-width: 720px) {
  .page-heading h1 { font-size: 22px; }
  .detail-heading-copy { flex-basis: 100%; }
  .history-filters {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    padding: 12px;
    gap: 8px;
  }
  .history-filters input { grid-column: 1 / -1; font-size: 16px; }
  .history-filters :is(input, select), .task-btn, .action-pill { min-height: 44px; }
  .table-scroll .task-table { display: block; min-width: 0; }
  .task-table thead {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
  }
  .task-table tbody { display: block; }
  .task-table tbody tr {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 8px;
    height: auto;
    padding: 14px;
    border-bottom: 1px solid var(--color-border);
    align-items: center;
  }
  .task-table tbody tr:last-child { border-bottom: 0; }
  .task-table tbody td { min-width: 0; padding: 0; border: 0; }
  .task-table td:first-child { grid-column: 1 / -1; }
  .task-title-btn { font-size: 15px; overflow-wrap: anywhere; }
  .task-table td:nth-child(3), .task-table td:last-child { justify-self: end; }
  .task-table .muted-cell { white-space: normal; }
  .detail-hero, .result-panel, .empty-panel { padding: 14px; }
}
@container tasks (max-width: 360px) {
  .history-filters, .detail-meta-strip { grid-template-columns: minmax(0, 1fr); }
  .inline-actions { gap: 6px; }
  .task-btn { white-space: normal; height: auto; padding: 8px; }
}
</style>
