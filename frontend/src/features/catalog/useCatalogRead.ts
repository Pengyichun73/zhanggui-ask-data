import { onMounted, onScopeDispose, ref, shallowRef, watch } from 'vue'
import { PlatformApiError } from '../../services/api'
import { auth, loginCheck } from '../../services/auth'
import { onAccessInvalidated } from '../../services/access-context'

const L1_TTL_MS = 30_000
const L1_MAX_ENTRIES = 120

interface CacheEntry {
  expiresAt: number
  value: unknown
}

const memoryCache = new Map<string, CacheEntry>()
interface PendingRead {
  promise: Promise<unknown>
  controller: AbortController
  readers: number
}

const inflight = new Map<string, PendingRead>()

function scopedKey(rawKey: string): string {
  const scope = auth.enabled ? (auth.user?.id ?? 'anonymous') : 'local'
  return `${scope}:${rawKey}`
}

function readCache<Value>(key: string): { hit: boolean; stale: boolean; value: Value | null } {
  const entry = memoryCache.get(key)
  if (!entry) return { hit: false, stale: false, value: null }
  memoryCache.delete(key)
  memoryCache.set(key, entry)
  const stale = Date.now() >= entry.expiresAt
  return { hit: true, stale, value: entry.value as Value }
}

function writeCache(key: string, value: unknown): void {
  memoryCache.delete(key)
  memoryCache.set(key, { expiresAt: Date.now() + L1_TTL_MS, value })
  while (memoryCache.size > L1_MAX_ENTRIES) {
    const oldest = memoryCache.keys().next().value
    if (oldest !== undefined) memoryCache.delete(oldest)
    else break
  }
}

export function clearCatalogReadCache(): void {
  memoryCache.clear()
  for (const entry of inflight.values()) entry.controller.abort()
  inflight.clear()
}

async function sharedRead<Value>(cacheKey: string, load: (signal: AbortSignal) => Promise<Value>, signal: AbortSignal, force: boolean): Promise<Value> {
  signal.throwIfAborted()
  let pending = force ? undefined : inflight.get(cacheKey)
  if (!pending) {
    const entry: PendingRead = { controller: new AbortController(), readers: 0, promise: Promise.resolve() }
    entry.promise = Promise.resolve().then(() => load(entry.controller.signal)).then(value => {
      if (inflight.get(cacheKey) === entry && !entry.controller.signal.aborted) writeCache(cacheKey, value)
      return value
    }).finally(() => {
      if (inflight.get(cacheKey) === entry) inflight.delete(cacheKey)
    })
    inflight.set(cacheKey, entry)
    pending = entry
  }
  const entry = pending
  entry.readers += 1
  let released = false
  function release() {
    if (released) return
    released = true
    signal.removeEventListener('abort', release)
    entry.readers -= 1
    if (!entry.readers) {
      entry.controller.abort()
      if (inflight.get(cacheKey) === entry) inflight.delete(cacheKey)
    }
  }
  signal.addEventListener('abort', release, { once: true })
  try {
    return await entry.promise as Value
  } finally {
    release()
  }
}

export function useCatalogRead<Value>(
  load: (signal: AbortSignal) => Promise<Value>,
  key: () => string | null,
  options?: { keepPreviousData?: boolean; cache?: 'default' | 'no-store' },
) {
  const data = shallowRef<Value | null>(null)
  const error = shallowRef<PlatformApiError | null>(null)
  const loading = ref(false)
  // 仅类目字典不含资料权限、规格证据或用户操作。
  const cacheable = options?.cache !== 'no-store' && key()?.startsWith('categories:') === true
  const keepPrevious = cacheable && options?.keepPreviousData === true
  let controller: AbortController | undefined
  let mounted = false

  async function refresh(force = false) {
    controller?.abort()
    error.value = null
    loading.value = false
    const rawKey = key()
    if (!mounted || rawKey === null || (!cacheable && loginCheck.refreshing)) {
      data.value = null
      return
    }
    const cacheKey = scopedKey(rawKey)
    const cached = force || !cacheable ? { hit: false, stale: false, value: null } : readCache<Value>(cacheKey)
    if (cached.hit) {
      data.value = cached.value
      if (!cached.stale) return
    } else if (!keepPrevious) {
      data.value = null
    }

    const current = new AbortController()
    controller = current
    if (!cached.hit) loading.value = true
    try {
      const value = cacheable ? await sharedRead(cacheKey, load, current.signal, force) : await load(current.signal)
      if (controller === current && !current.signal.aborted) data.value = value
    } catch (failure) {
      if (controller === current && !current.signal.aborted && !cached.hit) {
        if (keepPrevious) data.value = null
        error.value = failure instanceof PlatformApiError
          ? failure
          : new PlatformApiError(
              failure instanceof Error && failure.message ? failure.message : '目录连接不可用，请检查网络后重试。',
              'CATALOG_CONNECTION_FAILED',
              0,
            )
      }
    } finally {
      if (controller === current) loading.value = false
    }
  }

  const knowledgeChanged = () => {
    if (!cacheable && !key()?.startsWith('knowledge-admin-access:')) void refresh(true)
  }
  onMounted(() => {
    mounted = true
    if (!cacheable) window.addEventListener('zhanggui:knowledge-changed', knowledgeChanged)
    void refresh(false)
  })
  watch([key, () => !cacheable && loginCheck.refreshing], () => { void refresh(false) })
  const release = onAccessInvalidated(() => {
    controller?.abort()
    controller = undefined
    data.value = null
    error.value = null
    loading.value = false
  })
  onScopeDispose(() => {
    window.removeEventListener('zhanggui:knowledge-changed', knowledgeChanged)
    release(); mounted = false; controller?.abort(); controller = undefined
  })
  return { data, error, loading, refresh: () => refresh(true) }
}
