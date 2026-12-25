from sqlalchemy import func, or_

from zhanggui.catalog.models import SpecValue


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
