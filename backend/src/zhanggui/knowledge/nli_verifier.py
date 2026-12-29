"""Pluggable lightweight Chinese NLI (entailment / contradiction / neutral) factuality verifier.

Supports two execution modes:
1. Remote/local Chinese NLI HTTP microservice (`KNOWLEDGE_NLI_ENDPOINT`, e.g., Erlangshen-RoBERTa-110M-NLI),
   with strict timeout and automatic fallback.
2. Zero-dependency deterministic Chinese NLI engine (`lexical_polarity_nli_v1`), running in <2ms per answer
   using normalized quantity contradiction, Chinese polarity reversal, and bilingual token/bigram entailment.
"""

from __future__ import annotations

import logging
import re
from dataclasses import asdict, dataclass
from typing import Any, Literal

import httpx

from zhanggui.knowledge.scope import canonical_text
from zhanggui.knowledge.sufficiency import (
    _CITATION_NUMBER,
    boundary_statement,
    citation_numbers,
    quantities,
)

logger = logging.getLogger(__name__)

NliLabel = Literal["entailment", "contradiction", "neutral"]

_NEGATION_RE = re.compile(r"(?:不支持|不具备|不提供|不包含|不能|不可|无法|禁止|没有|不含|无(?:法|需)|not\s+(?:supported|available))", re.IGNORECASE)
_AFFIRM_RE = re.compile(r"(?:支持|具备|提供|配备|包含|可以|采用|内置|拥有|带有|\b(?:supports?|provides?|includes?|equipped)\b)", re.IGNORECASE)
_SENTENCE_SPLIT_RE = re.compile(r"[。！？；;\n!?]+")
_ALNUM_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9._-]{1,}", re.IGNORECASE)
_CJK_SPAN_RE = re.compile(r"[\u4e00-\u9fff]{2,}")


@dataclass(frozen=True, slots=True)
class NliSentenceVerdict:
    sentence: str
    label: NliLabel
    score: float
    cited_indices: list[int]
    reason: str


@dataclass(frozen=True, slots=True)
class NliVerificationReport:
    engine: str
    total_sentences: int
    entailment_count: int
    contradiction_count: int
    neutral_count: int
    entailment_rate: float | None
    contradiction_rate: float | None
    verdicts: list[NliSentenceVerdict]

    def to_dict(self) -> dict[str, Any]:
        return {
            "engine": self.engine,
            "total_sentences": self.total_sentences,
            "entailment_count": self.entailment_count,
            "contradiction_count": self.contradiction_count,
            "neutral_count": self.neutral_count,
            "entailment_rate": self.entailment_rate,
            "contradiction_rate": self.contradiction_rate,
            "verdicts": [asdict(v) for v in self.verdicts],
        }


def _extract_tokens(text: str) -> set[str]:
    norm = canonical_text(text)
    tokens: set[str] = set(_ALNUM_TOKEN_RE.findall(norm))
    for span in _CJK_SPAN_RE.findall(norm):
        if len(span) == 2:
            tokens.add(span)
        else:
            for idx in range(len(span) - 1):
                tokens.add(span[idx : idx + 2])
    return tokens


def _polarity(text: str) -> int:
    """Return -1 for negative polarity, +1 for affirmative, 0 for neutral."""
    has_neg = bool(_NEGATION_RE.search(text))
    has_aff = bool(_AFFIRM_RE.search(text))
    if has_neg:
        return -1
    if has_aff:
        return 1
    return 0


def _score_sentence_lexical(sentence: str, premise: str, cited_indices: list[int]) -> NliSentenceVerdict:
    clean_hyp = canonical_text(_CITATION_NUMBER.sub("", sentence))
    clean_prem = canonical_text(premise)
    if not clean_prem:
        return NliSentenceVerdict(
            sentence=sentence[:200],
            label="neutral",
            score=0.5,
            cited_indices=cited_indices,
            reason="缺少可核对的引用正文前提",
        )

    hyp_quants = quantities(clean_hyp)
    prem_quants = quantities(clean_prem)
    if hyp_quants and prem_quants:
        prem_by_unit: dict[str, set] = {}
        for unit, amt in prem_quants:
            prem_by_unit.setdefault(unit, set()).add(amt)
        for unit, amt in hyp_quants:
            if unit in prem_by_unit and amt not in prem_by_unit[unit]:
                return NliSentenceVerdict(
                    sentence=sentence[:200],
                    label="contradiction",
                    score=0.92,
                    cited_indices=cited_indices,
                    reason=f"数值与引用前提不一致（单位 {unit}）",
                )

    hyp_tokens = _extract_tokens(clean_hyp)
    prem_tokens = _extract_tokens(clean_prem)
    overlap = len(hyp_tokens & prem_tokens) / max(1, len(hyp_tokens))

    hyp_pol = _polarity(clean_hyp)
    if hyp_pol != 0 and overlap >= 0.25:
        for line in re.split(r"[。！？；;\n!?，,]+", clean_prem):
            line = line.strip()
            if not line:
                continue
            line_tokens = _extract_tokens(line)
            line_overlap = len(hyp_tokens & line_tokens) / max(1, len(hyp_tokens))
            if line_overlap >= 0.35:
                line_pol = _polarity(line)
                if line_pol != 0 and line_pol != hyp_pol:
                    return NliSentenceVerdict(
                        sentence=sentence[:200],
                        label="contradiction",
                        score=0.88,
                        cited_indices=cited_indices,
                        reason="肯定/否定极性与引用前提相反",
                    )

    quant_matched = bool(hyp_quants and hyp_quants.issubset(prem_quants))
    if quant_matched or overlap >= 0.30:
        score = round(min(0.98, 0.62 + overlap * 0.38 + (0.12 if quant_matched else 0.0)), 3)
        reason = "数值与语义词元均被引用前提蕴含" if quant_matched else f"语义词元重叠度 {overlap:.0%}，符合引用前提"
        return NliSentenceVerdict(
            sentence=sentence[:200],
            label="entailment",
            score=score,
            cited_indices=cited_indices,
            reason=reason,
        )

    return NliSentenceVerdict(
        sentence=sentence[:200],
        label="neutral",
        score=round(max(0.45, 0.65 - overlap), 3),
        cited_indices=cited_indices,
        reason=f"与引用前提直接重叠较低（{overlap:.0%}），建议人工核对",
    )


