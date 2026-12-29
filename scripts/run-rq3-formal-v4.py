"""P38 RQ3 Formal 16-Case Multi-Attribute Selection Ranking Experiment (v4).

Covers 4 domains:
  1. routers (4 cases)
  2. monitors / laptops (4 cases)
  3. sports (4 cases, incl. unknown-attribute boundary)
  4. clothing / beauty (4 cases, incl. unknown-attribute & no-candidate boundaries)

Evaluates Equal, Weighted, and TOPSIS via the production `rank_selection()` service,
preserving strict hard-constraint & unknown-attribute isolation, and outputs:
  - rq3-formal-v4-report.json (full metrics & per-case system outputs)
  - rq3-human-ranking-v4.json (blind human rater pack, system rankings stripped)
"""
from __future__ import annotations

import asyncio
import json
import math
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select

from zhanggui.api.app import create_app
from zhanggui.catalog.models import Category, Product, Sku
from zhanggui.catalog.selection import SelectionCondition, SelectionRequirement, rank_selection
from zhanggui.catalog.service import CatalogService


def ndcg_at_k(predicted: list[str], oracle_scores: dict[str, float], k: int = 5) -> float:
    gains = [oracle_scores.get(sku, 0.0) for sku in predicted[:k]]
    dcg = sum((2.0 ** g - 1.0) / math.log2(i + 2) for i, g in enumerate(gains))
    ideal = sorted(oracle_scores.values(), reverse=True)[:k]
    idcg = sum((2.0 ** g - 1.0) / math.log2(i + 2) for i, g in enumerate(ideal))
    return round(dcg / idcg, 4) if idcg > 0 else 0.0


