import { nextTick } from 'vue'

export function prefersReducedMotion(): boolean {
  return typeof window !== 'undefined'
    && typeof window.matchMedia === 'function'
    && window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

export type ViewTransitionKind = 'nav-forward' | 'nav-back' | 'nav-lateral'

type DocumentWithViewTransition = Document & {
  startViewTransition?: (callback: () => void | Promise<void>) => {
    ready?: Promise<void>
    finished: Promise<void>
    skipTransition?: () => void
  }
}

let transitionSequence = 0
let activeTransition: ReturnType<NonNullable<DocumentWithViewTransition['startViewTransition']>> | undefined

function routeDepth(hashRoute: string): number {
  const [path = '/', search] = hashRoute.split('?')
  const params = new URLSearchParams(search)
  if ((path === '/catalog/selection' && params.has('plan'))
    || (path === '/admin/knowledge/uploads' && params.get('new') === '1')) return 3
  if (path === '/orders' && params.has('order')) return 2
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

const privatePaths = new Set(['/mcp', '/account', '/admin/accounts', '/login'])

function privateView(route: string) {
  return privatePaths.has(route.split('?')[0] ?? '')
}

export function skipActiveTransition() {
  activeTransition?.skipTransition?.()
}

function snapshotBlocked() {
  return privateView(window.location.hash.slice(1)) || !!document.querySelector('[data-private-view]')
}

// 路由和商品共享图共用一个快照入口。跳过动画也要使旧回调失效。
function runSnapshot(update: () => void, skip: boolean, kind?: ViewTransitionKind): Promise<void> {
  const sequence = ++transitionSequence
  skipActiveTransition()
  activeTransition = undefined
  const root = document.documentElement
  delete root.dataset.vt
  const doc = document as DocumentWithViewTransition
  if (skip || snapshotBlocked() || prefersReducedMotion() || typeof doc.startViewTransition !== 'function') {
    update()
    return nextTick()
  }

  const cleanup = () => {
    if (sequence !== transitionSequence) return
    delete root.dataset.vt
    activeTransition = undefined
  }
  if (kind) root.dataset.vt = kind
  try {
    const transition = doc.startViewTransition(async () => {
      if (sequence !== transitionSequence) return
      update()
      await nextTick()
      if (sequence === transitionSequence && snapshotBlocked()) skipActiveTransition()
    })
    activeTransition = transition
    void transition.ready?.catch(() => {})
    return transition.finished.then(cleanup, cleanup)
  } catch {
    cleanup()
    update()
    return nextTick()
  }
}

export function runSharedElementTransition(update: () => void): Promise<void> {
  // 不让即将离开的商品页打断尚未落地的路由。
  if (document.documentElement.dataset.vt) {
    update()
    return nextTick()
  }
  return runSnapshot(update, false)
}

export function runViewTransition(previousRoute: string, nextRoute: string, update: () => void): void {
  const samePage = previousRoute.split('?')[0] === nextRoute.split('?')[0]
    && routeDepth(previousRoute) === routeDepth(nextRoute)
  void runSnapshot(update, samePage || privateView(previousRoute) || privateView(nextRoute),
    classifyRouteTransition(previousRoute, nextRoute))
}
