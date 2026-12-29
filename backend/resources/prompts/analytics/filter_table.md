---
id: analytics/filter_table
domain: analytics
version: 2.0
---
根据用户问题和候选表信息，选出回答问题必需的表。
只输出 JSON 字符串数组，元素为表的 name，不要解释，也不要编造候选之外的表。

用户问题：{query}
候选表：
{tables}
