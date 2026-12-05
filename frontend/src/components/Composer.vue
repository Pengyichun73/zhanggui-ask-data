<script setup lang="ts">
import { ref } from 'vue'
import { activeRun, attach, cancelRun, modeLabels, pendingInput, send, serviceCases, session } from '../platform'
import type { Mode } from '../types'
import Icon from './Icon.vue'

const picker = ref<HTMLInputElement>()
const modes = Object.keys(modeLabels) as Mode[]
function onFiles(event: Event) { attach((event.target as HTMLInputElement).files); (event.target as HTMLInputElement).value = '' }
</script>

<template>
  <div class="composer-wrap">
    <form class="composer" @submit.prevent="send()">
      <div v-if="session.attachments.length" class="attachments">
        <span v-for="file in session.attachments" :key="file.id" class="attachment">
          <Icon name="file-text" :size="16" />{{ file.name }}
          <button type="button" :aria-label="`移除附件 ${file.name}`" @click="session.attachments = session.attachments.filter(item => item.id !== file.id)"><Icon name="x" :size="14" /></button>
        </span>
      </div>
      <label class="sr-only" for="task-input">任务描述</label>
      <textarea id="task-input" v-model="session.draft" rows="2" :placeholder="pendingInput?.question ?? '描述你要完成的任务，或上传一份资料…'" @keydown.enter.exact.prevent="send()"></textarea>
      <div class="composer-toolbar">
        <div class="inline-actions">
          <button class="quiet" type="button" @click="picker?.click()"><Icon name="paperclip" :size="18" /><span>附件</span></button>
          <select v-model="session.mode" aria-label="本次任务模式" :disabled="!!activeRun || !!pendingInput || !!serviceCases[session.id]"><option v-for="mode in modes" :key="mode" :value="mode">{{ modeLabels[mode] }}</option></select>
        </div>
        <button v-if="activeRun" class="button secondary" type="button" :disabled="activeRun.status === 'cancelling'" @click="cancelRun(activeRun)">{{ activeRun.status === 'cancelling' ? '取消处理中' : '请求取消' }}</button>
        <button v-else class="button primary send-button" type="submit" :disabled="!session.draft.trim()"><span>发送</span><Icon name="arrow-up" :size="18" /></button>
      </div>
    </form>
    <input ref="picker" class="sr-only" type="file" multiple accept=".pdf,.md,.txt,.docx,.xlsx,.xls" @change="onFiles" />
    <p class="composer-note">统一服务仅使用已确认适用的资料；附件登记不等于上传，写入类业务暂未开放</p>
  </div>
</template>
