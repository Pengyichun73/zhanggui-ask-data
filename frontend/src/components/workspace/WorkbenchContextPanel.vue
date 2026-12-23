<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { knowledgeClient, type IngestedDocument } from '../../services/knowledge'
import { PlatformApi } from '../../services/api'
import { resolveBaseUrl } from '../../services/analytics'
import { createSession, currentServiceContext, navigate, prepare } from '../../platform'
import Icon from '../Icon.vue'

const documents = ref<IngestedDocument[]>([])
const loading = ref(true)
const error = ref('')
const canManageKnowledge = ref(false)
let controller: AbortController | undefined
let requestId = 0

function carryToWorkspace(mode: 'knowledge' | 'service', question: string) {
  createSession()
  prepare(mode, question)
  navigate('/workspace')
}

async function refresh() {
  controller?.abort()
  const currentRequest = ++requestId
  controller = new AbortController()
  const signal = controller.signal
  loading.value = true
  error.value = ''
  try {
    const api = new PlatformApi(resolveBaseUrl())
    const [page, access] = await Promise.all([
      knowledgeClient.listDocuments({ status: 'published', limit: 6, offset: 0 }, signal),
      api.knowledgeAccess(signal),
    ])
    if (signal.aborted || currentRequest !== requestId) return
    documents.value = page.items
    canManageKnowledge.value = access.can_manage === true || access.can_recover === true
  } catch (reason) {
    if (!signal.aborted && currentRequest === requestId) error.value = reason instanceof Error ? reason.message : '知识资料暂不可读。'
  } finally {
    if (!signal.aborted && currentRequest === requestId) loading.value = false
  }
}

onMounted(() => void refresh())
onBeforeUnmount(() => { requestId += 1; controller?.abort() })
</script>

<template>
  <aside class="workbench-context-panel" aria-label="工作上下文">
    <section class="context-panel-section">
      <div class="context-panel-heading"><h2>知识资料</h2><div class="context-panel-actions"><button type="button" class="context-panel-icon" aria-label="重新读取知识资料" :disabled="loading" @click="refresh">↻</button><a v-if="canManageKnowledge" href="#/knowledge/governance" aria-label="打开知识资料治理">治理</a></div></div>
      <p v-if="loading" class="context-panel-note" role="status">正在读取已发布资料…</p>
      <p v-else-if="error" class="context-panel-note" role="status">{{ error }}</p>
      <p v-else-if="!documents.length" class="context-panel-note">当前没有可列出的已发布资料。</p>
      <nav v-else class="context-document-list" aria-label="已发布知识资料">
        <div v-for="document in documents" :key="document.id" class="context-document-row">
          <a :href="`#/knowledge/documents/${encodeURIComponent(document.id)}`"><Icon name="file-text" :size="16" /><span>{{ document.title }}</span></a>
          <button type="button" class="context-panel-icon" :aria-label="`基于${document.title}提问`" @click="carryToWorkspace('knowledge', `请基于《${document.title}》回答我的问题：`)">带入</button>
        </div>
      </nav>
      <a v-if="canManageKnowledge" class="context-panel-link" href="#/knowledge/governance">资料关系与恢复管理</a>
    </section>
    <section class="context-panel-section">
      <div class="context-panel-heading"><h2>本人订单</h2><a href="#/orders">查看</a></div>
      <template v-if="currentServiceContext">
        <p class="context-panel-note">当前服务问题已核对的订单</p>
        <strong class="context-order-id">{{ currentServiceContext.order_id }}</strong>
        <small>{{ currentServiceContext.order_status }}</small>
        <button type="button" class="context-panel-link context-panel-action-link" @click="carryToWorkspace('service', `请查询订单 ${currentServiceContext.order_id} 的物流和售后资格。`)">带入工作台查询</button>
      </template>
      <p v-else class="context-panel-note">订单仅在打开只读订单页或发起客服查询时按需读取，不在这里预载。</p>
      <a class="context-panel-link" href="#/orders">打开本人订单</a>
    </section>
  </aside>
</template>
