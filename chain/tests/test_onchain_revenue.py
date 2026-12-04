import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "onchain"))

import revenue


def row(month, address, blocks, first, last, subsidy, fee, pool=None,
        month_first=None, month_last=None):
    return {"month": month, "payout_address": address, "pool_name": pool,
            "blocks": blocks, "first_block": first, "last_block": last,
            "subsidy_sats": subsidy, "fee_sats": fee,
            "month_first_block": month_first or first,
            "month_last_block": month_last or last}


@pytest.mark.parametrize("height,sats", [
    (0, 5_000_000_000),
    (209_999, 5_000_000_000),
    (210_000, 2_500_000_000),
    (630_000, 625_000_000),
    (840_000, 312_500_000),
    (64 * 210_000, 0),
])
def test_subsidy_schedule(height, sats):
    assert revenue.subsidy_sats(height) == sats


def test_sql_renders_without_placeholders():
    sql = revenue.sql()
    assert "${" not in sql
    assert "crypto_bitcoin.transactions" in sql


def test_build_groups_by_month_and_sorts_pools():
    rows = [
        row("2024-05", "bc1small", 1, 843_000, 843_000, 312_500_000, 10,
            month_first=842_000, month_last=846_000),
        row("2024-05", "bc1big", 3, 842_000, 846_000, 937_500_000, 30,
            pool="Big Pool", month_first=842_000, month_last=846_000),
        row("2024-04", "bc1old", 2, 839_998, 839_999, 1_250_000_000, None),
    ]
    months = revenue.build(rows)

    assert [m["month"] for m in months] == ["2024-04", "2024-05"]
    may = months[1]
    assert (may["first_block"], may["last_block"]) == (842_000, 846_000)
    assert may["blocks"] == 4
    assert may["subsidy_sats"] == 1_250_000_000
    assert may["fee_sats"] == 40
    assert [p["address"] for p in may["pools"]] == ["bc1big", "bc1small"]
    assert may["pools"][0]["pool"] == "Big Pool"
    assert months[0]["fee_sats"] == 0


def test_merge_replaces_months_and_keeps_order():
    old = [{"month": "2024-01", "v": 1}, {"month": "2024-02", "v": 1}]
    new = [{"month": "2024-02", "v": 2}, {"month": "2024-03", "v": 2}]
    merged = revenue.merge(old, new)
    assert [(m["month"], m["v"]) for m in merged] == [
        ("2024-01", 1), ("2024-02", 2), ("2024-03", 2)]


def test_payload_records_the_span():
    out = revenue.payload([{"month": "2024-01"}, {"month": "2024-03"}])
    assert (out["first_month"], out["last_month"]) == ("2024-01", "2024-03")
