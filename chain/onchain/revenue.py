"""Monthly on-chain miner revenue, per payout address, as one JSON file.

Runs `revenue.sql` against the public dataset and merges the months it
returns into `data/onchain_revenue.json`, replacing any month already there.
"""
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
SATS = 100_000_000


def subsidy_sats(height):
    """Block subsidy at a height, as consensus computes it."""
    halvings = height // 210_000
    return 0 if halvings >= 64 else (50 * SATS) >> halvings


POOLS_URL = refresh_pools.SOURCE


def _sql_string(value):
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def pool_address_sql(pools):
    """`pools` is upstream pools-v2.json, as `refresh_pools.convert` returns it.

    An address claimed by more than one pool names no pool.
    """
    owners = {}
    for name, entry in pools.items():
        for addr in entry["addresses"]:
            owners.setdefault(addr, set()).add(name)
    rows = [f"STRUCT({_sql_string(next(iter(names)))} AS pool_name, "
            f"{_sql_string(addr)} AS address)"
            for addr, names in sorted(owners.items()) if len(names) == 1]
    if not rows:
        return "ARRAY<STRUCT<pool_name STRING, address STRING>>[]"
    return "[\n    " + ",\n    ".join(rows) + "\n  ]"


def fetch_pools(url=POOLS_URL):
    pools = refresh_pools.convert(refresh_pools.fetch(url))
    if not pools:
        raise RuntimeError(f"{url} held no usable pools")
    return pools


def sql(pools):
    with open(SQL_PATH) as fh:
        text = fh.read()
    values = dict(config.template_vars(), pool_addresses=pool_address_sql(pools))
    return string.Template(text).substitute(values)


def build(rows):
    """Group query rows (one per month and address) into month records."""
    months = {}
    for r in rows:
        m = months.setdefault(r["month"], {
            "month": r["month"],
            "first_block": int(r["month_first_block"]),
            "last_block": int(r["month_last_block"]),
            "blocks": 0,
            "subsidy_sats": 0,
            "fee_sats": 0,
            "pools": [],
        })
        pool = {
            "address": r["payout_address"],
            "pool": r["pool_name"],
            "blocks": int(r["blocks"]),
            "first_block": int(r["first_block"]),
            "last_block": int(r["last_block"]),
            "subsidy_sats": int(r["subsidy_sats"]),
            "fee_sats": int(r["fee_sats"] or 0),
        }
        m["pools"].append(pool)
        m["blocks"] += pool["blocks"]
        m["subsidy_sats"] += pool["subsidy_sats"]
        m["fee_sats"] += pool["fee_sats"]
    for m in months.values():
        m["pools"].sort(key=lambda p: (-(p["subsidy_sats"] + p["fee_sats"]),
                                       p["address"]))
    return [months[k] for k in sorted(months)]


def read(path):
    if not os.path.exists(path):
        return []
    with open(path) as fh:
        return json.load(fh).get("months", [])


def merge(existing, fresh):
    by_month = {m["month"]: m for m in existing}
    for m in fresh:
        by_month[m["month"]] = m
    return [by_month[k] for k in sorted(by_month)]


def payload(months):
    out = {
        "source": f"{config.SOURCE}.transactions",
        "unit": "satoshis",
        "note": ("Miner revenue per calendar month (UTC). A block is credited "
                 "to the address its coinbase pays the most; `pool` is the "
                 "name mempool/mining-pools pools-v2.json gives that address, "
                 "or null. subsidy_sats "
                 "follows the halving schedule; fee_sats is the fees paid by "
                 "the block's non-coinbase transactions. first_block and "
                 "last_block are block heights."),
        "months": months,
    }
    if months:
        out["first_month"] = months[0]["month"]
        out["last_month"] = months[-1]["month"]
    return out


def write(data, path):
    text = json.dumps(data, indent=2) + "\n"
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


def report(months):
    print(f"\n=== {len(months)} months ===")
    print(f"{'month':<9}{'first':>9}{'last':>9}{'blocks':>8}{'addrs':>7}"
          f"{'subsidy BTC':>14}{'fee BTC':>12}")
    for m in months:
        print(f"{m['month']:<9}{m['first_block']:>9}{m['last_block']:>9}"
              f"{m['blocks']:>8,d}{len(m['pools']):>7}"
              f"{m['subsidy_sats'] / SATS:>14.4f}{m['fee_sats'] / SATS:>12.4f}")


def export(out_path, dry=False, yes=False, pools_url=POOLS_URL):
    pools = fetch_pools(pools_url)
    print(f"{len(pools)} pools from {pools_url}")
    query = sql(pools)
    scanned = bqio.dry_run(query)
    print(f"{config.START_DATE} to {config.END_DATE}: scans "
          f"{bqio.human_bytes(scanned)} (~${bqio.usd(scanned):.2f})")
    if dry:
        return 0
    if not yes and not bqio.confirm("run it?"):
        print("not run (pass --yes when not on a terminal)")
        return 1

    _job, result = bqio.run(query, "revenue")
    fresh = build(dict(r.items()) for r in result)
    if not fresh:
        print("the query returned no blocks; nothing to write")
        return 1

    months = merge(read(out_path), fresh)
    report(fresh)
    write(payload(months), out_path)
    return 0
