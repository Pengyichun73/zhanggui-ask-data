from dataclasses import dataclass
import math
import re
import unicodedata
from collections import Counter
from typing import Literal

from zhanggui.knowledge.repository import KnowledgeChunk
from zhanggui.knowledge.scope import canonical_text, model_codes, model_versions


_GENERIC_TITLE_STOPWORDS = frozenset({
    "datasheet", "manual", "psref", "user", "guide", "official", "web", "pdf",
    "router", "wireless", "dual", "band", "gigabit", "monitor", "display", "series",
    "用户手册", "使用指南", "使用说明", "说明书", "规格书", "技术规格", "维护参考手册", "官方",
})
_URL_NOISE_RE = re.compile(r"(?:www\.\S+|https?://\S+)", re.IGNORECASE)
_COPYRIGHT_NOISE_RE = re.compile(r"(?:copyright\s*©?\s*\d{4}.*|all rights reserved\.?)", re.IGNORECASE)


def entity_tokens_from_titles(titles: list[str] | tuple[str, ...]) -> set[str]:
    """Extract normalized brand/model/title boilerplate tokens so retrieval doesn't match bare product labels."""
    tokens: set[str] = set()
    for raw in titles:
        if not raw:
            continue
        text = canonical_text(str(raw))
        tokens.update(model_codes(text))
        tokens.update(model_versions(text).keys())
        for tok in re.findall(r"[a-z0-9]{2,24}|[\u3400-\u9fff]{2,8}", text):
            if tok in _GENERIC_TITLE_STOPWORDS:
                tokens.add(tok)
            elif len(tok) <= 12 and not any(ch.isdigit() for ch in tok) and re.fullmatch(r"[a-z]+", tok):
                tokens.add(tok)
    return {t for t in tokens if len(t) >= 2}


_TOC_HEADER_RE = re.compile(r"(?:table of contents|^contents\b|^目录\b|目\s*录)", re.IGNORECASE | re.MULTILINE)
_TOC_LINE_RE = re.compile(r"^.{2,75}(?:\.{2,}|\s{2,}|\s)\d{1,4}\s*$")


def is_toc_or_index_chunk(content: str) -> bool:
    """Detect Table-of-Contents / Index chunks that hoard every keyword without holding real answers."""
    text = content or ""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return False
    toc_lines = sum(1 for ln in lines if _TOC_LINE_RE.match(ln))
    if _TOC_HEADER_RE.search(text[:240]) and toc_lines >= 3:
        return True
    return len(lines) >= 6 and (toc_lines / len(lines)) >= 0.45


_PAGE_HEADER_DATE_RE = re.compile(
    r"(?:\b\d+\s+of\s+\d+\b|\b(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{1,2}\s*,?\s*\d{4}\b|product\s+specifications\s+reference)",
    re.IGNORECASE,
)


def is_low_info_label_chunk(content: str, entity_tokens: set[str] | None = None) -> bool:
    """Return True when chunk content is mostly just product name / URL / copyright / page numbers."""
    text = _URL_NOISE_RE.sub(" ", content or "")
    text = _COPYRIGHT_NOISE_RE.sub(" ", text)
    text = _PAGE_HEADER_DATE_RE.sub(" ", text)
    if entity_tokens:
        for tok in sorted(entity_tokens, key=len, reverse=True):
            text = re.sub(re.escape(tok), " ", text, flags=re.IGNORECASE)
    text = re.sub(r"[\d\s\-_/\\|.,;:!?()\[\]{}·•©®™\"'“”‘’、，。；：！？]+", "", text)
    return len(text) < 35


