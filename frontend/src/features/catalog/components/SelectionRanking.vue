<script setup lang="ts">
import { computed } from 'vue'
import { rankSelection, type PlanRequirement } from '../selection-plans'
import { specLabel, type CatalogDetail } from '../types'

const props = defineProps<{ requirements: PlanRequirement[]; details: CatalogDetail[] }>()
const rows = computed(() => rankSelection(props.requirements, props.details))
</script>

<template>
  <section v-if="rows.length" aria-label="清单匹配结果">
    <h3>按当前资料核对清单</h3>
    <p>仅比较同类商品。必需条件全部满足后，按已满足的偏好数排序。未知项不加分。</p>
    <p v-if="!rows.some(row => row.eligible)">没有商品能确认满足全部必需条件，请展开查看原因。</p>
    <details v-for="row in rows" :key="row.detail.sku_id">
      <summary>{{ row.detail.brand }} {{ row.detail.model_code }} · {{ row.eligible ? '满足偏好 ' + row.matches + ' 项' : '未入选，必需条件未全部确认' }}</summary>
      <ul><li v-for="(check, index) in row.checks" :key="index">
        {{ check.item.priority === 'required' ? '必需' : '偏好' }} · {{ check.item.text }} · {{ check.verdict }}
        <p v-if="check.spec && check.verdict !== '待核对'">{{ specLabel(check.spec) }} · {{ check.spec.source_title }}
          <span v-if="check.spec.page_start">第 {{ check.spec.page_start }} 页</span> · {{ check.spec.source_excerpt }}</p>
      </li></ul>
    </details>
  </section>
</template>
