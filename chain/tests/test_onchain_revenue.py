import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "onchain"))

import revenue

POOLS = {
    "Alpha": {"tags": [], "addresses": ["bc1alpha", "bc1shared"]},
    "Beta": {"tags": ["/beta/"], "addresses": ["bc1beta", "bc1shared"]},
    "Beta Pro": {"tags": ["/beta/pro/"], "addresses": []},
    "Gamma": {"tags": ["gam"], "addresses": []},
    "Gamma2": {"tags": ["GAM"], "addresses": []},
}
INDEX = revenue.build_index(POOLS)


def block(height, addresses, fee=10, subsidy=312_500_000, text=""):
    return {"height": height, "time": "2024-05-01T00:00:00Z",
            "subsidy_sats": subsidy, "fee_sats": fee,
            "coinbase_addresses": addresses,
            "coinbase_hex": text.encode().hex()}


@pytest.mark.parametrize("height,sats", [
    (0, 5_000_000_000),
    (209_999, 5_000_000_000),
    (210_000, 2_500_000_000),
    (840_000, 312_500_000),
    (64 * 210_000, 0),
])
def test_subsidy_schedule(height, sats):
    assert revenue.subsidy_sats(height) == sats


def test_sql_renders_without_placeholders():
    sql = revenue.sql()
    assert "${" not in sql
    assert "crypto_bitcoin.transactions" in sql


def test_split_by_month_sorts_blocks():
    rows = [
        {"block_number": 2, "month": "2024-05", "time": "t", "subsidy_sats": 1,
         "fee_sats": None, "coinbase_addresses": ["b", "a"], "coinbase_hex": None},
        {"block_number": 1, "month": "2024-05", "time": "t", "subsidy_sats": 1,
         "fee_sats": 5, "coinbase_addresses": None, "coinbase_hex": "00"},
        {"block_number": 0, "month": "2024-04", "time": "t", "subsidy_sats": 1,
         "fee_sats": 5, "coinbase_addresses": [], "coinbase_hex": "00"},
    ]
    months = revenue.split_by_month(rows)
    assert [b["height"] for b in months["2024-05"]] == [1, 2]
    assert months["2024-05"][1]["coinbase_addresses"] == ["a", "b"]
    assert months["2024-05"][1]["fee_sats"] == 0


@pytest.mark.parametrize("addresses,pool", [
    (["bc1alpha"], "Alpha"),
    (["bc1alpha", "bc1unknown"], "Alpha"),   # one pool emerges
    (["bc1shared"], None),                    # two pools: ambiguous
    (["bc1alpha", "bc1beta"], None),          # two pools: ambiguous
    (["bc1unknown"], None),                   # no pool: bad block
    ([], None),
])
def test_pool_by_address(addresses, pool):
    got = revenue.pool_of(block(1, addresses), INDEX)
    assert got == ((pool, "address") if pool else (None, None))


@pytest.mark.parametrize("text,pool", [
    ("\x03abc/Beta/xyz", "Beta"),             # case-insensitive
    ("mined by /beta/pro/", "Beta Pro"),       # longest tag wins
    ("gam", None),                             # tag shared by two pools
    ("nothing here", None),
])
def test_pool_by_tag(text, pool):
    assert revenue.pool_by_tag(block(1, [], text=text), INDEX["tags"]) == pool


def test_tag_wins_over_address():
    b = block(1, ["bc1alpha"], text="/beta/")
    assert revenue.pool_of(b, INDEX) == ("Beta", "tag")


def test_bad_hex_is_no_text():
    assert revenue.coinbase_text("zz") == ""


def test_build_month_drops_unmatched_blocks():
    blocks = [
        block(100, ["bc1alpha"], fee=10),
        block(101, ["bc1beta", "bc1unknown"], fee=20),
        block(102, ["bc1alpha"], fee=30),
        block(103, ["bc1unknown"], fee=40),
        block(104, ["bc1shared"], fee=50),
        block(105, ["bc1unknown"], fee=60, text="/beta/"),
    ]
    m = revenue.build_month("2024-05", blocks, INDEX)

    assert (m["first_block"], m["last_block"], m["blocks"]) == (100, 105, 6)
    assert m["fee_sats"] == 210
    assert m["matched_by"] == {"tag": 1, "address": 3}
    assert m["dropped"] == {"blocks": 2, "subsidy_sats": 625_000_000,
                            "fee_sats": 90}
    beta, alpha = m["pools"]
    assert alpha == {"pool": "Alpha", "blocks": 2, "first_block": 100,
                     "last_block": 102, "subsidy_sats": 625_000_000,
                     "fee_sats": 40, "addresses": ["bc1alpha"]}
    assert beta["pool"] == "Beta" and beta["blocks"] == 2
    assert beta["fee_sats"] == 80 and beta["addresses"] == ["bc1beta"]


def test_export_reads_raw_files(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "2024-05.json").write_text(json.dumps(
        {"month": "2024-05", "blocks": [block(100, ["bc1alpha"])]}))
    monkeypatch.setattr(revenue, "fetch_pools", lambda: POOLS)
    out = tmp_path / "revenue.json"

    assert revenue.export(str(out), raw_dir=str(raw), before="2024-06") == 0
    data = json.loads(out.read_text())
    assert data["first_month"] == data["last_month"] == "2024-05"
    assert data["months"][0]["pools"][0]["pool"] == "Alpha"


def test_export_leaves_out_the_unfinished_month(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    raw.mkdir()
    for month in ("2024-05", "2024-06"):
        (raw / f"{month}.json").write_text(json.dumps(
            {"month": month, "blocks": [block(100, ["bc1alpha"])]}))
    monkeypatch.setattr(revenue, "fetch_pools", lambda: POOLS)
    out = tmp_path / "revenue.json"

    assert revenue.export(str(out), raw_dir=str(raw), before="2024-06") == 0
    data = json.loads(out.read_text())
    assert [m["month"] for m in data["months"]] == ["2024-05"]
    assert data["last_month"] == "2024-05"


def test_export_with_only_an_unfinished_month_writes_nothing(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "2024-06.json").write_text(json.dumps(
        {"month": "2024-06", "blocks": [block(100, ["bc1alpha"])]}))
    out = tmp_path / "revenue.json"

    assert revenue.export(str(out), raw_dir=str(raw), before="2024-06") == 1
    assert not out.exists()


def test_fetch_pools_reads_upstream_shape(monkeypatch):
    upstream = [{"id": 1, "name": "Alpha", "addresses": ["bc1alpha"],
                 "tags": []}]
    monkeypatch.setattr(revenue.refresh_pools, "fetch", lambda: upstream)
    assert revenue.fetch_pools()["Alpha"]["addresses"] == ["bc1alpha"]
