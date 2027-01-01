<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { activeRun, caseActionsLocked, caseCommandPending, createSession, pendingInput, restoreSession, serviceCases,
  runStatusClass, runStatusLabel, session, sessionRecovery, state, updateCase } from '../platform'
import { serviceCaseLabel, type ServiceCase } from '../services/unified'

const current = computed(() => serviceCases[session.value.id])
const latest = computed(() => state.runs.find(run => run.sessionId === session.value.id && run.mode === 'auto' && run.source === 'backend'))
const pending = computed(() => caseCommandPending[session.value.id])
const review = ref<{ operation: 'confirm-resolution' | 'close'; current: ServiceCase }>()
const region = ref<HTMLElement>()
const returnButton = ref<HTMLButtonElement>()
const confirmTrigger = ref<HTMLButtonElement>()
const closeTrigger = ref<HTMLButtonElement>()

const canConfirm = computed(() => current.value?.status === 'answered' && !!current.value.answer_run_id
  && latest.value?.status === 'completed' && (latest.value.backendRunId ?? latest.value.id) === current.value.answer_run_id
  && !pendingInput.value)
const explanation = computed(() => {
  if (!current.value) return ''
  if (pending.value) return '正在等待服务端回执，问题状态尚未提前更新。请勿重复提交。'
  if (activeRun.value) return '新一轮只读查询尚未结束，旧答复暂不可确认。请等待当前结果或请求取消。'
  switch (current.value.status) {
    case 'open': return '当前问题仍在处理中；查询任务结束不等于问题已解决。'
    case 'waiting_input': return '请只回答当前澄清问题。结束跟进会放弃这次选择，但不会取消订单。'
    case 'answered': return '本次查询已答复，不代表问题已解决。核对当前答复后，可以确认解决或继续只读追问。'
    case 'needs_review': return '当前结果仍需核查，不能确认解决。可以补充问题继续查询，或结束跟进。'
    case 'resolved': return '已收到用户确认解决的服务端记录。可归档此问题；新问题请新建会话。'
    case 'closed': return current.value.close_reason === 'archived_resolved'
      ? '服务端记录表明，此问题此前已由用户确认解决并归档。旧消息只读。'
      : current.value.close_reason === 'user_ended'
        ? '已结束跟进，但没有确认问题已解决。旧消息只读；这不表示订单取消或售后申请完成。'
        : '当前问题已关闭，但未提供可识别的关闭原因，不能判断是否曾确认解决。旧消息只读。'
  }
})
const reviewTitle = computed(() => review.value?.operation === 'confirm-resolution' ? '确认当前答复已解决问题？'
  : review.value?.current.status === 'resolved' ? '归档已确认解决的问题？' : '结束跟进，但不标记为已解决？')
const reviewAction = computed(() => review.value?.operation === 'confirm-resolution' ? '确认已解决'
  : review.value?.current.status === 'resolved' ? '确认归档' : '确认结束跟进')
const caseKey = computed(() => [session.value.id, current.value?.case_id, current.value?.version, current.value?.status, current.value?.answer_run_id].join(':'))
watch(caseKey, () => { review.value = undefined })
watch(caseActionsLocked, locked => { if (locked && !pending.value) review.value = undefined })

function beginReview(operation: 'confirm-resolution' | 'close') {
  if (!current.value || caseActionsLocked.value || (operation === 'confirm-resolution' && !canConfirm.value)) return
  review.value = { operation, current: { ...current.value } }
  void nextTick(() => returnButton.value?.focus())
}
function cancelReview() {
  if (pending.value) return
  const trigger = review.value?.operation === 'confirm-resolution' ? confirmTrigger : closeTrigger
  review.value = undefined
  void nextTick(() => (trigger.value ?? region.value)?.focus())
}
async function submitReview() {
  const selected = review.value
  if (!selected || caseActionsLocked.value) return
  const owner = session.value.id
  await updateCase(selected.operation, selected.current)
  if (owner !== session.value.id || (review.value && review.value !== selected)) return
  review.value = undefined
  void nextTick(() => region.value?.isConnected && region.value.focus({ preventScroll: true }))
}
</script>

<template>
  <section v-if="current" ref="region" class="service-case-card" aria-label="当前服务问题" :aria-busy="!!pending" tabindex="-1">
    <div :key="current.status" class="case-state-labels">
      <strong>问题状态：{{ serviceCaseLabel(current) }}</strong>
      <span v-if="latest" :class="['badge', runStatusClass(latest)]">本次查询：{{ runStatusLabel(latest) }}</span>
      <span v-if="current.demo" class="badge subtle">演示业务数据</span>
      <span class="boundary-pill">订单只读</span>
    </div>
    <p role="status">{{ explanation }}</p>
    <p v-if="current.status === 'waiting_input' && pendingInput?.source === 'auto'" class="case-current-question">当前问题：{{ pendingInput.question }}</p>
    <p v-if="pending" role="status">{{ pending === 'confirm-resolution' ? '正在提交解决确认' : '正在提交关闭或归档' }}，尚未确认成功。</p>
    <div v-if="review" class="case-command-review" aria-label="本地操作核对" @keydown.esc.prevent.stop="cancelReview">
      <h3>{{ reviewTitle }}</h3>
      <p>{{ review.operation === 'confirm-resolution' ? '仅确认当前答复已解决您的问题。' : review.current.status === 'resolved' ? '保留此前已确认解决的记录，并关闭继续提交入口。' : '关闭当前跟进并放弃尚未完成的澄清，不会记录为已解决。' }}该操作仅更新服务问题，不取消订单、修改地址或提交售后。</p>
      <div class="inline-actions wrap">
        <button ref="returnButton" class="button secondary" :disabled="!!pending" @click="cancelReview">返回</button>
        <button class="button primary" :disabled="caseActionsLocked" @click="submitReview">{{ pending ? '等待服务端回执' : reviewAction }}</button>
      </div>
      <small>返回不发送请求；状态仅在服务端回执并读取当前记录后更新。</small>
    </div>
    <div v-else class="inline-actions wrap">
      <button v-if="canConfirm" ref="confirmTrigger" class="button secondary" :disabled="caseActionsLocked" @click="beginReview('confirm-resolution')">确认问题已解决</button>
      <button v-if="current.status !== 'closed'" ref="closeTrigger" class="button secondary" :disabled="caseActionsLocked" @click="beginReview('close')">{{ current.status === 'resolved' ? '归档问题' : '结束跟进（不代表已解决）' }}</button>
      <button v-if="['resolved', 'closed'].includes(current.status)" class="button secondary" :disabled="!!pending" @click="createSession()">新建会话提出新问题</button>
      <button v-if="!activeRun" class="text-button" :disabled="caseActionsLocked" @click="restoreSession(session.id, true)">重新读取状态</button>
    </div>
    <small v-if="sessionRecovery[session.id]?.status === 'error'">结果待核对，不会自动重放操作。</small>
    <small>此处仅跟进服务问题，无法办理退款、改址、取消订单或提交售后申请。</small>
  </section>
</template>

<style scoped>
.service-case-card { min-width: 0; overflow-wrap: anywhere; container-type: inline-size; }
.boundary-pill {
  padding: 2px 8px;
  border: 1px solid var(--color-primary-border);
  border-radius: 6px;
  background: var(--color-selected);
  color: var(--color-primary);
  font-size: 13px;
}
@container (max-width: 420px) {
  .service-case-card .inline-actions { display: grid; grid-template-columns: minmax(0, 1fr); }
  .inline-actions > button { width: 100%; min-height: 44px; }
}
</style>
