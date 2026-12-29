---
id: analytics/correct_sql
domain: analytics
version: 2.0
---
下面这条 SQL 在 MySQL 8 执行时报错。请修正后只输出 SQL 本身。

原始问题：{query}
错误信息：{error}
原 SQL：
{sql}

可用 Schema：
{schema}

日期信息：{date_info}
修正时继续遵守同一数据域、指标口径、分组维度与具体时间范围；不得为了执行成功改换年份、将缺失金额补零或引入未提供字段。
