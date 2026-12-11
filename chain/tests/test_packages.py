import pytest

import config
import packages
from cpfp import effective_rates
from tests.conftest import FIXTURE_TXS


def tx(tx_id, fee, vsize, parents=()):
    return {"tx_id": tx_id, "fee": fee, "virtual_size": vsize,
            "parent_ids": list(parents)}


def rates(rows):
    return {r["tx_id"]: r["effective_fee_rate"] for r in effective_rates(rows)}


def ancestors(rows):
    return {r["tx_id"]: (r["ancestor_count"], r["ancestor_vsize"])
            for r in effective_rates(rows)}


def test_fixture_rates():
    rows = [{"tx_id": h, "block_number": b, "fee": f, "virtual_size": v,
             "parent_ids": p} for h, b, f, v, p in FIXTURE_TXS]
    out = {r["tx_id"]: r["effective_fee_rate"] for r in packages.package_rows(rows)}
    assert out == {
        "a": 4.0, "b": 4.0, "c": 4.0,
        "p": 2.5, "c1": 1.6, "c2": 2.1, "c3": 2.5,
        "s1": 5.0, "s2": 2.5,
        "d_a": 3.0, "d_b": 3.0, "d_x": 1.0, "d_y": 1.0,
        "m_p1": 3.0, "m_p2": 3.0, "m_c": 3.0,
        "o_child": 7.0,
    }


def test_a_child_pays_for_its_parent_not_its_siblings():
    out = rates([tx("p", 0, 100), tx("rich", 1000, 100, ["p"]),
                 tx("poor", 10, 100, ["p"])])
    assert out == {"p": 5.0, "rich": 5.0, "poor": 0.05}


def test_a_cheap_child_does_not_lower_its_parent():
    out = rates([tx("p", 1000, 100), tx("c", 0, 100, ["p"])])
    assert out == {"p": 10.0, "c": 5.0}


def test_row_order_does_not_matter():
    rows = [tx("a", 100, 100), tx("b", 500, 100, ["a"]), tx("c", 600, 100, ["b"])]
    assert effective_rates(rows) == effective_rates(list(reversed(rows)))


def test_zero_vsize_yields_no_rate():
    assert rates([tx("a", 100, 0)]) == {"a": None}


@pytest.mark.parametrize("parents", [None, [], ()])
def test_missing_parent_list_is_accepted(parents):
    assert rates([{"tx_id": "a", "fee": 100, "virtual_size": 100,
                   "parent_ids": parents}]) == {"a": 1.0}


def test_grouping_splits_on_block_boundaries():
    rows = [
        {"block_number": 1, "tx_id": "a", "fee": 0, "virtual_size": 1,
         "parent_ids": []},
        {"block_number": 2, "tx_id": "c", "fee": 10, "virtual_size": 1,
         "parent_ids": ["a"]},
    ]
    out = {r["tx_id"]: r for r in packages.package_rows(rows)}
    assert out["a"]["effective_fee_rate"] == 0.0
    assert out["c"]["block_number"] == 2


def test_batches_split_and_keep_the_rest():
    assert list(packages.batches(range(5), size=2)) == [[0, 1], [2, 3], [4]]


def chain(length, vsize=100):
    return [tx(str(i), 10, vsize, [str(i - 1)] if i else [])
            for i in range(length)]


def test_a_transaction_counts_itself_as_an_ancestor():
    out = ancestors(chain(3))
    assert out["0"] == (1, 100)
    assert out["2"] == (3, 300)


def test_ancestor_count_crosses_the_limit():
    out = ancestors(chain(30))
    assert out["24"][0] == config.ANCESTOR_LIMIT
    assert out["25"][0] > config.ANCESTOR_LIMIT


def test_children_are_not_ancestors():
    rows = [tx("p", 1, 50)] + [tx(f"c{i}", 1, 10, ["p"]) for i in range(40)]
    out = ancestors(rows)
    assert out["p"] == (1, 50)
    assert out["c0"] == (2, 60)


def test_a_diamond_counts_each_ancestor_once():
    rows = [tx("a", 1, 10), tx("b", 1, 10, ["a"]), tx("c", 1, 10, ["a"]),
            tx("d", 1, 10, ["b", "c"])]
    assert ancestors(rows)["d"] == (4, 40)


def test_a_long_chain_runs():
    out = ancestors(chain(3000))
    assert out["2999"][0] == 3000


def test_a_shared_id_in_one_block_fails_loudly():
    with pytest.raises(ValueError):
        effective_rates([tx(1, 10, 100), tx(1, 20, 100)])
