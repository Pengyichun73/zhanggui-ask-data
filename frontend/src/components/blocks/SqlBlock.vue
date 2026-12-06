<script setup lang="ts">
import { copy } from '../../platform'
import type { Block } from '../../types'
import Icon from '../Icon.vue'

defineProps<{ block: Extract<Block, { type: 'sql' }> }>()
</script>

<template>
  <details class="sql-block"><summary>查看本次 SQL <Icon name="chevron-right" :size="16" /></summary><pre>{{ block.sql }}</pre><button class="text-button" @click="copy(block.sql)">复制 SQL</button></details>
</template>
