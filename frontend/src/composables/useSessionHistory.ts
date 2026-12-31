import { computed, onScopeDispose, ref, watch, type Ref } from 'vue'
import { PlatformApi, PlatformApiError, type SessionSummary } from '../services/api'
import { resolveBaseUrl } from '../services/analytics'
import { onAccessInvalidated } from '../services/access-context'

export function useSessionHistory(search: Ref<string>, active: Ref<boolean>) {
  const api = new PlatformApi(resolveBaseUrl())
  const items = ref<SessionSummary[]>([])
  const cursor = ref<string | null>(null)
  const loading = ref(false)
  const error = ref('')
  const pinned = ref(false)
  const query = computed(() => search.value.trim())
  let controller: AbortController | undefined
  let timer: number | undefined

  function clear() {
    window.clearTimeout(timer)
    controller?.abort()
    controller = undefined
    loading.value = false
    cursor.value = null
    items.value = []
    error.value = ''
  }

  async function load(more = false) {
    if (!active.value || (more && (!cursor.value || loading.value))) return
    window.clearTimeout(timer)
    controller?.abort()
    const current = controller = new AbortController()
    loading.value = true
    error.value = ''
    const params = new URLSearchParams({ limit: '30' })
    if (query.value) params.set('q', query.value)
    if (pinned.value) params.set('pinned', 'true')
    if (more && cursor.value) params.set('cursor', cursor.value)
    try {
      const page = await api.listSessions(params, current.signal)
      if (current.signal.aborted) return
      const merged = new Map((more ? items.value : []).map(item => [item.session_id, item]))
      for (const item of page.items) merged.set(item.session_id, item)
      items.value = [...merged.values()]
      cursor.value = page.next_cursor
    } catch (failure) {
      if (current.signal.aborted) return
      if (more && failure instanceof PlatformApiError && failure.status === 400) {
        clear()
        return void load()
      }
      if (!more || (failure instanceof PlatformApiError && [401, 403, 404].includes(failure.status))) {
        items.value = []
        cursor.value = null
      }
      error.value = '历史记录暂不可用，请重新读取。'
    } finally {
      if (controller === current) loading.value = false
    }
  }

  watch([active, query, pinned], () => {
    clear()
    if (active.value) {
      loading.value = true
      timer = window.setTimeout(() => void load(), query.value ? 240 : 0)
    }
  }, { immediate: true, flush: 'sync' })
  const release = onAccessInvalidated(clear)
  onScopeDispose(() => { clear(); release() })
  return { api, items, cursor, loading, error, pinned, load }
}
