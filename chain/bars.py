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
ACCELERATIONS_DIR = os.path.join(HERE, "..", "broker", "data")
MARGIN = max(abs(o) for o in config.NEIGHBOUR_OFFSETS)
TABLES = ("tx_base", "txs", "packages", "nonrelayable", "floor")
FLOOR_DIR = os.path.join(config.OUT_DIR, "floor")
# a bar's queries together scan about this many times its tx_base scan
BAR_COST = 3
OUTPUTS = {
    "non-relayable": "non_relayable_by_height.json",
    "assumed": "assumed_by_height.json",
}


def sql(folder, name):
    return os.path.join(HERE, folder, f"{name}.sql")


def onchain_bars():
    with open(ONCHAIN_PATH) as fh:
        return json.load(fh)["bars"]


def month(unix, days):
    day = datetime.fromtimestamp(unix, timezone.utc) + timedelta(days=days)
    return day.strftime("%Y-%m-01")


def accelerated(first_block):
    path = os.path.join(ACCELERATIONS_DIR, f"{first_block}.json")
    if not os.path.exists(path):
        return "ARRAY<STRING>[]"
    with open(path) as fh:
        txids = sorted({a["txid"] for a in json.load(fh)
                        if a["status"] == "completed"})
    return "ARRAY<STRING>[" + ", ".join(f"'{t}'" for t in txids) + "]"


def window(bar):
    return {
        "accelerated": accelerated(bar["first_block"]),
        "first_block": bar["first_block"],
        "last_block": bar["last_block"],
        "scan_first": max(bar["first_block"] - MARGIN, 0),
        "scan_last": bar["last_block"] + MARGIN,
        "first_month": month(bar["first_time"], -1),
        "last_month": month(bar["last_time"], 1),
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


def output_path(folder):
    return os.path.join(HERE, folder, OUTPUTS[folder])


def read_output(folder):
    if not os.path.exists(output_path(folder)):
        return []
    with open(output_path(folder)) as fh:
        return json.load(fh)["bars"]


def write_output(folder, records):
    revenue.write_json({
        "source": f"{config.SOURCE}.transactions",
        "pools_source": revenue.POOLS_URL,
        "unit": "satoshis",
        "bar_blocks": revenue.BAR_BLOCKS,
        "bars": sorted(records, key=lambda r: r["first_block"]),
    }, output_path(folder))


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


def todo(bars):
    done = set.intersection(*({r["first_block"] for r in read_output(f)}
                              for f in OUTPUTS))
    return [b for b in reversed(bars) if b["first_block"] not in done]


def affordable(bar):
    extra = window(bar)
    scan = bqio.render(sql("non-relayable", "tx_base"), extra)
    scanned = bqio.dry_run(scan[scan.index("\nAS\n") + 4:])
    used = bqio.month_usage()
    print(f"\nbar {bar['first_block']}-{bar['last_block']}: scan "
          f"{bqio.human_bytes(scanned)}, {bqio.human_bytes(used)} of "
          f"{bqio.human_bytes(config.MONTH_LIMIT_BYTES)} used this month")
    return used + BAR_COST * scanned <= config.MONTH_LIMIT_BYTES


def process(bar, pool_of):
    extra = window(bar)
    build(extra)
    floor = fetch_blocks("floor", extra)
    os.makedirs(FLOOR_DIR, exist_ok=True)
    with open(os.path.join(FLOOR_DIR, f"{bar['first_block']}.json"), "w") as fh:
        json.dump(floor, fh)
    records = {f: bar_record(bar, fetch_blocks(f, extra), pool_of) for f in OUTPUTS}
    for folder, record in records.items():
        kept = [r for r in read_output(folder)
                if r["first_block"] != bar["first_block"]]
        write_output(folder, kept + [record])


def pools_of(blocks, index):
    return {b["height"]: revenue.pool_of(b, index)[0] for b in blocks}


def run(dry=False):
    bars = todo(onchain_bars())
    print(f"{len(bars)} bar(s) to go")
    if not bars:
        return 0
    bqio.ensure_dataset()
    if dry:
        affordable(bars[0])
        return 0
    index = revenue.build_index(revenue.fetch_pools())
    onchain = {b["height"]: b for blocks in revenue.read_raw(revenue.RAW_DIR).values()
               for b in blocks}
    for bar in bars:
        if not affordable(bar):
            print("the monthly limit would run out; run again next month")
            return 0
        heights = range(bar["first_block"], bar["last_block"] + 1)
        process(bar, pools_of([onchain[h] for h in heights], index))
    return 0
