from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal

from zhanggui.knowledge.scope import canonical_text, evidence_targets_in_scope, model_version_matches


_TOPICS = {
    "WAN": r"(?<![a-z])wan(?![a-z])|广域网口",
    "LAN": r"(?<![a-z])lan(?![a-z])|局域网口",
    "USB": r"usb(?:\s*(?:接口|端口|ports?\b))?",
    "无线频段": r"无线频段|频带|frequency band|[25](?:\.4)?\s*ghz",
    "访客网络": r"访客网络|客人网络|guest (?:wireless )?(?:networks?|wi-fi)",
    "IPv6": r"ipv6",
    "复位": r"恢复出厂|复位|重置|factory default|reset",
    "分辨率": r"分辨率|resolution",
    "刷新率": r"刷新率|refresh rate|vertical frequency",
    "亮度": r"亮度|brightness",
    "重量": r"重量|净重|weight",
    "材质": r"材质|材料|material",
    "厚度": r"厚度|thickness",
    "尺寸": r"尺寸|dimensions?|display size|screen size|screen dimension|active area",
    "输入电压": r"输入电压|供电电压|input voltage",
    "输出电压": r"输出电压|直流电压|output voltage",
    "额定功率": r"额定功率|输出功率|rated power",
    "防水等级": r"防水等级|防水|ip\d{2}|atm",
    "中底科技": r"中底|碳板|缓震科技",
    "面料成分": r"面料|材质成分|含棉|羽绒",
    "保质期": r"保质期|有效期|shelf life",
    "适用肤质": r"适用肤质|敏感肌|肤质",
    "减额曲线": r"减额曲线|静态特性曲线|derating curve",
}
_DYNAMIC = re.compile(r"(?:实时|当前|昨日|今[天日]|本[周月年]|上[周月]|下个?月).{0,12}(?:库存|返修|销售|售出|在线|运行时长|发布日|用户数)|(?:这台|本机|我的|该台).{0,10}(?:购买日期|序列号|维修记录|维修次数|保修到期)")
_COUNT = re.compile(r"数量|几个|多少(?:个|口)|几路|how many|number of|口数|有多少(?!兆|[gm])")
_PROCEDURE = re.compile(r"如何|怎么|步骤|怎样|how to")
_ACTION = re.compile(r"点击|单击|选择|进入|打开|按下|按住|设置为|启用|输入|保存|连接|\b(?:click|select|go to|enter|enable|press|hold|connect|choose|tap|navigate)\b")
_CONNECTION_NOUN = re.compile(r"(?:互联网|有线网络|无线网络|网络|无线|有线)连接|连接(?:状态|方式|功能|顺序)")
_ABSENCE_SPAN = re.compile(r"(?:未(?:提供|记载|给出|说明|找到|列出|标明|覆盖)|没有(?:提供|记载|给出|说明|出现|标明)|资料不足|暂无|未知|无法(?:确认|核实|判断|给出|答复)|不在资料中|均未覆盖)(?:(?!但是|但仍|但可|却|不过|然而|\bbut\b|\bhowever\b)[^，,。；;!！?？])*", re.IGNORECASE)
_RATE = re.compile(r"速率|带宽|网速|速[度率]|千兆|百兆|speed")
_COMPARISON = re.compile(r"比较|对比|区别|差异|\bvs\.?\b", re.IGNORECASE)
_UNITS = {"重量": r"\d\s*(?:kg|g\b|千克|克)", "厚度": r"\d\s*(?:mm|cm|毫米|厘米)",
          "尺寸": r"\d\s*(?:mm|cm|毫米|厘米|英寸|inch(?:es)?|\"|[x×])", "分辨率": r"\d{3,5}\s*[x×]\s*\d{3,5}",
          "刷新率": r"\d\s*(?:hz|赫兹)", "亮度": r"\d\s*(?:cd/m|nits?|尼特)",
          "输入电压": r"\d\s*(?:vac|vdc|v\b|伏)", "输出电压": r"\d\s*(?:vdc|v\b|伏)",
          "额定功率": r"\d\s*(?:w\b|瓦)"}