_TECHNICAL_QUERY_TERMS = (
    (r"输入源|输入信号|信号源", "Input Signal"),
    (r"输入端口|输入接口", "Input Port"),
    (r"原生分辨率", "Native Resolution"),
    (r"刷新率|垂直频率", "Refresh Rate Vertical Frequency"),
    (r"亮度", "Brightness"),
    (r"对比度", "Contrast"),
    (r"待机|休眠|电源指示灯|琥珀|无画面|黑屏", "Standby Suspend Power Indicator Amber Blank Power Management"),
    (r"无线网络|Wi[- ]?Fi|wifi", "Wi-Fi Wireless Network"),
    (r"WAN|LAN|网口|以太网口|网线口", "Interface WAN LAN Port Ethernet"),
    (r"速率|带宽|传输速率|千兆", "Mbps Gbps Data rate Speed Gigabit"),
    (r"恢复出厂|复位|重置", "Reset Factory Default Restore Settings"),
    (r"前后面板|面板|硬件结构|接口示意", "Front Panel Rear Panel Hardware Features Ports Layout"),
    (r"按键|按钮|触控|布局", "Button Functions Touchscreen Functions Controls Layout Swipe Tap"),
    (r"电源规格|电源适配器|供电", "Power Adapter DC Input Specifications Voltage"),
    (r"血氧|海拔|趋势", "Pulse Ox SpO2 Altitude Elevation Graph Trend"),
    (r"减额曲线|静态特性|降额", "Derating Curve Static Characteristics Temperature"),
    (r"配置无线|登录管理后台|管理界面|无线设置", "Wireless Setup Web Management Login SSID Router"),
    (r"屏幕尺寸|显示尺寸|尺寸", "Display Size Screen Dimension inches"),
    (r"分辨率", "Resolution Pixel"),
    (r"亮度", "Brightness cd/m2 nits"),
    (r"接线|连接.*电脑|键鼠", "Connection Cable HDMI Desktop Laptop Keyboard Mouse 线缆 接入 键盘 鼠标"),
)


def expand_technical_query(query: str) -> str:
    """Add bounded document terminology without inventing answer values."""
    normalized = unicodedata.normalize("NFKC", query).strip()
    terms = technical_query_terms(normalized)
    return query if not terms else normalized + " " + terms


def technical_query_terms(query: str) -> str:
    additions = [terms for pattern, terms in _TECHNICAL_QUERY_TERMS
                 if re.search(pattern, query, flags=re.IGNORECASE)]
    return " ".join(dict.fromkeys(" ".join(additions).split()))


@dataclass(frozen=True, slots=True)
class AdaptiveRetrievalProfile:
    strategy: Literal["exact_spec", "scenario_natural", "balanced"]
    dense_weight: float
    sparse_weight: float
    rrf_k: int
    reason: str


_EXACT_PROTOCOL_RE = re.compile(
    r"\b(?:HDMI|DP|DisplayPort|USB-?C|USB-?[AB]|RJ45|SFP|PoE\+?|WPA[23]|MU-MIMO|OFDMA|PD|PSREF|IPS|OLED|FHD|QHD|4K|Wi-?Fi\s*[567]|AX\d+|AC\d+|BE\d+|802\.11[a-z0-9/]*)\b",
    re.IGNORECASE,
)
_NUMERIC_UNIT_RE = re.compile(
    r"\d+(?:\.\d+)?\s*(?:[kmg]?hz|[tgmk]?bps|[kmg]?b|[cm]?m|kg|g|w|v|a|寸|兆|克|毫米|个|口)(?![a-z])",
    re.IGNORECASE,
)
_SCENARIO_NATURAL_RE = re.compile(
    r"适合|场景|用途|推荐|建议|怎么|如何|排查|为什么|注意|保养|使用|办公|居家|游戏|护眼|稳定|入门|对比|区别|优缺点|体验|噪音|发热|便携|能做什么|有什么功能|主要功能|干什么用|支持哪些|具备哪些|特性|特点|亮点|卖点|健康监测|功能介绍"
)


