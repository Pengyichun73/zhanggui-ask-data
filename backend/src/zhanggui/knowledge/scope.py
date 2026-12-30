import re
import unicodedata
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from zhanggui.knowledge.repository import KnowledgeChunk


def _fold_latin_diacritics(value: str) -> str:
    out: list[str] = []
    for ch in value:
        if ord(ch) > 127 and unicodedata.category(ch).startswith("L"):
            decomp = unicodedata.normalize("NFKD", ch)
            stripped = "".join(c for c in decomp if unicodedata.category(c) != "Mn")
            if stripped and stripped.isascii():
                out.append(stripped)
                continue
        out.append(ch)
    return "".join(out)


def canonical_text(value: str) -> str:
    value = _fold_latin_diacritics(unicodedata.normalize("NFKC", value)).casefold().strip()
    return value.replace("–", "-").replace("—", "-").replace("－", "-")


def normalize(value: str) -> str:
    return re.sub(r"\s+", "", canonical_text(value))


def title_key(value: str) -> str:
    value = re.sub(r"\.(pdf|md|txt)$", "", value.strip(), flags=re.IGNORECASE)
    return normalize(value)


def model_codes(title: str) -> set[str]:
    prefix = re.split(r"用户|使用|安全|配置|说明", title, maxsplit=1)[0]
    prefix = re.sub(r"(?<![a-z0-9])([a-z][a-z0-9]*?(?:-[a-z0-9]+)*)[ _-]*v\d+(?:\.\d+)*(?![a-z0-9])", r"\1", canonical_text(prefix))
    tokens = re.findall(r"(?<![A-Za-z0-9])[A-Za-z][A-Za-z0-9]*(?:[-_][A-Za-z0-9]+)*(?![A-Za-z0-9])", prefix)
    expanded: set[str] = set()
    for token in tokens:
        expanded.add(token)
        # Split underscore/slash-joined identifiers like C194964_IRM-20-24 or V1/V1.2
        if "_" in token:
            for part in token.split("_"):
                if part:
                    expanded.add(part)
    # Also capture compact "fenix 8" -> "fenix8" / "fenix 8" style product codes when trailing digit follows model name
    for base, num in re.findall(r"(?<![a-z0-9])([a-z]{3,16})\s+(\d{1,3})(?![a-z0-9])", canonical_text(prefix)):
        if base not in {"page", "rev", "ver", "version", "series", "section", "chapter", "step"}:
            expanded.add(f"{base}{num}")
            expanded.add(f"{base}-{num}")
    return {
        normalize(token)
        for token in expanded
        if len(normalize(token)) >= 2
        and any(character.isdigit() for character in token)
        and any(character.isalpha() for character in token)
        and normalize(token) not in {"h3c", "windows11", "windows10"}
        and not re.fullmatch(r"v\d+", normalize(token))
        and not re.fullmatch(r"(?:zh|en|ja|ko|fr|de|es)(?:_[a-z]{2})?_\d+", normalize(token))
    }


def contains_code(query: str, code: str) -> bool:
    return re.search(r"(?<![a-z0-9_-])" + re.escape(code) + r"(?![a-z0-9_-])", canonical_text(query)) is not None


def evidence_in_scope(chunks: list["KnowledgeChunk"], documents: list[dict[str, str]] | tuple[dict[str, str], ...]) -> bool:
    pairs = {(document["document_id"], document["revision_id"]) for document in documents}
    return bool(chunks) and all(chunk.chunk_id and (chunk.document_id, chunk.revision_id) in pairs for chunk in chunks)


def evidence_targets_in_scope(chunks, documents) -> bool:
    pairs = {(doc['document_id'], doc['revision_id']) for doc in documents}
    return bool(chunks) and all(chunk.chunk_id and (
        (chunk.target_document_id, chunk.target_revision_id) if chunk.relation_type else
        (chunk.document_id, chunk.revision_id)) in pairs for chunk in chunks)


def scoped_catalog(catalog: list[dict[str, str]], documents: list[dict[str, str]], model_code: str) -> list[dict[str, str]]:
    pairs = {(document["document_id"], document["revision_id"]) for document in documents}
    return [{**document, "model_code": model_code} if (document["document_id"], document["revision_id"]) in pairs else document for document in catalog]


def model_versions(value: str) -> dict[str, set[str]]:
    versions: dict[str, set[str]] = {}
    for base, version in re.findall(r"(?<![a-z0-9])([a-z][a-z0-9]*?(?:-[a-z0-9]+)*)[ _-]*v(\d+(?:\.\d+)*)(?![a-z0-9])", canonical_text(value)):
        if any(character.isdigit() for character in base):
            versions.setdefault(base, set()).add(version)
    return versions


