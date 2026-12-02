"""从 backend/resources/service 加载并校验 Flow 与 Domain。

加载是纯函数式的：不读环境变量、不建客户端，便于测试与 CI。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import yaml

from zhanggui.core.errors import PlatformError
from zhanggui.service.flows.schema import Domain, Flow, FlowFile
from zhanggui.service.flows.validator import ValidationResult, merge_domains, validate_flow


@dataclass(frozen=True, slots=True)
class FlowCatalog:
    flows: dict[str, Flow]
    domain: Domain
    sources: dict[str, str]


def _read_yaml(path: Path) -> dict:
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = yaml.safe_load(handle) or {}
    except yaml.YAMLError as exc:
        raise PlatformError("FLOW_INVALID", f"YAML 解析失败：{path.name}", 500) from exc
    if not isinstance(data, dict):
        raise PlatformError("FLOW_INVALID", f"YAML 根节点必须是映射：{path.name}", 500)
    return data


def load_domains(directory: Path) -> Domain:
    if not directory.is_dir():
        raise PlatformError("FLOW_INVALID", f"Domain 目录不存在：{directory}", 500)
    domains: list[Domain] = []
    for path in sorted(directory.glob("*.yml")) + sorted(directory.glob("*.yaml")):
        domains.append(Domain.model_validate(_read_yaml(path)))
    if not domains:
        raise PlatformError("FLOW_INVALID", f"Domain 目录为空：{directory}", 500)
    return merge_domains(domains)


def load_flows(directory: Path) -> dict[str, Flow]:
    if not directory.is_dir():
        raise PlatformError("FLOW_INVALID", f"Flow 目录不存在：{directory}", 500)
    flows: dict[str, Flow] = {}
    for path in sorted(directory.glob("*.yml")) + sorted(directory.glob("*.yaml")):
        payload = FlowFile.model_validate(_read_yaml(path))
        for flow_id, flow in payload.flows.items():
            if flow_id in flows:
                raise PlatformError("FLOW_INVALID", f"Flow ID 重复：{flow_id}", 500)
            flows[flow_id] = flow
    if not flows:
        raise PlatformError("FLOW_INVALID", f"Flow 目录为空：{directory}", 500)
    return flows


def load_catalog(
    flows_dir: Path,
    domains_dir: Path,
    registered_actions: Iterable[str],
    *,
    raise_on_error: bool = True,
) -> tuple[FlowCatalog, ValidationResult]:
    domain = load_domains(domains_dir)
    flows = load_flows(flows_dir)
    registered = set(registered_actions)
    result = ValidationResult()
    for flow_id, flow in flows.items():
        result.issues.extend(validate_flow(flow_id, flow, domain, registered).issues)
    if raise_on_error:
        result.raise_if_invalid()
    catalog = FlowCatalog(flows=flows, domain=domain, sources={})
    return catalog, result
