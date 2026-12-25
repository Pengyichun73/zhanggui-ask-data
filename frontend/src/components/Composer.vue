<script setup lang="ts">
import { computed, ref } from 'vue'
import { activeRun, attach, cancelRun, cancelLabel, caseActionsLocked, caseCommandPending, caseSessionReadOnly, modeLabels, pendingInput, send, serviceCases, session, sessionRecovery } from '../platform'
import type { Mode } from '../types'
import Icon from './Icon.vue'
import AppSelect from './AppSelect.vue'

withDefaults(defineProps<{ showModePicker?: boolean }>(), { showModePicker: true })
const picker = ref<HTMLInputElement>()
const scopePills: { mode: Mode; label: string }[] = [
  { mode: 'auto', label: '自动 4 合一协同' },
  { mode: 'knowledge', label: '仅查已发布手册' },
  { mode: 'analytics', label: '经营只读问数' },
  { mode: 'service', label: '订单与售后核对' },
]
const modeDisabled = computed(() => !!activeRun.value || !!pendingInput.value || !!serviceCases[session.value.id])
const quickPrompts = [
  '统计近 30 天各地区销售总额',
  '对比热门工控型号核心规格',
  '查询本人最近订单的物流状态',
]
const showTemplates = ref(false)
const templateGroups = [
  { tag: '知识溯源', text: '根据已发布产品手册，列出关键供电与网络安装规范及页码出处' },
  { tag: '经营问数', text: '统计近期各大区出货量与售后退货率趋势，并附只读 SQL 口径' },
  { tag: '智能选型', text: '对比同品类核心型号的规格参数、适用场景与缺失资料风险' },
  { tag: '订单售后', text: '查询本人最近一笔授权订单的签收时间、物流节点与售后资格' },
]

const locked = computed(() =>
  caseSessionReadOnly.value
  || !!caseCommandPending[session.value.id]
  || (!!serviceCases[session.value.id] && ['loading', 'error'].includes(sessionRecovery[session.value.id]?.status ?? '')),
)

function applyQuickPrompt(text: string) {
  if (locked.value || activeRun.value) return
  session.value.draft = text
  showTemplates.value = false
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
      <div class="composer-top-bar">
        <div class="scope-chips-row" role="group" aria-label="检索范围边界">
          <button
            v-for="pill in scopePills"
            :key="pill.mode"
            type="button"
            :class="['scope-pill', { 'is-active': session.mode === pill.mode }]"
            :disabled="modeDisabled"
            @click="session.mode = pill.mode"
          >
            {{ pill.label }}
          </button>
        </div>
        <button class="tpl-toggle-btn" type="button" :disabled="locked" :aria-expanded="showTemplates" @click="showTemplates = !showTemplates">
          <Icon name="book-open" :size="13" />
          <span>快捷模板</span>
        </button>
      </div>

      <div v-if="showTemplates && !locked" class="template-drawer" aria-label="快捷提问模板">
        <button
          v-for="tpl in templateGroups"
          :key="tpl.tag"
          type="button"
          class="template-chip"
          @click="applyQuickPrompt(tpl.text)"
        >
          <span class="tpl-tag">{{ tpl.tag }}</span>
          <span class="tpl-text">{{ tpl.text }}</span>
        </button>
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
          :placeholder="caseSessionReadOnly ? '当前问题已结束，新问题请新建会话' : pendingInput?.question ?? '输入业务问题、SKU 型号、订单号或数据分析需求…（Enter 发送，Shift+Enter 换行）'"
          @keydown="onInputKeydown"
        ></textarea>

        <div class="composer-bar">
          <div class="composer-tools">
            <button class="tool-btn" type="button" :disabled="locked" @click="picker?.click()">
              <Icon name="paperclip" :size="14" />
              <span>登记附件</span>
            </button>
            <span class="scope-hint">当前自动路由 · 附带溯源与边界说明</span>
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
            <span>发送提问</span>
            <Icon name="arrow-up" :size="14" />
          </button>
        </div>
      </form>

      <input ref="picker" class="sr-only" type="file" multiple accept=".pdf,.md,.txt,.docx,.xlsx,.xls" @change="onFiles" />
      <p v-if="activeRun?.displayFrozen" id="composer-note" class="composer-foot" role="status">{{ activeRun.note ?? '已停止本地显示，正在确认后端停止状态。' }}</p>
      <span v-else id="composer-note" class="sr-only">Enter 发送，Shift + Enter 换行</span>
    </div>
  </div>
</template>

<style scoped>
.composer-top-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 8px;
}
.tpl-toggle-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 10px;
  border-radius: 6px;
  border: 1px solid #e2e8f0;
  background: #ffffff;
  color: #475569;
  font-size: 11.5px;
  font-weight: 500;
  cursor: pointer;
}
.tpl-toggle-btn:hover:not(:disabled) {
  background: #f8fafc;
  border-color: #cbd5e1;
  color: #0f172a;
}

