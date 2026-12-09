<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useCatalogRead } from '../useCatalogRead'
import { exportSelection, readSelectionDetails } from '../selection-export'
import { acceptCurrentDetail, detailFingerprint, editSelection, loadSelection, removeSelection, selection } from '../selection-store'
import { specLabel, type CatalogDetail } from '../types'
const exporting = ref(false)
const error = ref('')
const fingerprints = ref<Record<string, string>>({})
const accepting = ref(false)
let exportController: AbortController | undefined
onMounted(() => loadSelection())
const key = computed(() => selection.items.length && selection.persistence !== 'conflict' ? selection.items.map(item => item.skuId).join(',') : null)
const read = useCatalogRead(async signal => {
  const details = await readSelectionDetails(selection.items.map(item => item.skuId), signal)
  const values = await Promise.all(details.map(async detail => [detail.sku_id, await detailFingerprint(detail)] as const))
  signal.throwIfAborted(); fingerprints.value = Object.fromEntries(values)
  return details
}, () => key.value)
const details = computed(() => new Map((read.data.value ?? []).map(item => [item.sku_id, item])))
function changed(id: string) { const item = selection.items.find(value => value.skuId === id); return !!item && !!details.value.get(id) && (item.fingerprint !== fingerprints.value[id] || item.version !== details.value.get(id)?.catalog_version) }
async function accept(detail: CatalogDetail) {
  if (accepting.value || exporting.value) return
  accepting.value = true
  try { await acceptCurrentDetail(detail) } catch (failure) { error.value = failure instanceof Error ? failure.message : '未更新清单。' }
  finally { accepting.value = false }
}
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
  <p class="catalog-reading-note">导出前重新读取目录；版本或资料变化、读取失败会阻断导出。文件包含来源、未知状态、演示映射及UTC时间，不含价格或库存。</p>
  <section v-if="selection.persistence === 'conflict' || selection.persistence === 'unavailable'" class="catalog-read-state" role="status"><p>{{ selection.notice }}</p><button type="button" class="button secondary" @click="loadSelection(true)">重新载入本机记录</button></section>
  <p v-if="error" class="copilot-error" role="alert">{{ error }}</p>
  <section v-if="!selection.items.length" class="catalog-read-state"><h2>清单暂无型号</h2><p>从目录详情或对比区添加型号，再调整数量与备注。</p><a href="#/catalog">前往商品目录</a></section>
  <p v-else-if="read.loading.value" role="status">正在读取当前目录资料，原清单数量和备注保持不变。</p>
  <section v-if="read.error.value" class="catalog-read-state" role="alert"><p>{{ read.error.value.message }}；未使用历史规格替代。</p><button type="button" class="button secondary" @click="read.refresh">重新读取目录</button></section>
  <section v-if="selection.items.length" class="section-card"><article v-for="item in selection.items" :key="item.skuId" class="bom-row"><div><h2>{{ item.name }}</h2><a :href="`#/catalog/sku/${item.skuId}`">{{ item.model }}</a><p>加入时目录版本 {{ item.version }}<template v-if="details.get(item.skuId)"> · 当前 {{ details.get(item.skuId)!.catalog_version }}</template></p><template v-if="details.get(item.skuId)"><span class="catalog-demo-label">{{ details.get(item.skuId)!.legacy_links.some(link => link.demo_mapping) ? '历史SKU为演示映射' : '厂商资料整理 · 无历史交易映射' }}</span><details class="excerpt-details"><summary>当前规格与依据</summary><p v-for="spec in details.get(item.skuId)!.specifications" :key="spec.id">{{ spec.label }}：{{ specLabel(spec) }}<small> {{ spec.source_title ?? '暂无确定来源' }}</small></p><p>{{ details.get(item.skuId)!.source_note }}</p></details><p v-if="changed(item.skuId)" class="comparison-status incomplete">目录资料已变化，确认后方可导出。</p><button v-if="changed(item.skuId)" type="button" class="reset-link tactile" :disabled="selection.persistence === 'conflict'" @click="accept(details.get(item.skuId)!)">已核对，使用当前目录版本</button></template><small v-else>当前目录待核对，不以清单名称证明型号仍可读取。</small></div><fieldset class="qty-stepper" :disabled="selection.persistence === 'conflict' || exporting"><legend class="sr-only">{{ item.model }}数量</legend><button type="button" :disabled="item.quantity <= 1" aria-label="减少数量" @click="stepQuantity(item.skuId, -1)">−</button><input type="number" :value="item.quantity" min="1" max="999" step="1" aria-label="数量，1至999" @change="quantity(item.skuId, $event)" /><button type="button" :disabled="item.quantity >= 999" aria-label="增加数量" @click="stepQuantity(item.skuId, 1)">+</button></fieldset><label><span class="sr-only">{{ item.model }}备注</span><textarea class="bom-note-input" :value="item.note" maxlength="500" rows="2" placeholder="选型备注" :disabled="selection.persistence === 'conflict' || exporting" @change="note(item.skuId, $event)"></textarea></label><button type="button" class="reset-link tactile" :disabled="selection.persistence === 'conflict' || exporting" @click="removeSelection(item.skuId)">移除</button></article></section>
</template>
