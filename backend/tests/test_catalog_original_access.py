from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.originals import authorize_original


class Session:
    def __init__(self, answers):
        self.answers = answers

    async def __aenter__(self):
        return self

    async def __aexit__(self, *arguments):
        return False

    def begin(self):
        return self

    async def scalar(self, statement):
        return self.answers.pop(0)


@pytest.mark.asyncio
@pytest.mark.parametrize('changed', [False, True])
async def test_catalog_original_rechecks_result_without_requiring_order(monkeypatch, changed):
    snapshot = {'schema_version': 'catalog-snapshot.v1'}
    result = {'blocks': [{'type': 'citation', 'citation': {'id': 'source-1', 'documentId': 'doc', 'revisionId': 'rev'}}]}
    run = SimpleNamespace(capability_id='orchestration.auto', input_json={'catalog_snapshot': snapshot}, result_json=result)
    answers = [run, 'rev']
    validator = AsyncMock(side_effect=PlatformError('CATALOG_CONTEXT_CHANGED', '资料已变化', 409) if changed else None)
    monkeypatch.setattr('zhanggui.catalog.validation.validate_result', validator)
    settings = Settings(knowledge_original_enabled=True, knowledge_original_allow_authenticated=True)
    if changed:
        with pytest.raises(PlatformError) as rejected:
            await authorize_original(settings, lambda: Session(answers), None, 'owner', 'doc', 'rev', 'run')
        assert rejected.value.code == 'CATALOG_CONTEXT_CHANGED'
    else:
        await authorize_original(settings, lambda: Session(answers), None, 'owner', 'doc', 'rev', 'run')
    validator.assert_awaited_once()
    assert validator.call_args.args[1:] == (snapshot, result)


@pytest.mark.asyncio
async def test_catalog_original_still_rejects_document_not_cited(monkeypatch):
    validator = AsyncMock()
    monkeypatch.setattr('zhanggui.catalog.validation.validate_result', validator)
    run = SimpleNamespace(capability_id='orchestration.auto', input_json={'catalog_snapshot': {}}, result_json={'blocks': []})
    settings = Settings(knowledge_original_enabled=True, knowledge_original_allow_authenticated=True)
    with pytest.raises(PlatformError) as rejected:
        await authorize_original(settings, lambda: Session([run]), None, 'owner', 'doc', 'rev', 'run')
    assert rejected.value.code == 'RESOURCE_NOT_FOUND'
    validator.assert_not_awaited()
