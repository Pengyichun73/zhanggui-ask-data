import base64
import binascii
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Header, Path, Query, Request
from fastapi.responses import Response
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from zhanggui.admin.authorization import management_allowed
from zhanggui.api.dependencies import get_owner_id
from zhanggui.api.routes.catalog import SkuId
from zhanggui.catalog.admin_schemas import CreateProduct, UpdateGallery, UpdateProduct, UploadImage, VersionCommand
from zhanggui.catalog.management import CatalogManagement, gallery_value
from zhanggui.catalog.media import MAX_IMAGE_BYTES, read_media
from zhanggui.catalog.media_models import CatalogAdminCommand, CatalogImage
from zhanggui.catalog.models import Sku
from zhanggui.catalog.admin_schemas import ReviewDocument, ReviewSpec
from zhanggui.catalog.governance import governance_page
from zhanggui.catalog.service import translate_catalog_error
from zhanggui.core.async_io import blocking_io
from zhanggui.core.errors import PlatformError

router = APIRouter(prefix="/catalog", tags=["catalog-management"])
ImageId = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]
CommandKey = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,128}$")]


def can_manage(settings, owner) -> bool:
    return settings.catalog_management_enabled and owner in {value.strip() for value in settings.catalog_admin_owner_ids.split(",") if value.strip()}


async def administrator(request: Request, owner: str = Depends(get_owner_id)) -> str:
    settings = request.app.state.settings
    if not settings.catalog_management_enabled or not await management_allowed(request, owner, "catalog.manage", can_manage(settings, owner)):
        raise PlatformError("CATALOG_ADMIN_REQUIRED", "当前身份没有商品管理权限，或管理能力尚未开放。", 403)
    check_admin_origin(request, "x-catalog-intent", "catalog-admin.v1")
    return owner


def check_admin_origin(request: Request, header: str, intent: str) -> None:
    settings = request.app.state.settings
    if request.method not in {"GET", "HEAD"}:
        origins = {value.strip() for value in settings.catalog_admin_origins.split(",") if value.strip()}
        for origin in origins:
            try:
                parsed = urlsplit(origin)
                valid = (bool(parsed.hostname) and not parsed.username and not parsed.password
                    and not parsed.path and not parsed.query and not parsed.fragment
                    and (parsed.scheme == "https" or parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}))
                parsed.port
            except ValueError:
                valid = False
            if not valid:
                raise PlatformError("CATALOG_ADMIN_CONFIG_INVALID", "商品管理来源白名单配置无效，请维护者核对。", 503)
        if request.headers.get("origin") not in origins or request.headers.get(header) != intent:
            raise PlatformError("CATALOG_ORIGIN_FORBIDDEN", "管理请求来源未通过校验。", 403)


def manager(request, owner):
    if request.app.state.session_factory is None:
        raise PlatformError("DEPENDENCY_UNAVAILABLE", "管理能力需要平台数据库。", 503)
    return CatalogManagement(request.app.state.session_factory, request.app.state.settings, owner)


async def write_operation(operation, *, invalidate_cache=None):
    try:
        result = await operation
        if invalidate_cache is not None:
            await invalidate_cache.delete_prefix("catalog:")
        return result
    except SQLAlchemyError as error:
        raise translate_catalog_error(error) from None
    except OSError:
        raise PlatformError("CATALOG_MEDIA_UNAVAILABLE", "本机图片存储不可写，目录变更未完成，请重新读取状态。", 503) from None


@router.get("/access")
async def access(request: Request, owner: str = Depends(get_owner_id)):
    settings = request.app.state.settings
    cache = getattr(request.app.state, "cache", None)
    async def load():
        permitted = settings.catalog_management_enabled and await management_allowed(request, owner, "catalog.manage", can_manage(settings, owner))
        return {"can_manage": bool(permitted), "media_enabled": settings.catalog_media_enabled}
    if cache is not None:
        return await cache.get_or_set(f"access:{owner}:catalog", 45, load)
    return await load()


@router.get("/admin/commands/{key}")
async def command_receipt(key: CommandKey, request: Request, owner: str = Depends(administrator)):
    async def read():
        async with manager(request, owner).sessions() as session:
            record = await session.get(CatalogAdminCommand, (owner, key))
            return {"found": False} if record is None else {"found": True, "operation": record.operation, "result": record.result_json}
    return await write_operation(read())


