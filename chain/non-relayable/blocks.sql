-- payment: what the space would have cost at the block's floor, less the fee
-- paid on chain.
SELECT
  n.block_number,
  COUNT(*) AS txs,
  SUM(n.virtual_size) AS vbytes,
  SUM(n.fee) AS fee_sats,
  CAST(SUM(GREATEST(f.floor_fee_rate * n.virtual_size - n.fee, 0)) AS INT64)
    AS payment_sats
FROM `${dst}.nonrelayable` AS n
JOIN `${dst}.floor` AS f USING (block_number)
WHERE n.block_number BETWEEN ${first_block} AND ${last_block}
GROUP BY n.block_number
ORDER BY n.block_number
