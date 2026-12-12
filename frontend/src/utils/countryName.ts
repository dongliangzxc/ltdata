import type { CountryOption } from '../services/api'

// 与内置国家主数据一致；未加载配置或历史国家已停用时仍可阅读。
const builtinCountryNames: Readonly<Record<string, string>> = {
  CN: '中国', AE: '阿联酋', AU: '澳大利亚', BR: '巴西', CA: '加拿大',
  DE: '德国', ES: '西班牙', FR: '法国', GB: '英国', IN: '印度',
  IT: '意大利', JP: '日本', MX: '墨西哥', SA: '沙特阿拉伯', US: '美国',
  ID: '印度尼西亚', MY: '马来西亚', PH: '菲律宾', SG: '新加坡',
  TH: '泰国', TW: '中国台湾', VN: '越南',
}

export function createCountryNameFormatter(countries: Pick<CountryOption, 'code' | 'name_cn'>[] = []) {
  const names = new Map(Object.entries(builtinCountryNames))
  for (const country of countries) {
    if (country.code?.trim() && country.name_cn?.trim()) {
      names.set(country.code.trim().toUpperCase(), country.name_cn.trim())
    }
  }
  return (code?: string | null): string => {
    const value = code?.trim()
    return value ? names.get(value.toUpperCase()) ?? value : '-'
  }
}
