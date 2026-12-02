"""只读 SQL 守卫。

用 sqlglot 做真实语法解析，判断语句类型与是否单条，而不是正则匹配关键字；
正则只保留为解析器不可用时的兜底。

即便如此，这仍然只是应用层第一道结构性拒绝，不是安全边界。
生产环境必须同时给 dw 账号 SELECT-only 权限。
"""

import re

from zhanggui.core.errors import PlatformError

try:
    import sqlglot
    from sqlglot import exp
    from sqlglot.errors import ParseError
except ImportError:  # pragma: no cover - 依赖缺失时退回正则实现
    sqlglot = None
    exp = None
    ParseError = Exception

_ALLOWED_PREFIXES = ("select", "with", "show", "describe", "desc")
_EXPLAIN = "explain"
_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|replace|merge|drop|alter|create|truncate|rename|grant|revoke|call|load|handler|lock)\b",
    re.IGNORECASE,
)
_COMMENT = re.compile(r"(--[^\n]*|#[^\n]*|/\*.*?\*/)", re.DOTALL)
# 单双引号字符串与反引号标识符；仅用于判定关键字，不改变实际执行的 SQL。
_LITERAL_OR_IDENTIFIER = re.compile(r"'(?:[^'\\]|\\.|'')*'|\"(?:[^\"\\]|\\.|\"\")*\"|`(?:[^`]|``)*`", re.DOTALL)
_EXPLAIN_PREFIX = re.compile(r"^explain\s+(?:format\s*=\s*\w+\s+)?", re.IGNORECASE)

# 问题含“分组维度”语义时，SQL 必须出现 GROUP BY。
# 路由组可能落到不同模型，这一层是确定性的兜底，不依赖模型是否遵守提示词。
_GROUP_INTENT = re.compile(r"(各|按|每个|每一|分别|分组)")
_DIMENSION_TERM = re.compile(
    r"(地区|区域|省份|城市|品牌|品类|商品|产品|客户|会员|渠道|月份|季度|年份)"
)
_GROUP_BY = re.compile(r"\bgroup\s+by\b", re.IGNORECASE)


def ensure_readonly_sql(sql: str, *, max_length: int = 20_000) -> str:
    if not sql or not sql.strip():
        raise PlatformError("SQL_EMPTY", "SQL 不能为空。", 400)
    if len(sql) > max_length:
        raise PlatformError("SQL_TOO_LARGE", "SQL 超出允许长度。", 400)

    normalized = sql.strip().rstrip(";").strip()
    if sqlglot is not None:
        _assert_readonly_by_parser(normalized)
        return normalized

    return _assert_readonly_by_regex(sql, max_length=max_length)


def _assert_readonly_by_parser(sql: str) -> None:
    """用 sqlglot 解析：必须是单条、且最外层只读。"""
    try:
        statements = sqlglot.parse(sql, read="mysql")
    except ParseError as exc:
        raise PlatformError("SQL_INVALID", "SQL 语法无法解析。", 400) from exc

    statements = [statement for statement in statements if statement is not None]
    if len(statements) != 1:
        raise PlatformError("SQL_MULTI_STATEMENT", "只允许单条 SQL 语句。", 400)

    statement = statements[0]
    # sqlglot 把 MySQL 的 EXPLAIN 解析成 Describe，内层语句挂在 `this` 上。
    # 必须剥离后单独校验，否则 EXPLAIN UPDATE 会被误认为只读。
    if isinstance(statement, exp.Describe):
        inner = statement.this
        if not isinstance(inner, exp.Expression):
            raise PlatformError("SQL_NOT_READONLY", "EXPLAIN 缺少目标语句。", 400)
        if isinstance(inner, exp.Describe):
            raise PlatformError("SQL_NOT_READONLY", "EXPLAIN 不能嵌套。", 400)
        statement = inner

    allowed = (exp.Select, exp.Union, exp.Except, exp.Intersect, exp.Show, exp.Describe)
    if not isinstance(statement, allowed):
        raise PlatformError("SQL_NOT_READONLY", "只允许只读查询。", 400)

    # 子查询/CTE 内部也不能出现写操作（例如 WITH ... DELETE 不会被 MySQL 接受，
    # 但显式拒绝能给出更明确的原因）。
    forbidden = (
        exp.Insert,
        exp.Update,
        exp.Delete,
        exp.Merge,
        exp.Create,
        exp.Drop,
        exp.Alter,
        exp.TruncateTable,
    )
    for node in statement.walk():
        if isinstance(node, forbidden):
            raise PlatformError("SQL_NOT_READONLY", "SQL 含有写操作或 DDL。", 400)


def _assert_readonly_by_regex(sql: str, *, max_length: int = 20_000) -> str:
    """解析器不可用时的兜底实现。"""
    normalized = _COMMENT.sub(" ", sql).strip()
    if ";" in normalized.rstrip(";"):
        raise PlatformError("SQL_MULTI_STATEMENT", "只允许单条 SQL 语句。", 400)
    normalized = normalized.rstrip(";").strip()

    # EXPLAIN 只是诊断包装，其内层语句仍须是只读查询。
    candidate = normalized
    if normalized.split(None, 1)[0].lower() == _EXPLAIN:
        candidate = _EXPLAIN_PREFIX.sub("", normalized, count=1).strip()
        if not candidate:
            raise PlatformError("SQL_NOT_READONLY", "EXPLAIN 缺少目标语句。", 400)

    first_word = candidate.split(None, 1)[0].lower()
    if first_word not in _ALLOWED_PREFIXES:
        raise PlatformError("SQL_NOT_READONLY", "只允许只读查询。", 400)

    # 去掉字符串字面量与反引号标识符后再匹配关键字，避免 'created' 之类的值被误判。
    scrubbed = _LITERAL_OR_IDENTIFIER.sub("''", candidate)
    if _FORBIDDEN.search(scrubbed):
        raise PlatformError("SQL_NOT_READONLY", "SQL 含有写操作或 DDL 关键字。", 400)
    return normalized


def ensure_explainable_sql(sql: str, *, max_length: int = 20_000) -> str:
    """供 EXPLAIN 使用：先确认内层语句只读，再返回原始语句。"""
    ensure_readonly_sql(sql, max_length=max_length)
    if sql.strip().split(None, 1)[0].lower() == _EXPLAIN:
        raise PlatformError("SQL_NOT_READONLY", "EXPLAIN 不能嵌套。", 400)
    return sql.strip().rstrip(";").strip()


def ensure_grouping_intent(query: str, sql: str) -> None:
    """问题要求按维度分组时，拒绝只返回全局聚合的 SQL。

    只做结构判断：不推断具体维度，也不改写 SQL；不满足时交给纠正节点重写。
    """
    if not (_GROUP_INTENT.search(query) and _DIMENSION_TERM.search(query)):
        return
    if _GROUP_BY.search(_COMMENT.sub(" ", sql)):
        return
    raise PlatformError(
        "SQL_MISSING_GROUPING",
        "问题要求按维度分组，但 SQL 未包含 GROUP BY，请按问题中的维度重新生成。",
        422,
    )
