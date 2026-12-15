from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from zhanggui.core.errors import PlatformError


class MetricDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    label: str
    expression: str
    relevant_columns: tuple[str, ...] = Field(min_length=1)
    unit: str | None
    registration: Literal["existing_meta", "candidate"]
    null_semantics: str
    forbidden_aliases: tuple[str, ...] = ()


class MetricPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    version: Literal["analytics-semantics.v1"]
    domain: Literal["zg_dw"]
    grain: str
    time_basis: str
    currency: str
    precision: str
    joins: tuple[str, ...]
    restrictions: tuple[str, ...]
    definitions: dict[str, MetricDefinition] = Field(min_length=1)


@lru_cache(maxsize=1)
def load_metric_resource() -> dict:
    path = Path(__file__).resolve().parents[3] / "resources" / "analytics" / "meta_config.yaml"
    try:
        resource = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(resource, dict):
            raise ValueError("Invalid metric resource")
        return resource
    except (OSError, ValueError, yaml.YAMLError) as error:
        raise PlatformError("METRIC_POLICY_INVALID", "本地指标口径配置无效，未继续生成查询。", 500) from error


@lru_cache(maxsize=1)
def load_metric_policy() -> MetricPolicy:
    try:
        resource = load_metric_resource()
        policy = MetricPolicy.model_validate(resource["semantic_policy"])
        columns = {f"{table['name']}.{column['name']}" for table in resource["tables"] for column in table["columns"]}
        if any(not set(definition.relevant_columns).issubset(columns) for definition in policy.definitions.values()):
            raise ValueError("Unknown metric columns")
        for metric in resource["metrics"]:
            definition = policy.definitions.get(metric["name"])
            if definition and (set(metric["relevant_columns"]) != set(definition.relevant_columns)
                               or set(metric.get("alias", [])).intersection(definition.forbidden_aliases)):
                raise ValueError("Local metric configuration conflicts with semantic policy")
        return policy
    except (OSError, KeyError, TypeError, ValueError, yaml.YAMLError) as error:
        raise PlatformError("METRIC_POLICY_INVALID", "本地指标口径配置无效，未继续生成查询。", 500) from error


def metric_definition(metric_id: str, columns: list[str], aliases: list[str] | tuple[str, ...] = ()) -> str:
    policy = load_metric_policy()
    definition = policy.definitions.get(metric_id)
    if definition is None:
        return ""
    if set(columns) != set(definition.relevant_columns) or set(aliases).intersection(definition.forbidden_aliases):
        raise PlatformError("METRIC_DEFINITION_CONFLICT", f"指标 {metric_id} 的 meta 配置与本地批准口径不一致，请维护者核对后再查询；未自动修改数据或索引。", 409)
    unit = definition.unit or "单位未确认"
    return f"{definition.label}：{definition.expression}；单位：{unit}；{definition.null_semantics}"


def render_metric_policy(metric_ids: set[str] | None = None) -> str:
    policy = load_metric_policy()
    lines = [f"# 数仓指标口径（{policy.version}，数据域 {policy.domain}）",
             policy.grain, policy.time_basis, policy.currency, policy.precision,
             "以下公式仅是批准口径，不授予 Schema 之外的表列使用权限："]
    for metric_id, definition in policy.definitions.items():
        if metric_ids is not None and metric_id not in metric_ids:
            continue
        registration = "meta 已有标识，实际导入状态待核对" if definition.registration == "existing_meta" else "本地候选公式，未自动登记 meta"
        lines.append(f"- {metric_id}（{registration}）：{metric_definition(metric_id, list(definition.relevant_columns))}")
    lines.append("逻辑关联键（不是线上外键完整性验收）：")
    lines.extend(f"- {join}" for join in policy.joins)
    lines.extend(f"- {restriction}" for restriction in policy.restrictions)
    return "\n".join(lines)
