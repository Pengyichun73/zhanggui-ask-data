<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import type { Citation } from '../types'
import { resolveBaseUrl } from '../services/analytics'

const props = defineProps<{ citation: Citation }>()
const status = ref<'idle' | 'loading' | 'ready' | 'error'>('idle')
const message = ref('')
const checkButton = ref<HTMLButtonElement>()
const openLink = ref<HTMLAnchorElement>()
let controller: AbortController | undefined
const url = computed(() => {
  const citation = props.citation
  if (!/^[0-9a-f]{64}$/.test(citation.documentId) || !/^[0-9a-f]{64}$/.test(citation.revisionId ?? '')
    || !/^[A-Za-z0-9_-]{1,128}$/.test(citation.originRunId ?? '')) return undefined
  const query = new URLSearchParams({ revision_id: citation.revisionId!, run_id: citation.originRunId! })
  try {
    const target = new URL(`${resolveBaseUrl()}/api/v1/knowledge/documents/${citation.documentId}/original?${query}`, window.location.origin)
    return target.origin === window.location.origin ? target : undefined
  } catch { return undefined }
})
const page = computed(() => {
  const value = props.citation.pageStart ?? props.citation.pageEnd
  return Number.isSafeInteger(value) && value! > 0 ? value : undefined
})
const href = computed(() => url.value ? `${url.value.href}${page.value ? `#page=${page.value}` : ''}` : undefined)
watch(() => props.citation, () => {
  controller?.abort()
  controller = undefined
  status.value = 'idle'
  message.value = ''
})
onBeforeUnmount(() => { controller?.abort(); controller = undefined })

async function check() {
  if (!url.value || status.value === 'loading') return
  controller?.abort()
  const current = new AbortController()
  controller = current
  status.value = 'loading'
  const timeout = window.setTimeout(() => current.abort(), 30000)
  try {
    const response = await fetch(url.value, { method: 'HEAD', credentials: 'same-origin', cache: 'no-store', redirect: 'error', signal: current.signal })
    if (controller !== current) return
    if (response.ok && /^application\/pdf(?:;|$)/i.test(response.headers.get('content-type') ?? '')) {
      const restoreFocus = document.activeElement === checkButton.value
      status.value = 'ready'
      await nextTick()
      if (restoreFocus && controller === current) openLink.value?.focus({ preventScroll: true })
      return
    }
    message.value = response.status === 409 ? '资料发布状态或适用关系已变化，请重新查询。'
      : response.status === 403 || response.status === 503 ? '原件预览未开放或当前身份无权访问，请联系维护者。'
      : response.status === 404 ? '当前引用或本机原件不可用，引用摘录仍可查看。'
      : response.status === 413 ? '原件超过当前预览大小上限。'
      : response.status === 429 ? '原件读取繁忙，请稍后再检查。' : '未能核对原件访问条件，请稍后检查。'
    status.value = 'error'
  } catch {
    if (controller === current) { status.value = 'error'; message.value = '连接中断、检查超时或登录状态已变化，请确认连接与登录后重新检查。' }
  } finally {
    window.clearTimeout(timeout)
  }
}
</script>

<template>
  <section class="original-access" aria-label="原件预览" :aria-busy="status === 'loading'">
    <h3>在线查看原文</h3>
    <p class="muted small">原始 PDF 仅保留本机，打开前需实时核对当前引用与访问权限。</p>
    <p v-if="!url" class="muted small">此引用缺少原件访问所需的关联信息，或当前不是同源访问入口。</p>
    <template v-else>
      <a v-if="status === 'ready'" ref="openLink" class="button primary" :href="href" target="_blank" rel="noopener noreferrer">在线查看 PDF（新标签页）</a>
      <button v-else ref="checkButton" class="button secondary" :disabled="status === 'loading'" @click="check">{{ status === 'loading' ? '正在核对原件访问条件…' : status === 'error' ? '重新检查原件访问' : '核对权限并查看原文' }}</button>
      <p v-if="status === 'ready'" class="muted small">{{ page ? `将尝试定位至物理第 ${page} 页。` : '未提供页码，将从首页打开。' }}每次打开均重新校验权限。</p>
      <p v-if="message" class="original-error" role="status">{{ message }}</p>
    </template>
  </section>
</template>

<style scoped>
.original-access {
  padding: 14px;
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
  border-radius: 8px;
  display: grid;
  gap: 8px;
}
.original-access h3 { margin: 0; font-size: 13.5px; font-weight: 600; color: var(--color-text); }
.original-access p { margin: 0; }
.original-error { font-size: 12px; color: var(--color-danger); }
</style>
