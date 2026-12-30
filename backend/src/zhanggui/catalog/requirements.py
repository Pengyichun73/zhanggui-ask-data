import asyncio
import json
import re
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, ValidationError, field_validator

from zhanggui.catalog.schemas import Identifier, SpecFilter, StrictModel
from zhanggui.core.errors import PlatformError
from zhanggui.orchestration.models import build_llm


class RequirementRequest(StrictModel):
    category_id: Identifier | None = None
    domain_id: Identifier | None = None
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class Requirement(StrictModel):
    quote: str = Field(min_length=1, max_length=1000)
    priority: Literal['required', 'excluded', 'preferred', 'review']
    condition: SpecFilter | None = None

    @field_validator('condition', mode='before')
    @classmethod
    def parse_condition(cls, value):
        if value is None:
            return None
        try:
            return SpecFilter.model_validate(value)
        except ValidationError:
            return None


class CategoryClassificationDraft(StrictModel):
    category_id: Identifier | None = None
    confidence: Literal['high', 'medium', 'low']
    reason: str = Field(min_length=1, max_length=500)
    candidate_category_ids: list[Identifier] = Field(max_length=3)


class RequirementExtractionDraft(StrictModel):
    items: list[Requirement] = Field(max_length=24)
    brand_mentions: list[str] = Field(default_factory=list, max_length=8)
    keyword_quotes: list[str] = Field(default_factory=list, max_length=8)


_FILLER_ONLY_RE = re.compile(
    r'^(?:请问|帮我|我想|想找|想买|找一下|查一下|查询|查找|搜索|推荐(?:几款|一下)?|有没有|有哪些|有什么|有多少|看看|给我|一下|吗|呢|啊|吧|的|了|些|几款|哪个好|哪款好|怎么样)+[？?。！!，,；;、\s]*$'
)


def fallback_search_keyword(description: str) -> str:
    value = re.sub(
        r'^\s*(?:请问|帮我(?:找|查找|推荐)?|我想(?:找|买|看看)|想找|想买|有没有|当前的|目前的|现在的|查询|查找|推荐(?:几款|一下)?)+',
        '',
        description.strip(),
    )
    value = re.sub(
        r'(?:有哪些|有什么|有多少|推荐(?:几款|一下)?|哪个好|哪款好|怎么样|可以吗|行吗|吗|呢|啊|吧)[？?。！!，,；;、]*\s*$',
        '',
        value,
    ).strip(' ，,。；;、\n\t？?！!')
    return value[:200]


def _is_conversational_filler(text: str) -> bool:
    cleaned = text.strip(' ，,。；;、\n\t？?！!')
    if not cleaned:
        return True
    return bool(_FILLER_ONLY_RE.fullmatch(cleaned))


def fallback_requirement_extraction(description: str, brands=()):
    keyword = fallback_search_keyword(description)
    mentioned_brands = [brand for brand in brands if brand and brand in description]
    display_quote = keyword or description.strip()
    return {
        'items': [Requirement(quote=display_quote, priority='review').model_dump()] if display_quote and not _is_conversational_filler(display_quote) else [],
        'suggested_brands': list(dict.fromkeys(mentioned_brands))[:8],
        'suggested_q': keyword,
    }


def fallback_category_classification(description: str, categories, domain_id=None):
    text = description.casefold()
    exact = [item for item in categories
             if item['name'].casefold() in text or item['domain_name'].casefold() in text]
    if len(exact) == 1:
        item = exact[0]
        return {'mode': 'auto', 'confidence': 'medium', 'domain_id': item['domain_id'],
                'domain_name': item['domain_name'], 'category_id': item['id'],
                'category_name': item['name'], 'reason': '根据原文与目录名称的直接匹配。',
                'candidates': []}

    category_text = lambda item: f"{item['name']} {item['domain_name']}".casefold()
    hints = []
    if re.search(r'鞋|跑步|跑鞋|运动鞋', text):
        shoe_hints = [item for item in categories if '鞋' in category_text(item)]
        hints = shoe_hints or [item for item in categories if re.search(r'运动|服饰', category_text(item))]
    if domain_id:
        hints = [item for item in (hints or categories) if item['domain_id'] == domain_id]
    unique = list({item['id']: item for item in hints}.values())[:3]
    if len(unique) == 1:
        item = unique[0]
        return {'mode': 'auto', 'confidence': 'medium', 'domain_id': item['domain_id'],
                'domain_name': item['domain_name'], 'category_id': item['id'],
                'category_name': item['name'], 'reason': '根据原文中的商品关键词匹配目录领域，建议核对类目。',
                'candidates': []}
    return {'mode': 'auto', 'confidence': 'low', 'domain_id': None, 'domain_name': None,
            'category_id': None, 'category_name': None,
            'reason': '模型暂不可用，已保留原文关键词，请手动确认目录类目。',
            'candidates': [{'domain_id': item['domain_id'], 'domain_name': item['domain_name'],
                           'category_id': item['id'], 'category_name': item['name']}
                          for item in unique]}


