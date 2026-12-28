from __future__ import annotations

import json
from pathlib import Path

from zhanggui.catalog.selection import SelectionCondition, SelectionRequirement, rank_selection

ROOT = Path(r"G:/代码/lang-graph-lang-chain-projects")
SPECS = ROOT / ".deploy/p38-rq2-rq3/verified-specs.json"
OUT = ROOT / ".deploy/p38-rq2-rq3/rq3-human-ranking-v3.json"
PRIVATE = ROOT / ".deploy/p38-rq2-rq3/rq3-v3-private-snapshot.json"

CASES = [
    {
        "case_id": "rq3-v3-01",
        "category": "数码",
        "need": "需要电池容量为 10100mAh 的平板。更看重 256GB 存储，其次是 8GB/12GB 内存，再次是明确标为 12GB 的内存。",
        "required": ("digital-battery", "必须电池容量为 10100mAh", "eq", "10100mAh", None, 1),
        "preferred": [
            ("digital-storage", "希望存储为 256GB", "eq", "256GB", None, 0.5),
            ("digital-memory", "希望内存为 8GB/12GB", "eq", "8GB/12GB", None, 0.4),
            ("digital-memory", "希望内存为 12GB", "eq", "12GB", None, 0.1),
        ],
        "pool": [
            "sku-huawei-matepad-pro-12-2",
            "sku-huawei-matepad-air-12",
            "sku-huawei-matepad-pro-13-2-2025",
            "sku-huawei-matepad-11-5-2026",
            "sku-huawei-matepad-11",
            "sku-huawei-matepad-mini",
        ],
    },
    {
        "case_id": "rq3-v3-02",
        "category": "显示器",
        "need": "需要刷新率为 60Hz 的显示器。更看重 27 英寸，其次亮度 350 cd/m2，再次分辨率 3840x2160。",
        "required": ("monitor-refresh-rate", "必须刷新率为 60Hz", "eq", "60.00000000", "Hz", 1),
        "preferred": [
            ("monitor-size", "希望屏幕尺寸为 27 英寸", "eq", "27.00000000", "in", 0.5),
            ("monitor-brightness", "希望亮度为 350 cd/m2", "eq", "350.00000000", "cd/m2", 0.4),
            ("monitor-resolution", "希望分辨率为 3840x2160", "eq", "3840x2160", None, 0.1),
        ],
        "pool": [
            "sku-lenovo-thinkvision-p27h-30",
            "sku-lenovo-thinkvision-t27h-30",
            "sku-dell-s2722qc",
            "sku-lenovo-thinkvision-p27u-20",
            "sku-lenovo-thinkvision-p32p-30",
            "sku-dell-ultrasharp-u2723qe",
            "sku-lenovo-thinkvision-m14",
            "sku-lenovo-thinkvision-te22-14",
        ],
    },
    {
        "case_id": "rq3-v3-03",
        "category": "路由器",
        "need": "需要内存/闪存为 1GB 的路由器。更看重三频，其次企业路由器类型，再次 2.4GHz + 5GHz 双频。",
        "required": ("routers-router_memory", "必须内存/闪存为 1GB", "eq", "1GB", None, 1),
        "preferred": [
            ("router-bands", "希望频段为 Tri Band", "eq", "Tri Band", None, 0.5),
            ("dyn-routers-product_type", "希望产品类型为企业路由器", "eq", "企业路由器", None, 0.4),
            ("dyn-routers-wifi_bands", "希望频段为 2.4GHz + 5GHz 双频", "eq", "2.4GHz + 5GHz 双频", None, 0.1),
        ],
        "pool": [
            "sku-asus-tuf-be9400",
            "sku-asus-zenwifi-pro-et12",
            "sku-asus-rt-be58u",
            "sku-huawei-ar651-x8",
            "sku-asus-rt-ac86u",
            "sku-tenda-be12-pro",
        ],
    },
]


def requirement(row: tuple) -> SelectionRequirement:
    attr_id, text, operator, value, unit, weight = row
    return SelectionRequirement(
        priority="preferred" if weight != 1 or text.startswith("希望") else "required",
        text=text,
        condition=SelectionCondition(attribute_id=attr_id, operator=operator, value=value, unit=unit),
        weight=weight,
    )