_SELF_IDENTIFYING_UNITS = {
    "亮度": r"\d+(?:\.\d+)?\s*(?:cd/m²?|nits?|尼特)\b",
    "分辨率": r"\b(?:1[0-9]{3}|2[0-9]{3}|3[0-9]{3}|4[0-9]{3}|5[0-9]{3}|7[0-9]{3})\s*[x×]\s*(?:7[0-9]{2}|8[0-9]{2}|9[0-9]{2}|1[0-9]{3}|2[0-9]{3}|4[0-9]{3})\b(?!\s*(?:mm|cm|in))",
    "尺寸": r"\b\d{1,2}(?:\.\d)?\s*(?:inches|inch|英寸)\b",
}

_CITATION_NUMBER = re.compile(r"(?:\[(\d+)\]|【(\d+)】|［(\d+)］)")
_MAX_CITATION_DIGITS = 6
_CITATION_LIKE = re.compile(r"(?:\[|【|［)\s*(?:cite\s*[:：]?\s*)?\d[^\n\]】］]{0,40}(?:\]|】|］|$)", re.IGNORECASE | re.MULTILINE)
_UNKNOWN = re.compile(r"(?:未(?:提供|记载|给出|说明|找到|列出|标明|覆盖)|没有(?:提供|记载|给出|说明|出现|标明)|无法(?:确认|核实|判断|给出|答复)|资料不足|暂无|尚未|未知|待核对|不在资料中|均未覆盖|not (?:specified|documented|available))", re.IGNORECASE)
_QUANTITY = re.compile(r"(?<![a-z0-9.])(\d+(?:\.\d+)?)\s*(ghz|mhz|hz|gbps|mbps|mm|cm|kg|gb|tb|w|g|千克|毫米|厘米|%)(?![a-z])", re.IGNORECASE)
_CITATION_BOUNDARY = re.compile(r"((?:\[\d+\]|【\d+】|［\d+］)+)\s*(?=[\u3400-\u9fff]|[a-z])", re.IGNORECASE)
_CLAUSE_BOUNDARY = re.compile(
    r'[。！？；;\n!?]+|(?<!\d)(?<!\bin)(?<!\bvs)(?<!\bno)(?<!\bfig)(?<!\bmax)(?<!\bmin)\.(?![\d）)\]}"\'])',
    re.IGNORECASE,
)
_NEGATED_SPAN = re.compile(
    r"(?:[^，,。；;！？!?\n]{0,28}[:：]\s*(?:不支持|不具备|未提供|未记载|未覆盖|暂无|未知)[^，,。；;！？!?\n]*|(?:不支持|不具备|未配备|没有配备|不含|无此|不提供|未提供|未记载|未覆盖)[^，,。；;！？!?\n]*)",
    re.IGNORECASE,
)
_INTRO_FRAMING = re.compile(
    r"^(?:依据|根据|按)(?:给定|现有|上述)?资料(?:逐项)?(?:核查|核对|梳理|说明|查询)[^，,。]{0,48}(?:情况|如下|规格|参数)?$",
    re.IGNORECASE,
)
_URL = re.compile(r"https?://[^\s\]）)】,，;；<>\"']+", re.IGNORECASE)
_HEADING = re.compile(r"(?:#{1,6}\s+)?(?:\*\*)?[^:：，,。；;！？!?\n]{0,36}(?:信息|说明|步骤|方法|依据|核对项|结论)\s*(?:为)?[:：](?:\*\*)?$")
_ASSERTIVE = re.compile(r"支持|提供|具备|配备|不少于|不超过|最多|至少|可以|必须|只能|建议|务必|\b(?:supports?|provides?|includes?|must|can)\b", re.IGNORECASE)
_QUANTITY_UNITS = {"厘米": ("mm", 10), "cm": ("mm", 10), "毫米": ("mm", 1), "千克": ("g", 1000),
                   "kg": ("g", 1000), "ghz": ("hz", 1000000000), "mhz": ("hz", 1000000), "gbps": ("mbps", 1000)}