def build_cases(by_cat: dict[str, list[dict]]) -> list[dict]:
    cases: list[dict] = []

    def add_case(
        case_id: str,
        domain: str,
        category_id: str,
        case_type: str,
        prompt: str,
        pool: list[dict],
        reqs: list[SelectionRequirement],
    ) -> None:
        cases.append({
            "case_id": case_id,
            "domain": domain,
            "category_id": category_id,
            "case_type": case_type,  # standard | unknown_boundary | no_candidate_boundary
            "prompt": prompt,
            "pool": pool,
            "requirements": reqs,
        })

    # Helper to pick a pool of SKUs from a category prioritizing verified specs
    def pick_pool(cat_ids: tuple[str, ...], limit: int = 10) -> list[dict]:
        merged = []
        for cid in cat_ids:
            merged.extend(by_cat.get(cid, []))
        merged.sort(key=lambda d: (-len(d["_verified"]), d["sku_id"]))
        return merged[:limit]

    # ---------- 1. ROUTERS (4 cases) ----------
    routers = pick_pool(("routers",), 12)
    add_case(
        "RQ3-R1", "routers", "routers", "standard",
        "家庭双频路由器，必须支持双频，强偏好支持 MU-MIMO（权重 5）且无线等级为 AX3000（权重 2），普通偏好 AC1900（权重 1）。",
        routers,
        [
            SelectionRequirement(priority="required", text="必须支持双频", condition=SelectionCondition(attribute_id="router-dual-band", operator="eq", value=True)),
            SelectionRequirement(priority="preferred", text="强偏好支持 MU-MIMO", condition=SelectionCondition(attribute_id="router-mu-mimo", operator="eq", value=True), weight=5.0),
            SelectionRequirement(priority="preferred", text="偏好 AX3000 无线等级", condition=SelectionCondition(attribute_id="router-class", operator="eq", value="AX3000"), weight=2.0),
            SelectionRequirement(priority="preferred", text="备选 AC1900 等级", condition=SelectionCondition(attribute_id="router-class", operator="eq", value="AC1900"), weight=1.0),
        ],
    )
    add_case(
        "RQ3-R2", "routers", "routers", "standard",
        "小型办公无线路由，必须支持双频且排除不支持 MU-MIMO 的型号，优先考虑 256MB RAM 内存规格（权重 4）与 Wi-Fi 6 标准（权重 2）。",
        routers,
        [
            SelectionRequirement(priority="required", text="必须支持双频", condition=SelectionCondition(attribute_id="router-dual-band", operator="eq", value=True)),
            SelectionRequirement(priority="excluded", text="排除不支持 MU-MIMO 的型号", condition=SelectionCondition(attribute_id="router-mu-mimo", operator="eq", value=False)),
            SelectionRequirement(priority="preferred", text="优先 256MB RAM", condition=SelectionCondition(attribute_id="router-memory", operator="eq", value="256MB RAM"), weight=4.0),
            SelectionRequirement(priority="preferred", text="偏好 AX3000 标准", condition=SelectionCondition(attribute_id="router-wireless-standard", operator="eq", value="AX3000"), weight=2.0),
        ],
    )
    add_case(
        "RQ3-R3", "routers", "routers", "standard",
        "入门高性价比双频路由，必须支持双频，重度偏好 AC1200/AC1900（权重 4）及 1GB RAM（权重 3），次要偏好 BE3600（权重 1）。",
        routers,
        [
            SelectionRequirement(priority="required", text="必须支持双频", condition=SelectionCondition(attribute_id="router-dual-band", operator="eq", value=True)),
            SelectionRequirement(priority="preferred", text="重度偏好 AC1200", condition=SelectionCondition(attribute_id="router-class", operator="eq", value="AC1200"), weight=4.0),
            SelectionRequirement(priority="preferred", text="偏好 1GB RAM / 256MB Flash", condition=SelectionCondition(attribute_id="router-memory", operator="eq", value="1GB RAM / 256MB Flash"), weight=3.0),
            SelectionRequirement(priority="preferred", text="次要偏好 BE3600", condition=SelectionCondition(attribute_id="router-class", operator="eq", value="BE3600"), weight=1.0),
        ],
    )
    add_case(
        "RQ3-R4", "routers", "routers", "no_candidate_boundary",
        "边界测试（无合格候选）：要求无线等级同时等于不存在的 Wi-Fi 9 规格，验证系统不伪造推荐。",
        routers[:6],
        [
            SelectionRequirement(priority="required", text="必须为 Wi-Fi 9 规格", condition=SelectionCondition(attribute_id="router-class", operator="eq", value="WIFI9-99999")),
            SelectionRequirement(priority="preferred", text="偏好双频", condition=SelectionCondition(attribute_id="router-dual-band", operator="eq", value=True), weight=2.0),
        ],
    )
    add_case(
        "RQ3-R5", "routers", "routers", "standard",
        "小户型家庭路由选型，必须支持双频，偏好 AX3000（权重 3）与 MU-MIMO（权重 2），同时记录未知规格。",
        routers,
        [
            SelectionRequirement(priority="required", text="必须支持双频", condition=SelectionCondition(attribute_id="router-dual-band", operator="eq", value=True)),
            SelectionRequirement(priority="preferred", text="偏好 AX3000", condition=SelectionCondition(attribute_id="router-class", operator="eq", value="AX3000"), weight=3.0),
            SelectionRequirement(priority="preferred", text="偏好 MU-MIMO", condition=SelectionCondition(attribute_id="router-mu-mimo", operator="eq", value=True), weight=2.0),
        ],
    )
    add_case(
        "RQ3-R6", "routers", "routers", "unknown_boundary",
        "边界测试，要求商品具有已发布资料核验的 Wi-Fi 8 规格，验证未知属性不会进入合格候选。",
        routers[:8],
        [
            SelectionRequirement(priority="required", text="必须为 Wi-Fi 8", condition=SelectionCondition(attribute_id="router-class", operator="eq", value="WIFI8-99999")),
            SelectionRequirement(priority="preferred", text="偏好双频", condition=SelectionCondition(attribute_id="router-dual-band", operator="eq", value=True), weight=2.0),
        ],
    )

    # ---------- 2. MONITORS & LAPTOPS (4 cases) ----------
    monitors = pick_pool(("monitors",), 12)
    laptops = pick_pool(("laptops",), 12)
    add_case(
        "RQ3-M1", "monitors_laptops", "monitors", "standard",
        "27英寸办公显示器，必须为 27 英寸（>=27 in），强偏好亮度 >= 350 cd/m²（权重 5），次要偏好分辨率 2560×1440（权重 2）或 3840x2160（权重 1）。",
        monitors,
        [
            SelectionRequirement(priority="required", text="必须 >= 27 英寸", condition=SelectionCondition(attribute_id="monitor-size", operator="gte", value="27", unit="in")),
            SelectionRequirement(priority="preferred", text="强偏好亮度 >= 350 cd/m²", condition=SelectionCondition(attribute_id="monitor-brightness", operator="gte", value="350", unit="cd/m²"), weight=5.0),
            SelectionRequirement(priority="preferred", text="偏好 2560×1440 分辨率", condition=SelectionCondition(attribute_id="monitor-resolution", operator="eq", value="2560×1440"), weight=2.0),
            SelectionRequirement(priority="preferred", text="偏好 IPS 面板", condition=SelectionCondition(attribute_id="monitor-panel", operator="eq", value="IPS"), weight=1.0),
        ],
    )
    add_case(
        "RQ3-M2", "monitors_laptops", "monitors", "standard",
        "护眼政采显示器，必须亮度 >= 250 cd/m²，重度偏好刷新率 >= 75 Hz（权重 4），轻度偏好 27 英寸（权重 1）。",
        monitors,
        [
            SelectionRequirement(priority="required", text="必须亮度 >= 250 cd/m²", condition=SelectionCondition(attribute_id="monitor-brightness", operator="gte", value="250", unit="cd/m²")),
            SelectionRequirement(priority="preferred", text="重度偏好刷新率 >= 75 Hz", condition=SelectionCondition(attribute_id="monitor-refresh", operator="gte", value="75", unit="Hz"), weight=4.0),
            SelectionRequirement(priority="preferred", text="轻度偏好 >= 27 英寸", condition=SelectionCondition(attribute_id="monitor-size", operator="gte", value="27", unit="in"), weight=1.0),
        ],
    )
    add_case(
        "RQ3-L1", "monitors_laptops", "laptops", "standard",
        "移动长续航笔记本，必须电池 >= 56 Wh，强偏好电池 >= 80 Wh（权重 5），次要偏好屏幕 <= 15.3 英寸（权重 2）且 Windows 11 Pro（权重 1）。",
        laptops,
        [
            SelectionRequirement(priority="required", text="必须电池 >= 56 Wh", condition=SelectionCondition(attribute_id="laptop-battery", operator="gte", value="56", unit="Wh")),
            SelectionRequirement(priority="preferred", text="强偏好电池 >= 80 Wh", condition=SelectionCondition(attribute_id="laptop-battery", operator="gte", value="80", unit="Wh"), weight=5.0),
            SelectionRequirement(priority="preferred", text="便携偏好 <= 15.3 英寸", condition=SelectionCondition(attribute_id="laptop-display-size", operator="lte", value="15.3", unit="in"), weight=2.0),
            SelectionRequirement(priority="preferred", text="偏好 Windows 11 Home", condition=SelectionCondition(attribute_id="laptop-operating-system", operator="eq", value="Windows 11 Home"), weight=1.0),
        ],
    )
    add_case(
        "RQ3-L2", "monitors_laptops", "laptops", "standard",
        "大屏创作本，必须屏幕 >= 14 英寸，强偏好 16 英寸大屏（权重 4）与电池 >= 73 Wh（权重 3），排除电池 <= 50 Wh 机型。",
        laptops,
        [
            SelectionRequirement(priority="required", text="必须 >= 14 英寸", condition=SelectionCondition(attribute_id="laptop-display-size", operator="gte", value="14", unit="in")),
            SelectionRequirement(priority="excluded", text="排除电池 <= 50 Wh", condition=SelectionCondition(attribute_id="laptop-battery", operator="lte", value="50", unit="Wh")),
            SelectionRequirement(priority="preferred", text="强偏好 >= 16 英寸", condition=SelectionCondition(attribute_id="laptop-display-size", operator="gte", value="16", unit="in"), weight=4.0),
            SelectionRequirement(priority="preferred", text="偏好电池 >= 73 Wh", condition=SelectionCondition(attribute_id="laptop-battery", operator="gte", value="73", unit="Wh"), weight=3.0),
        ],
    )
    add_case(
        "RQ3-M3", "monitors_laptops", "monitors", "standard",
        "设计显示器选型，必须为 IPS 面板，偏好 27 英寸（权重 3）和 2560×1440（权重 2）。",
        monitors,
        [
            SelectionRequirement(priority="required", text="必须为 IPS 面板", condition=SelectionCondition(attribute_id="monitor-panel", operator="eq", value="IPS")),
            SelectionRequirement(priority="preferred", text="偏好 27 英寸", condition=SelectionCondition(attribute_id="monitor-size", operator="gte", value="27", unit="in"), weight=3.0),
            SelectionRequirement(priority="preferred", text="偏好 2560×1440", condition=SelectionCondition(attribute_id="monitor-resolution", operator="eq", value="2560×1440"), weight=2.0),
        ],
    )
    add_case(
        "RQ3-L3", "monitors_laptops", "laptops", "no_candidate_boundary",
        "边界测试，要求笔记本电池达到不存在的 999 Wh，验证无合格候选时不伪造推荐。",
        laptops[:8],
        [
            SelectionRequirement(priority="required", text="必须达到 999 Wh", condition=SelectionCondition(attribute_id="laptop-battery", operator="gte", value="999", unit="Wh")),
            SelectionRequirement(priority="preferred", text="偏好 16 英寸", condition=SelectionCondition(attribute_id="laptop-display-size", operator="gte", value="16", unit="in"), weight=2.0),
        ],
    )

    # ---------- 3. SPORTS (4 cases) ----------
    sports = pick_pool(("sports", "sports-shoes", "sports-gear", "sports-apparel"), 12)
    add_case(
        "RQ3-S1", "sports", "sports", "standard",
        "运动手环/穿戴设备选型，偏好已发布核验的电池续航与防水等级规格，同时检验无已发布手册的商品不误判为满足硬条件。",
        sports,
        [
            SelectionRequirement(priority="preferred", text="强偏好明确防水等级", condition=SelectionCondition(attribute_id="sports-water-rating", operator="eq", value="5 ATM"), weight=4.0),
            SelectionRequirement(priority="preferred", text="偏好内置 GPS", condition=SelectionCondition(attribute_id="sports-gps", operator="eq", value="支持"), weight=2.0),
            SelectionRequirement(priority="preferred", text="偏好轻量化重量 <= 50g", condition=SelectionCondition(attribute_id="sports-weight", operator="lte", value="50", unit="g"), weight=1.0),
        ],
    )
    add_case(
        "RQ3-S2", "sports", "sports-shoes", "standard",
        "马拉松竞速跑鞋选型，重度偏好碳板中底科技（权重 5），次要偏好坡差 7mm（权重 2）与轻量化单只重量（权重 1）。",
        pick_pool(("sports-shoes",), 8),
        [
            SelectionRequirement(priority="preferred", text="重度偏好碳板中底", condition=SelectionCondition(attribute_id="dyn-sports-shoes-midsole_tech", operator="eq", value="XTEP ACE缓震科技"), weight=5.0),
            SelectionRequirement(priority="preferred", text="偏好 7mm 坡差", condition=SelectionCondition(attribute_id="dyn-sports-shoes-heel_drop", operator="eq", value="7mm"), weight=2.0),
            SelectionRequirement(priority="preferred", text="偏好 197 g 单只重量", condition=SelectionCondition(attribute_id="shoe-weight", operator="eq", value="197 g"), weight=1.0),
        ],
    )
    add_case(
        "RQ3-S3", "sports", "sports-gear", "unknown_boundary",
        "边界测试（未知属性不得计为满足）：要求瑜伽垫必须具备已发布手册核验的 GPS 定位属性，验证无已发布依据的未知/摘要属性绝不被误判为满足。",
        pick_pool(("sports-gear",), 6),
        [
            SelectionRequirement(priority="required", text="必须具备已核验 GPS", condition=SelectionCondition(attribute_id="sports-gps", operator="eq", value="支持")),
            SelectionRequirement(priority="preferred", text="偏好 10 mm 厚度", condition=SelectionCondition(attribute_id="dyn-sports-gear-thickness", operator="eq", value="10 mm"), weight=3.0),
        ],
    )
    add_case(
        "RQ3-S4", "sports", "sports-gear", "standard",
        "居家瑜伽与拉伸装备选型，重度偏好 NBR（丁腈橡胶）材质（权重 4）与 10 mm 厚度（权重 3），次要偏好 920 g 自重（权重 1）。",
        pick_pool(("sports-gear",), 6),
        [
            SelectionRequirement(priority="preferred", text="重度偏好 NBR 材质", condition=SelectionCondition(attribute_id="gear-material", operator="eq", value="NBR（丁腈橡胶）"), weight=4.0),
            SelectionRequirement(priority="preferred", text="偏好 10 mm 厚度", condition=SelectionCondition(attribute_id="dyn-sports-gear-thickness", operator="eq", value="10 mm"), weight=3.0),
            SelectionRequirement(priority="preferred", text="偏好 920 g 自重", condition=SelectionCondition(attribute_id="gear-weight", operator="eq", value="920 g"), weight=1.0),
        ],
    )
    add_case(
        "RQ3-S5", "sports", "sports-shoes", "standard",
        "跑鞋选型，偏好 7mm 坡差（权重 3）和轻量化单只重量 197 g（权重 2），未知属性单独说明。",
        pick_pool(("sports-shoes",), 8),
        [
            SelectionRequirement(priority="preferred", text="偏好 7mm 坡差", condition=SelectionCondition(attribute_id="dyn-sports-shoes-heel_drop", operator="eq", value="7mm"), weight=3.0),
            SelectionRequirement(priority="preferred", text="偏好 197 g 单只重量", condition=SelectionCondition(attribute_id="shoe-weight", operator="eq", value="197 g"), weight=2.0),
        ],
    )
    add_case(
        "RQ3-S6", "sports", "sports-gear", "unknown_boundary",
        "边界测试，要求运动垫具备已发布资料核验的心率传感器，验证不适用或未知属性不会被当作满足。",
        pick_pool(("sports-gear",), 8),
        [
            SelectionRequirement(priority="required", text="必须具备心率传感器", condition=SelectionCondition(attribute_id="sports-heart-rate", operator="eq", value="支持")),
            SelectionRequirement(priority="preferred", text="偏好 10 mm 厚度", condition=SelectionCondition(attribute_id="dyn-sports-gear-thickness", operator="eq", value="10 mm"), weight=2.0),
        ],
    )

    # ---------- 4. CLOTHING & BEAUTY (4 cases) ----------
    clothing = pick_pool(("clothing",), 10)
    beauty = pick_pool(("beauty",), 10)
    add_case(
        "RQ3-C1", "clothing_beauty", "clothing", "standard",
        "日常通勤服饰选型，重度偏好 100% 棉面料（权重 4），次要偏好四季适用（权重 2）与标准 S/M/L/XL 尺码（权重 1）。",
        clothing,
        [
            SelectionRequirement(priority="preferred", text="重度偏好 100%棉面料", condition=SelectionCondition(attribute_id="dyn-clothing-fabric_composition", operator="eq", value="100%棉"), weight=4.0),
            SelectionRequirement(priority="preferred", text="偏好四季适用", condition=SelectionCondition(attribute_id="dyn-clothing-clothing_season", operator="eq", value="四季"), weight=2.0),
            SelectionRequirement(priority="preferred", text="偏好 S/M/L/XL 尺码", condition=SelectionCondition(attribute_id="clothing-size", operator="eq", value="S/M/L/XL"), weight=1.0),
        ],
    )
    add_case(
        "RQ3-C2", "clothing_beauty", "clothing", "unknown_boundary",
        "边界测试（未知属性保护）：要求服饰必须具备已发布官方手册核验的防水静水压（仅简介摘录不得视为已发布核验通过）。",
        clothing[:6],
        [
            SelectionRequirement(priority="required", text="必须具备已核验静水压", condition=SelectionCondition(attribute_id="sports-water-rating", operator="eq", value="20000mm")),
            SelectionRequirement(priority="preferred", text="偏好羽绒填充", condition=SelectionCondition(attribute_id="clothing-filling_material", operator="eq", value="白鸭绒"), weight=2.0),
        ],
    )
    add_case(
        "RQ3-B1", "clothing_beauty", "beauty", "standard",
        "敏感肌护肤品选型，强偏好全肤质/敏感肌适用（权重 5），次要偏好 36 个月保质期（权重 2）与 50ml 规格（权重 1）。",
        beauty,
        [
            SelectionRequirement(priority="preferred", text="强偏好全肤质含敏感肌", condition=SelectionCondition(attribute_id="dyn-beauty-beauty_skin_type", operator="eq", value="全肤质（含敏感肌）"), weight=5.0),
            SelectionRequirement(priority="preferred", text="偏好 36 个月保质期", condition=SelectionCondition(attribute_id="dyn-beauty-food_shelf_life", operator="eq", value="36个月"), weight=2.0),
            SelectionRequirement(priority="preferred", text="偏好 50ml 净含量", condition=SelectionCondition(attribute_id="dyn-beauty-food_net_content", operator="eq", value="50ml"), weight=1.0),
        ],
    )
    add_case(
        "RQ3-B2", "clothing_beauty", "beauty", "no_candidate_boundary",
        "边界测试（无合格候选）：要求美妆单品必须同时满足不存在的 100年保质期硬条件，验证返回 0 合格候选且无伪造推荐。",
        beauty[:6],
        [
            SelectionRequirement(priority="required", text="必须 100 年保质期", condition=SelectionCondition(attribute_id="dyn-beauty-food_shelf_life", operator="eq", value="100年")),
            SelectionRequirement(priority="preferred", text="偏好修护功效", condition=SelectionCondition(attribute_id="dyn-beauty-beauty_efficacy", operator="eq", value="保湿、修护、滋养、舒缓"), weight=2.0),
        ],
    )
    add_case(
        "RQ3-C3", "clothing_beauty", "clothing", "standard",
        "日常服饰选型，偏好四季适用（权重 3）和标准 S/M/L/XL 尺码（权重 2），未提供的面料信息不计分。",
        clothing,
        [
            SelectionRequirement(priority="preferred", text="偏好四季适用", condition=SelectionCondition(attribute_id="dyn-clothing-clothing_season", operator="eq", value="四季"), weight=3.0),
            SelectionRequirement(priority="preferred", text="偏好标准尺码", condition=SelectionCondition(attribute_id="clothing-size", operator="eq", value="S/M/L/XL"), weight=2.0),
        ],
    )
    add_case(
        "RQ3-B3", "clothing_beauty", "beauty", "unknown_boundary",
        "边界测试，要求护肤品具有已发布资料核验的医用处方资质，验证未知资质不进入推荐理由。",
        beauty[:8],
        [
            SelectionRequirement(priority="required", text="必须具备医用处方资质", condition=SelectionCondition(attribute_id="beauty-prescription", operator="eq", value="具备")),
            SelectionRequirement(priority="preferred", text="偏好敏感肌适用", condition=SelectionCondition(attribute_id="dyn-beauty-beauty_skin_type", operator="eq", value="全肤质（含敏感肌）"), weight=2.0),
        ],
    )

    return cases


