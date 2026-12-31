from __future__ import annotations

import asyncio
import hmac
import json
import io
import logging
import time
from datetime import UTC, datetime
from typing import Any, Literal
from urllib.parse import urlencode

from pydantic import BaseModel, Field
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from zhanggui.catalog.models import DocumentLink, Product, Sku, SpecAttribute, SpecEvidenceAnchor, SpecValue
from zhanggui.catalog.schemas import vendor_url
from zhanggui.catalog.quality import located_specification, published_spec_links, readable_document
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.figures import read_asset
from zhanggui.knowledge.ingestion.models import KnowledgeFigureAsset
from zhanggui.knowledge.ingestion.models import KnowledgeDocument, KnowledgeRevision, KnowledgeSource
from zhanggui.knowledge.originals import ORIGINAL_HEADERS, open_original
from zhanggui.storage.models import PlatformRun, visible_run

logger = logging.getLogger(__name__)

_TICKET_TTL_SECONDS = 300


class CatalogEvidencePreviewRequest(BaseModel):
    attribute_id: str | None = Field(default=None, max_length=64)
    document_id: str | None = Field(default=None, max_length=64)
    page: int | None = Field(default=None, ge=1)
    prefer_format: Literal["page_image", "pdf_stream"] = "page_image"


def _signing_secret(settings: Any) -> bytes | None:
    for attr in ("knowledge_figures_secret_key", "app_auth_secret", "jwt_secret"):
        val = getattr(settings, attr, None)
        if val is not None:
            raw = val.get_secret_value() if hasattr(val, "get_secret_value") else str(val)
            if raw:
                return raw.encode("utf-8")
    return None


def catalog_page_signature(
    settings: Any,
    document_id: str,
    revision_id: str,
    page: int,
    owner_id: str,
    expires: int,
) -> str:
    msg = f"catalog-evidence-page-v1\n{document_id}\n{revision_id}\n{page}\n{owner_id}\n{expires}".encode("utf-8")
    secret = _signing_secret(settings)
    if not secret:
        raise PlatformError("EVIDENCE_RENDER_UNAVAILABLE", "仅可查看摘录。", 503)
    return hmac.digest(secret, msg, "sha256").hex()


def verify_page_signature(
    settings: Any,
    document_id: str,
    revision_id: str,
    page: int,
    owner_id: str,
    expires: int,
    sig: str,
) -> None:
    if expires < int(time.time()):
        raise PlatformError("EVIDENCE_SIGNATURE_EXPIRED", "预览链接已过期，请刷新重试。", 403)
    expected = catalog_page_signature(settings, document_id, revision_id, page, owner_id, expires)
    if not hmac.compare_digest(expected, (sig or "").lower()):
        raise PlatformError("EVIDENCE_SIGNATURE_EXPIRED", "预览签名校验失败。", 403)


async def _owner_has_doc_citation(session: AsyncSession, owner_id: str, document_id: str, revision_id: str) -> bool:
    runs = (
        await session.scalars(
            select(PlatformRun)
            .where(
                visible_run(owner_id),
                PlatformRun.status == "completed",
                PlatformRun.capability_id.in_(("knowledge.query", "orchestration.auto")),
            )
            .order_by(PlatformRun.created_at.desc())
            .limit(40)
        )
    ).all()
    for run in runs:
        value = run.result_json
        if not isinstance(value, dict):
            continue
        for block in value.get("blocks", []):
            if not isinstance(block, dict) or block.get("type") != "citation":
                continue
            cit = block.get("citation")
            if isinstance(cit, dict) and cit.get("documentId") == document_id and cit.get("revisionId") == revision_id:
                return True
    return False


async def _find_published_doc(
    session: AsyncSession,
    document_id: str | None,
    sha256: str | None,
) -> tuple[KnowledgeDocument, KnowledgeRevision] | None:
    candidate_ids = [v for v in (document_id, sha256) if v]
    if not candidate_ids:
        return None
    doc = await session.scalar(
        select(KnowledgeDocument).where(KnowledgeDocument.id.in_(candidate_ids))
    )
    if doc is None or not doc.published_revision_id:
        return None
    rev = await session.scalar(
        select(KnowledgeRevision).where(
            KnowledgeRevision.id == doc.published_revision_id,
            KnowledgeRevision.document_id == doc.id,
            KnowledgeRevision.status == "published",
        )
    )
    if rev is None:
        return None
    has_source = await session.scalar(
        select(exists().where(KnowledgeSource.published_sha256 == doc.id))
    )
    if not has_source:
        return None
    return doc, rev


