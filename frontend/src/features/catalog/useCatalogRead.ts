import { onMounted, onScopeDispose, ref, shallowRef, watch } from 'vue'
import { PlatformApiError } from '../../services/api'

export function useCatalogRead<Value>(load: (signal: AbortSignal) => Promise<Value>, key: () => string | null) {
  const data = shallowRef<Value | null>(null)
  const error = shallowRef<PlatformApiError | null>(null)
  const loading = ref(false)
  let controller: AbortController | undefined
  let mounted = false
  async function refresh() {
    controller?.abort()
    data.value = null
    error.value = null
    loading.value = false
    if (!mounted || key() === null) return
    const current = new AbortController()
    controller = current
    loading.value = true
    try {
      const value = await load(current.signal)
      if (controller === current && !current.signal.aborted) data.value = value
    } catch (failure) {
      if (controller === current && !current.signal.aborted) error.value = failure instanceof PlatformApiError ? failure : new PlatformApiError('目录连接不可用，请检查网络后重试。', 'CATALOG_CONNECTION_FAILED', 0)
    } finally {
      if (controller === current) loading.value = false
    }
  }
  onMounted(() => { mounted = true; void refresh() })
  watch(key, () => { void refresh() })
  onScopeDispose(() => { mounted = false; controller?.abort(); controller = undefined })
  return { data, error, loading, refresh }
}
