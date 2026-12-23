# 论文与答辩交付草稿

本目录包含基于 2026-12-20 评测基线制作的图，以及更新至 2026-12-23 已有证据的讲稿与演示说明。文档更新不是新的实验，也没有改动发布门禁。

- `rq1-retrieval.svg`：标定集 12 题的稳定全证据命中。
- `rq2-text2sql.svg`：分开展示确定性问数边界样本与独立模型上下文对照，不将 8/8 写成模型准确率。
- `rq3-mcp-boundary.svg`：MCP 三类证据的独立计数。
- `system-boundary.svg`：公网入口、本机 Origin 和三项能力的边界。
- `defense-script.md`：按“方法—对照—结果—限制”组织的答辩稿。
- `fixed-demo.md`：固定只读演示。只复述已落盘快照，不重新调用模型。
- `closure-status-20261223.md`：按核心交互、演示链路和论文主线核对已有证据与未完成项。

实验数字来自 `.deploy/thesis-evaluation/baseline-v3.json`、`.deploy/analytics-l2-20261220/l2-rounds-5.json`、`evaluation/knowledge/generalization-v1.json`，以及 N2 phase3 的知识和问数快照。目录历史基线仍按各报告的原始分母表述；2026-12-23 只读报告记录 251 个目录型号、419 份知识文档，其中 157 个商品绑定文档、27 个有图片。该数量快照不是资料完整率或模型正确率，依据见 `.deploy/thesis-evaluation/runtime-readback-20261223.json`。同日公网已登录并回读核心页面，但公网前端资产仍与本机不同，依据见 `.deploy/thesis-evaluation/public-readback-20261223.json`。按毕设 `thesis_ai_service` 范围，门禁记录为 `ready=true`；`quality_gate_passed=false` 与 `production_enablement=false` 不因此改写。
