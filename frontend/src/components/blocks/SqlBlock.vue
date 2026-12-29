<script setup lang="ts">
import type { Block } from '../../types'
import Icon from '../Icon.vue'
import CodeBlock from './CodeBlock.vue'

defineProps<{ block: Extract<Block, { type: 'sql' }> }>()
</script>

<template>
  <details class="sql-block">
    <summary><span>查看本次执行 SQL</span><Icon name="chevron-right" :size="15" /></summary>
    <CodeBlock :code="block.sql" language="sql" aria-label="本次执行 SQL" compact />
  </details>
</template>
