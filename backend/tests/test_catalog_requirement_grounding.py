import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from zhanggui.catalog.requirements import classify_requirement_category, extract_requirements, grounded_priority


@pytest.mark.parametrize('description,quote,proposed,expected', [
    ('最好支持 MU-MIMO', '最好支持 MU-MIMO', 'required', 'preferred'),
    ('必须支持双频，最好支持 MU-MIMO', '支持 MU-MIMO', 'required', 'preferred'),
    ('必须支持双频', '必须支持双频', 'required', 'required'),
    ('必须支持双频，最好支持 MU-MIMO', '必须支持双频，最好支持 MU-MIMO', 'required', 'review'),
    ('优先支持双频', '支持双频', 'review', 'review'),
    ('排除双频', '排除双频', 'excluded', 'excluded'),
    ('不要不支持双频的型号', '不要不支持双频的型号', 'excluded', 'review'),
    ('支持双频', '支持双频', 'excluded', 'review'),
])
def test_priority_respects_explicit_source(description, quote, proposed, expected):
    assert grounded_priority(description, description.index(quote), quote, proposed) == expected


@pytest.mark.asyncio
async def test_extraction_does_not_turn_preference_into_filter(monkeypatch):
    description = '必须支持双频，最好支持 MU-MIMO'
    items = [
        {'quote': '必须支持双频', 'priority': 'required', 'condition': {
            'attribute_id': 'dual-band', 'operator': 'eq', 'value': True, 'unit': None}},
        {'quote': '最好支持 MU-MIMO', 'priority': 'required', 'condition': {
            'attribute_id': 'mu-mimo', 'operator': 'eq', 'value': True, 'unit': None}},
    ]
    model = SimpleNamespace(ainvoke=AsyncMock(return_value=SimpleNamespace(text=json.dumps({'items': items}))))
    monkeypatch.setattr('zhanggui.catalog.requirements.build_llm', lambda settings: model)
    attributes = [{'id': identifier, 'canonical_unit': None, 'value_type': 'boolean'}
                  for identifier in ('dual-band', 'mu-mimo')]
    result = await extract_requirements(None, description, attributes)
    assert [item.priority for item in result['items']] == ['required', 'preferred']
    assert all(item.condition.value is True for item in result['items'])
    model.ainvoke.assert_awaited_once()


@pytest.mark.asyncio
async def test_classification_returns_only_database_candidates(monkeypatch):
    categories = [
        {'id': 'network-router', 'name': '路由器', 'domain_id': 'network', 'domain_name': '网络设备', 'attributes': []},
        {'id': 'network-switch', 'name': '交换机', 'domain_id': 'network', 'domain_name': '网络设备', 'attributes': []},
    ]
    model = SimpleNamespace(ainvoke=AsyncMock(return_value=SimpleNamespace(text=json.dumps({
        'category_id': None,
        'confidence': 'low',
        'reason': '同时提及两种设备。',
        'candidate_category_ids': ['network-router', 'invented-category', 'network-switch'],
    }, ensure_ascii=False))))
    monkeypatch.setattr('zhanggui.catalog.requirements.build_llm', lambda settings: model)

    result = await classify_requirement_category(None, '比较路由器和交换机', categories, 'network')

    assert result['category_id'] is None
    assert [item['category_id'] for item in result['candidates']] == ['network-router', 'network-switch']
    assert result['candidates'][0]['domain_id'] == 'network'


@pytest.mark.asyncio
async def test_classification_rejects_model_category_outside_catalog(monkeypatch):
    categories = [{'id': 'network-router', 'name': '路由器', 'domain_id': 'network', 'domain_name': '网络设备', 'attributes': []}]
    model = SimpleNamespace(ainvoke=AsyncMock(return_value=SimpleNamespace(text=json.dumps({
        'category_id': 'model-invented',
        'confidence': 'high',
        'reason': '模型自行编造了一个类目。',
        'candidate_category_ids': ['network-router'],
    }, ensure_ascii=False))))
    monkeypatch.setattr('zhanggui.catalog.requirements.build_llm', lambda settings: model)

    result = await classify_requirement_category(None, '设备怎么连接', categories)

    assert result['confidence'] == 'low'
    assert result['category_id'] is None
    assert [item['category_id'] for item in result['candidates']] == ['network-router']


@pytest.mark.asyncio
async def test_extraction_keeps_only_catalog_brands_and_verbatim_keywords(monkeypatch):
    description = '优先选择华为 MateBook，必须有 16 GB 内存'
    model = SimpleNamespace(ainvoke=AsyncMock(return_value=SimpleNamespace(text=json.dumps({
        'items': [{'quote': '必须有 16 GB 内存', 'priority': 'required', 'condition': {
            'attribute_id': 'memory', 'operator': 'gte', 'value': '16', 'unit': 'GB'}}],
        'brand_mentions': ['华为', '虚构品牌'],
        'keyword_quotes': ['MateBook', 'not-in-source'],
    }, ensure_ascii=False))))
    monkeypatch.setattr('zhanggui.catalog.requirements.build_llm', lambda settings: model)

    result = await extract_requirements(None, description, [
        {'id': 'memory', 'canonical_unit': 'GB', 'value_type': 'number'}], ['华为'])

    assert result['suggested_brands'] == ['华为']
    assert result['suggested_q'] == 'MateBook'
    assert [item.priority for item in result['items']] == ['review', 'required']
