from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from pydantic import BaseModel, Field, StrictBool, StrictStr


class SelectionCondition(BaseModel):
    attribute_id: str = Field(min_length=1, max_length=64)
    operator: Literal["eq", "gte", "lte"] = "eq"
    value: StrictStr | StrictBool
    unit: str | None = Field(default=None, max_length=32)


class SelectionRequirement(BaseModel):
    priority: Literal["required", "excluded", "preferred", "review"]
    text: str = Field(min_length=1, max_length=1000)
    condition: SelectionCondition | None = None
    weight: float = Field(default=1, ge=0, le=100)


class SelectionRankRequest(BaseModel):
    requirements: list[SelectionRequirement] = Field(min_length=1, max_length=24)
    sku_ids: list[str] = Field(min_length=1, max_length=50)
    method: Literal["equal", "weighted", "topsis"] = "weighted"


def _verified(spec: dict[str, Any] | None) -> bool:
    return bool(spec and spec.get("quality") == "known"
                and spec.get("evidence_status") == "verified"
                and spec.get("evidence_origin") == "published_document")


def _value(spec: dict[str, Any] | None) -> Any:
    if not spec:
        return None
    return spec.get("value")


def _number(value: Any) -> Decimal | None:
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None


def verdict(condition: SelectionCondition, spec: dict[str, Any] | None) -> str:
    if not _verified(spec):
        return "unknown"
    if condition.unit is not None and condition.unit != spec.get("canonical_unit"):
        return "unknown"
    actual = _value(spec)
    if actual is None:
        return "unknown"
    if condition.operator == "eq":
        if isinstance(condition.value, bool):
            return "match" if actual is condition.value else "mismatch"
        return "match" if str(actual).strip().casefold() == condition.value.strip().casefold() else "mismatch"
    left, right = _number(actual), _number(condition.value)
    if left is None or right is None:
        return "unknown"
    if condition.operator == "gte":
        return "match" if left >= right else "mismatch"
    return "match" if left <= right else "mismatch"


def rank_selection(requirements: list[SelectionRequirement], details: list[dict[str, Any]], method: str) -> dict[str, Any]:
    usable = [item for item in requirements if item.condition is not None and item.priority != "review"]
    results = []
    for detail in details:
        specs = {item.get("id"): item for item in detail.get("specifications", [])}
        checks = []
        for requirement in usable:
            state = verdict(requirement.condition, specs.get(requirement.condition.attribute_id))
            checks.append({
                "text": requirement.text,
                "priority": requirement.priority,
                "attribute_id": requirement.condition.attribute_id,
                "weight": requirement.weight,
                "verdict": state,
                "evidence": {
                    "label": specs.get(requirement.condition.attribute_id, {}).get("label"),
                    "value": _value(specs.get(requirement.condition.attribute_id)),
                    "source_title": specs.get(requirement.condition.attribute_id, {}).get("source_title"),
                    "page_start": specs.get(requirement.condition.attribute_id, {}).get("page_start"),
                },
            })
        hard_failed = any((row["priority"] == "required" and row["verdict"] != "match")
                          or (row["priority"] == "excluded" and row["verdict"] != "mismatch")
                          for row in checks)
        preferences = [row for row in checks if row["priority"] == "preferred"]
        total_weight = sum(row["weight"] for row in preferences)
        earned = sum(row["weight"] for row in preferences if row["verdict"] == "match")
        score = earned / total_weight if total_weight else 0.0
        if method == "equal" and preferences:
            score = sum(row["verdict"] == "match" for row in preferences) / len(preferences)
        known_checks = sum(row["verdict"] != "unknown" for row in checks)
        coverage = known_checks / len(checks) if checks else 0.0
        results.append({
            "sku_id": detail.get("sku_id"),
            "brand": detail.get("brand"),
            "model_code": detail.get("model_code"),
            "eligible": not hard_failed,
            "score": round(score, 6),
            "evidence_coverage": round(coverage, 6),
            "checks": checks,
            "reason": ("满足全部可核验硬条件" if not hard_failed else "未满足硬条件、命中排除项或硬条件缺少已发布资料依据"),
        })
    if method == "topsis":
        preferred = [item for item in usable if item.priority == "preferred" and item.weight > 0]
        eligible_indexes = [index for index, item in enumerate(results) if item["eligible"]]
        if preferred and eligible_indexes:
            columns = []
            for requirement in preferred:
                values = [
                    1.0 if next((row for row in item["checks"] if row["attribute_id"] == requirement.condition.attribute_id and row["text"] == requirement.text), {}).get("verdict") == "match" else 0.0
                    for item in results
                ]
                norm = sum(values[index] * values[index] for index in eligible_indexes) ** 0.5
                columns.append([value / norm if norm else 0.0 for value in values])
            weighted_columns = [[value * requirement.weight for value in column] for column, requirement in zip(columns, preferred)]
            ideal = [max(column[index] for index in eligible_indexes) for column in weighted_columns]
            anti = [min(column[index] for index in eligible_indexes) for column in weighted_columns]
            for index, item in enumerate(results):
                if not item["eligible"]:
                    item["score"] = 0.0
                    continue
                best = sum((weighted_columns[column][index] - ideal[column]) ** 2 for column in range(len(ideal))) ** 0.5
                worst = sum((weighted_columns[column][index] - anti[column]) ** 2 for column in range(len(anti))) ** 0.5
                item["score"] = round(worst / (best + worst), 6) if best + worst else 0.0

    results.sort(key=lambda row: (not row["eligible"], -row["score"], -row["evidence_coverage"], row["sku_id"] or ""))
    requirement_snapshot = [item.model_dump(mode="json") for item in requirements]
    hard_filter = [item.model_dump(mode="json") for item in requirements
                   if item.condition is not None and item.priority in {"required", "excluded"}]
    ranking = [
        {
            "sku_id": item["sku_id"],
            "score": item["score"],
            "eligible": item["eligible"],
            "evidence_coverage": item["evidence_coverage"],
        }
        for item in results
    ]
    explanations = {}
    for item in results:
        explanations[item["sku_id"]] = {
            "matched_conditions": [check["text"] for check in item["checks"] if check["verdict"] == "match"],
            "unmatched_conditions": [check["text"] for check in item["checks"] if check["verdict"] == "mismatch"],
            "unknown_conditions": [check["text"] for check in item["checks"] if check["verdict"] == "unknown"],
            "evidence_coverage": item["evidence_coverage"],
        }
    return {
        "algorithm": f"catalog-selection-{method}-v1",
        "method": method,
        "algorithm_version": "catalog-selection-v1",
        "requirements": requirement_snapshot,
        "hard_filter": hard_filter,
        "qualified_candidates": [item["sku_id"] for item in results if item["eligible"]],
        "excluded_candidates": [item["sku_id"] for item in results if not item["eligible"]],
        "ranking": ranking,
        "explanations": explanations,
        "items": results,
        "eligible_count": sum(item["eligible"] for item in results),
        "unknown_is_match": False,
    }
