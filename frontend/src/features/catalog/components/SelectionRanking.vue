<script setup lang="ts">
import { computed } from 'vue'
import { rankSelection, type PlanRequirement } from '../selection-plans'
import { specLabel, type CatalogDetail } from '../types'

const props = defineProps<{ requirements: PlanRequirement[]; details: CatalogDetail[] }>()
const rows = computed(() => rankSelection(props.requirements, props.details))
</script>

<template>
  <section v-if="requirements.some(item => item.priority !== 'review' && item.condition)" aria-label="清单匹配结果">
    <h3>按当前资料核对清单</h3>
    <p>本次核对清单中 {{ rows.length }} 款同类商品。必需条件全部满足后，按已满足偏好的权重占比排序。未知项不加分。</p>
    <p v-if="!rows.length">当前清单中没有可按已确认需求核对的同类商品。</p>
    <p v-else-if="!rows.some(row => row.eligible)">没有商品能确认满足全部必需条件，请展开查看原因。</p>
    <details v-for="row in rows" :key="row.detail.sku_id">
      <summary>{{ row.detail.brand }} {{ row.detail.model_code }} · {{ row.eligible ? '满足偏好 ' + row.matches + ' 项' : '未入选，必需条件未全部确认' }} · 证据覆盖 {{ Math.round(row.coverage * 100) }}%<span v-if="row.eligible"> · 偏好得分 {{ Math.round(row.score * 100) }}%</span></summary>
      <ul><li v-for="(check, index) in row.checks" :key="index">
        {{ check.item.priority === 'required' ? '必需' : check.item.priority === 'excluded' ? '排除' : '偏好' }} · {{ check.item.text }} · {{ check.item.priority === 'excluded' && check.verdict !== '待核对' ? (check.verdict === '满足' ? '命中排除条件' : '未命中排除条件') : check.verdict }}
        <p v-if="check.spec && check.verdict !== '待核对'">{{ specLabel(check.spec) }} · {{ check.spec.source_title }}
          <span v-if="check.spec.page_start">第 {{ check.spec.page_start }} 页</span> · {{ check.spec.source_excerpt }}</p>
      </li></ul>
    </details>
  </section>
</template>
