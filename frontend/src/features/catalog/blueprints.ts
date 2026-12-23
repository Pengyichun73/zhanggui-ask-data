// 掌柜智元 V2.0 多领域静态默认外观蓝图库（按已登记品类映射，零外部依赖，Zero-CLS）

export type BlueprintKey =
  | 'generic'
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
  | 'clothing'
  | 'digital'
  | 'beauty'
  | 'food'
  | 'furniture'
  | 'books'
  | 'mother-baby'
  | 'sports'

export const DEFAULT_BLUEPRINT_PRESETS: Array<{ id: BlueprintKey; label: string }> = [
  { id: 'generic', label: '通用设备' },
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
  { id: 'clothing', label: '服饰鞋包' },
  { id: 'digital', label: '数码家电' },
  { id: 'beauty', label: '美妆个护' },
  { id: 'food', label: '食品饮料' },
  { id: 'furniture', label: '家具家居' },
  { id: 'books', label: '图书教育' },
  { id: 'mother-baby', label: '母婴用品' },
  { id: 'sports', label: '运动户外' },
]

/** 当前目录登记的类目顺序与蓝图映射。类目名称仍以服务端 metadata 为准。 */
export const CATALOG_BLUEPRINT_ORDER: ReadonlyArray<{ categoryId: string; blueprint: BlueprintKey }> = [
  { categoryId: 'routers', blueprint: 'router' },
  { categoryId: 'laptops', blueprint: 'laptop' },
  { categoryId: 'monitors', blueprint: 'monitor' },
  { categoryId: 'clothing', blueprint: 'clothing' },
  { categoryId: 'digital', blueprint: 'digital' },
  { categoryId: 'beauty', blueprint: 'beauty' },
  { categoryId: 'food', blueprint: 'food' },
  { categoryId: 'furniture', blueprint: 'furniture' },
  { categoryId: 'books', blueprint: 'books' },
  { categoryId: 'mother-baby', blueprint: 'mother-baby' },
  { categoryId: 'sports', blueprint: 'sports' },
]

const CATEGORY_BLUEPRINTS: Readonly<Record<string, BlueprintKey>> = Object.fromEntries(
  CATALOG_BLUEPRINT_ORDER.map(item => [item.categoryId, item.blueprint]),
) as Record<string, BlueprintKey>

export function blueprintLabel(key: BlueprintKey | null | undefined): string {
  return DEFAULT_BLUEPRINT_PRESETS.find(item => item.id === key)?.label ?? '通用设备'
}

export function blueprintOrder(categoryId: string): number {
  const index = CATALOG_BLUEPRINT_ORDER.findIndex(item => item.categoryId === categoryId)
  return index < 0 ? CATALOG_BLUEPRINT_ORDER.length : index
}

export function blueprintForCategory(categoryId = ''): BlueprintKey | null {
  return CATEGORY_BLUEPRINTS[categoryId.trim().toLowerCase()] ?? null
}

