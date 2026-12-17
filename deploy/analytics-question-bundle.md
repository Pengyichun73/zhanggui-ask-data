# 问数评估范围冻结记录

日期：2026-12-18

## 当前结论

当前已冻结的是“已批准、可复现的问数评估范围”，不是所有业务自然语言问题的完整题库。清单位于 [`evaluation/analytics/approved-business-scope-v1.json`](../evaluation/analytics/approved-business-scope-v1.json)，校验器位于 [`scripts/verify-analytics-business-scope.py`](../scripts/verify-analytics-business-scope.py)。

清单引用当前 L1/L2 评估脚本，并保存来源 SHA-256 与题目数量。`.deploy` 下的确定性边界、维度矩阵和业务缺口报告作为可选补充证据；缺失这些本地私有报告不会使干净检出无法校验核心来源。

## 范围

| 来源 | 范围 | 数量 | 作用 |
| --- | --- | ---: | --- |
| L1 固定脚本 | 支持题 | 8 | 五项批准指标与基础时间/地区聚合 |
| L1 固定脚本 | 不支持或歧义题 | 6 | 过滤、冲突时间、未知指标、重复指标的安全回退 |
| L2 固定脚本 | 同一路由对照题 | 4 | 地区取值、季度、组合分组和确定性地区聚合 |

补充报告还记录了 10 条确定性支持边界、11 条拒绝边界、批准维度矩阵和 5 条业务缺口形态。这些结果可以扩大后续评分样本，但不改变“当前不是全量题库”的结论。

## 门禁

- `full_business_question_set=false`：当前没有来源完整、由业务确认的全量题库。
- `quality_acceptance=pending`：冻结范围不等于答案质量已通过。
- `production_enablement=false`：不因题集冻结开启确定性或紧凑上下文开关。
- `ready=false`：仍需全量业务题集、逐题质量评分以及既有 L3/N1/N3/N4 未完成项。

## 校验

```text
python scripts/verify-analytics-business-scope.py --output .deploy/analytics-question-scope-verification.json
```

该命令只读取清单和来源文件，不访问数据库、模型、Milvus、PDF，也不写入业务数据。
