<script setup lang="ts">
import { computed, ref } from 'vue'
import { cancelRun, modeLabels, navigate, send, state, statusLabels } from '../platform'
import type { Citation } from '../types'
import Icon from '../components/Icon.vue'
import ResultBlocks from '../components/ResultBlocks.vue'
import RunSteps from '../components/RunSteps.vue'

const props = defineProps<{ runId?: string }>()
defineEmits<{ citation: [citation: Citation] }>()
const category = ref('all')
const runs = computed(() => state.runs.filter(run => category.value === 'all' || (category.value === 'documents' ? run.mode === 'document' : run.mode !== 'document')))
const run = computed(() => state.runs.find(item => item.id === props.runId))
</script>

<template>
  <section class="page-view">
    <template v-if="!runId">
      <div class="page-heading"><div><span class="eyebrow plain">任务与结果</span><h1>每一步执行，都可以回看</h1><p>在一处查看对话任务、独立文档处理与最终结果。</p></div><span class="badge subtle">演示记录</span></div>
      <div class="tabs"><button v-for="item in [{ id: 'all', label: '全部任务' }, { id: 'conversations', label: '对话任务' }, { id: 'documents', label: '文档处理' }]" :key="item.id" :class="{ selected: category === item.id }" @click="category = item.id">{{ item.label }}</button></div>
      <div class="panel table-scroll"><table><thead><tr><th>任务名称</th><th>类型</th><th>状态</th><th>创建时间</th><th>操作</th></tr></thead><tbody><tr v-for="item in runs" :key="item.id"><td><button class="task-title" @click="navigate(`/tasks/${item.id}`)">{{ item.title }}</button><small v-if="!item.sessionId" class="stage-label">{{ item.mode === 'document' ? '独立文档任务' : '状态展示示例' }}</small></td><td>{{ item.mode === 'document' ? '文档处理' : modeLabels[item.mode] }}</td><td><span :class="['badge', item.status]"><span :class="['status-dot', item.status]"></span>{{ statusLabels[item.status] }}</span></td><td class="muted small">{{ item.createdAt }}</td><td><button class="text-button" @click="navigate(`/tasks/${item.id}`)">{{ item.status === 'interrupted' ? '核对指引' : '查看详情' }} <Icon name="chevron-right" :size="14" /></button></td></tr><tr v-if="!runs.length"><td colspan="5" class="empty-cell">当前分类还没有演示任务。</td></tr></tbody></table></div><p class="page-footnote">业务结果不确定时先核对，不提供通用重跑。原型中的状态不代表真实业务执行。</p>
    </template>
    <template v-else-if="run">
      <button class="text-button back-link" @click="navigate('/tasks')"><Icon name="arrow-left" :size="16" />返回任务记录</button>
      <div class="page-heading"><div><span class="eyebrow plain">任务详情 · 演示内容</span><h1>{{ run.title }}</h1><p>{{ run.createdAt }} · {{ run.mode === 'document' ? '独立文档任务' : modeLabels[run.mode] }}</p></div><span :class="['badge', run.status]">{{ statusLabels[run.status] }}</span></div>
      <div class="inline-actions task-actions"><button v-if="run.sessionId" class="button secondary" @click="navigate(`/sessions/${run.sessionId}`)">查看关联会话</button><button v-if="['queued', 'running', 'cancelling'].includes(run.status)" class="button secondary" :disabled="run.status === 'cancelling'" @click="cancelRun(run)">{{ run.status === 'cancelling' ? '取消处理中' : '请求取消' }}</button><button v-if="run.status === 'failed' && ['analytics', 'knowledge', 'auto'].includes(run.mode)" class="button secondary" @click="send(run.title, run.mode === 'document' ? 'auto' : run.mode)">重新提交只读查询</button></div>
      <RunSteps v-if="run.steps.length" :run="run" expanded />
      <div v-if="run.error" class="panel error-panel"><h2>未取得结果</h2><p>{{ run.error }}</p></div>
      <div v-if="run.status === 'interrupted'" class="panel warning-panel"><h2>需核对业务结果</h2><p>{{ run.note }}</p><p class="muted small">正式系统中应按稳定业务标识核对现状，原型不执行真实重试或回滚。</p></div>
      <div v-if="run.status === 'cancelled'" class="panel"><h2>演示任务已取消</h2><p class="muted">取消发生在模拟步骤边界；没有真实外部操作被执行或回滚。</p></div>
      <div v-if="run.blocks.length" class="panel"><ResultBlocks :blocks="run.blocks" @citation="$emit('citation', $event)" /></div>
    </template>
    <div v-else class="empty-state"><h1>没有找到这个任务</h1><p>请从任务记录重新选择。</p><button class="button secondary" @click="navigate('/tasks')">返回任务记录</button></div>
  </section>
</template>
