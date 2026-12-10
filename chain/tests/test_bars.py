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
SQL_FILES = sorted(glob.glob(os.path.join(bars.HERE, "*", "*.sql")))


def test_select_takes_bars_by_first_block():
    assert bars.select(BARS, 0, 4375) == BARS
    assert bars.select(BARS, 4375, 4375) == BARS[1:]


def test_select_refuses_a_height_inside_a_bar():
    with pytest.raises(SystemExit):
        bars.select(BARS, 100, 4375)


def test_window_reaches_past_the_bars_for_the_neighbours():
    w = bars.window(BARS)
    assert (w["first_block"], w["last_block"]) == (0, 8749)
    assert (w["scan_first"], w["scan_last"]) == (0, 8752)
    assert (w["first_month"], w["last_month"]) == ("2009-01-01", "2009-02-01")


@pytest.mark.parametrize("path", SQL_FILES, ids=os.path.basename)
def test_every_sql_renders(path):
    assert "${" not in bqio.render(path, bars.window(BARS))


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
