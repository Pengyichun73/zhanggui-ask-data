import { readonly, ref } from 'vue'

export const themes = [
  { id: 'light', label: '瓷白湖青', themeColor: '#f3f7f7', description: '瓷白底色 · 湖青 · 默认' },
  { id: 'dark', label: '深色工程', themeColor: '#141210', description: '暖黑底色 · 象牙白' },
  { id: 'nordic', label: '雪岩靛青', themeColor: '#e8edf4', description: '沉稳冷灰 · 靛蓝' },
  { id: 'emerald', label: '午夜青黛', themeColor: '#070c0b', description: '青黛深黑 · 翠绿' },
  { id: 'alabaster', label: '霜灰琥珀', themeColor: '#eeeae1', description: '米霜暖纸 · 深琥珀' },
] as const
export type Theme = typeof themes[number]['id']
const key = ['zhanggui', 'appearance', 'v1'].join('.')
const current = ref<Theme>('light')
export const currentTheme = readonly(current)
export const themeNotice = ref('')
function valid(value: unknown): value is Theme { return themes.some(theme => theme.id === value) }
function syncThemeColor(value: Theme) {
  const color = themes.find(theme => theme.id === value)?.themeColor ?? themes[0].themeColor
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
  document.documentElement.style.removeProperty('background-color')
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
