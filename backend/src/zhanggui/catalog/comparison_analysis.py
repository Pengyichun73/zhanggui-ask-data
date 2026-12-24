from __future__ import annotations

import json
from typing import Any

from sqlalchemy import bindparam, text
from sqlalchemy.exc import SQLAlchemyError

from zhanggui.orchestration.models import build_llm


def _collect_grounded_evidence(comparison: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    differences: list[dict[str, Any]] = []
    missing_gaps: list[dict[str, Any]] = []
    citations_map: dict[str, dict[str, Any]] = {}

    for row in comparison.get("rows") or []:
        status = row.get("status")
        if status == "different":
            differences.append(
                {
                    "spec": row.get("label"),
                    "values": [
                        {"model": v.get("model_code"), "value": v.get("text")}
                        for v in (row.get("values") or [])
                    ],
                }
            )
        elif status in {"incomplete", "incomparable"}:
            missing_models = [
                v.get("model_code")
                for v in (row.get("values") or [])
                if v.get("quality") != "known" or v.get("text") == "未提供"
            ]
            missing_gaps.append(
                {
                    "spec": row.get("label"),
                    "status": row.get("status_label"),
                    "missing_models": missing_models,
                }
            )

        for v in row.get("values") or []:
            title = v.get("source_title")
            if not title:
                continue
            key = f"{v.get('model_code')}|{title}|{v.get('page_start')}|{v.get('page_end')}"
            if key not in citations_map and len(citations_map) < 12:
                citations_map[key] = {
                    "model_code": v.get("model_code"),
                    "source_title": title,
                    "page_start": v.get("page_start"),
                    "page_end": v.get("page_end"),
                    "excerpt": (v.get("source_excerpt") or "")[:240],
                }

    return differences, missing_gaps, list(citations_map.values())


def _deterministic_fallback(
    comparison: dict[str, Any],
    scenario: str,
    differences: list[dict[str, Any]],
    missing_gaps: list[dict[str, Any]],
    citations: list[dict[str, Any]],
) -> dict[str, Any]:
    model_names = [f"{m.get('brand', '')} {m.get('model_code', '')}".strip() for m in (comparison.get("models") or [])]
    summary = (
        f"针对场景「{scenario}」，已对 {', '.join(model_names)} 完成确定性规格比对："
        f"共发现 {len(differences)} 项明确差异、{len(missing_gaps)} 项资料未齐或不可直接比较项。"
        "当前返回确定性摘要，请结合下方差异项与厂商手册原页进一步核对。"
    )
    key_diffs = [
        {
            "spec": d["spec"],
            "explanation": "；".join(f"{v['model']}：{v['value']}" for v in d["values"]),
        }
        for d in differences[:6]
    ]
    gaps = [
        f"{g['spec']}（{g['status']}）" + (f"：缺失型号 {', '.join(g['missing_models'])}" if g["missing_models"] else "")
        for g in missing_gaps[:8]
    ]
    return {
        "mode": "deterministic_fallback",
        "scenario": scenario,
        "summary": summary,
        "key_differences": key_diffs,
        "missing_gaps": gaps,
        "citations": citations[:8],
        "disclaimer": "仅基于已登记的厂商规格与已发布手册证据解读；未登记参数不作推断，不构成最终采购或兼容性保证。",
    }


async def analyze_comparison(settings, comparison: dict[str, Any], scenario: str) -> dict[str, Any]:
    differences, missing_gaps, citations = _collect_grounded_evidence(comparison)
    if comparison.get("reason") or not comparison.get("rows"):
        return {
            "mode": "unavailable",
            "scenario": scenario,
            "summary": comparison.get("reason") or "当前型号缺少可对齐的规格记录，无法生成受控解读。",
            "key_differences": [],
            "missing_gaps": [],
            "citations": [],
            "disclaimer": "无对齐规格时拒绝推断，防止模型编造参数。",
        }

    prompt = (
        "你是企业可信选型分析助手。你只能严格依据输入 JSON 中的确定性规格差异(differences)、资料缺口(missing_gaps)"
        "和厂商手册引用(citations)，结合用户场景(scenario)给出客观、可溯源的选型差异解读。\n"
        "严格约束：\n"
        "1. 禁止编造任何未出现在输入中的参数值、价格或性能承诺；\n"
        "2. 凡是出现在 missing_gaps 中的参数，必须在输出的 missing_gaps 中如实提醒用户，不得猜测；\n"
        "3. 输出纯 JSON（不要 Markdown 代码块），结构必须为：\n"
        '{"summary":"2-3句针对该场景的直接对比结论","key_differences":[{"spec":"规格名","explanation":"结合该场景解释各型号差异含义"}],'
        '"missing_gaps":["明确列出缺失或不可比的参数提醒"]}'
    )
    payload = {
        "scenario": scenario,
        "models": comparison.get("models") or [],
        "differences": differences[:12],
        "missing_gaps": missing_gaps[:12],
        "citations": citations[:10],
    }

    try:
        message = await build_llm(settings).ainvoke(
            [("system", prompt), ("human", json.dumps(payload, ensure_ascii=False))]
        )
        raw_text = (getattr(message, "text", None) or getattr(message, "content", "") or "").strip()
        if raw_text.startswith("```"):
            raw_text = raw_text.strip("`").lstrip("json").strip()
        parsed = json.loads(raw_text)
        summary = str(parsed.get("summary") or "").strip()
        key_diffs = [
            {"spec": str(item.get("spec") or ""), "explanation": str(item.get("explanation") or "")}
            for item in (parsed.get("key_differences") or [])
            if isinstance(item, dict) and item.get("spec") and item.get("explanation")
        ]
        llm_gaps = [str(g).strip() for g in (parsed.get("missing_gaps") or []) if str(g).strip()]
        if not summary:
            raise ValueError("empty summary")
        return {
            "mode": "grounded_llm",
            "scenario": scenario,
            "summary": summary,
            "key_differences": key_diffs[:8],
            "missing_gaps": llm_gaps[:10],
            "citations": citations[:8],
            "disclaimer": "解读严格限定于确定性规格差异与已登记手册依据；缺失项已显式提示，不构成采购或兼容性保证。",
        }
    except Exception:
        return _deterministic_fallback(comparison, scenario, differences, missing_gaps, citations)


async def read_comparison_metrics(customer_session_factory, details: list[dict[str, Any]]) -> dict[str, Any]:
    """Read-only non-monetary operational metrics for compared SKUs from the customer/order DB."""
    base_items = [
        {
            "sku_id": item.get("sku_id"),
            "model_code": item.get("model_code"),
            "brand": item.get("brand"),
            "sample_available": False,
            "order_count": None,
            "total_quantity": None,
            "note": "暂无近 90 天经营样本",
        }
        for item in details
    ]
    if customer_session_factory is None or not details:
        return {
            "available": False,
            "window_days": 90,
            "scope_note": "仅展示非金额类脱敏汇总；当前只读订单库未连接或暂无历史样本。",
            "items": base_items,
        }

    # Build lookup map from legacy source_sku_id / model_code / sku_id -> catalog sku_id
    alias_to_sku: dict[str, str] = {}
    for item in details:
        sid = str(item.get("sku_id") or "")
        if sid:
            alias_to_sku[sid] = sid
        if item.get("model_code"):
            alias_to_sku[str(item["model_code"])] = sid
        for link in item.get("legacy_links") or []:
            src = link.get("source_sku_id")
            if src:
                alias_to_sku[str(src)] = sid

    lookup_keys = list(alias_to_sku.keys())
    if not lookup_keys:
        return {
            "available": True,
            "window_days": 90,
            "scope_note": "仅展示非金额类脱敏汇总；所选型号暂无关联历史订单样本。",
            "items": base_items,
        }

    try:
        stmt = text(
            "SELECT product_id, COUNT(DISTINCT order_id) AS order_cnt, COALESCE(SUM(quantity), 0) AS qty_sum "
            "FROM order_items "
            "WHERE product_id IN :keys "
            "GROUP BY product_id"
        ).bindparams(bindparam("keys", expanding=True))
        async with customer_session_factory() as session:
            rows = (await session.execute(stmt, {"keys": lookup_keys})).mappings().all()
        agg: dict[str, dict[str, int]] = {}
        for row in rows:
            mapped_sku = alias_to_sku.get(str(row["product_id"]))
            if not mapped_sku:
                continue
            bucket = agg.setdefault(mapped_sku, {"orders": 0, "qty": 0})
            bucket["orders"] += int(row["order_cnt"] or 0)
            bucket["qty"] += int(row["qty_sum"] or 0)
        for entry in base_items:
            stats = agg.get(str(entry["sku_id"]))
            if stats and stats["orders"] > 0:
                entry["sample_available"] = True
                entry["order_count"] = stats["orders"]
                entry["total_quantity"] = stats["qty"]
                entry["note"] = "来自只读交易库脱敏汇总（不含金额）"
        return {
            "available": True,
            "window_days": 90,
            "scope_note": "仅展示非金额类脱敏汇总（订单笔数与出货件数）；未命中记录显示为暂无样本，不补零、不推断。",
            "items": base_items,
        }
    except SQLAlchemyError:
        return {
            "available": False,
            "window_days": 90,
            "scope_note": "只读经营指标表结构暂未对齐或无样本，已安全降级为空样本展示。",
            "items": base_items,
        }
