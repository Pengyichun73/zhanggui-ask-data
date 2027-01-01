from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import SQLAlchemyError

from zhanggui.api.dependencies import get_owner_id
from zhanggui.api.routes.catalog_management import check_admin_origin
from zhanggui.admin.authorization import management_allowed
from zhanggui.core.errors import PlatformError
from zhanggui.core.cache_invalidation import invalidate_catalog_knowledge_cache
from zhanggui.knowledge.recovery import RecoveryService

router = APIRouter(prefix='/admin/knowledge/recovery', tags=['knowledge-recovery'])
Digest = Annotated[str, Field(pattern=r'^[a-f0-9]{64}$')]


class Preview(BaseModel):
    model_config = ConfigDict(extra='forbid')
    document_id: Digest


class Confirm(Preview):
    snapshot_hash: Digest
    expires_at: int = Field(gt=0, strict=True)
    idempotency_key: str = Field(pattern=r'^[A-Za-z0-9_-]{1,128}$')


async def administrator(request: Request, owner: str = Depends(get_owner_id)):
    settings = request.app.state.settings
    legacy_admin = owner in {value.strip() for value in settings.catalog_admin_owner_ids.split(',') if value.strip()}
    allowed = settings.knowledge_recovery_enabled and await management_allowed(
        request, owner, 'knowledge.manage', legacy_admin,
    )
    if not allowed:
        raise PlatformError('KNOWLEDGE_RECOVERY_DISABLED', '人工恢复尚未开放。', 404)
    check_admin_origin(request, 'x-knowledge-intent', 'knowledge-admin.v1')
    return owner


def service(request, owner):
    if request.app.state.session_factory is None:
        raise PlatformError('KNOWLEDGE_RECOVERY_UNAVAILABLE', '恢复预览需要平台数据库。', 503)
    return RecoveryService(request.app.state.session_factory, request.app.state.settings, owner)


async def operation(awaitable):
    try:
        return await awaitable
    except SQLAlchemyError:
        raise PlatformError('KNOWLEDGE_RECOVERY_UNAVAILABLE', '恢复状态暂不可确认，请保留原请求键读取回执，不要换键重试。', 503) from None


@router.get('')
async def inventory(request: Request, offset: int = Query(0, ge=0, le=10000), limit: int = Query(20, ge=1, le=50),
                    status: Literal['failed', 'needs_ocr', 'queued', 'parsing', 'chunking', 'embedding', 'indexing'] | None = None,
                    owner: str = Depends(administrator)):
    return await operation(service(request, owner).inventory(offset, limit, status))


@router.post('/preview')
async def preview(payload: Preview, request: Request, owner: str = Depends(administrator)):
    return await operation(service(request, owner).preview(payload.document_id))


@router.post('/confirm')
async def confirm(payload: Confirm, request: Request, owner: str = Depends(administrator)):
    return await operation(service(request, owner).confirm(payload))


@router.get('/commands/{key}')
async def receipt(key: Annotated[str, Path(pattern=r'^[A-Za-z0-9_-]{1,128}$')], request: Request,
                  owner: str = Depends(administrator)):
    return await operation(service(request, owner).receipt(key))


@router.post('/commands/{key}/execute')
async def execute(key: Annotated[str, Path(pattern=r'^[A-Za-z0-9_-]{1,128}$')], request: Request,
                  owner: str = Depends(administrator)):
    result = await operation(service(request, owner).execute(key))
    if result['status'] == 'published':
        await invalidate_catalog_knowledge_cache(getattr(request.app.state, 'cache', None))
    return result
