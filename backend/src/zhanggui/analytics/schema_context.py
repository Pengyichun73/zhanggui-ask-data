"""从 meta 库构建 Text2SQL 使用的分级 Schema 上下文。

分级顺序对应旧问数项目的“表 → 指标 → 列”三级召回：
先用表级摘要缩小范围，再按需展开列，避免把整库结构塞进模型上下文。
"""

from dataclasses import dataclass

from zhanggui.analytics.repository import ColumnMeta, MetaRepository, MetricMeta, TableMeta
from zhanggui.analytics.metric_policy import metric_definition, render_metric_policy


@dataclass(frozen=True, slots=True)
class TableContext:
    table: TableMeta
    columns: tuple[ColumnMeta, ...]

    def render(self, *, include_columns: bool = True) -> str:
        header = f"表 {self.table.id}"
        if self.table.description:
            header += f"（{self.table.description}）"
        if not include_columns:
            return header
        lines = [header]
        for column in self.columns:
            parts = [f"  - {column.name}", column.type or "unknown", column.role or "dimension"]
            if column.description:
                parts.append(column.description)
            lines.append(" | ".join(parts))
        return "\n".join(lines)


def render_metric(metric: MetricMeta) -> str:
    columns = ", ".join(metric.relevant_columns) or "未标注"
    description = metric.description or ""
    definition = metric_definition(metric.id, metric.relevant_columns, metric.alias)
    return f"指标 {metric.id}（{metric.name}）：{description} 关联列：{columns}" + (f"；批准口径：{definition}" if definition else "")


async def build_table_summary(repository: MetaRepository) -> list[TableContext]:
    """只返回表级信息，列留空，用于第一轮粗筛。"""
    tables = await repository.list_tables()
    return [TableContext(table=table, columns=()) for table in tables]


async def expand_tables(
    repository: MetaRepository,
    table_ids: list[str],
) -> list[TableContext]:
    """按选中的表展开列定义，未选中的表不进入上下文。"""
    expanded: list[TableContext] = []
    for table_id in table_ids:
        table = await repository.get_table(table_id)
        if table is None:
            continue
        columns = await repository.list_columns(table_id)
        expanded.append(TableContext(table=table, columns=tuple(columns)))
    return expanded


def render_schema_prompt(
    tables: list[TableContext],
    metrics: list[MetricMeta],
    *,
    include_columns: bool = True,
) -> str:
    sections: list[str] = ["# 可用数据表"]
    sections.extend(table.render(include_columns=include_columns) for table in tables)
    if metrics:
        sections.append("# 已定义指标")
        sections.extend(render_metric(metric) for metric in metrics)
    return "\n".join([*sections, render_metric_policy()])
