import re
from collections.abc import Mapping, Sequence

from zhanggui.core.errors import PlatformError


def ensure_non_monetary_mcp_query(query: str, *, code: str = "MCP_FINANCIAL_SCOPE_DENIED") -> None:
    normalized = "".join(str(query or "").split()).lower()
    blocked_terms = (
        "gmv", "aov", "金额", "销售额", "销售总额", "销售收入", "营业额", "流水", "成交额", "订单金额", "订单总额", "收入", "营收",
        "利润", "成本", "客单价", "价格", "支付", "付款", "退款",
    )
    if any(term in normalized for term in blocked_terms):
        raise PlatformError(code, "MCP AI 服务不开放金额、支付、退款及其他财务问题。", 422)


def ensure_non_monetary_analytics_query(query: str) -> None:
    ensure_non_monetary_mcp_query(query, code="MCP_ANALYTICS_SCOPE_DENIED")


def ensure_non_monetary_analytics_sql(sql: str | None) -> None:
    normalized = str(sql or "").lower()
    financial_identifier = re.compile(
        r"(?:^|[^a-z0-9_])(?:[a-z0-9_]*(?:amount|price|revenue|profit|cost|payment|refund|gmv|aov)[a-z0-9_]*|"
        r"金额|价格|销售额|营业额|收入|利润|成本|支付|退款)(?:$|[^a-z0-9_])",
        re.I,
    )
    if financial_identifier.search(normalized):
        raise PlatformError("MCP_ANALYTICS_SCOPE_DENIED", "MCP经营问数 SQL 触及未开放的财务字段，已停止执行。", 422)


def ensure_non_monetary_result(value: object) -> None:
    blocked_key = re.compile(r"(?:amount|price|revenue|profit|cost|payment|refund|金额|价格|收入|利润|成本|支付|退款)", re.I)
    blocked_text = re.compile(
        r"(?:[$￥¥]\s*\d)|(?:\d(?:[\d,.]*\d)?\s*(?:元|美元|人民币))|"
        r"(?:gmv|aov|金额|销售额|销售总额|销售收入|营业额|成交额|收入|营收|利润|成本|客单价|价格)"
        r"\s*(?:为|是|等于|:|：)\s*(?!未|暂|未知|缺少|无法|没有|未提供)",
        re.I,
    )

    def visit(item: object) -> None:
        if isinstance(item, Mapping):
            for key, child in item.items():
                if blocked_key.search(str(key)) and child is not None:
                    raise PlatformError("MCP_FINANCIAL_SCOPE_DENIED", "AI 结果包含未开放的财务字段，已停止返回。", 422)
                visit(child)
        elif isinstance(item, Sequence) and not isinstance(item, (str, bytes, bytearray)):
            for child in item:
                visit(child)
        elif isinstance(item, str) and blocked_text.search(item):
            raise PlatformError("MCP_FINANCIAL_SCOPE_DENIED", "AI 结果包含未开放的财务内容，已停止返回。", 422)

    visit(value)
