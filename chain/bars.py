import glob
import json
import os
import sys
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
for folder in ("floor", "onchain"):
    sys.path.insert(0, os.path.join(HERE, folder))
sys.path.insert(0, os.path.join(HERE, "..", "utils"))

import bqio
import config
import packages
import revenue

ONCHAIN_PATH = os.path.join(HERE, "onchain", "onchain_revenue_by_height.json")
MARGIN = max(abs(o) for o in config.NEIGHBOUR_OFFSETS)
TABLES = ("tx_base", "txs", "packages", "nonrelayable", "floor")
OUTPUTS = {
    "non-relayable": "non_relayable_by_height.json",
    "assumed": "assumed_by_height.json",
}


def sql(folder, name):
    return os.path.join(HERE, folder, f"{name}.sql")


def raw_dir(folder):
    return os.path.join(config.OUT_DIR, folder)


def onchain_bars():
    with open(ONCHAIN_PATH) as fh:
        return json.load(fh)["bars"]


def select(bars, first, last):
    starts = [b["first_block"] for b in bars]
    for height in (first, last):
        if height not in starts:
            sys.exit(f"{height} is not the first block of a bar")
    return [b for b in bars if first <= b["first_block"] <= last]


def month(unix, days):
    day = datetime.fromtimestamp(unix, timezone.utc) + timedelta(days=days)
    return day.strftime("%Y-%m-01")


def window(bars):
    return {
        "first_block": bars[0]["first_block"],
        "last_block": bars[-1]["last_block"],
        "scan_first": max(bars[0]["first_block"] - MARGIN, 0),
        "scan_last": bars[-1]["last_block"] + MARGIN,
        "first_month": month(bars[0]["first_time"], -1),
        "last_month": month(bars[-1]["last_time"], 1),
    }


def build(extra):
    for table in TABLES:
        bqio.client().delete_table(f"{config.dst()}.{table}", not_found_ok=True)
    for folder, name in (("non-relayable", "tx_base"), ("non-relayable", "txs")):
        bqio.run(bqio.render(sql(folder, name), extra), name)
    bqio.client().delete_table(f"{config.dst()}.tx_base")
    packages.run()
    for folder, name in (("non-relayable", "nonrelayable"), ("floor", "floor")):
        bqio.run(bqio.render(sql(folder, name), extra), name)


def fetch_blocks(folder, extra):
    _job, result = bqio.run(bqio.render(sql(folder, "blocks"), extra),
                            f"{folder}/blocks")
    return [{k: (float(v) if k.endswith("_rate") and v is not None else v)
             for k, v in row.items()} for row in result]


def write_raw(folder, bars, rows):
    os.makedirs(raw_dir(folder), exist_ok=True)
    for bar in bars:
        lo, hi = bar["first_block"], bar["last_block"]
        blocks = [r for r in rows if lo <= r["block_number"] <= hi]
        path = os.path.join(raw_dir(folder), f"{lo}.json")
        with open(path, "w") as fh:
            json.dump(blocks, fh)
        print(f"    wrote {path} ({len(blocks):,} blocks)")


def read_raw(folder):
    raw = {}
    for path in glob.glob(os.path.join(raw_dir(folder), "*.json")):
        with open(path) as fh:
            raw[int(os.path.basename(path)[:-5])] = json.load(fh)
    return raw


def pools_by_height(heights):
    index = revenue.build_index(revenue.fetch_pools())
    out = {}
    for blocks in revenue.read_raw(revenue.RAW_DIR).values():
        for block in blocks:
            if block["height"] in heights:
                out[block["height"]] = revenue.pool_of(block, index)[0]
    return out


def bar_record(bar, blocks, pool_of):
    pools, dropped = {}, 0
    for b in blocks:
        name = pool_of.get(b["block_number"])
        if name is None:
            dropped += b["payment_sats"] or 0
        else:
            pools[name] = pools.get(name, 0) + (b["payment_sats"] or 0)
    return {
        **{k: bar[k] for k in ("first_block", "last_block", "blocks",
                               "first_time", "last_time")},
        "txs": sum(b["txs"] for b in blocks),
        "vbytes": sum(b["vbytes"] for b in blocks),
        "fee_sats": sum(b["fee_sats"] for b in blocks),
        "pools": dict(sorted(pools.items(), key=lambda p: (-p[1], p[0]))),
        "dropped": dropped,
        "sum": sum(pools.values()) + dropped,
    }


def export():
    bars = {b["first_block"]: b for b in onchain_bars()}
    raws = {folder: read_raw(folder) for folder in OUTPUTS}
    heights = {b["block_number"] for raw in raws.values()
               for blocks in raw.values() for b in blocks}
    pool_of = pools_by_height(heights)
    for folder, filename in OUTPUTS.items():
        records = [bar_record(bars[first], raws[folder][first], pool_of)
                   for first in sorted(raws[folder]) if first in bars]
        revenue.write_json({
            "source": f"{config.SOURCE}.transactions",
            "pools_source": revenue.POOLS_URL,
            "unit": "satoshis",
            "bar_blocks": revenue.BAR_BLOCKS,
            "bars": records,
        }, os.path.join(HERE, folder, filename))


def run(first, last, dry=False, yes=False):
    bars = select(onchain_bars(), first, last)
    extra = window(bars)
    print(f"{len(bars)} bar(s), blocks {extra['first_block']}-{extra['last_block']}")
    bqio.ensure_dataset()
    scan = bqio.render(sql("non-relayable", "tx_base"), extra)
    scanned = bqio.dry_run(scan[scan.index("\nAS\n") + 4:])
    used = bqio.month_usage()
    print(f"tx_base scans {bqio.human_bytes(scanned)}; "
          f"{bqio.human_bytes(used)} of {bqio.human_bytes(config.FREE_TIER_BYTES)} "
          f"used this month")
    if dry:
        return 0
    if not yes and not bqio.confirm("run it?"):
        print("not run (pass --yes when not on a terminal)")
        return 1
    build(extra)
    for folder in ("floor", *OUTPUTS):
        write_raw(folder, bars, fetch_blocks(folder, extra))
    export()
    return 0