def usable(condition, attribute):
    if not condition or not attribute or condition.unit != attribute['canonical_unit']:
        return False
    if attribute['value_type'] == 'number':
        return isinstance(condition.value, str) and bool(re.fullmatch(r'-?[0-9]{1,16}(?:\.[0-9]{1,8})?', condition.value))
    if condition.operator != 'eq':
        return False
    if attribute['value_type'] == 'boolean':
        return isinstance(condition.value, bool)
    return isinstance(condition.value, str) and 0 < len(condition.value.strip()) <= 255


def grounded_priority(description, start, quote, proposed):
    prefix = re.split(r'[，,。；;\n]', description[:start])[-1]
    text = prefix + quote
    if re.search(r'排除|不要|不得|不考虑|不能包含|不接受', text):
        if proposed == 'excluded' and re.match(r'^(排除|不要|不得|不考虑|不能包含|不接受)', quote) and not re.search(r'[,，。;；]|不支持|不含|没有', quote):
            return 'excluded'
        return 'review'
    if proposed == 'excluded':
        return 'review'
    required = bool(re.search(r'必须|务必|一定要|必需|硬性要求', text))
    preferred = bool(re.search(r'最好|优先|尽量|优选|倾向', text))
    if required and preferred:
        return 'review'
    if preferred:
        return 'preferred' if proposed != 'review' else 'review'
    return proposed


async def _invoke_json(settings, prompt, payload, error_code, error_message):
    try:
        message = await build_llm(settings).ainvoke([('system', prompt), ('human', json.dumps(payload, ensure_ascii=False))])
        return json.loads(message.text)
    except PlatformError:
        raise
    except (ValueError, TypeError):
        raise PlatformError(error_code, error_message, 502) from None
    except Exception:
        raise PlatformError('CATALOG_DRAFT_UNAVAILABLE', '需求整理暂不可用，可稍后重试或手动筛选。', 503) from None


async def classify_requirement_category(settings, description, categories, domain_id=None):
    by_id = {item['id']: item for item in categories}
    directory = [{key: item[key] for key in ('id', 'name', 'domain_id', 'domain_name', 'attributes')} for item in categories]
    prompt = ('根据用户原文从真实目录类目中选择最合适的单一 category_id。只可返回给定ID。'
              '跨类目、跨领域或语义过于宽泛时必须用low；没有候选时返回空数组。'
              '输出JSON：{"category_id":字符串或null,"confidence":"high|medium|low",'
              '"reason":"简短依据","candidate_category_ids":[最多3个类目ID]}。')
    raw = await _invoke_json(settings, prompt, {'categories': directory, 'domain_hint': domain_id, 'description': description},
                             'CATALOG_CLASSIFICATION_INVALID', '模型未返回可核对的类目识别结果，请手动选择类目。')
    try:
        draft = CategoryClassificationDraft.model_validate(raw)
    except ValidationError:
        raise PlatformError('CATALOG_CLASSIFICATION_INVALID', '模型未返回可核对的类目识别结果，请手动选择类目。', 502) from None
    candidate_ids = list(dict.fromkeys(identifier for identifier in draft.candidate_category_ids if identifier in by_id))[:3]
    detected = by_id.get(draft.category_id) if draft.category_id else None
    if draft.category_id and detected is None:
        detected = None
    if detected is None or draft.confidence == 'low':
        if detected and detected['id'] not in candidate_ids:
            candidate_ids.insert(0, detected['id'])
        return {'mode': 'auto', 'confidence': 'low', 'domain_id': None, 'domain_name': None,
                'category_id': None, 'category_name': None, 'reason': draft.reason,
                'candidates': [{'domain_id': by_id[identifier]['domain_id'],
                                'domain_name': by_id[identifier]['domain_name'],
                                'category_id': by_id[identifier]['id'],
                                'category_name': by_id[identifier]['name']} for identifier in candidate_ids]}
    return {'mode': 'auto', 'confidence': draft.confidence, 'domain_id': detected['domain_id'],
            'domain_name': detected['domain_name'], 'category_id': detected['id'], 'category_name': detected['name'],
            'reason': draft.reason,
            'candidates': [{'domain_id': by_id[identifier]['domain_id'],
                            'domain_name': by_id[identifier]['domain_name'],
                            'category_id': by_id[identifier]['id'],
                            'category_name': by_id[identifier]['name']}
                           for identifier in candidate_ids if identifier != detected['id']]}


