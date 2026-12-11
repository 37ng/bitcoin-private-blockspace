-- The floor of block b is the median of the p05 effective fee rate of
-- b-3, b-2, b-1, b+1, b+2, b+3, never b itself, so a pool cannot lower the
-- floor of its own block. All six neighbours must have a p05.
--
-- The p05 runs over relayable transactions that are not the pool's own.
CREATE OR REPLACE TABLE `${dst}.floor`
AS
WITH p05 AS (
  SELECT block_number, ANY_VALUE(p05) AS p05_fee_rate
  FROM (
    SELECT
      t.block_number,
      PERCENTILE_CONT(COALESCE(p.effective_fee_rate, t.raw_fee_rate),
                      ${floor_percentile})
        OVER (PARTITION BY t.block_number) AS p05
    FROM `${dst}.txs` AS t
    LEFT JOIN `${dst}.packages` AS p
    ON p.tx_id = FARM_FINGERPRINT(t.tx_hash) AND p.block_number = t.block_number
    WHERE NOT t.is_coinbase AND NOT t.is_pool_own AND NOT t.is_nonrelayable
      AND t.raw_fee_rate IS NOT NULL
  )
  GROUP BY block_number
)
SELECT
  block_number,
  p05_fee_rate,
  IF(ARRAY_LENGTH(sorted) = 6, (sorted[OFFSET(2)] + sorted[OFFSET(3)]) / 2, NULL)
    AS floor_fee_rate
FROM (
  SELECT
    c.block_number,
    ANY_VALUE(c.p05_fee_rate) AS p05_fee_rate,
    ARRAY_AGG(n.p05_fee_rate IGNORE NULLS ORDER BY n.p05_fee_rate) AS sorted
  FROM p05 AS c
  CROSS JOIN UNNEST([${neighbour_offsets}]) AS nb
  LEFT JOIN p05 AS n ON n.block_number = c.block_number + nb
  GROUP BY c.block_number
)
