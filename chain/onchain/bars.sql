SELECT
  DIV(number, ${bar_blocks}) * ${bar_blocks}       AS first_block,
  COUNT(*)                                          AS blocks,
  FORMAT_DATE('%Y-%m-01', MIN(timestamp_month))     AS first_month,
  FORMAT_DATE('%Y-%m-01', MAX(timestamp_month))     AS last_month
FROM `${src}.blocks`
WHERE timestamp_month >= DATE '${from_month}'
  AND number >= ${from_block}
GROUP BY first_block
ORDER BY first_block
