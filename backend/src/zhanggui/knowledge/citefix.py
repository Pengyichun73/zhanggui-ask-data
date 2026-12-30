from __future__ import annotations

import re
from typing import Any

from zhanggui.knowledge.sufficiency import boundary_statement, citation_numbers, quantities

_REFUSAL_RE = re.compile(
    r"(?:未(?:提供|记载|给出|说明|找到|列出|标明|覆盖|提及)|没有(?:提供|记载|给出|说明|出现|标明|提及)|不支持|资料不足|暂无|无法(?:确认|核实|判断|给出|答复))",
    re.IGNORECASE,
)
_TECH_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9._-]{1,20}|\d+(?:\.\d+)?[A-Za-z/%°]+")
_CITATION_STRIP_RE = re.compile(r"\s*(?:\[\d+\]|【\d+】|［\d+］)+")


def _zh_bigrams(text: str) -> set[str]:
    zh = "".join(re.findall(r"[\u3400-\u9fff]+", text or ""))
    return {zh[i:i + 2] for i in range(max(0, len(zh) - 1))}


def _score_chunk_support(sentence: str, chunk_text: str) -> float:
    clean_s = _CITATION_STRIP_RE.sub("", sentence or "").strip()
    if not clean_s or not chunk_text:
        return 0.0
    s_cf = clean_s.casefold()
    c_cf = chunk_text.casefold()
    score = 0.0

    # Numeric + unit overlap (strongest factual grounding signal)
    s_qty = quantities(clean_s)
    c_qty = quantities(chunk_text)
    if s_qty:
        score += 3.0 * len(s_qty & c_qty)

    # Technical alphanumeric token overlap
    s_toks = {t.casefold() for t in _TECH_TOKEN_RE.findall(s_cf) if len(t) >= 2}
    c_toks = {t.casefold() for t in _TECH_TOKEN_RE.findall(c_cf) if len(t) >= 2}
    score += 1.5 * len(s_toks & c_toks)

    # Chinese bigram overlap
    s_bi = _zh_bigrams(clean_s)
    c_bi = _zh_bigrams(chunk_text)
    if s_bi:
        score += 1.0 * (len(s_bi & c_bi) / max(1, len(s_bi))) * min(3.0, len(s_bi))
    return score


def repair_answer_citations(answer: str, chunks: list[Any], *, min_score: float = 1.5) -> str:
    """CiteFix post-hoc citation aligner: attach verified [n] only when a chunk strongly supports the line.

    Never fabricates citations for unsupported claims or explicit boundary/refusal sentences.
    """
    if not answer or not chunks:
        return answer
    max_idx = len(chunks)
    repaired_lines: list[str] = []
    for line in answer.splitlines():
        stripped = line.strip()
        if (
            not stripped
            or stripped.startswith("#")
            or len(stripped) < 6
            or boundary_statement(stripped)
            or _REFUSAL_RE.search(stripped)
        ):
            repaired_lines.append(line)
            continue

        existing = [n for n in citation_numbers(stripped) if 1 <= n <= max_idx]
        if existing:
            repaired_lines.append(line)
            continue

        best_idx = 0
        best_score = 0.0
        for idx, chunk in enumerate(chunks, start=1):
            content = str(getattr(chunk, "content", "") or "")
            sc = _score_chunk_support(stripped, content)
            if sc > best_score:
                best_score = sc
                best_idx = idx
        if best_idx > 0 and best_score >= min_score:
            cleaned = _CITATION_STRIP_RE.sub("", line).rstrip()
            repaired_lines.append(f"{cleaned} [{best_idx}]")
        else:
            repaired_lines.append(line)
    return "\n".join(repaired_lines)
