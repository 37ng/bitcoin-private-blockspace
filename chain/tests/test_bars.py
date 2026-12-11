import glob
import os

import pytest

import bars
import bqio

BARS = [
    {"first_block": 0, "last_block": 4374, "blocks": 4375,
     "first_time": 1231006505, "last_time": 1233000000},
    {"first_block": 4375, "last_block": 8749, "blocks": 4375,
     "first_time": 1233000600, "last_time": 1235700000},
]
# chain/onchain/ renders its own SQL (revenue.render), with its own values.
SQL_FILES = sorted(p for p in glob.glob(os.path.join(bars.HERE, "*", "*.sql"))
                   if os.path.basename(os.path.dirname(p)) != "onchain")


def test_window_reaches_past_the_bar_for_the_neighbours():
    w = bars.window(BARS[0])
    assert (w["first_block"], w["last_block"]) == (0, 4374)
    assert (w["scan_first"], w["scan_last"]) == (0, 4377)
    assert (w["first_month"], w["last_month"]) == ("2009-01-01", "2009-01-01")
    assert bars.window(BARS[1])["scan_first"] == 4372


def test_todo_is_newest_first_and_skips_bars_in_both_outputs(monkeypatch):
    done = {"non-relayable": [{"first_block": 4375}, {"first_block": 0}],
            "assumed": [{"first_block": 4375}]}
    monkeypatch.setattr(bars, "read_output", lambda f: done[f])
    assert bars.todo(BARS) == [BARS[0]]
    done["assumed"] = []
    assert bars.todo(BARS) == [BARS[1], BARS[0]]


@pytest.mark.parametrize("path", SQL_FILES, ids=os.path.basename)
def test_every_sql_renders(path):
    assert "${" not in bqio.render(path, bars.window(BARS[0]))


def test_bar_record_splits_payment_by_pool():
    blocks = [
        {"block_number": 1, "txs": 2, "vbytes": 300, "fee_sats": 10, "payment_sats": 500},
        {"block_number": 2, "txs": 1, "vbytes": 100, "fee_sats": 0, "payment_sats": 200},
        {"block_number": 3, "txs": 1, "vbytes": 100, "fee_sats": 0, "payment_sats": None},
        {"block_number": 4, "txs": 1, "vbytes": 100, "fee_sats": 5, "payment_sats": 50},
    ]
    record = bars.bar_record(BARS[0], blocks, {1: "A", 2: "B", 3: "A"})
    assert record["pools"] == {"A": 500, "B": 200}
    assert list(record["pools"]) == ["A", "B"]
    assert record["dropped"] == 50
    assert record["sum"] == 750
    assert (record["txs"], record["vbytes"], record["fee_sats"]) == (5, 600, 15)
    assert record["first_block"] == 0 and record["blocks"] == 4375


def test_accelerated_reads_completed_txids(tmp_path, monkeypatch):
    (tmp_path / "4375.json").write_text(
        '[{"txid": "bb", "status": "completed"}, {"txid": "aa", "status": "completed"},'
        ' {"txid": "cc", "status": "failed"}]')
    monkeypatch.setattr(bars, "ACCELERATIONS_DIR", str(tmp_path))
    assert bars.accelerated(4375) == "ARRAY<STRING>['aa', 'bb']"
    assert bars.accelerated(0) == "ARRAY<STRING>[]"
