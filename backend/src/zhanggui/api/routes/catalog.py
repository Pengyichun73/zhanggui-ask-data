import asyncio
import hashlib
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from zhanggui.api.dependencies import get_database_session, get_owner_id
from zhanggui.auth.middleware import require_gateway
from zhanggui.catalog.domains import catalog_domains
from zhanggui.catalog.models import Category, Product, SpecAttribute
from zhanggui.catalog.requirement_limits import consume_requirement_quota
from zhanggui.catalog.schemas import Identifier, ShelfQuery
from zhanggui.catalog.application import read_catalog
from zhanggui.catalog.comparison import CompareAnalyzeRequest, CompareSkusRequest, load_and_compare_skus
from zhanggui.catalog.comparison_analysis import analyze_comparison, read_comparison_metrics
from zhanggui.catalog.evidence import (
    CatalogEvidencePreviewRequest,
    build_evidence_preview,
    list_sku_documents_with_access,
    read_evidence_page_content,
)
from zhanggui.catalog.service import CatalogService, translate_catalog_error
from zhanggui.catalog.requirements import (
    RequirementRequest,
    classify_requirement_category,
    extract_requirements,
    fallback_category_classification,
    fallback_requirement_extraction,
)
from zhanggui.catalog.selection import SelectionRankRequest, rank_selection
from zhanggui.core.errors import PlatformError