.template-drawer {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
  padding: 8px 12px 10px;
  border-top: 1px solid rgba(15, 23, 42, 0.07);
  background: #f8fafc;
}
.template-chip {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 3px;
  padding: 7px 10px;
  border-radius: 8px;
  border: 1px solid #e2e8f0;
  background: #ffffff;
  text-align: left;
  cursor: pointer;
}
.template-chip:hover {
  border-color: #93c5fd;
  background: #eff6ff;
}
.tpl-tag {
  font-size: 11px;
  font-weight: 700;
  color: #2563eb;
}
.tpl-text {
  font-size: 12px;
  color: #334155;
  line-height: 1.4;
}

.composer-dock {
  flex-shrink: 0;
  padding: 12px 0 12px;
  background: #ffffff;
  border-top: 1px solid rgba(15, 23, 42, 0.08);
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
.scope-chips-row {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.scope-prefix {
  font-size: 11.5px;
  color: #64748b;
}
.scope-pill {
  display: inline-flex;
  align-items: center;
  height: 24px;
  padding: 0 9px;
  border-radius: 999px;
  border: 1px solid rgba(15, 23, 42, 0.09);
  background: #f1f5f9;
  color: #475569;
  font-size: 11.5px;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 130ms ease, color 130ms ease, border-color 130ms ease;
}
.scope-pill:hover:not(:disabled) {
  background: #e2e8f0;
  color: #0f172a;
}
.scope-pill.is-active {
  background: #eff6ff;
  border-color: #bfdbfe;
  color: #1d4ed8;
}
.scope-pill:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.scope-hint {
  font-size: 11.5px;
  color: #64748b;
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
  .composer-top-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 8px;
}
.tpl-toggle-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 10px;
  border-radius: 6px;
  border: 1px solid #e2e8f0;
  background: #ffffff;
  color: #475569;
  font-size: 11.5px;
  font-weight: 500;
  cursor: pointer;
}
.tpl-toggle-btn:hover:not(:disabled) {
  background: #f8fafc;
  border-color: #cbd5e1;
  color: #0f172a;
}

.template-drawer {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
  padding: 8px 12px 10px;
  border-top: 1px solid rgba(15, 23, 42, 0.07);
  background: #f8fafc;
}
.template-chip {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 3px;
  padding: 7px 10px;
  border-radius: 8px;
  border: 1px solid #e2e8f0;
  background: #ffffff;
  text-align: left;
  cursor: pointer;
}
.template-chip:hover {
  border-color: #93c5fd;
  background: #eff6ff;
}
.tpl-tag {
  font-size: 11px;
  font-weight: 700;
  color: #2563eb;
}
.tpl-text {
  font-size: 12px;
  color: #334155;
  line-height: 1.4;
}

.composer-dock {
    padding: 8px 16px 12px;
  }
}
</style>
