import { useEffect, useState } from 'react'
import { fetchCategories } from '../services/api'

export interface CategoryOption {
  label: string
  value: string
}

export function useCategoryOptions(enabled = true): { options: CategoryOption[]; loading: boolean } {
  const [options, setOptions] = useState<CategoryOption[]>([])
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    if (!enabled) { setOptions([]); setLoading(false); return }
    let active = true
    setLoading(true)
    fetchCategories()
      .then((cats: { code: string; name: string }[]) => {
        if (active) setOptions(cats.map(c => ({ label: c.name, value: c.code })))
      })
      .catch(() => { if (active) setOptions([]) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [enabled])

  return { options, loading }
}
