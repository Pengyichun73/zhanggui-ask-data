<script setup lang="ts">
import { currentTheme, selectTheme, themeNotice, themes } from '../services/theme'
function change(event: Event) { if (event.target instanceof HTMLSelectElement) selectTheme(event.target.value) }
</script>
<template>
  <label class="theme-select"><span class="sr-only">界面配色</span><select :value="currentTheme" aria-label="界面配色" @change="change"><option v-for="theme in themes" :key="theme.id" :value="theme.id">{{ theme.label }}</option></select><span v-if="themeNotice" class="sr-only" role="status">{{ themeNotice }}</span></label>
</template>