router = APIRouter(prefix="/catalog")
SkuId = Annotated[str, Path(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")]


@router.get("/categories")
async def categories(request: Request, owner: str = Depends(get_owner_id), session: AsyncSession = Depends(get_database_session), domain: Identifier | None = Query(None)):
    cache = getattr(request.app.state, "cache", None)
    key = f"catalog:categories:{domain or 'all'}"
    if cache is not None:
        return await cache.get_or_set(key, 300, lambda: read_catalog(session, "categories", domain))
    return await read_catalog(session, "categories", domain)


@router.post('/requirements/draft')
async def requirement_draft(payload: RequirementRequest, request: Request, session: AsyncSession = Depends(get_database_session)):
    settings = request.app.state.settings
    if not settings.catalog_copilot_enabled:
        raise PlatformError('CAPABILITY_UNAVAILABLE', '目录 AI 咨询尚未开启。', 503)
    if settings.app_auth_require_gateway and settings.environment != "local":
        require_gateway(request)
    address = request.headers.get("cf-connecting-ip") if settings.app_auth_require_gateway and settings.environment != "local" else None
    address = address or (request.client.host if request.client else "")
    await consume_requirement_quota(request, address)
    categories = []
    attributes_by_category = {}
    brands = []
    try:
        async with session.begin():
            category_rows = list((await session.scalars(select(Category).order_by(Category.name, Category.id).limit(201))).all())
            attribute_rows = list((await session.scalars(select(SpecAttribute).where(SpecAttribute.filterable.is_(True))
                .order_by(SpecAttribute.display_order, SpecAttribute.id).limit(10001))).all())
            if len(category_rows) > 200 or len(attribute_rows) > 10000:
                raise PlatformError('CATALOG_DATA_LIMIT', '目录元信息超过当前读取上限。', 503)
            domains = catalog_domains(category_rows)
            domain_by_category = {category_id: domain for domain in domains for category_id in domain['category_ids']}
            attributes_by_category = {}
            for row in attribute_rows:
                attributes_by_category.setdefault(row.category_id, []).append(
                    {key: getattr(row, key) for key in ('id', 'label', 'value_type', 'canonical_unit')})
            if any(len(items) > 50 for items in attributes_by_category.values()):
                raise PlatformError('CATALOG_DATA_LIMIT', '单个类目的可筛选属性超过当前上限。', 503)
            categories = [{
                'id': row.id, 'name': row.name,
                'domain_id': domain_by_category[row.id]['id'], 'domain_name': domain_by_category[row.id]['name'],
                'attributes': attributes_by_category.get(row.id, []),
            } for row in category_rows if row.id in domain_by_category]
            if not categories:
                raise PlatformError('CATALOG_REQUIREMENT_UNAVAILABLE', '当前目录没有可用于需求识别的类目。', 503)
            if payload.domain_id is not None and payload.domain_id not in {item['id'] for item in domains}:
                raise PlatformError('INVALID_CATALOG_FILTER', '当前领域不存在。', 422)
            if payload.category_id is not None and payload.category_id not in {item['id'] for item in categories}:
                raise PlatformError('INVALID_CATALOG_FILTER', '当前类目不存在。', 422)
            if payload.category_id is not None:
                category_id = payload.category_id
                domain = domain_by_category[category_id]
                if payload.domain_id is not None and domain['id'] != payload.domain_id:
                    raise PlatformError('INVALID_CATALOG_FILTER', '当前类目不属于所选领域。', 422)
                selected = next(item for item in categories if item['id'] == category_id)
                classification = {'mode': 'manual', 'confidence': 'high', 'domain_id': domain['id'],
                    'domain_name': domain['name'], 'category_id': category_id, 'category_name': selected['name'],
                    'reason': '沿用用户当前选择的类目。', 'candidates': []}
            else:
                classification = None
    except SQLAlchemyError as error:
        raise translate_catalog_error(error) from None
    try:
        async with request.app.state.catalog_requirement_gate:
            async with asyncio.timeout(60):
                if payload.category_id is None:
                    candidates = [item for item in categories if payload.domain_id is None or item['domain_id'] == payload.domain_id]
                    try:
                        classification = await classify_requirement_category(settings, payload.description, candidates, payload.domain_id)
                    except PlatformError as error:
                        if error.status_code not in (502, 503):
                            raise
                        classification = fallback_category_classification(payload.description, candidates, payload.domain_id)
                    if classification['category_id'] is None:
                        return {'classification': classification, **fallback_requirement_extraction(payload.description)}
                    category_id = classification['category_id']
                category = next(item for item in categories if item['id'] == category_id)
                attributes = attributes_by_category.get(category_id, [])
                if not attributes:
                    return {'classification': classification, 'suggested_brands': [], 'suggested_q': '',
                            'items': [{'quote': payload.description, 'priority': 'review', 'condition': None}]}
                async with session.begin():
                    rows = await session.scalars(select(Product.brand).where(Product.category_id == category_id)
                                                 .distinct().order_by(Product.brand).limit(201))
                    brands = list(rows)
                if len(brands) > 200:
                    raise PlatformError('CATALOG_DATA_LIMIT', '类目品牌数量超过当前读取上限。', 503)
                try:
                    extracted = await extract_requirements(settings, payload.description, attributes, brands)
                except PlatformError as error:
                    if error.status_code not in (502, 503):
                        raise
                    extracted = fallback_requirement_extraction(payload.description, brands)
                return {'classification': classification, **extracted}
    except TimeoutError:
        raise PlatformError('CATALOG_DRAFT_UNAVAILABLE', '需求整理超时，可手动选择类目和筛选条件。', 503) from None


@router.get("/skus")
async def skus(query: Annotated[ShelfQuery, Query()], request: Request, owner: str = Depends(get_owner_id), session: AsyncSession = Depends(get_database_session)):
    media_enabled = request.app.state.settings.catalog_media_enabled
    cache = getattr(request.app.state, "cache", None)
    if cache is not None:
        digest = hashlib.sha256(f"{request.url.query}|media={media_enabled}".encode()).hexdigest()[:24]
        return await cache.get_or_set(
            f"catalog:skus:{digest}", 120,
            lambda: read_catalog(session, "list_skus", query, query.summary_attributes, media_enabled=media_enabled),
        )
    return await read_catalog(session, "list_skus", query, query.summary_attributes, media_enabled=media_enabled)


@router.get("/skus/{sku_id}")
async def sku(sku_id: SkuId, request: Request, owner: str = Depends(get_owner_id), session: AsyncSession = Depends(get_database_session)):
    settings = request.app.state.settings
    cache = getattr(request.app.state, "cache", None)
    if cache is not None:
        key = f"catalog:sku:{sku_id}:gov={int(settings.knowledge_governance_read_enabled)}:media={int(settings.catalog_media_enabled)}"
        return await cache.get_or_set(
            key, 120,
            lambda: read_catalog(session, "get_sku", sku_id, settings.knowledge_governance_read_enabled, media_enabled=settings.catalog_media_enabled),
        )
    return await read_catalog(session, "get_sku", sku_id, settings.knowledge_governance_read_enabled, media_enabled=settings.catalog_media_enabled)


@router.get("/skus/{sku_id}/documents")
async def documents(sku_id: SkuId, request: Request, owner: str = Depends(get_owner_id), session: AsyncSession = Depends(get_database_session)):
    # Per-user dynamic access resolution: never share across users in cache
    try:
        async with session.begin():
            return await list_sku_documents_with_access(session, request.app.state.settings, owner, sku_id)
    except SQLAlchemyError as error:
        raise translate_catalog_error(error) from None


@router.post("/skus/{sku_id}/evidence-preview")
async def evidence_preview(
    sku_id: SkuId,
    payload: CatalogEvidencePreviewRequest,
    request: Request,
    owner: str = Depends(get_owner_id),
    session: AsyncSession = Depends(get_database_session),
):
    try:
        async with session.begin():
            return await build_evidence_preview(session, request.app.state.settings, owner, sku_id, payload)
    except SQLAlchemyError as error:
        raise translate_catalog_error(error) from None


@router.get("/evidence-pages/{document_id}/{page}/content")
async def evidence_page_content(
    document_id: Annotated[str, Path(pattern=r"^[0-9a-f]{64}$")],
    page: Annotated[int, Path(ge=1, le=5000)],
    request: Request,
    rev: str = Query(..., min_length=1, max_length=64),
    expires: int = Query(..., ge=1),
    link: str = Query(..., max_length=64),
    sku: str = Query(..., max_length=64),
    attr: str = Query("", max_length=64),
    figure: str = Query("", max_length=64),
    sig: str = Query(..., pattern=r"^[0-9a-f]{64}$"),
    owner: str = Depends(get_owner_id),
    session: AsyncSession = Depends(get_database_session),
):
    settings = request.app.state.settings
    gate = getattr(request.app.state, "original_gate", None)
    try:
        async with session.begin():
            data, headers = await read_evidence_page_content(
                session, settings, owner, document_id, page, rev, expires, sig, link=link, sku=sku, attr=attr, figure=figure, original_gate=gate
            )
    except SQLAlchemyError as error:
        raise translate_catalog_error(error) from None
    return Response(content=data, media_type="image/webp", headers=headers)


@router.post("/compare")
async def compare_skus(
    payload: CompareSkusRequest,
    request: Request,
    owner: str = Depends(get_owner_id),
    session: AsyncSession = Depends(get_database_session),
):
    settings = request.app.state.settings
    cache = getattr(request.app.state, "cache", None)
    digest = hashlib.sha256("|".join(payload.sku_ids).encode()).hexdigest()[:24]

    async def compute():
        _, result = await load_and_compare_skus(
            session,
            payload.sku_ids,
            governance_enabled=settings.knowledge_governance_read_enabled,
            media_enabled=settings.catalog_media_enabled,
        )
        return result

    if cache is not None:
        return await cache.get_or_set(f"catalog:compare:{digest}", 120, compute)
    return await compute()


@router.post("/selection/rank")
async def rank_catalog_selection(
    payload: SelectionRankRequest,
    request: Request,
    owner: str = Depends(get_owner_id),
    session: AsyncSession = Depends(get_database_session),
):
    settings = request.app.state.settings
    details = []
    async with session.begin():
        service = CatalogService(session, settings.catalog_media_enabled)
        for sku_id in dict.fromkeys(payload.sku_ids):
            details.append(await service.get_sku(sku_id, settings.knowledge_governance_read_enabled))
    return rank_selection(payload.requirements, details, payload.method)


@router.post("/compare/analyze")
async def compare_analyze(
    payload: CompareAnalyzeRequest,
    request: Request,
    owner: str = Depends(get_owner_id),
    session: AsyncSession = Depends(get_database_session),
):
    settings = request.app.state.settings
    cache = getattr(request.app.state, "cache", None)
    digest = hashlib.sha256(f"{'|'.join(payload.sku_ids)}|{payload.scenario}".encode()).hexdigest()[:24]

    async def compute():
        _, comparison = await load_and_compare_skus(
            session,
            payload.sku_ids,
            governance_enabled=settings.knowledge_governance_read_enabled,
            media_enabled=settings.catalog_media_enabled,
        )
        return await analyze_comparison(settings, comparison, payload.scenario)

    if cache is not None:
        return await cache.get_or_set(f"catalog:compare:analyze:{digest}", 300, compute)
    return await compute()


@router.post("/compare/metrics")
async def compare_metrics(
    payload: CompareSkusRequest,
    request: Request,
    owner: str = Depends(get_owner_id),
    session: AsyncSession = Depends(get_database_session),
):
    settings = request.app.state.settings
    cache = getattr(request.app.state, "cache", None)
    digest = hashlib.sha256("|".join(payload.sku_ids).encode()).hexdigest()[:24]
    customer_factory = getattr(request.app.state, "customer_session_factory", None)

    async def compute():
        details, _ = await load_and_compare_skus(
            session,
            payload.sku_ids,
            governance_enabled=settings.knowledge_governance_read_enabled,
            media_enabled=settings.catalog_media_enabled,
        )
        return await read_comparison_metrics(customer_factory, details)

    if cache is not None:
        return await cache.get_or_set(f"catalog:compare:metrics:{digest}", 120, compute)
    return await compute()


class BatchSkuStatusRequest(BaseModel):
    sku_ids: list[str] = Field(min_length=1, max_length=50)


@router.post("/skus/batch-status")
async def batch_sku_status(
    payload: BatchSkuStatusRequest,
    owner: str = Depends(get_owner_id),
    session: AsyncSession = Depends(get_database_session),
):
    from sqlalchemy import text

    cleaned = [sid.strip() for sid in payload.sku_ids if isinstance(sid, str) and sid.strip()][:50]
    if not cleaned:
        return {"valid_ids": [], "missing_ids": []}
    rows = (await session.execute(text("SELECT id FROM catalog_skus WHERE id IN :ids"), {"ids": tuple(cleaned)})).all()
    found = {r[0] for r in rows}
    valid_ids = [sid for sid in cleaned if sid in found]
    missing_ids = [sid for sid in cleaned if sid not in found]
    return {"valid_ids": valid_ids, "missing_ids": missing_ids}
