import type { SalesQuantityCondition } from '../services/api'

export type SalesQuantityFormValues = {
  sales_enabled?: boolean
  sales_op?: SalesQuantityCondition['op']
  sales_value?: number
  sales_min?: number
  sales_max?: number
}

export function salesConditionToFormValues(condition?: SalesQuantityCondition): SalesQuantityFormValues {
  return {
    sales_enabled: Boolean(condition),
    sales_op: condition?.op ?? 'eq',
    sales_value: condition && condition.op !== 'between' ? condition.value : 0,
    sales_min: condition?.op === 'between' ? condition.min : undefined,
    sales_max: condition?.op === 'between' ? condition.max : undefined,
  }
}

export function buildSalesCondition(values: SalesQuantityFormValues): SalesQuantityCondition | undefined {
  if (!values.sales_enabled) return undefined
  const op = values.sales_op ?? 'eq'
  if (op === 'between') return { op, min: values.sales_min!, max: values.sales_max! }
  return { op, value: values.sales_value! }
}