def classify_retrieval_query(
    query: str,
    *,
    base_rrf_k: int = 60,
    base_sparse_weight: float = 1.0,
) -> AdaptiveRetrievalProfile:
    """P36 adaptive query classifier for dynamic BM25 vs Dense RRF weighting."""
    exact_hits = len(model_codes(query)) + len(_EXACT_PROTOCOL_RE.findall(query)) + len(_NUMERIC_UNIT_RE.findall(query))
    scenario_hits = len(_SCENARIO_NATURAL_RE.findall(query))
    if exact_hits >= 2 or (exact_hits >= 1 and scenario_hits == 0):
        return AdaptiveRetrievalProfile(
            strategy="exact_spec",
            dense_weight=1.0,
            sparse_weight=round(base_sparse_weight * 0.75, 3),
            rrf_k=min(base_rrf_k, 45),
            reason=f"exact_hits={exact_hits},scenario_hits={scenario_hits}",
        )
    if scenario_hits >= 2 and exact_hits == 0:
        return AdaptiveRetrievalProfile(
            strategy="scenario_natural",
            dense_weight=1.35,
            sparse_weight=round(base_sparse_weight * 0.40, 3),
            rrf_k=base_rrf_k,
            reason=f"exact_hits={exact_hits},scenario_hits={scenario_hits}",
        )
    return AdaptiveRetrievalProfile(
        strategy="balanced",
        dense_weight=1.15,
        sparse_weight=round(base_sparse_weight * 0.60, 3),
        rrf_k=base_rrf_k,
        reason=f"exact_hits={exact_hits},scenario_hits={scenario_hits}",
    )


def sparse_weight_multiplier(query: str) -> float:
    technical_identifier = re.search(r"\b[A-Z][A-Z0-9.-]{1,11}\b", query)
    if model_codes(query) or technical_identifier:
        return 1.5
    if re.search(r"\d+(?:\.\d+)?\s*(?:[kmg]?hz|[tgmk]?bps|[kmg]?b|[cm]?m|kg|g|w|寸|兆|克|毫米|个|口)(?![a-z])", query, re.I):
        return 1.35
    return 1.2 if technical_query_terms(query) else 1.0


def section_context(selected, candidates, limit, budget, *, max_page_distance: int = 1, max_per_anchor: int = 1):
    """Parent-Child chapter context expansion bounded by (document_id, revision_id, parent_title) and char budget."""
    result = list(selected)
    remaining = budget - sum(len(chunk.content) + 2 for chunk in selected)
    seen = {chunk_key(chunk) for chunk in selected}
    for anchor in selected:
        if len(result) >= limit:
            break
        if not (anchor.document_id and anchor.revision_id and anchor.parent_title and anchor.page_start) or anchor.relation_type:
            continue
        added_for_anchor = 0
        # Prefer closest pages within the same chapter; also include same-page siblings
        # so fragmented spec tables (e.g. PSREF rows with value-as-parent_title) stay together.
        siblings = sorted(
            (
                s for s in candidates
                if chunk_key(s) not in seen
                and not s.relation_type
                and s.page_start
                and (anchor.document_id, anchor.revision_id) == (s.document_id, s.revision_id)
                and (
                    (anchor.parent_title == s.parent_title and abs(anchor.page_start - s.page_start) <= max_page_distance)
                    or anchor.page_start == s.page_start
                )
            ),
            key=lambda s: (abs(anchor.page_start - s.page_start), 0 if s.parent_title == anchor.parent_title else 1, s.page_start),
        )
        for sibling in siblings:
            if len(result) >= limit or added_for_anchor >= max_per_anchor:
                break
            if len(sibling.content) + 2 > remaining:
                continue
            result.append(sibling)
            remaining -= len(sibling.content) + 2
            seen.add(chunk_key(sibling))
            added_for_anchor += 1
    return result


