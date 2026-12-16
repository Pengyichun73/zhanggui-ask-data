import asyncio
import json
import re
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, ValidationError, field_validator

from zhanggui.catalog.schemas import Identifier, SpecFilter, StrictModel
from zhanggui.core.errors import PlatformError
from zhanggui.orchestration.models import build_llm


class RequirementRequest(StrictModel):
    category_id: Identifier
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class Requirement(StrictModel):
    quote: str = Field(min_length=1, max_length=1000)
    priority: Literal['required', 'preferred', 'review']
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


class RequirementDraft(StrictModel):
    items: list[Requirement] = Field(max_length=24)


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
    required = bool(re.search(r'必须|务必|一定要|必需|硬性要求', text))
    preferred = bool(re.search(r'最好|优先|尽量|优选|倾向', text))
    if required and preferred:
        return 'review'
    if preferred:
        return 'preferred' if proposed != 'review' else 'review'
    return proposed


async def extract_requirements(settings, description, attributes):
    prompt = ('把商品用途整理成JSON草稿，返回 {"items":[{"quote":"逐字原文",'
              '"priority":"required|preferred|review","condition":null}]}。按原文顺序逐项拆分并覆盖所有要求。'
              '仅对明确要求使用required，最好、优先使用preferred；含糊、缺单位、无对应属性的要求用review和null。'
              'condition仅可使用给出的属性，格式为 {"attribute_id":"…","operator":"eq|gte|lte",'
              '"value":布尔值或字符串,"unit":规范单位或null}。数字使用十进制字符串，不换算单位。'
              '不要从用途猜测参数，不要输出商品、SQL或Markdown。')
    try:
        async with asyncio.timeout(25):
            message = await build_llm(settings).ainvoke([('system', prompt), ('human', json.dumps(
                {'attributes': attributes, 'description': description}, ensure_ascii=False))])
        draft = RequirementDraft.model_validate_json(message.text)
    except PlatformError:
        raise
    except (ValueError, TypeError):
        raise PlatformError('CATALOG_DRAFT_INVALID', '模型未返回可核对的条件，可重新整理或手动筛选。', 502) from None
    except Exception:
        raise PlatformError('CATALOG_DRAFT_UNAVAILABLE', '需求整理暂不可用，可稍后重试或手动筛选。', 503) from None

    by_id = {item['id']: item for item in attributes}
    items = []
    cursor = 0

    def keep_unmatched(fragment):
        fragment = fragment.strip(' ，,。；;、\n\t')
        if fragment:
            items.append(Requirement(quote=fragment, priority='review'))

    for item in draft.items:
        start = description.find(item.quote, cursor)
        if start < 0:
            continue
        keep_unmatched(description[cursor:start])
        priority = grounded_priority(description, start, item.quote, item.priority)
        cursor = start + len(item.quote)
        if priority == 'review' or not usable(item.condition, by_id.get(item.condition.attribute_id) if item.condition else None):
            item = Requirement(quote=item.quote, priority='review')
        elif priority != item.priority:
            item = item.model_copy(update={'priority': priority})
        items.append(item)
    keep_unmatched(description[cursor:])
    return {'items': items}
