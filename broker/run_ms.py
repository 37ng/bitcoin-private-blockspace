# Process mempool.space API data into the onchain 4,375-block bars.

import json
from collections import defaultdict
from pathlib import Path
from typing import TypeAlias, TypedDict, cast

import requests

from fetch_ms import fetch

POOL_URL = "https://raw.githubusercontent.com/mempool/mining-pools/master/pools-v2.json"
DATA_DIR = Path(__file__).parent / "data"
ONCHAIN_PATH = Path(__file__).parents[1] / "chain" / "onchain" / "onchain_revenue_by_height.json"
OUTPUT_PATH = Path(__file__).parents[1] / "data" / "mempool_space_by_height.json"
# the first bar wholly inside the history, which starts 2023-12-04
FIRST_BLOCK = 822_500
# an acceleration is listed by the time it was added; none waited 5 days
ADDED_BEFORE_BAR = 7 * 86400
# mempool.space accelerate checkout: cost = feeDelta + mempoolBaseFee + vsizeFee;
# the history API omits the last two, so use the estimate API's 2026-12 quotes
BASE_FEE = 75_000
VSIZE_FEE = 50_000
VSIZE_FEE_ABOVE = 1_000
HEADERS = {"User-Agent": "bitcoin-private-blockspace/1.0 (research)"}
TIMEOUT = 30


class PoolEntry(TypedDict, total=False):
    id: int
    name: str


PoolNamesResponse: TypeAlias = dict[str, PoolEntry] | list[PoolEntry]


class Bar(TypedDict):
    first_block: int
    last_block: int
    blocks: int
    first_time: int
    last_time: int
    pools: dict[str, int]
    sum: int
    bid: int
    paid: int


BAR_KEYS = ("first_block", "last_block", "blocks", "first_time", "last_time")


def fetch_pool_names() -> dict[int, str]:
    response = requests.get(POOL_URL, headers=HEADERS, timeout=TIMEOUT)
    response.raise_for_status()
    payload = cast(PoolNamesResponse, response.json())
    if isinstance(payload, dict):
        entries = [dict(entry, name=entry.get("name") or name)
                   for name, entry in payload.items()
                   if isinstance(entry, dict)]
    elif isinstance(payload, list):
        entries = payload
    else:
        raise ValueError("pool list must be an object or array")
    pool_names = {}
    for entry in entries:
        pool_id = entry.get("id")
        pool_name = entry.get("name")
        if (isinstance(pool_id, int) and not isinstance(pool_id, bool)
                and isinstance(pool_name, str)):
            pool_names[pool_id] = pool_name
    return pool_names


def completed(records: list[dict]) -> list[dict]:
    return [record for record in records
            if "completed" in str(record.get("status", ""))]


def bar_records(bar: dict, data_dir: Path) -> list[dict]:
    path = data_dir / f"{bar['first_block']}.json"
    if path.exists():
        return json.loads(path.read_text())
    records = [record for record in fetch(bar["first_time"] - ADDED_BEFORE_BAR,
                                          bar["last_time"] + 1)
               if record.get("blockHeight") is not None
               and bar["first_block"] <= record["blockHeight"] <= bar["last_block"]]
    data_dir.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(records, indent=2) + "\n")
    return records


def paid(record: dict) -> int:
    size_fee = VSIZE_FEE if record.get("effectiveVsize", 0) > VSIZE_FEE_ABOVE else 0
    return (record.get("feeDelta") or 0) + BASE_FEE + size_fee


def aggregate_bar(bar: dict, records: list[dict],
                  pool_names: dict[int, str]) -> Bar:
    totals: defaultdict[str, int] = defaultdict(int)
    done = completed(records)
    for record in done:
        pool_name = pool_names.get(record.get("minedByPoolUniqueId"))
        if pool_name is not None:
            totals[pool_name] += record.get("bidBoost") or 0
    pools = dict(sorted(totals.items(), key=lambda item: item[1], reverse=True))
    return cast(Bar, {key: bar[key] for key in BAR_KEYS}
                | {"pools": pools, "sum": sum(pools.values()),
                   "bid": sum(record.get("feeDelta") or 0 for record in done),
                   "paid": sum(paid(record) for record in done)})


def missing_bars(onchain: dict, bars: list[Bar]) -> list[dict]:
    after = bars[-1]["first_block"] if bars else FIRST_BLOCK - 1
    return [bar for bar in onchain["bars"] if bar["first_block"] > after]


def run(data_dir: Path = DATA_DIR,
        output_path: Path = OUTPUT_PATH,
        onchain_path: Path = ONCHAIN_PATH) -> None:
    onchain = json.loads(onchain_path.read_text())
    bars: list[Bar] = (json.loads(output_path.read_text())["bars"]
                       if output_path.exists() else [])
    todo = missing_bars(onchain, bars)
    print(f"{len(bars)} bars in {output_path}; {len(todo)} to add")
    if not todo:
        return
    pool_names = fetch_pool_names()
    for bar in todo:
        print(f"bar {bar['first_block']}-{bar['last_block']}")
        bars.append(aggregate_bar(bar, bar_records(bar, data_dir), pool_names))
        payload = {"source": "mempool.space accelerator history (pools: bidBoost, "
                             "bid: feeDelta, paid: feeDelta + service fee)",
                   "pools_source": POOL_URL,
                   "unit": "satoshis",
                   "bar_blocks": onchain["bar_blocks"],
                   "bars": bars}
        output_path.write_text(json.dumps(payload, indent=2) + "\n")
    print(f"wrote {output_path}")
