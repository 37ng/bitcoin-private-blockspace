-- Non-relayable transactions, the pool's own and mempool.space accelerations
-- left out.
--
-- The ancestor limit is the one rule that needs the CPFP packages. Every
-- transaction in one block was unconfirmed at the same moment, so one with
-- more in-block ancestors than the limit allows was refused by a default node.
--
--   before ${cluster_mempool_date}   more than ${ancestor_limit} in-block
--                                    ancestors, itself included, or more than
--                                    ${ancestor_size_limit_vb} vB of them
--   from ${cluster_mempool_date}     Core 31 replaced it with a cluster limit,
--                                    which names no single transaction, so
--                                    nothing is counted
--   from ${truc_standard_date}       a version 3 transaction may have
--                                    ${truc_ancestor_limit} ancestors,
--                                    itself included
CREATE OR REPLACE TABLE `${dst}.nonrelayable`
CLUSTER BY block_number
AS
WITH flagged AS (
  SELECT
    t.*,
    COALESCE(
        (t.block_timestamp < TIMESTAMP('${cluster_mempool_date}')
         AND (p.ancestor_count > ${ancestor_limit}
              OR p.ancestor_vsize > ${ancestor_size_limit_vb}))
     OR (t.block_timestamp >= TIMESTAMP('${truc_standard_date}')
         AND t.version = ${truc_version}
         AND p.ancestor_count > ${truc_ancestor_limit}),
      FALSE) AS nonrelay_ancestor_limit
  FROM `${dst}.txs` AS t
  LEFT JOIN `${dst}.packages` AS p
    ON p.tx_id = FARM_FINGERPRINT(t.tx_hash) AND p.block_number = t.block_number
  WHERE NOT t.is_coinbase AND NOT t.is_pool_own
    AND t.tx_hash NOT IN UNNEST(${accelerated})
)
SELECT
  tx_hash,
  block_number,
  fee,
  virtual_size,
  nonrelay_nonstandard_script,
  nonrelay_bare_multisig,
  nonrelay_op_return,
  nonrelay_multi_op_return,
  nonrelay_dust,
  nonrelay_version,
  nonrelay_truc,
  nonrelay_oversized,
  nonrelay_undersized,
  nonrelay_scriptsig_size,
  nonrelay_scriptsig_nonpush,
  nonrelay_sub_minrelay,
  nonrelay_ancestor_limit
FROM flagged
WHERE is_nonrelayable OR nonrelay_ancestor_limit
