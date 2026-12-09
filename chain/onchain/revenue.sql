-- On-chain miner revenue: block subsidy and transaction fees, per month and
-- per payout address.
--
-- Reads `crypto_bitcoin.transactions` directly; no pipeline table is needed.
-- A block is tied to the address its coinbase pays the most to (ties go to
-- the lower output index). Outputs without an address, such as the
-- OP_RETURN witness commitment, are skipped. A pool name is attached where
-- that address is listed in mempool/mining-pools pools-v2.json, fetched at
-- run time; the address stays the key.
--
--   subsidy_sats  the schedule: 50 BTC halved every 210,000 blocks
--   fee_sats      the fees paid by the block's non-coinbase transactions
--
-- One row per (month, payout address). `month_first_block` and
-- `month_last_block` describe the whole month inside the window.
WITH scanned AS (
  SELECT
    t.block_number,
    t.block_timestamp_month AS block_month,
    t.is_coinbase,
    IF(t.is_coinbase, 0, CAST(t.fee AS INT64)) AS fee_sats,
    IF(t.is_coinbase,
       (SELECT o.addresses[SAFE_OFFSET(0)]
        FROM UNNEST(t.outputs) AS o
        WHERE ARRAY_LENGTH(o.addresses) > 0 AND o.value > 0
        ORDER BY o.value DESC, o.index
        LIMIT 1),
       NULL) AS payout_address
  FROM `${src}.transactions` AS t
  WHERE t.block_timestamp_month BETWEEN DATE '${start_month}' AND DATE '${end_month}'
    AND t.block_timestamp >= TIMESTAMP('${start_date}')
    AND t.block_timestamp <  TIMESTAMP('${end_date}')
),
blocks AS (
  SELECT
    block_number,
    ANY_VALUE(block_month) AS block_month,
    SUM(fee_sats) AS fee_sats,
    5000000000 >> DIV(block_number, 210000) AS subsidy_sats,
    COALESCE(MAX(payout_address), 'unknown') AS payout_address
  FROM scanned
  GROUP BY block_number
),
pools AS (
  SELECT address, pool_name FROM UNNEST(${pool_addresses})
)
SELECT
  FORMAT_DATE('%Y-%m', b.block_month)                          AS month,
  MIN(MIN(b.block_number)) OVER (PARTITION BY b.block_month)   AS month_first_block,
  MAX(MAX(b.block_number)) OVER (PARTITION BY b.block_month)   AS month_last_block,
  b.payout_address,
  p.pool_name,
  COUNT(*)                                                     AS blocks,
  MIN(b.block_number)                                          AS first_block,
  MAX(b.block_number)                                          AS last_block,
  SUM(b.subsidy_sats)                                          AS subsidy_sats,
  SUM(b.fee_sats)                                              AS fee_sats
FROM blocks AS b
LEFT JOIN pools AS p ON p.address = b.payout_address
GROUP BY b.block_month, b.payout_address, p.pool_name
ORDER BY month, SUM(b.subsidy_sats) + SUM(b.fee_sats) DESC, b.payout_address
