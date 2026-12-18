<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { catalogClient } from '../../../services/catalog'
import { scaledDecimal } from '../comparison'
import { catalogHref } from '../catalog-query'
import { confirmedRequirements, requirementsForQuery, sameFilter as same } from '../requirement-selection'
import type { CatalogCategory, CatalogQuery, RequirementItem, SpecFilter } from '../types'

const props = defineProps<{ categories: CatalogCategory[]; query: CatalogQuery }>()
const chosen = ref('')
const description = ref('')
const rows = ref<RequirementItem[]>([])
const busy = ref(false)
const error = ref('')
const category = computed(() => props.categories.find(item => item.id === (props.query.category_id || chosen.value)))
const saved = computed(() => requirementsForQuery(props.query))
let request: AbortController | undefined
function reset() {
  request?.abort(); request = undefined; busy.value = false; rows.value = []; error.value = ''
}
watch([description, category, () => props.query], reset, { flush: 'sync' })
onBeforeUnmount(reset)
async function extract() {
  if (busy.value || !category.value || !description.value.trim()) return
  reset()
  const controller = new AbortController()
  request = controller; busy.value = true
  try {
    const result = await catalogClient.draftRequirements(category.value, description.value.trim(), controller.signal)
    if (!controller.signal.aborted) rows.value = result
  } catch (failure) {
    if (!controller.signal.aborted) error.value = failure instanceof Error ? failure.message : '需求整理失败，可继续手动筛选。'
  } finally { if (request === controller) { busy.value = false; request = undefined } }
}
function label(filter: SpecFilter) { return category.value?.attributes.find(item => item.id === filter.attribute_id)?.label ?? filter.attribute_id }
function valueText(filter: SpecFilter) {
  return `${label(filter)} ${({eq: '=', gte: '≥', lte: '≤'})[filter.operator]} ${typeof filter.value === 'boolean' ? (filter.value ? '是' : '否') : filter.value}${filter.unit ?? ''}`
}
function editSaved() {
  if (!saved.value) return
  reset()
  description.value = saved.value.description
  rows.value = structuredClone(saved.value.items)
}
function confirm() {
  if (!category.value || !rows.value.length) return
  error.value = ''
  const previous = saved.value?.added ?? []
  const filters = props.query.filters.filter(item => !previous.some(old => same(item, old)))
  const added: SpecFilter[] = []
  try {
    for (const row of rows.value) {
      const condition = row.condition
      if (!condition || row.priority === 'review') continue
      const attr = category.value.attributes.find(item => item.id === condition.attribute_id && item.filterable)
      if (!attr || condition.unit !== attr.canonical_unit || (attr.value_type === 'number' && !/^-?\d{1,16}(?:\.\d{1,8})?$/.test(String(condition.value))) || (attr.value_type === 'text' && !String(condition.value).trim())) throw new Error('请核对规格值和单位。')
      if (row.priority !== 'required') continue
      const existing = filters.find(item => item.attribute_id === condition.attribute_id && item.operator === condition.operator)
      if (existing && !same(existing, condition)) throw new Error(`「${attr.label}」与已有条件冲突，请修改或移除其中一项。`)
      if (!existing) { filters.push(condition); added.push(condition) }
    }
    for (const attribute of category.value.attributes.filter(item => item.value_type === 'number')) {
      const bounds = filters.filter(item => item.attribute_id === attribute.id)
      let minimum: bigint | null = null
      let maximum: bigint | null = null
      for (const bound of bounds) {
        const value = scaledDecimal(bound.value)
        if (value === null) throw new Error(`请核对「${attribute.label}」的数值。`)
        if (bound.operator !== 'lte' && (minimum === null || value > minimum)) minimum = value
        if (bound.operator !== 'gte' && (maximum === null || value < maximum)) maximum = value
      }
      if (minimum !== null && maximum !== null && minimum > maximum) throw new Error(`「${attribute.label}」的必需条件范围互相冲突，请调整后确认。`)
    }
    const target = catalogHref({ ...props.query, category_id: category.value.id, filters, offset: 0 })
    confirmedRequirements.value = JSON.parse(JSON.stringify({ categoryId: category.value.id, description: description.value, items: rows.value, added }))
    rows.value = []; window.location.hash = target.slice(1)
  } catch (failure) { error.value = failure instanceof Error ? failure.message : '请核对筛选条件。' }
}
</script>
<template>
  <details class="section-card requirement-draft"><summary>描述选型需求</summary>
    <p class="catalog-reading-note">描述用途 → 整理条件 → 人工核对 → 确认应用。整理结果不会自动生效；只有已确认的必需条件加入筛选，偏好与待核对项仅作记录。</p>
    <label v-if="!query.category_id" class="facet-field">设备类目<select v-model="chosen" class="facet-select"><option value="">请选择</option><option v-for="item in categories" :key="item.id" :value="item.id">{{ item.name }}</option></select></label>
    <label class="facet-field">{{ category?.name ?? '设备' }}需求<textarea v-model="description" class="admin-textarea" maxlength="1000" rows="2" placeholder="例如：必须双频，最好有 MU-MIMO" /></label>
    <button type="button" class="btn-secondary tactile" :disabled="busy || !category || !description.trim()" @click="extract">{{ busy ? '正在整理…' : '整理条件' }}</button>
    <template v-if="rows.length"><p>确认后将必需条件加入当前筛选。已有手动筛选继续生效，偏好和待核对项仅作记录。</p>
      <div v-for="(row, index) in rows" :key="index" class="requirement-row"><strong>{{ row.quote }}</strong>
        <label>用途 <select v-model="row.priority" :disabled="!row.condition"><option value="required">必需</option><option value="preferred">偏好</option><option value="review">待核对</option></select></label>
        <template v-if="row.condition && row.priority !== 'review'"><label>{{ label(row.condition) }}
          <select v-if="typeof row.condition.value === 'boolean'" v-model="row.condition.value"><option :value="true">是</option><option :value="false">否</option></select>
          <template v-else><select v-if="category?.attributes.find(a => a.id === row.condition?.attribute_id)?.value_type === 'number'" v-model="row.condition.operator" aria-label="比较方式"><option value="eq">等于</option><option value="gte">至少</option><option value="lte">至多</option></select><input v-model="row.condition.value" maxlength="255" /> {{ row.condition.unit }}</template>
        </label></template><button class="catalog-text-button" type="button" @click="rows.splice(index, 1)">移除</button>
      </div><button type="button" class="btn-primary tactile" @click="confirm">确认并应用</button>
    </template>
    <div v-if="saved && !rows.length"><strong>本次已确认的需求</strong><ul><li v-for="(item, index) in saved.items" :key="index">{{ {required:'必需', preferred:'偏好', review:'待核对'}[item.priority] }} · {{ item.condition && item.priority !== 'review' ? valueText(item.condition) : item.quote }}</li></ul><button type="button" class="catalog-text-button" @click="editSaved">编辑已确认需求</button></div>
    <p v-if="error" role="alert" class="catalog-read-error">{{ error }}</p>
  </details>
</template>