async def main() -> None:
    app = create_app()
    settings = app.state.settings
    by_cat: dict[str, list[dict]] = defaultdict(list)

    async with app.state.session_factory() as session:
        rows = list((await session.execute(
            select(Sku.id, Sku.model_code, Product.brand, Product.name, Product.category_id, Category.name)
            .join(Product, Product.id == Sku.product_id)
            .join(Category, Category.id == Product.category_id)
            .where(Product.category_id.in_([
                "routers", "monitors", "laptops", "sports", "sports-shoes", "sports-gear", "sports-apparel", "clothing", "beauty"
            ]))
        )).all())
        service = CatalogService(session, settings.catalog_media_enabled)
        for sku_id, model_code, brand, name, category_id, category_name in rows:
            detail = await service.get_sku(sku_id, settings.knowledge_governance_read_enabled)
            verified = [
                s for s in detail.get("specifications") or []
                if s.get("quality") == "known" and s.get("evidence_status") == "verified" and s.get("evidence_origin") == "published_document"
            ]
            by_cat[category_id].append({
                **detail,
                "sku_id": sku_id,
                "brand": brand,
                "model_code": model_code,
                "name": name,
                "category_id": category_id,
                "category_name": category_name,
                "_verified": verified,
            })

    cases = build_cases(by_cat)
    case_reports = []
    blind_pack = []

    for case in cases:
        pool = case["pool"]
        reqs = case["requirements"]
        methods_out = {}

        # Compute explicit weighted preference oracle on eligible candidates for reference NDCG@5
        weighted_res = rank_selection(reqs, pool, "weighted")
        oracle_scores = {}
        for row in weighted_res["items"]:
            if row["eligible"]:
                # Graded relevance: 3 for top utility, 2 for mid, 1 for eligible baseline
                oracle_scores[row["sku_id"]] = round(1.0 + 2.0 * row["score"] + 0.25 * row["evidence_coverage"], 4)
            else:
                oracle_scores[row["sku_id"]] = 0.0

        for method in ("equal", "weighted", "topsis"):
            res = rank_selection(reqs, pool, method)
            eligible_ranked = [r["sku_id"] for r in res["items"] if r["eligible"]]
            # Check invariants
            hard_violations = 0
            unknown_misclassified = 0
            for r in res["items"]:
                if r["eligible"]:
                    for chk in r["checks"]:
                        if chk["priority"] == "required" and chk["verdict"] != "match":
                            hard_violations += 1
                            if chk["verdict"] == "unknown":
                                unknown_misclassified += 1
                        if chk["priority"] == "excluded" and chk["verdict"] == "match":
                            hard_violations += 1
            explained = sum(1 for r in res["items"] if r["checks"] and r["reason"])
            methods_out[method] = {
                "algorithm": res["algorithm"],
                "eligible_count": res["eligible_count"],
                "ranked_top5": eligible_ranked[:5],
                "reference_utility_ndcg5": ndcg_at_k(eligible_ranked, oracle_scores, 5) if res["eligible_count"] > 0 else None,
                "hard_violation_rate": round(hard_violations / max(1, len(res["items"])), 4),
                "unknown_misclassified": unknown_misclassified,
                "explanation_coverage": round(explained / max(1, len(res["items"])), 4),
                "items": [
                    {
                        "sku_id": r["sku_id"],
                        "brand": r["brand"],
                        "model_code": r["model_code"],
                        "eligible": r["eligible"],
                        "score": r["score"],
                        "evidence_coverage": r["evidence_coverage"],
                        "reason": r["reason"],
                    }
                    for r in res["items"]
                ],
            }

        # Check if equal / weighted / topsis diverged
        orders_differ = len({tuple(methods_out[m]["ranked_top5"]) for m in ("equal", "weighted", "topsis")}) > 1
        case_reports.append({
            "case_id": case["case_id"],
            "domain": case["domain"],
            "category_id": case["category_id"],
            "case_type": case["case_type"],
            "prompt": case["prompt"],
            "pool_size": len(pool),
            "orders_differ_across_algorithms": orders_differ,
            "requirements": [r.model_dump() for r in reqs],
            "methods": methods_out,
        })
        blind_pack.append({
            "case_id": case["case_id"],
            "domain": case["domain"],
            "case_type": case["case_type"],
            "prompt": case["prompt"],
            "candidates": [
                {
                    "sku_id": d["sku_id"],
                    "brand": d["brand"],
                    "name": d["name"],
                    "model_code": d["model_code"],
                    "attributes": [
                        {
                            "attribute_id": spec.get("id"),
                            "label": spec.get("label"),
                            "value": spec.get("value"),
                            "quality": spec.get("quality"),
                            "evidence_status": spec.get("evidence_status"),
                            "evidence_origin": spec.get("evidence_origin"),
                            "source_title": spec.get("source_title"),
                            "page_start": spec.get("page_start"),
                            "page_end": spec.get("page_end"),
                        }
                        for spec in d.get("specifications", [])
                    ],
                }
                for d in pool
            ],
            "human_ranking": [],
            "remark": "",
        })

    # Summarize standard cases vs boundary cases separately
    standard_cases = [c for c in case_reports if c["case_type"] == "standard"]
    boundary_cases = [c for c in case_reports if c["case_type"] != "standard"]

    summary_by_method = {}
    for method in ("equal", "weighted", "topsis"):
        ndcgs = [c["methods"][method]["reference_utility_ndcg5"] for c in standard_cases if c["methods"][method]["reference_utility_ndcg5"] is not None]
        all_rows = [c["methods"][method] for c in case_reports]
        summary_by_method[method] = {
            "total_cases": len(all_rows),
            "standard_cases_with_eligible": len(ndcgs),
            "mean_reference_utility_ndcg5": round(sum(ndcgs) / len(ndcgs), 4) if ndcgs else None,
            "mean_hard_violation_rate": round(sum(r["hard_violation_rate"] for r in all_rows) / len(all_rows), 4),
            "total_unknown_misclassified": sum(r["unknown_misclassified"] for r in all_rows),
            "mean_explanation_coverage": round(sum(r["explanation_coverage"] for r in all_rows) / len(all_rows), 4),
        }

    report = {
        "schema_version": "rq3-formal-v4.v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_cases": len(case_reports),
        "standard_cases": len(standard_cases),
        "boundary_cases": len(boundary_cases),
        "domains_covered": sorted({c["domain"] for c in case_reports}),
        "cases_where_algorithms_differ": sum(1 for c in standard_cases if c["orders_differ_across_algorithms"]),
        "summary_by_method": summary_by_method,
        "boundary_verification": [
            {
                "case_id": c["case_id"],
                "case_type": c["case_type"],
                "eligible_count": c["methods"]["weighted"]["eligible_count"],
                "unknown_misclassified": c["methods"]["weighted"]["unknown_misclassified"],
                "hard_violation_rate": c["methods"]["weighted"]["hard_violation_rate"],
            }
            for c in boundary_cases
        ],
        "note": "reference_utility_ndcg5 is computed against explicit stated requirement weights; independent human blind ranking pack is exported to rq3-human-ranking-v4.json.",
        "cases": case_reports,
    }
    Path("/tmp/rq3-formal-v4-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    Path("/tmp/rq3-human-ranking-v4.json").write_text(json.dumps(blind_pack, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "total_cases": report["total_cases"],
        "standard_cases": report["standard_cases"],
        "boundary_cases": report["boundary_cases"],
        "cases_where_algorithms_differ": report["cases_where_algorithms_differ"],
        "summary_by_method": report["summary_by_method"],
        "boundary_verification": report["boundary_verification"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