@router.post("/admin/products")
async def create_product(payload: CreateProduct, request: Request, owner: str = Depends(administrator)):
    return await write_operation(manager(request, owner).create(payload), invalidate_cache=getattr(request.app.state, "cache", None))


@router.get('/admin/governance')
async def governance(request: Request, offset: int = Query(0, ge=0, le=1000000), owner: str = Depends(administrator)):
    async def read():
        async with manager(request, owner).sessions() as session, session.begin():
            return await governance_page(session, request.app.state.settings, offset)
    return await write_operation(read())


@router.put('/admin/skus/{sku_id}/specifications/{attribute_id}')
async def review_specification(sku_id: SkuId, attribute_id: SkuId, payload: ReviewSpec, request: Request, owner: str = Depends(administrator)):
    return await write_operation(manager(request, owner).review_spec(sku_id, attribute_id, payload), invalidate_cache=getattr(request.app.state, "cache", None))


@router.put('/admin/skus/{sku_id}/documents/{link_id}')
async def review_document(sku_id: SkuId, link_id: SkuId, payload: ReviewDocument, request: Request, owner: str = Depends(administrator)):
    return await write_operation(manager(request, owner).review_document(sku_id, link_id, payload), invalidate_cache=getattr(request.app.state, "cache", None))


@router.put("/admin/skus/{sku_id}")
async def update_product(sku_id: SkuId, payload: UpdateProduct, request: Request, owner: str = Depends(administrator)):
    return await write_operation(manager(request, owner).update(sku_id, payload), invalidate_cache=getattr(request.app.state, "cache", None))


@router.get("/admin/skus/{sku_id}/gallery")
async def gallery(sku_id: SkuId, request: Request, owner: str = Depends(administrator)):
    if not request.app.state.settings.catalog_media_enabled:
        raise PlatformError("CATALOG_MEDIA_DISABLED", "图库尚未开放。", 503)
    async def read():
        async with manager(request, owner).sessions() as session, session.begin():
            sku = await session.get(Sku, sku_id)
            if sku is None:
                raise PlatformError("CATALOG_SKU_NOT_FOUND", "商品不存在。", 404)
            return await gallery_value(session, sku)
    return await write_operation(read())


@router.post("/admin/skus/{sku_id}/images")
async def upload_image(sku_id: SkuId, request: Request, metadata: str = Header(..., alias="X-Catalog-Image-Metadata", max_length=8192), owner: str = Depends(administrator)):
    if not request.app.state.settings.catalog_media_enabled:
        raise PlatformError("CATALOG_MEDIA_DISABLED", "图库尚未开放。", 503)
    try:
        payload = UploadImage.model_validate_json(base64.b64decode(metadata, altchars=b"-_", validate=True).decode("utf-8"))
    except (ValueError, UnicodeError, binascii.Error, ValidationError):
        raise PlatformError("CATALOG_IMAGE_METADATA_INVALID", "图片来源、许可或版本元信息无效。", 422) from None
    gate = request.app.state.catalog_media_gate
    if gate.locked():
        raise PlatformError("CATALOG_MEDIA_BUSY", "图片处理繁忙，请稍后使用原请求重试。", 429)
    async with gate:
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > MAX_IMAGE_BYTES:
                raise PlatformError("CATALOG_IMAGE_TOO_LARGE", "每张图片不得超过2MiB。", 413)
            data.extend(chunk)
        return await write_operation(manager(request, owner).upload(sku_id, payload, bytes(data), request.headers.get("content-type", "").split(";")[0]), invalidate_cache=getattr(request.app.state, "cache", None))


@router.put("/admin/skus/{sku_id}/gallery")
async def update_gallery(sku_id: SkuId, payload: UpdateGallery, request: Request, owner: str = Depends(administrator)):
    if not request.app.state.settings.catalog_media_enabled:
        raise PlatformError("CATALOG_MEDIA_DISABLED", "图库尚未开放。", 503)
    return await write_operation(manager(request, owner).reorder(sku_id, payload), invalidate_cache=getattr(request.app.state, "cache", None))


