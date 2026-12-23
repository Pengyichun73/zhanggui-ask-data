<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { managementApi, runCatalogCommand } from '../../../services/catalog-management'
import { specLabel, type CatalogDetail } from '../types'
import AppSelect from '../../../components/AppSelect.vue'
const props = defineProps<{ detail: CatalogDetail; blocked: boolean }>()
const emit = defineEmits<{ saved: [value: {sku_id: string; catalog_version: number}] }>()
const id = ref(''), input = ref(''), source = ref(''), url = ref(''), excerpt = ref(''), page = ref<number | null>(null)
const spec = computed(() => props.detail.specifications.find(item => item.id === id.value))
const review = ref(false), error = ref('')
watch([spec, () => props.detail.catalog_version], () => { review.value = false; input.value = ''; source.value = ''; url.value = ''; excerpt.value = ''; page.value = null; error.value = '' }, {flush:'sync'})
async function submit() {
  if (!spec.value || props.blocked) return
  if (spec.value.value_type === 'boolean' && !input.value) { error.value = '请选择核对后的值。'; return }
  if (!review.value) { review.value = true; return }
  const sku = props.detail.sku_id, attr = spec.value.id
  const value = spec.value.value_type === 'boolean' ? input.value === 'true' : input.value.trim()
  try {
    const receipt = await runCatalogCommand('catalog.spec.review', {expected_version: props.detail.catalog_version, value, unit: spec.value.canonical_unit,
      source_title: source.value.trim(), source_url: url.value.trim(), page: page.value, excerpt: excerpt.value.trim(), reviewed: true}, payload => managementApi.reviewCatalogSpec(sku, attr, payload))
    emit('saved', receipt)
  } catch (failure) { error.value = failure instanceof Error ? failure.message : '请核对原请求回执。'; review.value = false }
}
</script>
<template><details class="section-card"><summary>维护有来源的技术规格</summary><form @submit.prevent="submit" @input="review = false"><fieldset class="plan-fields" :disabled="blocked">
  <label>规格<AppSelect v-model="id" aria-label="选择要核对的规格" required :options="[{ value: '', label: '请选择', disabled: true }, ...detail.specifications.map(item => ({ value: item.id, label: `${item.label} · ${specLabel(item)}` }))]" /></label>
  <template v-if="spec"><label>核对后的值 {{ spec.canonical_unit }}<AppSelect v-if="spec.value_type === 'boolean'" v-model="input" aria-label="核对后的布尔值" required :options="[{ value: '', label: '请选择', disabled: true }, { value: 'true', label: '是' }, { value: 'false', label: '否' }]" /><input v-else v-model="input" required maxlength="255" :pattern="spec.value_type === 'number' ? '-?[0-9]{1,16}(\\.[0-9]{1,8})?' : undefined" /></label>
    <label>厂商资料标题<input v-model="source" required maxlength="255" /></label><label>厂商 HTTPS 出处<input v-model="url" type="url" required /></label>
    <label>PDF 物理页码<input v-model.number="page" type="number" required min="1" max="100000" /></label><label>支持该值的原文<textarea v-model="excerpt" required maxlength="2048" /></label>
    <p v-if="review" role="status">请核对 {{ detail.model_code }} 的「{{ spec.label }}」：{{ specLabel(spec) }} → {{ spec.value_type === 'boolean' ? (input === 'true' ? '是' : '否') : input }} {{ spec.canonical_unit }}，依据《{{ source }}》第 {{ page }} 页。</p>
    <button class="btn-primary" type="submit">{{ review ? '已人工核对，确认登记' : '预览变更' }}</button>
  </template></fieldset></form><p v-if="error" role="alert">{{ error }}</p></details></template>
