import json
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field

from zhanggui.catalog.schemas import Identifier, StrictModel


class DomainDefinition(StrictModel):
    id: Identifier
    name: str = Field(min_length=1, max_length=128)
    category_ids: list[Identifier] = Field(min_length=1, max_length=200)


class DomainConfiguration(StrictModel):
    schema_version: Literal["catalog-domains.v1"]
    domains: list[DomainDefinition] = Field(max_length=200)


@lru_cache(maxsize=1)
def configuration() -> DomainConfiguration:
    path = Path(__file__).resolve().parents[3] / "resources/catalog/domains-v1.json"
    try:
        if path.stat().st_size > 128 * 1024:
            raise ValueError("Domain configuration exceeds size budget")
        value = DomainConfiguration.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except OSError:
        raise ValueError("Domain configuration is unavailable") from None
    identifiers = [item.id for item in value.domains]
    categories = [category for item in value.domains for category in item.category_ids]
    if len(set(identifiers)) != len(identifiers) or len(set(categories)) != len(categories):
        raise ValueError("Domain configuration contains duplicate identifiers")
    return value


def catalog_domains(categories) -> list[dict]:
    indexed = {item.id: item for item in categories}
    definitions = configuration().domains
    assigned = {identifier: item for item in definitions for identifier in item.category_ids}
    groups = {}
    for category in categories:
        current, seen, definition = category, set(), None
        while current is not None:
            if current.id in seen:
                raise ValueError("Category hierarchy contains a cycle")
            seen.add(current.id)
            if current.id in assigned and definition is None:
                definition = assigned[current.id]
            if current.parent_id is None:
                break
            if current.parent_id not in indexed:
                raise ValueError("Category parent is missing")
            current = indexed[current.parent_id]
        identifier = definition.id if definition else current.id
        if not definition and any(item.id == identifier for item in definitions):
            raise ValueError("Unmapped category conflicts with configured domain identity")
        group = groups.setdefault(identifier, {"id": identifier, "name": definition.name if definition else current.name, "category_ids": []})
        group["category_ids"].append(category.id)
    return list(groups.values())
