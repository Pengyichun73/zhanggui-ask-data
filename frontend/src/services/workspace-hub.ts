import { reactive, watch } from 'vue'
import { catalogEnabled } from '../features/catalog/features'
import { onAccessInvalidated } from './access-context'
import { loginCheck } from './auth'
import { catalogClient } from './catalog'
import { documentHref } from './citations'
import { knowledgeClient } from './knowledge'
import { scopedStorageKey } from './storage-scope'

export type RecentEntityKind = 'page' | 'sku' | 'document'

export interface RecentEntity {
  kind: RecentEntityKind
  id: string
  label: string
  path: string
  subtitle?: string
  visitedAt: number
  revisionId?: string
}

export interface PinnedPrompt {
  id: string
  label: string
  prompt: string
  pinnedAt: number
}

const RECENT_KEY = 'zhanggui.workspace-hub.recent.v1'
const PINNED_KEY = 'zhanggui.workspace-hub.pinned.v1'
const MAX_RECENT = 8
const MAX_PINNED = 12

export const workspaceHub = reactive({
  recent: [] as RecentEntity[],
  pinned: [] as PinnedPrompt[],
  loadedScope: '',
})

function currentScope(): string {
  return scopedStorageKey(RECENT_KEY)
}

type RecentKey = Pick<RecentEntity, 'kind' | 'id' | 'visitedAt' | 'revisionId'>
let recentKeys: RecentKey[] = []
let currentRead: AbortController | undefined

function validKey(item: unknown): item is RecentKey {
  if (!item || typeof item !== 'object') return false
  const entry = item as Partial<RecentKey>
  return (entry.kind === 'sku' || entry.kind === 'document') && typeof entry.id === 'string'
    && /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(entry.id)
    && (entry.kind !== 'document' || (typeof entry.revisionId === 'string' && !!documentHref(entry.id, entry.revisionId)))
    && typeof entry.visitedAt === 'number' && Number.isFinite(entry.visitedAt)
}

function clearVisible() {
  currentRead?.abort()
  currentRead = undefined
  workspaceHub.recent = []
  workspaceHub.pinned = []
  workspaceHub.loadedScope = ''
  recentKeys = []
}

onAccessInvalidated(clearVisible)
window.addEventListener('zhanggui:knowledge-changed', () => { if (workspaceHub.loadedScope) void readRecent(currentScope()) })
watch(() => loginCheck.refreshing, checking => {
  if (checking) clearVisible()
  else if (!document.hidden) loadWorkspaceHub()
})

async function readRecent(scope: string) {
  currentRead?.abort()
  const request = currentRead = new AbortController()
  workspaceHub.recent = []
  const items = await Promise.all(recentKeys.map(async entry => {
    try {
      if (entry.kind === 'document') {
        const doc = await knowledgeClient.getDocument(entry.id, request.signal)
        if (doc.revision_id !== entry.revisionId) return null
        return { ...entry, label: doc.title, path: documentHref(doc.id, doc.revision_id), subtitle: '已发布资料' }
      }
      if (entry.kind !== 'sku' || !catalogEnabled) return null
      const sku = await catalogClient.detail(entry.id, request.signal)
      return { ...entry, label: [sku.brand, sku.model_code, sku.name].join(' · '),
        path: '/catalog/sku/' + sku.sku_id, subtitle: sku.category_name }
    } catch { return null }
  }))
  if (request.signal.aborted || currentScope() !== scope || currentRead !== request) return
  workspaceHub.recent = items.flatMap(item => item ? [item] : [])
}

function isValidPinned(item: unknown): item is PinnedPrompt {
  if (!item || typeof item !== 'object') return false
  const record = item as Record<string, unknown>
  return (
    typeof record.id === 'string' &&
    record.id.length > 0 &&
    record.id.length <= 120 &&
    typeof record.label === 'string' &&
    record.label.length > 0 &&
    record.label.length <= 120 &&
    typeof record.prompt === 'string' &&
    record.prompt.length > 0 &&
    record.prompt.length <= 600 &&
    typeof record.pinnedAt === 'number' &&
    Number.isFinite(record.pinnedAt)
  )
}