def _split_factual_sentences(answer: str) -> list[tuple[str, list[int]]]:
    items: list[tuple[str, list[int]]] = []
    for raw in _SENTENCE_SPLIT_RE.split(answer or ""):
        sent = raw.strip()
        if len(sent) < 6:
            continue
        clean = _CITATION_NUMBER.sub("", sent).strip()
        if len(clean) < 4 or boundary_statement(clean):
            continue
        cits = citation_numbers(sent)
        items.append((sent, cits))
    return items


async def _score_via_remote_endpoint(
    endpoint: str,
    pairs: list[tuple[str, str, str, list[int]]],
    timeout_seconds: float,
) -> list[NliSentenceVerdict] | None:
    payload = {"pairs": [{"premise": p[:1500], "hypothesis": h[:300]} for _, p, h, _ in pairs]}
    try:
        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            resp = await client.post(endpoint, json=payload)
            resp.raise_for_status()
            body = resp.json()
        raw_results = body.get("results") if isinstance(body, dict) else body
        if not isinstance(raw_results, list) or len(raw_results) != len(pairs):
            return None
        verdicts: list[NliSentenceVerdict] = []
        for (sent, _, _, cits), item in zip(pairs, raw_results):
            label = str(item.get("label") or "neutral").lower()
            if label not in ("entailment", "contradiction", "neutral"):
                label = "neutral"
            score = round(float(item.get("score") or 0.5), 3)
            verdicts.append(NliSentenceVerdict(
                sentence=sent[:200],
                label=label,  # type: ignore[arg-type]
                score=score,
                cited_indices=cits,
                reason=f"远程中文 NLI 模型判定（置信度 {score:.2f}）",
            ))
        return verdicts
    except Exception as exc:
        logger.debug("knowledge.nli.remote_fallback", extra={"error": str(exc)[:160]})
        return None


async def verify_answer_nli(
    answer: str,
    evidence_texts: list[str] | tuple[str, ...],
    *,
    endpoint: str | None = None,
    timeout_seconds: float = 4.0,
) -> NliVerificationReport:
    """Verify factual sentences in `answer` against cited `evidence_texts`."""
    sentences = _split_factual_sentences(answer)
    if not sentences:
        return NliVerificationReport(
            engine="remote_nli_v1" if endpoint else "lexical_polarity_nli_v1",
            total_sentences=0,
            entailment_count=0,
            contradiction_count=0,
            neutral_count=0,
            entailment_rate=None,
            contradiction_rate=None,
            verdicts=[],
        )

    all_premise = "\n".join(evidence_texts)
    pairs: list[tuple[str, str, str, list[int]]] = []
    for sent, cits in sentences:
        valid_cits = [i for i in cits if 1 <= i <= len(evidence_texts)]
        premise = "\n".join(evidence_texts[i - 1] for i in valid_cits) if valid_cits else all_premise
        clean_hyp = _CITATION_NUMBER.sub("", sent).strip()
        pairs.append((sent, premise, clean_hyp, valid_cits))

    engine = "lexical_polarity_nli_v1"
    verdicts: list[NliSentenceVerdict] | None = None
    if endpoint:
        verdicts = await _score_via_remote_endpoint(endpoint, pairs, timeout_seconds)
        if verdicts is not None:
            engine = "remote_nli_v1"

    if verdicts is None:
        verdicts = [_score_sentence_lexical(sent, prem, cits) for sent, prem, _, cits in pairs]

    total = len(verdicts)
    ent = sum(1 for v in verdicts if v.label == "entailment")
    con = sum(1 for v in verdicts if v.label == "contradiction")
    neu = sum(1 for v in verdicts if v.label == "neutral")
    return NliVerificationReport(
        engine=engine,
        total_sentences=total,
        entailment_count=ent,
        contradiction_count=con,
        neutral_count=neu,
        entailment_rate=round(ent / total, 4) if total else None,
        contradiction_rate=round(con / total, 4) if total else None,
        verdicts=verdicts,
    )