def document_codes(document: dict[str, str]) -> set[str]:
    values = (document["title"], document.get("model_code", ""))
    return set().union(*(model_codes(value) for value in values), *(model_versions(value).keys() for value in values))


def document_versions(document: dict[str, str]) -> dict[str, set[str]]:
    versions = model_versions(document["title"])
    for code, values in model_versions(document.get("model_code", "")).items():
        versions.setdefault(code, values)
    return versions


def model_version_matches(model_code: str, documents: list[dict[str, str]]) -> bool:
    requested = model_versions(model_code)
    for document in documents:
        versions = model_versions(document["title"])
        if any(code in versions and not values.issubset(versions[code]) for code, values in requested.items()):
            return False
    return True


@dataclass(frozen=True)
class ScopeResolution:
    status: str
    documents: tuple[dict[str, str], ...] = ()
    reason: str = ""

    @property
    def revision_ids(self) -> list[str]:
        return sorted({document["revision_id"] for document in self.documents})


_PROCEDURAL_REQUEST = re.compile(
    r"(?:操作方法|使用方法|用法|步骤|设置|配置|连接|安装|拆卸|排查|解决(?:方法|方案)?|修复|恢复|重置|升级|配对|校准|更换|接线|维修|"
    r"(?:如何|怎么|怎样)\s*(?:使用|用|设置|配置|连接|安装|拆卸|排查|解决|修复|恢复|重置|升级|配对|校准|更换|接线|维修))"
)


def requires_item_scope_clarification(
    query: str, scope: ScopeResolution, catalog: list[dict[str, str]],
) -> bool:
    if scope.status != "general":
        return False
    if not _PROCEDURAL_REQUEST.search(query):
        return False
    candidates = {(document.get("document_id"), document.get("revision_id")) for document in catalog}
    candidates.discard((None, None))
    return len(candidates) > 0


def semantic_query(query: str, scope: ScopeResolution) -> str:
    if scope.status != "specific":
        return query
    result = re.split(r"(?:额外|附加|新增)指令\s*[:：]", query, maxsplit=1, flags=re.IGNORECASE)[0].strip()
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


def retrieval_goals(query: str, scope: ScopeResolution, catalog: list[dict[str, str]]) -> list[tuple[str, list[str]]]:
    if scope.status != "specific" or not 0 < len(scope.revision_ids) <= 2:
        return []
    parts = [part.strip(" 。\n\t") for part in re.split(r"[？?；;]", query) if part.strip(" 。\n\t")]
    if parts and re.fullmatch(r"请(?:分别依据各自手册回答|分开说明|分别说明|分别回答)", parts[-1]):
        parts.pop()
    if len(parts) not in {2, 3}:
        return []
    if any(not re.search(r"如何|怎么|多少|哪些|什么|是否|能否|可否|怎样", part) for part in parts):
        return []
    allowed = set(scope.revision_ids)
    goals = []
    for part in parts:
        resolved = resolve_scope(part, catalog)
        if resolved.status == "general" and len(allowed) == 1 and re.match(r"(?:该|此|这|它|手册|资料|文档|原生|分辨率|刷新率)", part):
            revisions = scope.revision_ids
        elif resolved.status == "specific" and set(resolved.revision_ids) <= allowed:
            revisions = resolved.revision_ids
        else:
            return []
        goals.append((part, revisions))
    if set().union(*(set(revisions) for _, revisions in goals)) != allowed:
        return []
    return goals


