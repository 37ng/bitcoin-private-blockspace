-- One row per non-relayable transaction that a policy test on the
-- transaction itself catches (txs.sql), with the pool's own and mempool.space
-- accelerations left out, as in nonrelayable.sql. The ancestor limit is not
-- tested here: it needs the CPFP packages, so reasons.py credits it with
-- whatever of the bar's payment these rows do not cover.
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
  nonrelay_sub_minrelay
FROM `${dst}.txs`
WHERE is_nonrelayable
  AND NOT is_coinbase AND NOT is_pool_own
  AND tx_hash NOT IN UNNEST(${accelerated})
  AND block_number BETWEEN ${first_block} AND ${last_block}
