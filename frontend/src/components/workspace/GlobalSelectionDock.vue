<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { clearComparison, comparisonHref, removeComparison, removeSelection, selection } from '../../features/catalog/selection-store'

const props = defineProps<{ menu?: boolean }>()
defineEmits<{ navigate: [] }>()
const expanded = ref(false)
const compareCount = computed(() => selection.compareIds.length)
const selectionCount = computed(() => selection.items.length)
const listUnavailable = computed(() => selection.persistence === 'not_loaded' || selection.persistence === 'conflict' || selection.persistence === 'unavailable')
const panel = ref<HTMLElement>()
const manage = ref<HTMLButtonElement>()

watch(compareCount, count => { if (!count) expanded.value = false })

function labelForSku(id: string): string {
  if (selection.compareLabels[id]) return selection.compareLabels[id]!
  const saved = selection.items.find(item => item.skuId === id)
  if (saved) return saved.model || saved.name
  return id
}

function skuHref(id: string): string {
  return `#/catalog/sku/${encodeURIComponent(id)}`
}

function remove(id: string, list = false) {
  if (list) removeSelection(id)
  else if (id) removeComparison(id)
  else clearComparison()
  void nextTick(() => {
    const target = props.menu
      ? panel.value?.querySelector<HTMLElement>(list ? '.list-link' : '.compare-link')
      : !compareCount.value ? document.getElementById('catalog-main')
      : manage.value?.offsetWidth ? manage.value : panel.value?.querySelector<HTMLElement>('.bar-primary')
    target?.focus({ preventScroll: true })
  })
}
</script>

<template>
  <section v-if="menu" ref="panel" class="selection-menu" aria-label="选型管理">
    <div class="menu-heading">
      <a class="compare-link" :href="comparisonHref()" @click="$emit('navigate')">规格对比 · {{ compareCount }}/4</a>
      <button v-if="compareCount" type="button" @click="remove('')">清空对比</button>
    </div>
    <ul v-if="compareCount">
      <li v-for="id in selection.compareIds" :key="id">
        <a :href="skuHref(id)" @click="$emit('navigate')">{{ labelForSku(id) }}</a>
        <button type="button" :aria-label="`移出对比：${labelForSku(id)}`" @click="remove(id)">移出</button>
      </li>
    </ul>
    <p v-else>尚未添加对比型号</p>
    <div class="menu-heading">
      <a class="list-link" href="#/catalog/selection" @click="$emit('navigate')">
        本机选型清单 · {{ listUnavailable && !selectionCount ? '—' : selectionCount }}
      </a>
      <a href="#/catalog/selection" @click="$emit('navigate')">查看全部</a>
    </div>
    <p v-if="listUnavailable" role="status">{{ selection.notice || '正在读取本机清单…' }}</p>
    <ul v-if="selectionCount">
      <li v-for="item in selection.items.slice(0, 5)" :key="item.skuId">
        <a :href="skuHref(item.skuId)" @click="$emit('navigate')">{{ item.model || item.name }}</a>
        <span>×{{ item.quantity }}</span>
        <button type="button" :disabled="selection.persistence === 'conflict'" :aria-label="`移出清单：${item.name}`" @click="remove(item.skuId, true)">移出</button>
      </li>
    </ul>
    <p v-else-if="!listUnavailable">清单为空</p>
  </section>

  <aside v-else-if="compareCount" ref="panel" class="global-compare-bar" aria-label="已选对比型号">
    <div class="bar-content">
      <strong aria-live="polite">对比 {{ compareCount }}/4</strong>
      <button ref="manage" type="button" class="bar-manage" :aria-expanded="expanded" aria-controls="compare-choices" @click="expanded = !expanded">
        {{ expanded ? '收起' : '管理' }}
      </button>
      <div id="compare-choices" class="bar-choices" :class="{ expanded }">
        <button v-for="id in selection.compareIds" :key="id" type="button" class="bar-chip"
          :aria-label="`移出对比：${labelForSku(id)}`" :title="labelForSku(id)" @click="remove(id)">
          <span>{{ labelForSku(id) }}</span> <span aria-hidden="true">×</span>
        </button>
        <button type="button" class="bar-clear" @click="remove('')">清空</button>
      </div>
      <a class="bar-primary" :href="comparisonHref()">{{ compareCount === 1 ? '查看单品对比' : '立即对比' }}</a>
    </div>
  </aside>
</template>

<style scoped>
.selection-menu { padding: 4px 8px; font-size: var(--font-table); }
.menu-heading, li { display: flex; align-items: center; gap: 8px; min-height: 40px; }
.menu-heading { justify-content: space-between; }
.menu-heading:not(:first-child) { border-top: 1px solid var(--color-border); margin-top: 10px; padding-top: 8px; }
.menu-heading > a:first-child { font-weight: 600; }
.menu-heading > :last-child, li button, .bar-manage { color: var(--color-primary); }
.selection-menu a:hover { text-decoration: underline; }
.selection-menu p { color: var(--color-text-muted); font-size: var(--font-auxiliary); overflow-wrap: anywhere; }
.selection-menu ul { padding: 0; margin: 0; }
li a { flex: 1; min-width: 0; overflow-wrap: anywhere; }
li span { color: var(--color-secondary); }
.selection-menu button, .bar-content button { min-height: 36px; padding: 0 6px; }
.global-compare-bar {
  container: compare-bar / inline-size;
  flex: none;
  background: var(--color-surface);
  border-top: 1px solid var(--color-border);
  padding: 8px var(--layout-content-inset) calc(8px + env(safe-area-inset-bottom, 0px));
}
.bar-content, .bar-choices, .bar-chip, .bar-primary { display: flex; align-items: center; gap: 8px; min-width: 0; }
.bar-content { max-width: 1440px; margin: auto; font-size: var(--font-table); white-space: nowrap; }
.bar-manage { display: none; }
.bar-choices { flex: 1; }
.bar-chip { color: var(--color-primary); background: var(--color-selected); border-radius: var(--radius-control); max-width: 180px; }
.bar-chip span:first-child { overflow: hidden; text-overflow: ellipsis; }
.bar-clear { margin-left: auto; color: var(--color-secondary); }
.bar-primary { margin-left: auto; min-height: 40px; padding: 0 14px; color: var(--color-on-primary); background: var(--color-primary); border-radius: var(--radius-control); font-weight: 600; }
.bar-primary:hover { background: var(--color-primary-hover); }
@container compare-bar (max-width: 680px) {
  .bar-content { flex-wrap: wrap; }
  .bar-manage { display: inline-flex; align-items: center; }
  .bar-choices { display: none; }
  .bar-choices.expanded { display: flex; flex: 1 0 100%; order: 1; flex-wrap: wrap; max-height: 30dvh; overflow: auto; padding: 4px; }
}
@media (pointer: coarse) {
  .selection-menu button, .bar-content button, .bar-primary { min-height: 44px; min-width: 44px; }
}
</style>
