import { shallowRef } from 'vue'
import type { CatalogQuery, RequirementDraftResponse, RequirementItem, SpecFilter } from './types'

export const confirmedRequirements = shallowRef<{
  categoryId: string; domainId: string; description: string; items: RequirementItem[]; added: SpecFilter[]
  response: RequirementDraftResponse; brands: string[]; applyBrands: boolean
} | null>(null)

export function sameFilter(left: SpecFilter, right: SpecFilter) {
  return left.attribute_id === right.attribute_id && left.operator === right.operator && left.value === right.value && left.unit === right.unit
}

export function requirementsForQuery(query: CatalogQuery) {
  const record = confirmedRequirements.value
  return record?.categoryId === query.category_id && record.domainId === query.domain
    && (!record.applyBrands || record.brands.length === 0
      || record.brands.length === 1 && query.brand === record.brands[0]
      || record.brands.length > 1 && record.brands.length === (query.brands ?? []).length && record.brands.every(brand => query.brands?.includes(brand)))
    && record.items.every(item => item.priority !== 'required' || !item.condition || query.filters.some(filter => sameFilter(filter, item.condition!)))
    ? record : null
}

export function prioritized(items: RequirementItem[]) {
  return (['required', 'excluded', 'preferred', 'review'] as const).flatMap(priority => items.filter(item => item.priority === priority))
}
