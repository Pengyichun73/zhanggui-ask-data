from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request
from sqlalchemy.exc import SQLAlchemyError

from zhanggui.admin.authorization import request_access
from zhanggui.admin.proposal_schemas import (
    CreateProposal,
    ProposalAccess,
    ProposalReceipt,
    ProposalView,
    ResolveProposal,
    UnboundDocumentsView,
)
from zhanggui.admin.proposals import ProposalService
from zhanggui.api.dependencies import get_owner_id, require_admin_permission
from zhanggui.api.routes.catalog_management import check_admin_origin
from zhanggui.core.errors import PlatformError

router = APIRouter(prefix='/admin/ai/proposals', tags=['admin-ai-proposals'])
ProposalId = Annotated[str, Path(pattern=r'^[a-f0-9]{32}$')]


@router.get('/access', response_model=ProposalAccess)
async def access(request: Request, owner: str = Depends(get_owner_id)):
    permissions = (await request_access(request, owner))['permissions']
    settings = request.app.state.settings
    enabled = settings.admin_governance_enabled and settings.admin_ai_mutations_enabled and settings.catalog_management_enabled
    can_propose = enabled and 'ai.propose' in permissions
    can_confirm = enabled and 'ai.confirm' in permissions and 'catalog.manage' in permissions
    can_confirm_document_bind = can_confirm and 'accounts.manage' in permissions and 'knowledge.manage' in permissions
    return {
        'enabled': enabled,
        'can_propose': can_propose,
        'can_confirm': can_confirm,
        'can_confirm_document_bind': can_confirm_document_bind,
        'command_types': ['catalog.variant_label.set', 'catalog.document_link.bind'] if can_propose else [],
    }


async def proposer(request: Request, owner: str = Depends(require_admin_permission('ai.propose'))):
    settings = request.app.state.settings
    if not settings.admin_ai_mutations_enabled or not settings.catalog_management_enabled:
        raise PlatformError('ADMIN_AI_DISABLED', 'AI 商品提案尚未开放。', 404)
    check_admin_origin(request, 'x-catalog-intent', 'catalog-admin.v1')
    return owner


def service(request, owner):
    return ProposalService(request.app.state.session_factory, request.app.state.settings, owner)


async def operation(awaitable):
    try:
        return await awaitable
    except SQLAlchemyError:
        raise PlatformError('ADMIN_PROPOSAL_UNAVAILABLE', '提案状态暂不可确认，请用原请求键取回，不要换键重复提交。', 503) from None


@router.get('/unbound-documents', response_model=UnboundDocumentsView)
async def unbound_documents(
    request: Request,
    limit: int = Query(50, ge=1, le=100),
    owner: str = Depends(require_admin_permission('ai.propose')),
):
    settings = request.app.state.settings
    if not settings.admin_ai_mutations_enabled or not settings.catalog_management_enabled:
        raise PlatformError('ADMIN_AI_DISABLED', 'AI 商品提案尚未开放。', 404)
    return await operation(service(request, owner).list_unbound_documents(limit=limit))


@router.get('', response_model=ProposalReceipt)
async def receipt(request: Request, key: str = Query(min_length=1, max_length=128, pattern=r'^[A-Za-z0-9_-]+$'),
                  owner: str = Depends(proposer)):
    return await operation(service(request, owner).read(key=key))


@router.post('', response_model=ProposalView)
async def create(payload: CreateProposal, request: Request, owner: str = Depends(proposer)):
    gate = request.app.state.admin_proposal_gate
    if gate.locked():
        raise PlatformError('ADMIN_PROPOSAL_BUSY', '提案整理正在处理中，请稍后使用原请求重试。', 429)
    async with gate:
        return await operation(service(request, owner).create(payload))


@router.get('/{identifier}', response_model=ProposalView)
async def read(identifier: ProposalId, request: Request, owner: str = Depends(proposer)):
    return await operation(service(request, owner).read(identifier=identifier))


@router.post('/{identifier}/confirm', response_model=ProposalView)
async def confirm(identifier: ProposalId, payload: ResolveProposal, request: Request, owner: str = Depends(proposer)):
    result = await operation(service(request, owner).resolve(identifier, payload, 'confirm'))
    cache = getattr(request.app.state, 'cache', None)
    if result['status'] == 'confirmed' and cache is not None:
        await cache.delete_prefix('catalog:')
        if result['command_type'] == 'catalog.document_link.bind':
            await cache.delete_prefix('knowledge:')
    return result


@router.post('/{identifier}/reject', response_model=ProposalView)
async def reject(identifier: ProposalId, payload: ResolveProposal, request: Request, owner: str = Depends(proposer)):
    return await operation(service(request, owner).resolve(identifier, payload, 'reject'))