export const SCHEMATIC_SVGS: Record<BlueprintKey, string> = {
    generic: `<svg class="schematic" viewBox="0 0 180 96" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="56" y="14" width="68" height="60" rx="7" fill="currentColor" fill-opacity=".06"/><path d="M68 29h44M68 38h32M68 60h44" opacity=".45"/><circle cx="112" cy="54" r="2.5" fill="currentColor"/><path d="M78 74v8M102 74v8M68 82h44" opacity=".55"/></svg>`,
  router: `<svg class="schematic" viewBox="0 0 180 96" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M46 52 L40 16 M84 52 L84 12 M122 52 L128 16 M142 52 L152 24" opacity=".85"/><rect x="26" y="52" width="128" height="24" rx="5" fill="currentColor" fill-opacity="0.06"/><circle cx="44" cy="64" r="2.2" fill="currentColor"/><circle cx="56" cy="64" r="2.2" fill="currentColor"/><circle cx="68" cy="64" r="2.2"/><line x1="94" y1="64" x2="138" y2="64" opacity=".45"/><path d="M36 76 v6 M144 76 v6" opacity=".6"/></svg>`,
    monitor: `<svg class="schematic" viewBox="0 0 180 96" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="28" y="12" width="124" height="62" rx="4" fill="currentColor" fill-opacity="0.06"/><rect x="35" y="19" width="110" height="48" rx="1.5" opacity=".4"/><path d="M90 74 v11 M66 85 h48"/><path d="M46 56 L72 34 L94 48 L126 28" stroke-dasharray="3 3" opacity=".55"/></svg>`,
    desktop: `<svg class="schematic" viewBox="0 0 180 96" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="64" y="10" width="52" height="76" rx="5" fill="currentColor" fill-opacity="0.06"/><line x1="74" y1="24" x2="106" y2="24" opacity=".65"/><line x1="74" y1="32" x2="96" y2="32" opacity=".45"/><circle cx="102" cy="48" r="3" fill="currentColor"/><rect x="74" y="60" width="32" height="16" rx="2" opacity=".38"/></svg>`,
    printer: `<svg class="schematic" viewBox="0 0 180 96" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M54 32 V14 h72 v18" opacity=".65"/><rect x="32" y="32" width="116" height="36" rx="5" fill="currentColor" fill-opacity="0.06"/><rect x="52" y="54" width="76" height="28" rx="2" fill="currentColor" fill-opacity="0.08"/><line x1="64" y1="64" x2="116" y2="64" opacity=".5"/><line x1="64" y1="72" x2="102" y2="72" opacity=".5"/><circle cx="132" cy="44" r="2.5" fill="currentColor"/></svg>`,
    laptop: `<svg class="schematic" viewBox="0 0 180 96" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="36" y="16" width="108" height="54" rx="4" fill="currentColor" fill-opacity="0.06"/><path d="M22 70 h136 l-6 10 H28 Z" fill="currentColor" fill-opacity="0.09"/><line x1="76" y1="75" x2="104" y2="75" opacity=".5"/><rect x="44" y="24" width="92" height="38" rx="1.5" opacity=".35"/></svg>`,
    server: `<svg class="schematic" viewBox="0 0 180 96" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="28" y="14" width="124" height="20" rx="3" fill="currentColor" fill-opacity="0.06"/><rect x="28" y="38" width="124" height="20" rx="3" fill="currentColor" fill-opacity="0.06"/><rect x="28" y="62" width="124" height="20" rx="3" fill="currentColor" fill-opacity="0.06"/><circle cx="42" cy="24" r="2" fill="currentColor"/><circle cx="42" cy="48" r="2" fill="currentColor"/><circle cx="42" cy="72" r="2" fill="currentColor"/><line x1="56" y1="24" x2="112" y2="24" opacity=".45"/><line x1="56" y1="48" x2="112" y2="48" opacity=".45"/><line x1="56" y1="72" x2="112" y2="72" opacity=".45"/><rect x="124" y="20" width="18" height="8" rx="1.5" opacity=".5"/><rect x="124" y="44" width="18" height="8" rx="1.5" opacity=".5"/><rect x="124" y="68" width="18" height="8" rx="1.5" opacity=".5"/></svg>`,
    motor: `<svg class="schematic" viewBox="0 0 180 96" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="40" y="24" width="88" height="48" rx="6" fill="currentColor" fill-opacity="0.07"/><path d="M52 32 h64 M52 40 h64 M52 48 h64 M52 56 h64 M52 64 h64" opacity=".4"/><rect x="128" y="42" width="24" height="12" rx="2" fill="currentColor" fill-opacity="0.12"/><path d="M26 32 h14 v32 H26 Z" opacity=".7"/><path d="M52 72 v10 h18 M116 72 v10 H98"/><rect x="70" y="14" width="28" height="10" rx="2"/></svg>`,
    inverter: `<svg class="schematic" viewBox="0 0 180 96" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="54" y="10" width="72" height="76" rx="5" fill="currentColor" fill-opacity="0.06"/><rect x="66" y="20" width="48" height="18" rx="2" fill="currentColor" fill-opacity="0.10"/><circle cx="78" cy="52" r="5"/><circle cx="102" cy="52" r="5"/><path d="M66 68 h48 M66 74 h48" opacity=".45"/><path d="M74 29 h16 l4-5 4 10 4-5 h6" stroke-width="1.4"/></svg>`,
    sensor: `<svg class="schematic" viewBox="0 0 180 96" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="90" cy="48" r="28" fill="currentColor" fill-opacity="0.06"/><circle cx="90" cy="48" r="14" stroke-dasharray="3 3" opacity=".55"/><path d="M90 48 L106 34"/><circle cx="90" cy="48" r="3" fill="currentColor"/><path d="M40 48 h22 M118 48 h22" opacity=".5"/><path d="M90 12 v8 M90 76 v8" opacity=".5"/></svg>`,
    power: `<svg class="schematic" viewBox="0 0 180 96" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="36" y="20" width="108" height="56" rx="6" fill="currentColor" fill-opacity="0.06"/><path d="M94 30 L78 50 h14 l-6 18 18-22 H90 Z" fill="currentColor" fill-opacity="0.14"/><circle cx="52" cy="36" r="2.5" fill="currentColor"/><circle cx="52" cy="48" r="2.5" opacity=".5"/><line x1="126" y1="32" x2="126" y2="64" stroke-dasharray="3 3" opacity=".5"/></svg>`,
    clothing: `<svg class="schematic" viewBox="0 0 180 96" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M64 20q8 7 26 7t26-7l23 16-14 19-10-7v37H65V48l-10 7-14-19Z" fill="currentColor" fill-opacity=".06"/><path d="M74 25q7 10 16 10t16-10M65 74h50M41 36l12 9M139 36l-12 9" opacity=".48"/></svg>`,
    digital: `<svg class="schematic" viewBox="0 0 180 96" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="26" y="16" width="76" height="54" rx="6" fill="currentColor" fill-opacity=".06"/><rect x="34" y="24" width="60" height="38" rx="3" opacity=".42"/><path d="M20 70h88l-7 10H27ZM48 75h16"/><rect x="122" y="22" width="32" height="58" rx="7" fill="currentColor" fill-opacity=".06"/><path d="M133 28h10M135 72h8" opacity=".55"/></svg>`,
    beauty: `<svg class="schematic" viewBox="0 0 180 96" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="48" y="31" width="38" height="50" rx="7" fill="currentColor" fill-opacity=".06"/><path d="M58 31V22h18v9M67 22v-8M54 50h26M54 60h26M70 69h16" opacity=".58"/><rect x="106" y="47" width="28" height="34" rx="6" fill="currentColor" fill-opacity=".06"/><path d="M112 47V36h16v11M120 36v-9M106 63h28" opacity=".5"/></svg>`,
    food: `<svg class="schematic" viewBox="0 0 180 96" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M42 18h50l-5 62H47Z" fill="currentColor" fill-opacity=".06"/><path d="M46 27h42M51 68h28M55 43h24M55 55h16" opacity=".5"/><path d="M121 31V16h17v15l6 9v38a7 7 0 0 1-7 7h-15a7 7 0 0 1-7-7V40Z" fill="currentColor" fill-opacity=".06"/><path d="M115 49h29M115 67h29M129 22h5" opacity=".5"/></svg>`,
    furniture: `<svg class="schematic" viewBox="0 0 180 96" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="44" y="23" width="92" height="40" rx="10" fill="currentColor" fill-opacity=".06"/><path d="M44 46h92M90 25v21M36 42h9v14h90V42h9v29H36Z" fill="currentColor" fill-opacity=".06"/><path d="M36 42h9v14h90V42h9" opacity=".72"/><path d="M45 71v9M135 71v9M42 88h96" opacity=".55"/></svg>`,
    books: `<svg class="schematic" viewBox="0 0 180 96" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M38 17h36q16 0 16 9 0-9 16-9h36v55h-36q-16 0-16 7 0-7-16-7H38Z" fill="currentColor" fill-opacity=".06"/><path d="M90 26v53M47 32h24M47 43h24M47 54h18M109 32h24M109 43h24M109 54h18" opacity=".5"/><path d="M31 26v52h41q18 0 18 5 0-5 18-5h41V26" opacity=".45"/></svg>`,
    'mother-baby': `<svg class="schematic" viewBox="0 0 180 96" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="27" y="15" width="126" height="66" rx="10" fill="currentColor" fill-opacity=".05"/><circle cx="64" cy="36" r="8" fill="currentColor" fill-opacity=".1"/><path d="M56 36c4-5 12-5 16 0" opacity=".55"/><path d="M50 62h28" opacity=".45"/><path d="M100 26q17 0 17 17t-17 17h-9V26Z" fill="currentColor" fill-opacity=".06"/><path d="M96 46h6M100 32q9 3 9 14t-9 14" opacity=".55"/><path d="M122 70h20M126 78h12" opacity=".5"/></svg>`,
    sports: `<svg class="schematic" viewBox="0 0 180 96" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="66" cy="48" r="30" fill="currentColor" fill-opacity=".06"/><path d="M44 27q39 21 0 42M88 27q-39 21 0 42M36 48h60M66 18v60" opacity=".55"/><path d="M126 58c10-7 19-15 23-24M143 63c12-8 23-18 27-30M126 58l17 5 27-30" opacity=".62"/></svg>`
}

