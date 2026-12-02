# Design System: 掌柜智元企业 AI 工作台

Stitch 私有项目已创建：`820785472956709728`。本文件记录设计方向，远程设计系统和屏幕的实际状态以 `connection-status.json` 及调用记录为准。

## 1. Visual theme and atmosphere

面向知识检索、数据分析、客服办理和多智能体任务的操作工作台。以浅色内容区、深色固定导航和青绿色操作强调建立层次。优先保证中文长回答、表格和多轮业务交互的阅读效率，不采用营销落地页结构，不增加虚构业务指标。

## 2. Color palette and roles

- Ink Navy `#17292D`：主导航背景、产品标识。
- Cloud Canvas `#F5F7F7`：应用内容背景。
- Paper `#FFFFFF`：消息、结果表格和表单。
- Deep Teal `#087F75`：主要动作、当前导航及焦点。
- Teal Wash `#E8F4F1`：已选状态和来源背景。
- Primary Ink `#203337`：正文和标题。
- Secondary Ink `#5B7074`：说明、时间与辅助文字。
- Divider `#DCE5E4`：组件边界与表格分隔。
- Amber `#966510`：等待确认或需要补充信息。
- Error `#B44242`：失败与危险业务提示。

状态必须同时有图标和文字，不仅依靠颜色。

## 3. Typography rules

原提案中文使用 Microsoft YaHei，英文使用 Manrope。实际 Figma 字体发现中 Microsoft YaHei 不可用，已统一采用确认可用的 Noto Sans SC；前端优先使用该中文字体，缺少时回退到本机中文字体。SQL 和技术标识使用 Consolas 或可用的等宽字体。此替代已记录，不宣称不同字体环境下像素完全一致。

页面标题 24 px，分组标题 16–18 px，主要正文 14 px，辅助文本 12 px。消息正文行高不低于 1.7，数据表正文行高不低于 1.5。数字、单位、引用序号及 SQL 使用稳定对齐。

## 4. Component stylings

- 按钮：8 px 圆角，主按钮使用 Deep Teal。确认业务操作时分别说明动作和影响。
- 结果容器：12 px 圆角，轻描边；避免每段回答都嵌套多层卡片。
- 输入区：12 px 圆角，明确附件、模式、发送与取消状态；不得遮住消息末尾。
- 表格：固定表头和适当横向滚动；空结果、截断和失败分别呈现。
- 引用：以编号及来源标题呈现，点击打开侧栏，不在正文堆放裸路径。
- 执行步骤：可折叠的状态时间线，展示实际动作，不展示隐藏推理。
- 客服选项：业务操作和查询澄清使用不同的 target，不因文案相似复用提交接口。

## 5. Layout principles

桌面设计基准宽度 1440 px。左导航约 232 px，主区内边距 32 px。会话阅读区域最大宽度约 900 px；来源或任务侧栏约 340 px，仅在用户打开时显示。

头部提供页面名称和上下文动作。工作台输入区固定在主内容底部，并为消息区预留足够空间。知识库和任务页使用列表；问数以表格结果为主；客服以对话和业务确认顺序为主。窄屏收起左导航和详情侧栏，保留输入与确认操作。

## 6. Design source and destination

- 页面需求：`docs/design/zhanggui-ui-handoff.md`。
- Figma 目标：<https://www.figma.com/design/VRTfoMKCm4PTXssKDIlNlh/>。
- Stitch 项目：<https://stitch.withgoogle.com/projects/820785472956709728>。
- 实施顺序：Stitch 页面生成 → Figma 可编辑组件整理 → 单一前端工程。
