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
import { PAGE_SIZE } from '../services/pagination'

const props = defineProps<{ runId?: string; selectedCitationId?: string; selectedCitationKey?: string }>()
defineEmits<{ citation: [citation: Citation, run?: import('../types').Run] }>()

const category = ref('all')
const statusTab = ref<'all' | 'active' | 'completed' | 'attention'>('all')
const keyword = ref('')
const offset = ref(0)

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

const categoryCounts = computed(() => ({
  all: allRuns.value.length,
  conversations: allRuns.value.filter(r => r.mode !== 'document').length,
  documents: allRuns.value.filter(r => r.mode === 'document').length,
}))

const hasActiveFilter = computed(() => category.value !== 'all' || statusTab.value !== 'all' || Boolean(keyword.value.trim()))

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
const pagedRuns = computed(() => runs.value.slice(offset.value, offset.value + PAGE_SIZE))
watch([category, statusTab, keyword], () => { offset.value = 0 })
watch(() => runs.value.length, length => { if (offset.value >= length) offset.value = Math.max(0, Math.ceil(length / PAGE_SIZE) - 1) * PAGE_SIZE })

function resetFilters() {
  category.value = 'all'
  statusTab.value = 'all'
  keyword.value = ''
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

onMounted(() => { void restoreCatalogThread() })
onBeforeUnmount(stopCatalogObservation)
</script>

<template>
  <section class="page-view tasks-shell" data-no-tap-feedback>
    <div v-if="!runId" class="list-stack">
      <header class="page-heading">
        <div>
          <span class="task-eyebrow">
            <Icon name="list-checks" :size="13" />
            <span>任务与结果回溯</span>
          </span>
          <h1>任务记录</h1>
          <p>查看当前浏览器已记录的任务与结果，来源以各条记录标识为准。</p>
        </div>
        <span class="task-badge neutral">本地会话记录</span>
      </header>

      <section class="v2-volume-grid" aria-label="任务总量概览">
        <button type="button" :class="['v2-volume-card', { active: statusTab === 'all' }]" @click="statusTab = 'all'">
          <span class="vol-label">全部任务</span>
          <strong>{{ volumeStats.total }}</strong>
          <span class="vol-sub">当前浏览器已留存</span>
        </button>
        <button type="button" :class="['v2-volume-card', { active: statusTab === 'active' }]" @click="statusTab = 'active'">
          <span class="vol-label">处理中 / 待补充</span>
          <strong class="is-info">{{ volumeStats.active }}</strong>
          <span class="vol-sub">排队、运行或等待输入</span>
        </button>
        <button type="button" :class="['v2-volume-card', { active: statusTab === 'completed' }]" @click="statusTab = 'completed'">
          <span class="vol-label">已完成</span>
          <strong class="is-success">{{ volumeStats.completed }}</strong>
          <span class="vol-sub">可查看完整结果与依据</span>
        </button>
        <button type="button" :class="['v2-volume-card', { active: statusTab === 'attention' }]" @click="statusTab = 'attention'">
          <span class="vol-label">异常 / 已取消</span>
          <strong :class="volumeStats.attention > 0 ? 'is-warn' : ''">{{ volumeStats.attention }}</strong>
          <span class="vol-sub">失败、中断或人工取消</span>
        </button>
      </section>

      <div class="v2-filter-bar">
        <div class="tabs" role="tablist" aria-label="任务类型筛选">
          <button
            v-for="item in [
              { id: 'all', label: '全部类型', count: categoryCounts.all },
              { id: 'conversations', label: '对话任务', count: categoryCounts.conversations },
              { id: 'documents', label: '文档处理', count: categoryCounts.documents },
            ]"
            :key="item.id"
            type="button"
            role="tab"
            :aria-selected="category === item.id"
            :class="{ selected: category === item.id }"
            @click="category = item.id"
          >
            <span>{{ item.label }}</span>
            <span class="tab-count">{{ item.count }}</span>
          </button>
        </div>
        <div class="filter-right">
          <div class="input-box">
            <Icon name="search" :size="15" class="search-icon" />
            <input v-model="keyword" type="search" placeholder="按任务标题筛选…" aria-label="按任务标题筛选" />
            <button
              v-if="keyword"
              type="button"
              class="input-clear"
              aria-label="清空标题筛选"
              @click="keyword = ''"
            >
              <Icon name="x" :size="12" />
            </button>
          </div>
          <button v-if="hasActiveFilter" type="button" class="task-btn task-btn-sm" @click="resetFilters">重置筛选</button>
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
                  <button type="button" class="task-title-btn" @click="navigate(`/tasks/${item.id}`)">
                    {{ item.title }}
                  </button>
                  <div class="stage-meta">
                    <span :class="['source-chip', item.source === 'backend' ? 'is-backend' : '']">
                      {{ sourceLabel(item.source) }}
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
                <td class="mono muted-cell">{{ item.createdAt }}</td>
                <td>
                  <button type="button" class="action-pill" @click="navigate(`/tasks/${item.id}`)">
                    {{ item.status === 'interrupted' ? '核对指引 →' : '查看详情 →' }}
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div v-else class="task-panel empty-panel">
        <WorkbenchEmptyState
          icon="list-checks"
          :title="hasActiveFilter ? '当前筛选条件下没有匹配的任务' : '当前分类还没有任务记录'"
          description="任务记录来自当前浏览器会话。完成一次知识问答、智能问数或客服只读查询后，结果会出现在这里。"
          action-label="回到工作台"
          action-href="#/workspace"
        />
        <button v-if="hasActiveFilter" type="button" class="task-btn task-btn-sm" @click="resetFilters">清空筛选条件</button>
      </div>

      <nav v-if="runs.length" class="inline-actions" aria-label="任务记录分页"><button class="button secondary" :disabled="offset === 0" @click="offset = Math.max(0, offset - PAGE_SIZE)">上一页</button><span>第 {{ Math.floor(offset / PAGE_SIZE) + 1 }} 页 · 每页 {{ PAGE_SIZE }} 条已加载记录</span><button class="button secondary" :disabled="offset + PAGE_SIZE >= runs.length" @click="offset += PAGE_SIZE">下一页</button></nav>
      <p class="muted-small">本页不是全量服务端审计记录。业务结果不确定时先核对，不提供通用重跑；演示记录不代表真实业务执行。</p>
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
            <strong>{{ sourceLabel(run.source, true) }}</strong>
          </div>
          <div class="meta-cell">
            <span>执行模式</span>
            <strong>{{ run.mode === 'document' ? '独立文档任务' : modeLabels[run.mode] }}</strong>
          </div>
          <div class="meta-cell">
            <span>执行步骤</span>
            <strong>{{ run.steps.length }} 步</strong>
          </div>
          <div class="meta-cell">
            <span>输出结果块</span>
            <strong>{{ run.blocks.length }} 块</strong>
          </div>
        </div>

        <div
          v-if="run.sessionId || ['queued', 'running', 'cancelling'].includes(run.status) || (run.status === 'failed' && ['analytics', 'knowledge', 'auto'].includes(run.mode))"
          class="inline-actions"
        >
          <button v-if="run.sessionId" type="button" class="task-btn" @click="navigate(`/sessions/${run.sessionId}`)">
            <span>查看关联会话</span>
            <Icon name="chevron-right" :size="14" />
          </button>
          <button
            v-if="['queued', 'running', 'cancelling'].includes(run.status)"
            type="button"
            class="task-btn task-btn-danger"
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
          @citation="$emit('citation', $event, run)"
        />
      </section>

      <section v-if="run.steps.length || run.source === 'backend'" class="steps-wrap">
        <RunSteps :run="run" :expanded="run.status === 'failed' || run.status === 'interrupted'" />
      </section>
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
/* Localized tactile feedback without global wave ripple */
.v2-volume-card {
  position: relative;
  overflow: hidden;
  transition: border-color 150ms ease, background-color 150ms ease, transform 120ms ease;
}
.v2-volume-card::before {
  content: '';
  position: absolute;
  left: 0;
  right: 0;
  top: 0;
  height: 3px;
  background: var(--color-primary);
  transform: scaleX(0);
  transform-origin: left;
  transition: transform 180ms ease;
}
.v2-volume-card.active::before {
  transform: scaleX(1);
}
.v2-volume-card:active {
  transform: scale(0.99);
}
.action-pill {
  transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease, transform 140ms ease;
}
.action-pill:hover {
  transform: translateX(2px);
}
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
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-panel, 12px);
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
  font-size: 21px;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: var(--color-text);
}
.page-heading p {
  margin: 0;
  font-size: 13.5px;
  color: var(--color-secondary);
}

