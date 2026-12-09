import hashlib
import hmac
import time
from dataclasses import replace
from datetime import UTC, datetime
from urllib.parse import urlencode

from zhanggui.catalog.media import MAX_IMAGE_BYTES, minio_client
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.media_resolver import figure_url


def unavailable():
    return PlatformError('FIGURE_UNAVAILABLE', '图示已归档或暂不可用，可查看手册引用。', 404)


def signature(settings, figure_id, run_id, owner_id, expiry):
    secret = settings.knowledge_figures_secret_key
    if not secret or not secret.get_secret_value() or not settings.knowledge_governance_read_enabled or not settings.knowledge_figures_enabled:
        raise unavailable()
    message = f'knowledge-figure-v1\n{figure_id}\n{run_id}\n{owner_id}\n{expiry}'.encode()
    return hmac.digest(secret.get_secret_value().encode(), message, 'sha256').hex()


def ticket(settings, figure_id, run_id, owner_id):
    expiry = int(time.time()) + 1800
    params = urlencode({'run_id': run_id, 'expires': expiry, 'sig': signature(settings, figure_id, run_id, owner_id, expiry)})
    return {'url': f'/api/v1/knowledge/figures/{figure_id}/content?{params}', 'expiresAt': datetime.fromtimestamp(expiry, UTC).isoformat()}


async def gallery(settings, repo, chunks, context):
    ranges = [(chunk.document_id, chunk.revision_id, chunk.page_start, chunk.page_end) for chunk in chunks
              if chunk.revision_id and chunk.page_start and chunk.page_end]
    assets = await repo.list_figures_for_ranges(ranges)
    figures, annotated, seen = [], [], set()
    for chunk in chunks:
        directory = []
        for asset in assets:
            if len(figures) == 4:
                break
            if asset.id in seen or (asset.document_id, asset.revision_id) != (chunk.document_id, chunk.revision_id):
                continue
            if not (chunk.page_start or 0) <= asset.page_number <= (chunk.page_end or 0):
                continue
            number = len(figures) + 1
            directory.append(f'[图 {number} · P.{asset.page_number}] {asset.caption}')
            figures.append({'figureId': asset.id, 'figureNumber': number, 'documentId': asset.document_id,
                'revisionId': asset.revision_id, 'documentTitle': chunk.item_name or chunk.title, 'page': asset.page_number,
                'caption': asset.caption, 'mimeType': asset.mime_type, 'width': asset.width, 'height': asset.height,
                'mediaStatus': 'ready', 'url': figure_url(asset.id, asset.sha256, context.run_id),
                'citation': {'id': chunk.chunk_id, 'documentId': chunk.document_id, 'revisionId': chunk.revision_id,
                             'pageStart': chunk.page_start, 'pageEnd': chunk.page_end,
                             **({'relationType': chunk.relation_type, 'targetDocumentId': chunk.target_document_id,
                                 'targetRevisionId': chunk.target_revision_id, 'effectiveScope': chunk.effective_scope} if chunk.relation_type else {})}})
            seen.add(asset.id)
        annotated.append(replace(chunk, figure_directory=tuple(directory)) if directory else chunk)
    return annotated, figures


def figure_client(settings):
    if not settings.knowledge_figures_access_key or not settings.knowledge_figures_secret_key:
        raise PlatformError('FIGURE_STORAGE_NOT_CONFIGURED', '未配置图示桶专用凭据。', 503)
    return minio_client(settings.model_copy(update={'catalog_minio_access_key': settings.knowledge_figures_access_key,
                                                     'catalog_minio_secret_key': settings.knowledge_figures_secret_key}))


def read_asset(settings, asset):
    from minio.error import MinioException, S3Error
    from urllib3.exceptions import HTTPError
    if asset.minio_bucket != settings.knowledge_figures_bucket or asset.mime_type not in {'image/webp', 'image/png', 'image/jpeg'}:
        raise unavailable()
    client = figure_client(settings)
    response = None
    try:
        response = client.get_object(asset.minio_bucket, asset.minio_object_key)
        data = response.read(MAX_IMAGE_BYTES + 1)
        if len(data) > MAX_IMAGE_BYTES or hashlib.sha256(data).hexdigest() != asset.sha256:
            raise PlatformError('FIGURE_CONTENT_MISMATCH', '图示内容与登记指纹不一致。', 409)
        return data
    except S3Error as error:
        if error.code == 'NoSuchKey':
            raise unavailable() from None
        raise PlatformError('FIGURE_STORAGE_UNAVAILABLE', '图示存储暂不可读，请核对连通性与专桶权限。', 503) from None
    except (MinioException, HTTPError, OSError):
        raise PlatformError('FIGURE_STORAGE_UNAVAILABLE', '图示存储暂不可读，请稍后重试。', 503) from None
    finally:
        if response is not None:
            response.close()
            response.release_conn()
