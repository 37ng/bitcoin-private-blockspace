-- Relayable transactions whose effective fee rate is below ${assumed_share} x the
-- block's floor, the pool's own and mempool.space accelerations left out.
-- payment: (floor - effective rate) x vsize.
SELECT
  block_number,
  COUNT(*) AS txs,
  SUM(virtual_size) AS vbytes,
  SUM(fee) AS fee_sats,
  CAST(SUM((floor_fee_rate - rate) * virtual_size) AS INT64) AS payment_sats
FROM (
  SELECT
    t.block_number,
    t.fee,
    t.virtual_size,
    f.floor_fee_rate,
    COALESCE(p.effective_fee_rate, t.raw_fee_rate) AS rate
  FROM `${dst}.txs` AS t
  JOIN `${dst}.floor` AS f USING (block_number)
  LEFT JOIN `${dst}.packages` AS p
    ON p.tx_id = FARM_FINGERPRINT(t.tx_hash) AND p.block_number = t.block_number
  LEFT JOIN `${dst}.nonrelayable` AS n USING (tx_hash, block_number)
  WHERE t.block_number BETWEEN ${first_block} AND ${last_block}
    AND NOT t.is_coinbase AND NOT t.is_pool_own AND n.tx_hash IS NULL
    AND t.tx_hash NOT IN UNNEST(${accelerated})
)
WHERE rate < ${assumed_share} * floor_fee_rate
GROUP BY block_number
ORDER BY block_number
