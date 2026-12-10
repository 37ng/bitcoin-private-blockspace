# Process mempool.space API data into the onchain 4,375-block bars.

import json
from collections import defaultdict
from pathlib import Path
from typing import TypeAlias, TypedDict, cast

import requests

POOL_URL = "https://raw.githubusercontent.com/mempool/mining-pools/master/pools-v2.json"
DATA_DIR = Path(__file__).parent / "data"
ONCHAIN_PATH = Path(__file__).parents[1] / "chain" / "onchain" / "onchain_revenue_by_height.json"
OUTPUT_PATH = Path(__file__).parents[1] / "data" / "mempool_space_by_height.json"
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


def read_completed(data_dir: Path) -> list[dict]:
    records = []
    for path in sorted(data_dir.glob("*.json")):
        content = path.read_text()
        if not content.strip():
            continue
        records += [record for record in json.loads(content)
                    if "completed" in str(record.get("status", ""))
                    and record.get("blockHeight") is not None]
    return records


def aggregate_pool_fees(
        records: list[dict],
        onchain: dict,
        pool_names: dict[int, str],
) -> list[Bar]:
    heights = [record["blockHeight"] for record in records]
    if not heights:
        return []
    first_height, last_height = min(heights), max(heights)
    size = onchain["bar_blocks"]
    covered = [bar for bar in onchain["bars"]
               if bar["first_block"] >= first_height
               and bar["last_block"] <= last_height]
    totals = {bar["first_block"]: defaultdict(int) for bar in covered}
    for record in records:
        pool_name = pool_names.get(record.get("minedByPoolUniqueId"))
        if pool_name is None:
            continue
        first_block = record["blockHeight"] // size * size
        if first_block in totals:
            totals[first_block][pool_name] += record.get("bidBoost") or 0

    result: list[Bar] = []
    for bar in covered:
        pools = dict(sorted(totals[bar["first_block"]].items(),
                            key=lambda item: item[1], reverse=True))
        result.append({key: bar[key] for key in BAR_KEYS}
                      | {"pools": pools, "sum": sum(pools.values())})
    return result


def run(data_dir: Path = DATA_DIR,
        output_path: Path = OUTPUT_PATH,
        onchain_path: Path = ONCHAIN_PATH) -> None:
    onchain = json.loads(onchain_path.read_text())
    bars = aggregate_pool_fees(read_completed(data_dir), onchain,
                               fetch_pool_names())
    payload = {"source": "mempool.space accelerator history (bidBoost)",
               "pools_source": POOL_URL,
               "unit": "satoshis",
               "bar_blocks": onchain["bar_blocks"],
               "bars": bars}
    output_path.write_text(json.dumps(payload, indent=2) + "\n")
    print(f"wrote {output_path}")
