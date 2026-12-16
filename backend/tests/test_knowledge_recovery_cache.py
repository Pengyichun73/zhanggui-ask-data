import hashlib
import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from contextlib import asynccontextmanager
from datetime import datetime

import pytest

from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.recovery import OPERATION, RecoveryService, cache_payload, inspect_cache, replay_cache


def write_envelope(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
    envelope = {'data': data, 'sha256': hashlib.sha256(encoded.encode()).hexdigest()}
    path.write_text(json.dumps(envelope, ensure_ascii=False), encoding='utf8')


@pytest.fixture
def cache(tmp_path):
    document = hashlib.sha256(b'synthetic-text-only').hexdigest()
    pipeline = 'synthetic.v1'
    revision = hashlib.sha256(f'{document}:{pipeline}'.encode()).hexdigest()
    content = '仅使用合成 JSON 文本，不处理文件原件。'
    chunk = {'document_id': document, 'revision_id': revision, 'content': content,
             'chunk_id': hashlib.sha256(f'{revision}:0:{content}'.encode()).hexdigest(),
             'title': '合成资料', 'parent_title': '章节', 'item_name': '合成设备', 'page_start': 1, 'page_end': 1}
    folder = tmp_path / document / revision
    write_envelope(folder / 'chunks.json', [chunk])
    write_envelope(folder / 'parsed.json', {'document_id': document, 'revision_id': revision, 'page_count': 1})
    vectors = {'chunk_ids': [chunk['chunk_id']], 'vector_mode': 'dense-only', 'dense_vectors': [[0.25] * 1024]}
    write_envelope(folder / 'vectors/00000000.json', vectors)
    settings = SimpleNamespace(knowledge_artifacts_dir=str(tmp_path), knowledge_chunk_chars=1400,
        embedding_batch_size=32, knowledge_native_bm25_enabled=False)
    arguments = (settings, document, revision, 1, 1, pipeline, 'synthetic_collection', 'synthetic_model')
    return folder, chunk, vectors, arguments


def test_cache_preview_reads_only_valid_json_without_modifying_files(cache):
    folder, _, _, arguments = cache
    before = {str(path): path.read_bytes() for path in folder.rglob('*.json')}
    result = inspect_cache(*arguments)
    assert result['status'] == 'ready'
    assert set(result['fingerprints']) == {'chunks.json', 'parsed.json', 'vectors/00000000.json'}
    assert before == {str(path): path.read_bytes() for path in folder.rglob('*.json')}


@pytest.mark.parametrize('change', ['missing', 'digest', 'dimension', 'boolean', 'nonfinite', 'chunk_id', 'page', 'manifest'])
def test_invalid_cache_blocks_recovery_without_falling_back_to_original(cache, change):
    folder, chunk, vectors, arguments = cache
    if change == 'missing':
        (folder / 'vectors/00000000.json').unlink()
    elif change == 'digest':
        (folder / 'chunks.json').write_text('{"data":[],"sha256":"invalid"}', encoding='utf8')
    elif change in {'dimension', 'boolean', 'nonfinite'}:
        vectors['dense_vectors'][0] = [0.25] * 1023 if change == 'dimension' else [True] * 1024
        write_envelope(folder / 'vectors/00000000.json', vectors)
        if change == 'nonfinite':
            path = folder / 'vectors/00000000.json'
            path.write_text(path.read_text(encoding='utf8').replace('true', 'NaN', 1), encoding='utf8')
    elif change in {'chunk_id', 'page'}:
        chunk['chunk_id' if change == 'chunk_id' else 'page_end'] = 'unrelated' if change == 'chunk_id' else 2
        write_envelope(folder / 'chunks.json', [chunk])
    else:
        write_envelope(folder / 'manifest.json', {})
    assert inspect_cache(*arguments) == {'status': 'unavailable', 'fingerprints': {}}


def test_cache_cannot_escape_root_or_exceed_budget(tmp_path):
    root = tmp_path / 'root'
    root.mkdir()
    write_envelope(tmp_path / 'outside/revision/chunks.json', [])
    with pytest.raises(ValueError, match='cache path'):
        cache_payload(root, '../outside', 'revision', 'chunks.json', [1024])
    write_envelope(root / 'document/revision/chunks.json', ['synthetic'])
    with pytest.raises(ValueError, match='cache size'):
        cache_payload(root, 'document', 'revision', 'chunks.json', [1])


def test_cache_rejects_directory_links(cache, monkeypatch):
    from pathlib import Path

    folder, _, _, arguments = cache
    original = Path.is_symlink
    monkeypatch.setattr(Path, 'is_symlink', lambda path: path == folder or original(path))
    assert inspect_cache(*arguments)['status'] == 'unavailable'


@pytest.mark.asyncio
@pytest.mark.parametrize('failure', [None, 'changed_cache', 'revoked', 'writer_failed'])
async def test_replay_uses_only_approved_json_and_never_publishes(cache, failure):
    folder, chunk, vectors, arguments = cache
    settings, document, identifier, count, pages, pipeline, collection, model = arguments
    revision = SimpleNamespace(document_id=document, id=identifier, chunk_count=count,
        page_count=pages, pipeline_version=pipeline, collection_name=collection, embedding_model=model)
    fingerprints = inspect_cache(*arguments)['fingerprints']
    writer = Mock()
    guard = AsyncMock()
    if failure == 'changed_cache':
        write_envelope(folder / 'parsed.json', {})
    elif failure == 'revoked':
        guard.side_effect = PlatformError('ADMIN_PERMISSION_REQUIRED', '权限已撤销', 403)
    elif failure == 'writer_failed':
        writer.upsert.side_effect = RuntimeError('storage unavailable')
    if failure:
        with pytest.raises((PlatformError, RuntimeError)):
            await replay_cache(settings, revision, fingerprints, writer, guard)
        writer.finish.assert_not_called()
        if failure != 'writer_failed':
            writer.upsert.assert_not_called()
    else:
        result = await replay_cache(settings, revision, fingerprints, writer, guard)
        assert result == {'revision_id': identifier, 'indexed_chunks': 1, 'publication_changed': False}
        writer.upsert.assert_called_once_with([chunk], vectors['dense_vectors'])
        writer.finish.assert_called_once_with(identifier, [chunk['chunk_id']])


@pytest.mark.asyncio
@pytest.mark.parametrize('state', ['missing', 'legacy_approval', 'expired', 'published'])
async def test_execution_receipt_scope_and_deadline_precede_vector_writes(state):
    receipt = {'status': 'approved', 'preview_expires_at': 1,
               'execute_before': '2020-01-01T00:00:00Z'}
    if state == 'legacy_approval':
        receipt.pop('preview_expires_at')
    if state == 'published':
        receipt['status'] = state
    command = None if state == 'missing' else SimpleNamespace(operation=OPERATION, result_json=receipt)

    @asynccontextmanager
    async def transaction():
        yield database

    database = SimpleNamespace(get=AsyncMock(return_value=command),
        scalar=AsyncMock(return_value=datetime(2026, 12, 16)), begin=transaction)
    service = RecoveryService(transaction, SimpleNamespace(), 'isolated-owner')
    service.authorize = AsyncMock()
    factory = Mock()
    if state == 'published':
        assert await service.execute('same-key', writer_factory=factory) == receipt
    else:
        with pytest.raises(PlatformError):
            await service.execute('same-key', writer_factory=factory)
    factory.assert_not_called()
    assert database.get.await_args_list[0].args[1] == ('isolated-owner', 'same-key')


@pytest.mark.asyncio
async def test_execution_publishes_only_after_readback_and_source_recheck(cache, monkeypatch):
    folder, chunk, vectors, arguments = cache
    settings, document, identifier, count, pages, pipeline, collection, model = arguments
    revision = SimpleNamespace(document_id=document, id=identifier, chunk_count=count,
        page_count=pages, pipeline_version=pipeline, collection_name=collection, embedding_model=model,
        status='failed')
    approval = {'status': 'approved', 'preview_expires_at': 1, 'document_id': document,
        'revision_id': identifier, 'snapshot_hash': 'snapshot', 'execute_before': '2030-01-01T00:00:00Z'}
    command = SimpleNamespace(operation=OPERATION, result_json=approval, request_hash='request')

    @asynccontextmanager
    async def transaction():
        yield database

    document_row = SimpleNamespace(id=document, latest_revision_id=identifier, size_bytes=10,
        published_revision_id=None, updated_at=None)
    source = SimpleNamespace(ready=True, missing_since=None, seen=1, error_code=None,
        sha256=document, size_bytes=10, published_sha256=None)
    database = SimpleNamespace(get=AsyncMock(side_effect=[command, None, revision, document_row]),
        scalar=AsyncMock(return_value=datetime(2026, 12, 16)), begin=transaction)
    service = RecoveryService(transaction, settings, 'isolated-owner')
    service.authorize = AsyncMock()
    service.snapshot = AsyncMock(return_value=(
        {'eligible': True, 'snapshot_hash': 'snapshot', 'latest': {'revision_id': identifier}},
        inspect_cache(*arguments), [source],
    ))
    audit = Mock()
    monkeypatch.setattr('zhanggui.knowledge.recovery.append_audit', audit)
    writer = Mock()
    result = await service.execute('approved-key', writer_factory=Mock(return_value=writer))
    assert result['status'] == 'published'
    assert result['indexed_chunks'] == 1
    assert command.result_json == result
    assert revision.status == 'published'
    assert document_row.published_revision_id == identifier
    assert source.published_sha256 == document
    writer.finish.assert_called_once_with(identifier, [chunk['chunk_id']])
    writer.close.assert_called_once()
    audit.assert_called_once()


@pytest.mark.asyncio
async def test_cancelled_replay_never_calls_finish(cache):
    _, _, _, arguments = cache
    settings, document, identifier, count, pages, pipeline, collection, model = arguments
    revision = SimpleNamespace(document_id=document, id=identifier, chunk_count=count,
        page_count=pages, pipeline_version=pipeline, collection_name=collection, embedding_model=model)
    fingerprints = inspect_cache(*arguments)['fingerprints']
    writer = Mock()
    guard = AsyncMock(side_effect=asyncio.CancelledError())
    with pytest.raises(asyncio.CancelledError):
        await replay_cache(settings, revision, fingerprints, writer, guard)
    writer.upsert.assert_not_called()
    writer.finish.assert_not_called()
