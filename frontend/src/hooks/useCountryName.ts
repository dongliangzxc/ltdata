import { useMemo } from 'react'
import { useRequest } from 'ahooks'
import { listCountryOptions } from '../services/api'
import { createCountryNameFormatter } from '../utils/countryName'

export function useCountryName() {
  const { data } = useRequest(() => listCountryOptions().then(response => response.data))
  return useMemo(() => createCountryNameFormatter(data), [data])
}