def resolve_scope(query: str, catalog: list[dict[str, str]]) -> ScopeResolution:
    quoted = re.findall(r"《([^》]{1,512})》", query)
    selected: dict[str, dict[str, str]] = {}
    ambiguous = False
    requested_versions = model_versions(query)
    known_versions: dict[str, set[str]] = {}
    for document in catalog:
        for code, versions in document_versions(document).items():
            known_versions.setdefault(code, set()).update(versions)
    if any(code in known_versions and not versions.issubset(known_versions[code]) for code, versions in requested_versions.items()):
        return ScopeResolution("missing", reason="指定型号的硬件版本未匹配当前已发布资料，未使用其他版本替代。")

    def version_matches(document: dict[str, str]) -> bool:
        versions = document_versions(document)
        codes = document_codes(document)
        return all(code not in codes or requested.issubset(versions.get(code, set())) for code, requested in requested_versions.items())

    for reference in quoted:
        matches = [document for document in catalog if title_key(document["title"]) == title_key(reference)]
        if not matches:
            matches = [document for document in catalog if any(contains_code(reference, code) for code in document_codes(document))]
        matches = [document for document in matches if version_matches(document)]
        if not matches:
            if re.search(r"手册|指南|说明书|文档|资料", reference) or re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*\d[A-Za-z0-9_-]*", reference):
                return ScopeResolution("missing", reason="指定的资料或型号未匹配当前已发布文档，未改用其他产品资料。")
            continue
        ambiguous = ambiguous or len(matches) > 1
        selected.update((document["revision_id"], document) for document in matches)
    explicit_reference = bool(selected)
    code_documents: dict[str, list[dict[str, str]]] = {}
    for document in catalog:
        for code in document_codes(document):
            code_documents.setdefault(code, []).append(document)
    model_query = re.sub(r"《[^》]{1,512}》", "", query) if explicit_reference else query
    unquoted_versions = model_versions(model_query)
    query_codes = model_codes(model_query)
    for code, matches in code_documents.items():
        if contains_code(model_query, code) or code in unquoted_versions or code in query_codes:
            matches = [document for document in matches if version_matches(document)]
            if not matches:
                return ScopeResolution("missing", reason="当前资料未确认所指定的型号版本，未使用其他版本替代。")
            if len(matches) > 1:
                mq_norm = normalize(model_query)
                exact_model = [
                    d for d in matches
                    if d.get("model_code") and normalize(d["model_code"]) in mq_norm
                ]
                if exact_model and len(exact_model) < len(matches):
                    matches = exact_model
                else:
                    for suffix in ("ultra", "pro", "max", "plus", "lite", "mini", "turbo", "se", "air"):
                        if re.search(rf"(?<![a-z0-9]){suffix}(?![a-z0-9])", canonical_text(model_query)):
                            narrowed = [
                                d for d in matches
                                if re.search(rf"(?<![a-z0-9]){suffix}(?![a-z0-9])", canonical_text(f"{d.get('title', '')} {d.get('model_code', '')}"))
                            ]
                            if narrowed and len(narrowed) < len(matches):
                                matches = narrowed
                                break
            ambiguous = ambiguous or len(matches) > 1
            selected.update((document["revision_id"], document) for document in matches)
    query_tokens = re.findall(r"(?<![a-z0-9])[a-z][a-z0-9]*(?:-[a-z0-9]+)*(?![a-z0-9])", canonical_text(query))
    families = {re.match(r"[a-z]+[0-9]*-", code).group() for code in code_documents if re.match(r"[a-z]+[0-9]*-", code)}
    unknown_family = any(any(token.startswith(family) for family in families) and token not in code_documents for token in query_tokens)
    explicit_codes = re.findall(r"型号\s*(?:为|是|[:：])?\s*([a-z][a-z0-9_-]*\d[a-z0-9_-]*)", canonical_text(query))
    explicit_codes.extend(re.findall(r"(?<![a-z0-9_-])([a-z][a-z0-9_-]*\d[a-z0-9_-]*)\s*(?:型号|机型)", canonical_text(query)))
    explicit_codes = [next((base for base in requested_versions if re.fullmatch(re.escape(base) + r"[ _-]*v\d+", code)), code) for code in explicit_codes]
    if unknown_family or any(code not in code_documents for code in explicit_codes):
        return ScopeResolution("missing", reason="当前知识库没有确认该型号的资料，请补充准确型号或手册。")
    if selected:
        selected_docs = tuple(selected.values())
        if ambiguous and len(selected_docs) > 1:
            sku_sets = [
                {s.strip() for s in str(d.get("sku_ids") or "").split(",") if s.strip()}
                for d in selected_docs
            ]
            # If all matched docs share the exact same single SKU (e.g., datasheet + user guide),
            # unify them into one specific scope instead of blocking the user with an ambiguity prompt.
            if all(sku_sets) and len(set.intersection(*sku_sets)) >= 1 and all(len(s) == 1 for s in sku_sets):
                ambiguous = False
                public_docs = tuple(d for d in selected_docs if d.get("access_scope") == "public_catalog")
                if public_docs:
                    selected_docs = public_docs
        return ScopeResolution("ambiguous" if ambiguous else "specific", selected_docs, "explicit_reference" if explicit_reference else "explicit_model")
    return ScopeResolution("general", reason="no_explicit_document_or_model")
