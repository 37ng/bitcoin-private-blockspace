SELECT block_number, p05_fee_rate, floor_fee_rate
FROM `${dst}.floor`
WHERE block_number BETWEEN ${first_block} AND ${last_block}
ORDER BY block_number
