import { shallowRef } from 'vue'
import type { CatalogQuery, RequirementItem, SpecFilter } from './types'

export const confirmedRequirements = shallowRef<{
  categoryId: string; description: string; items: RequirementItem[]; added: SpecFilter[]
} | null>(null)

export function sameFilter(left: SpecFilter, right: SpecFilter) {
  return left.attribute_id === right.attribute_id && left.operator === right.operator && left.value === right.value && left.unit === right.unit
}

export function requirementsForQuery(query: CatalogQuery) {
  const record = confirmedRequirements.value
  return record?.categoryId === query.category_id && record.items.every(item => item.priority !== 'required' || !item.condition || query.filters.some(filter => sameFilter(filter, item.condition!))) ? record : null
}

export function prioritized(items: RequirementItem[]) {
  return (['required', 'preferred', 'review'] as const).flatMap(priority => items.filter(item => item.priority === priority))
}
