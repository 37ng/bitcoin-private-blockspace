import itertools
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "utils"))

import bqio
import config
from unionfind import package_transactions

SCHEMA = [
    ("tx_hash", "STRING"),
    ("block_number", "INTEGER"),
    ("package_id", "STRING"),
    ("package_tx_count", "INTEGER"),
    ("package_fee", "INTEGER"),
    ("package_vsize", "INTEGER"),
    ("effective_fee_rate", "FLOAT"),
    ("ancestor_count", "INTEGER"),
    ("ancestor_vsize", "INTEGER"),
]
FLUSH_ROWS = 1_000_000


def package_rows(rows):
    for block_number, block_txs in itertools.groupby(
            rows, key=lambda r: r["block_number"]):
        for pkg in package_transactions(block_txs):
            pkg["block_number"] = block_number
            yield pkg


def batches(rows, size=FLUSH_ROWS):
    batch = []
    for row in rows:
        batch.append(row)
        if len(batch) >= size:
            yield batch
            batch = []
    if batch:
        yield batch


def load(rows, table, first):
    import pandas as pd
    from google.cloud import bigquery
    job_config = bigquery.LoadJobConfig(
        schema=[bigquery.SchemaField(n, t) for n, t in SCHEMA],
        write_disposition="WRITE_TRUNCATE" if first else "WRITE_APPEND")
    frame = pd.DataFrame(rows, columns=[n for n, _t in SCHEMA])
    bqio.client().load_table_from_dataframe(
        frame, table, job_config=job_config).result()


def run():
    table = f"{config.dst()}.packages"
    rows = bqio.stream(
        f"SELECT tx_hash, block_number, fee, virtual_size, parent_hashes "
        f"FROM `{config.dst()}.txs` WHERE in_package AND NOT is_coinbase "
        f"ORDER BY block_number", "packages")
    written = 0
    for batch in batches(package_rows(rows)):
        load(batch, table, first=written == 0)
        written += len(batch)
    if written == 0:
        load([], table, first=True)
    print(f"    {written:,} package rows")