export function getSchematicSvg(iconType?: string | null): string {
  if (iconType && Object.hasOwn(SCHEMATIC_SVGS, iconType)) {
    return SCHEMATIC_SVGS[iconType as BlueprintKey]
  }
  return SCHEMATIC_SVGS.generic
}

export function resolveBlueprintKey(domainId = '', subCategory = ''): BlueprintKey {
  const domain = domainId.trim().toLowerCase()
  const registered = domain.startsWith('business-') ? domain.slice('business-'.length) : domain
  const categoryBlueprint = blueprintForCategory(registered)
  if (categoryBlueprint) return categoryBlueprint
  const text = `${domain} ${subCategory}`.toLowerCase()
  if (domain === 'network' || /路由|网关|交换|network|router/.test(text)) return 'router'
  if (domain === 'display' || /显示|屏|monitor|display/.test(text)) return 'monitor'
  if (/打印|一体机|print|pixlab|lj/.test(text)) return 'printer'
  if (domain === 'compute' || /笔记本|台式|主机|工控|laptop|desktop|matestation/.test(text)) return /台式|主机|工控|desktop|matestation/.test(text) ? 'desktop' : 'laptop'
  if (/服务器|存储|nas|server/.test(text)) return 'server'
  if (/电机|伺服|motor/.test(text)) return 'motor'
  if (/变频|plc|驱动|inverter/.test(text)) return 'inverter'
  if (/传感|仪表|sensor/.test(text)) return 'sensor'
  if (/电源|ups|配电|power/.test(text)) return 'power'
  if (domain === 'business-clothing' || /服饰|鞋包|clothing/.test(text)) return 'clothing'
  if (domain === 'business-digital' || /数码|家电|digital/.test(text)) return 'digital'
  if (domain === 'business-beauty' || /美妆|个护|beauty/.test(text)) return 'beauty'
  if (domain === 'business-food' || /食品|饮料|food/.test(text)) return 'food'
  if (domain === 'business-furniture' || /家具|家居|furniture/.test(text)) return 'furniture'
  if (domain === 'business-books' || /图书|教育|books/.test(text)) return 'books'
  if (domain === 'business-mother-baby' || /母婴|mother-baby/.test(text)) return 'mother-baby'
  if (domain === 'business-sports' || /运动|户外|sports/.test(text)) return 'sports'
  return 'generic'
}