def lexical_terms(query: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+(?:[._-][a-z0-9]+)*|[\u3400-\u9fff]+", canonical_text(query)[:512])
    terms = []
    for word in words:
        if re.fullmatch(r"[\u3400-\u9fff]+", word) and len(word) > 4:
            terms.extend(word[index:index + 2] for index in range(0, len(word) - 1, 2))
        elif len(word) >= 2:
            terms.append(word)
    terms = list(dict.fromkeys(terms))
    if len(terms) > 8:
        terms = [terms[index * (len(terms) - 1) // 7] for index in range(8)]
    return terms


def chunk_key(chunk: KnowledgeChunk) -> tuple[str, ...]:
    return (chunk.document_id, chunk.revision_id, chunk.chunk_id or chunk.content,
            chunk.relation_type, chunk.target_document_id, chunk.target_revision_id)



def prefer_goal_evidence(selected, lexical, anchor_query: str | None, limit: int):
    """只提升已入选且命中全部技术词的正文，保留精排分数、摘录和同分顺序。"""
    if limit <= 0:
        return []
    tokens = [token.lower() for token in technical_query_terms(anchor_query or "").split() if len(token) > 2]
    if not tokens:
        return selected[:limit]
    lexical_keys = {chunk_key(chunk) for chunk in lexical}
    matches = []
    for chunk in selected:
        content = (chunk.content or "").lower()
        if (chunk_key(chunk) in lexical_keys and not is_toc_or_index_chunk(content)
                and all(token in content for token in tokens)):
            matches.append(chunk)
            if len(matches) == 2:
                break
    chosen = {chunk_key(chunk) for chunk in matches}
    return (matches + [chunk for chunk in selected if chunk_key(chunk) not in chosen])[:limit]


def interleave_evidence(rankings: list[list[KnowledgeChunk]], limit: int) -> list[KnowledgeChunk]:
    if limit <= 0:
        return []
    selected = {}
    for offset in range(max((len(ranking) for ranking in rankings), default=0)):
        for ranking in rankings:
            if offset < len(ranking):
                chunk = ranking[offset]
                selected.setdefault(chunk_key(chunk), chunk)
                if len(selected) >= limit:
                    return list(selected.values())
    return list(selected.values())


def lexical_rank(query: str, chunks: list[KnowledgeChunk], *, exclude_terms: set[str] | None = None) -> list[KnowledgeChunk]:
    raw_terms = lexical_terms(query)
    if not raw_terms or not chunks:
        return []
    excl = {canonical_text(t) for t in (exclude_terms or set()) if t}
    terms = [t for t in raw_terms if canonical_text(t) not in excl] or raw_terms

    def _chunk_text(chunk: KnowledgeChunk) -> str:
        if not excl:
            return canonical_text("\n".join((chunk.title, chunk.parent_title, chunk.content)))
        parent = canonical_text(chunk.parent_title or "")
        for tok in excl:
            parent = parent.replace(tok, " ")
        return canonical_text("\n".join((parent.strip(), chunk.content)))

    texts = [_chunk_text(chunk) for chunk in chunks]
    frequencies = [{term: text.count(term) for term in terms} for text in texts]
    document_frequency = Counter(term for counts in frequencies for term, count in counts.items() if count)
    average_length = sum(len(text) for text in texts) / len(texts)
    ranked = []
    for index, (chunk, counts) in enumerate(zip(chunks, frequencies, strict=True)):
        score = 0.0
        for term, frequency in counts.items():
            if frequency:
                inverse = math.log(1 + (len(chunks) - document_frequency[term] + 0.5) / (document_frequency[term] + 0.5))
                score += inverse * frequency * 2.2 / (frequency + 1.2 * (0.25 + 0.75 * len(texts[index]) / max(1, average_length)))
        if score > 0:
            if excl and is_low_info_label_chunk(chunk.content, excl):
                score *= 0.15
            if is_toc_or_index_chunk(chunk.content):
                score *= 0.20
            ranked.append((score, chunk))
    ranked.sort(key=lambda pair: -pair[0])
    return [chunk for _, chunk in ranked]


def merge_candidate_union(
    dense: list[KnowledgeChunk],
    sparse: list[KnowledgeChunk],
    *,
    limit: int,
    max_sparse_additions: int,
) -> list[KnowledgeChunk]:
    dense_unique: dict[tuple[str, ...], KnowledgeChunk] = {}
    for chunk in dense:
        dense_unique.setdefault(chunk_key(chunk), chunk)
    anchors = list(dense_unique.values())[:limit]
    admitted = {chunk_key(chunk) for chunk in anchors}
    capacity = min(max_sparse_additions, max(0, limit - len(anchors)))
    if capacity == 0:
        return anchors
    additions: list[KnowledgeChunk] = []
    for chunk in sparse:
        key = chunk_key(chunk)
        if key in admitted:
            continue
        admitted.add(key)
        additions.append(chunk)
        if len(additions) >= capacity:
            break
    return anchors + additions


def fuse_candidate_union(
    dense: list[KnowledgeChunk],
    sparse: list[KnowledgeChunk],
    *,
    limit: int,
    max_sparse_additions: int,
    rrf_k: int = 60,
    sparse_weight: float = 1.0,
    dense_weight: float = 1.0,
) -> list[KnowledgeChunk]:
    """Fuse rankings without evicting dense anchors from the admitted set."""
    admitted_chunks = merge_candidate_union(
        dense,
        sparse,
        limit=limit,
        max_sparse_additions=max_sparse_additions,
    )
    admitted = {chunk_key(chunk): chunk for chunk in admitted_chunks}
    scores = {key: 0.0 for key in admitted}
    for ranking, weight in ((dense, dense_weight), (sparse, sparse_weight)):
        seen: set[tuple[str, ...]] = set()
        for chunk in ranking:
            key = chunk_key(chunk)
            if key in seen:
                continue
            seen.add(key)
            if key in admitted:
                scores[key] += weight / (rrf_k + len(seen))

    stable_order = {chunk_key(chunk): index for index, chunk in enumerate(admitted_chunks)}
    ordered_keys = sorted(admitted, key=lambda key: (-scores[key], stable_order[key]))
    return [admitted[key] for key in ordered_keys]


def fuse_candidates(
    dense: list[KnowledgeChunk],
    sparse: list[KnowledgeChunk],
    limit: int,
) -> list[KnowledgeChunk]:
    return fuse_candidate_union(dense, sparse, limit=len(dense), max_sparse_additions=0)[:max(0, limit)]


def budgeted_windows(query: str, chunks: list[KnowledgeChunk], max_windows: int, per_chunk: int) -> list[tuple[int, str]]:
    terms = lexical_terms(query)
    choices = []
    for chunk in chunks:
        offsets = list(range(0, max(1, len(chunk.content) - 512 + 1), 384))
        last = max(0, len(chunk.content) - 512)
        if offsets[-1] != last:
            offsets.append(last)
        scores = {}
        for offset in offsets:
            text = canonical_text(chunk.content[offset:offset + 512])
            scores[offset] = sum(text.count(term) for term in terms)
        ranked = sorted(offsets, key=lambda offset: (-scores[offset], offset))
        if any(scores.values()):
            selected = ranked[:per_chunk]
        else:
            count = min(per_chunk, len(offsets))
            selected = [offsets[index * (len(offsets) - 1) // max(1, count - 1)] for index in range(count)]
        choices.append([chunk.content[offset:offset + 512] for offset in selected])
    windows = []
    for slot in range(per_chunk):
        for index, parts in enumerate(choices):
            if slot < len(parts):
                windows.append((index, parts[slot]))
                if len(windows) >= max_windows:
                    return windows
    return windows


def bounded_candidates(chunks: list[KnowledgeChunk], limit: int) -> list[KnowledgeChunk]:
    unique = {}
    for chunk in chunks:
        unique.setdefault(chunk_key(chunk), chunk)
    ranked = list(unique.values())
    if len(ranked) <= limit:
        return ranked
    supplements = [chunk for chunk in ranked if chunk.relation_type]
    primary = [chunk for chunk in ranked if not chunk.relation_type]
    reserved = supplements[:min(2, max(1, limit - int(bool(primary))))]
    if primary:
        reserved.append(primary[0])
    selected = (reserved + [chunk for chunk in ranked if chunk not in reserved])[:limit]
    keys = {chunk_key(chunk) for chunk in selected}
    return [chunk for chunk in ranked if chunk_key(chunk) in keys]
