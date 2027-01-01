<script setup lang="ts">
import { onMounted, onScopeDispose, ref, shallowRef, watch } from 'vue'
import { modeLabels, sessionRevision, statusLabels } from '../../platform'
import { PlatformApi, PlatformApiError, type RunSummary } from '../../services/api'
import { resolveBaseUrl } from '../../services/analytics'
import { onAccessInvalidated } from '../../services/access-context'
import Icon from '../Icon.vue'

const api = new PlatformApi(resolveBaseUrl())
const items = shallowRef<RunSummary[]>([])
const loading = ref(true)
const error = ref('')
let request: AbortController | undefined

function clear() {
  request?.abort()
  items.value = []
  loading.value = false
  error.value = ''
}
const unsubscribe = onAccessInvalidated(clear)
onScopeDispose(() => { unsubscribe(); clear() })

const identifier = /^[A-Za-z0-9_-]{1,128}$/
const dateFormat = new Intl.DateTimeFormat('zh-CN', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
async function load() {
  clear()
  const current = new AbortController()
  request = current
  loading.value = true
  try {
    const page = await api.listRuns(new URLSearchParams({ origin: 'workspace', limit: '3' }), current.signal)
    if (current.signal.aborted) return
    if (!Array.isArray(page.items) || !Number.isSafeInteger(page.total) || page.total < 0 ||
      page.items.length !== Math.min(3, page.total) || page.items.some(row =>
        !row || row.origin !== 'workspace' || typeof row.run_id !== 'string' || !identifier.test(row.run_id)
        || typeof row.title !== 'string' || !row.title.trim() || !Object.hasOwn(statusLabels, row.status)
        || !Object.hasOwn(modeLabels, row.mode) || typeof row.created_at !== 'string' || !Number.isFinite(Date.parse(row.created_at))
      )) throw new Error('INVALID_RUN_PAGE')
    items.value = page.items
  } catch (failure) {
    if (!current.signal.aborted) error.value = failure instanceof PlatformApiError && [401, 403].includes(failure.status)
      ? '当前无法访问工作台记录，请核对登录状态。' : '暂时无法读取最近记录。'
  } finally {
    if (request === current) loading.value = false
  }
}
onMounted(load)
watch(() => sessionRevision.value, load)
</script>

<template>
  <section class="recent" aria-label="最近工作台任务" :aria-busy="loading">
    <header>
      <h3>最近提问</h3>
      <a href="#/tasks">全部任务 <Icon name="chevron-right" :size="14" /></a>
    </header>
    <p v-if="loading" role="status">正在读取最近记录…</p>
    <p v-else-if="error" role="alert">{{ error }} <button type="button" class="text-button" @click="load">重新读取</button></p>
    <p v-else-if="!items.length" role="status">还没有工作台任务。发送第一条问题后，可以在这里查看进度。</p>
    <a v-for="row in items" :key="row.run_id" class="recent-item" :href="'#/tasks/' + encodeURIComponent(row.run_id)">
      <span class="mode">{{ modeLabels[row.mode] }}</span>
      <strong :title="row.title">{{ row.title }}</strong>
      <span>{{ statusLabels[row.status] }}</span>
      <time :datetime="row.created_at">{{ dateFormat.format(new Date(row.created_at)) }}</time>
    </a>
  </section>
</template>

<style scoped>
.recent { min-width: 0; container-type: inline-size; color: var(--color-secondary); font-size: 13px; }
header, header a { display: flex; align-items: center; justify-content: space-between; gap: 4px; }
header { padding: 4px 0 10px; }
h3 { color: var(--color-text); font-size: 15px; margin: 0; }
a { color: var(--color-primary); text-decoration: none; }
p { margin: 0; padding: 16px; background: var(--color-surface); border-radius: var(--radius-panel, 12px); line-height: 1.6; }
.recent-item { display: grid; align-items: center; grid-template-columns: auto minmax(0, 1fr) auto auto; gap: 14px; padding: 13px 10px; color: inherit; border-top: 1px solid var(--color-border); }
.recent-item:hover, .recent-item:focus-visible { background: var(--color-selected); }
.mode { font-size: 12px; color: var(--color-primary); }
strong { color: var(--color-text); font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
time { font-size: 12px; font-variant-numeric: tabular-nums; }
@container (max-width: 480px) {
  .recent-item { grid-template-columns: auto 1fr auto; gap: 6px 12px; padding-inline: 4px; }
  strong { grid-column: 1 / -1; grid-row: 1; }
}
</style>
