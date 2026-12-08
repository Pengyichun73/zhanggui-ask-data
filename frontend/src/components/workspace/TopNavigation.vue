<script setup lang="ts">
import { ref, watch } from 'vue'
import Icon from '../Icon.vue'
import ThemeSelect from '../ThemeSelect.vue'

const props = defineProps<{ opened: boolean; modal: boolean }>()
defineEmits<{ toggle: [event: MouseEvent] }>()
const menu = ref<HTMLDetailsElement>()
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
  <header class="catalog-topbar" :inert="modal">
    <a class="catalog-brand" href="#/catalog" aria-label="掌柜智元商品选型空间"><img src="/zhanggui-icon.png" width="36" height="36" alt="" /><strong>掌柜智元</strong></a>
    <nav class="catalog-navigation" aria-label="选型空间导航"><a href="#/catalog" aria-current="page">商品目录</a><a v-for="link in links" :key="link.path" :href="`#${link.path}`">{{ link.label }}</a></nav>
    <details ref="menu" class="catalog-mobile-navigation" @keydown.esc="closeMenu"><summary aria-label="展开其他功能导航"><Icon name="list-checks" :size="18" /></summary><nav aria-label="其他功能"><a v-for="link in links" :key="link.path" :href="`#${link.path}`">{{ link.label }}</a></nav></details>
    <div class="catalog-topbar-actions"><ThemeSelect /><a class="catalog-legacy-link" href="#/workspace">原工作台</a><button id="catalog-copilot-trigger" class="catalog-icon-button" type="button" aria-controls="catalog-copilot" :aria-expanded="opened" :aria-label="opened ? '收起伴随助手' : '展开伴随助手'" @click="$emit('toggle', $event)"><Icon name="book-open" :size="18" /><span class="catalog-assistant-label">助手</span></button></div>
  </header>
</template>
