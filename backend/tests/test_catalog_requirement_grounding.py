import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from zhanggui.catalog.requirements import extract_requirements, grounded_priority


@pytest.mark.parametrize('description,quote,proposed,expected', [
    ('最好支持 MU-MIMO', '最好支持 MU-MIMO', 'required', 'preferred'),
    ('必须支持双频，最好支持 MU-MIMO', '支持 MU-MIMO', 'required', 'preferred'),
    ('必须支持双频', '必须支持双频', 'required', 'required'),
    ('必须支持双频，最好支持 MU-MIMO', '必须支持双频，最好支持 MU-MIMO', 'required', 'review'),
    ('优先支持双频', '支持双频', 'review', 'review'),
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
