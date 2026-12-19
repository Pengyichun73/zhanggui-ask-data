# 毕设项目工作树盘点

盘点日期：2026-12-20

## 基线

- 分支：`master`
- 当前 HEAD：`90f3b78f7a75454bc8c1f57472eed9575ab4f6fb`
- 工作树：dirty
- 本盘点只记录未提交文件，不执行提交、推送、部署或生产开关变更。

## 业务源码与运行边界

- `backend/src/zhanggui/knowledge/capability.py`
- `backend/src/zhanggui/knowledge/scope.py`
- `backend/src/zhanggui/admin/schemas.py`
- `frontend/src/services/admin.ts`
- `frontend/src/components/workspace/TopNavigation.vue`
- `evaluation/analytics/approved-business-scope-v1.json`

这些改动涉及知识问答的型号澄清、前端导航和批准的问数范围，需在真实发布前与目标镜像重新绑定源码 SHA。

## 评测工具

- 已修改：`scripts/evaluate-analytics-l1.py`、`scripts/verify-l4-fault-matrix.py`、`scripts/verify-service-readiness.py`
- 新增：`scripts/audit-thesis-project-completion.py`
- 新增：`scripts/build-thesis-evaluation-report.py`
- 新增：`scripts/build-thesis-generalization-review-pack.py`
- 新增：`scripts/build-thesis-human-review-pack.py`
- 新增：`scripts/build-thesis-reproducibility-pack.py`
- 新增：`scripts/build-thesis-text2sql-metadata.py`
- 新增：`scripts/capture-knowledge-boundary-answers.py`
- 新增：`scripts/capture-thesis-runtime-context.py`
- 新增：`scripts/evaluate-thesis-generalization.py`
- 新增：`scripts/evaluate-thesis-rerank-ablation.py`
- 新增：`scripts/prepare-thesis-generalization.py`
- 新增：`scripts/run-thesis-evaluation-bundle.py`
- 新增：`scripts/validate-thesis-generalization-review.py`
- 新增：`scripts/audit-thesis-release-gate.py`
- 新增：`scripts/capture-l1-http-preflight.py`

这些文件构成 P0/P1 复现和审计工具链。提交前应逐个确认输入哈希、输出路径和密钥排除规则。

## 评测清单与人工金标

- `evaluation/knowledge/generalization-v1.json`
- `evaluation/thesis/generalization-evaluation-v1.json`
- `evaluation/thesis/knowledge-answer-gold-v1.json`
- `evaluation/thesis/mcp-readonly-contract-v1.json`
- `evaluation/thesis/text2sql-reproducibility-v1.json`
- `evaluation/thesis/thesis-evaluation-v1.json`

当前人工复核状态以 `evaluation/knowledge/generalization-v1.json`、`evaluation/thesis/knowledge-answer-gold-v1.json` 和 `.deploy/thesis-generalization/review-validation-v1.json` 为准；历史源文件中的 `pending` 字段不能覆盖这些最终复核结果。

## 文档

- `deploy/thesis-experiments.md`
- `deploy/l1-real-http-acceptance-20261220.md`
- `deploy/thesis-worktree-inventory-20261220.md`

发布门禁报告保存在 `.deploy/thesis-evaluation/release-gate-audit-20261220.json` 和同名 Markdown 文件；报告只读取既有证据，不代表已部署或已开启生产开关。

## 忽略目录证据

`.deploy/` 下的运行报告、人工复核材料、运行上下文和 N1 缓存盘点属于本机证据，不在本次 Git 未提交文件清单中。当前 N1 盘点文件为 `.deploy/thesis-evaluation/n1-cache-inventory-phase2.json`。

## 下一步

1. 由人工确认业务源码和评测工具的提交边界。
2. 在真实身份条件具备后，继续 L1 HTTP 故障矩阵。
3. 生成目标镜像时记录源码 SHA、镜像 ID 和配置哈希的对应关系。
