import copy
import importlib.util
import json
from pathlib import Path

import pytest


module_spec = importlib.util.spec_from_file_location(
    "knowledge_calibration", Path(__file__).resolve().parents[2] / "scripts/prepare-knowledge-calibration.py"
)
calibration = importlib.util.module_from_spec(module_spec)
module_spec.loader.exec_module(calibration)


@pytest.fixture
def inputs():
    documents = [{"id": "doc", "revision_id": "rev", "title": "设备 TEST-1 用户手册"}]
    chunks = [{"chunk_id": "chunk", "document_id": "doc", "revision_id": "rev", "page_start": 3,
               "page_end": 4, "content": "前提：设备已通电。按输入源键选择 HDMI。"}]
    corpus = {"documents": documents, "chunks": chunks}
    corpus["snapshot_hash"] = calibration.digest(corpus)
    seeds = {"version": "test.v1", "cases": [{"id": "case", "question": "TEST-1 如何选择输入？",
             "allowed_models": ["TEST-1"], "expected_behavior": "answer_with_evidence",
             "evidence": [{"chunk_id": "chunk", "claim": "选择 HDMI", "quote": "按输入源键选择 HDMI。"}],
             "must_not": ["宣称已替用户切换"]}]}
    return seeds, corpus


def refresh_corpus_hash(corpus):
    corpus["snapshot_hash"] = calibration.digest({key: corpus[key] for key in ("documents", "chunks")})


def review_rows(dataset):
    return {"dataset_hash": dataset["dataset_hash"], "cases": [
        {"id": case["id"], "case_hash": case["case_hash"], "status": "pending"}
        for case in dataset["cases"]
    ]}


def test_exact_quote_freezes_context_and_pending_review(inputs):
    dataset = calibration.prepare(*inputs)
    assert dataset["cases"][0]["evidence"][0]["context"] == inputs[1]["chunks"][0]["content"]
    summary = calibration.review_summary(dataset, review_rows(dataset))
    assert summary["pending"] == 1
    assert summary["human_gold_ready"] is False


@pytest.mark.parametrize("field,value", [("content", "没有该引文"), ("revision_id", "wrong"),
                                         ("page_start", 0), ("page_end", 2)])
def test_wrong_quote_revision_or_pages_rejected(inputs, field, value):
    seeds, corpus = inputs
    corpus["chunks"][0][field] = value
    refresh_corpus_hash(corpus)
    with pytest.raises(ValueError):
        calibration.prepare(seeds, corpus)


def test_snapshot_tamper_rejected(inputs):
    inputs[1]["chunks"][0]["content"] += "改变"
    with pytest.raises(ValueError, match="快照指纹"):
        calibration.prepare(*inputs)


def test_wrong_model_rejected(inputs):
    inputs[0]["cases"][0]["allowed_models"] = ["TEST-2"]
    with pytest.raises(ValueError, match="型号未唯一匹配"):
        calibration.prepare(*inputs)


def test_case_tamper_rejected_even_if_dataset_hash_refreshed(inputs):
    dataset = calibration.prepare(*inputs)
    dataset["cases"][0]["question"] = "改题"
    dataset["dataset_hash"] = calibration.digest(dataset["cases"])
    with pytest.raises(ValueError, match="题目内容指纹"):
        calibration.review_summary(dataset, review_rows(dataset))


def test_approval_requires_reviewer_time_and_scope_check(inputs):
    dataset = calibration.prepare(*inputs)
    reviews = review_rows(dataset)
    reviews["cases"][0]["status"] = "approved"
    with pytest.raises(ValueError, match="真人复核者"):
        calibration.review_summary(dataset, reviews)
    reviews["cases"][0].update(reviewer="synthetic-test-fixture", reviewed_at="2026-12-15T12:00:00Z",
                               evidence_and_scope_checked=True)
    assert calibration.review_summary(dataset, reviews)["human_gold_ready"] is True


def test_stale_or_incomplete_reviews_rejected(inputs):
    dataset = calibration.prepare(*inputs)
    reviews = review_rows(dataset)
    reviews["cases"][0]["case_hash"] = "stale"
    with pytest.raises(ValueError, match="题目已变化"):
        calibration.review_summary(dataset, reviews)
    reviews["cases"] = []
    with pytest.raises(ValueError, match="不完整"):
        calibration.review_summary(dataset, reviews)


def test_absent_marker_must_not_exist_in_corpus(inputs):
    seeds, corpus = inputs
    seeds["cases"][0].update(synthetic_negative=True, question="CALIBRATION-ABSENT-TEST 数值是什么？")
    calibration.prepare(seeds, corpus)
    corpus["chunks"][0]["content"] += "CALIBRATION-ABSENT-TEST"
    refresh_corpus_hash(corpus)
    with pytest.raises(ValueError, match="合成负控"):
        calibration.prepare(seeds, corpus)


def test_existing_review_never_partially_overwritten(inputs, tmp_path):
    dataset = calibration.prepare(*inputs)
    existing = tmp_path / "reviews.json"
    existing.write_text("人工记录", encoding="utf-8")
    with pytest.raises(ValueError, match="拒绝覆盖"):
        calibration.write_review(dataset, tmp_path)
    assert existing.read_text(encoding="utf-8") == "人工记录"
    assert not (tmp_path / "dataset.json").exists()


def test_review_pack_is_readable_and_hash_bound(inputs, tmp_path):
    dataset = calibration.prepare(*inputs)
    original = copy.deepcopy(dataset)
    calibration.write_review(dataset, tmp_path)
    reviews = json.loads((tmp_path / "reviews.json").read_text(encoding="utf-8"))
    assert calibration.review_summary(dataset, reviews)["pending"] == 1
    assert "完整切片上下文" in (tmp_path / "human-review.md").read_text(encoding="utf-8")
    assert dataset == original


def test_scope_report_checks_actual_resolver_and_snapshot(inputs):
    seeds, corpus = inputs
    seeds["cases"][0]["expected_scope"] = "specific"
    dataset = calibration.prepare(seeds, corpus)
    assert calibration.check_scope(dataset, corpus)["all_passed"] is True
    seeds["cases"][0]["expected_scope"] = "missing"
    dataset = calibration.prepare(seeds, corpus)
    assert calibration.check_scope(dataset, corpus)["all_passed"] is False
    corpus["chunks"][0]["content"] += "改变"
    with pytest.raises(ValueError, match="快照指纹"):
        calibration.check_scope(dataset, corpus)
