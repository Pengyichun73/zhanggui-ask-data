<script setup lang="ts">
import { computed, ref } from 'vue'
import { activeRun, attach, cancelRun, cancelLabel, caseActionsLocked, caseCommandPending, caseSessionReadOnly, modeLabels, pendingInput, send, serviceCases, session, sessionRecovery } from '../platform'
import type { Mode } from '../types'
import Icon from './Icon.vue'
import AppSelect from './AppSelect.vue'

withDefaults(defineProps<{ showModePicker?: boolean }>(), { showModePicker: true })
const picker = ref<HTMLInputElement>()
const modes = Object.keys(modeLabels) as Mode[]
const quickPrompts = [
  '统计近 30 天各地区销售总额',
  '对比热门工控型号核心规格',
  '查询本人最近订单的物流状态',
]
function applyQuickPrompt(text: string) {
  if (locked.value || activeRun.value) return
  session.value.draft = text
  document.getElementById('task-input')?.focus()
}
const locked = computed(() => caseSessionReadOnly.value || !!caseCommandPending[session.value.id]
  || (!!serviceCases[session.value.id] && ['loading', 'error'].includes(sessionRecovery[session.value.id]?.status ?? '')))
function onFiles(event: Event) { attach((event.target as HTMLInputElement).files); (event.target as HTMLInputElement).value = '' }
function onInputKeydown(event: KeyboardEvent) {
  if (event.key !== 'Enter' || event.isComposing || event.keyCode === 229
    || event.shiftKey || event.ctrlKey || event.altKey || event.metaKey) return
  event.preventDefault()
  void send()
}
</script>

<template>
  <div class="composer-wrap">
    <div v-if="!session.draft && !activeRun && !locked" class="composer-quick-pills" aria-label="快捷提问">
      <button v-for="prompt in quickPrompts" :key="prompt" type="button" class="composer-quick-pill" @click="applyQuickPrompt(prompt)">{{ prompt }}</button>
    </div>
    <form class="composer composer-v2" @submit.prevent="send()">
      <div v-if="session.attachments.length" class="attachments">
        <span v-for="file in session.attachments" :key="file.id" class="attachment">
          <Icon name="file-text" :size="16" />{{ file.name }}
          <button type="button" :aria-label="`移除附件 ${file.name}`" @click="session.attachments = session.attachments.filter(item => item.id !== file.id)"><Icon name="x" :size="14" /></button>
        </span>
      </div>
      <label class="sr-only" for="task-input">任务描述</label>
      <textarea id="task-input" v-model="session.draft" rows="2" :disabled="locked" aria-describedby="composer-note" :placeholder="caseSessionReadOnly ? '当前问题已结束，新问题请新建会话' : pendingInput?.question ?? '描述你要完成的任务，或登记附件…'" @keydown="onInputKeydown"></textarea>
      <div class="composer-toolbar">
        <div class="inline-actions">
          <button class="quiet" type="button" :disabled="locked" @click="picker?.click()"><Icon name="paperclip" :size="18" /><span>登记附件</span></button>
          <AppSelect v-if="showModePicker" v-model="session.mode" aria-label="本次任务模式" size="sm" :disabled="!!activeRun || !!pendingInput || !!serviceCases[session.id]" :options="modes.map(mode => ({ value: mode, label: modeLabels[mode] }))" />
        </div>
        <button v-if="activeRun" class="button secondary" type="button" :disabled="['requesting', 'accepted'].includes(activeRun.cancelControl ?? '')" @click="cancelRun(activeRun)">{{ cancelLabel(activeRun) }}</button>
        <button v-else class="button primary send-button" type="submit" :disabled="locked || (!!serviceCases[session.id] && caseActionsLocked) || !session.draft.trim()"><span>发送</span><Icon name="arrow-up" :size="18" /></button>
      </div>
    </form>
    <input ref="picker" class="sr-only" type="file" multiple accept=".pdf,.md,.txt,.docx,.xlsx,.xls" @change="onFiles" />
    <p id="composer-note" class="composer-note">Enter 发送，Shift + Enter 换行；输入法选词确认不会发送。附件仅登记、不上传，写入类业务暂未开放；统一服务仅使用已确认适用的资料。</p>
    <p v-if="activeRun?.displayFrozen" class="composer-note" role="status">{{ activeRun.note ?? '已停止本地显示，正在确认后端停止状态。' }}</p>
  </div>
</template>
