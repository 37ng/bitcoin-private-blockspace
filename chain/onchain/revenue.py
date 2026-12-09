"""On-chain miner revenue per pool in 4,375-block bars, in two steps.

1. `fetch` runs `revenue.sql` against the public dataset and writes one raw
   file per month, `<raw dir>/YYYY-MM.json`: every block with its subsidy,
   fees, raw coinbase payout addresses and coinbase scriptSig (hex). No pool
   names yet.
2. `export` reads those files and mempool/mining-pools pools-v2.json (online),
   names each block's pool from its coinbase addresses, and writes
   `chain/onchain/onchain_revenue_by_height.json`.

A block's pool comes from its coinbase tag first: the longest pools-v2 tag
found in the coinbase text, if that length points at one pool. Failing that,
from its coinbase addresses, if they point at exactly one pool. A block
named by neither is dropped from the per-pool figures and counted under
`dropped`.
"""
import glob
import json
import os
import string
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "utils"))

import bqio
import config
import refresh_pools

SQL_PATH = os.path.join(HERE, "revenue.sql")
OUTPUT_PATH = os.path.join(HERE, "onchain_revenue_by_height.json")
RAW_DIR = os.path.join(config.OUT_DIR, "onchain_blocks")
POOLS_URL = refresh_pools.SOURCE
SATS = 100_000_000
# 210,000 / 48: every halving lands on a bar edge, about a month a bar.
BAR_BLOCKS = 4375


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
        "coinbase_hex": row["coinbase_hex"] or "",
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

def fetch_pools():
    pools = refresh_pools.convert(refresh_pools.fetch())
    if not pools:
        raise RuntimeError(f"{POOLS_URL} held no usable pools")
    return pools


def tag_index(pools):
    """lowercased tag -> set of pool names that use it."""
    index = {}
    for name, entry in pools.items():
        for tag in entry["tags"]:
            index.setdefault(tag.lower(), set()).add(name)
    return index


def coinbase_text(hex_str):
    try:
        raw = bytes.fromhex(hex_str or "")
    except ValueError:
        return ""
    return raw.decode("latin-1").lower()


def pool_by_tag(block, tags):
    text = coinbase_text(block.get("coinbase_hex"))
    found = [(len(tag), names) for tag, names in tags.items() if tag in text]
    if not found:
        return None
    longest = max(n for n, _ in found)
    names = set().union(*(names for n, names in found if n == longest))
    return next(iter(names)) if len(names) == 1 else None


def address_index(pools):
    """address -> set of pool names that list it."""
    index = {}
    for name, entry in pools.items():
        for addr in entry["addresses"]:
            index.setdefault(addr, set()).add(name)
    return index


def pool_by_address(block, index):
    """The one pool the coinbase addresses point at, else None."""
    names = set()
    for addr in block["coinbase_addresses"]:
        names |= index.get(addr, set())
    return next(iter(names)) if len(names) == 1 else None


def pool_of(block, index):
    """(pool, "tag" | "address") or (None, None)."""
    name = pool_by_tag(block, index["tags"])
    if name:
        return name, "tag"
    name = pool_by_address(block, index["addresses"])
    if name:
        return name, "address"
    return None, None


def build_index(pools):
    return {"tags": tag_index(pools), "addresses": address_index(pools)}


def attribute(blocks, index):
    """Blocks summed per pool, plus the unattributed ones under `dropped`."""
    matched_by = {"tag": 0, "address": 0}
    dropped = {"blocks": 0, "subsidy_sats": 0, "fee_sats": 0}
    by_pool = {}
    for b in blocks:
        name, how = pool_of(b, index)
        if name is None:
            bucket = dropped
        else:
            matched_by[how] += 1
            bucket = by_pool.setdefault(name, {
                "pool": name, "blocks": 0, "subsidy_sats": 0, "fee_sats": 0})
        bucket["blocks"] += 1
        bucket["subsidy_sats"] += b["subsidy_sats"]
        bucket["fee_sats"] += b["fee_sats"]
    pools = sorted(by_pool.values(), key=lambda p: (
        -(p["subsidy_sats"] + p["fee_sats"]), p["pool"]))
    return {"matched_by": matched_by, "dropped": dropped, "pools": pools}


