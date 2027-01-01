<script setup lang="ts">
import { computed } from 'vue'
import { confirmedRequirements, prioritized } from '../requirement-selection'
import { requirementVerdict } from '../comparison'
import { specLabel, type CatalogDetail } from '../types'

const props = defineProps<{ models: CatalogDetail[] }>()
const requirements = computed(() => {
  const saved = confirmedRequirements.value
  if (!saved || props.models.length < 2 || !props.models.every(model => model.category_id === saved.categoryId)) return []
  return prioritized(saved.items).map(item => {
    const condition = item.priority !== 'review' ? item.condition : null
    const values = condition ? props.models.map(model => {
      const spec = model.specifications.find(attribute => attribute.id === condition.attribute_id)
      return { model, spec, verdict: requirementVerdict(condition, spec) }
    }) : []
    const label = values.find(value => value.spec)?.spec?.label
    const target = condition && label ? `${label} ${{eq:'=', gte:'≥', lte:'≤'}[condition.operator]} ${typeof condition.value === 'boolean' ? (condition.value ? '是' : '否') : condition.value}${condition.unit ?? ''}` : ''
    return { item, values, target }
  })
})
</script>
<template>
  <section v-if="requirements.length" class="section-card" aria-label="按选型需求对比"><h2>按本次需求看</h2>
    <article v-for="(row, index) in requirements" :key="index" class="requirement-comparison">
      <h3>{{ {required:'必需', excluded:'排除', preferred:'偏好', review:'待核对'}[row.item.priority] }} · {{ row.item.quote }}</h3>
      <p v-if="row.target">{{ row.target }}</p>
      <div v-if="row.values.length" class="requirement-models"><div v-for="cell in row.values" :key="cell.model.sku_id">
        <strong>{{ cell.model.model_code }}</strong><p><span :class="['badge', cell.verdict === '待核对' ? 'warning' : (cell.verdict === '满足') !== (row.item.priority === 'excluded') ? 'success' : 'danger']">{{ row.item.priority === 'excluded' && cell.verdict !== '待核对' ? (cell.verdict === '满足' ? '命中排除条件' : '未命中排除条件') : cell.verdict }}</span> · {{ cell.spec ? specLabel(cell.spec) : '暂无登记值' }}</p>
        <details v-if="cell.spec?.source_title && cell.spec.evidence_status === 'verified' && cell.spec.evidence_origin === 'published_document'" class="excerpt-details"><summary>资料依据</summary><p>{{ cell.spec.source_title }}<template v-if="cell.spec.page_start"> · PDF 第 {{ cell.spec.page_start }} 页</template></p><blockquote>{{ cell.spec.source_excerpt || '暂无可展示摘录。' }}</blockquote><a v-if="cell.spec.source_url" :href="cell.spec.source_url" target="_blank" rel="noopener noreferrer">查看厂商出处 ↗</a></details>
      </div></div><p v-else>此项保留为待核对要求。</p>
    </article>
  </section>
</template>
