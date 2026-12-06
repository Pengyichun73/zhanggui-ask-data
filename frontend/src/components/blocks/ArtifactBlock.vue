<script setup lang="ts">
import { download } from '../../platform'
import type { Block } from '../../types'
import Icon from '../Icon.vue'

defineProps<{ block: Extract<Block, { type: 'artifact' }> }>()
</script>

<template>
  <div class="artifact-card"><span class="file-icon"><Icon name="file-text" :size="24" /></span><span><strong>{{ block.name }}</strong><small>当前原型生成的演示文档</small></span><button class="button secondary" @click="download(block.name, block.content)"><Icon name="download" :size="16" />下载</button></div>
</template>
