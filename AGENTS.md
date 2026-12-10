# architecture

`broker/` reads data from brokers like mempool.space.

`chain/` reads data from bitcoin chain. Every output is in 4,375-block bars, aligned with `chain/onchain/`; one bar is the smallest run.

- `chain/floor/` floor fee rate of each block.
- `chain/non-relayable/` detects non-relayable txs; payment = max(0, floor x vsize - fee).
- `chain/assumed/` relayable txs paying below 0.7 x the floor, aggregated.

# workflow

## commands

run files in venv

```
.venv/bin/python main.py
```