/* 4 栏总量卡片 */
.v2-volume-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}
.v2-volume-card {
  text-align: left;
  padding: 15px 17px;
  border-radius: var(--radius-panel, 12px);
  border: 1px solid var(--color-border);
  background: var(--color-surface);
  display: grid;
  gap: 4px;
  cursor: pointer;
  transition: border-color 140ms ease, background-color 140ms ease, box-shadow 140ms ease;
}
.v2-volume-card:hover {
  border-color: var(--color-primary-border);
  box-shadow: var(--shadow-card-hover);
}
.v2-volume-card.active {
  border-color: var(--color-primary);
  background: var(--color-surface-subtle);
}
.vol-label {
  font-size: 12px;
  color: var(--color-muted);
  font-weight: 500;
}
.v2-volume-card.active .vol-label {
  color: var(--color-primary);
  font-weight: 600;
}
.v2-volume-card strong {
  font-size: 24px;
  font-weight: 700;
  color: var(--color-text);
  font-variant-numeric: tabular-nums;
  line-height: 1.2;
}
.v2-volume-card strong.is-info { color: var(--color-primary); }
.v2-volume-card strong.is-success { color: var(--color-success); }
.v2-volume-card strong.is-warn { color: var(--color-warning); }
.vol-sub {
  font-size: 11.5px;
  color: var(--color-secondary);
}

