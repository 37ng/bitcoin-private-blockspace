# Process mempool.space API data to produce monthly aggregates.

import json
from collections import defaultdict
from pathlib import Path
from typing import TypeAlias, TypedDict, cast

import requests

POOL_URL = "https://raw.githubusercontent.com/mempool/mining-pools/master/pools-v2.json"
DATA_DIR = Path(__file__).parent / "data"
SITE_DATA_DIR = (Path(__file__).parents[2] / "37ng.github.io" / "src" /
                 "posts" / "2-bitcoin" / "data")
MONTH_OUTPUT_PATH = SITE_DATA_DIR / "mempool-space-by-month.json"
# First month of mempool.space accelerator data used. The API's history
# starts on 2023-12-04, so 2023-12 is a partial month (70 accelerations, all
# Foundry USA, Dec 4-23). 2024-01 is the first full month. Raw files for
# earlier months stay in data/ but are left out of the aggregate.
FIRST_MONTH = "2024-01"
HEADERS = {"User-Agent": "bitcoin-private-blockspace/1.0 (research)"}
TIMEOUT = 30


class PoolEntry(TypedDict, total=False):
    id: int
    name: str


PoolNamesResponse: TypeAlias = dict[str, PoolEntry] | list[PoolEntry]


class MonthlyFeeDeltas(TypedDict):
    pools: dict[str, int]
    sum: int


def fetch_pool_names(url: str = POOL_URL) -> dict[int, str]:
    response = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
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


def aggregate_pool_fees(
        data_dir: Path,
        pool_names: dict[int, str],
        first_month: str = FIRST_MONTH,
) -> dict[str, MonthlyFeeDeltas]:
    monthly_totals: dict[str, defaultdict[str, int]] = {}
    for path in sorted(data_dir.glob("*.json")):
        month = path.stem
        if month < first_month:
            continue
        monthly_totals[month] = defaultdict(int)
        content = path.read_text()
        if not content.strip():
            continue
        records = json.loads(content)
        for record in records:
            if "completed" not in str(record.get("status", "")):
                continue
            pool_name = pool_names.get(record.get("minedByPoolUniqueId"))
            if pool_name is None:
                continue
            fee_delta = record.get("feeDelta") or 0
            monthly_totals[month][pool_name] += fee_delta

    by_month: dict[str, MonthlyFeeDeltas] = {}
    for month, totals in monthly_totals.items():
        pools = dict(sorted(totals.items(), key=lambda item: item[1],
                            reverse=True))
        by_month[month] = {"pools": pools, "sum": sum(pools.values())}
    return by_month


def run(data_dir: Path = DATA_DIR, pool_url: str = POOL_URL,
        month_output_path: Path = MONTH_OUTPUT_PATH) -> None:
    by_month = aggregate_pool_fees(data_dir, fetch_pool_names(pool_url))
    month_output_path.write_text(json.dumps(by_month, indent=2) + "\n")
    print(f"wrote {month_output_path}")