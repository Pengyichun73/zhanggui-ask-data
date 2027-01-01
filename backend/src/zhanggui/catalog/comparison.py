from __future__ import annotations

from decimal import Decimal, InvalidOperation
import re
from typing import Annotated, Any

from pydantic import Field, StringConstraints

from zhanggui.catalog.application import read_catalog
from zhanggui.catalog.schemas import Identifier, StrictModel


_NUMBER_RE = re.compile(r"^-?\d{1,16}(?:\.\d{1,8})?$")

_UNITS: dict[str, tuple[str, Decimal]] = {
    "mm": ("length", Decimal("0.001")),
    "cm": ("length", Decimal("0.01")),
    "m": ("length", Decimal("1")),
    "in": ("length", Decimal("0.0254")),
    "g": ("mass", Decimal("0.001")),
    "kg": ("mass", Decimal("1")),
    "mW": ("power", Decimal("0.001")),
    "W": ("power", Decimal("1")),
    "kW": ("power", Decimal("1000")),
    "px": ("pixels", Decimal("1")),
}

_STATUS_LABELS: dict[str, str] = {
    "same": "相同",
    "different": "不同（不代表更优）",
    "incomplete": "资料未齐",
    "incomparable": "定义或单位不可直接比较",
}


class CompareSkusRequest(StrictModel):
    sku_ids: list[Identifier] = Field(min_length=2, max_length=4)


class CompareAnalyzeRequest(StrictModel):
    sku_ids: list[Identifier] = Field(min_length=2, max_length=4)
    scenario: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=500)]


def _spec_label(spec: dict[str, Any] | None) -> str:
    if not spec:
        return "未提供"
    quality = spec.get("quality")
    if quality == "not_applicable":
        return "不适用"
    if quality != "known" or spec.get("value") is None:
        return "未提供"
    val = spec.get("value")
    if spec.get("value_type") == "boolean":
        return "是" if val is True else "否"
    unit = spec.get("canonical_unit") or ""
    return f"{val}{unit}"


def _numeric_signature(spec: dict[str, Any]) -> tuple[str, Decimal] | None:
    raw = spec.get("value")
    if not isinstance(raw, str) or not _NUMBER_RE.fullmatch(raw):
        return None
    unit_key = spec.get("canonical_unit")
    if unit_key is None:
        dimension, multiplier = "unitless", Decimal("1")
    elif unit_key in _UNITS:
        dimension, multiplier = _UNITS[unit_key]
    else:
        return None
    try:
        normalized = (Decimal(raw) * multiplier).normalize()
    except InvalidOperation:
        return None
    return dimension, normalized


def compare_sku_details(details: list[dict[str, Any]]) -> dict[str, Any]:
    if len(details) < 2 or len(details) > 4:
        return {
            "reason": "请选择 2 至 4 个同类目录型号；不会自动补齐商品。",
            "category_id": None,
            "models": [],
            "rows": [],
            "summary": {"total": 0, "same": 0, "different": 0, "incomplete": 0, "incomparable": 0},
        }
    sku_ids = [item.get("sku_id") for item in details]
    if len(set(sku_ids)) != len(sku_ids):
        return {
            "reason": "对比型号不能重复。",
            "category_id": None,
            "models": [],
            "rows": [],
            "summary": {"total": 0, "same": 0, "different": 0, "incomplete": 0, "incomparable": 0},
        }
    categories = {item.get("category_id") for item in details}
    if len(categories) != 1:
        return {
            "reason": "跨类目型号可以加入选型清单，但不进行规格对比或优劣排名。",
            "category_id": None,
            "models": [],
            "rows": [],
            "summary": {"total": 0, "same": 0, "different": 0, "incomplete": 0, "incomparable": 0},
        }

    category_id = next(iter(categories))
    attributes: dict[str, dict[str, Any]] = {}
    for item in details:
        for spec in item.get("specifications") or []:
            if spec.get("comparable"):
                attributes.setdefault(spec["id"], spec)

    sorted_attrs = sorted(
        attributes.values(),
        key=lambda a: (int(a.get("display_order", 0)), str(a.get("id", ""))),
    )

    rows: list[dict[str, Any]] = []
    counts = {"same": 0, "different": 0, "incomplete": 0, "incomparable": 0}

    for attr in sorted_attrs:
        attr_id = attr["id"]
        specs = [
            next((s for s in (item.get("specifications") or []) if s.get("id") == attr_id), None)
            for item in details
        ]
        status = "same"
        specs = [spec if spec and spec.get('evidence_status') != 'contextual' else None for spec in specs]
        if any(not s or s.get("quality") != "known" for s in specs):
            status = "incomplete"
        elif any(
            not s.get("comparable")
            or s.get("value_type") != attr.get("value_type")
            or s.get("category_id") != attr.get("category_id")
            or s.get("key") != attr.get("key")
            for s in specs
            if s
        ):
            status = "incomparable"
        else:
            if attr.get("value_type") == "number":
                sigs = [_numeric_signature(s) for s in specs if s]
                if any(sig is None for sig in sigs):
                    status = "incomparable"
                elif len({sig[0] for sig in sigs if sig}) > 1:
                    status = "incomparable"
                elif len({sig[1] for sig in sigs if sig}) > 1:
                    status = "different"
            else:
                vals = {f"{s.get('value_type')}:{s.get('value')}" for s in specs if s}
                if len(vals) > 1:
                    status = "different"

        counts[status] += 1
        rows.append(
            {
                "id": attr_id,
                "label": attr.get("label") or attr_id,
                "status": status,
                "status_label": _STATUS_LABELS[status],
                "values": [
                    {
                        "sku_id": item.get("sku_id"),
                        "model_code": item.get("model_code"),
                        "text": _spec_label(spec),
                        "quality": spec.get("quality") if spec else "unknown",
                        "source_title": spec.get("source_title") if spec else None,
                        "page_start": spec.get("page_start") if spec else None,
                        "page_end": spec.get("page_end") if spec else None,
                        "source_excerpt": spec.get("source_excerpt") if spec else None,
                        "source_url": spec.get("source_url") if spec else None,
                    }
                    for item, spec in zip(details, specs)
                ],
            }
        )

    models = [
        {
            "sku_id": item.get("sku_id"),
            "brand": item.get("brand"),
            "model_code": item.get("model_code"),
            "name": item.get("name"),
            "category_id": item.get("category_id"),
            "category_name": item.get("category_name"),
            "catalog_version": item.get("catalog_version"),
            "document_count": item.get("document_count", 0),
        }
        for item in details
    ]

    return {
        "reason": "" if rows else "这些型号没有已登记的可对齐规格，不能生成对比结论。",
        "category_id": category_id,
        "models": models,
        "rows": rows,
        "summary": {"total": len(rows), **counts},
    }


async def load_and_compare_skus(
    session,
    sku_ids: list[str],
    *,
    governance_enabled: bool = False,
    media_enabled: bool = False,
    owner_id: str = "",
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    details = []
    for sku_id in sku_ids:
        detail = await read_catalog(
            session,
            "get_sku",
            sku_id,
            governance_enabled,
            media_enabled=media_enabled, owner_id=owner_id,
        )
        details.append(detail)
    return details, compare_sku_details(details)
