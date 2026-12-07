export function reconnectDelay(attempt: number, signal?: AbortSignal): Promise<void> {
  signal?.throwIfAborted()
  return new Promise((resolve, reject) => {
    const cancel = () => {
      clearTimeout(timer)
      signal?.removeEventListener('abort', cancel)
      reject(signal?.reason ?? new DOMException('读取已取消', 'AbortError'))
    }
    const timer = setTimeout(() => {
      signal?.removeEventListener('abort', cancel)
      resolve()
    }, Math.min(2000, 300 * 2 ** attempt) + Math.random() * 150)
    signal?.addEventListener('abort', cancel, { once: true })
  })
}
