<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { catalogClient, catalogMediaUrl } from '../../../services/catalog'
import { useCatalogRead } from '../useCatalogRead'
import { parseCatalogQuery } from '../catalog-query'
import { PAGE_SIZE } from '../../../services/pagination'
import { scopedStorageKey } from '../../../services/storage-scope'
import Icon from '../../../components/Icon.vue'

defineEmits<{ create: [] }>()
const preferenceKey = scopedStorageKey('zhanggui.management-list-position.v1')
function savedQuery() {
  try { return parseCatalogQuery(new URLSearchParams(sessionStorage.getItem(preferenceKey) ?? '')) }
  catch { return parseCatalogQuery(new URLSearchParams()) }
}
const previous = savedQuery()
const keyword = ref(previous.q)
const category = ref(previous.category_id ?? '')
const brand = ref(previous.brand ?? '')
const offset = ref(previous.offset)
const metadata = useCatalogRead(signal => catalogClient.metadata(null, signal), () => 'managed-product-metadata')
const query = computed(() => parseCatalogQuery(new URLSearchParams({
  q: keyword.value,
  ...(category.value ? { category_id: category.value } : {}),
  ...(brand.value ? { brand: brand.value } : {}),
  offset: String(offset.value),
})))
const read = useCatalogRead(signal => catalogClient.list(query.value, signal), () => JSON.stringify(query.value))
const hasFilter = computed(() => Boolean(keyword.value || category.value || brand.value))
const currentPage = computed(() => Math.floor(offset.value / PAGE_SIZE) + 1)
const totalPages = computed(() => Math.max(1, Math.ceil((read.data.value?.total ?? 0) / PAGE_SIZE)))

function clearFilters() {
  keyword.value = ''
  category.value = ''
  brand.value = ''
}
watch([keyword, category, brand], () => { offset.value = 0 })
watch(query, value => {
  try {
    sessionStorage.setItem(preferenceKey, new URLSearchParams({
      q: value.q,
      ...(value.category_id ? { category_id: value.category_id } : {}),
      ...(value.brand ? { brand: value.brand } : {}),
      offset: String(value.offset),
    }).toString())
  } catch {}
})
</script>

<template>
  <section class="mpl-card" aria-label="目录商品管理清单">
    <header class="mpl-head">
      <div class="mpl-head-copy">
        <div class="mpl-title-row">
          <h2>目录商品</h2>
          <span v-if="read.data.value" class="mpl-total-pill mono">{{ read.data.value.total }} 款</span>
        </div>
        <p>这里维护前台目录商品、规格证据与图库；历史商品主数据保留在只读业务台账中。</p>
      </div>
      <button type="button" class="mpl-btn-primary" @click="$emit('create')">+ 新建商品</button>
    </header>

    <div class="mpl-toolbar">
      <div class="mpl-search-box">
        <Icon name="search" :size="15" class="mpl-search-icon" />
        <input v-model="keyword" type="search" maxlength="200" placeholder="搜索商品名称、型号或 SKU…" aria-label="商品名称或型号" />
        <button v-if="keyword" type="button" class="mpl-clear-icon" aria-label="清空关键字" @click="keyword = ''">
          <Icon name="x" :size="13" />
        </button>
      </div>
      <select v-model="category" class="mpl-select" aria-label="按类别筛选">
        <option value="">全部类别</option>
        <option v-for="item in metadata.data.value?.items" :key="item.id" :value="item.id">{{ item.name }}</option>
      </select>
      <select v-model="brand" class="mpl-select" aria-label="按品牌筛选">
        <option value="">全部品牌</option>
        <option v-for="item in metadata.data.value?.brands" :key="item" :value="item">{{ item }}</option>
      </select>
      <button v-if="hasFilter" type="button" class="mpl-btn-ghost" @click="clearFilters">清空筛选</button>
    </div>

    <p v-if="metadata.error.value" class="mpl-alert danger" role="alert">
      筛选项读取失败：{{ metadata.error.value.message }}
      <button type="button" class="mpl-link-btn" @click="metadata.refresh">重新读取</button>
    </p>
    <div v-if="read.loading.value" class="mpl-skeleton-list" role="status" aria-label="正在读取商品">
      <div v-for="n in 4" :key="n" class="mpl-skeleton-row"></div>
    </div>
    <p v-else-if="read.error.value" class="mpl-alert danger" role="alert">
      {{ read.error.value.message }}
      <button type="button" class="mpl-link-btn" @click="read.refresh">重新读取</button>
    </p>

    <template v-else-if="read.data.value">
      <div v-if="!read.data.value.items.length" class="mpl-empty">
        <Icon name="file-text" :size="24" />
        <p>{{ hasFilter ? '没有匹配当前筛选条件的商品。' : '目录中暂无商品。' }}</p>
        <button v-if="hasFilter" type="button" class="mpl-btn-secondary" @click="clearFilters">清空筛选</button>
      </div>

      <ul v-else class="mpl-list">
        <li v-for="item in read.data.value.items" :key="item.sku_id" class="mpl-row">
          <div class="mpl-thumb">
            <img v-if="item.image_path" :src="catalogMediaUrl(item.image_path)" :alt="item.name" loading="lazy" />
            <span v-else class="mpl-thumb-fallback">{{ item.brand.slice(0, 2) }}</span>
          </div>
          <div class="mpl-info">
            <div class="mpl-name-line">
              <strong>{{ item.name }}</strong>
              <span class="mpl-ver-chip mono">v{{ item.catalog_version }}</span>
              <span :class="['mpl-doc-chip', item.document_count > 0 ? 'is-ok' : 'is-warn']">
                {{ item.document_count > 0 ? `${item.document_count} 份资料` : '未关联资料' }}
              </span>
            </div>
            <div class="mpl-meta-line">
              <span class="mpl-brand-chip">{{ item.brand }}</span>
              <code class="mpl-code mono">{{ item.model_code }}</code>
              <span class="mpl-cat-text">{{ item.category_name }}</span>
                <span class="mono">SKU {{ item.sku_id }}</span>
            </div>
          </div>
          <div class="mpl-actions">
            <a class="mpl-btn-secondary" :href="`#/catalog/manage?sku_id=${encodeURIComponent(item.sku_id)}`">维护商品</a>
            <a class="mpl-btn-ghost" :href="`#/catalog/sku/${encodeURIComponent(item.sku_id)}`">查看前台 ↗</a>
          </div>
        </li>
      </ul>

      <nav class="mpl-pager" aria-label="商品管理分页">
        <span class="mpl-pager-info mono">第 {{ currentPage }} / {{ totalPages }} 页 · 每页 {{ PAGE_SIZE }} 条 · 共 {{ read.data.value.total }} 条</span>
        <div class="mpl-pager-btns">
          <button type="button" class="mpl-btn-secondary" :disabled="offset === 0" @click="offset = Math.max(0, offset - PAGE_SIZE)">上一页</button>
          <button type="button" class="mpl-btn-secondary" :disabled="offset + PAGE_SIZE >= read.data.value.total" @click="offset += PAGE_SIZE">下一页</button>
        </div>
      </nav>
    </template>
  </section>
