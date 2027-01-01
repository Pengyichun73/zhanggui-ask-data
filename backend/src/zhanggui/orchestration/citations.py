"""引用编号仅用于本次展示。跳过代码、转义文本和 Markdown 链接。"""

import re
from collections.abc import Mapping
from typing import Any


_TOKEN = re.compile(
    r"^ {0,3}(?P<fence>`{3,}|~{3,})[^\n]*\n[\s\S]*?(?:^ {0,3}(?P=fence)[ \t]*$|\Z)"
    r"|^(?: {4}|\t)[^\n]*"
    r"|\\.|(?P<ticks>`+)(?=[^`]|$)[\s\S]*?(?:(?<!`)(?P=ticks)(?!`)|\Z)"
    r"|(?:https?://|www\.)\S+|<[^>\n]*>"
    r"|!?\[[^\]\n]*\](?:\([^\n)]*\)|\[(?!\d+\])[^\]\n]*\]|:[^\n]*)"
    r"|(?P<marker>\[\d{1,6}\]|【\d{1,6}】|［\d{1,6}］)",
    re.MULTILINE,
)


def rewrite_citations(
    text: str,
    numbers: Mapping[int, int],
    *,
    drop_unmapped: bool = False,
) -> tuple[str, list[int]]:
    """只改有来源的标记，返回首次出现顺序，分隔相邻编号以免被识别为链接。"""
    seen: dict[int, None] = {}
    last_end = -1

    def replace(match: re.Match[str]) -> str:
        nonlocal last_end
        if not match["marker"]:
            return match[0]
        number = numbers.get(int(match[0][1:-1]))
        if number is None:
            if drop_unmapped:
                last_end = match.end()
                return ""
            return match[0]
        seen[number] = None
        prefix = " " if match.start() == last_end else ""
        last_end = match.end()
        return f"{prefix}[{number}]"

    return _TOKEN.sub(replace, text), list(seen)


def citation_key(citation: dict[str, Any]) -> tuple:
    # 与前端 services/citations.ts 的 citationKey 保持一致。
    return tuple(citation.get(field) for field in ("id", "documentId", "revisionId", "pageStart", "pageEnd"))


def remap_references(block: dict[str, Any], sources: dict[int, dict[str, Any]], numbers: dict[int, int]) -> None:
    """只为同一分支中与证据完全对应的正文引用重新编号。"""
    if not isinstance(block.get("citations"), list) or not isinstance(block.get("text"), str):
        return
    references = {}
    for ref in block["citations"]:
        if not isinstance(ref, dict) or type(ref.get("number")) is not int:
            continue
        old = ref["number"]
        if old in sources and citation_key(ref) == citation_key(sources[old]):
            references[old] = {**ref, "number": numbers[old]}
    block["text"], used = rewrite_citations(
        block["text"],
        {key: ref["number"] for key, ref in references.items()},
        drop_unmapped=True,
    )
    if not references:
        block.pop("citations", None)
        return
    block["citations"] = [ref for ref in references.values() if ref["number"] in used]
