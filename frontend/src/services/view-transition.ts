export type ViewTransitionKind = 'nav-forward' | 'nav-back' | 'nav-lateral'

type DocumentWithViewTransition = Document & {
  startViewTransition?: (callback: () => void | Promise<void>) => {
    finished: Promise<void>
  }
}

function routeDepth(hashRoute: string): number {
  const path = hashRoute.split('?')[0] ?? '/'
  if (path.startsWith('/catalog/sku/') || path.startsWith('/knowledge/documents/') || path.startsWith('/tasks/') || path.startsWith('/sessions/')) {
    return 2
  }
  if (path === '/catalog/compare' || path === '/catalog/selection' || path === '/catalog/manage' || path.startsWith('/admin/')) {
    return 2
  }
  return 1
}

export function classifyRouteTransition(previousRoute: string, nextRoute: string): ViewTransitionKind {
  const prevDepth = routeDepth(previousRoute)
  const nextDepth = routeDepth(nextRoute)
  if (nextDepth > prevDepth) return 'nav-forward'
  if (nextDepth < prevDepth) return 'nav-back'
  return 'nav-lateral'
}

export function runViewTransition(previousRoute: string, nextRoute: string, update: () => void): void {
  if (previousRoute === nextRoute) {
    update()
    return
  }
  const doc = document as DocumentWithViewTransition
  const reducedMotion = typeof window.matchMedia === 'function'
    && window.matchMedia('(prefers-reduced-motion: reduce)').matches

  if (reducedMotion || typeof doc.startViewTransition !== 'function') {
    update()
    return
  }

  const kind = classifyRouteTransition(previousRoute, nextRoute)
  const root = document.documentElement
  root.dataset.vt = kind
  try {
    const transition = doc.startViewTransition(() => {
      update()
    })
    void transition.finished.finally(() => {
      if (root.dataset.vt === kind) delete root.dataset.vt
    })
  } catch {
    delete root.dataset.vt
    update()
  }
}
