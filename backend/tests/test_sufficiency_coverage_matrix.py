from zhanggui.knowledge.sufficiency import Assessment


def test_coverage_matrix_reports_supported_missing_and_conflict_facts():
    assessment = Assessment(
        status="partially_supported",
        references={"材质": [1], "重量": [], "厚度": [2]},
        conflicts=("厚度",),
    )
    rows = {row["fact"]: row for row in assessment.coverage_matrix({"材质": 2, "重量": 1, "厚度": 1})}
    assert rows["材质"]["status"] == "supported"
    assert rows["重量"]["status"] == "missing"
    assert rows["厚度"]["status"] == "conflict"
    assert assessment.weighted_coverage({"材质": 2, "重量": 1, "厚度": 1}) == 0.5
