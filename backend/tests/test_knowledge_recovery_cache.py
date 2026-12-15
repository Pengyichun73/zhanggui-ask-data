import hashlib
import json
from types import SimpleNamespace

import pytest

from zhanggui.knowledge.recovery import cache_payload, inspect_cache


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
    settings = SimpleNamespace(knowledge_artifacts_dir=str(tmp_path), knowledge_chunk_chars=1400, embedding_batch_size=32)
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
