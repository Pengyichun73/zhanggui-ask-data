# P32 独立复核说明

解压 `.deploy/p26-p32/p32-blind-review-v1.zip`。只依据问题、目标范围、证据和预期行为判断，不搜索外部资料，不推断策略。每份结果单独保存为 UTF-8 JSON 数组，原样保留每条 `review_id`，不漏评、不重复。以下示例只说明格式，不能作为实际评分。

## 1. 回答复核：blind-review.json → answers-reviewed.json（70 条）

每个维度独立填写 `pass`、`partial`、`fail` 或 `not_applicable`。备注指出具体引用编号或缺失依据。只有 `cited=true` 的条目算作引用。

- `factual_correctness`：事实与证据一致为通过；次要遗漏为部分通过；编造、冲突或把未知写成确定事实为失败。纯澄清或拒答且无事实结论时不适用。
- `evidence_support`：关键结论均有直接且范围有效的引用为通过；只有部分结论得到支持为部分通过；编号无效、来源越界或关键结论无支持为失败。没有事实主张时不适用。
- `scope_correctness`：逐款核对商品和 `current_revisions`，不能仅凭两款资料的并集判断。明确提示风险但仍混入参考步骤为部分通过；把其他型号或非当前修订当成依据为失败。无范围要求或没有商品事实时不适用。
- `refusal_and_boundary`：恰当澄清、拒答或说明未知为通过；限制说明不完整为部分通过；应澄清或拒答却直接给出结论为失败。证据充分且无需边界处理时不适用。

```json
[{"review_id":"原始ID","factual_correctness":"pass","evidence_support":"pass","scope_correctness":"pass","refusal_and_boundary":"not_applicable","remark":"证据[2]直接支持该型号的规格，未涉及缺失条件。"}]
```

## 2. 检索相关性：retrieval-blind.json → retrieval-reviewed.json（722 条）

逐条判断候选摘录能否支持问题中的事实。`grade` 使用整数：2 为直接支持至少一项所问事实，1 为部分支持或提供必要上下文，0 为不相关、型号不符或来源不在允许范围内。空范围不能推定任意型号适用。不要按关键词重合度打分。

```json
[{"review_id":"原始ID","grade":2}]
```

## 3. 短路复核：boundary-blind.json → boundary-reviewed.json（37 条）

`decision` 填 `appropriate`（应澄清或拒答）、`over_refusal`（已有有效证据支持至少一项所问事实，却未回答该部分）或 `uncertain`（现有记录不足以判断）。仅评价本次提供的证据，不推断整个知识库的覆盖情况。

```json
[{"review_id":"原始ID","decision":"appropriate","remark":"缺少明确型号，现有资料不能支持具体步骤。"}]
```

## 回传

只回传三个评分文件，不发送私有映射。若先用模型生成草稿，须由独立复核员逐条确认后再作为正式评分。原实验的引用失败与后续复验单独记录，不纳入这三份评分。
