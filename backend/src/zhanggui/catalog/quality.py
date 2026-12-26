from sqlalchemy import func, or_

from zhanggui.catalog.models import SpecValue
from zhanggui.catalog.schemas import DocumentData, SkuData


def readable_document(link):
    data = {field: getattr(link, field) for field in DocumentData.model_fields}
    if data['document_id'] is None and data['revision_id'] is None:
        data['confirmed'] = False
    return DocumentData.model_validate(data)


def readable_sku(sku):
    data = {field: getattr(sku, field) for field in SkuData.model_fields}
    try:
        return SkuData.model_validate(data)
    except ValueError:
        if data['image_path'] is None:
            raise
        return SkuData.model_validate({**data, 'image_path': None, 'image_source_url': None, 'image_license': None})


def readable_specification(value):
    if value["quality"] == "known" and not (
        value.get("source_title") and value.get("source_excerpt")
        and (value.get("source_url") or value.get("source_document_sha256"))
    ):
        return {**value, "quality": "unknown", "numeric_value": None, "text_value": None,
                "boolean_value": None, "raw_value": None, "raw_unit": None}
    return value


def located_specification():
    return (
        SpecValue.quality == "known",
        func.length(SpecValue.source_title) > 0,
        func.length(SpecValue.source_excerpt) > 0,
        or_(func.length(SpecValue.source_url) > 0, func.length(SpecValue.source_document_sha256) > 0),
    )
