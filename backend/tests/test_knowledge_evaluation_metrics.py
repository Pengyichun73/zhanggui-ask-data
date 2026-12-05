import importlib.util
from pathlib import Path

import pytest


script = Path(__file__).resolve().parents[2] / "scripts/evaluate-knowledge.py"
spec = importlib.util.spec_from_file_location("knowledge_evaluation", script)
evaluation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evaluation)


def test_empty_citations_are_not_counted_as_valid_grounding():
    result = evaluation.code_scores({"kind": "answerable", "gold_chunk_id": "gold", "document_id": "doc"},
                                    "不知道", [], [], {})
    assert result["citation_id_valid"] is None
    assert result["inline_reference_valid"] is None
    assert result["gold_context_hit"] is False
    assert result["gold_reciprocal_rank"] == 0


def test_citation_syntax_does_not_create_evidence_hit():
    result = evaluation.code_scores({"kind": "answerable", "gold_chunk_id": "gold", "document_id": "doc"},
                                    "回答[2]", [{"id": "other"}], ["gold"], {"other": {"document_id": "other-doc"}})
    assert result["gold_candidate_hit"] is True
    assert result["gold_context_hit"] is False
    assert result["inline_reference_valid"] is False
    assert result["target_document_hit"] is False


def test_evidence_rank_is_measured_in_final_context():
    result = evaluation.code_scores({"kind": "answerable", "gold_chunk_id": "gold", "document_id": "doc"},
                                    "回答[2]", [{"id": "other"}, {"id": "gold"}], ["gold"],
                                    {"other": {"document_id": "other-doc"}, "gold": {"document_id": "doc"}})
    assert result["gold_reciprocal_rank"] == .5
    assert result["target_document_hit"] is True
    assert result["inline_reference_valid"] is True


@pytest.mark.parametrize("content", ['{"questions":[]}', '```json\n{"questions":[]}\n```'])
def test_json_wrapper_is_supported_without_executing_model_text(content):
    assert evaluation.parse_json(content) == {"questions": []}


def test_dataset_hash_changes_when_reference_assertion_changes():
    assert evaluation.digest([{"facts": ["0到35度"]}]) != evaluation.digest([{"facts": ["0到45度"]}])
