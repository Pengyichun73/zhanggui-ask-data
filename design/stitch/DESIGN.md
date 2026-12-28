# 掌柜智元 · 高对比工作台

## 1. 使用场景

工作台以中文长回答、证据引用和任务步骤为主。商品选型优先展示型号、版本、规格和依据。管理页保留权限边界与实际业务状态。空值、未返回、截断、演示数据和请求失败分别呈现。客服确认与查询澄清沿用各自的提交入口。

## 2. 配色和层级

| 主题 | 画布 | 卡片 | 浮层 | 主操作 |
| --- | --- | --- | --- | --- |
| light | #f6f7f9 | #ffffff | #ffffff | #1d4ed8 |
| dark | #09090b | #111113 | #18181b | #699fff |
| nordic | #e8edf4 | #ffffff | #ffffff | #4338ca |
| alabaster | #eeeae1 | #fffefb | #fffefb | #b45309 |
| emerald | #080d0c | #101917 | #14211e | #10b981 |

主题由 design-tokens.css 和 themes.css 管理。标准卡片采用 1px 描边和 12px 圆角，控件圆角 8px。暗色浮层顶部使用 6% 白色内高光。状态同时提供文字和颜色，危险操作独立确认。键盘焦点使用 2px 主色轮廓，偏移 3px。

## 3. 排版

中文优先 Noto Sans SC，回退至系统中文字体。SQL、代码、标识使用 JetBrains Mono 或系统等宽字体。标题 24px，分组 18px，正文 14–16px，辅助信息 12–13px。长回答行高 1.8。时间、指标和表格使用 tabular-nums。数值按列元数据右对齐，保留编号前导零和原始精度。

## 4. 代表页面

- 工作台保留会话、回答与上下文三栏。上滚立即停止跟随，回到底部可恢复。引用预览按可用空间向上或向下展开。
- 问数结果按摘要、指标、图表、明细、统计口径排序。图表使用单系列主色柱、细虚线网格和原值提示。缺失值保留为空，CSV 只包含已返回数据。
- 商品对比栏显示已选型号、移除与对比操作。窄屏允许换行与内部滚动，快速预览从右侧展开。
- 台账和治理页保留筛选、表头、结果与翻页顺序。长表在独立区域滚动，差异和状态同时使用文字标识。代码和 JSON 预览允许键盘滚动。

## 5. 响应式布局

桌面基准 1440px，工作台会话栏 260px，阅读区最大 960px，右侧上下文 320px。窄屏侧栏浮动，聊天内容两侧各留 14px。商品抽屉最大 560px。对比操作避开底部安全区，触屏操作目标优先 44px。

## 6. 动效与可访问性

弹簧参数按刚度、阻尼、质量排列。snappy 为 520 / 36 / 0.7，panel 为 420 / 34 / 0.8，gentle 为 320 / 30 / 0.9，layout 为 460 / 38 / 0.75。

遮罩淡入 160ms，背景模糊 4px。弹窗从 96% 和下移 8px 进入，抽屉横向偏移 28px，菜单 140ms。原生对话框负责键盘焦点与 Esc，提交中沿用关闭限制。结果块依次延后 32ms，最长 96ms。图表使用 420ms cubicOut。系统减少动态效果时关闭 CSS 动画和图表入场，文本直接显示。

## 7. 设计来源与交付记录

- 页面需求：`docs/design/zhanggui-ui-handoff.md`。
- Figma 目标：<https://www.figma.com/design/VRTfoMKCm4PTXssKDIlNlh/>。
- Stitch 项目：<https://stitch.withgoogle.com/projects/820785472956709728>。
- Stitch 原设计系统 `assets/13653045950601203413` 更新到 v2，主色读回为 #1d4ed8。服务重排了规范文本，前端主题以仓库内变量为准。
- 工作台 `308c8aa0f2374ee5b4d6a96429f569f9`、问数详情 `c6fd22fb6e4645ccb88e447de0d6b0e9`、商品对比 `527f19a415c544b49f1b2a7b6044f86e` 仅供视觉参考。忽略生成稿中的示例指标、接入状态、规格和旧导航。
- 台账与状态链已有本地 canonical 映射，详见 `manifest.json` 与 `state-chain-manifest.json`；本轮不重复生成屏幕。Figma 目标文件已恢复读写并完成旗舰规范同步。
- 实现参考 [Motion for Vue](https://github.com/motiondivision/motion-vue) 的动效分层与 [use-stick-to-bottom](https://github.com/stackblitz-labs/use-stick-to-bottom) 的阅读优先滚动策略。

## 8. 旗舰同步记录（2026-12-28）

- Figma 只读盘点确认目标文件包含 19 个页面、既有多套变量集合和 11 个文本样式；未覆盖既有页面，仅新增 `07 Flagship · 高对比组件` 专用页。
- 新增 `Flagship / CSS Colors` 集合：`light`、`dark`、`nordic`、`alabaster`、`emerald` 五个 Mode，颜色值严格取自 `frontend/src/design-tokens.css` 与 `frontend/src/themes.css`。
- 新增 `Flagship / CSS Metrics` 集合：间距、圆角、字阶、行高及 `Noto Sans SC` / `JetBrains Mono` 字体变量，代码语法使用对应的 `var(--...)` 名称。
- 可编辑组件映射：`Button / Primary` → `118:46`；`Status Badge / Success` → `118:49`；`Chat Message / Assistant` → `118:52`。预览页同时展示 MotionModal、MotionDrawer、Table Header、Chat Message 与 Status Badge 的高对比样式样本。
- 结构读回与页面截图已完成；未创建虚构业务数据。Figma 目标文件的脱敏 key 不写入本地映射，真实 key 仅由已授权连接持有。
