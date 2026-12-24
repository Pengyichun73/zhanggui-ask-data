import { onMounted, onScopeDispose, ref, shallowRef, watch } from 'vue'
import { PlatformApiError } from '../../services/api'
import { auth } from '../../services/auth'

const L1_TTL_MS = 30_000
const L1_MAX_ENTRIES = 120

interface CacheEntry {
  expiresAt: number
  value: unknown
}

const memoryCache = new Map<string, CacheEntry>()
const inflight = new Map<string, Promise<unknown>>()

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
  inflight.clear()
}

export function useCatalogRead<Value>(load: (signal: AbortSignal) => Promise<Value>, key: () => string | null) {
  const data = shallowRef<Value | null>(null)
  const error = shallowRef<PlatformApiError | null>(null)
  const loading = ref(false)
  let controller: AbortController | undefined
  let mounted = false

  async function refresh(force = false) {
    controller?.abort()
    error.value = null
    loading.value = false
    const rawKey = key()
    if (!mounted || rawKey === null) {
      data.value = null
      return
    }
    const cacheKey = scopedKey(rawKey)
    const cached = force ? { hit: false, stale: false, value: null } : readCache<Value>(cacheKey)
    if (cached.hit) {
      data.value = cached.value
      if (!cached.stale) return
    } else {
      data.value = null
    }

    const current = new AbortController()
    controller = current
    if (!cached.hit) loading.value = true
    try {
      let pending = !force ? (inflight.get(cacheKey) as Promise<Value> | undefined) : undefined
      if (!pending) {
        pending = load(current.signal).then(value => {
          writeCache(cacheKey, value)
          return value
        }).finally(() => {
          inflight.delete(cacheKey)
        })
        inflight.set(cacheKey, pending)
      }
      const value = await pending
      if (controller === current && !current.signal.aborted) data.value = value
    } catch (failure) {
      if (controller === current && !current.signal.aborted && !cached.hit) {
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

  onMounted(() => { mounted = true; void refresh(false) })
  watch(key, () => { void refresh(false) })
  onScopeDispose(() => { mounted = false; controller?.abort(); controller = undefined })
  return { data, error, loading, refresh: () => refresh(true) }
}
