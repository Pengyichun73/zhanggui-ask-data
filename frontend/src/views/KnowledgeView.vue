<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { activeRun, askKnowledge, knowledgeReply, state } from '../platform'
import type { Citation, Run } from '../types'
import { usePublishedDocuments, usePublishedDocument } from '../composables/useKnowledge'
import { documentHref, citationDocumentHref, citationKey } from '../services/citations'
import { isArchivedDocumentId } from '../services/knowledge'
import { resolveBaseUrl } from '../services/analytics'
import { PlatformApi } from '../services/api'
import { readRunState } from '../services/run-recovery'
import { readResultBlocks } from '../services/result-contract'
import { recordRecentEntity } from '../services/workspace-hub'
import { PAGE_SIZE } from '../services/pagination'
import OriginalAccess from '../components/OriginalAccess.vue'
import ResultBlocks from '../components/ResultBlocks.vue'
import RunDecisionSummary from '../components/RunDecisionSummary.vue'

const props = defineProps<{ documentId?: string; page?: number; parameters: URLSearchParams; citation?: Citation
  selectedCitationId?: string; selectedCitationKey?: string }>()
const emit = defineEmits<{ citation: [citation: Citation, run?: Run] }>()
const keyword = ref('')
const offset = ref(0)
const question = ref('')
const replyRun = computed(() => state.runs.find(run => run.id === knowledgeReply.value?.runId))
const revision = props.parameters.get('revision_id') ?? undefined
const runId = props.parameters.get('run_id')
const citationId = props.parameters.get('citation_id')
const invalid = ['revision_id', 'run_id', 'page', 'view', 'citation_id'].some(key => props.parameters.getAll(key).length > 1)
  || (props.parameters.has('view') && props.parameters.get('view') !== 'user')
  || (citationId !== null && (!citationId || !runId))
  || (revision !== undefined && !isArchivedDocumentId(revision))
  || (runId !== null && (!revision || !/^[a-z0-9_-]{1,128}$/i.test(runId)))
  || (props.parameters.has('page') && !props.page)
const list = usePublishedDocuments(() => ({ q: keyword.value, limit: PAGE_SIZE, offset: offset.value }), () => !props.documentId)
const detail = usePublishedDocument(() => invalid ? '' : props.documentId ?? '', () => revision)
const doc = computed(() => detail.data.value)
const page = computed(() => list.data.value)
watch(keyword, () => { offset.value = 0 }, { flush: 'sync' })
const hit = ref<Citation>()
const checking = ref(false)
const governance = ref(false)
const api = new PlatformApi(resolveBaseUrl())
let remembered = ''
function remember(doc: { id: string; revision_id: string; title: string }) {
  if (remembered === doc.revision_id) return
  remembered = doc.revision_id
  recordRecentEntity({ kind: 'document', id: doc.id, revisionId: doc.revision_id,
    label: doc.title, path: documentHref(doc.id, doc.revision_id) })
}
watch(doc, async (value, _, cleanup) => {
  hit.value = undefined
  checking.value = false
  governance.value = false
  if (!value || (props.page && props.page > value.page_count)) return
  const controller = new AbortController()
  cleanup(() => controller.abort())
  void api.knowledgeAccess(controller.signal).then(access => {
    if (!controller.signal.aborted) governance.value = access.can_read_governance
  }).catch(() => {})
  if (!runId) { remember(value); return }
  checking.value = true
  try {
    const run = await readRunState(api, runId, controller.signal)
    if (run.status !== 'completed') return
    const matches = readResultBlocks(run.result).flatMap(block => block.type === 'citation' ? [block.citation] : [])
      .filter(item => item.documentId === value.id && item.revisionId === revision
        && (!citationId || item.id === citationId)
        && (!props.page || (item.pageStart !== undefined && props.page >= item.pageStart
          && props.page <= (item.pageEnd ?? item.pageStart)))
        && (!props.citation || citationKey(props.citation) === citationKey(item)))
    if (matches.length === 1 && !controller.signal.aborted) {
      hit.value = { ...matches[0]!, originRunId: runId }
      remember(value)
    }
  } catch { if (!controller.signal.aborted) hit.value = undefined }
  finally { if (!controller.signal.aborted) checking.value = false }
}, { immediate: true })
function ask() {
  if (!question.value.trim() || activeRun.value) return
  void askKnowledge(question.value.trim())
}
</script>

