# architecture

`broker/` reads data from brokers like mempool.space.

`chain/` reads data from bitcoin chain. Every output is in 4,375-block bars, aligned with `chain/onchain/`; one bar is the smallest run.

- `chain/floor/` floor fee rate of each block.
- `chain/non-relayable/` relay-rule SQL that flags non-relayable txs, only so floor and assumed can leave them out (no output of its own).
- `chain/assumed/` relayable txs paying below 0.7 x the floor, aggregated.

# workflow

## data

Each pipeline lives in its own folder and runs through one `main.py` command.

Outputs are aggregated JSON, one record per 4,375-block bar, with bar edges from `chain/onchain/onchain_revenue_by_height.json`. Runs are incremental: each command adds only the bars it lacks.

## commands

run files in venv

```
.venv/bin/python main.py
```
