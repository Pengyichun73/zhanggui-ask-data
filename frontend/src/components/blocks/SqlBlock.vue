<script setup lang="ts">
import { ref } from 'vue'
import { copy } from '../../platform'
import type { Block } from '../../types'
import Icon from '../Icon.vue'

const props = defineProps<{ block: Extract<Block, { type: 'sql' }> }>()
const copied = ref(false)
async function copySql() {
  await copy(props.block.sql)
  copied.value = true
  window.setTimeout(() => { copied.value = false }, 1800)
}
</script>

<template>
  <details class="sql-block">
    <summary><span>查看本次执行 SQL</span><Icon name="chevron-right" :size="15" /></summary>
    <pre>{{ block.sql }}</pre>
    <div class="sql-actions"><button class="button secondary" type="button" @click="copySql">{{ copied ? '已复制 SQL' : '复制 SQL' }}</button></div>
  </details>
</template>

<style scoped>
.sql-actions { display: flex; justify-content: flex-end; }
.sql-actions .button { min-height: 30px; padding: 4px 10px; font-size: 12px; }
</style>
