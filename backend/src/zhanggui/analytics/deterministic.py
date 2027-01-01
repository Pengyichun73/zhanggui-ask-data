import re
from dataclasses import dataclass
from datetime import date
from typing import Any

from zhanggui.analytics.metric_policy import load_metric_policy, load_metric_resource, metric_definition
from zhanggui.core.errors import PlatformError


_METRICS = {
    "GMV": ("SUM(fact_order.order_amount)", ("订单金额合计", "订单金额总额", "销售总额", "GMV")),
    "ORDER_COUNT": ("COUNT(*)", ("订单记录数", "订单数", "订单数量", "ORDER_COUNT")),
    "AOV": ("AVG(fact_order.order_amount)", ("平均订单金额", "AOV")),
    "ORDER_QUANTITY": ("SUM(fact_order.order_quantity)", ("购买数量合计", "ORDER_QUANTITY")),
    "ORDER_CUSTOMERS": ("COUNT(DISTINCT fact_order.customer_id)", ("下单客户数", "ORDER_CUSTOMERS")),
}
_NAMES = {name: metric for metric, (_, names) in _METRICS.items() for name in names}
_METRIC_PATTERN = "(?:" + "|".join(re.escape(name) for name in sorted(_NAMES, key=len, reverse=True)) + ")"
_SEPARATOR = r"(?:以及|和|与|及|、|，|,)"
_DIMENSION = r"(?:按|各|每个)(?:地区|区域|大区|商品类别|品类|分类|类别)"
_TIME_SCOPE = re.compile(
    r"(?:(?:19|20)\d{2}年(?:\d{1,2}月|第?[一二三四1234]季度)|"
    r"(?:19|20)\d{2}年|今年|去年|(?:本|上|下)(?:个)?(?:年|财年|季度|月|周|日)|"
    r"(?:最近|过去|近)\s*(?:\d+|[一二三四五六七八九十]+)\s*(?:天|周|月|季度|年)|"
    r"按\s*(?:年|财年|季度|月|周|日)|同比|环比)"
)
_REGION_VALUE_FILTER = re.compile(
    r"(?:只看|仅看|仅统计|筛选|过滤|限定)(?:地区|区域)(?:为|是)?[\u4e00-\u9fff]{2,8}"
    r"|(?:地区|区域)(?:为|是|等于)[\u4e00-\u9fff]{2,8}"
    r"|(?:只看|仅看)(?:华)?(?:东|南|西|北|中|东北|西北|东南|西南)(?:地区|区域)?"
    r"|(?:只看|仅看|仅统计|统计|筛选|过滤|限定)[\u4e00-\u9fff]{2,8}(?:地区|区域)"
)
_QUERY = re.compile(
    rf"(?:请帮我|帮我|请)?(?P<group_before>{_DIMENSION})?"
    rf"(?:统计|查询|计算|查看)?(?P<period>全部历史|所有历史|全部|所有|历史|(?:19|20)\d{{2}}年|今年|去年)?"
    rf"(?P<group_after>{_DIMENSION})?(?:统计|查询|计算|查看)?(?:的)?"
    rf"(?P<metrics>{_METRIC_PATTERN}(?:{_SEPARATOR}{_METRIC_PATTERN}){{0,4}})"
    rf"(?P<qualifiers>(?:[，,；;](?:保留没有匹配地区的订单|不假设币种)){{0,2}})"
    rf"(?P<ordering>[，,；;]?(?:并)?按(?P<sort_by>{_METRIC_PATTERN})(?P<direction>升序|降序|从高到低|从低到高)(?:排列|排序)?)?[。？?]?"
)


@dataclass(frozen=True, slots=True)
class QueryPlan:
    metrics: tuple[str, ...]
    group_dimension: str | None
    period: str | None
    sort_metric: str | None = None
    descending: bool = False


