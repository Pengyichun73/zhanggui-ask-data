from zhanggui.catalog.selection import SelectionCondition, SelectionRequirement, rank_selection


def spec(attribute_id, value, *, origin="published_document", status="verified", unit=None, label="参数"):
    return {
        "id": attribute_id,
        "label": label,
        "value": value,
        "canonical_unit": unit,
        "quality": "known",
        "evidence_origin": origin,
        "evidence_status": status,
        "source_title": "公开规格书",
        "page_start": 2,
    }


def requirement(priority, attribute_id, value, *, operator="eq", unit=None, weight=1):
    return SelectionRequirement(
        priority=priority,
        text=f"{attribute_id} 条件",
        condition=SelectionCondition(attribute_id=attribute_id, operator=operator, value=value, unit=unit),
        weight=weight,
    )


def test_unknown_published_evidence_does_not_satisfy_required_condition():
    result = rank_selection(
        [requirement("required", "dual_band", True)],
        [{"sku_id": "sku-a", "brand": "A", "model_code": "A1",
          "specifications": [spec("dual_band", True, origin="description_excerpt")] }],
        "weighted",
    )
    assert result["items"][0]["eligible"] is False
    assert result["items"][0]["checks"][0]["verdict"] == "unknown"


def test_rank_returns_explanation_and_stable_order():
    requirements = [
        requirement("required", "dual_band", True),
        requirement("preferred", "ports", "4", weight=2),
    ]
    details = [
        {"sku_id": "sku-b", "brand": "B", "model_code": "B1",
         "specifications": [spec("dual_band", True), spec("ports", "4")]},
        {"sku_id": "sku-a", "brand": "A", "model_code": "A1",
         "specifications": [spec("dual_band", True), spec("ports", "4")]},
    ]
    result = rank_selection(requirements, details, "weighted")
    assert [item["sku_id"] for item in result["items"]] == ["sku-a", "sku-b"]
    assert result["items"][0]["score"] == 1
    assert result["items"][0]["evidence_coverage"] == 1
    assert result["items"][0]["checks"][1]["evidence"]["source_title"] == "公开规格书"


def test_excluded_match_removes_candidate_but_unknown_is_explained():
    result = rank_selection(
        [requirement("excluded", "color", "red"), requirement("preferred", "weight", "1", operator="lte", unit="kg")],
        [{"sku_id": "sku-a", "brand": "A", "model_code": "A1",
          "specifications": [spec("color", "red"), spec("weight", None, origin="unknown", status="missing", unit="kg")] }],
        "equal",
    )
    assert result["items"][0]["eligible"] is False
    assert result["items"][0]["checks"][1]["verdict"] == "unknown"


def test_topsis_produces_distance_based_score():
    requirements = [requirement("preferred", "ports", "4", weight=2)]
    result = rank_selection(requirements, [
        {"sku_id": "sku-a", "specifications": [spec("ports", "4")]},
        {"sku_id": "sku-b", "specifications": [spec("ports", "2")]},
    ], "topsis")
    assert result["items"][0]["sku_id"] == "sku-a"
    assert result["items"][0]["score"] == 1
    assert result["items"][1]["score"] == 0

def test_topsis_ignores_ineligible_candidates_when_computing_ideal():
    requirements = [
        requirement("required", "dual_band", True),
        requirement("preferred", "ports", "8", weight=1),
    ]
    result = rank_selection(requirements, [
        {"sku_id": "sku-bad", "specifications": [spec("dual_band", False), spec("ports", "8")]},
        {"sku_id": "sku-ok", "specifications": [spec("dual_band", True), spec("ports", "4")]},
    ], "topsis")
    assert [item["sku_id"] for item in result["items"]] == ["sku-ok", "sku-bad"]
    assert result["items"][0]["eligible"] is True
    assert result["items"][1]["eligible"] is False
    assert result["items"][1]["score"] == 0
