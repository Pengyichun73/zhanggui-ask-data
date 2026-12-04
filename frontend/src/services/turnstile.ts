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
    const timeout = window.setTimeout(() => reject(new Error('Turnstile 加载超时。')), 15000)
    window.onTurnstileLoaded = () => {
      window.clearTimeout(timeout)
      if (window.turnstile) resolve(window.turnstile)
      else reject(new Error('Turnstile 初始化失败。'))
    }
    script.dataset.turnstile = 'true'
    script.src = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit&onload=onTurnstileLoaded'
    script.async = true
    script.defer = true
    script.onerror = () => { window.clearTimeout(timeout); reject(new Error('Turnstile 网络加载失败。')) }
    if (!existing) document.head.appendChild(script)
  })
  return scriptPromise
}

export async function getTurnstileToken(action: string): Promise<string | undefined> {
  const key = siteKey()
  if (!key) return undefined
  const api = await load()
  const host = document.createElement('div')
  host.style.display = 'none'
  document.body.appendChild(host)
  let widgetId = ''
  try {
    return await new Promise<string>((resolve, reject) => {
      const cleanup = () => {
        if (widgetId) api.remove(widgetId)
        host.remove()
      }
      widgetId = api.render(host, {
        sitekey: key,
        action,
        execution: 'execute',
        appearance: 'execute',
        callback: (token: string) => { cleanup(); resolve(token) },
        'expired-callback': () => { cleanup(); reject(new Error('Turnstile 验证已过期，请重试。')) },
        'timeout-callback': () => { cleanup(); reject(new Error('Turnstile 验证超时，请重试。')) },
        'error-callback': () => { cleanup(); reject(new Error('Turnstile 验证失败，请重试。')) },
      })
      api.execute(widgetId)
    })
  } catch (error) {
    host.remove()
    throw error
  }
}
