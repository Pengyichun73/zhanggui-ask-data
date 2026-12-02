import { onMounted, onScopeDispose, readonly, ref, shallowRef, toValue, watch, type MaybeRefOrGetter } from 'vue'
import {
  knowledgeClient, knowledgeReadError, type KnowledgeClientError, type KnowledgeDocumentQuery,
} from '../services/knowledge'

export type KnowledgeReadState = 'idle' | 'loading' | 'connected' | 'disconnected' | 'not_found' | 'unarchived'
export const knowledgePollInterval = 10_000

function useKnowledgeRead<Result>(load: (signal: AbortSignal) => Promise<Result>, key: () => unknown) {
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
    if (!mounted || disposed || document.hidden) return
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
          timer = setTimeout(() => { void refresh() }, knowledgePollInterval)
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

  watch(key, () => {
    stop()
    data.value = null
    error.value = null
    updatedAt.value = null
    connection.value = 'idle'
    void refresh()
  })
  onMounted(() => {
    mounted = true
    document.addEventListener('visibilitychange', visibilityChanged)
    void refresh()
  })
  onScopeDispose(() => {
    disposed = true
    stop()
    document.removeEventListener('visibilitychange', visibilityChanged)
  })

  return { data: readonly(data), error: readonly(error), connection: readonly(connection), loading: readonly(loading), updatedAt: readonly(updatedAt), refresh }
}

export function useKnowledgeDocuments(query: MaybeRefOrGetter<KnowledgeDocumentQuery> = {}) {
  return useKnowledgeRead(signal => knowledgeClient.listDocuments(toValue(query), signal), () => {
    const value = toValue(query)
    return JSON.stringify([value.limit ?? 20, value.offset ?? 0, value.status ?? null])
  })
}

export function useKnowledgeIngestion() {
  return useKnowledgeRead(signal => knowledgeClient.getIngestion(signal), () => 'ingestion')
}

export function useKnowledgeDocument(documentId: MaybeRefOrGetter<string>) {
  return useKnowledgeRead(signal => knowledgeClient.getDocument(toValue(documentId), signal), () => toValue(documentId))
}
