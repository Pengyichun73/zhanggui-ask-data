import json

import pytest

from zhanggui.orchestration.decision import decision_summary


def test_summary_contains_explainable_evidence_without_internal_context():
    citation = {'title': '合成手册', 'documentId': 'private-document', 'revisionId': 'private-revision',
                'pageStart': 2, 'pageEnd': 3, 'text': 'private-excerpt'}
    result = {'_case_context': {'goals': ['logistics'], 'customer_id': 'private-customer'},
              'blocks': [{'type': 'citation', 'citation': citation}] * 2,
              'knowledge_scope': {'status': 'specific'}, 'answer_kind': 'extractive_fallback'}
    summary = decision_summary('auto', result, fallback_codes=['KNOWLEDGE_FIRST_TEXT_TIMEOUT'])
    assert summary['goals'] == ['物流查询'] and summary['state'] == 'needs_review'
    assert summary['fallback']['used'] and summary['evidence_count'] == 1
    assert summary['sources'] == [{'title': '合成手册', 'page_start': 2, 'page_end': 3}]
    assert 'private-' not in json.dumps(summary)


@pytest.mark.parametrize('status,phrase', [('missing', '未扩大检索范围'), ('ambiguous', '等待用户选择')])
def test_scope_does_not_claim_unverified_model_applicability(status, phrase):
    summary = decision_summary('knowledge', {'knowledge_scope': {'status': status}})
    assert phrase in summary['evidence_scope']


def test_unknown_specifications_are_review_items_not_negative_facts():
    summary = decision_summary('catalog', {'selection_observation': {'missing_attributes': ['synthetic']}})
    assert summary['state'] == 'needs_review'
    assert any('不能据此判定不支持' in limitation for limitation in summary['limitations'])