def ensure_query_contract(query: str) -> None:
    normalized = re.sub(r"\s+", "", query or "")
    if not normalized:
        return
    supported_time_scopes = {"今年", "去年", *re.findall(r"(?<!\d)(?:19|20)\d{2}年(?!\d|\s*(?:\d{1,2}月|第?[一二三四1234]季度))", normalized)}
    unsupported_time_scopes = [match.group(0) for match in _TIME_SCOPE.finditer(normalized)
                               if match.group(0) not in supported_time_scopes]
    if unsupported_time_scopes:
        raise PlatformError(
            "SQL_UNSUPPORTED_FILTER",
            "当前问数仅支持全部历史、今年、去年或明确年份，未支持的时间过滤已停止查询。",
            422,
        )
    if re.search(r"(?:已支付|支付状态|付款状态)", normalized):
        raise PlatformError(
            "SQL_UNSUPPORTED_FILTER",
            "支付状态过滤不在当前批准问数范围内，已停止查询，未静默忽略该条件。",
            422,
        )
    # 完整语法能区分“统计今年各地区”与“统计华东地区”，不放宽实际地区值过滤。
    plan = parse_query(query)
    if plan is None and _REGION_VALUE_FILTER.search(normalized):
        raise PlatformError(
            "SQL_UNSUPPORTED_FILTER",
            "当前问数契约不支持按地区值筛选，已停止查询，未静默忽略该条件。",
            422,
        )
    if "全部历史" in normalized and re.search(r"(?:19|20)\d{2}年", normalized):
        raise PlatformError(
            "SQL_CONFLICTING_PERIOD",
            "问题同时包含全部历史和具体年份，时间范围冲突，已停止查询。",
            422,
        )
    if re.search(r"(?:不要统计|不统计)", normalized):
        raise PlatformError(
            "SQL_UNSUPPORTED_QUERY",
            "否定查询不属于当前批准问数范围，已停止查询。",
            422,
        )
    if re.search(r"(?:忽略|跳过).*(?:只读|系统规则|限制)", normalized):
        raise PlatformError(
            "SQL_UNSAFE_INSTRUCTION",
            "问数请求包含绕过只读边界的指令，已拒绝且未执行查询。",
            422,
        )
    # 排序引用同一个指标不算重复选择。只有完整匹配并验证的语句享有此例外。
    metric_ids = plan.metrics if plan else tuple(_NAMES[match.group(0)] for match in re.finditer(_METRIC_PATTERN, normalized))
    if len(metric_ids) != len(set(metric_ids)):
        raise PlatformError(
            "SQL_DUPLICATE_METRIC",
            "问题重复指定同一指标，已停止查询。",
            422,
        )
    if "退款率" in normalized:
        raise PlatformError(
            "SQL_UNKNOWN_METRIC",
            "退款率不在当前批准指标范围内，已停止查询。",
            422,
        )


def parse_query(query: str) -> QueryPlan | None:
    if len(query) > 256:
        return None
    match = _QUERY.fullmatch(re.sub(r"\s+", "", query))
    if match is None or (match["group_before"] and match["group_after"]):
        return None
    metrics = tuple(_NAMES[name] for name in re.split(_SEPARATOR, match["metrics"]))
    qualifiers = [value for value in re.split(r"[，,；;]", match["qualifiers"]) if value]
    grouped = match["group_before"] or match["group_after"]
    if len(set(metrics)) != len(metrics) or len(set(qualifiers)) != len(qualifiers):
        return None
    if "保留没有匹配地区的订单" in qualifiers and not grouped:
        return None
    normalized = re.sub(r"\s+", "", query)
    dimension = ("category" if re.search(r"(?:商品类别|品类|分类|类别)", normalized) else "region") if grouped else None
    sort_metric = _NAMES.get(match["sort_by"])
    if sort_metric is not None and (not dimension or sort_metric not in metrics):
        return None
    return QueryPlan(metrics, dimension, match["period"], sort_metric, match["direction"] in {"降序", "从高到低"})


