<script setup lang="ts">
import AppSelect from './AppSelect.vue'
import { currentTheme, selectTheme, themeNotice, themes } from '../services/theme'
const options = themes.map(theme => ({ value: theme.id, label: theme.label }))
</script>
<template>
  <label class="theme-select"><span class="sr-only">界面配色</span><AppSelect :model-value="currentTheme" :options="options" aria-label="界面配色" @update:model-value="selectTheme" /><span v-if="themeNotice" class="sr-only" role="status">{{ themeNotice }}</span></label>
</template>
