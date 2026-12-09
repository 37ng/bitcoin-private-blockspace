"""Monthly on-chain miner revenue per pool, in two steps.

1. `fetch` runs `revenue.sql` against the public dataset and writes one raw
   file per month, `<raw dir>/YYYY-MM.json`: every block with its subsidy,
   fees and raw coinbase payout addresses. No pool names yet.
2. `export` reads those files and mempool/mining-pools pools-v2.json (online),
   names each block's pool from its coinbase addresses, and writes
   `data/onchain_revenue.json`.

A block is named only when its coinbase addresses point at exactly one pool.
A block matching no pool, or more than one, is dropped from the per-pool
figures and counted under `dropped`.
"""
import glob
import json
import os
import string
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "utils"))

import bqio
import config
import refresh_pools

SQL_PATH = os.path.join(HERE, "revenue.sql")
FILENAME = "onchain_revenue.json"
RAW_DIR = os.path.join(config.OUT_DIR, "onchain_blocks")
POOLS_URL = refresh_pools.SOURCE
SATS = 100_000_000


def subsidy_sats(height):
    """Block subsidy at a height, as consensus computes it."""
    halvings = height // 210_000
    return 0 if halvings >= 64 else (50 * SATS) >> halvings


# --- step 1: BigQuery -> raw blocks --------------------------------------

def sql():
    with open(SQL_PATH) as fh:
        return string.Template(fh.read()).substitute(config.template_vars())


def block_record(row):
    return {
        "height": int(row["block_number"]),
        "time": row["time"],
        "subsidy_sats": int(row["subsidy_sats"]),
        "fee_sats": int(row["fee_sats"] or 0),
        "coinbase_addresses": sorted(row["coinbase_addresses"] or []),
    }


def split_by_month(rows):
    months = {}
    for row in rows:
        months.setdefault(row["month"], []).append(block_record(row))
    for blocks in months.values():
        blocks.sort(key=lambda b: b["height"])
    return months


def write_json(data, path):
    text = json.dumps(data, indent=1) + "\n"
    if os.path.exists(path):
        with open(path) as fh:
            if fh.read() == text:
                print(f"{path} is already up to date")
                return False
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)
    print(f"wrote {path}")
    return True


def fetch(raw_dir=RAW_DIR, dry=False, yes=False):
    query = sql()
    scanned = bqio.dry_run(query)
    print(f"{config.START_DATE} to {config.END_DATE}: scans "
          f"{bqio.human_bytes(scanned)} (~${bqio.usd(scanned):.2f})")
    if dry:
        return 0
    if not yes and not bqio.confirm("run it?"):
        print("not run (pass --yes when not on a terminal)")
        return 1

    _job, result = bqio.run(query, "revenue")
    months = split_by_month(dict(r.items()) for r in result)
    if not months:
        print("the query returned no blocks; nothing to write")
        return 1
    for month, blocks in sorted(months.items()):
        write_json({"month": month, "source": f"{config.SOURCE}.transactions",
                    "blocks": blocks},
                   os.path.join(raw_dir, f"{month}.json"))
    return 0


# --- step 2: raw blocks + pools-v2.json -> revenue per pool --------------

def fetch_pools(url=POOLS_URL):
    pools = refresh_pools.convert(refresh_pools.fetch(url))
    if not pools:
        raise RuntimeError(f"{url} held no usable pools")
    return pools


def address_index(pools):
    """address -> set of pool names that list it."""
    index = {}
    for name, entry in pools.items():
        for addr in entry["addresses"]:
            index.setdefault(addr, set()).add(name)
    return index


def pool_of(block, index):
    """The one pool the coinbase addresses point at, else None."""
    names = set()
    for addr in block["coinbase_addresses"]:
        names |= index.get(addr, set())
    return next(iter(names)) if len(names) == 1 else None


def build_month(month, blocks, index):
    heights = [b["height"] for b in blocks]
    out = {
        "month": month,
        "first_block": min(heights),
        "last_block": max(heights),
        "blocks": len(blocks),
        "subsidy_sats": sum(b["subsidy_sats"] for b in blocks),
        "fee_sats": sum(b["fee_sats"] for b in blocks),
        "dropped": {"blocks": 0, "subsidy_sats": 0, "fee_sats": 0},
        "pools": [],
    }
    by_pool = {}
    for b in blocks:
        name = pool_of(b, index)
        if name is None:
            bucket = out["dropped"]
        else:
            bucket = by_pool.setdefault(name, {
                "pool": name, "blocks": 0,
                "first_block": b["height"], "last_block": b["height"],
                "subsidy_sats": 0, "fee_sats": 0, "addresses": set()})
            bucket["first_block"] = min(bucket["first_block"], b["height"])
            bucket["last_block"] = max(bucket["last_block"], b["height"])
            bucket["addresses"] |= {a for a in b["coinbase_addresses"]
                                    if name in index.get(a, ())}
        bucket["blocks"] += 1
        bucket["subsidy_sats"] += b["subsidy_sats"]
        bucket["fee_sats"] += b["fee_sats"]
    for p in by_pool.values():
        p["addresses"] = sorted(p["addresses"])
    out["pools"] = sorted(by_pool.values(), key=lambda p: (
        -(p["subsidy_sats"] + p["fee_sats"]), p["pool"]))
    return out


def read_raw(raw_dir):
    months = {}
    for path in sorted(glob.glob(os.path.join(raw_dir, "????-??.json"))):
        with open(path) as fh:
            data = json.load(fh)
        months[data["month"]] = data["blocks"]
    return months


def payload(months, pools_url):
    out = {
        "source": f"{config.SOURCE}.transactions",
        "pools_source": pools_url,
        "unit": "satoshis",
        "note": ("Miner revenue per calendar month (UTC). A block is credited "
                 "to a pool only when its coinbase output addresses match "
                 "exactly one pool in pools-v2.json; other blocks are counted "
                 "under `dropped` and left out of `pools`. Month totals "
                 "include every block. subsidy_sats follows the halving "
                 "schedule; fee_sats is the fees paid by the block's "
                 "non-coinbase transactions. Block numbers are heights."),
        "months": months,
    }
    if months:
        out["first_month"] = months[0]["month"]
        out["last_month"] = months[-1]["month"]
    return out


def report(months):
    print(f"\n=== {len(months)} months ===")
    print(f"{'month':<9}{'first':>9}{'last':>9}{'blocks':>8}{'dropped':>9}"
          f"{'pools':>7}{'subsidy BTC':>14}{'fee BTC':>12}")
    for m in months:
        print(f"{m['month']:<9}{m['first_block']:>9}{m['last_block']:>9}"
              f"{m['blocks']:>8,d}{m['dropped']['blocks']:>9,d}"
              f"{len(m['pools']):>7}{m['subsidy_sats'] / SATS:>14.4f}"
              f"{m['fee_sats'] / SATS:>12.4f}")


def export(out_path, raw_dir=RAW_DIR, pools_url=POOLS_URL):
    raw = read_raw(raw_dir)
    if not raw:
        print(f"no raw month files in {raw_dir}; run fetch-onchain-blocks")
        return 1
    pools = fetch_pools(pools_url)
    print(f"{len(pools)} pools from {pools_url}")
    index = address_index(pools)
    months = [build_month(m, raw[m], index) for m in sorted(raw)]
    report(months)
    write_json(payload(months, pools_url), out_path)
    return 0
