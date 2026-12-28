import re
import unicodedata
from decimal import Decimal

from zhanggui.catalog.canonical_dictionary import normalize_spec_value


_UNITS = {alias: (dimension, scale) for dimension, groups in {
    'length': [(1, 'mm 毫米'), (10, 'cm 厘米'), (1000, 'm 米')],
    'mass': [(1, 'g 克'), (1000, 'kg 千克 公斤')],
    'volume': [(1, 'ml 毫升'), (1000, 'l 升')],
}.items() for scale, names in groups for alias in names.split()}


def compact(value):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', str(value)).casefold()).replace('×', 'x')


def grounded_value(key, raw, excerpt, kind, unit):
    value = re.sub(r"(?<=\d),(?=\d{3}(?:\D|$))", "", compact(raw))
    source = re.sub(r"(?<=\d),(?=\d{3}(?:\D|$))", "", compact(excerpt))
    if key in {'weight', 'sports_weight'}:
        source = '。'.join(part for part in re.split(r'[,。;]', source)
                          if not re.search(r'含|包装|配件|附件|毛重|合计|总重', part))
    if not value or not re.search(r'(?<![\d.])' + re.escape(value) + r'(?![\da-z])', source):
        return None
    if kind != 'boolean' and re.search(r'(?:不支持|不含|非|并非|不是)' + re.escape(value), source):
        return None
    if kind == 'boolean':
        if value in ('否', '不支持', 'false', 'no'):
            return False
        if value in ('是', '支持', 'true', 'yes') and not re.search(r'(不|未|非|无|否)' + value, source):
            return True
        return None
    if kind == 'text':
        normalized, _ = normalize_spec_value(key, raw)
        return normalized if normalized and len(normalized) <= 255 else None
    number = re.fullmatch(r'(?:自重|净重|裸重|重量|整机重量|单只重量|重|厚度|厚)?:?约?(-?\d{1,16}(?:\.\d{1,8})?)([^\d.]*)', value)
    if not number:
        return None
    amount, suffix = number.groups()
    target = compact(unit or '')
    if suffix == target:
        return Decimal(amount)
    if suffix not in _UNITS or target not in _UNITS or _UNITS[suffix][0] != _UNITS[target][0]:
        return None
    return Decimal(amount) * _UNITS[suffix][1] / _UNITS[target][1]
