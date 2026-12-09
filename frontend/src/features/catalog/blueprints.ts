// 掌柜智元 V2.0 多领域静态默认产品背景图库（10 类硬件，零外部依赖，Zero-CLS）

export type BlueprintKey =
  | 'router'
  | 'monitor'
  | 'desktop'
  | 'printer'
  | 'laptop'
  | 'server'
  | 'motor'
  | 'inverter'
  | 'sensor'
  | 'power'

export const DEFAULT_BLUEPRINT_PRESETS: Array<{ id: BlueprintKey; label: string }> = [
  { id: 'router', label: '路由/网关' },
  { id: 'laptop', label: '笔记本' },
  { id: 'desktop', label: '台式/工控' },
  { id: 'monitor', label: '显示器' },
  { id: 'printer', label: '打印外设' },
  { id: 'server', label: '服务器/NAS' },
  { id: 'motor', label: '工业电机' },
  { id: 'inverter', label: '变频/PLC' },
  { id: 'sensor', label: '传感/仪表' },
  { id: 'power', label: '工业电源' },
]

export const SCHEMATIC_SVGS: Record<BlueprintKey, string> = {
  router: `<svg class="schematic" viewBox="0 0 180 96" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M46 52 L40 16 M84 52 L84 12 M122 52 L128 16 M142 52 L152 24" opacity=".85"/><rect x="26" y="52" width="128" height="24" rx="5" fill="currentColor" fill-opacity="0.06"/><circle cx="44" cy="64" r="2.2" fill="currentColor"/><circle cx="56" cy="64" r="2.2" fill="currentColor"/><circle cx="68" cy="64" r="2.2"/><line x1="94" y1="64" x2="138" y2="64" opacity=".45"/><path d="M36 76 v6 M144 76 v6" opacity=".6"/></svg>`,
    monitor: `<svg class="schematic" viewBox="0 0 180 96" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="28" y="12" width="124" height="62" rx="4" fill="currentColor" fill-opacity="0.06"/><rect x="35" y="19" width="110" height="48" rx="1.5" opacity=".4"/><path d="M90 74 v11 M66 85 h48"/><path d="M46 56 L72 34 L94 48 L126 28" stroke-dasharray="3 3" opacity=".55"/></svg>`,
    desktop: `<svg class="schematic" viewBox="0 0 180 96" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="64" y="10" width="52" height="76" rx="5" fill="currentColor" fill-opacity="0.06"/><line x1="74" y1="24" x2="106" y2="24" opacity=".65"/><line x1="74" y1="32" x2="96" y2="32" opacity=".45"/><circle cx="102" cy="48" r="3" fill="currentColor"/><rect x="74" y="60" width="32" height="16" rx="2" opacity=".38"/></svg>`,
    printer: `<svg class="schematic" viewBox="0 0 180 96" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M54 32 V14 h72 v18" opacity=".65"/><rect x="32" y="32" width="116" height="36" rx="5" fill="currentColor" fill-opacity="0.06"/><rect x="52" y="54" width="76" height="28" rx="2" fill="currentColor" fill-opacity="0.08"/><line x1="64" y1="64" x2="116" y2="64" opacity=".5"/><line x1="64" y1="72" x2="102" y2="72" opacity=".5"/><circle cx="132" cy="44" r="2.5" fill="currentColor"/></svg>`,
    laptop: `<svg class="schematic" viewBox="0 0 180 96" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="36" y="16" width="108" height="54" rx="4" fill="currentColor" fill-opacity="0.06"/><path d="M22 70 h136 l-6 10 H28 Z" fill="currentColor" fill-opacity="0.09"/><line x1="76" y1="75" x2="104" y2="75" opacity=".5"/><rect x="44" y="24" width="92" height="38" rx="1.5" opacity=".35"/></svg>`,
    server: `<svg class="schematic" viewBox="0 0 180 96" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="28" y="14" width="124" height="20" rx="3" fill="currentColor" fill-opacity="0.06"/><rect x="28" y="38" width="124" height="20" rx="3" fill="currentColor" fill-opacity="0.06"/><rect x="28" y="62" width="124" height="20" rx="3" fill="currentColor" fill-opacity="0.06"/><circle cx="42" cy="24" r="2" fill="currentColor"/><circle cx="42" cy="48" r="2" fill="currentColor"/><circle cx="42" cy="72" r="2" fill="currentColor"/><line x1="56" y1="24" x2="112" y2="24" opacity=".45"/><line x1="56" y1="48" x2="112" y2="48" opacity=".45"/><line x1="56" y1="72" x2="112" y2="72" opacity=".45"/><rect x="124" y="20" width="18" height="8" rx="1.5" opacity=".5"/><rect x="124" y="44" width="18" height="8" rx="1.5" opacity=".5"/><rect x="124" y="68" width="18" height="8" rx="1.5" opacity=".5"/></svg>`,
    motor: `<svg class="schematic" viewBox="0 0 180 96" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="40" y="24" width="88" height="48" rx="6" fill="currentColor" fill-opacity="0.07"/><path d="M52 32 h64 M52 40 h64 M52 48 h64 M52 56 h64 M52 64 h64" opacity=".4"/><rect x="128" y="42" width="24" height="12" rx="2" fill="currentColor" fill-opacity="0.12"/><path d="M26 32 h14 v32 H26 Z" opacity=".7"/><path d="M52 72 v10 h18 M116 72 v10 H98"/><rect x="70" y="14" width="28" height="10" rx="2"/></svg>`,
    inverter: `<svg class="schematic" viewBox="0 0 180 96" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="54" y="10" width="72" height="76" rx="5" fill="currentColor" fill-opacity="0.06"/><rect x="66" y="20" width="48" height="18" rx="2" fill="currentColor" fill-opacity="0.10"/><circle cx="78" cy="52" r="5"/><circle cx="102" cy="52" r="5"/><path d="M66 68 h48 M66 74 h48" opacity=".45"/><path d="M74 29 h16 l4-5 4 10 4-5 h6" stroke-width="1.4"/></svg>`,
    sensor: `<svg class="schematic" viewBox="0 0 180 96" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="90" cy="48" r="28" fill="currentColor" fill-opacity="0.06"/><circle cx="90" cy="48" r="14" stroke-dasharray="3 3" opacity=".55"/><path d="M90 48 L106 34"/><circle cx="90" cy="48" r="3" fill="currentColor"/><path d="M40 48 h22 M118 48 h22" opacity=".5"/><path d="M90 12 v8 M90 76 v8" opacity=".5"/></svg>`,
    power: `<svg class="schematic" viewBox="0 0 180 96" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="36" y="20" width="108" height="56" rx="6" fill="currentColor" fill-opacity="0.06"/><path d="M94 30 L78 50 h14 l-6 18 18-22 H90 Z" fill="currentColor" fill-opacity="0.14"/><circle cx="52" cy="36" r="2.5" fill="currentColor"/><circle cx="52" cy="48" r="2.5" opacity=".5"/><line x1="126" y1="32" x2="126" y2="64" stroke-dasharray="3 3" opacity=".5"/></svg>`
}

export function getSchematicSvg(iconType?: string | null): string {
  if (iconType && Object.hasOwn(SCHEMATIC_SVGS, iconType)) {
    return SCHEMATIC_SVGS[iconType as BlueprintKey]
  }
  return SCHEMATIC_SVGS.laptop
}

export function resolveBlueprintKey(domainId = '', subCategory = ''): BlueprintKey {
  const text = `${domainId} ${subCategory}`.toLowerCase()
  if (/路由|网关|交换|network|router/.test(text)) return 'router'
  if (/显示|屏|monitor|display/.test(text)) return 'monitor'
  if (/打印|一体机|print|pixlab|lj/.test(text)) return 'printer'
  if (/台式|主机|工控|desktop|matestation/.test(text)) return 'desktop'
  if (/服务器|存储|nas|server/.test(text)) return 'server'
  if (/电机|伺服|motor/.test(text)) return 'motor'
  if (/变频|plc|驱动|inverter/.test(text)) return 'inverter'
  if (/传感|仪表|sensor/.test(text)) return 'sensor'
  if (/电源|ups|配电|power/.test(text)) return 'power'
  return 'laptop'
}
