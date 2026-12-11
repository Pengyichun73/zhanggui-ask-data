<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import Icon from '../Icon.vue'
import WorkbenchThemeMenu from './WorkbenchThemeMenu.vue'
import { comparisonHref, selection } from '../../features/catalog/selection-store'
import { catalogHref, parseCatalogQuery } from '../../features/catalog/catalog-query'
import { useCatalogRead } from '../../features/catalog/useCatalogRead'
import { readCatalogAccess } from '../../services/catalog-management'
import { readAdminAccess } from '../../services/admin'

const props = defineProps<{ opened: boolean; modal: boolean }>()
defineEmits<{ toggle: [event: MouseEvent] }>()
const menu = ref<HTMLDetailsElement>()
const route = ref(window.location.hash.slice(1))
const query = ref('')
const track = ref<HTMLElement>()
const pill = ref({ width: '0px', transform: 'translate3d(0,0,0)' })
const access = useCatalogRead(readCatalogAccess, () => route.value.split('?')[0] === '/catalog-preview' ? null : 'workbench-navigation-access')
const admin = useCatalogRead(readAdminAccess, () => route.value.split('?')[0] === '/catalog-preview' ? null : 'workbench-navigation-admin')
const active = computed(() => route.value.split('?')[0]?.startsWith('/admin') ? 'admin' : route.value.startsWith('/orders') ? 'orders' : route.value.startsWith('/catalog/compare') ? 'compare' : route.value.startsWith('/catalog/selection') ? 'selection' : route.value.startsWith('/catalog/manage') ? 'manage' : 'catalog')
const tabs = computed(() => [
  { id: 'catalog', label: '商品货架', href: '#/catalog', count: null },
  { id: 'compare', label: '规格对比', href: comparisonHref(), count: selection.compareIds.length },
  { id: 'selection', label: '选型清单', href: '#/catalog/selection', count: selection.items.length },
  { id: 'orders', label: '本人订单', href: '#/orders', count: null },
  ...(access.data.value?.can_manage ? [{ id: 'manage', label: '商品管理', href: '#/catalog/manage', count: null }] : []),
  ...(admin.data.value?.can_access_admin ? [{ id: 'admin', label: '管理后台', href: '#/admin', count: null }] : []),
])
let observer: ResizeObserver | undefined
function measure() {
  const selected = track.value?.querySelector<HTMLElement>('[aria-current="page"]')
  if (selected) pill.value = { width: `${selected.offsetWidth}px`, transform: `translate3d(${selected.offsetLeft}px,0,0)` }
}
function syncRoute() {
  route.value = window.location.hash.slice(1)
  query.value = new URLSearchParams(route.value.split('?')[1] ?? '').get('q') ?? ''
  void nextTick(measure)
}
function search() {
  let existing
  try { existing = parseCatalogQuery(new URLSearchParams(route.value.split('?')[1] ?? '')) }
  catch { existing = parseCatalogQuery(new URLSearchParams()) }
  window.location.hash = catalogHref({ ...existing, q: query.value, offset: 0 }).slice(1)
}
watch(tabs, () => void nextTick(measure), { deep: true })
onMounted(() => { syncRoute(); observer = new ResizeObserver(measure); if (track.value) observer.observe(track.value); window.addEventListener('hashchange', syncRoute) })
onBeforeUnmount(() => { observer?.disconnect(); window.removeEventListener('hashchange', syncRoute) })
const links = [{ label: '知识库', path: '/knowledge' }, { label: '智能问数', path: '/analytics' }, { label: '客服办理', path: '/service' }, { label: '任务记录', path: '/tasks' }]
function closeMenu(event: KeyboardEvent) {
  if (!menu.value?.open) return
  event.preventDefault()
  event.stopPropagation()
  menu.value.open = false
  menu.value.querySelector('summary')?.focus({ preventScroll: true })
}
watch(() => props.modal, value => { if (value && menu.value) menu.value.open = false })
</script>

<template>
  <header class="topbar" :inert="modal">
    <a class="brand" href="#/catalog" aria-label="掌柜智元商品选型空间"><img src="/zhanggui-icon.png" width="30" height="30" alt="" /><span class="brand-title">掌柜智元</span><span class="brand-tag">V2.0 选型工作台</span></a>
    <nav ref="track" class="pill-track" aria-label="选型空间导航"><span class="pill-indicator" :style="pill" aria-hidden="true"></span><a v-for="tab in tabs" :key="tab.id" class="pill-btn tactile" :href="tab.href" :aria-current="active === tab.id ? 'page' : undefined">{{ tab.label }}<span v-if="tab.count !== null" class="badge-count">{{ tab.count }}</span></a></nav>
    <details ref="menu" class="catalog-mobile-navigation" @keydown.esc="closeMenu"><summary aria-label="展开其他功能导航"><Icon name="list-checks" :size="18" /></summary><nav aria-label="其他功能"><a v-for="link in links" :key="link.path" :href="`#${link.path}`">{{ link.label }}</a></nav></details>
    <div class="topbar-right"><form class="search-box" role="search" @submit.prevent="search"><Icon name="search" :size="16" /><input v-model="query" type="search" maxlength="200" aria-label="确定性商品搜索" placeholder="搜索商品、品牌、型号" /><button v-if="query" class="search-clear" type="button" aria-label="清空关键词并搜索" @click="query = ''; search()">×</button></form><WorkbenchThemeMenu /><a class="icon-btn tactile" href="#/workspace" aria-label="返回原工作台"><Icon name="arrow-left" :size="16" /><span class="btn-label">原工作台</span></a><button id="catalog-copilot-trigger" :class="['icon-btn', 'tactile', { 'is-active': opened }]" type="button" aria-controls="catalog-copilot" :aria-expanded="opened" :aria-label="opened ? '收起伴随助手' : '展开伴随助手'" @click="$emit('toggle', $event)"><Icon name="book-open" :size="18" /><span class="btn-label">AI 助手</span></button></div>
  </header>
</template>