async def resolve_document_access(
    session: AsyncSession,
    settings: Any,
    owner_id: str,
    link: DocumentLink | None,
    doc_sha256: str | None = None,
) -> dict[str, Any]:
    scope = (link.access_scope if link else "owner_scoped") or "owner_scoped"
    confirmed = bool(link.confirmed) if link else False
    doc_id = link.document_id if link else None
    sha = doc_sha256 or (link.source_document_sha256 if link else None)

    if not confirmed or not doc_id or scope == "restricted" or not settings.knowledge_original_enabled or not _signing_secret(settings):
        return {
            "archive_state": "restricted_or_unlinked",
            "original_available": False,
            "document_id": None,
            "revision_id": None,
            "page_count": None,
            "sha256": sha,
        }

    published = await _find_published_doc(session, doc_id, sha)
    if (published is None or published[0].id != doc_id or published[1].id != link.revision_id
            or (sha and sha != published[0].sha256)):
        return {
            "archive_state": "unlinked" if not doc_id else "linked_unchecked",
            "original_available": False,
            "document_id": None,
            "revision_id": None,
            "page_count": None,
            "sha256": sha,
        }

    doc, rev = published
    page_count = getattr(rev, "page_count", None)

    # L1: Public catalog manual (confirmed + public_catalog)
    if scope == "public_catalog" and confirmed:
        return {
            "archive_state": "archived_public",
            "original_available": True,
            "document_id": doc.id,
            "revision_id": rev.id,
            "page_count": page_count,
            "sha256": doc.id,
        }

    # L2: Owner-scoped authorized document
    if scope == "owner_scoped" and owner_id:
        allowed_owners = {
            v.strip()
            for v in getattr(settings, "knowledge_original_allowed_owners", "").split(",")
            if v.strip()
        }
        if owner_id in allowed_owners or (settings.knowledge_original_allow_authenticated and await _owner_has_doc_citation(session, owner_id, doc.id, rev.id)):
            return {
                "archive_state": "archived_authorized",
                "original_available": True,
                "document_id": doc.id,
                "revision_id": rev.id,
                "page_count": page_count,
                "sha256": doc.id,
            }

    # L3: Anti-enumeration uniform degradation
    return {
        "archive_state": "restricted_or_unlinked",
        "original_available": False,
        "document_id": None,
        "revision_id": None,
        "page_count": None,
        "sha256": sha,
    }


async def list_sku_documents_with_access(
    session: AsyncSession,
    settings: Any,
    owner_id: str,
    sku_id: str,
) -> dict[str, Any]:
    sku = await session.scalar(select(Sku).where(Sku.id == sku_id))
    if sku is None:
        raise PlatformError("CATALOG_SKU_NOT_FOUND", "商品不存在或未登记。", 404)
    links = (
        await session.scalars(
            select(DocumentLink).where(DocumentLink.sku_id == sku_id).order_by(DocumentLink.id)
        )
    ).all()
    items = []
    for item in links:
        access = await resolve_document_access(session, settings, owner_id, item, item.source_document_sha256)
        items.append(
            {
                "id": item.id,
                "title": item.title,
                "source_url": vendor_url(item.source_url),
                "basis": item.basis,
                "archive_state": access["archive_state"],
                "original_available": access["original_available"],
                "confirmed": readable_document(item).confirmed,
                "document_id": access["document_id"],
                "sha256": access["sha256"],
                "page_count": access["page_count"],
            }
        )
    return {"items": items}


def _format_spec_value(attr: SpecAttribute, val: SpecValue) -> str:
    if val.quality != "known":
        return "未提供" if val.quality == "unknown" else "不适用"
    if attr.value_type == "boolean":
        text = "是" if val.boolean_value else "否"
    elif attr.value_type == "number" and val.numeric_value is not None:
        text = format(val.numeric_value, "f").rstrip("0").rstrip(".")
    else:
        text = str(val.text_value or "")
    return f"{text} {attr.canonical_unit}".strip() if attr.canonical_unit else text


