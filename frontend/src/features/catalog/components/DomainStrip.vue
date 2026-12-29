<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { CatalogMetadata, CatalogQuery } from '../types'
import { catalogHref } from '../catalog-query'
const props = defineProps<{ metadata: CatalogMetadata; query: CatalogQuery }>()
const nav = ref<HTMLElement>()
let observer: ResizeObserver | undefined
function href(domain: string | null) { return catalogHref({ ...props.query, domain, category_id: null, brand: null, brands: [], filters: [], offset: 0 }) }
async function revealSelection() {
  await nextTick()
  const node = nav.value
  const selected = node?.querySelector<HTMLElement>('[aria-current="page"]')
  if (node && selected && (selected.offsetLeft < node.scrollLeft || selected.offsetLeft + selected.offsetWidth > node.scrollLeft + node.clientWidth)) node.scrollLeft = selected.offsetLeft
}
watch(() => [props.query.domain, props.metadata], revealSelection, { deep: true })
onMounted(() => { observer = new ResizeObserver(() => void revealSelection()); if (nav.value) observer.observe(nav.value); void revealSelection() })
onBeforeUnmount(() => observer?.disconnect())
</script>
<template>
  <nav ref="nav" class="domain-strip" aria-label="业务领域，计数为未筛选的全库型号数">
    <a class="domain-btn" :class="{ 'is-active': !query.domain }" :href="href(null)" :aria-current="!query.domain ? 'page' : undefined">
      全部领域 <span class="domain-cnt">{{ metadata.total }}</span>
    </a>
    <a
      v-for="domain in metadata.domains"
      :key="domain.id"
      class="domain-btn"
      :class="{ 'is-active': query.domain === domain.id }"
      :href="href(domain.id)"
      :aria-current="query.domain === domain.id ? 'page' : undefined"
    >
      {{ domain.name }} <span class="domain-cnt">{{ domain.count }}</span>
    </a>
  </nav>
</template>
<style scoped>
.domain-strip {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--color-border);
}
.domain-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 12px;
  border-radius: 999px;
  border: 1px solid transparent;
  background: var(--color-surface-subtle);
  color: var(--color-secondary);
  font-size: 12.5px;
  font-weight: 500;
  text-decoration: none;
  white-space: nowrap;
  transition: background-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), border-color var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.domain-btn:hover {
  background: var(--color-surface-subtle);
  color: var(--color-text);
}
.domain-btn.is-active {
  background: var(--color-selected);
  border-color: var(--color-primary-border);
  color: var(--color-primary);
  font-weight: 600;
}
.domain-cnt {
  font-size: 11px;
  font-variant-numeric: tabular-nums;
  color: var(--color-secondary);
}
.domain-btn.is-active .domain-cnt {
  color: var(--color-primary-hover);
}
</style>
