import { onAccessInvalidated } from '../services/access-context'
import { PAGE_SIZE } from '../services/pagination'
import { PlatformApi } from '../services/api'
import { resolveBaseUrl } from '../services/analytics'
import { onMounted, onScopeDispose, readonly, ref, shallowRef, toValue, watch, type MaybeRefOrGetter } from 'vue'
import {
  knowledgeClient, knowledgeReadError, type KnowledgeClientError, type KnowledgeDocumentQuery,
  type KnowledgeIngestion,
} from '../services/knowledge'

export type KnowledgeReadState = 'idle' | 'loading' | 'connected' | 'disconnected' | 'not_found' | 'unarchived'
export const knowledgePollInterval = 10_000
const idlePollInterval = 60_000
const errorPollInterval = 30_000
const processingStatuses = new Set(['parsing', 'chunking', 'embedding', 'indexing'])

function ingestionActive(value: KnowledgeIngestion | null): boolean {
  return value !== null && 'worker_heartbeat_age_seconds' in value && value.worker_heartbeat_age_seconds !== null
    && value.worker_heartbeat_age_seconds <= 60 && (value.actual_enabled === true || value.scan_running)
}

function useKnowledgeRead<Result>(
  load: (signal: AbortSignal) => Promise<Result>, key: () => unknown,
  interval: (value: Result | null) => number,
  enabled: () => boolean = () => true,
) {
  const data = shallowRef<Result | null>(null)
  const error = shallowRef<KnowledgeClientError | null>(null)
  const connection = ref<KnowledgeReadState>('idle')
  const loading = ref(false)
  const updatedAt = ref<string | null>(null)
  let controller: AbortController | undefined
  let timer: ReturnType<typeof setTimeout> | undefined
  let mounted = false
  let disposed = false

  function stop() {
    clearTimeout(timer)
    timer = undefined
    controller?.abort()
    controller = undefined
    loading.value = false
    if (connection.value === 'loading') connection.value = 'idle'
  }

  async function refresh() {
    if (!mounted || disposed || document.hidden || loading.value || !enabled()) return
    stop()
    const request = new AbortController()
    controller = request
    loading.value = true
    if (data.value === null) connection.value = 'loading'
    try {
      const value = await load(request.signal)
      if (request.signal.aborted || disposed) return
      data.value = value
      error.value = null
      connection.value = 'connected'
      updatedAt.value = new Date().toISOString()
    } catch (failure) {
      if (request.signal.aborted || disposed) return
      const problem = knowledgeReadError(failure)
      data.value = null
      error.value = problem
      updatedAt.value = null
      connection.value = problem.code === 'UNARCHIVED_REFERENCE' ? 'unarchived'
        : problem.status === 404 ? 'not_found' : 'disconnected'
    } finally {
      if (controller === request) {
        controller = undefined
        loading.value = false
        if (!disposed && !document.hidden && connection.value !== 'unarchived') {
          const delay = error.value ? errorPollInterval : interval(data.value)
          timer = setTimeout(() => { void refresh() }, delay * (0.9 + Math.random() * 0.2))
        }
      }
    }
  }

  function visibilityChanged() {
    if (document.hidden) {
      stop()
      data.value = null
      error.value = null
      updatedAt.value = null
      connection.value = 'idle'
    } else void refresh()
  }

  function changed() {
    stop()
    data.value = error.value = updatedAt.value = null
    connection.value = 'idle'
    void refresh()
  }
  const unsubscribe = onAccessInvalidated(() => {
    stop()
    data.value = error.value = updatedAt.value = null
    connection.value = 'idle'
  })
  watch([key, enabled], () => {
    stop()
    data.value = null
    error.value = null
    updatedAt.value = null
    connection.value = 'idle'
    void refresh()
  }, { flush: 'sync' })
  onMounted(() => {
    mounted = true
    window.addEventListener('zhanggui:knowledge-changed', changed)
    document.addEventListener('visibilitychange', visibilityChanged)
    void refresh()
  })
  onScopeDispose(() => {
    unsubscribe()
    disposed = true
    stop()
    window.removeEventListener('zhanggui:knowledge-changed', changed)
    document.removeEventListener('visibilitychange', visibilityChanged)
  })

  return { data: readonly(data), error: readonly(error), connection: readonly(connection), loading: readonly(loading), updatedAt: readonly(updatedAt), refresh }
}

function listKey(value: KnowledgeDocumentQuery) {
  return JSON.stringify([value.view ?? 'user', value.q?.trim(), value.limit ?? PAGE_SIZE, value.offset ?? 0, value.status])
}

export function useKnowledgeDocuments(query: MaybeRefOrGetter<KnowledgeDocumentQuery>, enabled: () => boolean) {
  return useKnowledgeRead(signal => knowledgeClient.listDocuments({ ...toValue(query), view: 'admin' }, signal),
    () => listKey(toValue(query)), value => value?.items.some(item => processingStatuses.has(item.status))
      ? knowledgePollInterval : idlePollInterval, enabled)
}

export function usePublishedDocuments(query: MaybeRefOrGetter<KnowledgeDocumentQuery>, enabled: () => boolean) {
  return useKnowledgeRead(signal => knowledgeClient.listDocuments({ ...toValue(query), view: 'user' }, signal),
    () => listKey(toValue(query)), () => idlePollInterval, enabled)
}

export function usePublishedDocument(id: () => string, revision: () => string | undefined) {
  return useKnowledgeRead(async signal => {
    const doc = await knowledgeClient.getDocument(id(), signal)
    if (revision() && doc.revision_id !== revision()) throw new Error('原发布版已不可用。')
    return doc
  }, () => JSON.stringify([id(), revision()]), () => idlePollInterval, () => Boolean(id()))
}

export function useKnowledgeIngestion(enabled: () => boolean) {
  return useKnowledgeRead(signal => knowledgeClient.getIngestion(signal), () => 'ingestion',
    value => ingestionActive(value) ? knowledgePollInterval : idlePollInterval, enabled)
}

export function useKnowledgeDocument(documentId: MaybeRefOrGetter<string>) {
  const api = new PlatformApi(resolveBaseUrl())
  return useKnowledgeRead(async signal => {
    const access = await api.knowledgeAccess(signal)
    if (!access.can_manage) throw new Error('未取得管理权限。')
    return knowledgeClient.getDocument(toValue(documentId), signal, 'admin')
  }, () => toValue(documentId),
    value => value && processingStatuses.has(value.status) ? knowledgePollInterval : idlePollInterval)
}
