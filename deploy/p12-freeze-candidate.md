# P12 版本冻结候选

## 状态

当前为 `candidate`，不是最终冻结版本。工作树仍包含未提交修改。P10 已取得普通用户方案保存和回读证据，但 AI 需求提取曾超时，修复后的服务尚未复验。P11 已收到 77 条人工评分，但评分包的部分引用元数据仍需证据审计，不能直接作为最终质量统计。

## 已固定输入

- Git 基线：`d396b097df607446dfd2a9cf9f28336242499b40`
- 正式题集：`evaluation/thesis/formal-comparison-v2.json`
- 正式模型报告：`.deploy/p11-formal-model/formal-model-runs-v2.json`
- P9 回归：`.deploy/p6-p9/p9-citation-regression-v3.xml`
- P10 真实选型状态：`deploy/p10-selection-live-acceptance.md`，方案 ID `82e4206b-6b16-4f85-ba2f-770b57bce178`

## 冻结边界

- 120 个 `case_id + arm` 均有唯一记录。
- 模型回答、范围短路和运行失败分开保存。
- 旧访客网络引用失败样本继续保留。
- 不把合成选型契约当作普通用户真实账号验收。
- 不把模型调用完成当作人工质量通过。
- 用户提交的 P11 评分原样保留，另行记录引用证据审计缺口，不自动改写分数。
- 本阶段不制作答辩材料，不部署，不提交或推送。
