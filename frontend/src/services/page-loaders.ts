export const pages = {
  chat: () => import('../views/ChatView.vue'),
  knowledge: () => import('../views/KnowledgeView.vue'),
  knowledgeAdmin: () => import('../views/KnowledgeAdminView.vue'),
  document: () => import('../views/DocumentView.vue'),
  tasks: () => import('../views/TasksView.vue'),
  mcp: () => import('../views/McpView.vue'),
  catalog: () => import('../views/CatalogView.vue'),
  catalogPreview: () => import('../views/CatalogSkeletonView.vue'),
}

const routes: Record<string, keyof typeof pages> = {
  '/workspace': 'chat', '/tasks': 'tasks', '/mcp': 'mcp', '/admin/knowledge': 'knowledgeAdmin',
  '/catalog': 'catalog', '/orders': 'catalog', '/admin': 'catalog', '/account': 'catalog',
}
const prefetched = new Set<keyof typeof pages>()
export function prefetchPage(event: Event) {
  const connection = (navigator as Navigator & { connection?: { saveData?: boolean; effectiveType?: string } }).connection
  if (connection?.saveData || connection?.effectiveType?.includes('2g')) return
  const anchor = event.target instanceof Element && event.target.closest<HTMLAnchorElement>('a[href^="#/"]')
  if (!anchor) return
  const path = anchor.hash.slice(1).split('?')[0]!
  const page = routes[path] ?? routes['/' + path.split('/')[1]]
  if (!page || prefetched.has(page)) return
  prefetched.add(page)
  void pages[page]().catch(() => prefetched.delete(page))
}
