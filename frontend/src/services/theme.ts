import { readonly, ref } from 'vue'

export const themes = [
  { id: 'light', label: '浅色工业' }, { id: 'dark', label: '深色工程' },
  { id: 'nordic', label: '雪岩靛青' }, { id: 'emerald', label: '午夜青黛' }, { id: 'alabaster', label: '霜灰琥珀' },
] as const
export type Theme = typeof themes[number]['id']
const key = ['zhanggui', 'appearance', 'v1'].join('.')
const current = ref<Theme>('light')
export const currentTheme = readonly(current)
export const themeNotice = ref('')
function valid(value: unknown): value is Theme { return themes.some(theme => theme.id === value) }
function apply(value: Theme) {
  current.value = value
  if (value === 'light') delete document.documentElement.dataset.theme
  else document.documentElement.dataset.theme = value
}
export function initializeTheme() {
  try { const saved = localStorage.getItem(key); apply(valid(saved) ? saved : 'light') }
  catch { apply('light') }
}
export function selectTheme(value: string) {
  if (!valid(value)) return
  apply(value)
  themeNotice.value = ''
  try { localStorage.setItem(key, value) } catch { themeNotice.value = '配色仅在当前页面生效，浏览器未允许保存。' }
}
window.addEventListener('storage', event => {
  if (event.key === key) apply(valid(event.newValue) ? event.newValue : 'light')
  else if (event.key === null) apply('light')
})
