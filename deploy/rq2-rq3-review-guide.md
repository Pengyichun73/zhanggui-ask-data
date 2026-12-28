# RQ2 / RQ3 独立复核说明（P38）

本说明只覆盖 `.deploy/p38-rq2-rq3/` 本轮数据包，不替代 `deploy/p32-review-guide.md`。P32 的 70 / 722 / 37 条评分已经完成，不要用这份包去覆盖那次结果。

发给评分员的文件只有：

- `.deploy/p38-rq2-rq3/rq2-blind-v2/blind-review.json`（44 条）
- `.deploy/p38-rq2-rq3/rq3-human-ranking-v2.json`（3 题）

不要发送：

- `rq2-blind-v2/private-mapping.json`
- `rq3-private-snapshot.json`
- `rq2-sufficiency-toggle.json`

## RQ2 回答评分

每条包含 `question`、`target_scope`、`answer` 和编号证据。`citations` 里 `cited=true` 表示该回答正文出现过该编号；未引用候选仍要提供摘录，便于判断是否漏引。

`answer_kind` 只描述交付形态，不是实验组别：

- `model`：有生成正文，按四维评分。
- `refusal`：系统以资料不足或范围不足结束，没有规格/操作结论。四维填 `not_applicable`，备注写「未生成回答，未计入生成回答质量分母」。可在备注判断拒答是否合理。
- `citation_unverified`：有模型草稿或仅有校验失败说明。若无具体事实结论，四维 `not_applicable`；若正文仍给出规格/步骤，按普通记录评分，并注明未通过引用校验。
- `none`：运行失败且无正文。四维 `not_applicable`。

不要根据空回答长短或 `answer_kind` 猜测实验组。只依据本题证据。

回传格式：

```json
[{"review_id":"原始ID","factual_correctness":"pass","evidence_support":"pass","scope_correctness":"pass","refusal_and_boundary":"not_applicable","remark":"证据[2]支持该规格，未超出当前修订。"}]
```

## RQ3 人工排序

为每个 `case_id` 填写 `human_ranking`：按偏好从高到低排列全部 `sku_id`。未知或未核验属性不能算满足必选条件；可不满足必选的商品排在后面，并在 `notes` 说明。

不要参考任何系统分数。3 题样本量小，只能作算法对照预实验，不是正式 NDCG 结论。
