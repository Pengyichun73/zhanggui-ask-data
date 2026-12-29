---
id: analytics/filter_metric
domain: analytics
version: 2.0
---
根据用户问题和候选指标信息，选出回答问题必需的指标。
只输出 JSON 字符串数组，元素为指标的 name，不要解释，也不要编造候选之外的指标。

用户问题：{query}
候选指标：
{metrics}
