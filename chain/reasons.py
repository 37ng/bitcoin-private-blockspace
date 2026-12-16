"""Split each non-relayable bar's payment by the reason the transaction was
refused, without the CPFP packages.

Every bar of chain/non-relayable/non_relayable_by_height.json that has no
"reasons" gets one: tx_base and txs are rebuilt for the bar, reasons.sql lists
the flagged transactions, and each one's payment, max(0, floor x vsize - fee),
uses the block floors run-bars left in out/floor/<first_block>.json. A
transaction failing several tests is credited to the first REASONS group it
fails. What the listed transactions do not cover of the bar's "sum" is the
ancestor limit, the one test that needs the packages.
"""
import json
import os

import bars
import bqio
import config

REASONS = (
    ("OP_RETURN", ("nonrelay_op_return", "nonrelay_multi_op_return")),
    ("dust", ("nonrelay_dust",)),
    ("script", ("nonrelay_nonstandard_script", "nonrelay_bare_multisig",
                "nonrelay_scriptsig_size", "nonrelay_scriptsig_nonpush")),
    ("size", ("nonrelay_oversized", "nonrelay_undersized")),
    ("version", ("nonrelay_version", "nonrelay_truc")),
    ("fee rate", ("nonrelay_sub_minrelay",)),
)
ANCESTORS = "ancestor limit"
FOLDER = "non-relayable"


def reason_of(tx):
    for name, flags in REASONS:
        if any(tx.get(flag) for flag in flags):
            return name
    return None


def payment(tx, floor_rate):
    if floor_rate is None:
        return 0
    return max(floor_rate * tx["virtual_size"] - (tx["fee"] or 0), 0)


def floors(first_block):
    path = os.path.join(bars.FLOOR_DIR, f"{first_block}.json")
    with open(path) as fh:
        return {b["block_number"]: b["floor_fee_rate"] for b in json.load(fh)}


def split(record, txs, floor_of):
    paid = {name: 0.0 for name, _ in REASONS}
    count = {name: 0 for name, _ in REASONS}
    for tx in txs:
        name = reason_of(tx)
        if name is None:
            continue
        paid[name] += payment(tx, floor_of.get(tx["block_number"]))
        count[name] += 1
    reasons = {name: int(value) for name, value in paid.items()}
    reasons[ANCESTORS] = max(record["sum"] - sum(reasons.values()), 0)
    count[ANCESTORS] = max(record["txs"] - sum(count.values()), 0)
    return reasons, count


def todo(records):
    return [r for r in sorted(records, key=lambda r: -r["first_block"])
            if "reasons" not in r]


def build(extra):
    for table in ("tx_base", "txs"):
        bqio.client().delete_table(f"{config.dst()}.{table}", not_found_ok=True)
    for name in ("tx_base", "txs"):
        bqio.run(bqio.render(bars.sql(FOLDER, name), extra), name)
    bqio.client().delete_table(f"{config.dst()}.tx_base")


def process(record):
    extra = bars.window(record)
    floor_of = floors(record["first_block"])
    build(extra)
    txs = list(bqio.stream(bqio.render(bars.sql(FOLDER, "reasons"), extra),
                           "reasons"))
    record["reasons"], record["reason_txs"] = split(record, txs, floor_of)
    print(f"    {record['first_block']}: {record['reasons']}")


def run(dry=False):
    records = bars.read_output(FOLDER)
    pending = todo(records)
    print(f"{len(pending)} bar(s) to go")
    if not pending:
        return 0
    missing = [r["first_block"] for r in pending if not os.path.exists(
        os.path.join(bars.FLOOR_DIR, f"{r['first_block']}.json"))]
    if missing:
        print(f"no floors in {bars.FLOOR_DIR} for {missing}; run-bars writes them")
        return 1
    bqio.ensure_dataset()
    if dry:
        extra = bars.window(pending[0])
        scan = bqio.render(bars.sql(FOLDER, "tx_base"), extra)
        print(f"next bar scans {bqio.human_bytes(bqio.dry_run(scan[scan.index(chr(10) + 'AS' + chr(10)) + 4:]))}")
        return 0
    for record in pending:
        process(record)
        bars.write_output(FOLDER, records)
    return 0
