import { computed, inject, provide, ref, type ComputedRef, type InjectionKey } from 'vue'
import { useCatalogRead } from '../features/catalog/useCatalogRead'
import { readProposalAccess } from '../services/admin-proposals'
import { readAdminAccess } from '../services/admin'
import { resolveBaseUrl } from '../services/analytics'
import { PlatformApi } from '../services/api'
import { loginCheck } from '../services/auth'
import { readCatalogAccess } from '../services/catalog-management'
import { administrationLinks } from '../services/navigation'

const navigationKey: InjectionKey<ComputedRef<ReturnType<typeof administrationLinks>>> = Symbol('navigation')

export function provideNavigationAccess(path: ComputedRef<string>) {
  const api = new PlatformApi(resolveBaseUrl())
  const attempt = ref(0)
  const target = computed(() => {
    if (loginCheck.refreshing || path.value === '/catalog-preview') return null
    return (path.value.startsWith('/admin') || path.value === '/catalog/manage' || path.value === '/knowledge/governance'
      ? path.value : 'workbench') + ':' + attempt.value
  })
  const key = () => target.value
  const admin = useCatalogRead(readAdminAccess, key, { cache: 'no-store' })
  const catalog = useCatalogRead(readCatalogAccess, key, { cache: 'no-store' })
  const knowledge = useCatalogRead(signal => api.knowledgeAccess(signal), key, { cache: 'no-store' })
  const proposals = useCatalogRead(readProposalAccess,
    () => admin.data.value?.permissions.includes('ai.propose') ? key() : null, { cache: 'no-store' })
  const links = computed(() => administrationLinks(
    admin.data.value?.permissions.filter(value => value !== 'ai.propose' || proposals.data.value?.can_propose) ?? [],
    catalog.data.value?.can_manage === true, knowledge.data.value?.can_manage === true))
  provide(navigationKey, links)
  const allowed = computed(() => path.value === '/knowledge/governance'
    ? Boolean(knowledge.data.value?.can_read_governance || knowledge.data.value?.can_recover || knowledge.data.value?.can_manage)
    : links.value.some(link => link.path === path.value))
  const checking = computed(() => loginCheck.refreshing || [admin, catalog, knowledge, proposals].some(read => read.loading.value))
  const failed = computed(() => [admin, catalog, knowledge, proposals].some(read => read.error.value))
  return { allowed, checking, failed, retry: () => { attempt.value++ } }
}

export function useAdministrationLinks() {
  return inject(navigationKey, computed(() => administrationLinks([])))
}
