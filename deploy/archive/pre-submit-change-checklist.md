# 提交前修改清单

更新时间：2026-12-27

## 建议纳入提交

- `backend/src/zhanggui/catalog/canonical_dictionary.py`
- `backend/src/zhanggui/catalog/capability.py`
- `backend/src/zhanggui/catalog/models.py`
- `backend/src/zhanggui/catalog/service.py`
- `backend/src/zhanggui/catalog/spec_extractor.py`
- `backend/src/zhanggui/knowledge/capability.py`
- `backend/src/zhanggui/knowledge/prompts.py`
- `backend/src/zhanggui/knowledge/repository.py`
- `backend/src/zhanggui/knowledge/retrieval.py`
- `backend/src/zhanggui/knowledge/sufficiency.py`
- `frontend/src/features/catalog/comparison.ts`
- `frontend/src/features/catalog/components/SelectionRanking.vue`
- `frontend/src/features/catalog/selection-plans.ts`
- `deploy/thesis-enhancement-implementation.md`
- `deploy/p11-evidence-audit.md`
- `deploy/p12-freeze-candidate.md`
- `scripts/evaluate-native-bm25-regression.py`
- `scripts/normalize-catalog-evidence.py`
- `scripts/verify-selection-readiness.mjs`
- `scripts/backfill-catalog-semantic-specs-and-tags.py`
- `scripts/enrich-short-catalog-descriptions.py`
- `scripts/export-thesis-ablation-review.py`
- `scripts/run-thesis-hybrid-ablation.py`
- `scripts/summarize-thesis-ablation.py`
- `deploy/pre-submit-change-checklist.md`

## 提交前必须复核

- `backend/tests/test_thesis_evidence_pipeline.py`
- `backend/tests/test_unified_service.py`

测试文件只在确认对应源码改动属于本轮时提交；不能用测试数量替代业务验收结论。

## 不纳入提交

- `.deploy/` 下的运行报告、模型回答、人工评分、浏览器证据和部署记录。
- `scripts/_d.b64`，当前为 0 字节临时文件，排除提交；后续可单独清理。
- 与本轮商品证据、混合检索和选型无关的既有修改。
- 任何 Cookie、Token、Authorization、DSN、环境文件和凭据。

## 当前差异审计

- 20 个 tracked 修改文件均已在“建议纳入提交”或“提交前必须复核”中列出，没有发现遗漏的 tracked 文件。
- 7 个非空 untracked 文件为本轮实验脚本或进度文档，已列入建议提交；`.deploy/` 运行证据仍排除。
- 未执行暂存、提交、推送或部署，因此该清单只描述候选范围，不代表 Git 提交已经生成。

## 当前验收状态与未完成项

- P11 独立人工评分：已完成 `77/77` 条有正文记录，评分文件状态为 `human_review_completed`，四个评分维度无空值；`short_circuit` 和 `failed` 记录仍按原状态保留。该项已完成，不是阻塞项。
- P13 公网本轮代码的完整混合检索命中验收：当前公网 RT-AC68U 样本因资料不足短路，未执行模型检索。
- P15 公网引用通过样本：已新增 AC10 V4.0 的 Wi-Fi 名称/密码支持场景，运行完成、模型调用 1 次、5 条引用均指向同一当前发布修订；证据为 `.deploy/p13-p17/public-p13-p15-supported-citation-summary-20261227.json`。访客网络场景仍返回 `KNOWLEDGE_CITATION_UNVERIFIED`，RT-AC68U 仍正确短路为资料不足，两个负面样本均保留。
- P16 跨账号隔离：按用户决定不进行真实第二账号浏览器验收，记录为本轮排除项，不作为阻塞项。已完成 `demo_1002` 单账号保存、刷新和回读；`node scripts/verify-selection-readiness.mjs` 的代码层契约检查通过，但明确标记 `realStorageOrNetwork=false`，不能替代真实跨账号证据。
- P12 最终版本冻结：工作树存在未提交改动，不能固定最终 SHA。

## 2026-12-27 公网复验收口

- 已通过 Chrome DevTools 对公网目录、商品详情和两类既有运行结果做只读回读。
- AC10 V4.0 支持样本保持 `completed/model`，5 条引用均指向同一当前发布修订，范围校验通过。
- AC10 V4.0 访客网络样本保持 `KNOWLEDGE_CITATION_UNVERIFIED`；该失败不改写为成功。
- RT-AC68U V4 样本保持资料不足、`model_calls=0`、无引用；不生成具体操作步骤。
- 本次回读未执行业务写入；脱敏记录保存于 `.deploy/p13-p17/public-revalidation-20261227.json`。
- P11 独立人工评分已收口为 `77/77` 条有正文记录，四维无空值；39 条 `short_circuit` 与 4 条 `failed` 保持原终态。
