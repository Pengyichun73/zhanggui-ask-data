import re
import unicodedata
from dataclasses import dataclass


def canonical_text(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold().strip()
    return value.replace("–", "-").replace("—", "-").replace("－", "-")


def normalize(value: str) -> str:
    return re.sub(r"\s+", "", canonical_text(value))


def title_key(value: str) -> str:
    value = re.sub(r"\.(pdf|md|txt)$", "", value.strip(), flags=re.IGNORECASE)
    return normalize(value)


def model_codes(title: str) -> set[str]:
    prefix = re.split(r"用户|使用|安全|配置|说明", title, maxsplit=1)[0]
    tokens = re.findall(r"(?<![A-Za-z0-9])[A-Za-z][A-Za-z0-9]*(?:[-_][A-Za-z0-9]+)*(?![A-Za-z0-9])", prefix)
    return {normalize(token) for token in tokens if any(character.isdigit() for character in token)
            and normalize(token) not in {"h3c", "windows11", "windows10"}}


def contains_code(query: str, code: str) -> bool:
    return re.search(r"(?<![a-z0-9_-])" + re.escape(code) + r"(?![a-z0-9_-])", canonical_text(query)) is not None


@dataclass(frozen=True)
class ScopeResolution:
    status: str
    documents: tuple[dict[str, str], ...] = ()
    reason: str = ""

    @property
    def revision_ids(self) -> list[str]:
        return sorted({document["revision_id"] for document in self.documents})


def semantic_query(query: str, scope: ScopeResolution) -> str:
    if scope.status != "specific":
        return query
    result = query
    removed = False
    for reference in re.findall(r"《([^》]{1,512})》", query):
        if any(title_key(reference) == title_key(document["title"]) or any(
            contains_code(reference, code) for code in model_codes(document["title"])
        ) for document in scope.documents):
            result = result.replace("《" + reference + "》", "")
            removed = True
    if removed:
        result = re.sub(r"^\s*(?:针对|根据|依据|参照|请参考|请依据)?[\s：:,，]*", "", result)
    for document in scope.documents:
        product = re.split(r"用户|使用|安全|配置|说明", document["title"], maxsplit=1)[0].strip()
        if model_codes(product):
            pattern = r"^\s*" + re.escape(product).replace(r"\ ", r"\s*")
            cleaned = re.sub(pattern, "", result, flags=re.IGNORECASE).strip()
            if cleaned:
                result = cleaned
    return result.strip() or query


def resolve_scope(query: str, catalog: list[dict[str, str]]) -> ScopeResolution:
    quoted = re.findall(r"《([^》]{1,512})》", query)
    selected: dict[str, dict[str, str]] = {}
    ambiguous = False
    for reference in quoted:
        matches = [document for document in catalog if title_key(document["title"]) == title_key(reference)]
        if not matches:
            matches = [document for document in catalog if any(contains_code(reference, code) for code in model_codes(document["title"]))]
        if not matches:
            if re.search(r"手册|指南|说明书|文档|资料", reference) or re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*\d[A-Za-z0-9_-]*", reference):
                return ScopeResolution("missing", reason="指定的资料或型号未匹配当前已发布文档，未改用其他产品资料。")
            continue
        ambiguous = ambiguous or len(matches) > 1
        selected.update((document["revision_id"], document) for document in matches)
    if selected:
        return ScopeResolution("ambiguous" if ambiguous else "specific", tuple(selected.values()), "explicit_reference")
    code_documents: dict[str, list[dict[str, str]]] = {}
    for document in catalog:
        for code in model_codes(document["title"]):
            code_documents.setdefault(code, []).append(document)
    for code, matches in code_documents.items():
        if contains_code(query, code):
            ambiguous = ambiguous or len(matches) > 1
            selected.update((document["revision_id"], document) for document in matches)
    query_tokens = re.findall(r"(?<![a-z0-9])[a-z][a-z0-9]*(?:-[a-z0-9]+)*(?![a-z0-9])", canonical_text(query))
    families = {re.match(r"[a-z]+[0-9]*-", code).group() for code in code_documents if re.match(r"[a-z]+[0-9]*-", code)}
    unknown_family = any(any(token.startswith(family) for family in families) and token not in code_documents for token in query_tokens)
    explicit_codes = re.findall(r"型号\s*(?:为|是|[:：])?\s*([a-z][a-z0-9_-]*\d[a-z0-9_-]*)", canonical_text(query))
    explicit_codes.extend(re.findall(r"(?<![a-z0-9_-])([a-z][a-z0-9_-]*\d[a-z0-9_-]*)\s*(?:型号|机型)", canonical_text(query)))
    if unknown_family or any(code not in code_documents for code in explicit_codes):
        return ScopeResolution("missing", reason="当前知识库没有确认该型号的资料，请补充准确型号或手册。")
    if selected:
        return ScopeResolution("ambiguous" if ambiguous else "specific", tuple(selected.values()), "explicit_model")
    return ScopeResolution("general", reason="no_explicit_document_or_model")