def unix_seconds(stamp):
    return int(datetime.fromisoformat(stamp.replace("Z", "+00:00"))
               .timestamp())


def build_bars(blocks, index, size=None):
    size = size or BAR_BLOCKS
    blocks = sorted(blocks, key=lambda b: b["height"])
    heights = [b["height"] for b in blocks]
    if heights != list(range(len(heights))):
        missing = sorted(set(range(heights[-1] + 1)) - set(heights))[:5]
        raise ValueError(f"heights are not contiguous from 0; missing {missing}")
    bars = []
    for start in range(0, len(blocks) - size + 1, size):
        group = blocks[start:start + size]
        bars.append({
            "first_block": group[0]["height"],
            "last_block": group[-1]["height"],
            "blocks": size,
            "first_time": unix_seconds(group[0]["time"]),
            "last_time": unix_seconds(group[-1]["time"]),
            "subsidy_sats": sum(b["subsidy_sats"] for b in group),
            "fee_sats": sum(b["fee_sats"] for b in group),
            **attribute(group, index),
        })
    return bars


def read_raw(raw_dir):
    months = {}
    for path in sorted(glob.glob(os.path.join(raw_dir, "????-??.json"))):
        with open(path) as fh:
            data = json.load(fh)
        months[data["month"]] = data["blocks"]
    return months


def payload(bars):
    return {
        "source": f"{config.SOURCE}.transactions",
        "pools_source": POOLS_URL,
        "unit": "satoshis",
        "bar_blocks": BAR_BLOCKS,
        "note": (f"Miner revenue in bars of {BAR_BLOCKS:,} blocks by height, "
                 "so every halving lands on a bar edge; the last, partial bar "
                 "is left out. A block is credited to a pool by its coinbase "
                 "tag (longest pools-v2.json tag in the coinbase scriptSig), "
                 "else by its coinbase output addresses when they match "
                 "exactly one pool; `matched_by` counts each route. Other "
                 "blocks are counted under `dropped`; `pools` plus `dropped` "
                 "add up to the bar totals. subsidy_sats follows the halving "
                 "schedule; fee_sats is the fees paid by the block's "
                 "non-coinbase transactions. Times are unix seconds."),
        "bars": bars,
    }


def report(bars):
    dropped = sum(b["dropped"]["blocks"] for b in bars)
    total = sum(b["blocks"] for b in bars)
    print(f"{len(bars)} bars of {BAR_BLOCKS:,} blocks; "
          f"{dropped:,} of {total:,} blocks unattributed")
    print(f"{'first':>9}{'last':>9}{'dropped':>9}{'pools':>7}"
          f"{'subsidy BTC':>14}{'fee BTC':>12}  top pool")
    for b in bars[-12:]:
        top = b["pools"][0]["pool"] if b["pools"] else "-"
        print(f"{b['first_block']:>9}{b['last_block']:>9}"
              f"{b['dropped']['blocks']:>9,d}{len(b['pools']):>7}"
              f"{b['subsidy_sats'] / SATS:>14.4f}"
              f"{b['fee_sats'] / SATS:>12.4f}  {top}")


def current_month():
    return datetime.now(timezone.utc).strftime("%Y-%m")


def complete_months(raw, before):
    unfinished = sorted(m for m in raw if m >= before)
    if unfinished:
        print(f"skipping unfinished month(s): {', '.join(unfinished)}")
    return {m: blocks for m, blocks in raw.items() if m < before}


def export(out_path, raw_dir=RAW_DIR, before=None):
    raw = complete_months(read_raw(raw_dir), before or current_month())
    if not raw:
        print(f"no complete raw month files in {raw_dir}; "
              "run fetch-onchain-blocks")
        return 1
    pools = fetch_pools()
    print(f"{len(pools)} pools from {POOLS_URL}")
    bars = build_bars([b for m in sorted(raw) for b in raw[m]],
                      build_index(pools))
    report(bars)
    write_json(payload(bars), out_path)
    return 0
