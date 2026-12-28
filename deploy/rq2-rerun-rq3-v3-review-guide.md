# RQ2 补跑回答 / RQ3 v3 独立复核说明

本说明只覆盖本批两份外发文件，不替代 `deploy/p32-review-guide.md`，也不覆盖已完成的 `rq2-blind-v2` 44 条评分。

发给评分员的文件只有：

- `.deploy/p38-rq2-rq3/rq2-rerun-blind-v1/blind-review.json`（4 条）
- `.deploy/p38-rq2-rq3/rq3-human-ranking-v3.json`（3 题）

不要发送：

- `rq2-rerun-blind-v1/private-mapping.json`
- `rq3-v3-private-snapshot.json`
- `rq2-blind-v2/` 旧包和已完成评分
- `rq2-controlled-rerun.json`

## RQ2 补跑 4 条

这 4 条是受控组补回的独立回答，必须单独评分，不能并入原来的 44 条分母。

每条包含 `question`、`target_scope`、`answer` 和编号证据。`citations` 里 `cited=true` 表示该回答正文出现过该编号。

`answer_kind` 只描述交付形态：

- `model`：有生成正文，按四维评分。
- `citation_unverified`：引用校验未通过。若正文仍给出规格或步骤，按普通四维评分，并在备注写明未通过引用校验；若没有具体事实结论，四维填 `not_applicable`。

取值只能是 `pass`、`partial`、`fail`、`not_applicable`。只依据本题证据，不要根据 `answer_kind` 猜测实验组。

回传格式：

```json
[{"review_id":"原始ID","factual_correctness":"pass","evidence_support":"pass","scope_correctness":"pass","refusal_and_boundary":"not_applicable","remark":"证据[2]支持该规格，未超出当前修订。"}]
```

## RQ3 v3 人工排序

为每个 `case_id` 填写 `human_ranking`：按偏好从高到低排列全部 `sku_id`。未知或未核验属性不能算满足必选条件；不满足必选的商品排在后面，并在 `notes` 说明。

不要参考任何系统分数。本题用于拉开 equal / weighted / TOPSIS 差异，但仍是小样本预实验，不是正式 NDCG 结论。
