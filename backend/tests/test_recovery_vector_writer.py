from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from zhanggui.knowledge.ingestion.errors import IngestionError
from zhanggui.knowledge.recovery_writer import RecoveryVectorWriter


@pytest.fixture
def writer():
    settings = SimpleNamespace(knowledge_ingest_collection='isolated_dense', milvus_uri='unused',
        inference_timeout_seconds=1, knowledge_native_bm25_enabled=True,
        knowledge_native_bm25_collection='isolated_bm25')
    instance = RecoveryVectorWriter(settings)
    instance._prepared = True
    instance._client = Mock()
    return instance


def sample():
    return {'chunk_id': 'a' * 64, 'revision_id': 'b' * 64, 'document_id': 'c' * 64,
        'title': '合成资料', 'parent_title': '章节', 'item_name': '设备', 'content': '只包含合成文字。',
        'page_start': 1, 'page_end': 1}


@pytest.mark.parametrize('failure', [None, 'content', 'vector', 'extra', 'missing', 'bm25_text', 'sparse_write'])
def test_dual_index_replay_rejects_partial_or_different_readback(writer, failure):
    chunk = sample()
    dense = [0.1] * 1024
    if failure == 'sparse_write':
        writer.client.upsert.side_effect = [None, RuntimeError('sidecar unavailable')]
        with pytest.raises(IngestionError):
            writer.upsert([chunk], [dense])
        writer.client.flush.assert_not_called()
        return
    writer.upsert([chunk], [dense])
    assert writer.client.upsert.call_count == 2
    assert writer.client.upsert.call_args_list[1].kwargs['collection_name'] == 'isolated_bm25'
    expected_text = '\n'.join(chunk[name] for name in ('title', 'parent_title', 'item_name', 'content'))
    row = {**chunk, 'dense_vector': dense}
    sparse_row = {**deepcopy(row), 'bm25_text': expected_text}
    if failure == 'content':
        sparse_row['content'] = '不属于审批的文字'
    elif failure == 'vector':
        sparse_row['dense_vector'][0] = 0.2
    elif failure == 'bm25_text':
        sparse_row['bm25_text'] = '过时的稀疏文本'
    writer.client.query.side_effect = [[{'count(*)': 1}], [{'count(*)': 2 if failure == 'extra' else 1}]]
    writer.client.get.side_effect = [[row], [] if failure == 'missing' else [sparse_row]]
    if failure:
        with pytest.raises(IngestionError):
            writer.finish(chunk['revision_id'], [chunk['chunk_id']])
    else:
        writer.finish(chunk['revision_id'], [chunk['chunk_id']])
        assert writer.client.flush.call_count == 2


def test_no_write_before_collection_preflight(writer):
    writer._prepared = False
    with pytest.raises(IngestionError):
        writer.upsert([sample()], [[0.1] * 1024])
    writer.client.upsert.assert_not_called()


def test_cancelled_or_incomplete_batch_cannot_finish(writer):
    with pytest.raises(IngestionError):
        writer.finish('b' * 64, ['a' * 64])
    writer.client.flush.assert_not_called()
