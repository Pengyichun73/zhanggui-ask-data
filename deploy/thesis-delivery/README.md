# 论文与答辩交付草稿

本目录是根据 2026-12-20 已有评测证据整理的图和讲稿，不是新的实验，也没有改动发布门禁。

- `rq1-retrieval.svg`：标定集 12 题的稳定全证据命中。
- `rq2-text2sql.svg`：问数正确性与 Legacy/Compact 中位延迟。
- `rq3-mcp-boundary.svg`：MCP 三类证据的独立计数。
- `system-boundary.svg`：公网入口、本机 Origin 和三项能力的边界。
- `defense-script.md`：按“方法—对照—结果—限制”组织的答辩稿。
- `fixed-demo.md`：固定只读演示。只复述已落盘快照，不重新调用模型。

数字来自 `.deploy/thesis-evaluation/baseline-v3.json`、`.deploy/analytics-l2-20261220/l2-rounds-5.json`、`evaluation/knowledge/generalization-v1.json`，以及 N2 phase3 的知识和问数快照。目录历史基线仍按各报告的原始分母表述；当前管理员页面已回读到 `583` 个目录型号，但这不等于资料确认完成。`ready`、`quality_gate_passed`、`production_enablement` 保持 false。
