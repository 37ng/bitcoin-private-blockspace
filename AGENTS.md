# architecture

`broker/` reads data from brokers like mempool.space.

`chain/` reads data from bitcoin chain. Every output is in 4,375-block bars, aligned with `chain/onchain/`; one bar is the smallest run.

- `chain/floor/` floor fee rate of each block.
- `chain/non-relayable/` detects non-relayable txs; payment = max(0, floor x vsize - fee).
- `chain/assumed/` relayable txs paying below 0.7 x the floor, aggregated.

# workflow

## data

Each pipeline lives in its own folder (`broker/`, `chain/onchain/`, `chain/floor/`, `chain/non-relayable/`, `chain/assumed/`) and runs through one `main.py` command.

Outputs are aggregated JSON, one record per 4,375-block bar, with bar edges from `chain/onchain/onchain_revenue_by_height.json`. Runs are incremental: each command adds only the bars it lacks.

| command | writes |
|---|---|
| `run-onchain` | `chain/onchain/onchain_revenue_by_height.json` (appends complete bars) |
| `run-ms` | `broker/data/<first_block>.json` raw, `data/mempool_space_by_height.json` (appends) |
| `run-bars` | `chain/non-relayable/non_relayable_by_height.json`, `chain/assumed/assumed_by_height.json` (upserts, newest bar first) |

Order: `run-onchain`, then `run-ms`, then `run-bars` (it reads bars from onchain and accelerated txids from `broker/data/`). Raw intermediates go to `out/` (gitignored).

## commands

run files in venv

```
.venv/bin/python main.py
```