def snapshot(item: dict, attr_ids: set[str], labels: dict[str, str], units: dict[str, str | None]) -> dict:
    wanted = []
    seen = set()
    for spec in item["verified"]:
        if spec["id"] not in attr_ids or spec["id"] in seen:
            continue
        seen.add(spec["id"])
        wanted.append({
            "id": spec["id"],
            "label": spec["label"],
            "value": spec["value"],
            "unit": spec["unit"],
            "state": "verified",
            "display": format_display(spec["value"], spec["unit"]),
        })
    for attr_id in sorted(attr_ids):
        if attr_id in seen:
            continue
        wanted.append({
            "id": attr_id,
            "label": labels.get(attr_id, attr_id),
            "value": None,
            "unit": units.get(attr_id),
            "state": "unverified",
            "display": "未知",
        })
    return {
        "sku_id": item["sku_id"],
        "name": item["name"],
        "brand": item["brand"],
        "model_code": item["model_code"],
        "attributes": wanted,
    }


def format_display(value, unit=None) -> str:
    if value in (None, ""):
        return "未知"
    text = str(value)
    if text.replace(".", "", 1).isdigit() and "." in text:
        text = format(float(text), "g")
    if unit:
        return f"{text} {unit}"
    return text


def main() -> None:
    items = {row["sku_id"]: row for row in json.loads(SPECS.read_text(encoding="utf-8"))["items"]}
    public_cases = []
    private = []
    for case in CASES:
        attr_ids = {case["required"][0], *[row[0] for row in case["preferred"]]}
        missing = [sku for sku in case["pool"] if sku not in items]
        if missing:
            raise SystemExit(f"{case['case_id']} missing {missing}")
        labels = {}
        units: dict[str, str | None] = {}
        for sku in case["pool"]:
            for spec in items[sku]["verified"]:
                labels.setdefault(spec["id"], spec["label"])
                units.setdefault(spec["id"], spec["unit"])
        labels.setdefault(case["required"][0], case["required"][1])
        for row in case["preferred"]:
            labels.setdefault(row[0], row[1])
        details = []
        candidates = []
        for sku in case["pool"]:
            item = items[sku]
            candidates.append(snapshot(item, attr_ids, labels, units))
            details.append({
                **item,
                "specifications": [
                    {
                        "id": spec["id"],
                        "label": spec["label"],
                        "value": spec["value"],
                        "canonical_unit": spec["unit"],
                        "quality": "known",
                        "evidence_status": "verified",
                        "evidence_origin": "published_document",
                    }
                    for spec in item["verified"]
                ],
            })
        requirements = [
            SelectionRequirement(priority="required", text=case["required"][1],
                                 condition=SelectionCondition(attribute_id=case["required"][0], operator=case["required"][2],
                                                              value=case["required"][3], unit=case["required"][4])),
            *[
                SelectionRequirement(priority="preferred", text=row[1],
                                     condition=SelectionCondition(attribute_id=row[0], operator=row[2], value=row[3], unit=row[4]),
                                     weight=row[5])
                for row in case["preferred"]
            ],
        ]
        ranks = {}
        for method in ("equal", "weighted", "topsis"):
            result = rank_selection(requirements, details, method)
            ranks[method] = {
                "ranked": [row["sku_id"] for row in result["items"] if row["eligible"]],
                "eligible_count": result["eligible_count"],
                "scores": {row["sku_id"]: row["score"] for row in result["items"] if row["eligible"]},
            }
        if len({tuple(item["ranked"]) for item in ranks.values()}) != 3:
            raise SystemExit(f"{case['case_id']} algorithms are not fully distinct: {ranks}")
        public_cases.append({
            "case_id": case["case_id"],
            "category": case["category"],
            "requirements": [
                {
                    "priority": "required" if index == 0 else "preferred",
                    "text": row[1],
                    "attribute_id": row[0],
                    "operator": row[2],
                    "value": row[3],
                    "unit": row[4],
                    "weight": row[5],
                    "display": format_display(row[3], row[4]),
                }
                for index, row in enumerate([case["required"], *case["preferred"]])
            ],
            "candidates": candidates,
            "instruction": (
                "请只根据候选商品的属性快照排序。未知/未核验不能视为满足必选条件。"
                "1 为最符合。human_ranking 必须覆盖本题全部 sku_id 且无重复。不要寻找系统已有排序。"
            ),
            "human_ranking": [],
            "notes": "",
        })
        private.append({"case_id": case["case_id"], "need": case["need"], "system_snapshot": ranks})
    payload = {
        "schema_version": "rq3-human-ranking.v3",
        "note": "本文件不含系统排序。请填写 human_ranking 为 sku_id 数组。旧 v1/v2 三题因算法无差异已停用。",
        "cases": public_cases,
    }
    if OUT.exists() or PRIVATE.exists():
        raise SystemExit("output exists")
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    PRIVATE.write_text(json.dumps(private, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "cases": [item["case_id"] for item in public_cases],
        "candidate_counts": [len(item["candidates"]) for item in public_cases],
        "distinct_algorithms": True,
        "output": str(OUT),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