async def build_evidence_preview(
    session: AsyncSession,
    settings: Any,
    owner_id: str,
    sku_id: str,
    payload: CatalogEvidencePreviewRequest,
) -> dict[str, Any]:
    sku = await session.scalar(select(Sku).where(Sku.id == sku_id))
    if sku is None:
        raise PlatformError("CATALOG_SKU_NOT_FOUND", "商品不存在或未登记。", 404)

    spec_val: SpecValue | None = None
    spec_attr: SpecAttribute | None = None
    if payload.attribute_id:
        row = (
            await session.execute(
                select(SpecValue, SpecAttribute)
                .join(SpecAttribute, SpecAttribute.id == SpecValue.attribute_id)
                .where(SpecValue.sku_id == sku_id, SpecValue.attribute_id == payload.attribute_id,
                       *located_specification())
            )
        ).first()
        if row is None:
            raise PlatformError("CATALOG_SPEC_NOT_FOUND", "该商品未登记此规格参数。", 404)
        spec_val, spec_attr = row[0], row[1]

    links = (
        await session.scalars(
            select(DocumentLink).where(DocumentLink.sku_id == sku_id).order_by(DocumentLink.id)
        )
    ).all()

    matched_link: DocumentLink | None = None
    if spec_val is not None:
        allowed = set(await session.scalars(published_spec_links().select_from(SpecValue).where(
            SpecValue.sku_id == sku_id, SpecValue.attribute_id == payload.attribute_id)))
        links = [link for link in links if link.id in allowed]
        if not links:
            raise PlatformError("CATALOG_SPEC_NOT_FOUND", "规格依据已变化，请刷新商品。", 404)
    if payload.document_id:
        matched_link = next(
            (l for l in links if l.id == payload.document_id or l.document_id == payload.document_id),
            None,
        )
        if matched_link is None:
            raise PlatformError("CATALOG_SPEC_NOT_FOUND", "所选资料不属于当前商品或规格。", 404)
    if matched_link is None:
        if len(links) != 1:
            raise PlatformError("CATALOG_SPEC_NOT_FOUND", "请指定当前商品的明确资料。", 404)
        matched_link = links[0]

    doc_sha = (
        (spec_val.source_document_sha256 if spec_val else None)
        or (matched_link.source_document_sha256 if matched_link else None)
    )
    access = await resolve_document_access(session, settings, owner_id, matched_link, doc_sha)

    target_page = payload.page or (spec_val.page_start if spec_val and spec_val.page_start else 1)
    if access["page_count"] and target_page > access["page_count"]:
        raise PlatformError("INVALID_PREVIEW_PAGE", "请求页码超出文档总页数。", 422)

    anchors: list[SpecEvidenceAnchor] = []
    if spec_val is not None and access["original_available"]:
        anchors = list(
            (
                await session.scalars(
                    select(SpecEvidenceAnchor)
                    .where(
                        SpecEvidenceAnchor.sku_id == sku_id,
                        SpecEvidenceAnchor.attribute_id == spec_val.attribute_id,
                        SpecEvidenceAnchor.page_number == target_page,
                        SpecEvidenceAnchor.document_sha256 == access["sha256"],
                        SpecEvidenceAnchor.revision_id == access["revision_id"],
                    )
                    .order_by(SpecEvidenceAnchor.id)
                )
            ).all()
        )

    highlights = [
        {
            "anchor_id": a.id,
            "page": a.page_number,
            "bbox": [float(a.bbox_x1), float(a.bbox_y1), float(a.bbox_x2), float(a.bbox_y2)],
            "label": f"{spec_attr.label} · {_format_spec_value(spec_attr, spec_val)}" if spec_attr and spec_val else "",
            "matched_text": a.matched_text,
            "confidence": float(a.confidence) if a.confidence is not None else None,
        }
        for a in anchors
        if a.anchor_mode == "bbox"
        and a.bbox_x1 is not None
        and a.bbox_y1 is not None
        and a.bbox_x2 is not None
        and a.bbox_y2 is not None
    ]

    # Sibling specs in the same document
    all_specs = (
        await session.execute(
            select(SpecValue, SpecAttribute)
            .join(SpecAttribute, SpecAttribute.id == SpecValue.attribute_id)
            .where(SpecValue.sku_id == sku_id, *located_specification())
            .order_by(SpecAttribute.display_order, SpecAttribute.id)
        )
    ).all()
    doc_title = (
        (matched_link.title if matched_link else None)
        or (spec_val.source_title if spec_val else None)
        or "关联技术资料"
    )
    sibling_specs = [
        {
            "attribute_id": sv.attribute_id,
            "label": sa.label,
            "page": sv.page_start,
            "anchor_mode": "page_text",
        }
        for sv, sa in all_specs
        if (doc_sha and sv.source_document_sha256 == doc_sha)
        or (not sv.source_document_sha256 and sv.source_url and sv.source_url == matched_link.source_url)
    ][:30]

    official_url = (
        (spec_val.source_url if spec_val else None)
        or (matched_link.source_url if matched_link else None)
    )
    sha_short = (access["sha256"] or "")[:12] or None
    revision_short = (access["revision_id"] or "")[:12] or None

    product_description = None
    sku_row = await session.scalar(select(Sku).where(Sku.id == sku_id))
    if sku_row is not None:
        product_row = await session.scalar(select(Product).where(Product.id == sku_row.product_id))
        if product_row and product_row.description:
            product_description = product_row.description.strip()

    excerpt_text = spec_val.source_excerpt if spec_val else (matched_link.basis if matched_link else None)
    description_context = None
    if product_description:
        match_start = product_description.find(excerpt_text) if excerpt_text else -1
        description_context = {
            "full_text": product_description,
            "match_start": match_start if match_start >= 0 else None,
            "match_end": (match_start + len(excerpt_text)) if (match_start >= 0 and excerpt_text) else None,
        }

    if access["original_available"] and access["document_id"] and access["revision_id"]:
        expires = int(time.time()) + _TICKET_TTL_SECONDS
        def media_url(figure=""):
            scope = json.dumps([owner_id, matched_link.id, sku_id, payload.attribute_id or "", figure])
            sig = catalog_page_signature(settings, access["document_id"], access["revision_id"], target_page, scope, expires)
            qs = urlencode({"rev": access["revision_id"], "expires": expires, "sig": sig,
                            "link": matched_link.id, "sku": sku_id, "attr": payload.attribute_id or "", "figure": figure})
            return f"/api/v1/catalog/evidence-pages/{access['document_id']}/{target_page}/content?{qs}"

        signed_url = media_url()
        figures = []
        if settings.knowledge_figures_enabled:
            assets = await session.scalars(select(KnowledgeFigureAsset).where(
                KnowledgeFigureAsset.document_id == access['document_id'], KnowledgeFigureAsset.revision_id == access['revision_id'],
                KnowledgeFigureAsset.page_number == target_page, KnowledgeFigureAsset.status == 'active'
            ).order_by(KnowledgeFigureAsset.figure_index).limit(6))
            figures = [dict(caption=asset.caption, page=target_page, signed_url=media_url(asset.id)) for asset in assets]
        anchor_mode = "bbox" if highlights else "page_text"
        degrade_reason = None if highlights else "BBOX_UNAVAILABLE"
        return {
            "sku_id": sku_id,
            "attribute_id": spec_val.attribute_id if spec_val else None,
            "attribute_label": spec_attr.label if spec_attr else None,
            "extracted_value": _format_spec_value(spec_attr, spec_val) if spec_attr and spec_val else None,
            "evidence_tier": "published_original",
            "evidence_tier_label": "已归档原件页图",
            "preview_mode": "page_image",
            "figures": figures,
            "anchor_mode": anchor_mode,
            "original_available": True,
            "degrade_reason": degrade_reason,
            "document": {
                "document_id": access["document_id"],
                "revision_id": access["revision_id"],
                "revision_short": revision_short,
                "title": doc_title,
                "sha256_short": sha_short,
                "page_count": access["page_count"],
                "current_page": target_page,
                "page_start": spec_val.page_start if spec_val else target_page,
                "page_end": spec_val.page_end if spec_val else target_page,
                "official_url": vendor_url(official_url),
            },
            "render": {
                "signed_url": signed_url,
                "expires_at": datetime.fromtimestamp(expires, UTC).isoformat(),
                "mime_type": "image/webp",
            },
            "highlights": highlights,
            "ocr_text_fallback": excerpt_text,
            "product_description_context": description_context,
            "sibling_specs_in_doc": sibling_specs,
        }

    # Mode C: uniform anti-enumeration degradation
    is_desc_origin = bool(description_context and description_context.get("match_start") is not None)
    return {
        "sku_id": sku_id,
        "attribute_id": spec_val.attribute_id if spec_val else None,
        "attribute_label": spec_attr.label if spec_attr else None,
        "extracted_value": _format_spec_value(spec_attr, spec_val) if spec_attr and spec_val else None,
        "evidence_tier": "description_excerpt" if is_desc_origin else "catalog_source",
        "evidence_tier_label": "商品简介原文依据" if is_desc_origin else "目录登记来源",
        "preview_mode": "excerpt_only",
        "anchor_mode": "excerpt_only",
        "original_available": False,
        "degrade_reason": "ORIGINAL_NOT_ACCESSIBLE",
        "document": {
            "document_id": None,
            "revision_id": None,
            "revision_short": (matched_link.revision_id[:12] if matched_link and matched_link.confirmed and matched_link.access_scope == "public_catalog" and matched_link.revision_id else None),
            "title": doc_title,
            "sha256_short": sha_short,
            "page_count": None,
            "current_page": target_page,
            "page_start": spec_val.page_start if spec_val else None,
            "page_end": spec_val.page_end if spec_val else None,
            "official_url": vendor_url(official_url),
        },
        "render": None,
        "highlights": [],
        "ocr_text_fallback": excerpt_text,
        "product_description_context": description_context,
        "sibling_specs_in_doc": sibling_specs,
    }


