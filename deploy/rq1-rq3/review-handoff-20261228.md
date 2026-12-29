# RQ2/RQ3 人工复核交接

## RQ2

- 四维回答评分包：`.deploy/rq2-formal-v1/review-v2/blind-review.json`，共 61 条有正文记录。
- 边界评分包：`.deploy/rq2-formal-v1/review-v2/boundary-blind.json`，共 57 条短路记录。
- 无正文失败：`.deploy/rq2-formal-v1/review-v2/excluded-failures.json`，共 2 条，只登记失败原因，不评分。
- `private-mapping.json` 仅用于项目内受控回读，不能发送给评分员。

有正文的记录即使运行终态是引用校验失败，也按正文进行四维评分。没有正文的失败记录不填充虚构回答，也不进入事实质量分母。

## RQ3

- 人工排序包：`.deploy/rq1-rq3/rq3-human-ranking-v4-blind.json`，共 24 题。
- 每题包含全部候选、结构化属性快照和证据状态。
- 包内不包含系统排序、系统分数或算法名称。
- 需要每题提交完整候选排序和排序理由。

## 当前统计边界

RQ2 的事实正确率、证据支持率、合理拒答率和过度拒答率，必须等上述评分回收并通过 `review_id` 映射校验后计算。RQ3 的正式 NDCG、Top-3 满意度和解释覆盖率，必须等 24 题完整人工排序后计算。
