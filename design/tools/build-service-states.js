const page = await figma.getNodeByIdAsync('8:24');
await figma.setCurrentPageAsync(page);
const font = (await figma.getNodeByIdAsync('5:60')).fontName;
const token = id => $fig.getVar(`VariableID:4:${id}`);
const paint = id => [{ type: 'SOLID', color: token(id) }];
const text = (name, characters, width, size = 14, color = 8) => $fig.text({ name, characters, width, fontName: font, fontSize: size, lineHeight: { unit: 'PIXELS', value: size >= 18 ? 32 : 24 }, textAutoResize: 'HEIGHT', fills: paint(color) });
const primary = label => $fig.instance('5:59', { props: { Label: label }, width: 160, height: 40 });
const secondary = label => $fig.instance('5:61', { props: { Label: label }, width: 160, height: 40 });
const detail = (label, value) => $fig.instance('16:60', { props: { Label: label, Value: value } });
const notice = (title, body) => $fig.instance('16:63', { props: { Title: title, Body: body } });
const message = (body, speaker = '掌柜智元 · 演示问题') => $fig.instance('5:69', { width: 732, props: { Speaker: speaker, Body: body } });
const data = [
  { id: 'S1', title: '订单选择', state: '等待选择', subtitle: '请选择当前查询对象；选择本身不代表查询完成。', rule: '只使用当前问题返回的订单选项，不从历史办理中自动选择。', footer: '可保留输入草稿；以当前问题和选项继续办理。' },
  { id: 'S2', title: '槽位收集', state: '等待补充信息', subtitle: '仅在当前办理提出补充问题时显示；不是所有查询的必经屏幕。', rule: '当前问题决定待收集槽位，旁路查询的回答不填入本槽位。', footer: '草稿尚未提交；不从其他办理自动继承订单号。' },
  { id: 'S3', title: '本地查询对象确认', state: '待发起查询', subtitle: '仅在本地核对查询对象；这不是业务写入确认。', rule: '只核对查询对象与内容，不提供任何业务写入确认入口。', footer: '可继续咨询；查询物流不会修改订单。' },
  { id: 'S4', title: '查询完成', state: '查询完成 · 只读', subtitle: '查询完成不等于修改、取消或退款成功。', rule: '此处展示合成查询结果，不能据此判断任何写入成功。', footer: '未修改订单，也未创建售后申请。' },
  { id: 'S5', title: '选项过期', state: '选项已失效', subtitle: '当前办理状态已更新，旧选项不能继续提交。', rule: '查看当前状态只读取会话；不创建运行、不重放旧动作。', footer: '保留草稿与历史；旧选项不可提交，先读取当前会话。' },
  { id: 'S6', title: '结果不确定', state: '结果待核对', subtitle: '不能判断成功或失败；不要重复提交。', rule: '不自动重试、不创建新运行、不重新提交业务。', footer: '保留草稿与上下文；不将超时当成失败，也不推断成功。' }
];
const results = [];
for (const [index, state] of data.entries()) {
  const name = `${state.id} / ${state.title}`;
  const existing = page.children.find(node => node.name === name);
  if (existing) { results.push({ id: state.id, frameId: existing.id, alreadyPresent: true }); continue; }
  let content;
  if (state.id === 'S1') content = [message('请选择要查询物流的订单。以下候选均为合成示例。'), $fig.autoLayout({ name: '订单候选列表', width: 732, layoutMode: 'HORIZONTAL', itemSpacing: token(16), fills: [] }, [$fig.instance('16:74', { props: { Order: 'DEMO-ORDER-001', Item: '演示商品A' } }), $fig.instance('16:74', { props: { Order: 'DEMO-ORDER-002', Item: '演示商品B' } })]), text('选择边界', '候选与当前办理绑定；选择不代表查询完成，更不代表业务写入。', 732, 13, 9)];
  if (state.id === 'S2') content = [message('请补充本次查询的订单号。'), $fig.instance('10:58', { name: '当前订单号槽位 · 草稿', width: 732, props: { Label: '订单号 · 当前草稿（未提交）', Value: 'DEMO-ORDER-001' } }), text('槽位范围', '仅用于当前查询；当前问题决定字段，不从其他流程自动继承。\n旁路查询待澄清时，保持本问题等待，不混填查询回答。', 732, 13, 9), primary('继续')];
  if (state.id === 'S3') content = [text('查询卡片标题', '核对本次只读查询', 732, 18), detail('查询对象', '演示订单 DEMO-ORDER-001'), detail('查询内容', '订单物流'), detail('操作影响', '只读取订单物流，不修改订单'), notice('写入操作未开放', '修改收货信息、取消订单、售后提交不可用。'), $fig.autoLayout({ name: '只读查询操作', layoutMode: 'HORIZONTAL', itemSpacing: token(16), fills: [] }, [primary('查询物流'), secondary('返回选择')])];
  if (state.id === 'S4') content = [message('已展示本次只读查询结果；未修改订单，也未创建售后申请。', '掌柜智元 · 演示查询结果'), detail('演示订单', 'DEMO-ORDER-001'), detail('演示物流记录', 'DEMO-LOG-001'), detail('演示轨迹', '运输中（合成示例）'), secondary('返回会话')];
  if (state.id === 'S5') content = [text('选项失效说明', '此选项已失效 · STALE_ACTION\n请先读取当前会话状态，再使用最新问题与选项。', 732, 14, 12), $fig.instance('16:80', { props: { Order: 'DEMO-ORDER-001', Item: '演示商品A' } }), primary('查看当前状态'), text('只读恢复边界', '仅重新读取会话，不创建运行、不重放旧动作。\n不承诺一定出现新选项；不自动选择。', 732, 13, 9)];
  if (state.id === 'S6') content = [text('不确定结果说明', '结果暂不能确定\n尚未取得足以确认结果的信息，不能判断成功或失败。', 732, 14, 12), detail('演示订单', 'DEMO-ORDER-001'), detail('结果', '待核对'), notice('保留的安全异常设计', '当前版本业务写入未开放；本屏不表示发生过真实业务提交。'), primary('查看当前状态'), text('防重复提交说明', '仅重新读取当前状态，不自动重试、不创建新运行、不重新提交业务。', 732, 13, 9)];
  const card = $fig.autoLayout({ name: `${state.id} 主内容`, layoutMode: 'VERTICAL', width: 780, primaryAxisSizingMode: 'AUTO', counterAxisSizingMode: 'FIXED', paddingTop: token(17), paddingBottom: token(17), paddingLeft: token(17), paddingRight: token(17), itemSpacing: token(15), fills: paint(4), strokes: paint(10), cornerRadius: 12 }, content);
  const header = $fig.instance('5:133', { width: 1208, height: 64, props: { Title: '掌柜智元 / 客服办理' } });
  const footer = ['S5','S6'].includes(state.id) ? $fig.instance('5:69', { name: '输入草稿保留 · 本状态不提交', width: 1144, props: { Speaker: '输入区 · 草稿可保留', Body: state.footer } }) : $fig.instance('5:81', { width: 1144, props: { Placeholder: state.footer } });
  const body = $fig.autoLayout({ name: `${state.id} 内容区`, layoutMode: 'VERTICAL', width: 1208, height: 1036, primaryAxisSizingMode: 'FIXED', counterAxisSizingMode: 'FIXED', paddingTop: token(18), paddingBottom: token(18), paddingLeft: token(18), paddingRight: token(18), itemSpacing: token(16), fills: [] }, [$fig.instance('16:58'), $fig.autoLayout({ name: '状态标题', width: 1144, layoutMode: 'VERTICAL', itemSpacing: token(14), fills: [] }, [text('标题', `${state.id}  ${state.title}`, 1144, 24), text('状态说明', `${state.state} · ${state.subtitle}`, 1144, 14, 9)]), $fig.autoLayout({ name: '查询内容与上下文', width: 1144, layoutMode: 'HORIZONTAL', itemSpacing: token(17), counterAxisAlignItems: 'MIN', fills: [] }, [card, $fig.instance('16:66', { props: { State: state.state, Rule: state.rule } })]), footer, text('状态边界脚注', ['S5','S6'].includes(state.id) ? '当前状态不提供重试或重跑入口；读取状态不代表结果已确定。' : '当前版本业务写入未开放；画面是设计状态，不是业务执行证据。', 1144, 12, 9)]);
  const frame = $fig.frame({ name, x: 2700 + index % 3 * 1600, y: Math.floor(index / 3) * 1260, width: 1440, height: 1100, layoutMode: 'HORIZONTAL', primaryAxisSizingMode: 'FIXED', counterAxisSizingMode: 'FIXED', itemSpacing: 0, fills: paint(3), clipsContent: true }, [$fig.clone('6:495', { name: '共享客服导航', width: 232, height: 1100 }), $fig.autoLayout({ name: '主区域', width: 1208, height: 1100, layoutMode: 'VERTICAL', primaryAxisSizingMode: 'FIXED', counterAxisSizingMode: 'FIXED', itemSpacing: 0, fills: [] }, [header, body])]);
  await $fig.done();
  const headerBadge = header.node.findOne(node => node.type === 'INSTANCE');
  if (headerBadge) { $fig.get(headerBadge.id).set({ props: { Label: '只读设计演示' }, paddingLeft: token(15), paddingRight: token(15) }); await $fig.done(); }
  results.push({ id: state.id, frameId: frame.node.id, name, pageId: frame.node.parent.id, width: frame.node.width, height: frame.node.height, state: state.state });
}
return { pageId: page.id, frames: results, fontFamily: font.family, generatedFrom: 'reviewed_Stitch_S1_to_S6_proposals', fullUiRasterLayers: 0 };
