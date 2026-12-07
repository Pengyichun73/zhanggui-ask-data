import re
from typing import Any

from zhanggui.analytics.metric_policy import metric_definition


async def identify_query(repository: Any, query: str) -> dict[str, Any]:
    if len(query) > 256:
        return {"confident": False}
    metrics = await repository.list_metrics()
    columns = await repository.list_columns()
    known = {
        "GMV": ("订单金额合计", "订单金额总额", "销售总额"),
        "ORDER_COUNT": ("订单记录数", "订单数"),
        "AOV": ("平均订单金额",),
        "ORDER_QUANTITY": ("购买数量合计",),
        "ORDER_CUSTOMERS": ("下单客户数",),
    }
    text = re.sub(r"[\s，,。；;：:]", "", query)
    matched_metrics: list[str] = []
    words: set[str] = set()
    remainder = re.sub(r"保留没有匹配地区的订单|不假设币种", "", text)
    for metric in metrics:
        canonical = metric.name if metric.name in known else metric.id
        if canonical not in known:
            continue
        names = (metric.name, *metric.alias, *known[canonical])
        hits = [name for name in names if name and name in text]
        if not hits:
            continue
        metric_definition(canonical, metric.relevant_columns, metric.alias)
        matched_metrics.append(metric.id)
        words.update(hits)
    for word in sorted(words, key=len, reverse=True):
        remainder = remainder.replace(word, "")
    dimension = next((column for column in columns if column.id == "dim_region.region_name"), None)
    dimensions = [name for name in ("地区", "区域", "大区") if name in text]
    if dimensions and dimension is None:
        return {"confident": False}
    if dimensions and not re.search(r"(?:按|各|每个)(?:地区|区域|大区)", text):
        return {"confident": False}
    if len(re.findall(r"(?:19|20)\d{2}年|去年|今年", text)) > 1:
        return {"confident": False}
    for word in dimensions:
        remainder = remainder.replace(word, "")
        words.add(word)
    remainder = re.sub(r"(?:19|20)\d{2}年|去年|今年", "", remainder)
    remainder = re.sub(
        r"全部历史|全部|所有|历史|请|帮我|统计|查询|计算|查看|按|各|每个|以及|和|与|及|的", "", remainder,
    )
    if not matched_metrics or remainder:
        return {"confident": False}
    required_tables = {"fact_order"}
    if dimensions:
        required_tables.add("dim_region")
    if re.search(r"(?:19|20)\d{2}年|去年|今年", text):
        required_tables.add("dim_date")
    return {"confident": True, "keywords": [query, *sorted(words, key=lambda value: (-len(value), value))][:8],
            "table_ids": sorted(required_tables), "metric_ids": matched_metrics}
