<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { catalogClient } from '../../../services/catalog'
import AppSelect from '../../../components/AppSelect.vue'
import { scaledDecimal } from '../comparison'
import { catalogHref } from '../catalog-query'
import { confirmedRequirements, requirementsForQuery, sameFilter as same } from '../requirement-selection'
import type { CatalogCategory, CatalogMetadata, CatalogQuery, RequirementDraftResponse, RequirementItem, SpecFilter } from '../types'

const props = defineProps<{ categories: CatalogCategory[]; query: CatalogQuery; metadata?: CatalogMetadata | null }>()
const description = ref('')
const rows = ref<RequirementItem[]>([])
const response = ref<RequirementDraftResponse | null>(null)
const chosenCategoryId = ref<string | null>(props.query.category_id)
const selectedBrands = ref<string[]>([])
const applyBrands = ref(false)
const busy = ref(false)
const stage = ref('')
const error = ref('')
const category = computed(() => props.categories.find(item => item.id === chosenCategoryId.value))
const saved = computed(() => requirementsForQuery(props.query))
const categoryOptions = computed(() => props.categories.map(item => ({ value: item.id, label: item.name })))
const identifiedCategory = computed(() => response.value?.classification.category_id
  ? props.categories.find(item => item.id === response.value?.classification.category_id) : undefined)
let request: AbortController | undefined
let generation = 0

function reset(clearResponse = true) {
  generation += 1
  request?.abort()
  request = undefined
  busy.value = false
  stage.value = ''
  rows.value = []
  error.value = ''
  if (clearResponse) response.value = null
}
watch(() => props.query.category_id, value => { chosenCategoryId.value = value }, { flush: 'sync' })
onBeforeUnmount(() => reset())

async function extract(categoryId: string | null = props.query.category_id) {
  if (busy.value || !description.value.trim()) return
  reset()
  const current = generation
  const controller = new AbortController()
  request = controller
  busy.value = true
  stage.value = categoryId ? '正在匹配所选类目的可筛选规格…' : '正在识别商品领域与类目…'
  try {
    const result = await catalogClient.draftRequirements({
      category: categoryId ? props.categories.find(item => item.id === categoryId) : undefined,
      domainId: props.query.domain,
      description: description.value.trim(),
    }, props.categories, props.metadata?.brands ?? [], controller.signal)
    if (controller.signal.aborted || generation !== current) return
    response.value = result
    if (result.classification.category_id) {
      chosenCategoryId.value = result.classification.category_id
      rows.value = result.items
      selectedBrands.value = [...result.suggested_brands]
      applyBrands.value = result.suggested_brands.length > 0
      stage.value = '类目识别完成，核对规格与品牌后再应用。'
    } else {
      chosenCategoryId.value = null
      rows.value = result.items
      selectedBrands.value = []
      applyBrands.value = false
      stage.value = '识别不够明确，请选择候选类目后重新匹配规格。'
    }
  } catch (failure) {
    if (!controller.signal.aborted && generation === current) error.value = failure instanceof Error ? failure.message : '需求整理失败，可继续手动筛选。'
  } finally {
    if (request === controller) { request = undefined; busy.value = false }
  }
}
function selectCandidate(categoryId: string) {
  chosenCategoryId.value = categoryId
  void extract(categoryId)
}
function label(filter: SpecFilter) { return category.value?.attributes.find(item => item.id === filter.attribute_id)?.label ?? filter.attribute_id }
function valueText(filter: SpecFilter) {
  return `${label(filter)} ${({eq: '=', gte: '≥', lte: '≤'})[filter.operator]} ${typeof filter.value === 'boolean' ? (filter.value ? '是' : '否') : filter.value}${filter.unit ?? ''}`
}
function editSaved() {
  if (!saved.value) return
  reset()
  description.value = saved.value.description
  chosenCategoryId.value = saved.value.categoryId
  rows.value = structuredClone(saved.value.items)
  response.value = saved.value.response
  selectedBrands.value = [...saved.value.brands]
  applyBrands.value = saved.value.applyBrands
}
function confirm() {
  if (!category.value || !rows.value.length || !response.value || response.value.classification.confidence === 'low') return
  error.value = ''
  const sameCategory = saved.value?.categoryId === category.value.id
  const previous = sameCategory ? saved.value?.added ?? [] : []
  const filters = sameCategory ? props.query.filters.filter(item => !previous.some(old => same(item, old))) : []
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
    const brands = applyBrands.value ? selectedBrands.value.filter(value => props.metadata?.brands.includes(value)) : []
    const brand = brands.length === 1 ? brands[0]! : null
    const target = catalogHref({ ...props.query, domain: response.value.classification.domain_id, category_id: category.value.id,
      brand, brands: brands.length > 1 ? brands : [], q: response.value.suggested_q || props.query.q,
      filters, offset: 0 })
    confirmedRequirements.value = JSON.parse(JSON.stringify({ categoryId: category.value.id, domainId: response.value.classification.domain_id!,
      description: description.value, items: rows.value, added, response: response.value, brands, applyBrands: applyBrands.value }))
    rows.value = []
    window.location.hash = target.slice(1)
  } catch (failure) { error.value = failure instanceof Error ? failure.message : '请核对筛选条件。' }
}
</script>

