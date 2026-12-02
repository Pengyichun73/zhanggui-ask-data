START TRANSACTION;

SELECT id FROM metric_info WHERE id = 'AOV' FOR UPDATE;

UPDATE metric_info
SET relevant_columns = JSON_ARRAY('fact_order.order_amount')
WHERE id = 'AOV'
  AND relevant_columns IS NOT NULL
  AND JSON_LENGTH(relevant_columns) = 1
  AND JSON_UNQUOTE(JSON_EXTRACT(relevant_columns, '$[0]')) = 'fact_order.order_quantity'
  AND EXISTS (SELECT 1 FROM column_info WHERE id = 'fact_order.order_amount');

UPDATE metric_info
SET alias = JSON_ARRAY('平均订单金额')
WHERE id = 'AOV'
  AND alias = JSON_ARRAY('平均单价', '平均订单金额')
  AND relevant_columns = JSON_ARRAY('fact_order.order_amount');

DELETE FROM column_metric
WHERE metric_id = 'AOV'
  AND column_id = 'fact_order.order_quantity'
  AND EXISTS (
      SELECT 1 FROM metric_info
      WHERE id = 'AOV'
        AND relevant_columns = JSON_ARRAY('fact_order.order_amount')
  );

INSERT INTO column_metric (column_id, metric_id)
SELECT 'fact_order.order_amount', 'AOV'
FROM metric_info
WHERE id = 'AOV'
  AND relevant_columns = JSON_ARRAY('fact_order.order_amount')
  AND EXISTS (SELECT 1 FROM column_info WHERE id = 'fact_order.order_amount')
  AND NOT EXISTS (
      SELECT 1 FROM column_metric
      WHERE column_id = 'fact_order.order_amount' AND metric_id = 'AOV'
  );

COMMIT;
