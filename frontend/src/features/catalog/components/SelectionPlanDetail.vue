<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { candidate, pendingRequirements, readPlan, savePlan, type Plan } from '../selection-plans'
import { changedFacts } from '../decision-facts'
import { readSelectionDetails } from '../selection-export'
import { useCatalogRead } from '../useCatalogRead'
import { preparePurchasedSupport } from '../../../platform'
import AppSelect from '../../../components/AppSelect.vue'

const props = defineProps<{ id: string }>()
const plan = shallowRef<Plan | null>(null), error = ref('')
try { plan.value = readPlan(props.id) } catch (failure) { error.value = failure instanceof Error ? failure.message : '读取本机方案失败。' }
const reason = ref(plan.value?.reason ?? ''), chosen = ref(plan.value?.chosen ?? ''), busy = ref(false)
const checked = ref<string[]>([]), controller = new AbortController()
onBeforeUnmount(() => controller.abort())
async function inspect(signal: AbortSignal) {
  const original = plan.value!
  const details = await readSelectionDetails(original.candidates.map(item => item.skuId), signal)
  return Promise.all(details.map(async (detail, index) => {
    const old = original.candidates[index]!
    const current = await candidate(detail, old)
    return { current, detail, changes: changedFacts(old.facts, current.facts).map(diff => ({ ...diff,
      token: JSON.stringify([old.skuId, diff.key, diff.after?.digest ?? null]) })) }
  }))
}
const read = useCatalogRead(inspect, () => plan.value?.id ?? null)
watch(read.data, () => { checked.value = [] }, { flush: 'sync' })
const pending = computed(() => read.data.value?.some(row => row.changes.some(change => !checked.value.includes(change.token))))
const chosenRow = computed(() => read.data.value?.find(row => row.current.skuId === chosen.value))
const chosenChangesConfirmed = computed(() => !!chosenRow.value && chosenRow.value.changes.every(change => checked.value.includes(change.token)))
function openPurchasedSupport() {
  if (!chosenChangesConfirmed.value || !chosenRow.value) return
  preparePurchasedSupport(chosenRow.value.current.skuId, chosenRow.value.current.model)
}
async function revise() {
  const original = plan.value
  if (!original || busy.value || !read.data.value || pending.value) return
  busy.value = true; error.value = ''
  try {
    const latest = await inspect(controller.signal)
    controller.signal.throwIfAborted()
    const latestChanges = new Set(latest.flatMap(row => row.changes.map(change => change.token)))
    if (latestChanges.size !== checked.value.length || checked.value.some(token => !latestChanges.has(token))) {
      await read.refresh(); throw new Error('核对期间资料再次变化，请确认最新差异。')
    }
    const id = savePlan({ ...original, parent: original.id, chosen: chosen.value, reason: reason.value.trim(), candidates: latest.map(row => row.current), pending: pendingRequirements(original.requirements, latest.map(row => row.detail)) })
    window.location.hash = `/catalog/selection?plan=${id}`
  } catch (failure) { if (!controller.signal.aborted) error.value = failure instanceof Error ? failure.message : '无法保存新版。' }
  finally { busy.value = false }
}
</script>
<template><a href="#/catalog/selection">← 返回清单和已保存方案</a><p v-if="error" role="alert">{{ error }}</p>
  <template v-if="plan"><header class="view-header"><div><h1>{{ plan.purpose }}</h1><p>保存在本机 · {{ new Date(plan.date).toLocaleString() }}</p></div><a v-if="plan.parent" :href="`#/catalog/selection?plan=${plan.parent}`">查看上一版</a></header>
    <section class="section-card"><h2>保存时的选择与依据</h2><p class="catalog-reading-note">以下为保存时的快照，不代表当前目录资料。重新核对不会覆盖旧方案，确认后另存新版。</p><p>{{ plan.candidates.find(item => item.skuId === plan?.chosen)?.model }} · {{ plan.reason }}</p>
      <a :href="`#/catalog/sku/${encodeURIComponent(plan.chosen)}`">查看选定型号的资料与支持</a>
      <div v-if="plan.pending.length" class="pending-business" role="status"><span>部分选型条件仍待核对</span><small>可以查看当前型号资料；订单服务查询会重新核验本人授权与订单对应关系。</small><a :href="`#/catalog/sku/${encodeURIComponent(plan.chosen)}`">查看选定型号资料</a></div>
      <ul><li v-for="(row,index) in plan.requirements" :key="index">{{ {required:'必需',preferred:'偏好',review:'待核对'}[row.priority] }} · {{ row.text }}</li></ul>
      <template v-if="plan.pending.length"><h3>保存时待核对</h3><ul><li v-for="(text,index) in plan.pending" :key="index">{{ text }}</li></ul></template>
      <details v-for="item in plan.candidates" :key="item.skuId"><summary>{{ item.model }} · {{ item.quantity }} 件 · 目录版本 {{ item.version }}</summary><p v-if="item.note">{{ item.note }}</p><ul><li v-for="fact in item.facts" :key="fact.key">{{ fact.label }} · {{ fact.summary }}</li></ul></details>
    </section>
    <section class="section-card"><h2>按当前资料续办</h2><p v-if="read.loading.value" role="status">正在核对当前目录…</p><p v-if="read.error.value" role="alert">{{ read.error.value.message }}。上方保留保存时的记录。</p>
      <button class="btn-secondary tactile" type="button" :disabled="busy || read.loading.value" @click="read.refresh">重新核对资料</button>
      <fieldset v-if="read.data.value" class="plan-fields" :disabled="busy"><div v-for="row in read.data.value" :key="row.current.skuId"><strong>{{ row.current.model }}</strong><span v-if="!row.changes.length"> · 选型依据一致</span>
        <label v-for="diff in row.changes" :key="diff.key"><input v-model="checked" type="checkbox" :value="diff.token" /> 已核对 {{ diff.after?.label ?? diff.before?.label }}：{{ diff.before?.summary ?? '未登记' }} → {{ diff.after?.summary ?? '已移除' }}<span v-if="diff.before && diff.after && diff.before.summary === diff.after.summary">（依据或定义有更新）</span></label>
        <a v-if="row.changes.length" :href="`#/catalog/sku/${row.current.skuId}`">查看当前规格及出处</a></div>
        <label>本次选择<AppSelect v-model="chosen" aria-label="续办方案的选定型号" :options="read.data.value.map(row => ({ value: row.current.skuId, label: row.current.model }))" /></label>
        <label>选择理由<textarea v-model="reason" maxlength="2000" /></label><button class="btn-primary tactile" :disabled="pending || !reason.trim()" @click="revise">保存为新版方案</button>
      </fieldset></section>
    <section class="section-card"><h2>继续处理已购设备</h2><p>会新建独立服务会话并预填只读查询问题；你确认后再手动发送。系统会按本人可访问的客户和订单核验，不会根据演示 SKU 映射认定实物型号。</p>
      <button class="btn-secondary tactile" type="button" :disabled="!chosenChangesConfirmed || busy || read.loading.value" @click="openPurchasedSupport">查询已购设备服务</button>
      <p v-if="chosenRow?.changes.length && !chosenChangesConfirmed" class="catalog-reading-note">选定型号的依据发生变化，请先在上方逐项核对当前资料。</p>
      <p v-else-if="!read.data.value" class="catalog-reading-note">读取当前型号资料后可继续。历史方案仍保留，不会用旧资料替代当前信息。</p>
    </section>
  </template>
</template>