</template>

<style scoped>
.mpl-card {
  grid-template-columns: minmax(0, 1fr);
  overflow-wrap: anywhere;
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: 14px;
  padding: 22px 24px;
  box-shadow: var(--shadow-card);
  display: grid;
  gap: 18px;
}
.mpl-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
}
.mpl-head-copy { display: grid; gap: 4px; }
.mpl-title-row { display: flex; align-items: center; gap: 10px; }
.mpl-title-row h2 { margin: 0; font-size: 17px; font-weight: 700; color: var(--color-text); }
.mpl-total-pill {
  font-size: 13px;
  font-weight: 700;
  color: var(--color-primary);
  background: var(--color-selected);
  border: 1px solid var(--color-primary-border);
  border-radius: 999px;
  padding: 2px 9px;
}
.mpl-head-copy p { margin: 0; font-size: 13px; color: var(--color-secondary); }
.mpl-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  padding: 12px;
  border-radius: 10px;
  border: 1px solid var(--color-border);
  background: var(--color-surface-subtle);
}
.mpl-search-box {
  flex: 1 1 240px;
  min-width: 180px;
  display: flex;
  align-items: center;
  gap: 8px;
  height: 38px;
  padding: 0 12px;
  border-radius: 8px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  transition: border-color 140ms ease, box-shadow 140ms ease;
}
.mpl-search-box:focus-within {
  border-color: var(--color-primary);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--color-primary) 14%, transparent);
}
.mpl-search-icon { color: var(--color-muted); flex-shrink: 0; }
.mpl-search-box input {
  flex: 1;
  min-width: 0;
  border: 0;
  outline: none;
  background: transparent;
  font-size: 13px;
  color: var(--color-text);
}
.mpl-clear-icon {
  border: 0;
  background: transparent;
  color: var(--color-muted);
  cursor: pointer;
  display: grid;
  place-items: center;
  padding: 2px;
}
.mpl-select {
  height: 38px;
  min-width: 148px;
  padding: 0 12px;
  border-radius: 8px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-text);
  font-size: 13px;
  cursor: pointer;
}
.mpl-select:focus {
  outline: none;
  border-color: var(--color-primary);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--color-primary) 14%, transparent);
}
.mpl-btn-primary,
.mpl-btn-secondary,
.mpl-btn-ghost {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 36px;
  padding: 0 14px;
  border-radius: 8px;
  font-size: 13px;
  font-weight: 600;
  text-decoration: none;
  cursor: pointer;
  white-space: nowrap;
  transition: transform 120ms ease, background-color 140ms ease, border-color 140ms ease;
}
.mpl-btn-primary {
  border: 0;
  color: var(--color-on-primary);
  background: var(--color-primary);
  box-shadow: 0 3px 10px -2px color-mix(in srgb, var(--color-link) calc(0.35 * 100%), transparent);
}
.mpl-btn-primary:hover { background: var(--color-primary-hover); }
.mpl-btn-secondary {
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-text);
}
.mpl-btn-secondary:hover:not(:disabled) {
  border-color: var(--color-primary);
  color: var(--color-primary);
  background: var(--color-selected);
}
.mpl-btn-secondary:disabled { opacity: 0.45; cursor: not-allowed; }
.mpl-btn-ghost {
  border: 1px solid transparent;
  background: transparent;
  color: var(--color-primary);
  padding: 0 10px;
}
.mpl-btn-ghost:hover { background: var(--color-selected); }
.mpl-list {
  list-style: none;
  padding: 0;
  margin: 0;
  display: grid;
  gap: 10px;
}
.mpl-row {
  display: grid;
  grid-template-columns: 68px minmax(0, 1fr) auto;
  align-items: center;
  gap: 14px;
  padding: 12px 14px;
  border: 1px solid var(--color-border);
  border-radius: 12px;
  background: var(--color-surface);
  transition: border-color 150ms ease, box-shadow 150ms ease, transform 150ms ease;
}
.mpl-row:hover {
  border-color: var(--color-primary-border);
  box-shadow: 0 6px 16px -6px color-mix(in srgb, var(--color-link) calc(0.14 * 100%), transparent);
  transform: translateY(-1px);
}
.mpl-thumb {
  width: 68px;
  height: 50px;
  border-radius: 8px;
  border: 1px solid var(--color-border);
  background: var(--color-surface-subtle);
  overflow: hidden;
  display: grid;
  place-items: center;
}
.mpl-thumb img { width: 100%; height: 100%; object-fit: contain; padding: 4px; }
.mpl-thumb-fallback { font-size: 13px; font-weight: 700; color: var(--color-primary); letter-spacing: 0.02em; }
.mpl-info { display: grid; gap: 5px; min-width: 0; }
.mpl-name-line { display: flex; align-items: center; flex-wrap: wrap; gap: 7px; }
.mpl-name-line strong { font-size: 14.5px; color: var(--color-text); }
.mpl-ver-chip {
  font-size: 13px;
  font-weight: 600;
  padding: 1px 6px;
  border-radius: 4px;
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
  color: var(--color-secondary);
}
.mpl-doc-chip {
  font-size: 13px;
  font-weight: 600;
  padding: 1px 7px;
  border-radius: 999px;
}
.mpl-doc-chip.is-ok { background: var(--color-success-bg); color: var(--color-success); border: 1px solid var(--color-success-border); }
.mpl-doc-chip.is-warn { background: var(--color-warning-bg); color: var(--color-warning); border: 1px solid var(--color-warning-border); }
.mpl-meta-line { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; font-size: 13px; color: var(--color-secondary); }
.mpl-brand-chip { font-weight: 600; color: var(--color-text); }
.mpl-code { font-size: 13px; color: var(--color-secondary); background: var(--color-surface-subtle); padding: 1px 6px; border-radius: 4px; }
.mpl-actions { display: flex; align-items: center; gap: 8px; flex-shrink: 0; }
.mpl-pager {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--color-border);
}
.mpl-pager-info { font-size: 13px; color: var(--color-secondary); }
.mpl-pager-btns { display: flex; gap: 8px; }
.mpl-alert { margin: 0; padding: 10px 14px; border-radius: 8px; font-size: 13px; border: 1px solid var(--color-danger-border); background: var(--color-danger-bg); color: var(--color-danger); }
.mpl-link-btn { border: 0; background: transparent; color: inherit; text-decoration: underline; cursor: pointer; margin-left: 8px; font-weight: 600; }
.mpl-empty { display: grid; justify-items: center; gap: 10px; padding: 36px 16px; color: var(--color-secondary); border: 1px dashed var(--color-border-strong); border-radius: 12px; }
.mpl-empty p { margin: 0; font-size: 13.5px; }
.mpl-skeleton-list { display: grid; gap: 10px; }
.mpl-skeleton-row { height: 74px; border-radius: 12px; background: var(--skeleton-fill); background-size: 200% 100%; animation: var(--skeleton-motion, none); }
.mono { font-family: var(--font-mono); font-variant-numeric: tabular-nums; }
@container maintenance (max-width: 760px) {
  .mpl-toolbar { display: grid; grid-template-columns: minmax(0, 1fr); }
  .mpl-search-box, .mpl-select { min-width: 0; width: 100%; min-height: 44px; }
  .mpl-search-box input, .mpl-select { font-size: 16px; }
  .mpl-actions, .mpl-pager-btns { flex-wrap: wrap; }
  .mpl-card :is(button, a) { min-height: 44px; }
  .mpl-card { padding: 16px; }
  .mpl-row { grid-template-columns: 52px minmax(0, 1fr); padding: 10px; gap: 10px; }
  .mpl-thumb { width: 52px; height: 52px; }
  .mpl-actions { grid-column: 1 / -1; justify-content: flex-end; }
}
</style>
