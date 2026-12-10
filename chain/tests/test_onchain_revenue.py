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
    for name, values in (
            ("revenue", {"first_block": 0, "last_block": 4374,
                         "first_month": "2009-01-01",
                         "last_month": "2009-02-01"}),
            ("bars", {"bar_blocks": 4375, "from_block": 0,
                      "from_month": "2009-01-01"})):
        sql = revenue.render(name, values)
        assert "${" not in sql
        assert "crypto_bitcoin" in sql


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


def test_attribute_drops_unmatched_blocks():
    blocks = [
        block(100, ["bc1alpha"], fee=10),
        block(101, ["bc1beta", "bc1unknown"], fee=20),
        block(102, ["bc1alpha"], fee=30),
        block(103, ["bc1unknown"], fee=40),
        block(104, ["bc1shared"], fee=50),
        block(105, ["bc1unknown"], fee=60, text="/beta/"),
    ]
    a = revenue.attribute(blocks, INDEX)

    assert a["matched_by"] == {"tag": 1, "address": 3}
    assert a["dropped"] == {"blocks": 2, "subsidy_sats": 625_000_000,
                            "fee_sats": 90}
    assert a["pools"] == [
        {"pool": "Beta", "blocks": 2, "subsidy_sats": 625_000_000,
         "fee_sats": 80},
        {"pool": "Alpha", "blocks": 2, "subsidy_sats": 625_000_000,
         "fee_sats": 40},
    ]


def test_fetch_pools_reads_upstream_shape(monkeypatch):
    upstream = [{"id": 1, "name": "Alpha", "addresses": ["bc1alpha"],
                 "tags": []}]
    monkeypatch.setattr(revenue.refresh_pools, "fetch", lambda: upstream)
    assert revenue.fetch_pools()["Alpha"]["addresses"] == ["bc1alpha"]


def chain(count, fee=1):
    return [{"height": h, "time": "2024-05-01T00:00:00Z",
             "subsidy_sats": revenue.subsidy_sats(h), "fee_sats": fee,
             "coinbase_addresses": [], "coinbase_hex": ""}
            for h in range(count)]


def bar(first):
    return [dict(b, height=b["height"] + first,
                 subsidy_sats=revenue.subsidy_sats(b["height"] + first))
            for b in chain(revenue.BAR_BLOCKS)]


def test_bar_sums_its_blocks():
    b = revenue.build_bar(bar(4375), INDEX)
    assert (b["first_block"], b["last_block"], b["blocks"]) == (4375, 8749, 4375)
    assert b["fee_sats"] == 4375
    assert b["subsidy_sats"] == 4375 * 5_000_000_000
    assert b["first_time"] == 1714521600


def test_bar_refuses_a_gap_in_heights():
    blocks = [b for b in bar(0) if b["height"] != 5]
    with pytest.raises(ValueError):
        revenue.build_bar(blocks, INDEX)


def test_every_bar_holds_one_subsidy_across_a_halving():
    assert 210_000 % revenue.BAR_BLOCKS == 0
    for first in (205_625, 210_000):
        b = revenue.build_bar(bar(first), INDEX)
        assert b["subsidy_sats"] == (
            revenue.BAR_BLOCKS * revenue.subsidy_sats(first))


def test_bar_pools_and_dropped_add_up_to_the_bar():
    blocks = bar(0)
    blocks[0]["coinbase_addresses"] = ["bc1alpha"]
    blocks[1]["coinbase_hex"] = "/beta/".encode().hex()
    blocks[2]["coinbase_addresses"] = ["bc1alpha"]
    b = revenue.build_bar(blocks, INDEX)

    assert [p["pool"] for p in b["pools"]] == ["Alpha", "Beta"]
    assert b["pools"][0]["blocks"] == 2
    assert b["dropped"]["blocks"] == 4372
    for key in ("blocks", "subsidy_sats", "fee_sats"):
        assert b[key] == b["dropped"][key] + sum(p[key] for p in b["pools"])


def test_read_bars_refuses_a_gap(tmp_path):
    path = tmp_path / "bars.json"
    path.write_text(json.dumps({"bars": [{"first_block": 0},
                                         {"first_block": 8750}]}))
    with pytest.raises(ValueError):
        revenue.read_bars(str(path))


def test_run_appends_each_missing_bar(tmp_path, monkeypatch):
    out = tmp_path / "revenue.json"
    raw = tmp_path / "raw"
    todo = [{"first_block": f, "last_block": f + 4374, "blocks": 4375,
             "first_month": "2009-01-01", "last_month": "2009-02-01"}
            for f in (0, 4375)]
    monkeypatch.setattr(revenue, "missing_bars", lambda bars: todo)
    monkeypatch.setattr(revenue, "fetch_pools", lambda: POOLS)
    monkeypatch.setattr(revenue.bqio, "dry_run", lambda q: 1)
    rows = iter([bar(0), bar(4375)])

    def run(query, label):
        assert "BETWEEN 0 AND 4374" in query or "BETWEEN 4375 AND 8749" in query
        return None, [{"block_number": b["height"], "time": b["time"],
                       "subsidy_sats": b["subsidy_sats"],
                       "fee_sats": b["fee_sats"], "coinbase_addresses": None,
                       "coinbase_hex": None} for b in next(rows)]

    monkeypatch.setattr(revenue.bqio, "run", run)

    assert revenue.run(str(out), raw_dir=str(raw), yes=True) == 0
    data = json.loads(out.read_text())
    assert [b["first_block"] for b in data["bars"]] == [0, 4375]
    assert sorted(os.listdir(raw)) == ["0.json", "4375.json"]
    assert revenue.read_raw(str(raw))["4375"][0]["height"] == 4375
