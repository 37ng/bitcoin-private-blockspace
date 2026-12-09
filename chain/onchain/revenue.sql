-- On-chain miner revenue, one row per block, with the coinbase's raw payout
-- addresses and scriptSig. Pool naming happens afterwards in Python
-- (`revenue.py`).
--
-- Reads `crypto_bitcoin.transactions` directly; no pipeline table is needed.
--
--   subsidy_sats        the schedule: 50 BTC halved every 210,000 blocks
--   fee_sats            fees paid by the block's non-coinbase transactions
--   coinbase_addresses  every address a coinbase output with value > 0 pays
--   coinbase_hex        the coinbase scriptSig (`blocks.coinbase_param`), hex
WITH scanned AS (
  SELECT
    t.block_number,
    t.block_timestamp,
    t.block_timestamp_month AS block_month,
    IF(t.is_coinbase, 0, CAST(t.fee AS INT64)) AS fee_sats,
    IF(t.is_coinbase,
       ARRAY(SELECT DISTINCT a
             FROM UNNEST(t.outputs) AS o, UNNEST(o.addresses) AS a
             WHERE o.value > 0),
       ARRAY<STRING>[]) AS coinbase_addresses
  FROM `${src}.transactions` AS t
  WHERE t.block_timestamp_month BETWEEN DATE '${start_month}' AND DATE '${end_month}'
    AND t.block_timestamp >= TIMESTAMP('${start_date}')
    AND t.block_timestamp <  TIMESTAMP('${end_date}')
),
per_block AS (
  SELECT
    block_number,
    FORMAT_DATE('%Y-%m', ANY_VALUE(block_month))                 AS month,
    FORMAT_TIMESTAMP('%Y-%m-%dT%H:%M:%SZ', MIN(block_timestamp)) AS time,
    5000000000 >> DIV(block_number, 210000)                      AS subsidy_sats,
    SUM(fee_sats)                                                AS fee_sats,
    ARRAY_CONCAT_AGG(coinbase_addresses)                         AS coinbase_addresses
  FROM scanned
  GROUP BY block_number
)
SELECT
  p.*,
  b.coinbase_param AS coinbase_hex
FROM per_block AS p
LEFT JOIN `${src}.blocks` AS b
  ON b.number = p.block_number
 AND b.timestamp_month BETWEEN DATE '${start_month}' AND DATE '${end_month}'
ORDER BY p.block_number
