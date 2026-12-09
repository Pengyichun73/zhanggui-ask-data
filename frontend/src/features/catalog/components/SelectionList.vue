<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { catalogCopilotEnabled } from '../copilot-store'
import SelectionPlans from './SelectionPlans.vue'
import { useCatalogRead } from '../useCatalogRead'
import { exportSelection, readSelectionDetails } from '../selection-export'
import { acceptCurrentDetail, editSelection, loadSelection, removeSelection, selection } from '../selection-store'
import { decisionFacts, factsFingerprint, type DecisionFact } from '../decision-facts'
import { specLabel, type CatalogDetail } from '../types'
const exporting = ref(false)
const error = ref('')
const fingerprints = ref<Record<string, string>>({})
const facts = ref<Record<string, DecisionFact[]>>({})
const acknowledgements = ref<string[]>([])
const accepting = ref(false)
let exportController: AbortController | undefined
onMounted(() => loadSelection())
const key = computed(() => selection.items.length && selection.persistence !== 'conflict' ? selection.items.map(item => item.skuId).join(',') : null)
const read = useCatalogRead(async signal => {
  const details = await readSelectionDetails(selection.items.map(item => item.skuId), signal)
  const values = await Promise.all(details.map(async detail => {
    const items = await decisionFacts(detail)
    return { id: detail.sku_id, items, fingerprint: await factsFingerprint(items) }
  }))
  signal.throwIfAborted()
  facts.value = Object.fromEntries(values.map(row => [row.id, row.items]))
  fingerprints.value = Object.fromEntries(values.map(row => [row.id, row.fingerprint]))
  acknowledgements.value = []
  return details
}, () => key.value)
const details = computed(() => new Map((read.data.value ?? []).map(item => [item.sku_id, item])))
const emit = defineEmits<{ consult: [ids: string[]] }>()
const checked = ref<string[]>([])
watch(key, () => { checked.value = checked.value.filter(id => selection.items.some(item => item.skuId === id)) })
const checkedCategory = computed(() => details.value.get(checked.value[0] ?? '')?.category_id)
const canConsult = computed(() => checked.value.length >= 2 && checked.value.length <= 4 && !!checkedCategory.value && checked.value.every(id => details.value.get(id)?.category_id === checkedCategory.value))
function changed(id: string) { const item = selection.items.find(value => value.skuId === id); return !!item && !!details.value.get(id) && item.fingerprint !== fingerprints.value[id] }
async function accept(detail: CatalogDetail) {
  if (accepting.value || exporting.value) return
  if (reviewItems.value.some(item => item.id === detail.sku_id && !acknowledgements.value.includes(item.token))) { error.value = '请先逐项核对变更的选型依据。'; return }
  accepting.value = true
  try { await acceptCurrentDetail(detail) } catch (failure) { error.value = failure instanceof Error ? failure.message : '未更新清单。' }
  finally { accepting.value = false }
}
const reviewItems = computed(() => selection.items.flatMap(item => {
  if (!item.factIndex || !changed(item.skuId)) return []
  const prior = item.factIndex
  const current = new Map(facts.value[item.skuId]?.map(fact => [fact.key, fact]))
  return [...new Set([...Object.keys(prior), ...current.keys()])].flatMap(key => {
    const fact = current.get(key)
    if (fact?.digest === prior[key]) return []
    return [{ id: item.skuId, token: JSON.stringify([item.skuId, key, fact?.digest]), label: `${item.model} · ${fact ? fact.label + ' · ' + fact.summary : '已移除：' + key}` }]
  })
}))
async function download() {
  if (exporting.value || accepting.value) return
  exporting.value = true; error.value = ''; exportController = new AbortController()
  try { await exportSelection(selection.items, exportController.signal) }
  catch (failure) { if (!exportController.signal.aborted) error.value = failure instanceof Error ? failure.message : '导出失败，未生成文件。' }
  finally { exporting.value = false }
}
function quantity(id: string, event: Event) {
  const item = selection.items.find(value => value.skuId === id)
  if (!item || !(event.target instanceof HTMLInputElement)) return
  const value = Number(event.target.value)
  if (!Number.isSafeInteger(value) || value < 1 || value > 999) {
    event.target.value = String(item.quantity)
    error.value = '数量需为1至999的整数；无效修改未保存，已恢复原数量。'
    return
  }
  editSelection(id, value, item.note)
}
function stepQuantity(id: string, step: number) {
  const item = selection.items.find(value => value.skuId === id)
  if (item && item.quantity + step >= 1 && item.quantity + step <= 999) editSelection(id, item.quantity + step, item.note)
}
function note(id: string, event: Event) { const item = selection.items.find(value => value.skuId === id); if (item && event.target instanceof HTMLTextAreaElement) editSelection(id, item.quantity, event.target.value) }
onBeforeUnmount(() => exportController?.abort())
</script>
<template>
  <div class="view-header"><div><h1>选型清单 · {{ selection.items.length }} / 50</h1><p class="view-subtitle">{{ selection.persistence === 'saved' ? '保存在当前浏览器' : '当前为内存或待核对记录' }}，不是订单，也未保存到服务器。</p></div><button type="button" class="btn-primary tactile" :disabled="exporting || !selection.items.length || selection.persistence === 'conflict'" @click="download">{{ exporting ? '正在重新核对目录…' : '核对并导出 CSV' }}</button></div>
  <p class="catalog-reading-note">导出前核对型号、规格与资料依据。仅更新图库可直接导出；旧清单首次使用需重新核对一次。</p>
  <section v-if="selection.persistence === 'conflict' || selection.persistence === 'unavailable'" class="catalog-read-state" role="status"><p>{{ selection.notice }}</p><button type="button" class="button secondary" @click="loadSelection(true)">重新载入本机记录</button></section>
  <p v-if="error" class="copilot-error" role="alert">{{ error }}</p>
  <SelectionPlans :details="read.data.value ?? []" />
  <fieldset v-if="reviewItems.length" class="plan-fields"><legend>逐项核对变更的选型依据</legend><label v-for="item in reviewItems" :key="item.token"><input type="checkbox" v-model="acknowledgements" :value="item.token" /> {{ item.label }}</label></fieldset>
  <details v-if="catalogCopilotEnabled && read.data.value && read.data.value.length >= 2" class="section-card"><summary>选择型号一起咨询</summary>
    <fieldset class="requirement-picks"><legend>选择 2 至 4 个同类型号（已选 {{ checked.length }}）</legend>
      <label v-for="model in read.data.value" :key="model.sku_id"><input v-model="checked" type="checkbox" :value="model.sku_id" :disabled="!checked.includes(model.sku_id) && (checked.length >= 4 || (!!checkedCategory && checkedCategory !== model.category_id))" /> {{ model.brand }} · {{ model.model_code }}</label>
    </fieldset><button class="btn-secondary tactile" type="button" :disabled="!canConsult" @click="canConsult && emit('consult', [...checked])">打开对比并咨询</button>
  </details>
  <section v-if="!selection.items.length" class="catalog-read-state"><h2>清单暂无型号</h2><p>从目录详情或对比区添加型号，再调整数量与备注。</p><a href="#/catalog">前往商品目录</a></section>
  <p v-else-if="read.loading.value" role="status">正在读取当前目录资料，原清单数量和备注保持不变。</p>
  <section v-if="read.error.value" class="catalog-read-state" role="alert"><p>{{ read.error.value.message }}；未使用历史规格替代。</p><button type="button" class="button secondary" @click="read.refresh">重新读取目录</button></section>
  <section v-if="selection.items.length" class="section-card"><article v-for="item in selection.items" :key="item.skuId" class="bom-row"><div><h2>{{ item.name }}</h2><a :href="`#/catalog/sku/${item.skuId}`">{{ item.model }}</a><p>加入时目录版本 {{ item.version }}<template v-if="details.get(item.skuId)"> · 当前 {{ details.get(item.skuId)!.catalog_version }}</template></p><template v-if="details.get(item.skuId)"><span class="catalog-demo-label">{{ details.get(item.skuId)!.legacy_links.some(link => link.demo_mapping) ? '历史SKU为演示映射' : '厂商资料整理 · 无历史交易映射' }}</span><details class="excerpt-details"><summary>当前规格与依据</summary><p v-for="spec in details.get(item.skuId)!.specifications" :key="spec.id">{{ spec.label }}：{{ specLabel(spec) }}<small> {{ spec.source_title ?? '暂无确定来源' }}</small></p><p>{{ details.get(item.skuId)!.source_note }}</p></details><p v-if="changed(item.skuId)" class="comparison-status incomplete">目录资料已变化，确认后方可导出。</p><button v-if="changed(item.skuId)" type="button" class="reset-link tactile" :disabled="selection.persistence === 'conflict'" @click="accept(details.get(item.skuId)!)">已核对，使用当前目录版本</button></template><small v-else>当前目录待核对，不以清单名称证明型号仍可读取。</small></div><fieldset class="qty-stepper" :disabled="selection.persistence === 'conflict' || exporting"><legend class="sr-only">{{ item.model }}数量</legend><button type="button" :disabled="item.quantity <= 1" aria-label="减少数量" @click="stepQuantity(item.skuId, -1)">−</button><input type="number" :value="item.quantity" min="1" max="999" step="1" aria-label="数量，1至999" @change="quantity(item.skuId, $event)" /><button type="button" :disabled="item.quantity >= 999" aria-label="增加数量" @click="stepQuantity(item.skuId, 1)">+</button></fieldset><label><span class="sr-only">{{ item.model }}备注</span><textarea class="bom-note-input" :value="item.note" maxlength="500" rows="2" placeholder="选型备注" :disabled="selection.persistence === 'conflict' || exporting" @change="note(item.skuId, $event)"></textarea></label><button type="button" class="reset-link tactile" :disabled="selection.persistence === 'conflict' || exporting" @click="removeSelection(item.skuId)">移除</button></article></section>
</template>