async def extract_requirements(settings, description, attributes, brands=()):
    prompt = ('把商品选型需求整理成JSON草稿，返回 {"items":[{"quote":"核心需求短语",'
              '"priority":"required|excluded|preferred|review","condition":null}],'
              '"brand_mentions":[...],"keyword_quotes":[...]}。'
              '只提取真正有选型含义的商品特性、规格或场景需求，主动忽略并过滤“有哪些、有什么、请问、帮我找、推荐几款、怎么样、吗、呢”等口语问句虚词，不要把疑问词或礼貌用语拆成独立项。'
              '明确排除时使用excluded，摘录须包含排除词，条件描述被排除的值，不取反。双重否定用review。'
              '仅对明确要求使用required，最好、优先使用preferred；含糊、缺单位、无对应属性但有实际商品语义的要求（如“碳板鞋”）用review和null。'
              'condition仅可使用给出的属性，格式为 {"attribute_id":"…","operator":"eq|gte|lte",'
              '"value":布尔值或字符串,"unit":规范单位或null}。数字使用十进制字符串，不换算单位。'
              'brand_mentions只能逐字返回给定真实品牌，keyword_quotes只能返回原文中的核心商品/型号/材质搜索词（不含“有哪些”等疑问词）。'
              '不要从用途猜测参数，不要输出商品、SQL或Markdown。')
    try:
        async with asyncio.timeout(25):
            raw = await _invoke_json(settings, prompt, {'attributes': attributes, 'brands': list(brands), 'description': description},
                                     'CATALOG_DRAFT_INVALID', '模型未返回可核对的条件，可重新整理或手动筛选。')
        draft = RequirementExtractionDraft.model_validate(raw)
    except PlatformError:
        raise
    except ValidationError:
        raise PlatformError('CATALOG_DRAFT_INVALID', '模型未返回可核对的条件，可重新整理或手动筛选。', 502) from None
    except Exception:
        raise PlatformError('CATALOG_DRAFT_UNAVAILABLE', '需求整理暂不可用，可稍后重试或手动筛选。', 503) from None

    by_id = {item['id']: item for item in attributes}
    items = []
    cursor = 0

    for item in draft.items:
        quote = item.quote.strip(' ，,。；;、\n\t？?！!')
        if not quote or _is_conversational_filler(quote):
            continue
        start = description.find(quote, cursor)
        if start < 0:
            start = description.find(quote)
        if start < 0:
            continue
        priority = grounded_priority(description, start, quote, item.priority)
        cursor = max(cursor, start + len(quote))
        if priority == 'review' or not usable(item.condition, by_id.get(item.condition.attribute_id) if item.condition else None):
            clean_item = Requirement(quote=quote, priority='review')
        else:
            clean_item = item.model_copy(update={'quote': quote, 'priority': priority})
        items.append(clean_item)

    safe_brands = list(dict.fromkeys(value for value in draft.brand_mentions if value in set(brands)))
    safe_keywords = []
    for quote in draft.keyword_quotes:
        cleaned = fallback_search_keyword(quote)
        if not cleaned or _is_conversational_filler(cleaned):
            continue
        if cleaned in description and cleaned not in safe_keywords:
            safe_keywords.append(cleaned)
    suggested_q = ' '.join(safe_keywords)[:200]
    if not suggested_q:
        fallback_kw = fallback_search_keyword(description)
        if fallback_kw and not _is_conversational_filler(fallback_kw):
            suggested_q = fallback_kw
    if not items and suggested_q:
        items.append(Requirement(quote=suggested_q, priority='review'))
    return {'items': items, 'suggested_brands': safe_brands, 'suggested_q': suggested_q}