export function loadWorkspaceHub(force = false): void {
  if (loginCheck.refreshing) return
  const scope = currentScope()
  if (!force && workspaceHub.loadedScope === scope) return
  workspaceHub.loadedScope = scope
  try {
    const rawRecent = localStorage.getItem(scopedStorageKey(RECENT_KEY))
    const parsedRecent = rawRecent ? JSON.parse(rawRecent) : []
    recentKeys = Array.isArray(parsedRecent) ? parsedRecent.filter(validKey).slice(0, MAX_RECENT) : []
  } catch {
    recentKeys = []
  }
  void readRecent(scope)
  try {
    const rawPinned = localStorage.getItem(scopedStorageKey(PINNED_KEY))
    const parsedPinned = rawPinned ? JSON.parse(rawPinned) : []
    workspaceHub.pinned = Array.isArray(parsedPinned)
      ? parsedPinned.filter(isValidPinned).slice(0, MAX_PINNED)
      : []
  } catch {
    workspaceHub.pinned = []
  }
}

function persistRecent(): void {
  try {
    localStorage.setItem(scopedStorageKey(RECENT_KEY), JSON.stringify(recentKeys.map(({ kind, id, visitedAt, revisionId }) => ({ kind, id, visitedAt, revisionId }))))
  } catch {
    // Ignore storage quota or private-mode errors
  }
}

function persistPinned(): void {
  try {
    localStorage.setItem(scopedStorageKey(PINNED_KEY), JSON.stringify(workspaceHub.pinned.slice(0, MAX_PINNED)))
  } catch {
    // Ignore storage quota or private-mode errors
  }
}

export function recordRecentEntity(entry: Omit<RecentEntity, 'visitedAt'>): void {
  loadWorkspaceHub()
  const key: RecentKey = { kind: entry.kind, id: entry.id, revisionId: entry.revisionId, visitedAt: Date.now() }
  if (loginCheck.refreshing || !validKey(key)) return
  recentKeys = [key, ...recentKeys.filter(item => item.kind !== key.kind || item.id !== key.id)].slice(0, MAX_RECENT)
  persistRecent()
  void readRecent(currentScope())
}

export function removeRecentEntity(kind: RecentEntityKind, id: string): void {
  loadWorkspaceHub()
  recentKeys = recentKeys.filter(item => item.kind !== kind || item.id !== id)
  currentRead?.abort()
  workspaceHub.recent = workspaceHub.recent.filter(item => !(item.kind === kind && item.id === id))
  persistRecent()
}

export function clearRecentEntities(): void {
  loadWorkspaceHub()
  recentKeys = []
  currentRead?.abort()
  workspaceHub.recent = []
  persistRecent()
}

export function isPromptPinned(prompt: string): boolean {
  loadWorkspaceHub()
  const normalized = prompt.trim()
  return workspaceHub.pinned.some(item => item.prompt === normalized)
}

export function pinPromptTemplate(label: string, prompt: string): PinnedPrompt | null {
  loadWorkspaceHub()
  const cleanPrompt = prompt.trim().slice(0, 600)
  const cleanLabel = (label.trim() || cleanPrompt.slice(0, 24)).slice(0, 120)
  if (!cleanPrompt) return null
  const existing = workspaceHub.pinned.find(item => item.prompt === cleanPrompt)
  if (existing) {
    existing.label = cleanLabel
    existing.pinnedAt = Date.now()
    persistPinned()
    return existing
  }
  const created: PinnedPrompt = {
    id: `pin-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`,
    label: cleanLabel,
    prompt: cleanPrompt,
    pinnedAt: Date.now(),
  }
  workspaceHub.pinned = [created, ...workspaceHub.pinned].slice(0, MAX_PINNED)
  persistPinned()
  return created
}

export function unpinPromptTemplate(idOrPrompt: string): void {
  loadWorkspaceHub()
  const target = idOrPrompt.trim()
  workspaceHub.pinned = workspaceHub.pinned.filter(item => item.id !== target && item.prompt !== target)
  persistPinned()
}

export function togglePinPromptTemplate(label: string, prompt: string): boolean {
  if (isPromptPinned(prompt)) {
    unpinPromptTemplate(prompt)
    return false
  }
  return pinPromptTemplate(label, prompt) !== null
}
