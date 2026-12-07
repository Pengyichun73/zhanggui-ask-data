type TurnstileWidget = {
  render: (container: HTMLElement, options: Record<string, unknown>) => string
  execute: (widgetId: string) => void
  reset: (widgetId: string) => void
  remove: (widgetId: string) => void
}

declare global {
  interface Window { turnstile?: TurnstileWidget; onTurnstileLoaded?: () => void }
}

let scriptPromise: Promise<TurnstileWidget> | null = null

function siteKey(): string {
  return String(import.meta.env.VITE_TURNSTILE_SITE_KEY ?? '').trim()
}

function load(): Promise<TurnstileWidget> {
  if (window.turnstile) return Promise.resolve(window.turnstile)
  if (scriptPromise) return scriptPromise
  scriptPromise = new Promise((resolve, reject) => {
    const existing = document.querySelector<HTMLScriptElement>('script[data-turnstile]')
    const script = existing ?? document.createElement('script')
    const fail = (message: string) => {
      window.clearTimeout(timeout)
      script.remove()
      scriptPromise = null
      reject(new Error(message))
    }
    const timeout = window.setTimeout(() => fail('Turnstile 加载超时，请重新尝试。'), 15000)
    window.onTurnstileLoaded = () => {
      window.clearTimeout(timeout)
      if (window.turnstile) resolve(window.turnstile)
      else fail('Turnstile 初始化失败，请重新尝试。')
    }
    script.dataset.turnstile = 'true'
    script.src = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit&onload=onTurnstileLoaded'
    script.async = true
    script.defer = true
    script.onerror = () => fail('Turnstile 网络加载失败，请重新尝试。')
    if (!existing) document.head.appendChild(script)
  })
  return scriptPromise
}

export async function getTurnstileToken(action: string, signal?: AbortSignal): Promise<string | undefined> {
  signal?.throwIfAborted()
  const key = siteKey()
  if (!key) return undefined
  const api = await load()
  signal?.throwIfAborted()
  const previousFocus = document.activeElement
  const dialog = document.createElement('dialog')
  dialog.className = 'turnstile-dialog'
  dialog.setAttribute('aria-label', '人机验证')
  const title = document.createElement('h2')
  title.textContent = '完成验证后继续'
  const message = document.createElement('p')
  message.textContent = '请在下方完成安全验证。关闭验证不会发送本次受保护请求。'
  const close = document.createElement('button')
  close.type = 'button'
  close.className = 'button secondary'
  close.textContent = '取消验证'
  const host = document.createElement('div')
  dialog.append(title, message, host, close)
  document.body.appendChild(dialog)
  let widgetId = ''
  let settled = false
  let cleaned = false
  let timeout: number | undefined
  let abort: () => void = () => {}
  const cleanup = () => {
    if (cleaned) return
    cleaned = true
    window.clearTimeout(timeout)
    signal?.removeEventListener('abort', abort)
    if (widgetId) { try { api.remove(widgetId) } catch {} }
    const restoreFocus = dialog.contains(document.activeElement)
    dialog.close()
    dialog.remove()
    if (restoreFocus && previousFocus instanceof HTMLElement && previousFocus.isConnected) previousFocus.focus()
  }
  try {
    return await new Promise<string>((resolve, reject) => {
      const finish = (error?: Error, token?: string) => {
        if (settled) return
        settled = true
        cleanup()
        if (error) reject(error)
        else if (token) resolve(token)
        else reject(new Error('验证未返回有效结果，请重试。'))
      }
      abort = () => finish(signal?.reason instanceof Error ? signal.reason : new DOMException('请求已取消。', 'AbortError'))
      signal?.addEventListener('abort', abort, { once: true })
      close.onclick = () => finish(new Error('已取消人机验证，未发送本次受保护请求。'))
      dialog.oncancel = event => { event.preventDefault(); close.click() }
      timeout = window.setTimeout(() => finish(new Error('人机验证超时，请重新尝试。')), 30000)
      dialog.showModal()
      widgetId = api.render(host, {
        sitekey: key,
        action,
        execution: 'execute',
        appearance: 'execute',
        size: window.innerWidth <= 420 ? 'compact' : 'normal',
        callback: (token: string) => finish(undefined, token),
        'expired-callback': () => finish(new Error('Turnstile 验证已过期，请重试。')),
        'timeout-callback': () => finish(new Error('Turnstile 验证超时，请重试。')),
        'error-callback': () => finish(new Error('Turnstile 验证失败，请重试。')),
      })
      if (settled) api.remove(widgetId)
      else api.execute(widgetId)
    })
  } finally { cleanup() }
}
