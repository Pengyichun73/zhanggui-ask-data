from typing import Literal

from pydantic import Field, StrictBool, StrictStr, field_validator, model_validator

from zhanggui.catalog.schemas import Fingerprint, Identifier, StrictModel, vendor_url


class Command(StrictModel):
    idempotency_key: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")


class ProductFields(Command):
    name: str = Field(min_length=1, max_length=255)
    brand: str = Field(min_length=1, max_length=128)
    model_code: str = Field(min_length=1, max_length=191)
    series: str | None = Field(None, max_length=128)
    variant_label: str | None = Field(None, max_length=128)
    description: str = Field(max_length=8000)
    source_title: str = Field(min_length=1, max_length=255)
    source_url: str | None = None
    source_note: str = Field(min_length=1, max_length=8000)
    _url = field_validator("source_url")(vendor_url)


class CreateProduct(ProductFields):
    category_id: Identifier


class UpdateProduct(ProductFields):
    expected_version: int = Field(ge=1)


class VersionCommand(Command):
    expected_version: int = Field(ge=1)


class ReviewSpec(VersionCommand):
    value: StrictStr | StrictBool
    unit: str | None = Field(None, max_length=32)
    source_title: str = Field(min_length=1, max_length=255, pattern=r'\S')
    source_url: str
    page: int = Field(ge=1, le=100000)
    excerpt: str = Field(min_length=1, max_length=2048, pattern=r'\S')
    reviewed: Literal[True]
    _url = field_validator('source_url')(vendor_url)


class ReviewDocument(VersionCommand):
    revision_id: Fingerprint
    reviewed: Literal[True]


class UploadImage(VersionCommand):
    alt: str = Field(min_length=1, max_length=255)
    source_url: str | None = None
    source_note: str = Field(min_length=1, max_length=1024)
    license: str = Field(min_length=1, max_length=512)
    _url = field_validator("source_url")(vendor_url)


class UpdateGallery(VersionCommand):
    ordered_image_ids: list[str] = Field(min_length=1, max_length=12)
    default_image_id: str = Field(pattern=r"^[0-9a-f]{32}$")

    @model_validator(mode="after")
    def check_images(self):
        import re

        if len(set(self.ordered_image_ids)) != len(self.ordered_image_ids) or any(not re.fullmatch(r"[0-9a-f]{32}", value) for value in self.ordered_image_ids):
            raise ValueError("图库标识必须有效且不重复")
        if self.default_image_id not in self.ordered_image_ids:
            raise ValueError("默认图必须属于当前图库")
        return self