def quantities(text):
    values = set()
    for amount, raw_unit in _QUANTITY.findall(text):
        # Uppercase 'G' in networking/mobile specs (e.g. 2.5G, 5G) means Gigabit/Generation, never grams.
        if raw_unit == "G":
            continue
        unit = raw_unit.lower()
        canonical_unit, multiplier = _QUANTITY_UNITS.get(unit, (unit, 1))
        values.add((canonical_unit, Decimal(amount) * multiplier))
    return values


def citation_numbers(answer: str) -> list[int]:
    numbers: list[int] = []
    for match in _CITATION_NUMBER.finditer(answer or ""):
        value = next(value for value in match.groups() if value is not None)
        if len(value) <= _MAX_CITATION_DIGITS:
            numbers.append(int(value))
    return numbers


def has_action(text):
    return bool(_ACTION.search(_ABSENCE_SPAN.sub("", _CONNECTION_NOUN.sub("", text))))


def boundary_statement(text):
    text = re.sub(r"^除(?:上述|以上|前述)[^，,。]{0,12}外[，,]", "", text)
    if re.search(r"[:：]\s*(?:现有资料|所给资料|资料)?(?:未覆盖|未提供|未记载|未给出|未说明|没有记载|暂无|未知)[。.]?$", text) and not has_action(text):
        return True
    if re.search(r"请(?:先)?(?:提供|补充|确认)[^。]{0,48}(?:后再|之后再)(?:回答|答复|操作|判断)", text):
        return True
    if re.search(r"(?:资料缺口|缺失项|需要补充)", text) and re.search(
        r"未覆盖|未给出|未说明|无法(?:确认|给出|答复|判断)|不在资料中", text
    ):
        return True
    if re.search(r"(?:现有资料|所给资料|资料).{0,36}(?:未覆盖|未给出|未说明|没有出现|没有标明)", text) and re.search(
        r"无法(?:确认|给出|答复|判断)|不能(?:确认|给出)|不在资料中", text
    ):
        return True
    parts = [part for part in re.split(r"[,，]", text) if part.strip()]
    if re.search(r"但是|但仍|但可|却|不过|然而|\b(?:but|however)\b", text, re.IGNORECASE):
        return False
    return bool(parts) and all((missing := _UNKNOWN.search(part)) and not has_action(part)
                               and not has_action(part[:missing.start()])
                               and not _ASSERTIVE.search(part[:missing.start()]) and not quantities(part[:missing.start()]) for part in parts)


def port_count_pattern(pattern):
    port = rf"(?:{pattern})\s*(?:ports?\b|接口|端口|网口|口)?"
    number = r"(?:[1-9]\d?|[一二三四五六七八九十]+)"
    modifier = r"(?:(?:千兆|百兆|万兆|gigabit|fast\s+ethernet|\d+(?:/\d+)*\s*[gm](?:bit/s|bps|b/s)?|rj45|sfp|poe\+?|auto-?sensing)\s*){0,3}"
    return (rf"(?<![\d.]){number}\s*(?:个|路|[x×*])\s*{modifier}{port}"
            rf"|(?<![\d.]){number}\s+{modifier}(?:{pattern})\s+ports?\b"
            rf"|{port}\s*(?:数量|共有|有|为|共|[:×*x])\s*{number}\s*(?:个|路|$|[,，。;；])")


def _split_clauses(text):
    urls: list[str] = []

    def keep(match: re.Match[str]) -> str:
        urls.append(match.group(0))
        return f"«U{len(urls) - 1}»"

    protected = _URL.sub(keep, text or "")
    clauses = []
    for part in _CLAUSE_BOUNDARY.split(protected):
        restored = part
        for index, url in enumerate(urls):
            restored = restored.replace(f"«U{index}»", url)
        if restored.strip():
            clauses.append(restored)
    return clauses


def matches_fact(text, pattern, label):
    lines = [ln.strip() for ln in re.split(r"[\n。;；,，]", text) if ln.strip()]
    for idx, line in enumerate(lines):
        if label.endswith("数量") and re.search(r"led|指示灯|状态灯|示意图|indicator", line):
            continue
        for match in re.finditer(pattern, line):
            if label not in _UNITS:
                return True
            window = line[max(0, match.start() - 20):match.end() + 36]
            if re.search(_UNITS[label], window):
                return True
            if idx + 1 < len(lines) and re.search(_UNITS[label], lines[idx + 1]):
                return True
    if label in _SELF_IDENTIFYING_UNITS and re.search(_SELF_IDENTIFYING_UNITS[label], text):
        return True
    return False


