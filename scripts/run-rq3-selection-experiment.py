from __future__ import annotations

import asyncio
import json
from collections import defaultdict
from pathlib import Path

from sqlalchemy import select

from zhanggui.api.app import create_app
from zhanggui.catalog.models import Category, Product, Sku
from zhanggui.catalog.selection import SelectionCondition, SelectionRequirement, rank_selection
from zhanggui.catalog.service import CatalogService

OUTPUT = Path("/tmp/rq3-selection.json")


def ndcg(ranked: list[str], relevant: list[str], k: int = 5) -> float:
    gains = [1.0 if sku in relevant else 0.0 for sku in ranked[:k]]
    dcg = sum(gain / __import__("math").log2(index + 2) for index, gain in enumerate(gains))
    ideal = sorted(gains, reverse=True)
    idcg = sum(gain / __import__("math").log2(index + 2) for index, gain in enumerate(ideal))
    return round(dcg / idcg, 4) if idcg else 0.0


async def main() -> None:
    app = create_app()
    settings = app.state.settings
    async with app.state.session_factory() as session:
        rows = list((await session.execute(
            select(Sku.id, Sku.model_code, Product.brand, Product.name, Category.name)
            .join(Product, Product.id == Sku.product_id)
            .join(Category, Category.id == Product.category_id)
            .limit(200)
        )).all())
        service = CatalogService(session, settings.catalog_media_enabled)
        details = []
        for sku_id, model_code, brand, name, category in rows:
            detail = await service.get_sku(sku_id, settings.knowledge_governance_read_enabled)
            verified = [
                spec for spec in detail.get("specifications") or []
                if spec.get("quality") == "known"
                and spec.get("evidence_status") == "verified"
                and spec.get("evidence_origin") == "published_document"
                and spec.get("value") not in (None, "")
            ]
            if len(verified) < 2:
                continue
            details.append({**detail, "sku_id": sku_id, "brand": brand, "model_code": model_code, "name": name, "category": category, "verified": verified})
            if len(details) >= 40:
                break

    by_category = defaultdict(list)
    for item in details:
        by_category[item["category"]].append(item)

    cases = []
    for category, items in list(by_category.items())[:4]:
        if len(items) < 3:
            continue
        counts = defaultdict(list)
        for item in items:
            for spec in item["verified"]:
                counts[(spec["id"], spec.get("label"), spec.get("value"), spec.get("canonical_unit"))].append(item["sku_id"])
        hard = next((key for key, skus in sorted(counts.items(), key=lambda row: -len(row[1])) if 1 < len(skus) < len(items)), None)
        prefs = [key for key, skus in sorted(counts.items(), key=lambda row: -len(row[1])) if key != hard][:2]
        if hard is None or not prefs:
            continue
        relevant = counts[hard]
        requirements = [
            SelectionRequirement(priority="required", text=f"必须具备{hard[1]}", condition=SelectionCondition(attribute_id=hard[0], operator="eq", value=hard[2], unit=hard[3])),
            *[
                SelectionRequirement(priority="preferred", text=f"希望具备{pref[1]}", condition=SelectionCondition(attribute_id=pref[0], operator="eq", value=pref[2], unit=pref[3]), weight=float(3 - index))
                for index, pref in enumerate(prefs)
            ],
        ]
        sku_ids = [item["sku_id"] for item in items[:8]]
        payload = {"category": category, "sku_ids": sku_ids, "relevant": relevant, "requirements": [item.model_dump() for item in requirements], "methods": {}}
        for method in ("equal", "weighted", "topsis"):
            result = rank_selection(requirements, items, method)
            ranked = [row["sku_id"] for row in result["items"] if row["eligible"]]
            violations = sum(1 for row in result["items"] if row["eligible"] is False and row["sku_id"] in relevant)
            unknown_as_match = sum(1 for row in result["items"] for check in row["checks"] if check["verdict"] == "unknown" and check["priority"] == "required" and row["eligible"])
            explained = sum(1 for row in result["items"] if row["checks"] and row["reason"])
            payload["methods"][method] = {
                "algorithm": result["algorithm"],
                "ranked": ranked[:5],
                "eligible_count": result["eligible_count"],
                "ndcg5": ndcg(ranked, relevant),
                "top3_hit": sum(sku in relevant for sku in ranked[:3]) / min(3, len(relevant) or 1),
                "hard_violation_rate": round(violations / max(len(result["items"]), 1), 4),
                "unknown_misclassified": unknown_as_match,
                "explanation_coverage": round(explained / max(len(result["items"]), 1), 4),
                "items": [
                    {
                        "sku_id": row["sku_id"],
                        "eligible": row["eligible"],
                        "score": row["score"],
                        "evidence_coverage": row["evidence_coverage"],
                        "reason": row["reason"],
                    }
                    for row in result["items"][:8]
                ],
            }
        cases.append(payload)

    summary = {}
    for method in ("equal", "weighted", "topsis"):
        rows = [case["methods"][method] for case in cases if method in case["methods"]]
        if not rows:
            continue
        summary[method] = {
            "cases": len(rows),
            "mean_ndcg5": round(sum(row["ndcg5"] for row in rows) / len(rows), 4),
            "mean_top3_hit": round(sum(row["top3_hit"] for row in rows) / len(rows), 4),
            "mean_hard_violation_rate": round(sum(row["hard_violation_rate"] for row in rows) / len(rows), 4),
            "mean_explanation_coverage": round(sum(row["explanation_coverage"] for row in rows) / len(rows), 4),
            "unknown_misclassified": sum(row["unknown_misclassified"] for row in rows),
        }
    report = {"schema_version": "rq3-selection.v1", "candidate_skus": len(details), "cases": cases, "summary": summary}
    OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps({"candidate_skus": len(details), "case_count": len(cases), "summary": summary}, ensure_ascii=False))


asyncio.run(main())
