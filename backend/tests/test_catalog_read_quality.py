from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from zhanggui.catalog.quality import readable_document, readable_sku
from zhanggui.catalog.schemas import DocumentData, SkuData


def test_optional_external_image_never_reaches_card():
    sku = SimpleNamespace(id='sku', product_id='product', model_code='model', variant_label=None,
        catalog_version=1, source_title='title', source_url=None, source_note='note',
        image_path='https://example.org/unsafe.jpg', image_source_url=None, image_license=None)
    assert readable_sku(sku).image_path is None
    with pytest.raises(ValidationError):
        SkuData.model_validate(vars(sku))
    sku.source_note = ''
    with pytest.raises(ValidationError):
        readable_sku(sku)


def test_unarchived_link_cannot_confirm_knowledge():
    link = SimpleNamespace(id='link', sku_id='sku', title='title', source_url='https://example.org',
        source_document_sha256=None, document_id=None, revision_id=None, basis='source', confirmed=True)
    assert not readable_document(link).confirmed
    with pytest.raises(ValidationError):
        DocumentData.model_validate(vars(link))
    link.document_id = 'a' * 64
    with pytest.raises(ValidationError):
        readable_document(link)
    link.revision_id = 'b' * 64
    assert readable_document(link).confirmed
