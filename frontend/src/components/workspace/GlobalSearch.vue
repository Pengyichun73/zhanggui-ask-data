<script setup lang="ts">
import { ref, watch } from 'vue'
import Icon from '../Icon.vue'
import { resolveBaseUrl } from '../../services/analytics'

interface SearchItem {
  title: string
  subtitle: string
  route: string
}
interface GlobalSearchResult {
  query: string
  products: SearchItem[]
  documents: SearchItem[]
  sessions: SearchItem[]
}

const keyword = ref('')
const open = ref(false)
const loading = ref(false)
const result = ref<GlobalSearchResult | null>(null)
let timer: number | undefined

watch(keyword, (val) => {
  window.clearTimeout(timer)
  const q = val.trim()
  if (!q) {
    result.value = null
    open.value = false
    return
  }
  timer = window.setTimeout(async () => {
    loading.value = true
    open.value = true
    try {
      const resp = await fetch(`${resolveBaseUrl()}/api/v1/workspace/search?q=${encodeURIComponent(q)}&limit=5`, {
        credentials: 'include',
      })
      if (resp.ok) {
        result.value = await resp.json() as GlobalSearchResult
      }
    } catch {
      result.value = null
    } finally {
      loading.value = false
    }
  }, 250)
})

function go(route: string) {
  open.value = false
  keyword.value = ''
  window.location.hash = route.startsWith('#') ? route.slice(1) : route
}

function closeDelayed() {
  window.setTimeout(() => { open.value = false }, 180)
}
</script>

<template>
  <div class="global-search-wrap">
    <label class="catalog-search input-box">
      <Icon name="search" :size="16" />
      <span class="sr-only">全局搜索商品、知识文档与历史会话</span>
      <input
        v-model="keyword"
        type="search"
        placeholder="搜索商品、文档或历史会话..."
        @focus="open = !!result"
        @blur="closeDelayed"
      />
    </label>
    <div v-if="open" class="global-search-dropdown" role="listbox">
      <div v-if="loading" class="gs-empty">正在检索…</div>
      <template v-else-if="result && (result.products.length || result.documents.length || result.sessions.length)">
        <div v-if="result.products.length" class="gs-group">
          <div class="gs-group-title">商品目录</div>
          <button v-for="item in result.products" :key="item.route" type="button" class="gs-item" @mousedown.prevent="go(item.route)">
            <strong>{{ item.title }}</strong>
            <span>{{ item.subtitle }}</span>
          </button>
        </div>
        <div v-if="result.documents.length" class="gs-group">
          <div class="gs-group-title">知识文档</div>
          <button v-for="item in result.documents" :key="item.route" type="button" class="gs-item" @mousedown.prevent="go(item.route)">
            <strong>{{ item.title }}</strong>
            <span>{{ item.subtitle }}</span>
          </button>
        </div>
        <div v-if="result.sessions.length" class="gs-group">
          <div class="gs-group-title">历史会话</div>
          <button v-for="item in result.sessions" :key="item.route" type="button" class="gs-item" @mousedown.prevent="go(item.route)">
            <strong>{{ item.title }}</strong>
            <span>{{ item.subtitle }}</span>
          </button>
        </div>
      </template>
      <div v-else class="gs-empty">未找到匹配的商品、文档或会话</div>
    </div>
  </div>
</template>

<style scoped>
.global-search-wrap { position: relative; min-width: 240px; }
.catalog-search { display: flex; align-items: center; gap: 8px; height: 36px; padding: 0 12px; background: #fff; border: 1px solid #cbd5e1; border-radius: 8px; }
.catalog-search:focus-within { border-color: #2563eb; box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.14); }
.catalog-search input { border: 0; outline: none; box-shadow: none; background: transparent; width: 100%; font-size: 13px; color: #0f172a; }
.global-search-dropdown { position: absolute; top: calc(100% + 6px); left: 0; right: 0; min-width: 320px; background: #fff; border: 1px solid rgba(15, 23, 42, 0.12); border-radius: 10px; padding: 6px; z-index: 60; max-height: 400px; overflow-y: auto; }
.gs-group + .gs-group { border-top: 1px solid rgba(15, 23, 42, 0.08); margin-top: 4px; padding-top: 4px; }
.gs-group-title { font-size: 11px; font-weight: 600; color: #64748b; padding: 4px 8px; }
.gs-item { width: 100%; text-align: left; background: transparent; border: 0; border-radius: 6px; padding: 6px 8px; display: flex; flex-direction: column; gap: 2px; cursor: pointer; }
.gs-item:hover { background: #eff6ff; }
.gs-item strong { font-size: 13px; color: #0f172a; font-weight: 500; }
.gs-item span { font-size: 11.5px; color: #64748b; }
.gs-empty { padding: 12px; text-align: center; font-size: 12.5px; color: #64748b; }
</style>
