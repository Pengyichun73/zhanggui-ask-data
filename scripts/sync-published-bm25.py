"""Copy missing published chunks to the existing Milvus BM25 index without re-embedding."""
import argparse
import asyncio
import json
import logging

from zhanggui.api.app import create_app
from zhanggui.knowledge.ingestion.vector_writer import FIELDS, sparse_row
from zhanggui.knowledge.recovery_writer import RecoveryVectorWriter, normalized_row


def sync(writer, published, apply):
    if not writer.sparse_collection:
        raise RuntimeError("Native BM25 disabled")
    writer.prepare()
    client = writer.client
    target = writer.sparse_collection
    stats = {"published": len(published), "matched": 0, "missing": 0, "inserted": 0}
    identifiers = sorted(published)
    for offset in range(0, len(identifiers), 64):
        expression = "revision_id in " + json.dumps(identifiers[offset:offset + 64])
        present = set()
        for collection in [target, writer.collection]:
            iterator = client.query_iterator(collection_name=collection, filter=expression,
                output_fields=["chunk_id", "revision_id", "document_id"], batch_size=1024,
                consistency_level="Strong", timeout=60)
            try:
                while batch := iterator.next():
                    keys = {(row["chunk_id"], row["revision_id"], row["document_id"]) for row in batch}
                    if collection == target:
                        present.update(keys)
                        continue
                    if any(published[revision] != document for _, revision, document in keys):
                        raise ValueError("Mismatched source identity")
                    stats["matched"] += len(keys & present)
                    missing = sorted(keys - present)
                    stats["missing"] += len(missing)
                    if not apply:
                        continue
                    for start in range(0, len(missing), 128):
                        expected = missing[start:start + 128]
                        ids = [key[0] for key in expected]
                        options = dict(ids=ids, consistency_level="Strong", timeout=60)
                        if client.get(collection_name=target, output_fields=["chunk_id"], **options):
                            raise RuntimeError("Concurrent insert or conflicting chunk ID")
                        rows = client.get(collection_name=writer.collection, output_fields=list(FIELDS), **options)
                        if sorted((row["chunk_id"], row["revision_id"], row["document_id"]) for row in rows) != expected:
                            raise RuntimeError("Source changed")
                        payload = [sparse_row(row) for row in rows]
                        client.insert(collection_name=target, data=payload, timeout=60)
                        actual = client.get(collection_name=target, output_fields=[*FIELDS, "bm25_text"], **options)
                        if (sorted(map(normalized_row, actual)) != sorted(map(normalized_row, rows))
                                or any(row["bm25_text"] != sparse_row(row)["bm25_text"] for row in actual)):
                            raise RuntimeError("BM25 verification failed")
                        stats["inserted"] += len(payload)
                        print(json.dumps(stats), flush=True)
            finally:
                iterator.close()
    return stats


async def main(apply):
    logging.disable(logging.CRITICAL)
    state = create_app().state
    executor = state.capabilities.executor_for("knowledge.query")
    writer = RecoveryVectorWriter(state.settings)
    try:
        catalog = await executor.catalog()
        published = {row["revision_id"]: row["document_id"] for row in catalog}
        if not published:
            raise RuntimeError("No published documents")
        stats = await asyncio.to_thread(sync, writer, published, apply)
        if published != {row["revision_id"]: row["document_id"] for row in await executor.catalog()}:
            raise RuntimeError("Publication changed, repeat inventory")
        print(json.dumps({**stats, "complete": True, "applied": apply}))
    finally:
        writer.close()
        await state.engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    asyncio.run(main(parser.parse_args().apply))
