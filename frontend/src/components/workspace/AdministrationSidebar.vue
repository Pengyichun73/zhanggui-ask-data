<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { auth } from '../../services/auth'
import { administrationLinks } from '../../services/navigation'
import { readCatalogAccess } from '../../services/catalog-management'
import { useCatalogRead } from '../../features/catalog/useCatalogRead'

const access = useCatalogRead(readCatalogAccess, () => 'workbench-navigation-access')
const links = computed(() => administrationLinks(auth.user?.permissions ?? [], access.data.value?.can_manage))
const groups = computed(() => [...new Set(links.value.map(link => link.group))])
const path = ref(window.location.hash.slice(1).split('?')[0])
const opened = ref(false)
const trigger = ref<HTMLButtonElement>()
function sync() { path.value = window.location.hash.slice(1).split('?')[0]; opened.value = false }
function close() { opened.value = false; trigger.value?.focus() }
onMounted(() => window.addEventListener('hashchange', sync))
onBeforeUnmount(() => window.removeEventListener('hashchange', sync))
</script>

<template>
  <aside class="administration-sidebar" @keydown.esc.stop="close">
    <button ref="trigger" class="button secondary administration-menu-toggle" :aria-expanded="opened" aria-controls="administration-links" @click="opened = !opened">管理中心菜单</button>
    <nav id="administration-links" :class="{ 'is-open': opened }" aria-label="管理中心">
      <a class="administration-return" href="#/catalog">← 返回商品前台</a>
      <section v-for="group in groups" :key="group">
        <h2>{{ group }}</h2>
        <a v-for="link in links.filter(item => item.group === group)" :key="link.path" :href="`#${link.path}`" :aria-current="path === link.path ? 'page' : undefined">{{ link.title }}</a>
      </section>
      <p v-if="!links.length" role="status">暂无可用的管理入口。</p>
    </nav>
  </aside>
</template>

<style scoped>
.administration-sidebar { width: 224px; flex: 0 0 224px; overflow-y: auto; padding: 24px 16px; border-right: 1px solid var(--color-border); background: var(--color-surface); }
nav { display: grid; gap: 24px; }
section { display: grid; gap: 4px; }
h2 { margin: 0 12px 8px; font-size: 12px; color: var(--color-muted); }
a { display: block; padding: 10px 12px; border-radius: 8px; text-decoration: none; color: var(--color-secondary); }
a:hover { background: var(--color-surface-subtle); }
a[aria-current] { color: var(--color-primary); background: var(--color-selected); font-weight: 600; }
.administration-menu-toggle { display: none; }
@media (max-width: 1023px) {
  .administration-sidebar { width: auto; flex: none; padding: 8px 16px; overflow: visible; border-right: 0; border-bottom: 1px solid var(--color-border); }
  .administration-menu-toggle { display: inline-flex; }
  nav { display: none; }
  nav.is-open { display: grid; position: absolute; z-index: 70; inset: auto 16px; max-height: 70dvh; overflow: auto; padding: 16px; background: var(--color-surface); border: 1px solid var(--color-border); border-radius: 12px; box-shadow: 0 12px 32px var(--color-neutral-ring); }
}
</style>
