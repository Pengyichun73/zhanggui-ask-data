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

const locked = computed(() =>
  caseSessionReadOnly.value
  || !!caseCommandPending[session.value.id]
  || (!!serviceCases[session.value.id] && ['loading', 'error'].includes(sessionRecovery[session.value.id]?.status ?? '')),
)

function applyQuickPrompt(text: string) {
  if (locked.value || activeRun.value) return
  session.value.draft = text
  document.getElementById('task-input')?.focus()
}
function onFiles(event: Event) {
  attach((event.target as HTMLInputElement).files)
  ;(event.target as HTMLInputElement).value = ''
}
function onInputKeydown(event: KeyboardEvent) {
  if (event.key !== 'Enter' || event.isComposing || event.keyCode === 229
    || event.shiftKey || event.ctrlKey || event.altKey || event.metaKey) return
  event.preventDefault()
  void send()
}
</script>

<template>
  <div class="composer-dock">
    <div class="composer-inner">
      <div v-if="!session.draft && !activeRun && !locked" class="quick-pills" aria-label="快捷追问">
        <button v-for="prompt in quickPrompts" :key="prompt" type="button" class="quick-pill" @click="applyQuickPrompt(prompt)">{{ prompt }}</button>
      </div>

      <form class="composer-box" @submit.prevent="send()">
        <div v-if="session.attachments.length" class="attachments">
          <span v-for="file in session.attachments" :key="file.id" class="attachment">
            <Icon name="file-text" :size="15" />{{ file.name }}
            <button type="button" :aria-label="`移除附件 ${file.name}`" @click="session.attachments = session.attachments.filter(item => item.id !== file.id)"><Icon name="x" :size="14" /></button>
          </span>
        </div>

        <label class="sr-only" for="task-input">任务描述</label>
        <textarea
          id="task-input"
          v-model="session.draft"
          rows="2"
          :disabled="locked"
          aria-describedby="composer-note"
          :placeholder="caseSessionReadOnly ? '当前问题已结束，新问题请新建会话' : pendingInput?.question ?? '输入问题，自动协同知识库、经营问数与只读订单服务…'"
          @keydown="onInputKeydown"
        ></textarea>

        <div class="composer-bar">
          <div class="composer-tools">
            <button class="tool-btn" type="button" :disabled="locked" @click="picker?.click()">
              <Icon name="paperclip" :size="15" />
              <span>登记附件</span>
            </button>
            <AppSelect
              v-if="showModePicker"
              v-model="session.mode"
              aria-label="本次任务模式"
              size="sm"
              :disabled="!!activeRun || !!pendingInput || !!serviceCases[session.id]"
              :options="modes.map(mode => ({ value: mode, label: modeLabels[mode] }))"
            />
            <span v-else class="badge">自动路由</span>
          </div>

          <button
            v-if="activeRun"
            class="button secondary"
            type="button"
            :disabled="['requesting', 'accepted'].includes(activeRun.cancelControl ?? '')"
            @click="cancelRun(activeRun)"
          >{{ cancelLabel(activeRun) }}</button>
          <button
            v-else
            class="button primary composer-send-btn"
            type="submit"
            :disabled="locked || (!!serviceCases[session.id] && caseActionsLocked) || !session.draft.trim()"
          >
            <span>发送</span>
            <Icon name="arrow-up" :size="14" />
          </button>
        </div>
      </form>

      <input ref="picker" class="sr-only" type="file" multiple accept=".pdf,.md,.txt,.docx,.xlsx,.xls" @change="onFiles" />
      <p id="composer-note" class="composer-foot">Enter 发送 · Shift + Enter 换行 · 仅基于已授权资料与只读业务数据作答</p>
      <p v-if="activeRun?.displayFrozen" class="composer-foot" role="status">{{ activeRun.note ?? '已停止本地显示，正在确认后端停止状态。' }}</p>
    </div>
  </div>
</template>

<style scoped>
.composer-dock {
  flex-shrink: 0;
  padding: 8px 24px 16px;
  background: #f8fafc;
}
.composer-inner {
  width: 100%;
  max-width: 820px;
  margin: 0 auto;
  display: grid;
  gap: 8px;
}
.quick-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.quick-pill {
  padding: 4px 11px;
  border-radius: 999px;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #475569;
  font-size: 12px;
  cursor: pointer;
  transition: border-color 140ms ease, color 140ms ease, background-color 140ms ease;
}
.quick-pill:hover {
  border-color: #bfdbfe;
  background: #eff6ff;
  color: #2563eb;
}

.composer-box {
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 12px;
  padding: 12px 14px 10px;
  display: grid;
  gap: 8px;
  box-shadow: none;
  transition: border-color 140ms ease, box-shadow 140ms ease;
}
.composer-box:hover {
  border-color: #94a3b8;
}
.composer-box:focus-within {
  border-color: #2563eb;
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12);
}
.composer-box textarea {
  width: 100%;
  min-height: 46px;
  max-height: 140px;
  resize: none;
  border: 0;
  outline: none;
  box-shadow: none;
  background: transparent;
  color: #0f172a;
  font-size: 14px;
  line-height: 1.55;
  padding: 0;
}
.composer-box textarea:focus,
.composer-box textarea:focus-visible {
  outline: none;
  border: 0;
  box-shadow: none;
}
.composer-box textarea::placeholder {
  color: #94a3b8;
}
.composer-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.composer-tools {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  flex-wrap: wrap;
}
.tool-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 9px;
  border-radius: 6px;
  border: 1px solid transparent;
  background: transparent;
  color: #475569;
  font-size: 12.5px;
  cursor: pointer;
}
.tool-btn:hover:not(:disabled) {
  background: #f1f5f9;
  color: #0f172a;
}
.composer-send-btn {
  min-height: 34px;
  height: 34px;
  padding: 0 13px;
  border-radius: 8px;
}
.composer-foot {
  margin: 0;
  text-align: center;
  font-size: 11.5px;
  color: #94a3b8;
}

@media (max-width: 720px) {
  .composer-dock {
    padding: 8px 16px 12px;
  }
}
</style>