<template>
  <details class="section-card requirement-draft"><summary>AI 描述需求选型</summary>
    <p class="catalog-reading-note">直接描述商品用途与要求。AI 结果仅为草稿；确认前不会改变目录筛选。公开解析按来源地址限额。</p>
    <label class="facet-field">选型需求<textarea v-model="description" class="admin-textarea" maxlength="1000" rows="3" placeholder="例如：想找适合小户型的双频路由器，最好支持千兆网口" /></label>
    <div class="requirement-actions"><button type="button" class="btn-secondary tactile" :disabled="busy || !description.trim()" @click="extract()">{{ busy ? stage : 'AI 识别类目并整理条件' }}</button><button v-if="busy" type="button" class="catalog-text-button" @click="reset()">取消</button></div>
    <p v-if="stage && !busy" role="status" class="catalog-reading-note">{{ stage }}</p>
    <template v-if="response">
      <section class="requirement-classification" aria-label="类目识别结果">
        <strong v-if="identifiedCategory">{{ response.classification.domain_name }} · {{ identifiedCategory.name }}</strong>
        <strong v-else>需要确认商品类目</strong>
        <span :data-confidence="response.classification.confidence">{{ response.classification.confidence === 'high' ? '高置信度' : response.classification.confidence === 'medium' ? '建议核对' : '需手动确认' }}</span>
        <p>{{ response.classification.reason }}</p>
        <div v-if="response.classification.candidates.length" class="requirement-candidates"><button v-for="item in response.classification.candidates" :key="item.categoryId" type="button" class="filter-chip" :disabled="busy" @click="selectCandidate(item.categoryId)">{{ item.domainName }} · {{ item.categoryName }}</button></div>
        <label v-if="response.classification.confidence === 'low'" class="facet-field">手动指定类目<AppSelect :model-value="chosenCategoryId ?? ''" :options="categoryOptions" aria-label="手动指定类目" @update:model-value="selectCandidate" /></label>
      </section>
      <template v-if="identifiedCategory">
        <section v-if="response.suggested_brands.length" class="requirement-brand-review"><label><input v-model="applyBrands" type="checkbox" />确认同时限定品牌</label>
          <label v-for="brand in response.suggested_brands" :key="brand"><input v-model="selectedBrands" type="checkbox" :value="brand" :disabled="!applyBrands" />{{ brand }}</label>
        </section>
        <label v-if="response.suggested_q" class="facet-field">关键词参考<input v-model="response.suggested_q" maxlength="200" /></label>
        <div v-if="rows.length" class="requirement-results"><p>必需项确认后加入筛选；偏好项只作参考，待核对项不会成为规格筛选。</p>
          <div v-for="(row, index) in rows" :key="index" class="requirement-row"><strong>{{ row.quote }}</strong>
            <label>条件级别<AppSelect :model-value="row.priority" :options="[{value:'required',label:'必需'}, {value:'excluded',label:'排除（选型时检查）'}, {value:'preferred',label:'偏好'}, {value:'review',label:'待核对'}]" :disabled="!row.condition" aria-label="条件级别" @update:model-value="value => row.priority = value as RequirementItem['priority']" /></label>
            <template v-if="row.condition && row.priority !== 'review'"><label>{{ label(row.condition) }}
              <AppSelect v-if="typeof row.condition.value === 'boolean'" :model-value="String(row.condition.value)" :options="[{value:'true',label:'是'}, {value:'false',label:'否'}]" aria-label="布尔规格值" @update:model-value="value => row.condition!.value = value === 'true'" />
              <template v-else><AppSelect v-if="category?.attributes.find(a => a.id === row.condition?.attribute_id)?.value_type === 'number'" :model-value="row.condition.operator" :options="[{value:'eq',label:'等于'}, {value:'gte',label:'至少'}, {value:'lte',label:'至多'}]" aria-label="比较方式" @update:model-value="value => row.condition!.operator = value as SpecFilter['operator']" /><input v-model="row.condition.value" maxlength="255" /> {{ row.condition.unit }}</template>
            </label></template><button class="catalog-text-button" type="button" @click="rows.splice(index, 1)">移除</button>
          </div>
          <button type="button" class="btn-primary tactile" :disabled="!rows.length" @click="confirm">确认并应用到商品目录</button>
        </div>
      </template>
    </template>
    <div v-if="saved && !rows.length"><strong>本次已确认的需求</strong><ul><li v-for="(item, index) in saved.items" :key="index">{{ {required:'必需', excluded:'排除（选型时检查）', preferred:'偏好', review:'待核对'}[item.priority] }} · {{ item.condition && item.priority !== 'review' ? valueText(item.condition) : item.quote }}</li></ul><button type="button" class="catalog-text-button" @click="editSaved">编辑已确认需求</button></div>
    <p v-if="error" role="alert" class="catalog-read-error">{{ error }}</p>
  </details>
</template>