def _render_pdf_page_to_webp(settings, document_id, page_number):
    import pypdfium2 as pdfium
    stream, _ = open_original(settings.knowledge_original_dir, document_id, settings.knowledge_original_max_bytes)
    with stream:
        pdf = pdfium.PdfDocument(stream)
        try:
            if not 1 <= page_number <= len(pdf):
                raise PlatformError("INVALID_PREVIEW_PAGE", "请求页码超出文档总页数。", 422)
            page = pdf[page_number - 1]
            scale = min(2.0, 2400 / max(page.get_size()))
            output = io.BytesIO()
            page.render(scale=scale).to_pil().save(output, format="WEBP", quality=82)
            return output.getvalue()
        finally:
            pdf.close()


async def read_evidence_page_content(
    session: AsyncSession,
    settings: Any,
    owner_id: str,
    document_id: str,
    page: int,
    rev: str,
    expires: int,
    sig: str,
    *, link: str, sku: str, attr: str, figure: str, original_gate: asyncio.Semaphore,
) -> tuple[bytes, dict[str, str]]:
    scope = json.dumps([owner_id, link, sku, attr, figure])
    verify_page_signature(settings, document_id, rev, page, scope, expires, sig)
    current = await session.scalar(select(DocumentLink).where(DocumentLink.sku_id == sku, DocumentLink.id == link,
        DocumentLink.document_id == document_id, DocumentLink.revision_id == rev))
    if current and attr:
        current = current if await session.scalar(select(SpecValue.attribute_id).where(
            SpecValue.sku_id == sku, SpecValue.attribute_id == attr, *located_specification(),
            exists(published_spec_links().where(DocumentLink.id == link)))) else None
    if not current or not (await resolve_document_access(session, settings, owner_id, current))["original_available"]:
        raise PlatformError("EVIDENCE_SIGNATURE_EXPIRED", "资料关联或访问权限已变化。", 403)
    try:
        async with asyncio.timeout(15):
            async with original_gate or asyncio.Semaphore(1):
                if figure:
                    asset = await session.scalar(select(KnowledgeFigureAsset).where(
                        KnowledgeFigureAsset.id == figure, KnowledgeFigureAsset.document_id == document_id,
                        KnowledgeFigureAsset.revision_id == rev, KnowledgeFigureAsset.page_number == page,
                        KnowledgeFigureAsset.status == 'active'))
                    if not asset or not settings.knowledge_figures_enabled:
                        raise PlatformError("RESOURCE_NOT_FOUND", "图示已不可用。", 404)
                    data = await asyncio.to_thread(read_asset, settings, asset)
                    return data, {**ORIGINAL_HEADERS, "Content-Type": asset.mime_type}
                data = await asyncio.to_thread(_render_pdf_page_to_webp, settings, document_id, page)
                return data, ORIGINAL_HEADERS
    except PlatformError:
        raise
    except TimeoutError:
        raise PlatformError("ORIGINAL_BUSY", "原件渲染繁忙，请稍候重试。", 429) from None
    except Exception:
        raise PlatformError("EVIDENCE_RENDER_UNAVAILABLE", "页图暂不可用，请查看摘录。", 503) from None
