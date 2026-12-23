UPDATE knowledge_upload_jobs
SET linked_sku_id = NULL
WHERE linked_sku_id IN (
    'sku-medela-harmony',
    'sku-medela-solo',
    'sku-medela-solo-hands-free',
    'sku-medela-swing-maxi',
    'sku-medela-swing-maxi-hands-free'
);

DELETE FROM catalog_galleries
WHERE sku_id IN (
    'sku-medela-harmony',
    'sku-medela-solo',
    'sku-medela-solo-hands-free',
    'sku-medela-swing-maxi',
    'sku-medela-swing-maxi-hands-free'
);

DELETE FROM catalog_images
WHERE sku_id IN (
    'sku-medela-harmony',
    'sku-medela-solo',
    'sku-medela-solo-hands-free',
    'sku-medela-swing-maxi',
    'sku-medela-swing-maxi-hands-free'
);

DELETE FROM catalog_legacy_sku_links
WHERE sku_id IN (
    'sku-medela-harmony',
    'sku-medela-solo',
    'sku-medela-solo-hands-free',
    'sku-medela-swing-maxi',
    'sku-medela-swing-maxi-hands-free'
);

DELETE FROM catalog_document_links
WHERE sku_id IN (
    'sku-medela-harmony',
    'sku-medela-solo',
    'sku-medela-solo-hands-free',
    'sku-medela-swing-maxi',
    'sku-medela-swing-maxi-hands-free'
);

DELETE FROM catalog_spec_values
WHERE sku_id IN (
    'sku-medela-harmony',
    'sku-medela-solo',
    'sku-medela-solo-hands-free',
    'sku-medela-swing-maxi',
    'sku-medela-swing-maxi-hands-free'
);

DELETE FROM catalog_skus
WHERE id IN (
    'sku-medela-harmony',
    'sku-medela-solo',
    'sku-medela-solo-hands-free',
    'sku-medela-swing-maxi',
    'sku-medela-swing-maxi-hands-free'
);

DELETE FROM catalog_products
WHERE id IN (
    'medela-harmony',
    'medela-solo',
    'medela-solo-hands-free',
    'medela-swing-maxi',
    'medela-swing-maxi-hands-free'
);
