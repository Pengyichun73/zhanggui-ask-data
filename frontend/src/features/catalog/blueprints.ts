export type BlueprintKey = 'router' | 'laptop' | 'desktop' | 'monitor' | 'printer' | 'server' | 'motor' | 'inverter' | 'sensor' | 'power' | 'unknown'
export const blueprintLabels: Record<BlueprintKey, string> = {
  router: '路由与网关', laptop: '笔记本', desktop: '台式与工控', monitor: '显示器', printer: '打印外设',
  server: '服务器与存储', motor: '工业电机', inverter: '变频与控制', sensor: '传感仪表', power: '工业电源', unknown: '未分类设备',
}
const paths: Record<BlueprintKey, string> = {
  router: '<rect x="6" y="28" width="36" height="12" rx="2"/><path d="M14 28V12m20 16V12m-6 22h8"/>',
  laptop: '<rect x="10" y="10" width="28" height="20" rx="2"/><path d="M6 34h36l-2 4H8z"/>',
  desktop: '<rect x="14" y="8" width="20" height="32" rx="2"/><path d="M18 14h12m-12 6h12"/><circle cx="24" cy="33" r="2"/>',
  monitor: '<rect x="6" y="10" width="36" height="22" rx="2"/><path d="M24 32v6m-8 0h16"/>',
  printer: '<path d="M14 16V8h20v8"/><rect x="8" y="16" width="32" height="16" rx="2"/><rect x="14" y="26" width="20" height="14"/>',
  server: '<rect x="8" y="8" width="32" height="10" rx="2"/><rect x="8" y="19" width="32" height="10" rx="2"/><rect x="8" y="30" width="32" height="10" rx="2"/><path d="M13 13h1m-1 11h1m-1 11h1"/>',
  motor: '<rect x="12" y="14" width="22" height="20" rx="2"/><path d="M34 24h8m-26-5h14m-14 5h14m-14 5h14"/>',
  inverter: '<rect x="10" y="7" width="28" height="34" rx="2"/><rect x="15" y="12" width="18" height="9"/><circle cx="17" cy="31" r="1.5"/><circle cx="24" cy="31" r="1.5"/><circle cx="31" cy="31" r="1.5"/>',
  sensor: '<circle cx="24" cy="24" r="8"/><path d="M12 14c-4 5-4 15 0 20m24-20c4 5 4 15 0 20"/>',
  power: '<rect x="10" y="8" width="28" height="32" rx="2"/><path d="m26 14-7 11h9l-6 10"/>',
  unknown: '<rect x="10" y="8" width="28" height="32" rx="3" stroke-dasharray="3 4"/><path d="M19 19a5 5 0 0 1 10 0c0 4-5 3-5 7"/><circle cx="24" cy="33" r="1"/>',
}
export function resolveBlueprintKey(categoryId = '', categoryName = ''): BlueprintKey {
  const value = `${categoryId} ${categoryName}`.toLowerCase()
  const rules: [BlueprintKey, RegExp][] = [
    ['router', /路由|网关|交换|\brouters?\b|\bnetwork\b/], ['laptop', /笔记本|\blaptops?\b|\bnotebook\b/],
    ['monitor', /显示|屏幕|\bmonitors?\b|\bdisplay\b/], ['printer', /打印|\bprinters?\b/],
    ['server', /服务器|存储|\bservers?\b|\bnas\b/], ['desktop', /台式|工控|\bdesktops?\b/],
    ['motor', /电机|伺服|\bmotors?\b/], ['inverter', /变频|\bplc\b|\binverters?\b/],
    ['sensor', /传感|仪表|\bsensors?\b/], ['power', /电源|配电|\bups\b|\bpower\b/],
  ]
  return rules.find(([, pattern]) => pattern.test(value))?.[0] ?? 'unknown'
}
export function blueprintSvg(key: BlueprintKey): string {
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[key]}</svg>`
}
