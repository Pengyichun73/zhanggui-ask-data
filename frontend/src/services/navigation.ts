export const catalogRoute = '/catalog'
export const proposalRoute = '/admin/proposals'

export type ProposalTarget = { tab: 'document-bind' | 'label'; doc?: string }
const proposalDocumentId = /^[a-f0-9]{64}$/

export function documentProposalHref(id: string) {
  if (!proposalDocumentId.test(id)) return undefined
  return '#' + proposalRoute + '?' + new URLSearchParams({ tab: 'document-bind', doc: id })
}

export function parseProposalTarget(search: string): ProposalTarget {
  if (!search) return { tab: 'document-bind' }
  const params = new URLSearchParams(search)
  const tab = params.get('tab')
  const doc = params.get('doc')
  if (search.includes('?') || search.split('&').length !== params.size
    || params.getAll('tab').length !== 1 || (tab !== 'document-bind' && tab !== 'label')
    || params.size !== (doc === null ? 1 : 2)
    || (doc !== null && (tab !== 'document-bind' || !proposalDocumentId.test(doc)))) {
    throw new Error('提案地址无效，请核对提案类型和文档编号。')
  }
  return doc === null ? { tab } : { tab, doc }
}

export const administrationNavigation = [
  { path: '/catalog/manage', title: '商品管理', hint: '维护商品信息、规格与关联资料', group: '商品知识', permission: 'catalog.manage' },
  { path: '/admin/knowledge', title: '资料管理', hint: '核对最新修订和已发布版本', group: '商品知识', permission: 'knowledge.manage' },
  { path: '/admin/knowledge/uploads', title: '上传与处理记录', hint: '查看资料上传、解析和发布状态', group: '商品知识', permission: 'knowledge.manage' },
  { path: '/admin/express', title: '快递关联台账', hint: '只读查看订单与物流关联', group: '业务台账（只读）', permission: 'express.read' },
  { path: '/admin/users', title: '业务客户', hint: '只读查看业务客户范围', group: '业务台账（只读）', permission: 'customers.read' },
  { path: '/admin/products', title: '商品主数据', hint: '只读查看目录主数据', group: '业务台账（只读）', permission: 'catalog.read' },
  { path: '/admin', title: '权限与审计', hint: '查看权限、服务状态和审计记录', group: '系统管理', permission: 'admin.access' },
  { path: '/admin/accounts', title: '账号与角色', hint: '维护账号、角色和授权范围', group: '系统管理', permission: 'accounts.manage' },
  { path: proposalRoute, title: 'AI 商品提案', hint: '审核 AI 生成的商品变更提案', group: '系统管理', permission: 'ai.propose' },
]

export function administrationLinks(permissions: readonly string[], canManageCatalog = false, canManageKnowledge = false) {
  return administrationNavigation.filter(link => {
    if (link.permission === 'catalog.manage') return canManageCatalog
    if (link.permission === 'knowledge.manage') return canManageKnowledge
    return permissions.includes(link.permission)
  })
}

export const workbenchNavigation = [
  { path: '/workspace', title: 'AI 工作台', icon: 'layout-dashboard' },
  { path: '/knowledge/library', title: '可用资料', icon: 'book-open' },
  { path: '/tasks', title: '任务记录', icon: 'list-checks' },
  { path: '/mcp', title: 'MCP 接入', icon: 'file-text' },
]