<template>
  <section class="page-view library">
    <header><a v-if="documentId" href="#/knowledge/library">← 可用资料</a>
      <h1>{{ documentId ? '资料详情' : '可用资料' }}</h1></header>
    <template v-if="documentId">
      <p v-if="checking || detail.loading.value" role="status">正在核对资料与修订…</p>
      <div v-else-if="invalid || !doc || (runId && !hit) || (props.page && props.page > doc.page_count)" class="library-panel" role="alert">
        <p>{{ revision ? '此次引用的修订已不可用，或无法核对原任务。' : '资料不可访问或暂时无法读取。' }}</p>
        <button v-if="!invalid" class="button secondary" @click="detail.refresh()">重新读取</button>
      </div>
      <article v-else class="library-panel">
        <h2>{{ doc.title }}</h2>
        <a v-if="governance" :href="'#/knowledge/governance?document_id=' + doc.id">查看资料关系</a>
        <p>已发布 · {{ doc.page_count }} 页</p>
        <p>修订 <code>{{ doc.revision_id }}</code></p>
        <p v-if="props.page">第 {{ props.page }} 页</p>
        <template v-if="hit">
          <blockquote>{{ hit.text }}</blockquote>
          <OriginalAccess :citation="hit" />
          <a :href="'#/tasks/' + runId">查看原任务</a>
          <a :href="citationDocumentHref(hit)">定位此次引用</a>
        </template>
        <button class="button secondary" @click="question = '请基于《' + doc.title + '》回答'">填入提问</button>
      </article>
    </template>
    <template v-else>
      <div class="library-actions">
        <input v-model="keyword" type="search" placeholder="搜索资料标题或文档 ID" aria-label="搜索可用资料" />
        <button class="button secondary" @click="list.refresh()">刷新</button>
      </div>
      <p v-if="list.error.value" role="alert">{{ list.error.value.message }}</p>
      <p v-else-if="list.loading.value" role="status">正在读取可用资料…</p>
      <p v-else-if="!page?.items.length">{{ keyword ? '没有匹配的发布资料。' : '暂无可用的发布资料。' }}</p>
      <div v-else class="library-panel">
        <a v-for="item in page.items" :key="item.id" class="library-row" :href="'#' + documentHref(item.id, item.revision_id)">
          <strong>{{ item.title }}</strong><span>{{ item.page_count }} 页 · 已发布 ↗</span>
        </a>
      </div>
      <nav v-if="page" class="library-actions" aria-label="资料分页">
        <button class="button secondary" :disabled="offset === 0" @click="offset = Math.max(0, offset - PAGE_SIZE)">上一页</button>
        <span>第 {{ Math.floor(offset / PAGE_SIZE) + 1 }} 页 · 共 {{ page.total }} 份</span>
        <button class="button secondary" :disabled="offset + PAGE_SIZE >= page.total" @click="offset += PAGE_SIZE">下一页</button>
      </nav>
    </template>
    <section v-if="!documentId || (doc && (!runId || hit))" class="library-panel">
      <h2>资料问答</h2>
      <form class="library-actions" @submit.prevent="ask">
        <input v-model="question" aria-label="输入资料问题" placeholder="输入问题，按当前可用资料查询" />
        <button class="button primary" :disabled="!!activeRun || !question.trim()">提问</button>
      </form>
      <div v-if="knowledgeReply" class="ask-reply-wrap">
        <div class="ask-reply-blocks">
          <ResultBlocks
            :blocks="knowledgeReply.blocks"
            :origin-run-id="replyRun?.source === 'backend' ? replyRun.backendRunId : undefined"
            :selected-citation-id="selectedCitationId"
            :selected-citation-key="selectedCitationKey"
            :streaming="replyRun?.status === 'running'"
            :display-frozen="!!replyRun?.displayFrozen || !!replyRun?.readDenied || replyRun?.status === 'cancelling'"
            @citation="emit('citation', $event, replyRun)"
          />
        </div>
        <RunDecisionSummary :run="replyRun" @citation="emit('citation', $event, replyRun)" />
      </div>
    </section>
  </section>
</template>

<style scoped>
.library { max-width: 1040px; margin: auto; padding: clamp(16px, 3vw, 36px); display: grid; gap: 20px; overflow-wrap: anywhere; }
.library-panel { padding: clamp(16px, 2.5vw, 28px); border: 1px solid var(--color-border); border-radius: 16px; background: var(--color-surface); display: grid; gap: 14px; min-width: 0; }
.library :is(h1, h2, p) { margin: 0; }
.library h2 { font-size: 1.1rem; }
.library-actions, .library-row { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.library-row { justify-content: space-between; padding-block: 12px; border-bottom: 1px solid var(--color-border); color: inherit; }
.library-row span { color: var(--color-muted); font-size: .85rem; }
.library input { flex: 1 1 16rem; min-width: 0; padding: 12px; border: 1px solid var(--color-border); border-radius: 10px; background: var(--color-surface); color: inherit; }
.library blockquote { margin: 0; line-height: 1.8; white-space: pre-wrap; }
</style>
