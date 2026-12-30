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
# “每月/每季/每年”本身既是分组意图，也是时间维度；不能把它们误判成纯筛选聚合。
# 路由组可能落到不同模型，这一层是确定性的兜底，不依赖模型是否遵守提示词。
_GROUP_INTENT = re.compile(r"(各|按|每个|每一|分别|分组|每月|每个月|每季|每季度|每年|每日|每天|最高|最低|前\s*\d+|top\s*\d+)", re.IGNORECASE)
_DIMENSION_TERM = re.compile(
    r"(地区|区域|大区|省份|城市|国家|品牌|品类|商品|产品|客户|会员|性别|渠道|月份|季度|年份|每月|每个月|每季|每季度|每年|每日|每天)"
)
_GROUP_BY = re.compile(r"\bgroup\s+by\b", re.IGNORECASE)
_UNSUPPORTED_DIMENSION = re.compile(r"(?:按|各|每个|每一|分别)(?:城市|渠道)")


def ensure_supported_dimension(query: str) -> None:
    """已批准数仓没有城市或渠道字段，禁止改用其他维度继续查询。"""
    if _UNSUPPORTED_DIMENSION.search(query or ""):
        raise PlatformError(
            "SQL_UNSUPPORTED_DIMENSION",
            "城市或渠道不在已批准维度中，已停止查询，未改用省份、地区或其他字段。",
            422,
        )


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


def ensure_query_structure(
    query: str,
    sql: str,
    table_infos: list[dict],
    *,
    reject_nested: bool = False,
) -> None:
    """校验候选表范围内的列归属与聚合结构，不改写 SQL。"""
    if sqlglot is None:
        return
    try:
        tree = sqlglot.parse_one(sql, read="mysql")
    except ParseError as exc:
        raise PlatformError("SQL_INVALID", "SQL 结构无法解析，正在请求模型重新生成。", 422) from exc

    nested = tree.find(exp.Subquery) is not None or tree.find(exp.CTE) is not None
    if nested:
        if reject_nested:
            raise PlatformError("SQL_NESTED_QUERY_UNSUPPORTED", "本次查询只允许直接 SELECT，禁止 CTE 或子查询。", 422)
        known_nested = {str(table["name"]) for table in table_infos}
        cte_names = {cte.alias_or_name for cte in tree.find_all(exp.CTE) if cte.alias_or_name}
        physical_tables = [t.name for t in tree.find_all(exp.Table) if t.name and t.name not in cte_names]
        if not physical_tables:
            raise PlatformError("SQL_TABLE_MISSING", "SQL 未使用候选 Schema 中的表。", 422)
        if any(name not in known_nested for name in physical_tables):
            raise PlatformError("SQL_TABLE_OWNERSHIP", "SQL 使用了候选 Schema 之外的表。", 422)
        return
    if not isinstance(tree, exp.Select):
        raise PlatformError("SQL_STRUCTURE_UNSUPPORTED", "本次查询只允许 SELECT 结构。", 422)

    known = {
        str(table["name"]): {str(column["name"]) for column in table.get("columns", [])}
        for table in table_infos
    }
    all_tables = list(tree.find_all(exp.Table))
    unknown_tables = [table.name for table in all_tables if table.name not in known]
    if unknown_tables:
        raise PlatformError("SQL_TABLE_OWNERSHIP", "SQL 使用了候选 Schema 之外的表。", 422)
    tables = all_tables
    aliases = {table.alias_or_name: table.name for table in tables}
    if not tables:
        raise PlatformError("SQL_TABLE_MISSING", "SQL 未使用候选 Schema 中的表。", 422)

    output_aliases = {
        expression.alias
        for expression in tree.expressions
        if isinstance(expression, exp.Alias) and expression.alias
    }

    def resolve_column(column: exp.Column) -> tuple[str, str] | None:
        name = column.name
        if not column.table and name in output_aliases:
            return None
        if column.table:
            table_name = aliases.get(column.table)
            if table_name is None or name not in known.get(table_name, set()):
                raise PlatformError(
                    "SQL_COLUMN_OWNERSHIP",
                    f"字段 {column.sql(dialect='mysql')} 不属于已关联的候选表。",
                    422,
                )
            return table_name, name
        candidates = [table.name for table in tables if name in known[table.name]]
        if len(candidates) != 1:
            raise PlatformError("SQL_COLUMN_AMBIGUOUS", f"字段 {name} 无法唯一归属候选表。", 422)
        return candidates[0], name

    for column in tree.find_all(exp.Column):
        resolve_column(column)

    requested_years = set(re.findall(r"(?<!\d)(\d{4})年", query or ""))
    year_columns = [
        (table_name, column_name)
        for table_name, columns in known.items()
        for column_name in columns
        if column_name.casefold() == "year"
    ]
    if len(requested_years) == 1 and len(year_columns) == 1:
        requested_year = next(iter(requested_years))
        year_column = year_columns[0]
        where = tree.args.get("where")
        year_values: list[str] = []
        if where is not None:
            for comparison in where.find_all(exp.EQ):
                operands = (
                    (comparison.this, comparison.expression),
                    (comparison.expression, comparison.this),
                )
                for column, literal in operands:
                    if not isinstance(column, exp.Column) or not isinstance(literal, exp.Literal):
                        continue
                    if resolve_column(column) == year_column:
                        year_values.append(str(literal.this))
                        break
        if not year_values:
            raise PlatformError(
                "SQL_YEAR_FILTER_MISSING",
                "问题明确指定了年份，但 SQL 未按对应年份过滤。",
                422,
            )
        if any(value != requested_year for value in year_values):
            raise PlatformError(
                "SQL_YEAR_FILTER_MISMATCH",
                "SQL 的年份过滤与问题中明确指定的年份不一致。",
                422,
            )

    def unwrap(expression: exp.Expression) -> exp.Expression:
        return expression.this if isinstance(expression, exp.Alias) else expression

    def is_aggregate(expression: exp.Expression) -> bool:
        return expression.find(exp.AggFunc) is not None

    def column_key(expression: exp.Expression) -> tuple[str, str] | None:
        expression = unwrap(expression)
        if not isinstance(expression, exp.Column):
            return None
        return resolve_column(expression)

    grouping = tree.args.get("group")
    group_keys = {key for item in (grouping.expressions if grouping else []) if (key := column_key(item))}
    has_group_intent = bool(_GROUP_INTENT.search(query) and _DIMENSION_TERM.search(query))
    projections = [unwrap(expression) for expression in tree.expressions]
    non_aggregate = [expression for expression in projections if not is_aggregate(expression)]

    if not has_group_intent:
        if grouping or non_aggregate:
            raise PlatformError(
                "SQL_UNEXPECTED_DIMENSION",
                "问题只要求筛选后的聚合结果，禁止输出维度或添加 GROUP BY。",
                422,
            )
        return

    if not group_keys:
        raise PlatformError("SQL_MISSING_GROUPING", "分组问题必须使用 GROUP BY。", 422)
    if any(column_key(expression) not in group_keys for expression in non_aggregate):
        raise PlatformError("SQL_GROUPING_MISMATCH", "SELECT 中的维度列必须同时出现在 GROUP BY。", 422)
