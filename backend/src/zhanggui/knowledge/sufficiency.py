from __future__ import annotations

import re
from dataclasses import dataclass

from zhanggui.knowledge.scope import canonical_text, evidence_targets_in_scope, model_version_matches


_TOPICS = {
    "WAN": r"(?<![a-z])wan(?![a-z])|广域网口",
    "LAN": r"(?<![a-z])lan(?![a-z])|局域网口",
    "USB": r"usb",
    "无线频段": r"无线频段|频带|frequency band|[25](?:\.4)?\s*ghz",
    "访客网络": r"访客网络|客人网络|guest (?:network|wi-fi)",
    "IPv6": r"ipv6",
    "复位": r"恢复出厂|复位|重置|factory default|reset",
    "分辨率": r"分辨率|resolution",
    "刷新率": r"刷新率|refresh rate|vertical frequency",
    "亮度": r"亮度|brightness",
    "重量": r"重量|净重|weight",
    "材质": r"材质|材料|material",
    "厚度": r"厚度|thickness",
    "尺寸": r"尺寸|dimensions",
}
_DYNAMIC = re.compile(r"(?:实时|当前|昨日|今[天日]|本[周月年]|上[周月]|下个?月).{0,12}(?:库存|返修|销售|售出|在线|运行时长|发布日|用户数)|(?:这台|本机|我的|该台).{0,10}(?:购买日期|序列号|维修记录|维修次数|保修到期)")
_COUNT = re.compile(r"数量|几个|多少(?:个|口)|几路|how many|number of|口数|有多少(?!兆|[gm])")
_PROCEDURE = re.compile(r"如何|怎么|步骤|怎样|how to")
_ACTION = re.compile(r"点击|单击|选择|进入|打开|按下|按住|设置为|启用|输入|保存|连接|\b(?:click|select|go to|enter|enable|press|hold|connect|choose|tap|navigate)\b")
_RATE = re.compile(r"速率|带宽|网速|速[度率]|千兆|百兆|speed")
_UNITS = {"重量": r"\d\s*(?:kg|g\b|千克|克)", "厚度": r"\d\s*(?:mm|cm|毫米|厘米)",
          "尺寸": r"\d\s*(?:mm|cm|毫米|厘米|英寸|[x×])", "分辨率": r"\d{3,5}\s*[x×]\s*\d{3,5}",
          "刷新率": r"\d\s*(?:hz|赫兹)", "亮度": r"\d\s*(?:cd/m|nits?|尼特)"}

_CITATION_NUMBER = re.compile(r"(?:\[(\d+)\]|【(\d+)】)")
_MAX_CITATION_DIGITS = 6


def citation_numbers(answer: str) -> list[int]:
    numbers: list[int] = []
    for match in _CITATION_NUMBER.finditer(answer or ""):
        value = next(value for value in match.groups() if value is not None)
        if len(value) <= _MAX_CITATION_DIGITS:
            numbers.append(int(value))
    return numbers


def port_count_pattern(pattern):
    port = rf"(?:{pattern})\s*(?:ports?\b|接口|端口|网口|口)?"
    number = r"(?:[1-9]\d?|[一二三四五六七八九十]+)"
    return (rf"(?<![\d.]){number}\s*(?:个|路|[x×*])\s*(?:千兆|百兆|gigabit\s+)?{port}"
            rf"|(?<![\d.]){number}\s+(?:{pattern})\s+ports?\b"
            rf"|{port}\s*(?:数量|共有|有|为|共|[:×*x])\s*{number}\s*(?:个|路|$|[,，。;；])")


def matches_fact(text, pattern, label):
    for line in re.split(r"[\n。;；,，]", text):
        if label.endswith("数量") and re.search(r"led|指示灯|状态灯|示意图|indicator", line):
            continue
        for match in re.finditer(pattern, line):
            window = line[max(0, match.start() - 20):match.end() + 36]
            if label in _UNITS and not re.search(_UNITS[label], window):
                continue
            return True
    return False


@dataclass(frozen=True)
class Assessment:
    status: str
    references: dict[str, list[int]]

    @property
    def missing(self):
        return [topic for topic, indices in self.references.items() if not indices]

    def summary(self):
        return {"status": self.status, "references": self.references, "missing": self.missing,
                "coverage": (1 - len(self.missing) / len(self.references)) if self.references else None}

    def guidance(self):
        if not self.references:
            return ""
        lines = ["仅根据正文逐项核实，每项结论紧跟对应的 [编号]。候选编号不证明事实。缺少取值或步骤时明确说明资料不足，不推断。"]
        for topic, indices in self.references.items():
            sources = " ".join(f"[{index}]" for index in indices) or "暂无可核实数据，禁止推断"
            lines.append(f"{topic}：{sources}")
        return "\n".join(lines)

    def citations_valid(self, answer, size):
        raw_numbers = [
            value
            for match in _CITATION_NUMBER.finditer(answer or "")
            for value in match.groups()
            if value is not None
        ]
        if any(len(value) > _MAX_CITATION_DIGITS for value in raw_numbers):
            return False
        numbers = citation_numbers(answer)
        if any(not 1 <= number <= size for number in numbers):
            return False
        cited = set(numbers)
        supported = {index for indices in self.references.values() for index in indices}
        if supported and not cited.issubset(supported):
            return False
        return bool(cited) and all(not indices or cited.intersection(indices) for indices in self.references.values())


def assess(query, chunks, documents, *, model_code="", labels=(), ambiguous=False):
    if ambiguous:
        return Assessment("ambiguous", {})
    if not documents or not model_version_matches(model_code, documents):
        return Assessment("withheld", {})
    if not chunks:
        return Assessment("insufficient", {})
    if not evidence_targets_in_scope(chunks, documents):
        return Assessment("withheld", {})
    question = canonical_text(query)
    topics = {label: pattern for label, pattern in _TOPICS.items() if re.search(pattern, question)}
    for label in ("WAN", "LAN", "USB"):
        if label not in topics:
            continue
        pattern = topics[label]
        if _COUNT.search(question) or _RATE.search(question):
            del topics[label]
        if _COUNT.search(question):
            topics[label + "数量"] = port_count_pattern(pattern)
        if _RATE.search(question):
            speed = r"(?:\d+\s*[gm](?:bit/s|bps|b/s)|[百千]兆|gigabit)"
            topics[label + "速率"] = rf"(?:{pattern})[ :口端接口-]{{0,8}}{speed}|{speed}\s*(?:{pattern})"
    for label in labels:
        if label and not any(re.search(pattern, canonical_text(label)) for pattern in _TOPICS.values() if re.search(pattern, question)):
            topics[label] = re.escape(canonical_text(label))
    references = {}
    if _DYNAMIC.search(question):
        references["实时或个人记录"] = []
    for label, pattern in topics.items():
        indices = []
        for index, chunk in enumerate(chunks, 1):
            text = canonical_text((chunk.evidence_excerpt or chunk.content)[:800])
            if _PROCEDURE.search(question) and not _ACTION.search(text):
                continue
            if matches_fact(text, pattern, label):
                indices.append(index)
        references[label] = indices
    if not references:
        return Assessment("partially_supported", {})
    covered = sum(bool(indices) for indices in references.values())
    status = "supported" if covered == len(references) else "partially_supported" if covered else "insufficient"
    return Assessment(status, references)