@router.delete("/admin/skus/{sku_id}/images/{image_id}")
async def delete_image(sku_id: SkuId, image_id: ImageId, payload: VersionCommand, request: Request, owner: str = Depends(administrator)):
    if not request.app.state.settings.catalog_media_enabled:
        raise PlatformError("CATALOG_MEDIA_DISABLED", "图库尚未开放。", 503)
    return await write_operation(manager(request, owner).delete(sku_id, image_id, payload), invalidate_cache=getattr(request.app.state, "cache", None))


@router.get("/images/{image_id}")
async def image(image_id: ImageId, request: Request, owner: str = Depends(get_owner_id)):
    if not request.app.state.settings.catalog_media_enabled:
        raise PlatformError("RESOURCE_NOT_FOUND", "图片读取未开放。", 404)
    async def read():
        async with manager(request, owner).sessions() as session:
            record = await session.scalar(select(CatalogImage).where(CatalogImage.id == image_id))
        if record is None:
            raise PlatformError("RESOURCE_NOT_FOUND", "图片不存在或已移除。", 404)
        return await blocking_io(read_media, request.app.state.settings, record)
    gate = request.app.state.catalog_image_read_gate
    if gate.locked():
        raise PlatformError("CATALOG_MEDIA_BUSY", "图片读取繁忙，请稍后重试。", 429)
    async with gate:
        data = await write_operation(read())
    return Response(data, media_type="image/webp", headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'"})


@router.get("/admin/canonical-dictionary")
async def get_canonical_dictionary(request: Request, owner: str = Depends(administrator)):
    from zhanggui.catalog.canonical_dictionary import dictionary_summary
    return dictionary_summary()


@router.post("/admin/skus/{sku_id}/extract-specs")
async def extract_sku_specs(sku_id: SkuId, request: Request, owner: str = Depends(administrator)):
    from zhanggui.catalog.spec_extractor import extract_and_normalize_sku_specs
    body = {}
    try:
        raw = await request.body()
        if raw:
            body = await request.json()
    except Exception:
        body = {}
    extra_text = str(body.get("extra_text") or "")[:8000] if isinstance(body, dict) else ""

    async def run():
        async with manager(request, owner).sessions() as session:
            result = await extract_and_normalize_sku_specs(session, sku_id, extra_text=extra_text)
        if not result.get("found"):
            raise PlatformError("CATALOG_SKU_NOT_FOUND", "商品不存在。", 404)
        return result

    return await write_operation(run())


@router.post("/admin/skus/{sku_id}/apply-specs")
async def apply_sku_specs(sku_id: SkuId, request: Request, owner: str = Depends(administrator)):
    from sqlalchemy import text as sa_text
    from zhanggui.catalog.canonical_dictionary import resolve_canonical_key
    import hashlib, json, uuid
    from datetime import datetime, timezone

    body = await request.json()
    if not isinstance(body, dict) or not isinstance(body.get("items"), list):
        raise PlatformError("INVALID_PAYLOAD", "请提供有效的规格提案列表。", 422)
    expected_version = body.get("expected_catalog_version")
    from zhanggui.catalog.grounding import grounded_value
    if len(body['items']) > 50:
        raise PlatformError('INVALID_PAYLOAD', '一次最多核对 50 个候选。', 422)
    items = body['items']

    async def run():
        async with manager(request, owner).sessions() as session, session.begin():
            sku_row = (await session.execute(sa_text("""
                SELECT s.id, s.catalog_version, p.category_id
                FROM catalog_skus s
                JOIN catalog_products p ON p.id = s.product_id
                WHERE s.id = :id FOR UPDATE
            """), {"id": sku_id})).mappings().first()
            if not sku_row:
                raise PlatformError("CATALOG_SKU_NOT_FOUND", "商品不存在。", 404)
            if isinstance(expected_version, int) and sku_row["catalog_version"] != expected_version:
                raise PlatformError("CATALOG_VERSION_CONFLICT", "商品目录版本已变化，请重新读取后再提交。", 409)

            cat_id = sku_row["category_id"]
            product_description = (await session.execute(sa_text("""
                SELECT p.description
                FROM catalog_products p
                JOIN catalog_skus s ON s.product_id = p.id
                WHERE s.id = :id
            """), {"id": sku_id})).scalar_one_or_none() or ""
            applied = 0
            pending = []
            candidates = {}
            for item in items:
                if not isinstance(item, dict):
                    continue
                raw_key = str(item.get("raw_key") or item.get("display_label") or "").strip()[:128]
                raw = item.get('raw_value')
                raw_val = str(raw if raw is not None else '').strip()
                if len(raw_val) > 512 or not all(isinstance(item.get(key), (str, type(None))) for key in
                        ('source_document_sha256', 'source_url', 'source_excerpt')):
                    pending.append(raw_key)
                    continue
                if not raw_key or not raw_val:
                    continue
                definition, _ = resolve_canonical_key(raw_key, cat_id)
                if not definition or item.get('canonical_key') not in (None, '', definition.canonical_key):
                    pending.append(raw_key)
                    continue
                ckey = definition.canonical_key
                matches = (await session.execute(sa_text("""
                    SELECT id, value_type, canonical_unit FROM catalog_spec_attributes
                    WHERE category_id=:cat AND (`key`=:key OR label=:label)
                """), {'cat': cat_id, 'key': ckey, 'label': definition.display_label})).mappings().all()
                if len(matches) != 1:
                    pending.append(raw_key)
                    continue
                attr_id, value_type, canonical_unit = matches[0].values()
                if value_type != 'number' and canonical_unit is not None:
                    pending.append(raw_key)
                    continue
                source_excerpt = str(item.get('source_excerpt') or '').strip()
                source_sha = item.get('source_document_sha256') or None
                source_url = item.get('source_url') or None
                result = grounded_value(ckey, raw_val, source_excerpt, value_type, canonical_unit)
                if result is None or not source_excerpt or len(source_excerpt) > 2048:
                    pending.append(raw_key)
                    continue
                if source_sha or source_url:
                    anchor = (await session.execute(sa_text("""
                        SELECT DISTINCT kd.sha256, dl.title, dl.source_url, anchor.page_number
                        FROM catalog_document_links dl
                        JOIN knowledge_ingest_documents kd ON kd.id=dl.document_id AND kd.published_revision_id=dl.revision_id
                        JOIN knowledge_ingest_revisions kr ON kr.id=dl.revision_id AND kr.document_id=kd.id
                        JOIN knowledge_ingest_sources ks ON ks.published_sha256=kd.id
                        JOIN catalog_spec_evidence_anchors anchor ON anchor.sku_id=dl.sku_id AND anchor.attribute_id=:attr
                            AND anchor.revision_id=kr.id AND anchor.document_sha256=kd.sha256
                        WHERE dl.sku_id=:sku AND dl.confirmed=1 AND kr.status='published'
                          AND (dl.source_document_sha256 IS NULL OR dl.source_document_sha256=kd.sha256)
                          AND (:sha IS NULL OR kd.sha256=:sha) AND (:url IS NULL OR dl.source_url=:url)
                          AND LOCATE(CAST(:excerpt AS BINARY), CAST(anchor.matched_text AS BINARY))>0
                    """), dict(sku=sku_id, attr=attr_id, sha=source_sha, url=source_url, excerpt=source_excerpt))).all()
                    if len(anchor) != 1:
                        pending.append(raw_key)
                        continue
                    source_sha, title, source_url, page = anchor[0]
                elif source_excerpt in product_description:
                    title, page = '商品目录简介', None
                else:
                    pending.append(raw_key)
                    continue
                candidates.setdefault(attr_id, []).append((ckey, raw_key, raw_val, value_type, canonical_unit,
                    result, source_excerpt, source_sha, source_url, title, page))
            for attr_id, group in candidates.items():
                if len({entry[5] for entry in group}) > 1:
                    pending.append(attr_id)
                    continue
                (ckey, raw_key, raw_val, value_type, canonical_unit, result, source_excerpt,
                 source_sha, source_url, title, page) = max(group, key=lambda entry: bool(entry[7]))
                current = (await session.execute(sa_text("""
                    SELECT quality, numeric_value, boolean_value, text_value, source_url, source_document_sha256
                    FROM catalog_spec_values WHERE sku_id=:sku AND attribute_id=:attr FOR UPDATE
                """), dict(sku=sku_id, attr=attr_id))).mappings().first()
                if current and current['quality'] != 'unknown':
                    if result != current[{'number':'numeric_value','boolean':'boolean_value','text':'text_value'}[value_type]]:
                        pending.append(attr_id)
                        continue
                    if current['source_document_sha256'] or not source_sha:
                        continue
                numeric_value = result if value_type == 'number' else None
                boolean_value = result if value_type == 'boolean' else None
                text_value = result if value_type == 'text' else None
                await session.execute(sa_text("""
                    INSERT INTO catalog_spec_values
                    (sku_id, attribute_id, canonical_key, raw_key, match_method, confidence, quality,
                     numeric_value, text_value, boolean_value, raw_value, raw_unit,
                     source_title, source_url, source_document_sha256, source_excerpt, page_start, page_end)
                    VALUES
                    (:sid, :aid, :ckey, :rkey, :method, :conf, 'known',
                     :nval, :tval, :bval, :rval, :unit,
                     :stitle, :surl, :ssha, :excerpt, :pstart, :pend)
                    ON DUPLICATE KEY UPDATE
                        canonical_key = VALUES(canonical_key),
                        raw_key = VALUES(raw_key),
                        match_method = VALUES(match_method),
                        confidence = VALUES(confidence),
                        quality = 'known',
                        numeric_value = VALUES(numeric_value),
                        text_value = VALUES(text_value),
                        boolean_value = VALUES(boolean_value),
                        raw_value = VALUES(raw_value),
                        raw_unit = VALUES(raw_unit),
                        source_title = VALUES(source_title),
                        source_url = VALUES(source_url),
                        source_document_sha256 = VALUES(source_document_sha256),
                        source_excerpt = VALUES(source_excerpt),
                        page_start = VALUES(page_start),
                        page_end = VALUES(page_end)
                """), {
                    "sid": sku_id,
                    "aid": attr_id,
                    "ckey": ckey,
                    "rkey": raw_key,
                    "method": "reviewed_extract", "conf": None,
                    "nval": numeric_value,
                    "tval": text_value[:255] if text_value else None,
                    "bval": boolean_value,
                    "rval": raw_val[:512],
                    "unit": canonical_unit,
                    "stitle": title,
                    "surl": source_url,
                    "ssha": source_sha,
                    "excerpt": source_excerpt,
                    "pstart": page, "pend": page,
                })
                applied += 1

            if not applied:
                return dict(sku_id=sku_id, applied=0, pending=pending, catalog_version=sku_row['catalog_version'])
            new_ver = sku_row["catalog_version"] + 1
            await session.execute(sa_text("UPDATE catalog_skus SET catalog_version = :v WHERE id = :id"), {"v": new_ver, "id": sku_id})
            audit_id = uuid.uuid4().hex
            summary = json.dumps({"sku_id": sku_id, "applied_specs": applied, "catalog_version": new_ver}, ensure_ascii=False)
            await session.execute(sa_text("""
                INSERT INTO admin_audit_logs
                (id, actor_owner_id, action, target_type, target_id, command_ref, request_hash, summary_json, created_at)
                VALUES (:id, :actor, 'catalog.spec.review', 'catalog_sku', :sid, :cmd, :rhash, :summary, :now)
            """), {
                "id": audit_id,
                "actor": owner,
                "sid": sku_id,
                "cmd": f"dyn-spec-{audit_id[:12]}",
                "rhash": hashlib.sha256(summary.encode()).hexdigest(),
                "summary": summary,
                "now": datetime.now(timezone.utc).replace(tzinfo=None),
            })
            return {"sku_id": sku_id, "applied": applied, "pending": pending, "catalog_version": new_ver}

    return await write_operation(run(), invalidate_cache=getattr(request.app.state, "cache", None))


@router.post("/admin/skus/{sku_id}/enrich")
async def enrich_sku_with_llm(
    sku_id: SkuId,
    request: Request,
    payload: dict | None = None,
    owner: str = Depends(administrator),
):
    import hashlib
    import json
    import re
    import uuid
    from datetime import datetime, timezone
    import httpx
    from sqlalchemy import text as sa_text
    settings = request.app.state.settings
    base_url = (settings.llm_base_url or "http://host.docker.internal:3425/v1").rstrip("/")
    model = settings.llm_model or "group/project-ai"
    api_key = settings.llm_api_key.get_secret_value() if getattr(settings, "llm_api_key", None) else ""

    async def run():
        async with manager(request, owner).sessions() as session:
            sku_row = (await session.execute(sa_text("""
                SELECT s.id AS sku_id, p.id AS product_id, p.brand, p.name, s.model_code,
                       p.category_id, c.name AS category_name, p.description, s.catalog_version
                FROM catalog_skus s
                JOIN catalog_products p ON p.id = s.product_id
                JOIN catalog_categories c ON c.id = p.category_id
                WHERE s.id = :sid
            """), {"sid": sku_id})).mappings().first()
            if sku_row is None:
                raise PlatformError("CATALOG_SKU_NOT_FOUND", "商品不存在或未登记。", 404)

            known_rows = (await session.execute(sa_text("""
                SELECT a.label, v.raw_value, v.text_value, v.numeric_value
                FROM catalog_spec_values v
                JOIN catalog_spec_attributes a ON a.id = v.attribute_id
                WHERE v.sku_id = :sid AND v.quality = 'known'
            """), {"sid": sku_id})).mappings().all()

        known_map = {
            r["label"]: (r["raw_value"] or r["text_value"] or (str(r["numeric_value"]) if r["numeric_value"] is not None else ""))
            for r in known_rows
        }
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        system_prompt = (
            "你是企业级商品知识库编目与规格抽取专家。根据给定商品信息严格输出单个 JSON 对象："
            '{"description": "90~120字客观准确中文简介，含定位、核心规格与适用场景", '
            '"extracted_specs": [{"key": "标准中文属性名", "value": "规格值"}]}。'
            "严禁编造虚假参数，只输出纯 JSON。"
        )
        user_prompt = (
            f"品牌: {sku_row['brand']}\n商品名称: {sku_row['name']}\n型号: {sku_row['model_code']}\n"
            f"类目: {sku_row['category_name']} ({sku_row['category_id']})\n"
            f"已核实规格: {json.dumps(known_map, ensure_ascii=False)}"
        )
        try:
            async with httpx.AsyncClient() as client:
                resp = await client.post(
                    f"{base_url}/chat/completions",
                    headers=headers,
                    json={
                        "model": model,
                        "temperature": 0.2,
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                    },
                    timeout=50.0,
                )
                resp.raise_for_status()
                content = resp.json()["choices"][0]["message"]["content"].strip()
        except Exception as exc:
            raise PlatformError("LLM_ENRICH_FAILED", f"大模型简介与规格抽取失败：{exc}", 502) from None

        match = re.search(r"\{.*\}", content, re.S)
        parsed = json.loads(match.group(0)) if match else {}
        new_desc = str(parsed.get("description") or "").strip()
        extracted = parsed.get("extracted_specs") or []

        async with manager(request, owner).sessions() as session, session.begin():
            final_desc = sku_row["description"] or ""
            desc_updated = False

            specs_added = attrs_added = 0
            new_ver = sku_row["catalog_version"]

            audit_id = uuid.uuid4().hex
            summary = json.dumps({"sku_id": sku_id, "desc_updated": desc_updated, "specs_added": specs_added, "attrs_added": attrs_added}, ensure_ascii=False)
            await session.execute(sa_text("""
                INSERT INTO admin_audit_logs
                (id, actor_owner_id, action, target_type, target_id, command_ref, request_hash, summary_json, created_at)
                VALUES (:id, :actor, 'catalog.spec.llm_enrich', 'catalog_sku', :sid, :cmd, :rhash, :summary, :now)
            """), {
                "id": audit_id, "actor": owner, "sid": sku_id, "cmd": f"enrich-{audit_id[:12]}",
                "rhash": hashlib.sha256(summary.encode()).hexdigest(), "summary": summary,
                "now": datetime.now(timezone.utc).replace(tzinfo=None),
            })
            return {
                "sku_id": sku_id,
                "catalog_version": new_ver,
                "description_updated": desc_updated,
                "description": final_desc,
                "suggested_description": new_desc[:1000],
                "specs_added": specs_added,
                "pending_candidates": extracted,
                "attrs_added": attrs_added,
            }

    return await write_operation(run(), invalidate_cache=getattr(request.app.state, "cache", None))


@router.get("/admin/evidence-audit")
async def catalog_evidence_audit(request: Request, owner: str = Depends(administrator)):
    """Read-only live catalog evidence & media governance audit summary for administrators."""
    from sqlalchemy import text as sa_text

    async with manager(request, owner).sessions() as session:
        sku_stats = (await session.execute(sa_text("""
            SELECT COUNT(*) AS total_skus,
                   SUM(CASE WHEN COALESCE(v.cnt, 0) = 0 THEN 1 ELSE 0 END) AS zero_spec_skus
            FROM catalog_skus s
            LEFT JOIN (
                SELECT sku_id, COUNT(*) AS cnt FROM catalog_spec_values WHERE quality = 'known' GROUP BY sku_id
            ) v ON v.sku_id = s.id
        """))).mappings().first()

        spec_stats = (await session.execute(sa_text("""
            SELECT COUNT(*) AS total_spec_rows,
                   SUM(CASE WHEN quality = 'known' THEN 1 ELSE 0 END) AS known_rows,
                   SUM(CASE WHEN quality = 'known' AND source_document_sha256 IS NOT NULL THEN 1 ELSE 0 END) AS with_document_sha256,
                   SUM(CASE WHEN quality = 'known' AND page_start IS NOT NULL THEN 1 ELSE 0 END) AS with_page_number,
                   SUM(CASE WHEN quality = 'known' AND match_method IS NOT NULL THEN 1 ELSE 0 END) AS semantic_extracted_rows,
                   SUM(CASE WHEN quality = 'unknown' THEN 1 ELSE 0 END) AS unknown_rows
            FROM catalog_spec_values
        """))).mappings().first()

        anchor_stats = (await session.execute(sa_text("""
            SELECT COUNT(*) AS total_anchors,
                   COUNT(DISTINCT sku_id) AS skus_with_anchors,
                   SUM(CASE WHEN anchor_mode = 'bbox' THEN 1 ELSE 0 END) AS bbox_anchors
            FROM catalog_spec_evidence_anchors
        """))).mappings().first()

        tag_stats = {"total_tag_links": 0, "skus_with_tags": 0}
        try:
            t_row = (await session.execute(sa_text("""
                SELECT COUNT(*) AS total_tag_links, COUNT(DISTINCT sku_id) AS skus_with_tags
                FROM catalog_sku_tags
            """))).mappings().first()
            if t_row:
                tag_stats = {k: int(v or 0) for k, v in dict(t_row).items()}
        except SQLAlchemyError:
            pass

        fig_stats = (await session.execute(sa_text("""
            SELECT COUNT(DISTINCT f.id) AS matched_active_figures,
                   COUNT(DISTINCT d.sku_id) AS skus_with_figures
            FROM knowledge_figure_assets f
            JOIN catalog_document_links d
              ON d.document_id = f.document_id AND d.revision_id = f.revision_id AND d.confirmed = 1
            WHERE f.status = 'active'
        """))).mappings().first()

        total_skus = int((sku_stats or {}).get("total_skus") or 0)
        return {
            "schema_version": "catalog-evidence-audit.v1",
            "total_skus": total_skus,
            "zero_spec_skus": int((sku_stats or {}).get("zero_spec_skus") or 0),
            "spec_coverage_rate": round((total_skus - int((sku_stats or {}).get("zero_spec_skus") or 0)) / max(1, total_skus), 4),
            "semantic_tag_coverage_rate": round(tag_stats["skus_with_tags"] / max(1, total_skus), 4),
            "specifications": {k: int(v or 0) for k, v in dict(spec_stats or {}).items()},
            "evidence_anchors": {k: int(v or 0) for k, v in dict(anchor_stats or {}).items()},
            "semantic_tags": tag_stats,
            "matched_media_figures": {k: int(v or 0) for k, v in dict(fig_stats or {}).items()},
        }