@dataclass(frozen=True)
class Assessment:
    status: str
    references: dict[str, list[int]]
    patterns: dict[str, str] = field(default_factory=dict)
    conflicts: tuple[str, ...] = ()
    evidence: tuple[str, ...] = ()
    action_references: dict[str, list[int]] = field(default_factory=dict)
    observed_values: dict[str, tuple[str, ...]] = field(default_factory=dict)

    @property
    def missing(self):
        return [topic for topic, indices in self.references.items() if not indices]

    def summary(self):
        matrix = self.coverage_matrix()
        return {"status": self.status, "references": self.references, "missing": self.missing, "conflicts": list(self.conflicts),
                "supported_facts": [row["fact"] for row in matrix if row["status"] == "supported"],
                "missing_facts": [row["fact"] for row in matrix if row["status"] == "missing"],
                "conflict_facts": [row["fact"] for row in matrix if row["status"] == "conflict"],
                "coverage": self.coverage(), "weighted_coverage": self.weighted_coverage(), "coverage_matrix": matrix}

    def coverage(self) -> float | None:
        if not self.references:
            return None
        covered = sum(
            bool(references) and topic not in self.conflicts
            for topic, references in self.references.items()
        )
        return covered / len(self.references)

    def coverage_matrix(self, weights: dict[str, float] | None = None) -> list[dict[str, object]]:
        """Return one auditable row for every fact requested by the user.

        The matrix deliberately relies on deterministic reference assignment. It does not
        infer support from semantic similarity or from a model-generated answer.
        """
        rows = []
        for topic, references in self.references.items():
            conflict = topic in self.conflicts
            supported = bool(references) and not conflict
            rows.append({
                "fact": topic,
                "references": list(references),
                "status": "conflict" if conflict else "supported" if supported else "missing",
                "weight": float((weights or {}).get(topic, 1.0)),
                "supporting_evidence": list(references),
                "evidence_count": len(references),
                "observed_values": list(self.observed_values.get(topic, ())),
                "missing_reason": None if supported else ("证据互相冲突" if conflict else "未定位能够支持该事实的适用证据"),
                "conflict": conflict,
                "reason": "证据互相冲突" if conflict else "已定位适用证据" if supported else "未定位能够支持该事实的适用证据",
            })
        return rows

    def weighted_coverage(self, weights: dict[str, float] | None = None) -> float | None:
        if not self.references:
            return None
        values = []
        total = 0.0
        for topic, references in self.references.items():
            weight = max(0.0, float((weights or {}).get(topic, 1.0)))
            total += weight
            values.append(weight if references and topic not in self.conflicts else 0.0)
        return sum(values) / total if total else 0.0

    def guidance(self):
        lines = ["仅根据正文逐项核实，每项结论紧跟对应的 [编号]。候选编号不证明事实。缺少取值或步骤时明确说明资料不足，不推断。"]
        if self.conflicts:
            lines.append("资料存在冲突，请列出冲突项并暂停判断。涉及" + "、".join(self.conflicts))
        if self.status == "partial_with_gap":
            lines.append("本问为多型号对比且存在资料缺口：仅允许依据正文逐条说明已检索到的型号版本或相关事实并标注 [编号]；其余无依据型号与缺失项必须逐项明确声明「现有资料未覆盖」，严禁跨型号混用或编造差异。")
        elif self.missing:
            lines.append("先回答有依据的项目，再逐项说明无法核实的内容。")
        for topic, indices in self.references.items():
            sources = " ".join(f"[{index}]" for index in indices) or "暂无可核实数据，禁止推断"
            lines.append(f"{topic}：{sources}")
            if actions := self.action_references.get(topic):
                lines.append(f"{topic}的操作依据：" + " ".join(f"[{index}]" for index in actions))
        return "\n".join(lines)

    def citation_error(self, answer, size):
        reason, _ = self.citation_diagnostic(answer, size)
        return reason

    def citation_diagnostic(self, answer, size):
        detail = {}
        return self._citation_error(answer, size, detail), detail

    def _citation_error(self, answer, size, detail):
        if any(not _CITATION_NUMBER.fullmatch(match.group()) for match in _CITATION_LIKE.finditer(answer)):
            return "invalid_format"
        raw_numbers = [
            value
            for match in _CITATION_NUMBER.finditer(answer or "")
            for value in match.groups()
            if value is not None
        ]
        if any(len(value) > _MAX_CITATION_DIGITS for value in raw_numbers):
            return "out_of_range"
        numbers = citation_numbers(answer)
        if any(not 1 <= number <= size for number in numbers):
            return "out_of_range"
        if not numbers:
            if all(boundary_statement(line) for line in _split_clauses(answer)):
                return None if answer.strip() else "missing_citation"
            return "missing_citation"
        if not re.search(r"[a-z\u3400-\u9fff]", _CITATION_NUMBER.sub("", answer), re.IGNORECASE):
            return "unsupported_claim"
        attached = re.sub(r"([。！？；.!?;])\s*((?:\[\d+\]|【\d+】|［\d+］)+)", r"\2\1", answer)
        attached = _CITATION_BOUNDARY.sub(r"\1\n", attached)
        for position, clause in enumerate(_split_clauses(attached), 1):
            cited = set(citation_numbers(clause))
            raw_claim = _CITATION_NUMBER.sub("", clause)
            claim = canonical_text(raw_claim)
            values = quantities(_NEGATED_SPAN.sub("", raw_claim))
            if boundary_statement(claim) or _INTRO_FRAMING.fullmatch(claim.strip()):
                continue
            if not cited and _HEADING.fullmatch(claim) and not (has_action(claim) or _ASSERTIVE.search(claim) or values):
                continue
            for topic, pattern in self.patterns.items():
                mentioned = re.search(pattern, claim)
                supported = cited.intersection(self.references[topic])
                states_fact = bool(cited or has_action(claim) or _ASSERTIVE.search(claim) or values)
                if mentioned and not supported and states_fact:
                    detail.update(check="topic", clause=position, cited=sorted(cited), expected=self.references[topic])
                    return "unsupported_claim"
                if (topic in self.action_references and has_action(claim) and re.search(pattern, claim)
                    and not cited.intersection(self.action_references[topic])):
                    detail.update(check="action", clause=position, cited=sorted(cited), expected=self.action_references[topic])
                    return "unsupported_claim"
            if values and self.evidence:
                cited_text = " ".join(self.evidence[index - 1] for index in cited)
                evidence_values = quantities(cited_text)
                if not values.issubset(evidence_values):
                    detail.update(check="quantity", clause=position, cited=sorted(cited),
                                  units=sorted({unit for unit, _ in values - evidence_values}))
                    return "unsupported_claim"
            if not cited and (has_action(claim) or _ASSERTIVE.search(claim)):
                return "missing_citation"
        return None

    def citations_valid(self, answer, size):
        return self.citation_error(answer, size) is None


