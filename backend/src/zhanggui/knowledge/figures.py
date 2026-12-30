import asyncio
import hashlib
import hmac
import re
import time
from dataclasses import replace
from datetime import UTC, datetime
from urllib.parse import urlencode

from zhanggui.analytics.providers import SiliconFlowReranker
from zhanggui.catalog.media import MAX_IMAGE_BYTES, minio_client
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.figure_semantics import is_non_substantive_figure, strip_figure_noise
from zhanggui.knowledge.media_resolver import figure_url

_VISUAL_INTENT_RE = re.compile(r"图|示意|曲线|趋势|外观|接线|面板|按键|结构|布局|覆盖|规格表|血氧|海拔|减额|特性")
_CAPTION_SYNONYMS = (
    (r"曲线|减额|特性|温度|降额", "曲线 减额 特性"),
    (r"趋势|血氧|海拔|心率|监控|健康", "趋势 血氧 海拔 监测"),
    (r"按键|按钮|触控|操作", "按键 触控 布局"),
    (r"面板|接口|网口|WAN|LAN|电源|硬件", "面板 接口 电源 规格"),
    (r"接线|连接|HDMI|键鼠|显示器", "接线 连接 HDMI"),
    (r"覆盖|天线|双频|信号|穿墙", "覆盖 天线"),
    (r"能做什么|有什么功能|主要功能|干什么用|用途|特点|特性|亮点|卖点|支持哪些|具备哪些|核心能力", "功能 特性 特点 卖点 产品特性 覆盖 应用 模式 监测 介绍"),
)


def _semantic_tokens(text: str) -> set[str]:
    return {
        t.casefold()
        for t in re.findall(r"[A-Za-z0-9]{2,}|[\u3400-\u9fff]{2,}", text or "")
        if len(t) >= 2
    }


def _lexical_figure_relevant(asset, chunk_text: str, query: str, entity_tokens: set[str] | None) -> bool:
    cleaned_caption = strip_figure_noise(asset.caption or "", entity_tokens)
    caption_tokens = _semantic_tokens(cleaned_caption)
    has_visual_intent = bool(_VISUAL_INTENT_RE.search(query))
    if not caption_tokens:
        return has_visual_intent and (asset.width or 0) >= 600 and (asset.height or 0) >= 400 and len(chunk_text.strip()) >= 30
    cleaned_query = strip_figure_noise(query, entity_tokens)
    query_tokens = _semantic_tokens(cleaned_query)
    for pattern, extra in _CAPTION_SYNONYMS:
        if re.search(pattern, query, re.IGNORECASE):
            query_tokens.update(_semantic_tokens(extra))
    if caption_tokens & query_tokens:
        return True
    cap_zh = "".join(re.findall(r"[\u3400-\u9fff]+", cleaned_caption))
    qry_zh = "".join(re.findall(r"[\u3400-\u9fff]+", cleaned_query))
    cap_bigrams = {cap_zh[i:i + 2] for i in range(max(0, len(cap_zh) - 1))}
    qry_bigrams = {qry_zh[i:i + 2] for i in range(max(0, len(qry_zh) - 1))}
    return bool(cap_bigrams & qry_bigrams)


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


async def gallery(settings, repo, chunks, context, *, query: str = "", entity_tokens: set[str] | None = None):
    ranges = [(chunk.document_id, chunk.revision_id, chunk.page_start, chunk.page_end) for chunk in chunks
              if chunk.revision_id and chunk.page_start and chunk.page_end]
    assets = await repo.list_figures_for_ranges(ranges)
    candidates: list[tuple[int, object, object, str]] = []
    seen: set[str] = set()
    for c_idx, chunk in enumerate(chunks):
        for asset in assets:
            if asset.id in seen or (asset.document_id, asset.revision_id) != (chunk.document_id, chunk.revision_id):
                continue
            if not (chunk.page_start or 0) <= asset.page_number <= (chunk.page_end or 0):
                continue
            if is_non_substantive_figure(asset.caption or "", asset.width, asset.height, entity_tokens):
                continue
            cleaned_caption = strip_figure_noise(asset.caption or "", entity_tokens)
            cleaned_body = strip_figure_noise((chunk.content or "")[:320], entity_tokens)
            fig_context = f"{cleaned_caption}\n{cleaned_body}".strip()
            candidates.append((c_idx, chunk, asset, fig_context))
            seen.add(asset.id)

    if not candidates:
        return chunks, []

    rerank_scores: dict[int, float] = {}
    if query and getattr(settings, "siliconflow_key", None):
        cleaned_query = strip_figure_noise(query, entity_tokens) or query
        try:
            async with asyncio.timeout(2.5):
                reranker = SiliconFlowReranker(settings)
                ranked = await reranker.rerank(cleaned_query, [c[3] for c in candidates], len(candidates))
                rerank_scores = {idx: float(score) for idx, score in ranked}
        except Exception:
            rerank_scores = {}

    accepted: list[tuple[float, int, object, object]] = []
    for idx, (c_idx, chunk, asset, _) in enumerate(candidates):
        r_score = rerank_scores.get(idx)
        lex_ok = _lexical_figure_relevant(asset, chunk.content or "", query, entity_tokens)
        if not query or (r_score is not None and r_score >= 0.20) or lex_ok:
            accepted.append((r_score if r_score is not None else (0.5 if lex_ok else 0.0), c_idx, chunk, asset))

    accepted.sort(key=lambda item: (-item[0], item[3].page_number))
    selected = accepted[:4]
    figures = []
    dir_by_chunk: dict[int, list[str]] = {}
    for number, (_, c_idx, chunk, asset) in enumerate(selected, start=1):
        dir_by_chunk.setdefault(c_idx, []).append(f'[图 {number} · P.{asset.page_number}] {asset.caption}')
        figures.append({
            'figureId': asset.id, 'figureNumber': number, 'documentId': asset.document_id,
            'revisionId': asset.revision_id, 'documentTitle': chunk.item_name or chunk.title, 'page': asset.page_number,
            'caption': asset.caption, 'mimeType': asset.mime_type, 'width': asset.width, 'height': asset.height,
            'mediaStatus': 'ready', 'url': figure_url(asset.id, asset.sha256, context.run_id),
            'citation': {'id': chunk.chunk_id, 'documentId': chunk.document_id, 'revisionId': chunk.revision_id,
                         'pageStart': chunk.page_start, 'pageEnd': chunk.page_end,
                         **({'relationType': chunk.relation_type, 'targetDocumentId': chunk.target_document_id,
                             'targetRevisionId': chunk.target_revision_id, 'effectiveScope': chunk.effective_scope} if chunk.relation_type else {})},
        })
    annotated = [
        replace(chunk, figure_directory=tuple(dir_by_chunk[c_idx])) if c_idx in dir_by_chunk else chunk
        for c_idx, chunk in enumerate(chunks)
    ]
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