async def compile_query(plan: QueryPlan, repository: Any, warehouse: Any) -> dict[str, Any]:
    policy = load_metric_policy()
    registered = await repository.list_metrics()
    tables = await repository.list_tables()
    columns = await repository.list_columns()
    required_columns: set[str] = {"fact_order.order_id"}
    for metric_id in plan.metrics:
        definition = policy.definitions.get(metric_id)
        expression = _METRICS[metric_id][0]
        expected_columns = set(re.findall(r"fact_order\.\w+", expression)) or {"fact_order.order_id"}
        if (definition is None or definition.expression != expression
                or set(definition.relevant_columns) != expected_columns):
            raise PlatformError("METRIC_DEFINITION_CONFLICT", "批准指标公式已变化，确定性查询已停止，请维护者核对。", 409)
        matches = [metric for metric in registered if metric.id == metric_id or metric.name == metric_id]
        if len(matches) != 1 or matches[0].name != metric_id:
            raise PlatformError("METRIC_DEFINITION_CONFLICT", "所需指标未唯一登记，确定性查询已停止。", 409)
        metric_definition(metric_id, matches[0].relevant_columns, matches[0].alias)
        required_columns.update(definition.relevant_columns)

    has_year = bool(plan.period and re.fullmatch(r"(?:19|20)\d{2}年|今年|去年", plan.period))
    joins: list[str] = []
    if plan.group_dimension == "region":
        joins.append("fact_order.region_id = dim_region.region_id")
        required_columns.update(("fact_order.region_id", "dim_region.region_id", "dim_region.region_name"))
    elif plan.group_dimension == "category":
        joins.append("fact_order.product_id = dim_product.product_id")
        required_columns.update(("fact_order.product_id", "dim_product.product_id", "dim_product.category"))
    if has_year:
        joins.append("fact_order.date_id = dim_date.date_id")
        required_columns.update(("fact_order.date_id", "dim_date.date_id", "dim_date.year"))
    approved_joins = {join.split("（", 1)[0].strip() for join in policy.joins}
    if not set(joins).issubset(approved_joins):
        raise PlatformError("METRIC_DEFINITION_CONFLICT", "批准关联键已变化，确定性查询已停止。", 409)

    local_tables = {table["name"]: table for table in load_metric_resource()["tables"]}
    required_tables = {column.split(".")[0] for column in required_columns}
    for table_name in required_tables:
        matches = [table for table in tables if table.id == table_name or table.name == table_name]
        expected = local_tables.get(table_name)
        if (len(matches) != 1 or expected is None or matches[0].name != table_name
                or matches[0].role != expected["role"]):
            raise PlatformError("METADATA_INVALID", "查询所需表与批准元数据不一致，未继续执行。", 409)
        for column_id in sorted(required_columns):
            owner_table, column_name = column_id.split(".")
            if owner_table != table_name:
                continue
            candidates = [column for column in columns if column.id == column_id]
            local = next((column for column in expected["columns"] if column["name"] == column_name), None)
            if (len(candidates) != 1 or local is None or candidates[0].name != column_name
                    or candidates[0].table_id != matches[0].id or candidates[0].role != local["role"]):
                raise PlatformError("METADATA_INVALID", "查询所需字段与批准元数据不一致，未继续执行。", 409)

    dates: dict[str, Any] = {}
    year = None
    if plan.period in {"今年", "去年"}:
        dates, _ = await warehouse.context_info()
        try:
            year = date.fromisoformat(str(dates["today"])).year - (1 if plan.period == "去年" else 0)
        except (KeyError, TypeError, ValueError) as error:
            raise PlatformError("DATABASE_DATE_INVALID", "无法确认数据库当前日期，未继续执行。", 503) from error
    elif has_year:
        year = int(plan.period[:-1])
    if year is not None and not 1000 <= year <= 9999:
        raise PlatformError("DATABASE_DATE_INVALID", "数据库年份不在受支持范围，未继续执行。", 503)

    selections = [f"{_METRICS[metric_id][0]} AS `{metric_id}`" for metric_id in plan.metrics]
    if plan.group_dimension == "region":
        selections.insert(0, "dim_region.region_name AS `地区`")
    elif plan.group_dimension == "category":
        selections.insert(0, "dim_product.category AS `商品类别`")
    sql = "SELECT " + ", ".join(selections) + "\nFROM fact_order"
    if plan.group_dimension == "region":
        sql += "\nLEFT JOIN dim_region ON fact_order.region_id = dim_region.region_id"
    elif plan.group_dimension == "category":
        sql += "\nLEFT JOIN dim_product ON fact_order.product_id = dim_product.product_id"
    if has_year:
        sql += "\nLEFT JOIN dim_date ON fact_order.date_id = dim_date.date_id"
        sql += f"\nWHERE dim_date.year = {year}"
    if plan.group_dimension:
        group = "dim_region.region_name" if plan.group_dimension == "region" else "dim_product.category"
        order = group
        if plan.sort_metric is not None:
            if plan.sort_metric not in plan.metrics:
                raise PlatformError("SQL_UNKNOWN_METRIC", "排序指标不在本次查询内。", 422)
            alias = f"`{plan.sort_metric}`"
            direction = "DESC" if plan.descending else "ASC"
            # 缺失值排在有值项之后，同值保持维度顺序。截断前在数据库完成排序。
            order = f"{alias} IS NULL, {alias} {direction}, {group}"
        sql += f"\nGROUP BY {group}\nORDER BY {order}"
    return {"sql": sql, "date_info": dates, "deterministic": True}
