import hashlib
import json
import struct

from zhanggui.knowledge.ingestion.errors import IngestionError
from zhanggui.knowledge.ingestion.vector_writer import FIELDS, VectorWriter, valid_vectors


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

    def upsert(self, chunks, vectors):
        if not self._prepared:
            raise IngestionError('COLLECTION_INCOMPATIBLE')
        if not valid_vectors(vectors, len(chunks)):
            raise IngestionError('EMBEDDING_FAILED')
        rows = [{**chunk, 'dense_vector': vector} for chunk, vector in zip(chunks, vectors, strict=True)]
        try:
            if any(row['chunk_id'] in self._expected for row in rows):
                raise IngestionError('INDEXING_FAILED')
            sparse_rows = [{**row, 'bm25_text': '\n'.join(row[name] for name in (
                'title', 'parent_title', 'item_name', 'content'))} for row in rows]
            if any(len(row['bm25_text'].encode('utf8')) > 16384 for row in sparse_rows):
                raise IngestionError('INDEXING_FAILED')
            self.client.upsert(collection_name=self.collection, data=rows, timeout=self.timeout)
            if self.sparse_collection:
                self.client.upsert(collection_name=self.sparse_collection, data=sparse_rows, timeout=self.timeout)
            self._expected.update({row['chunk_id']: normalized_row(row) for row in rows})
        except IngestionError:
            raise
        except Exception:
            raise IngestionError('INDEXING_FAILED') from None

    def finish(self, revision_id, chunk_ids):
        try:
            if not self._prepared or not chunk_ids or len(set(chunk_ids)) != len(chunk_ids) or set(chunk_ids) != set(self._expected):
                raise IngestionError('INDEXING_FAILED')
            for collection in self.collections:
                self.client.flush(collection_name=collection, timeout=self.timeout)
                counts = self.client.query(collection_name=collection,
                    filter='revision_id == ' + json.dumps(revision_id), output_fields=['count(*)'],
                    consistency_level='Strong', timeout=self.timeout)
                if len(counts) != 1 or counts[0].get('count(*)') != len(chunk_ids):
                    raise IngestionError('INDEXING_FAILED')
                for start in range(0, len(chunk_ids), 128):
                    identifiers = chunk_ids[start:start + 128]
                    output = [*FIELDS, *(['bm25_text'] if collection == self.sparse_collection else [])]
                    rows = self.client.get(collection_name=collection, ids=identifiers, output_fields=output,
                        consistency_level='Strong', timeout=self.timeout)
                    if len(rows) != len(identifiers) or {row['chunk_id'] for row in rows} != set(identifiers):
                        raise IngestionError('INDEXING_FAILED')
                    for row in rows:
                        if row['revision_id'] != revision_id or normalized_row(row) != self._expected[row['chunk_id']]:
                            raise IngestionError('INDEXING_FAILED')
                        if collection == self.sparse_collection and row['bm25_text'] != '\n'.join(
                                row[name] for name in ('title', 'parent_title', 'item_name', 'content')):
                            raise IngestionError('INDEXING_FAILED')
        except IngestionError:
            raise
        except Exception:
            raise IngestionError('INDEXING_FAILED') from None