/* 筛选条 */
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
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-control, 8px);
}
.tabs button {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  border: 1px solid transparent;
  background: transparent;
  color: var(--color-secondary);
  font-size: 13px;
  font-weight: 500;
  padding: 5px 12px;
  border-radius: var(--radius-chip, 6px);
  cursor: pointer;
  transition: background-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.tabs button:hover {
  color: var(--color-text);
}
.tabs button.selected {
  background: var(--color-surface);
  color: var(--color-primary);
  border-color: var(--color-border);
  font-weight: 600;
  box-shadow: 0 1px 2px color-mix(in srgb, var(--color-shadow) 5%, transparent);
}
.tab-count {
  font-family: var(--font-mono);
  font-size: 11px;
  padding: 0 6px;
  border-radius: var(--radius-pill, 999px);
  background: color-mix(in srgb, var(--color-shadow) 6%, transparent);
  color: var(--color-muted);
}
.tabs button.selected .tab-count {
  background: var(--color-selected);
  color: var(--color-primary);
}

.filter-right {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.input-box {
  display: flex;
  align-items: center;
  gap: 8px;
  background: var(--color-surface);
  border: 1px solid var(--color-border-strong);
  border-radius: var(--radius-control, 8px);
  padding: 0 10px;
  min-width: 260px;
  transition: border-color 140ms ease, box-shadow 140ms ease;
}
.input-box:focus-within {
  border-color: var(--color-primary);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--color-primary) 12%, transparent);
}
.search-icon {
  color: var(--color-secondary);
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
  color: var(--color-text);
  padding: 7px 0;
}
.input-box input:focus,
.input-box input:focus-visible {
  border: 0;
  outline: none;
  box-shadow: none;
}
.input-clear {
  width: 20px;
  height: 20px;
  border: 0;
  border-radius: 50%;
  background: var(--color-surface-subtle);
  color: var(--color-muted);
  display: grid;
  place-items: center;
  cursor: pointer;
  flex-shrink: 0;
}
.input-clear:hover {
  color: var(--color-text);
}

/* 表格 */
.table-card {
  overflow: hidden;
  min-height: 360px;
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

@media (max-width: 900px) {
  .v2-volume-grid,
  .detail-meta-strip {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 720px) {
  .input-box {
    min-width: 100%;
  }
  .filter-right {
    width: 100%;
  }
}
</style>