def assess(query, chunks, documents, *, model_code="", labels=(), specifications=(), ambiguous=False, allow_partial_comparison=True):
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
    topic_spans = [match.span() for pattern in topics.values() for match in re.finditer(pattern, question)]
    for label in ("WAN", "LAN", "USB"):
        if label not in topics:
            continue
        pattern = topics[label]
        if _COUNT.search(question) or _RATE.search(question):
            del topics[label]
        if _COUNT.search(question):
            topics[label + "数量"] = port_count_pattern(pattern)
        if _RATE.search(question):
            speed = r"(?:\d+(?:/\d+)*\s*[gm](?:bit/s|bps|b/s|\b)|[百千]兆|gigabit|半双工|全双工|auto\s*模式)"
            topics[label + "速率"] = rf"(?:{pattern})[^\n。;；]{{0,24}}{speed}|{speed}[^\n。;；]{{0,16}}(?:{pattern})"
    dictionary = {spec["label"]: spec for spec in specifications}
    for label in (*labels, *dictionary):
        aliases = {canonical_text(label)} - {""}
        key = canonical_text(dictionary.get(label, {}).get("key") or "")
        if key:
            aliases.update((key, key.replace("_", " ").replace("-", " ")))
        if not aliases:
            continue
        pattern = "|".join(re.escape(alias) for alias in sorted(aliases, key=lambda alias: (-len(alias), alias)))
        mentions = list(re.finditer(pattern, question))
        if mentions and all(any(start < match.end() and end > match.start() for start, end in topic_spans) for match in mentions):
            continue
        topics[label] = pattern
    references = {}
    action_references = {}
    conflicts = []
    observed_values_by_topic: dict[str, tuple[str, ...]] = {}
    evidence = tuple(
        canonical_text(
            f"{chunk.parent_title}\n{chunk.content}"
            if chunk.parent_title and chunk.parent_title not in chunk.content
            else chunk.content
        )
        for chunk in chunks
    )
    if _DYNAMIC.search(question):
        references["实时或个人记录"] = []
    for label, pattern in topics.items():
        indices = []
        observed_values = set()
        attribute = dictionary.get(label, {})
        unit = canonical_text(attribute.get("canonical_unit") or "")
        quantity_unit = _QUANTITY_UNITS.get(unit, (unit, 1))[0]
        literal = re.compile(r"(?:" + pattern + r")\s*[:=|]\s*([^\n。;；|]+)")
        needs_action = not attribute and bool(_PROCEDURE.search(question)) and label not in _UNITS and not label.endswith(("数量", "速率"))
        for index, text in enumerate(evidence, 1):
            if not attribute:
                if matches_fact(text, pattern, label):
                    indices.append(index)
                    # Multi-source numeric conflict detection for unit-bearing topics
                    if label in _UNITS:
                        line_quants = {
                            (u, amt)
                            for line in re.split(r"[\n。;；]+", text)
                            if re.search(pattern, line) and not re.search(r"[/~～\-—至到]", line)
                            for u, amt in quantities(line)
                        }
                        if len(line_quants) == 1:
                            observed_values.update(line_quants)
                continue
            if attribute.get("value_type") == "number" and quantity_unit:
                values = {amount for line in re.split(r"[\n。；;]+", text) if re.search(pattern, line)
                          for found_unit, amount in quantities(line) if found_unit == quantity_unit}
                if not values:
                    values = {Decimal(value) for value in literal.findall(text) if re.fullmatch(r"-?\d+(?:\.\d+)?", value.strip())}
                    values = {value * _QUANTITY_UNITS.get(unit, (unit, 1))[1] for value in values}
            else:
                values = {value.strip() for value in literal.findall(text) if value.strip() and not _UNKNOWN.search(value)}
                if attribute.get("value_type") == "boolean":
                    boolean_values = {"支持": True, "是": True, "yes": True, "true": True,
                                      "不支持": False, "否": False, "no": False, "false": False}
                    values = {boolean_values[value] for value in values if value in boolean_values}
            if values:
                observed_values.update(values)
                indices.append(index)
        if len(observed_values) > 1:
            conflicts.append(label)
            indices = []
        if observed_values:
            observed_values_by_topic[label] = tuple(sorted(str(value) for value in observed_values))
        if needs_action:
            actions = [index for index in indices if has_action(evidence[index - 1])]
            if actions:
                action_references[label] = actions
            else:
                indices = []
        references[label] = indices
    if not references:
        return Assessment("partially_supported", {}, evidence=evidence)
    covered = sum(bool(indices) for indices in references.values())
    if conflicts:
        status = "conflict"
    elif covered == len(references):
        status = "supported"
    elif covered:
        status = "partially_supported"
    elif allow_partial_comparison and _COMPARISON.search(question) and not _DYNAMIC.search(question) and evidence:
        status = "partial_with_gap"
    else:
        status = "insufficient"
    return Assessment(status, references, topics, tuple(conflicts), evidence, action_references, observed_values_by_topic)
