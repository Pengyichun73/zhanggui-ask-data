import { computed, onScopeDispose, shallowRef, watch, type Ref } from 'vue'
import { PlatformApi } from '../services/api'
import { resolveBaseUrl } from '../services/analytics'
import { captureAccess, isCurrentAccess, onAccessInvalidated } from '../services/access-context'
import { catalogEnabled } from '../features/catalog/features'
import { groupNames, resolveSearchTarget, searchGroups, type SearchGroup } from '../services/search-targets'

type Status = 'idle' | 'loading' | 'ok' | 'partial' | 'unavailable'
type GroupResult = { status: Status; items: unknown[]; missing?: string }
type Results = Partial<Record<SearchGroup, GroupResult>>
const groups = searchGroups.filter(group => group !== 'products' || catalogEnabled)

function record(value: unknown) {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : undefined
}

function parse(value: unknown, term: string, group: SearchGroup): GroupResult {
  const body = record(value)
  const info = record(record(body?.group_status)?.[group])
  const status = info?.status
  const items = body?.[group]
  if (body?.query !== term || (status !== 'ok' && status !== 'partial') || !Array.isArray(items))
    return { status: 'unavailable', items: [] }
  const missing = group === 'orders' && status === 'partial'
    ? info?.code === 'COMMERCE_UNAVAILABLE' ? '平台订单暂不可用'
      : info?.code === 'PERSONAL_ORDERS_UNAVAILABLE' ? '真实订单暂不可用' : undefined
    : undefined
  return { status, items: items.slice(0, 10), missing }
}

export function useWorkspaceSearch(query: Ref<string>, open: Ref<boolean>, links: () => readonly {path: string}[]) {
  const api = new PlatformApi(resolveBaseUrl())
  const term = computed(() => open.value ? Array.from(query.value.trim()).slice(0, 80).join('') : '')
  const results = shallowRef<Results>({})
  const pending = new Map<SearchGroup, AbortController>()
  let batch = 0
  let timer: number | undefined

  function clear() {
    batch++
    window.clearTimeout(timer)
    for (const request of pending.values()) request.abort()
    pending.clear()
    results.value = {}
  }

  async function load(group?: SearchGroup) {
    const keyword = term.value
    if (!keyword) return
    const generation = batch
    const epoch = captureAccess()
    const request = new AbortController()
    const targets = group ? [group] : groups
    for (const key of targets) {
      const old = pending.get(key)
      pending.set(key, request)
      if (old && ![...pending.values()].includes(old)) old.abort()
      results.value = { ...results.value, [key]: { status: 'loading', items: [] } }
    }
    let body: unknown
    try {
      body = await api.searchWorkspace(keyword, group, request.signal)
    } catch {
      // 失败只影响本请求负责的分组。
    }
    if (generation !== batch || request.signal.aborted || !isCurrentAccess(epoch) || term.value !== keyword) return
    const next = { ...results.value }
    for (const key of targets) {
      if (pending.get(key) !== request) continue
      pending.delete(key)
      next[key] = parse(body, keyword, key)
    }
    results.value = next
  }

  function refresh() {
    clear()
    if (term.value) timer = window.setTimeout(() => void load(), 220)
  }
  watch(term, refresh, { flush: 'sync' })
  const release = onAccessInvalidated(clear)
  window.addEventListener('zhanggui:knowledge-changed', refresh)
  window.addEventListener('zhanggui:history-changed', refresh)
  window.addEventListener('zhanggui:session-hidden', refresh)
  onScopeDispose(() => {
    clear()
    release()
    window.removeEventListener('zhanggui:knowledge-changed', refresh)
    window.removeEventListener('zhanggui:history-changed', refresh)
    window.removeEventListener('zhanggui:session-hidden', refresh)
  })

  const sections = computed(() => groups.map(group => {
    const value = results.value[group]
    let status: Status = value?.status ?? 'idle'
    const hits = []
    for (const item of value?.items ?? []) {
      const row = record(item)
      const path = resolveSearchTarget(group, row, links())
      if (!path || typeof row?.title !== 'string' || !row.title.trim()) {
        if (group !== 'actions') status = 'partial'
        continue
      }
      hits.push({ path, label: row.title, subtitle: typeof row.subtitle === 'string' ? row.subtitle : '' })
    }
    return { group, label: groupNames[group], status, hits, missing: value?.missing }
  }))
  const searching = computed(() => !!term.value && sections.value.some(item => ['idle', 'loading'].includes(item.status)))
  const failed = computed(() => sections.value.every(item => item.status === 'unavailable'))
  const issues = computed(() => sections.value.filter(item => ['partial', 'unavailable'].includes(item.status)))
  return { sections, searching, failed, issues, retry: (group: SearchGroup) => load(group) }
}
