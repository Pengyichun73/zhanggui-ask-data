import argparse
import asyncio
import hashlib
import json
import logging
import uuid
from pathlib import Path, PurePosixPath

from zhanggui.core.config import load_settings
from zhanggui.core.database import create_database_engine, create_session_factory
from zhanggui.knowledge.ingestion.artifacts import file_hash, read_source, source_path
from zhanggui.knowledge.ingestion.errors import IngestionError
from zhanggui.knowledge.ingestion.main import _process
from zhanggui.knowledge.ingestion.pipeline import Pipeline
from zhanggui.knowledge.ingestion.repository import Repository


class ReviewedParser:
    def __init__(self, directory: Path, entries: list[dict]) -> None:
        self.payloads = {}
        fingerprint = hashlib.sha256()
        for entry in entries:
            digest = entry['sha256']
            if len(digest) != 64 or any(character not in '0123456789abcdef' for character in digest):
                raise ValueError('Invalid source SHA256')
            raw = (directory / (digest + '.json')).read_bytes()
            if hashlib.sha256(raw).hexdigest() != entry['reviewed_text_sha256']:
                raise ValueError('Reviewed text changed after approval')
            value = json.loads(raw)
            if (value.get('version') != 1 or value.get('source_sha256') != digest
                    or value.get('review_status') != 'approved'
                    or value.get('page_count') != entry['page_count']
                    or not isinstance(value.get('pages'), list)
                    or len(value['pages']) != entry['page_count']):
                raise ValueError('Reviewed text is not approved or does not match source')
            for number, page in enumerate(value['pages'], 1):
                if page.get('page_number') != number or not isinstance(page.get('text'), str):
                    raise ValueError('Reviewed pages must preserve original PDF page numbering')
            if not any(page['text'].strip() for page in value['pages']):
                raise ValueError('Reviewed text is empty')
            if digest in self.payloads:
                raise ValueError('Duplicate source SHA256')
            self.payloads[digest] = value
            fingerprint.update(digest.encode())
            fingerprint.update(raw)
        self.version = 'reviewed-local-text-v1:' + fingerprint.hexdigest()

    def __call__(self, source: Path) -> dict:
        from pypdf import PdfReader

        value = self.payloads.get(file_hash(source))
        if value is None:
            raise IngestionError('SOURCE_CHANGED')
        if len(PdfReader(source).pages) != value['page_count']:
            raise IngestionError('CACHE_INVALID')
        return {'parser': self.version, 'page_count': value['page_count'], 'pages': value['pages'],
                'extraction': value['extraction'], 'reviewed_source_sha256': value['source_sha256']}


async def run(manifest_path: Path, text_directory: Path) -> None:
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    entries = manifest['files']
    if manifest.get('version') != 1 or not entries:
        raise ValueError('Approved manifest is required')
    parser = ReviewedParser(text_directory, entries)
    settings = load_settings().model_copy(update={'knowledge_file_stable_seconds': 0})
    root = Path(settings.knowledge_source_dir).resolve(strict=True)
    for entry in entries:
        relative = PurePosixPath(entry['path'])
        if relative.is_absolute() or '..' in relative.parts or '\\' in entry['path']:
            raise ValueError('Invalid source path')
        source = source_path(root, entry['path'])
        if source.stat().st_size != entry['bytes'] or file_hash(source) != entry['sha256']:
            raise ValueError('Source changed after approval')
    engine = create_database_engine(settings)
    sessions = create_session_factory(engine)
    if engine is None or sessions is None:
        raise ValueError('Platform database is required')
    repository = Repository(sessions)
    pipeline = Pipeline(repository, settings, parser=parser, parser_version=parser.version)
    owner = uuid.uuid4().hex
    report = {'files': [], 'original_files_uploaded': False}
    try:
        for entry in entries:
            generation = await repository.begin_scan(owner, settings.knowledge_ingest_lease_seconds)
            if generation is None:
                raise RuntimeError('Another source scan is active; stopped without retry')
            try:
                path = source_path(root, entry['path'])
                stat = path.stat()
                source = await repository.observe_source(owner, generation, entry['path'], stat.st_size, stat.st_mtime_ns, 0)
                digest = await asyncio.to_thread(read_source, root, source, pipeline.max_pdf_bytes)
                if digest != entry['sha256']:
                    raise IngestionError('SOURCE_CHANGED')
                revision = pipeline.revision_id(digest)
                await repository.bind_source(owner, generation, source, digest, title=path.stem,
                    revision_id=revision, pipeline_version=pipeline.version,
                    collection_name=settings.knowledge_ingest_collection, embedding_model=settings.knowledge_embedding_model)
            except Exception:
                await repository.finish_scan(owner, generation, 'SOURCE_SCAN_FAILED', partial=True)
                raise
            await repository.finish_scan(owner, generation, partial=True)
            lease = await repository.claim(owner, pipeline.version, settings.knowledge_ingest_lease_seconds,
                                            settings.knowledge_ingest_max_attempts, document_ids=[digest])
            if lease is not None:
                await _process(repository, pipeline, lease)
            document = await repository.get_document(digest)
            if document.get('published_revision_id') != revision:
                raise RuntimeError('Document did not publish; batch stopped')
            report['files'].append({'path': entry['path'], 'document_id': digest, 'revision_id': revision, 'status': 'published'})
            print(json.dumps(report['files'][-1]), flush=True)
        report['completed'] = True
    finally:
        pipeline.writer.close()
        await repository.record_worker_heartbeat(False)
        await engine.dispose()
        (Path(settings.knowledge_artifacts_dir) / 'reviewed-import-report.json').write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')


def main() -> None:
    command = argparse.ArgumentParser(description='Import only approved local PDF/text pairs; stop on the first failure')
    command.add_argument('--manifest', type=Path, required=True)
    command.add_argument('--text-directory', type=Path, required=True)
    arguments = command.parse_args()
    logging.getLogger('pymilvus').setLevel(logging.CRITICAL + 1)
    asyncio.run(run(arguments.manifest, arguments.text_directory))


if __name__ == '__main__':
    main()
