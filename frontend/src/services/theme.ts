import { readonly, ref } from 'vue'

export const themes = [
  { id: 'light', label: '浅色工业', themeColor: '#f8fafc' },
  { id: 'dark', label: '深色工程', themeColor: '#000000' },
  { id: 'nordic', label: '雪岩靛青', themeColor: '#f2f4f7' },
  { id: 'emerald', label: '午夜青黛', themeColor: '#080d0c' },
  { id: 'alabaster', label: '霜灰琥珀', themeColor: '#f6f4ef' },
] as const
export type Theme = typeof themes[number]['id']
const key = ['zhanggui', 'appearance', 'v1'].join('.')
const current = ref<Theme>('light')
export const currentTheme = readonly(current)
export const themeNotice = ref('')
function valid(value: unknown): value is Theme { return themes.some(theme => theme.id === value) }
function syncThemeColor(value: Theme) {
  const color = themes.find(theme => theme.id === value)?.themeColor ?? '#f8fafc'
  const meta = document.querySelector<HTMLMetaElement>('meta[name="theme-color"]')
  if (meta) meta.content = color
}
function apply(value: Theme) {
  current.value = value
  if (value === 'light') delete document.documentElement.dataset.theme
  else document.documentElement.dataset.theme = value
  syncThemeColor(value)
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
