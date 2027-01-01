import { computed, onBeforeUnmount, reactive, ref, shallowRef, watch } from 'vue'
import type { Run } from '../types'
import { captureAccess, isCurrentAccess, onAccessInvalidated } from '../services/access-context'
import { PlatformApi, PlatformApiError, type RunPage, type RunSummary } from '../services/api'
import { resolveBaseUrl } from '../services/analytics'
import { observeRun, readRunState } from '../services/run-recovery'
import { parseRunStatus } from '../services/run-events'
import { sessionRevision } from '../platform'

const api = new PlatformApi(resolveBaseUrl())
const validId = /^[A-Za-z0-9_-]{1,128}$/
function denied(error: unknown) {
  return error instanceof PlatformApiError && [401, 403, 404].includes(error.status)
}

// 离开任务页只保留本账号的查询位置，返回时重读授权后的结果。
const emptyFilters = () => ({ q: '', mode: '', status: '', origin: '', session_id: '' })
let position = { filters: emptyFilters(), cursors: [''] }
onAccessInvalidated(() => { position = { filters: emptyFilters(), cursors: [''] } })

export function useRunHistory(target: () => string | undefined) {
  const filters = reactive({ ...position.filters })
  const initialAccess = captureAccess()
  const page = shallowRef<RunPage>()
  const cursors = ref([...position.cursors])
  const detail = shallowRef<Run>()
  const origin = ref<RunSummary['origin']>()
  const loading = ref(false)
  const error = ref('')
  const revision = ref(0)
  const refresh = () => { revision.value++ }
  const visible = ref(!document.hidden)
  const visibility = () => { visible.value = !document.hidden }
  document.addEventListener('visibilitychange', visibility)
  let listing: AbortController | undefined
  function clear() {
    listing?.abort()
    detail.value = page.value = origin.value = undefined
    cursors.value = ['']
    error.value = ''
    loading.value = false
  }
  const unsubscribe = onAccessInvalidated(clear)
  window.addEventListener('zhanggui:knowledge-changed', refresh)
  onBeforeUnmount(() => {
    window.removeEventListener('zhanggui:knowledge-changed', refresh)
    if (isCurrentAccess(initialAccess)) position = { filters: { ...filters }, cursors: [...cursors.value] }
    clear()
    unsubscribe()
    document.removeEventListener('visibilitychange', visibility)
  })
  async function load(next = cursors.value) {
    listing?.abort()
    const controller = new AbortController()
    listing = controller
    const access = captureAccess()
    const current = () => !controller.signal.aborted && isCurrentAccess(access)
    loading.value = true
    error.value = ''
    const query = new URLSearchParams({ limit: '20' })
    for (const [key, value] of Object.entries(filters)) if (value.trim()) query.set(key, value.trim())
    const cursor = next.at(-1)
    if (cursor) query.set('cursor', cursor)
    try {
      const result = await api.listRuns(query, controller.signal)
      if (!current()) return
      if (!Number.isSafeInteger(result.total) || result.total < 0 || !Array.isArray(result.items)
        || result.items.some(item => !validId.test(item.run_id) || !validId.test(item.session_id)
          || !item.title || !['catalog', 'workspace'].includes(item.origin) || !parseRunStatus(item.status)))
        throw new Error('任务列表格式无效。')
      page.value = result
      cursors.value = next
    } catch (cause) {
      if (!current()) return
      if (denied(cause)) page.value = undefined
      error.value = '暂时无法读取任务列表，请重试。'
    } finally { if (current()) loading.value = false }
  }
  watch(filters, () => { page.value = undefined; cursors.value = ['']; listing?.abort() }, { flush: 'sync' })
  watch([target, visible, revision, () => sessionRevision.value, () => JSON.stringify(filters)], ([id], _, cleanup) => {
    listing?.abort()
    error.value = ''
    detail.value = undefined
    origin.value = undefined
    loading.value = false
    if (!visible.value || !isCurrentAccess(initialAccess)) { page.value = undefined; return }
    if (!id) {
      const timer = setTimeout(() => { void load() }, filters.q ? 250 : 0)
      cleanup(() => clearTimeout(timer))
      return
    }
    page.value = undefined
    if (id.startsWith('local/')) return
    if (!validId.test(id)) { error.value = '任务不可访问。'; return }
    const controller = new AbortController()
    cleanup(() => controller.abort())
    const access = captureAccess()
    const current = () => isCurrentAccess(access) && !controller.signal.aborted && target() === id
    loading.value = true
    void (async () => {
      const snapshot = await readRunState(api, id, controller.signal)
      if (!current()) return
      if (!snapshot.mode || !snapshot.title || !snapshot.created_at || !snapshot.origin
        || !['workspace', 'catalog'].includes(snapshot.origin) || !validId.test(snapshot.session_id!)) throw new Error('任务不可访问。')
      origin.value = snapshot.origin
      const result = await observeRun(api, snapshot, snapshot.mode, {
        parent: snapshot.session_id, signal: controller.signal,
        apply(run) {
          if (!current()) return
          loading.value = false
          detail.value = { ...run, title: snapshot.title!, sessionId: snapshot.session_id, createdAt: snapshot.created_at! }
        },
      })
      if (current() && result.run.status === 'completed' && (result.snapshot.result as { interaction?: unknown } | null)?.interaction)
        detail.value = { ...detail.value!, note: '本次补充已交接，请从关联会话查看后续任务。' }
    })().catch(cause => {
      if (!current()) return
      if (denied(cause)) detail.value = undefined
      error.value = denied(cause) ? '任务不可访问。' : '任务进度暂时无法恢复，请重新读取。'
    }).finally(() => { if (current()) loading.value = false })
  }, { immediate: true })
  const cancelling = ref(false)
  async function cancel() {
    const id = detail.value?.backendRunId
    if (!id || cancelling.value || target() !== id) return
    cancelling.value = true
    const access = captureAccess()
    try { await api.cancelRun(id) }
    catch (cause) { if (denied(cause) && target() === id) detail.value = undefined }
    finally {
      cancelling.value = false
      if (isCurrentAccess(access)) sessionRevision.value++
    }
  }
  return { filters, page, detail, origin, loading, error, refresh, cancelling, cancel,
    number: computed(() => cursors.value.length),
    previous: () => load(cursors.value.slice(0, -1)),
    next: () => page.value?.next_cursor && load([...cursors.value, page.value.next_cursor]) }
}
