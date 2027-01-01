import hashlib
import json
import struct

from zhanggui.knowledge.ingestion.errors import IngestionError
from zhanggui.knowledge.ingestion.vector_writer import FIELDS, VectorWriter, sparse_row, valid_vectors


class IndexMismatch(IngestionError):
    """已读到的索引与批准内容不一致，区别于暂时无法读取。"""

    def __init__(self):
        super().__init__('INDEXING_FAILED')


def normalized_row(row):
    value = {name: row[name] for name in FIELDS if name != 'dense_vector'}
    value['dense_vector'] = [struct.pack('!f', float(item)).hex() for item in row['dense_vector']]
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
        separators=(',', ':'), allow_nan=False).encode('utf8')).hexdigest()


class RecoveryVectorWriter(VectorWriter):
    def __init__(self, settings):
        super().__init__(settings)
        self.sparse_collection = settings.knowledge_native_bm25_collection if settings.knowledge_native_bm25_enabled else None
        self._prepared = False
        self._expected = {}
        self._written = set()

    def prepare(self):
        from pymilvus import DataType, FunctionType

        try:
            if self.sparse_collection == self.collection:
                raise IngestionError('COLLECTION_INCOMPATIBLE')
            for collection in self.collections:
                if not self.client.has_collection(collection_name=collection, timeout=self.timeout):
                    raise IngestionError('COLLECTION_INCOMPATIBLE')
                description = self.client.describe_collection(collection_name=collection, timeout=self.timeout)
                fields = {field['name']: field for field in description['fields']}
                sparse = collection == self.sparse_collection
                required = set(FIELDS) | ({'bm25_text', 'sparse_vector'} if sparse else set())
                if (set(fields) != required or description.get('auto_id')
                        or description.get('enable_dynamic_field') or not fields['chunk_id'].get('is_primary')):
                    raise IngestionError('COLLECTION_INCOMPATIBLE')
                for name in FIELDS:
                    expected = DataType.FLOAT_VECTOR if name == 'dense_vector' else (
                        DataType.INT64 if name in ('page_start', 'page_end') else DataType.VARCHAR)
                    if fields[name]['type'] != expected:
                        raise IngestionError('COLLECTION_INCOMPATIBLE')
                if int(fields['dense_vector']['params']['dim']) != 1024:
                    raise IngestionError('COLLECTION_INCOMPATIBLE')
                for name, length in {'chunk_id': 64, 'revision_id': 64, 'document_id': 64,
                        'content': 8192, 'title': 2048, 'parent_title': 2048, 'item_name': 2048}.items():
                    if int(fields[name]['params']['max_length']) < length:
                        raise IngestionError('COLLECTION_INCOMPATIBLE')
                indexes = [self.client.describe_index(collection_name=collection, index_name=name,
                    timeout=self.timeout) for name in self.client.list_indexes(
                        collection_name=collection, timeout=self.timeout)]
                if not any(index.get('field_name') == 'dense_vector' and index.get('metric_type') == 'COSINE'
                           for index in indexes):
                    raise IngestionError('COLLECTION_INCOMPATIBLE')
                if sparse:
                    functions = description.get('functions', [])
                    if (fields['bm25_text']['type'] != DataType.VARCHAR
                            or fields['sparse_vector']['type'] != DataType.SPARSE_FLOAT_VECTOR
                            or not any(function.get('type') == FunctionType.BM25
                                and function.get('input_field_names') in (['bm25_text'], "['bm25_text']")
                                and function.get('output_field_names') in (['sparse_vector'], "['sparse_vector']") for function in functions)
                            or not any(index.get('field_name') == 'sparse_vector' and index.get('metric_type') == 'BM25'
                                       for index in indexes)):
                        raise IngestionError('COLLECTION_INCOMPATIBLE')
                self.client.load_collection(collection_name=collection, timeout=self.timeout)
            self._prepared = True
        except IngestionError:
            raise
        except Exception:
            raise IngestionError('INDEXING_FAILED') from None

    @property
    def collections(self):
        return [self.collection, *([self.sparse_collection] if self.sparse_collection else [])]

    def expect(self, chunks, vectors):
        """仅建立本地比对依据，继续发布时不写向量库。"""
        if not self._prepared:
            raise IngestionError('COLLECTION_INCOMPATIBLE')
        if not valid_vectors(vectors, len(chunks)):
            raise IngestionError('EMBEDDING_FAILED')
        # 与常规入库一致，页内定位信息只保留在产物中。
        rows = [{**{key: chunk[key] for key in FIELDS if key != 'dense_vector'}, 'dense_vector': vector}
                for chunk, vector in zip(chunks, vectors, strict=True)]
        try:
            expected = {row['chunk_id']: normalized_row(row) for row in rows}
            if len(expected) != len(rows) or self._expected.keys() & expected.keys():
                raise IngestionError('INDEXING_FAILED')
            self._expected.update(expected)
            return rows
        except IngestionError:
            raise
        except Exception:
            raise IngestionError('INDEXING_FAILED') from None

    def _read(self, collection, identifiers):
        output = [*FIELDS, *(['bm25_text'] if collection == self.sparse_collection else [])]
        rows = self.client.get(collection_name=collection, ids=identifiers, output_fields=output,
                               consistency_level='Strong', timeout=self.timeout)
        existing = {row['chunk_id']: row for row in rows}
        if len(existing) != len(rows) or not existing.keys() <= set(identifiers):
            raise IndexMismatch()
        return existing

    def _matches(self, collection, row):
        return (normalized_row(row) == self._expected[row['chunk_id']]
                and (collection != self.sparse_collection or row['bm25_text'] == sparse_row(row)['bm25_text']))

    def upsert(self, chunks, vectors):
        rows = self.expect(chunks, vectors)
        try:
            # 修订行锁下复核实际切片，跨命令和中断重试共用同一份已写入结果。
            for collection in self.collections:
                existing = self._read(collection, [row['chunk_id'] for row in rows])
                pending = []
                for row in rows:
                    prior = existing.get(row['chunk_id'])
                    if prior is not None:
                        if prior['revision_id'] != row['revision_id'] or prior['document_id'] != row['document_id']:
                            raise IndexMismatch()
                        if self._matches(collection, prior):
                            continue
                    pending.append(sparse_row(row) if collection == self.sparse_collection else row)
                if pending:
                    self.client.upsert(collection_name=collection, data=pending, timeout=self.timeout)
                    self._written.add(collection)
        except IngestionError:
            raise
        except Exception:
            raise IngestionError('INDEXING_FAILED') from None

    def finish(self, revision_id, chunk_ids):
        try:
            if not self._prepared or not chunk_ids or len(set(chunk_ids)) != len(chunk_ids) or set(chunk_ids) != set(self._expected):
                raise IngestionError('INDEXING_FAILED')
            for collection in self.collections:
                if collection in self._written:
                    self.client.flush(collection_name=collection, timeout=self.timeout)
                counts = self.client.query(collection_name=collection,
                    filter='revision_id == ' + json.dumps(revision_id), output_fields=['count(*)'],
                    consistency_level='Strong', timeout=self.timeout)
                if len(counts) != 1 or counts[0].get('count(*)') != len(chunk_ids):
                    raise IndexMismatch()
                for start in range(0, len(chunk_ids), 128):
                    identifiers = chunk_ids[start:start + 128]
                    rows = self._read(collection, identifiers)
                    if len(rows) != len(identifiers) or any(
                            row['revision_id'] != revision_id or not self._matches(collection, row)
                            for row in rows.values()):
                        raise IndexMismatch()
        except IngestionError:
            raise
        except Exception:
            raise IngestionError('INDEXING_FAILED') from None
