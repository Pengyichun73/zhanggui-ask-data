<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref } from 'vue'
import { candidate, listPlans, pendingRequirements, planRequirements, savePlan, type Plan } from '../selection-plans'
import { selection } from '../selection-store'
import { factsFingerprint } from '../decision-facts'
import { confirmedRequirements } from '../requirement-selection'
import { readSelectionDetails } from '../selection-export'
import type { CatalogDetail } from '../types'
import AppSelect from '../../../components/AppSelect.vue'
import SelectionRanking from './SelectionRanking.vue'

const props = defineProps<{ details: CatalogDetail[] }>()
const plans = ref<Plan[]>([]), error = ref(''), purpose = ref(''), reason = ref(''), chosen = ref(''), busy = ref(false)
const controller = new AbortController()
const weights = ref<Record<string, number>>({})
function weighted(details: CatalogDetail[]) {
  return planRequirements(details).map(item => ({ ...item, weight: weights.value[item.text] ?? 1 }))
}
const requirements = computed(() => weighted(props.details))
function refresh() {
  try {
    const result = listPlans(); plans.value = result.plans
    if (result.unreadable) error.value = `有 ${result.unreadable} 份本机方案无法读取。`
  } catch { error.value = '当前浏览器无法读取方案存储。' }
}
onMounted(() => { refresh(); window.addEventListener('storage', refresh) })
onBeforeUnmount(() => { controller.abort(); window.removeEventListener('storage', refresh) })
async function create() {
  if (busy.value || selection.persistence === 'conflict') return
  const revision = selection.revision, entries = selection.items.map(item => ({ ...item }))
  busy.value = true; error.value = ''
  try {
    const details = await readSelectionDetails(entries.map(item => item.skuId), controller.signal)
    const candidates = await Promise.all(details.map(async (detail, index) => {
      const item = entries[index]!
      const snapshot = await candidate(detail, item)
      if (item.fingerprint !== await factsFingerprint(snapshot.facts)) throw new Error(`请先在清单核对 ${item.model} 的资料。`)
      return snapshot
    }))
    controller.signal.throwIfAborted()
    if (revision !== selection.revision) throw new Error('保存期间清单发生变化，请重新核对。')
    const requirements = weighted(details)
    const id = savePlan({ parent: null, purpose: purpose.value.trim(), reason: reason.value.trim(), chosen: chosen.value, candidates, requirements, pending: pendingRequirements(requirements, details) }, details)
    window.location.hash = `/catalog/selection?plan=${id}`
  } catch (failure) { if (!controller.signal.aborted) error.value = failure instanceof Error ? failure.message : '保存失败。' }
  finally { busy.value = false }
}
</script>
<template><section class="section-card"><h2>本机选型方案</h2>
  <label class="plan-weight" v-for="item in requirements.filter(row => row.priority === 'preferred' && row.condition)" :key="item.text">
    <span>{{ item.text }} <span class="plan-weight-badge">权重 {{ item.weight }}</span></span>
    <input type="range" min="1" max="5" step="1" :value="item.weight" @input="weights[item.text] = Number(($event.target as HTMLInputElement).value)">
  </label>
  <SelectionRanking :requirements="requirements" :details="details" />
  <p class="catalog-reading-note">方案只保存在当前浏览器，不是订单，也不会同步到其他设备。保存时保留当时的资料依据，后续可按当前资料核对并另存新版。</p>
  <p v-if="!plans.length" class="catalog-reading-note">尚无本机方案；可将已核对的清单保存为选型记录。</p>
  <ul v-if="plans.length"><li v-for="plan in plans" :key="plan.id"><a :href="`#/catalog/selection?plan=${plan.id}`">{{ plan.purpose }}</a> · {{ new Date(plan.date).toLocaleString() }}</li></ul>
  <details v-if="details.length"><summary>将当前清单保存为方案</summary><form :aria-busy="busy" @submit.prevent="create"><span role="status" class="sr-only">{{ busy ? '正在核对方案资料' : '' }}</span><fieldset class="plan-fields" :disabled="busy">
    <label>设备用途<textarea v-model="purpose" maxlength="1000" required /></label><button v-if="requirements.length" type="button" class="catalog-text-button" @click="purpose = confirmedRequirements?.description ?? ''">使用已确认的用途</button>
    <label>选定型号<AppSelect v-model="chosen" aria-label="选型方案中的型号" required :options="[{ value: '', label: '请选择', disabled: true }, ...details.map(item => ({ value: item.sku_id, label: `${item.brand} ${item.model_code}` }))]" /></label>
    <label>选择理由<textarea v-model="reason" maxlength="2000" required /></label>
    <ul v-if="requirements.length"><li v-for="(row,index) in requirements" :key="index">{{ {required:'必需',excluded:'排除',preferred:'偏好',review:'待核对'}[row.priority] }} · {{ row.text }}</li></ul>
    <button
      type="submit"
      :class="['btn-primary', 'tactile', 'btn-loading-wrap', { 'is-loading': busy }]"
      :disabled="!chosen || !purpose.trim() || !reason.trim()"
      :aria-busy="busy || undefined"
    >
      <span class="btn-loading-label">保存方案</span>
      <span v-if="busy" class="btn-loading-overlay" aria-hidden="true">
        <span class="btn-spinner"></span>
        <span>核对中…</span>
      </span>
    </button>
  </fieldset></form></details><p v-if="error" class="form-error-hint" role="alert">{{ error }}</p>
</section></template>
