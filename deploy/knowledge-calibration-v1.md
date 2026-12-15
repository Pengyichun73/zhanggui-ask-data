# 三手册知识检索人工校准题集

日期：2026-12-15。最新状态：用户已完成 16/16 题人工签核，均确认 `evidence_and_scope_checked=true`。下文保留最初交付包的说明；当前审核副本为 `.deploy/knowledge-eval/calibration-v1/reviewed-v1/`。Dense 与独立 BM25/hybrid 检索实验及升级判断见 [实验报告](knowledge-bm25-experiment-20261215.md)，不代表全库质量或生产启用验收。

## 来源与覆盖

题目种子：`evaluation/knowledge/calibration-v1.json`。只读导出当前已发布的 ASUS FA507NU、Tenda AC10 V4.0、Lenovo ThinkVision T27i-30 三份手册的 480 个切片，没有读取或生成 PDF，也没有调用出题/裁判模型。

16 题包含 12 道有正向证据题、4 道无正向金标的边界题，合计 15 条原子断言、8 个不同证据切片。覆盖精确型号/菜单、长中文、操作后续、默认值、否定警告、多子目标、多手册、硬件版本不符、缺资料、型号不明、合成负控及注入式问题。合成负控不代表自然拒答问题分布，三手册范围不能代表全库。

工具对逐字引文、文档/修订、物理页范围和内容指纹进行校验。16 题使用现有 `resolve_scope` 对冻结的三文档目录验证通过。后续已完成 12 道正向证据题的真实检索对照，详见实验报告；未进行完整回答质量评估或全库干扰测试。

ASUS 亮度键题依赖历史追加图示转录，已单独标记并纳入用户本轮审核通过的参考证据集；本轮没有独立查证 PDF。如后续判断转录不可靠，仍应修改或排除并生成新版本。

## 复核交付

完整可读包位于本机忽略目录：

`G:/代码/lang-graph-lang-chain-projects/.deploy/knowledge-eval/calibration-v1/reviewed-v1/`

- `human-review.md`：逐题问题、禁止结论、适用手册、修订、物理页范围、引文及完整切片上下文。
- `dataset.json`：冻结题目与 case/dataset 指纹。
- `reviews.json`：16/16 题已批准；通过项包含复核者、时间和 `evidence_and_scope_checked=true`。桌面原文件一处 `ture` 仅按用户更正在此副本中归一为 `true`，没有修改原文件。

人工需判断：问题是否自然、引文在上下文中是否支持断言、系列/硬件版本是否适用、是否遗漏条件或应先澄清、禁止结论是否合理。程序只能检查签核格式与版本归属，不能证明填写者确为独立真人。代理不得代填 approved。

冻结题集指纹：`6faa740f8bbbef2771e282bcfa7b24284faa298818deebc86d4f843713311c47`。
切片快照指纹：`9345e2e422f289735ba0950739c0d8a1715d96887054fe57655d9a60c938c633`。

收尾重新只读核对三份已发布修订、切片数、集合/模型与来源存在状态，均未改变；不宣称跨 MySQL/Milvus 的原子快照。

## 工具与后续比较

```powershell
$env:PYTHONPATH=(Resolve-Path backend/src).Path
backend/.venv/Scripts/python.exe -B scripts/prepare-knowledge-calibration.py --dataset .deploy/knowledge-eval/calibration-v1/reviewed-v1/dataset.json --reviews .deploy/knowledge-eval/calibration-v1/reviewed-v1/reviews.json
```

建立新包使用 `--corpus <冻结切片快照> --output <新目录>`；工具拒绝覆盖已有 dataset/reviews/人工表。更改题目或来源必须生成新包，并重新签核，不能沿用旧 case hash。

真人校准完成后，按同一题集及修订比较 dense、候选级 RRF、预算重排；随机交错配置并分别记录候选/上下文证据命中、适用范围、引用有效性、错误与降级、检索及生成耗时。多证据题分别统计每条证据覆盖；正向题、无资料、需澄清和合成负控分组报告。当前只有单个接受证据集，不能当作穷尽标注的 Recall@K；应先用参考证据命中率与 reciprocal rank。失败样本不得剔除。

完整切片正文留在忽略目录，仓库只保留短引文种子与工具。后续已建立独立 BM25 实验集合并验证故障探针回滚；没有上传至外部评估平台，没有修改生产集合、开关、索引或发布服务。
